#include "cm_c_api.h"
#include "cm_inference.hpp"

#include <algorithm>
#include <array>
#include <cstdio>
#include <cstring>
#include <string>
#include <vector>

namespace {

void copy_err(const std::string& msg, char* buf, size_t len) noexcept {
    if (!buf || len == 0) {
        return;
    }
    const size_t n = std::min(msg.size(), len - 1);
    std::memcpy(buf, msg.data(), n);
    buf[n] = '\0';
}

}  // namespace

extern "C" {

void* cm_model_load(const char* path, char* err_buf, size_t err_buf_len) {
    if (!path || path[0] == '\0') {
        copy_err("Empty model path.", err_buf, err_buf_len);
        return nullptr;
    }
    auto* model = new (std::nothrow) cm_infer::Model();
    if (!model) {
        copy_err("Out of memory.", err_buf, err_buf_len);
        return nullptr;
    }
    std::string err;
    bool is_io_error = false;
    if (!cm_infer::load_cmw(path, *model, err, is_io_error)) {
        copy_err(err, err_buf, err_buf_len);
        delete model;
        return nullptr;
    }
    return model;
}

void cm_model_free(void* handle) {
    delete static_cast<cm_infer::Model*>(handle);
}

int cm_model_has_avx2_fma(void) {
    return cm_infer::has_avx2_fma() ? 1 : 0;
}

const char* cm_model_resolve_backend(const char* requested) {
    cm_infer::Backend b = cm_infer::Backend::Auto;
    if (requested && requested[0] != '\0') {
        if (!cm_infer::parse_backend(requested, b)) {
            return "invalid";
        }
    }
    return cm_infer::backend_name(cm_infer::resolve_backend(b));
}

int cm_model_eval_sparse(
    const void* handle,
    const uint16_t* indices,
    size_t count,
    const char* backend,
    float* out_score
) {
    if (!handle || !out_score) {
        return -1;
    }
    if (count > 0 && !indices) {
        return -1;
    }
    if (count > cm_infer::kInputSize) {
        return -1;
    }

    cm_infer::Backend req = cm_infer::Backend::Auto;
    if (backend && backend[0] != '\0') {
        if (!cm_infer::parse_backend(backend, req)) {
            return -1;
        }
    }
    const cm_infer::Backend resolved = cm_infer::resolve_backend(req);
    const auto* model = static_cast<const cm_infer::Model*>(handle);

    std::array<bool, cm_infer::kInputSize> seen{};
    std::vector<uint16_t> active;
    active.reserve(count);
    for (size_t i = 0; i < count; ++i) {
        const uint16_t idx = indices[i];
        if (idx >= cm_infer::kInputSize || seen[idx]) {
            return -1;
        }
        seen[idx] = true;
        active.push_back(idx);
    }

    if (resolved == cm_infer::Backend::Scalar) {
        float dense[cm_infer::kInputSize] = {};
        for (uint16_t idx : active) {
            dense[idx] = 1.0f;
        }
        *out_score = cm_infer::forward_scalar(*model, dense);
    } else if (resolved == cm_infer::Backend::Sparse) {
        *out_score = cm_infer::forward_sparse(*model, active);
    } else {
        *out_score = cm_infer::forward_avx2(*model, active);
    }
    return 0;
}

}  // extern "C"
