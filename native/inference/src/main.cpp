#include "cm_inference.hpp"

#include <chrono>
#include <cstdio>
#include <iostream>
#include <sstream>
#include <string>

namespace {

void emit_result(float score, cm_infer::Backend backend, double elapsed_us) {
    // 9 significant digits per design spec so parity checks preserve full float32 precision.
    std::printf("{\"score_norm\":%.9g,\"backend\":\"%s\",\"elapsed_us\":%.3f}\n",
                static_cast<double>(score), cm_infer::backend_name(backend), elapsed_us);
}

std::string read_all_stdin() {
    std::ostringstream oss;
    oss << std::cin.rdbuf();
    return oss.str();
}

}  // namespace

int main(int argc, char** argv) {
    std::string weights_path;
    std::string features_arg;
    std::string backend_arg = "auto";
    bool batch_stdin = false;

    for (int i = 1; i < argc; ++i) {
        std::string arg = argv[i];
        if (arg == "--weights" && i + 1 < argc) {
            weights_path = argv[++i];
        } else if (arg == "--features" && i + 1 < argc) {
            features_arg = argv[++i];
        } else if (arg == "--backend" && i + 1 < argc) {
            backend_arg = argv[++i];
        } else if (arg == "--batch-stdin") {
            batch_stdin = true;
        } else {
            std::cerr << "Invalid or incomplete argument: " << arg << "\n";
            return 2;
        }
    }

    if (weights_path.empty() || (!batch_stdin && features_arg.empty()) ||
        (batch_stdin && !features_arg.empty())) {
        std::cerr << "Usage: cm_infer --weights <path.cmw> (--features <json|stdin|-> | --batch-stdin) "
                     "[--backend auto|scalar|sparse|avx2]\n";
        return 2;
    }

    cm_infer::Backend req_backend = cm_infer::Backend::Auto;
    if (!cm_infer::parse_backend(backend_arg, req_backend)) {
        std::cerr << "Unknown backend: " << backend_arg << "\n";
        return 2;
    }
    const cm_infer::Backend resolved = cm_infer::resolve_backend(req_backend);

    cm_infer::Model model;
    std::string err;
    bool is_io_error = false;
    if (!cm_infer::load_cmw(weights_path, model, err, is_io_error)) {
        std::cerr << "Error loading weights: " << err << "\n";
        return is_io_error ? 1 : 2;
    }

    if (batch_stdin) {
        std::string line;
        while (std::getline(std::cin, line)) {
            if (line.empty()) {
                continue;
            }
            cm_infer::Features f;
            if (!cm_infer::parse_features_json(line, f, err)) {
                std::cerr << "Invalid features: " << err << "\n";
                return 2;
            }
            const auto t0 = std::chrono::steady_clock::now();
            const float score = cm_infer::forward(model, f, resolved);
            const auto t1 = std::chrono::steady_clock::now();
            const double us =
                std::chrono::duration<double, std::micro>(t1 - t0).count();
            emit_result(score, resolved, us);
        }
        return 0;
    }

    std::string json = features_arg;
    if (features_arg == "stdin" || features_arg == "-") {
        json = read_all_stdin();
    }
    cm_infer::Features f;
    if (!cm_infer::parse_features_json(json, f, err)) {
        std::cerr << "Invalid features: " << err << "\n";
        return 2;
    }

    const auto t0 = std::chrono::steady_clock::now();
    const float score = cm_infer::forward(model, f, resolved);
    const auto t1 = std::chrono::steady_clock::now();
    const double us = std::chrono::duration<double, std::micro>(t1 - t0).count();
    emit_result(score, resolved, us);
    return 0;
}
