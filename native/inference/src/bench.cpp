#include "cm_inference.hpp"

#include <algorithm>
#include <cerrno>
#include <chrono>
#include <cstdio>
#include <cstdlib>
#include <fstream>
#include <iostream>
#include <limits>
#include <string>
#include <vector>

namespace {

bool parse_int_arg(const char* text, int& out) noexcept {
    if (!text || text[0] == '\0') {
        return false;
    }
    errno = 0;
    char* endptr = nullptr;
    const long val = std::strtol(text, &endptr, 10);
    if (errno != 0 || endptr == text || *endptr != '\0' ||
        val < std::numeric_limits<int>::min() || val > std::numeric_limits<int>::max()) {
        return false;
    }
    out = static_cast<int>(val);
    return true;
}

double percentile(std::vector<double> vals, double p) {
    if (vals.empty()) {
        return 0.0;
    }
    std::sort(vals.begin(), vals.end());
    const double idx = p * static_cast<double>(vals.size() - 1);
    const size_t lo = static_cast<size_t>(idx);
    const size_t hi = std::min(lo + 1, vals.size() - 1);
    const double frac = idx - static_cast<double>(lo);
    return vals[lo] * (1.0 - frac) + vals[hi] * frac;
}

}  // namespace

int main(int argc, char** argv) {
    std::string weights_path;
    std::string jsonl_indices_path;
    int runs = 5;
    int warmup = 1;

    for (int i = 1; i < argc; ++i) {
        std::string arg = argv[i];
        if (arg == "--weights" && i + 1 < argc) {
            weights_path = argv[++i];
        } else if (arg == "--inputs" && i + 1 < argc) {
            jsonl_indices_path = argv[++i];
        } else if (arg == "--runs" && i + 1 < argc) {
            if (!parse_int_arg(argv[++i], runs)) {
                std::cerr << "Invalid integer for --runs\n";
                return 2;
            }
        } else if (arg == "--warmup" && i + 1 < argc) {
            if (!parse_int_arg(argv[++i], warmup)) {
                std::cerr << "Invalid integer for --warmup\n";
                return 2;
            }
        } else {
            std::cerr << "Unknown arg: " << arg << "\n";
            return 2;
        }
    }
    if (weights_path.empty() || jsonl_indices_path.empty() || runs <= 0 || warmup < 0) {
        std::cerr << "Usage: cm_bench --weights <path.cmw> --inputs <jsonl_indices> [--runs 5] [--warmup 1]\n";
        return 2;
    }

    cm_infer::Model model;
    std::string err;
    bool is_io_error = false;
    if (!cm_infer::load_cmw(weights_path, model, err, is_io_error)) {
        std::cerr << "Error loading weights: " << err << "\n";
        return is_io_error ? 1 : 2;
    }

    // Pre-parse ALL feature vectors into memory BEFORE timing (zero JSON parsing in timed loop).
    std::ifstream fh(jsonl_indices_path);
    if (!fh.is_open()) {
        std::cerr << "Failed to open inputs: " << jsonl_indices_path << "\n";
        return 1;
    }
    std::vector<cm_infer::Features> inputs;
    std::string line;
    while (std::getline(fh, line)) {
        if (line.empty()) {
            continue;
        }
        cm_infer::Features f;
        if (!cm_infer::parse_features_json(line, f, err)) {
            std::cerr << "Bad input line: " << err << "\n";
            return 2;
        }
        inputs.push_back(std::move(f));
    }
    if (inputs.empty()) {
        std::cerr << "No input positions loaded.\n";
        return 2;
    }

    const std::vector<cm_infer::Backend> backends = {
        cm_infer::Backend::Scalar,
        cm_infer::Backend::Sparse,
        cm_infer::Backend::Avx2,
    };

    std::printf("{\"positions\":%zu,\"runs\":%d,\"warmup\":%d,\"has_avx2_fma\":%s,\"results\":[",
                inputs.size(), runs, warmup, cm_infer::has_avx2_fma() ? "true" : "false");

    for (size_t bi = 0; bi < backends.size(); ++bi) {
        const cm_infer::Backend resolved = cm_infer::resolve_backend(backends[bi]);
        volatile float sink = 0.0f;
        double checksum = 0.0;

        for (int w = 0; w < warmup; ++w) {
            for (const auto& f : inputs) {
                sink = cm_infer::forward(model, f, resolved);
            }
        }

        std::vector<double> run_us_per_pos;
        run_us_per_pos.reserve(static_cast<size_t>(runs));
        for (int r = 0; r < runs; ++r) {
            checksum = 0.0;
            const auto t0 = std::chrono::steady_clock::now();
            for (const auto& f : inputs) {
                const float y = cm_infer::forward(model, f, resolved);
                checksum += static_cast<double>(y);
            }
            const auto t1 = std::chrono::steady_clock::now();
            const double total_us =
                std::chrono::duration<double, std::micro>(t1 - t0).count();
            run_us_per_pos.push_back(total_us / static_cast<double>(inputs.size()));
        }
        (void)sink;

        const double med = percentile(run_us_per_pos, 0.50);
        const double p95 = percentile(run_us_per_pos, 0.95);
        std::printf("%s{\"requested\":\"%s\",\"actual\":\"%s\",\"median_us\":%.4f,\"p95_us\":%.4f,\"checksum\":%.9g}",
                    bi > 0 ? "," : "", cm_infer::backend_name(backends[bi]),
                    cm_infer::backend_name(resolved), med, p95, checksum);
    }
    std::printf("]}\n");
    return 0;
}
