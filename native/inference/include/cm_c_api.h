#pragma once

#include <stddef.h>
#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

/* Loads a CMW1 weight file into an opaque handle. Returns NULL on failure. */
void* cm_model_load(const char* path, char* err_buf, size_t err_buf_len);

/* Frees a handle returned by cm_model_load (safe on NULL). */
void cm_model_free(void* handle);

/* Returns 1 if CPU supports both AVX2 and FMA, 0 otherwise. */
int cm_model_has_avx2_fma(void);

/* Resolves requested backend ("auto"|"scalar"|"sparse"|"avx2") to actual name. */
const char* cm_model_resolve_backend(const char* requested);

/*
 * Evaluates a single position from sparse active feature indices in [0, 779].
 * Zero JSON parsing, zero allocations on the sparse/avx2 hot path.
 * Returns 0 on success, -1 on invalid arguments/indices/backend.
 */
int cm_model_eval_sparse(
    const void* handle,
    const uint16_t* indices,
    size_t count,
    const char* backend,
    float* out_score
);

#ifdef __cplusplus
}
#endif
