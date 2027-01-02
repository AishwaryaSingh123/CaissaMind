#pragma once

#include <cstddef>
#include <cstdint>
#include <string>
#include <vector>

namespace cm_infer {

constexpr char kMagic[4] = {'C', 'M', 'W', '1'};
constexpr uint32_t kVersion = 1;
constexpr uint32_t kInputSize = 780;
constexpr uint32_t kHidden1Size = 256;
constexpr uint32_t kHidden2Size = 32;
constexpr uint32_t kOutputSize = 1;
constexpr uint32_t kActivationId = 1;  // ReLU, ReLU, tanh
constexpr size_t kHeaderSize = 32;
constexpr size_t kExpectedFloats =
    static_cast<size_t>(kHidden1Size) * kInputSize + kHidden1Size +
    static_cast<size_t>(kHidden2Size) * kHidden1Size + kHidden2Size +
    static_cast<size_t>(kOutputSize) * kHidden2Size + kOutputSize;
constexpr size_t kExpectedFileSize = kHeaderSize + kExpectedFloats * sizeof(float);  // 832,804

enum class Backend {
    Auto,
    Scalar,
    Sparse,
    Avx2,
};

struct Model {
    std::vector<float> w1;    // [256, 780] row-major (for scalar baseline)
    std::vector<float> w1_t;  // [780, 256] row-major (for sparse & avx2)
    std::vector<float> b1;    // [256]
    std::vector<float> w2;    // [32, 256] row-major
    std::vector<float> b2;    // [32]
    std::vector<float> w3;    // [32]
    float b3 = 0.0f;
};

struct Features {
    std::vector<float> dense;    // always populated when parsed from dense input, or on demand
    std::vector<uint16_t> idx;   // active binary indices in [0, 779], sorted ascending
    bool is_dense = false;
};

const char* backend_name(Backend b) noexcept;
bool parse_backend(const std::string& text, Backend& out) noexcept;
bool has_avx2_fma() noexcept;
Backend resolve_backend(Backend requested) noexcept;

// Returns true on success; on failure sets err_msg and sets is_io_error=true for open/read errors.
bool load_cmw(const std::string& path, Model& out, std::string& err_msg, bool& is_io_error);

// Strict JSON parser: accepts either a 780-element array of strictly 0/1 (0.0/1.0),
// or {"indices":[...]} with unique integers in [0, 779].
bool parse_features_json(const std::string& json, Features& out, std::string& err_msg);

// Inference entry points.
float forward_scalar(const Model& m, const float dense_780[kInputSize]) noexcept;
float forward_sparse(const Model& m, const std::vector<uint16_t>& active_idx) noexcept;
float forward_avx2(const Model& m, const std::vector<uint16_t>& active_idx) noexcept;

// Unified dispatch (resolves Auto -> Avx2 if available else Sparse; never crashes without AVX2).
float forward(const Model& m, const Features& f, Backend resolved) noexcept;

}  // namespace cm_infer
