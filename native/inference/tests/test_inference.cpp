#include "cm_inference.hpp"

#include <cmath>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <fstream>
#include <limits>
#include <string>
#include <vector>

#define CHECK(cond)                                                                                \
    do {                                                                                           \
        if (!(cond)) {                                                                             \
            std::fprintf(stderr, "CHECK failed at %s:%d: %s\n", __FILE__, __LINE__, #cond);        \
            std::exit(1);                                                                          \
        }                                                                                          \
    } while (0)

namespace {

void write_u32_le(std::vector<uint8_t>& buf, size_t offset, uint32_t v) {
    buf[offset + 0] = static_cast<uint8_t>(v & 0xFF);
    buf[offset + 1] = static_cast<uint8_t>((v >> 8) & 0xFF);
    buf[offset + 2] = static_cast<uint8_t>((v >> 16) & 0xFF);
    buf[offset + 3] = static_cast<uint8_t>((v >> 24) & 0xFF);
}

void write_f32_le(std::vector<uint8_t>& buf, size_t offset, float v) {
    uint32_t bits = 0;
    std::memcpy(&bits, &v, sizeof(float));
    write_u32_le(buf, offset, bits);
}

std::vector<uint8_t> make_synthetic_cmw_bytes() {
    std::vector<uint8_t> raw(cm_infer::kExpectedFileSize, 0);
    std::memcpy(raw.data(), cm_infer::kMagic, 4);
    write_u32_le(raw, 4, cm_infer::kVersion);
    write_u32_le(raw, 8, cm_infer::kInputSize);
    write_u32_le(raw, 12, cm_infer::kHidden1Size);
    write_u32_le(raw, 16, cm_infer::kHidden2Size);
    write_u32_le(raw, 20, cm_infer::kOutputSize);
    write_u32_le(raw, 24, cm_infer::kActivationId);
    write_u32_le(raw, 28, 0);

    // Deterministic LCG weights in roughly [-0.05, 0.05].
    uint32_t state = 0x12345678u;
    size_t off = cm_infer::kHeaderSize;
    for (size_t i = 0; i < cm_infer::kExpectedFloats; ++i) {
        state = state * 1664525u + 1013904223u;
        const float u = static_cast<float>((state >> 8) & 0x00FFFFFFu) / static_cast<float>(0x01000000u);
        const float w = (u - 0.5f) * 0.1f;
        write_f32_le(raw, off, w);
        off += 4;
    }
    return raw;
}

void write_bytes(const std::string& path, const std::vector<uint8_t>& raw) {
    std::ofstream fh(path, std::ios::binary);
    CHECK(fh.is_open());
    fh.write(reinterpret_cast<const char*>(raw.data()), static_cast<std::streamsize>(raw.size()));
}

std::string make_dense_json(const std::vector<uint16_t>& active, const std::string& override_val = "",
                            size_t override_idx = 0) {
    std::string s = "[";
    size_t ai = 0;
    for (size_t i = 0; i < cm_infer::kInputSize; ++i) {
        if (i > 0) s += ',';
        if (!override_val.empty() && i == override_idx) {
            s += override_val;
        } else if (ai < active.size() && active[ai] == i) {
            s += '1';
            ++ai;
        } else {
            s += '0';
        }
    }
    s += ']';
    return s;
}

void test_valid_load_and_backend_parity(const std::vector<uint8_t>& base) {
    const std::string path = "/tmp/cm_test_valid.cmw";
    write_bytes(path, base);

    cm_infer::Model m;
    std::string err;
    bool is_io = false;
    CHECK(cm_infer::load_cmw(path, m, err, is_io));
    CHECK(!is_io);

    // Test both non-empty sparse set and EMPTY set (ensures b1 bias is initialized properly!).
    const std::vector<std::vector<uint16_t>> sets = {
        {},
        {0, 12, 64, 127, 768, 769, 770, 771, 775},
        {5, 19, 31, 63, 128, 255, 511, 700, 767, 772, 779},
    };
    for (const auto& active : sets) {
        cm_infer::Features f;
        CHECK(cm_infer::parse_features_json(make_dense_json(active), f, err));
        const float y_scalar = cm_infer::forward_scalar(m, f.dense.data());
        const float y_sparse = cm_infer::forward_sparse(m, f.idx);
        const float y_avx2 = cm_infer::forward_avx2(m, f.idx);
        CHECK(std::isfinite(y_scalar) && y_scalar >= -1.0f && y_scalar <= 1.0f);
        CHECK(std::fabs(y_scalar - y_sparse) < 1e-6f);
        CHECK(std::fabs(y_scalar - y_avx2) < 1e-6f);
        CHECK(std::fabs(y_sparse - y_avx2) < 1e-6f);
    }
    std::remove(path.c_str());
}

void test_corrupt_cmw_rejection(const std::vector<uint8_t>& base) {
    const std::string path = "/tmp/cm_test_bad.cmw";
    cm_infer::Model m;
    std::string err;
    bool is_io = false;

    // Missing file -> IO error
    CHECK(!cm_infer::load_cmw("/tmp/cm_does_not_exist_12345.cmw", m, err, is_io));
    CHECK(is_io);

    auto expect_corrupt = [&](const std::vector<uint8_t>& raw) {
        write_bytes(path, raw);
        is_io = true;
        CHECK(!cm_infer::load_cmw(path, m, err, is_io));
        CHECK(!is_io);
    };

    // Short header
    expect_corrupt(std::vector<uint8_t>(16, 0));
    // Truncated payload
    expect_corrupt(std::vector<uint8_t>(base.begin(), base.end() - 4));
    // Trailing garbage byte
    {
        auto b = base;
        b.push_back(0x42);
        expect_corrupt(b);
    }
    // Wrong magic
    {
        auto b = base;
        b[0] = 'X';
        expect_corrupt(b);
    }
    // Wrong version
    {
        auto b = base;
        write_u32_le(b, 4, 2);
        expect_corrupt(b);
    }
    // Wrong dims
    for (size_t off : {size_t(8), size_t(12), size_t(16), size_t(20)}) {
        auto b = base;
        write_u32_le(b, off, 99);
        expect_corrupt(b);
    }
    // Wrong activation_id
    {
        auto b = base;
        write_u32_le(b, 24, 3);
        expect_corrupt(b);
    }
    // NaN / +Inf / -Inf weights (including final b3 scalar!)
    for (float bad : {std::numeric_limits<float>::quiet_NaN(),
                      std::numeric_limits<float>::infinity(),
                      -std::numeric_limits<float>::infinity()}) {
        auto b1 = base;
        write_f32_le(b1, cm_infer::kHeaderSize, bad);
        expect_corrupt(b1);

        auto b2 = base;
        write_f32_le(b2, cm_infer::kExpectedFileSize - 4, bad);
        expect_corrupt(b2);
    }
    std::remove(path.c_str());
}

void test_strict_feature_validation() {
    cm_infer::Features f;
    std::string err;

    // Valid dense with 0, 1, 0.0, 1.0
    CHECK(cm_infer::parse_features_json(make_dense_json({0, 779}), f, err));
    CHECK(f.idx.size() == 2 && f.idx[0] == 0 && f.idx[1] == 779);
    CHECK(cm_infer::parse_features_json(make_dense_json({5}, "1.0", 5), f, err));
    CHECK(cm_infer::parse_features_json(make_dense_json({5}, "0.0", 0), f, err));

    // Reject non-binary dense values
    for (const char* bad : {"0.5", "-1", "2", "1.0001", "-0.1", "01", "true", "\"1\"", "NaN", "Infinity"}) {
        CHECK(!cm_infer::parse_features_json(make_dense_json({5}, bad, 10), f, err));
    }
    // Reject wrong length / trailing garbage / empty
    CHECK(!cm_infer::parse_features_json("[]", f, err));
    CHECK(!cm_infer::parse_features_json("[0,1]", f, err));
    CHECK(!cm_infer::parse_features_json(make_dense_json({1}) + " garbage", f, err));

    // Valid sparse
    CHECK(cm_infer::parse_features_json("{\"indices\":[]}", f, err));
    CHECK(f.idx.empty());
    CHECK(cm_infer::parse_features_json("{\"indices\":[779,0,12]}", f, err));
    CHECK(f.idx.size() == 3 && f.idx[0] == 0 && f.idx[1] == 12 && f.idx[2] == 779);

    // Reject bad sparse
    CHECK(!cm_infer::parse_features_json("{\"indices\":[-1]}", f, err));
    CHECK(!cm_infer::parse_features_json("{\"indices\":[780]}", f, err));
    CHECK(!cm_infer::parse_features_json("{\"indices\":[5,5]}", f, err));
    CHECK(!cm_infer::parse_features_json("{\"indices\":[1.0]}", f, err));
    CHECK(!cm_infer::parse_features_json("{\"indices\":[01]}", f, err));
    CHECK(!cm_infer::parse_features_json("{\"other\":[1]}", f, err));
    CHECK(!cm_infer::parse_features_json("{\"indices\":[1],\"x\":2}", f, err));
    CHECK(!cm_infer::parse_features_json("{\"indices\":[1]} extra", f, err));
}

void test_backend_parsing_and_resolution() {
    cm_infer::Backend b = cm_infer::Backend::Scalar;
    CHECK(cm_infer::parse_backend("auto", b) && b == cm_infer::Backend::Auto);
    CHECK(cm_infer::parse_backend("scalar", b) && b == cm_infer::Backend::Scalar);
    CHECK(cm_infer::parse_backend("sparse", b) && b == cm_infer::Backend::Sparse);
    CHECK(cm_infer::parse_backend("avx2", b) && b == cm_infer::Backend::Avx2);
    CHECK(!cm_infer::parse_backend("sse4", b));

    CHECK(cm_infer::resolve_backend(cm_infer::Backend::Scalar) == cm_infer::Backend::Scalar);
    CHECK(cm_infer::resolve_backend(cm_infer::Backend::Sparse) == cm_infer::Backend::Sparse);
    const auto resolved = cm_infer::resolve_backend(cm_infer::Backend::Auto);
    CHECK(resolved == cm_infer::Backend::Avx2 || resolved == cm_infer::Backend::Sparse);
}

}  // namespace

int main() {
    const auto base = make_synthetic_cmw_bytes();
    test_valid_load_and_backend_parity(base);
    test_corrupt_cmw_rejection(base);
    test_strict_feature_validation();
    test_backend_parsing_and_resolution();
    std::printf("ALL test_inference checks passed (has_avx2_fma=%s).\n",
                cm_infer::has_avx2_fma() ? "true" : "false");
    return 0;
}
