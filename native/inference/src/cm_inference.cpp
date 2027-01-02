#include "cm_inference.hpp"

#include <algorithm>
#include <array>
#include <cctype>
#include <cerrno>
#include <cmath>
#include <cstdlib>
#include <cstring>
#include <fstream>
#include <limits>

#if defined(__x86_64__) || defined(_M_X64)
#include <immintrin.h>
#define CM_X86_64 1
#else
#define CM_X86_64 0
#endif

namespace cm_infer {
namespace {

uint32_t read_u32_le(const uint8_t* p) noexcept {
    return static_cast<uint32_t>(p[0]) | (static_cast<uint32_t>(p[1]) << 8) |
           (static_cast<uint32_t>(p[2]) << 16) | (static_cast<uint32_t>(p[3]) << 24);
}

float read_f32_le(const uint8_t* p) noexcept {
    uint32_t bits = read_u32_le(p);
    float val = 0.0f;
    std::memcpy(&val, &bits, sizeof(float));
    return val;
}

void skip_ws(const std::string& s, size_t& pos) noexcept {
    while (pos < s.size() && std::isspace(static_cast<unsigned char>(s[pos]))) {
        ++pos;
    }
}

bool parse_strict_json_binary(const std::string& s, size_t& pos, float& out_val, std::string& err) {
    skip_ws(s, pos);
    if (pos >= s.size()) {
        err = "Unexpected end of JSON inside feature array.";
        return false;
    }
    const size_t start = pos;
    // Reject leading '+' / non-digit starts (except '-' to emit a clear message).
    if (s[pos] == '-') {
        ++pos;
    }
    if (pos >= s.size() || !std::isdigit(static_cast<unsigned char>(s[pos]))) {
        err = "Dense feature element must be a JSON number equal to 0 or 1.";
        return false;
    }
    while (pos < s.size() && std::isdigit(static_cast<unsigned char>(s[pos]))) {
        ++pos;
    }
    if (pos < s.size() && s[pos] == '.') {
        ++pos;
        if (pos >= s.size() || !std::isdigit(static_cast<unsigned char>(s[pos]))) {
            err = "Malformed decimal number in dense feature array.";
            return false;
        }
        while (pos < s.size() && std::isdigit(static_cast<unsigned char>(s[pos]))) {
            ++pos;
        }
    }
    if (pos < s.size() && (s[pos] == 'e' || s[pos] == 'E')) {
        ++pos;
        if (pos < s.size() && (s[pos] == '+' || s[pos] == '-')) {
            ++pos;
        }
        if (pos >= s.size() || !std::isdigit(static_cast<unsigned char>(s[pos]))) {
            err = "Malformed exponent in dense feature array.";
            return false;
        }
        while (pos < s.size() && std::isdigit(static_cast<unsigned char>(s[pos]))) {
            ++pos;
        }
    }
    const std::string token = s.substr(start, pos - start);
    // Reject leading zeros like "00" or "01" (invalid JSON number).
    if ((token.size() >= 2 && token[0] == '0' && std::isdigit(static_cast<unsigned char>(token[1]))) ||
        (token.size() >= 3 && token[0] == '-' && token[1] == '0' &&
         std::isdigit(static_cast<unsigned char>(token[2])))) {
        err = "Invalid leading zero in JSON number: " + token;
        return false;
    }
    errno = 0;
    char* endptr = nullptr;
    const double val = std::strtod(token.c_str(), &endptr);
    if (errno != 0 || endptr != token.c_str() + token.size() || !std::isfinite(val)) {
        err = "Non-finite or invalid number in dense feature array: " + token;
        return false;
    }
    if (val != 0.0 && val != 1.0) {
        err = "Dense feature values must be strictly 0 or 1, got: " + token;
        return false;
    }
    out_val = (val == 1.0) ? 1.0f : 0.0f;
    return true;
}

bool parse_strict_json_uint(const std::string& s, size_t& pos, int64_t& out_val, std::string& err) {
    skip_ws(s, pos);
    if (pos >= s.size() || !std::isdigit(static_cast<unsigned char>(s[pos]))) {
        err = "Sparse index must be a non-negative integer.";
        return false;
    }
    const size_t start = pos;
    while (pos < s.size() && std::isdigit(static_cast<unsigned char>(s[pos]))) {
        ++pos;
    }
    if (pos < s.size() && (s[pos] == '.' || s[pos] == 'e' || s[pos] == 'E')) {
        err = "Sparse index must be an integer (no decimal or exponent).";
        return false;
    }
    const std::string token = s.substr(start, pos - start);
    if (token.size() >= 2 && token[0] == '0') {
        err = "Invalid leading zero in sparse index: " + token;
        return false;
    }
    errno = 0;
    char* endptr = nullptr;
    const unsigned long long val = std::strtoull(token.c_str(), &endptr, 10);
    if (errno != 0 || endptr != token.c_str() + token.size() ||
        val > static_cast<unsigned long long>(std::numeric_limits<int64_t>::max())) {
        err = "Sparse index out of range: " + token;
        return false;
    }
    out_val = static_cast<int64_t>(val);
    return true;
}

#if CM_X86_64 && (defined(__GNUC__) || defined(__clang__))
__attribute__((target("avx2,fma"))) float forward_avx2_impl(
    const Model& m, const std::vector<uint16_t>& active_idx) noexcept {
    // Initialize h1 from bias b1 (unaligned stores/loads; no 32-byte alignment required).
    float h1[kHidden1Size];
    for (size_t j = 0; j < kHidden1Size; j += 8) {
        _mm256_storeu_ps(h1 + j, _mm256_loadu_ps(m.b1.data() + j));
    }

    // Sparse accumulation over contiguous W1_T rows (only <= 37 active binary features).
    for (uint16_t idx : active_idx) {
        const float* row = m.w1_t.data() + static_cast<size_t>(idx) * kHidden1Size;
        for (size_t j = 0; j < kHidden1Size; j += 8) {
            __m256 acc = _mm256_loadu_ps(h1 + j);
            __m256 w = _mm256_loadu_ps(row + j);
            _mm256_storeu_ps(h1 + j, _mm256_add_ps(acc, w));
        }
    }

    // ReLU on h1
    const __m256 zero = _mm256_setzero_ps();
    for (size_t j = 0; j < kHidden1Size; j += 8) {
        _mm256_storeu_ps(h1 + j, _mm256_max_ps(_mm256_loadu_ps(h1 + j), zero));
    }

    // Layer 2: W2 (32x256) * h1 + b2 -> ReLU
    float h2[kHidden2Size];
    for (size_t i = 0; i < kHidden2Size; ++i) {
        const float* row = m.w2.data() + i * kHidden1Size;
        __m256 acc = _mm256_setzero_ps();
        for (size_t j = 0; j < kHidden1Size; j += 8) {
            acc = _mm256_fmadd_ps(_mm256_loadu_ps(row + j), _mm256_loadu_ps(h1 + j), acc);
        }
        float lanes[8];
        _mm256_storeu_ps(lanes, acc);
        float sum = m.b2[i] + (lanes[0] + lanes[1]) + (lanes[2] + lanes[3]) +
                    (lanes[4] + lanes[5]) + (lanes[6] + lanes[7]);
        h2[i] = sum > 0.0f ? sum : 0.0f;
    }

    // Layer 3: W3 (1x32) * h2 + b3 -> tanh
    __m256 acc3 = _mm256_setzero_ps();
    for (size_t j = 0; j < kHidden2Size; j += 8) {
        acc3 = _mm256_fmadd_ps(_mm256_loadu_ps(m.w3.data() + j), _mm256_loadu_ps(h2 + j), acc3);
    }
    float lanes3[8];
    _mm256_storeu_ps(lanes3, acc3);
    float out = m.b3 + (lanes3[0] + lanes3[1]) + (lanes3[2] + lanes3[3]) +
                (lanes3[4] + lanes3[5]) + (lanes3[6] + lanes3[7]);
    return std::tanh(out);
}
#endif

}  // namespace

const char* backend_name(Backend b) noexcept {
    switch (b) {
        case Backend::Auto:
            return "auto";
        case Backend::Scalar:
            return "scalar";
        case Backend::Sparse:
            return "sparse";
        case Backend::Avx2:
            return "avx2";
    }
    return "unknown";
}

bool parse_backend(const std::string& text, Backend& out) noexcept {
    if (text == "auto") {
        out = Backend::Auto;
        return true;
    }
    if (text == "scalar") {
        out = Backend::Scalar;
        return true;
    }
    if (text == "sparse") {
        out = Backend::Sparse;
        return true;
    }
    if (text == "avx2") {
        out = Backend::Avx2;
        return true;
    }
    return false;
}

bool has_avx2_fma() noexcept {
#if CM_X86_64 && (defined(__GNUC__) || defined(__clang__))
    return __builtin_cpu_supports("avx2") && __builtin_cpu_supports("fma");
#else
    return false;
#endif
}

Backend resolve_backend(Backend requested) noexcept {
    if (requested == Backend::Scalar) {
        return Backend::Scalar;
    }
    if (requested == Backend::Sparse) {
        return Backend::Sparse;
    }
    // Auto or Avx2: use AVX2+FMA only if CPU supports both, otherwise fall back to sparse.
    return has_avx2_fma() ? Backend::Avx2 : Backend::Sparse;
}

bool load_cmw(const std::string& path, Model& out, std::string& err_msg, bool& is_io_error) {
    is_io_error = false;
    std::ifstream fh(path, std::ios::binary | std::ios::ate);
    if (!fh.is_open()) {
        err_msg = "Failed to open weight file: " + path;
        is_io_error = true;
        return false;
    }
    const std::streamoff file_size = fh.tellg();
    if (file_size < 0) {
        err_msg = "Failed to determine weight file size: " + path;
        is_io_error = true;
        return false;
    }
    if (static_cast<size_t>(file_size) < kHeaderSize) {
        err_msg = "CMW file is shorter than 32-byte header.";
        return false;
    }
    if (static_cast<size_t>(file_size) != kExpectedFileSize) {
        err_msg = "Unexpected CMW file size: got " + std::to_string(static_cast<size_t>(file_size)) +
                  ", expected " + std::to_string(kExpectedFileSize);
        return false;
    }
    fh.seekg(0, std::ios::beg);
    std::vector<uint8_t> raw(kExpectedFileSize);
    if (!fh.read(reinterpret_cast<char*>(raw.data()), static_cast<std::streamsize>(kExpectedFileSize))) {
        err_msg = "Failed to read weight file: " + path;
        is_io_error = true;
        return false;
    }

    if (std::memcmp(raw.data(), kMagic, 4) != 0) {
        err_msg = "Invalid CMW magic (expected CMW1).";
        return false;
    }
    const uint32_t version = read_u32_le(raw.data() + 4);
    const uint32_t in_sz = read_u32_le(raw.data() + 8);
    const uint32_t h1_sz = read_u32_le(raw.data() + 12);
    const uint32_t h2_sz = read_u32_le(raw.data() + 16);
    const uint32_t out_sz = read_u32_le(raw.data() + 20);
    const uint32_t act_id = read_u32_le(raw.data() + 24);
    const uint32_t reserved = read_u32_le(raw.data() + 28);
    if (version != kVersion) {
        err_msg = "Unsupported CMW version: " + std::to_string(version);
        return false;
    }
    if (in_sz != kInputSize || h1_sz != kHidden1Size || h2_sz != kHidden2Size || out_sz != kOutputSize) {
        err_msg = "Unexpected CMW dimensions.";
        return false;
    }
    if (act_id != kActivationId) {
        err_msg = "Unsupported CMW activation_id: " + std::to_string(act_id);
        return false;
    }
    if (reserved != 0) {
        err_msg = "Non-zero CMW header reserved field: " + std::to_string(reserved);
        return false;
    }

    size_t offset = kHeaderSize;
    auto read_floats = [&](std::vector<float>& dst, size_t count) -> bool {
        dst.resize(count);
        for (size_t i = 0; i < count; ++i) {
            const float v = read_f32_le(raw.data() + offset);
            offset += 4;
            if (!std::isfinite(v)) {
                err_msg = "CMW weights contain NaN or Inf values.";
                return false;
            }
            dst[i] = v;
        }
        return true;
    };

    Model m;
    if (!read_floats(m.w1, static_cast<size_t>(kHidden1Size) * kInputSize) ||
        !read_floats(m.b1, kHidden1Size) ||
        !read_floats(m.w2, static_cast<size_t>(kHidden2Size) * kHidden1Size) ||
        !read_floats(m.b2, kHidden2Size) || !read_floats(m.w3, kHidden2Size)) {
        return false;
    }
    m.b3 = read_f32_le(raw.data() + offset);
    offset += 4;
    if (!std::isfinite(m.b3)) {
        err_msg = "CMW weights contain NaN or Inf values.";
        return false;
    }

    // Build transposed W1_T [780, 256] once for cache-friendly sparse/AVX2 accumulation.
    m.w1_t.resize(static_cast<size_t>(kInputSize) * kHidden1Size);
    for (size_t out_i = 0; out_i < kHidden1Size; ++out_i) {
        for (size_t in_j = 0; in_j < kInputSize; ++in_j) {
            m.w1_t[in_j * kHidden1Size + out_i] = m.w1[out_i * kInputSize + in_j];
        }
    }

    out = std::move(m);
    return true;
}

bool parse_features_json(const std::string& json, Features& out, std::string& err_msg) {
    Features f;
    size_t pos = 0;
    skip_ws(json, pos);
    if (pos >= json.size()) {
        err_msg = "Empty feature input.";
        return false;
    }

    if (json[pos] == '[') {
        // Dense binary array: length == 780, every element strictly 0 or 1.
        ++pos;
        f.dense.reserve(kInputSize);
        f.is_dense = true;
        skip_ws(json, pos);
        if (pos < json.size() && json[pos] == ']') {
            err_msg = "Dense feature array is empty (expected 780 elements).";
            return false;
        }
        while (true) {
            float val = 0.0f;
            if (!parse_strict_json_binary(json, pos, val, err_msg)) {
                return false;
            }
            if (f.dense.size() >= kInputSize) {
                err_msg = "Dense feature array exceeds 780 elements.";
                return false;
            }
            if (val == 1.0f) {
                f.idx.push_back(static_cast<uint16_t>(f.dense.size()));
            }
            f.dense.push_back(val);
            skip_ws(json, pos);
            if (pos >= json.size()) {
                err_msg = "Unterminated dense feature array.";
                return false;
            }
            if (json[pos] == ',') {
                ++pos;
                continue;
            }
            if (json[pos] == ']') {
                ++pos;
                break;
            }
            err_msg = "Expected ',' or ']' in dense feature array.";
            return false;
        }
        if (f.dense.size() != kInputSize) {
            err_msg = "Dense feature array must have exactly 780 elements, got " +
                      std::to_string(f.dense.size());
            return false;
        }
        skip_ws(json, pos);
        if (pos != json.size()) {
            err_msg = "Unexpected trailing characters after dense feature array.";
            return false;
        }
        out = std::move(f);
        return true;
    }

    if (json[pos] == '{') {
        // Sparse index object: {"indices":[...]}
        ++pos;
        skip_ws(json, pos);
        const std::string key = "\"indices\"";
        if (json.compare(pos, key.size(), key) != 0) {
            err_msg = "Sparse feature object must contain only the \"indices\" key.";
            return false;
        }
        pos += key.size();
        skip_ws(json, pos);
        if (pos >= json.size() || json[pos] != ':') {
            err_msg = "Expected ':' after \"indices\".";
            return false;
        }
        ++pos;
        skip_ws(json, pos);
        if (pos >= json.size() || json[pos] != '[') {
            err_msg = "Expected '[' for \"indices\" array.";
            return false;
        }
        ++pos;
        std::array<bool, kInputSize> seen{};
        skip_ws(json, pos);
        if (pos < json.size() && json[pos] == ']') {
            ++pos;
        } else {
            while (true) {
                int64_t idx = -1;
                if (!parse_strict_json_uint(json, pos, idx, err_msg)) {
                    return false;
                }
                if (idx < 0 || idx >= static_cast<int64_t>(kInputSize)) {
                    err_msg = "Sparse index out of bounds [0, 779]: " + std::to_string(idx);
                    return false;
                }
                if (seen[static_cast<size_t>(idx)]) {
                    err_msg = "Duplicate sparse feature index: " + std::to_string(idx);
                    return false;
                }
                seen[static_cast<size_t>(idx)] = true;
                f.idx.push_back(static_cast<uint16_t>(idx));
                skip_ws(json, pos);
                if (pos >= json.size()) {
                    err_msg = "Unterminated \"indices\" array.";
                    return false;
                }
                if (json[pos] == ',') {
                    ++pos;
                    continue;
                }
                if (json[pos] == ']') {
                    ++pos;
                    break;
                }
                err_msg = "Expected ',' or ']' in \"indices\" array.";
                return false;
            }
        }
        skip_ws(json, pos);
        if (pos >= json.size() || json[pos] != '}') {
            err_msg = "Expected '}' after \"indices\" array (no extra keys allowed).";
            return false;
        }
        ++pos;
        skip_ws(json, pos);
        if (pos != json.size()) {
            err_msg = "Unexpected trailing characters after sparse feature object.";
            return false;
        }
        std::sort(f.idx.begin(), f.idx.end());
        f.dense.assign(kInputSize, 0.0f);
        for (uint16_t i : f.idx) {
            f.dense[i] = 1.0f;
        }
        f.is_dense = false;
        out = std::move(f);
        return true;
    }

    err_msg = "Features must be a JSON array [...] or object {\"indices\":[...]}.";
    return false;
}

float forward_scalar(const Model& m, const float dense_780[kInputSize]) noexcept {
    float h1[kHidden1Size];
    for (size_t i = 0; i < kHidden1Size; ++i) {
        const float* row = m.w1.data() + i * kInputSize;
        float sum = m.b1[i];
        for (size_t j = 0; j < kInputSize; ++j) {
            sum += row[j] * dense_780[j];
        }
        h1[i] = sum > 0.0f ? sum : 0.0f;
    }

    float h2[kHidden2Size];
    for (size_t i = 0; i < kHidden2Size; ++i) {
        const float* row = m.w2.data() + i * kHidden1Size;
        float sum = m.b2[i];
        for (size_t j = 0; j < kHidden1Size; ++j) {
            sum += row[j] * h1[j];
        }
        h2[i] = sum > 0.0f ? sum : 0.0f;
    }

    float out = m.b3;
    for (size_t j = 0; j < kHidden2Size; ++j) {
        out += m.w3[j] * h2[j];
    }
    return std::tanh(out);
}

float forward_sparse(const Model& m, const std::vector<uint16_t>& active_idx) noexcept {
    // Initialize h1 from bias b1 BEFORE adding active W1_T columns.
    float h1[kHidden1Size];
    for (size_t j = 0; j < kHidden1Size; ++j) {
        h1[j] = m.b1[j];
    }
    for (uint16_t idx : active_idx) {
        const float* row = m.w1_t.data() + static_cast<size_t>(idx) * kHidden1Size;
        for (size_t j = 0; j < kHidden1Size; ++j) {
            h1[j] += row[j];
        }
    }
    for (size_t j = 0; j < kHidden1Size; ++j) {
        if (h1[j] < 0.0f) {
            h1[j] = 0.0f;
        }
    }

    float h2[kHidden2Size];
    for (size_t i = 0; i < kHidden2Size; ++i) {
        const float* row = m.w2.data() + i * kHidden1Size;
        float sum = m.b2[i];
        for (size_t j = 0; j < kHidden1Size; ++j) {
            sum += row[j] * h1[j];
        }
        h2[i] = sum > 0.0f ? sum : 0.0f;
    }

    float out = m.b3;
    for (size_t j = 0; j < kHidden2Size; ++j) {
        out += m.w3[j] * h2[j];
    }
    return std::tanh(out);
}

float forward_avx2(const Model& m, const std::vector<uint16_t>& active_idx) noexcept {
#if CM_X86_64 && (defined(__GNUC__) || defined(__clang__))
    if (has_avx2_fma()) {
        return forward_avx2_impl(m, active_idx);
    }
#endif
    return forward_sparse(m, active_idx);
}

float forward(const Model& m, const Features& f, Backend resolved) noexcept {
    switch (resolved) {
        case Backend::Scalar:
            return forward_scalar(m, f.dense.data());
        case Backend::Sparse:
            return forward_sparse(m, f.idx);
        case Backend::Avx2:
        case Backend::Auto:
            return forward_avx2(m, f.idx);
    }
    return forward_sparse(m, f.idx);
}

}  // namespace cm_infer
