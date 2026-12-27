#include "packet_parser.hpp"
#include "replay_window.hpp"

#include <pcap/pcap.h>

#include <cerrno>
#include <cmath>
#include <cstdint>
#include <cstdlib>
#include <iomanip>
#include <iostream>
#include <string>

namespace {

using caissa::replay::ParsedPacket;
using caissa::replay::ParseStatus;
using caissa::replay::ReplayResult;
using caissa::replay::ReplayWindow;

void print_usage(const char* prog) {
    std::cerr << "Usage: " << prog
              << " --pcap <file> [--window 60] [--max-hashes 10000] [--max-entry-bytes 4096]\n";
}

bool parse_non_negative_double(const char* raw, double& out) {
    if (!raw || raw[0] == '\0') {
        return false;
    }
    errno = 0;
    char* end = nullptr;
    const double value = std::strtod(raw, &end);
    if (errno != 0 || end == raw || *end != '\0' || !std::isfinite(value) || value < 0.0) {
        return false;
    }
    out = value;
    return true;
}

bool parse_strict_size(const char* raw, std::size_t& out, bool allow_zero) {
    if (!raw || raw[0] == '\0' || raw[0] == '-' || raw[0] == '+') {
        return false;
    }
    errno = 0;
    char* end = nullptr;
    const unsigned long long value = std::strtoull(raw, &end, 10);
    if (errno != 0 || end == raw || *end != '\0') {
        return false;
    }
    if (!allow_zero && value == 0) {
        return false;
    }
    out = static_cast<std::size_t>(value);
    return true;
}

}  // namespace

int main(int argc, char** argv) {
    std::string pcap_path;
    double window_seconds = ReplayWindow::kDefaultWindowSeconds;
    std::size_t max_hashes = ReplayWindow::kDefaultMaxHashes;
    std::size_t max_entry_bytes = ReplayWindow::kDefaultMaxEntryBytes;

    for (int i = 1; i < argc; ++i) {
        const std::string arg = argv[i];
        if (arg == "--pcap" && i + 1 < argc) {
            pcap_path = argv[++i];
        } else if (arg == "--window" && i + 1 < argc) {
            if (!parse_non_negative_double(argv[++i], window_seconds)) {
                std::cerr << "{\"error\":\"invalid --window value\"}\n";
                return 2;
            }
        } else if (arg == "--max-hashes" && i + 1 < argc) {
            if (!parse_strict_size(argv[++i], max_hashes, false)) {
                std::cerr << "{\"error\":\"invalid --max-hashes value\"}\n";
                return 2;
            }
        } else if (arg == "--max-entry-bytes" && i + 1 < argc) {
            if (!parse_strict_size(argv[++i], max_entry_bytes, true)) {
                std::cerr << "{\"error\":\"invalid --max-entry-bytes value\"}\n";
                return 2;
            }
        } else {
            print_usage(argv[0]);
            return 2;
        }
    }

    if (pcap_path.empty() || max_hashes == 0 || window_seconds < 0.0) {
        print_usage(argv[0]);
        return 2;
    }

    char errbuf[PCAP_ERRBUF_SIZE] = {};
    pcap_t* handle = pcap_open_offline(pcap_path.c_str(), errbuf);
    if (!handle) {
        std::cerr << "{\"error\":\"failed to open pcap\"}\n";
        return 1;
    }

    if (pcap_datalink(handle) != DLT_EN10MB) {
        pcap_close(handle);
        std::cerr << "{\"error\":\"unsupported linktype; expected DLT_EN10MB (1)\"}\n";
        return 2;
    }

    ReplayWindow window(window_seconds, max_hashes, max_entry_bytes);
    std::uint64_t packets_total = 0;
    std::uint64_t packets_analyzed = 0;
    std::uint64_t packets_skipped = 0;

    std::cout << std::fixed << std::setprecision(6);

    pcap_pkthdr* header = nullptr;
    const u_char* packet_data = nullptr;
    int rc = 0;
    while ((rc = pcap_next_ex(handle, &header, &packet_data)) >= 0) {
        if (rc == 0) {
            continue;
        }
        const std::uint64_t idx = packets_total++;
        ParsedPacket parsed;
        const ParseStatus status =
            caissa::replay::parse_ethernet_ipv4_tcp(packet_data, header->caplen, parsed);
        if (status != ParseStatus::Ok) {
            ++packets_skipped;
            continue;
        }

        const double ts = static_cast<double>(header->ts.tv_sec) +
                          static_cast<double>(header->ts.tv_usec) / 1e6;
        const ReplayResult res = window.check(parsed.payload, parsed.payload_len, ts);
        ++packets_analyzed;

        std::cout << "{\"index\":" << idx
                  << ",\"ts\":" << ts
                  << ",\"src_ip\":\"" << parsed.src_ip << "\""
                  << ",\"dst_ip\":\"" << parsed.dst_ip << "\""
                  << ",\"src_port\":" << parsed.src_port
                  << ",\"dst_port\":" << parsed.dst_port
                  << ",\"payload_len\":" << parsed.payload_len
                  << ",\"sha256\":\"" << res.sha256 << "\""
                  << ",\"is_replay\":" << (res.is_replay ? "true" : "false")
                  << ",\"reason\":\"" << res.reason << "\""
                  << ",\"bytes_stored\":" << (res.bytes_stored ? "true" : "false")
                  << ",\"oversized_payload\":" << (res.oversized_payload ? "true" : "false")
                  << "}\n";
    }

    const bool read_error = (rc == PCAP_ERROR);
    pcap_close(handle);

    const auto& st = window.stats();
    std::cerr << "{\"packets_total\":" << packets_total
              << ",\"packets_analyzed\":" << packets_analyzed
              << ",\"packets_skipped\":" << packets_skipped
              << ",\"replays\":" << st.replays
              << ",\"evictions_expired\":" << st.evictions_expired
              << ",\"evictions_full\":" << st.evictions_full
              << ",\"collisions\":" << st.collisions
              << ",\"oversized\":" << st.oversized
              << "}\n";

    return read_error ? 1 : 0;
}
