#pragma once

#include <cstddef>
#include <cstdint>
#include <functional>
#include <list>
#include <string>
#include <unordered_map>
#include <vector>

namespace caissa::replay {

using HashFn = std::function<std::string(const std::uint8_t*, std::size_t)>;

struct ReplayResult {
    std::string sha256;
    bool is_replay = false;
    std::string reason;  // "new", "replay", "replay_digest_only", "collision_not_replay", "expired_then_new"
    bool bytes_stored = false;
    bool oversized_payload = false;
};

struct ReplayStats {
    std::uint64_t replays = 0;
    std::uint64_t evictions_expired = 0;
    std::uint64_t evictions_full = 0;
    std::uint64_t collisions = 0;
    std::uint64_t oversized = 0;
};

// Exact mirror of Python's OrderedDict sliding window with optional byte comparison.
// Matches security/anomaly/replay_attack_detector.py:62-112:
//   - Evicts expired entries (ts - first_seen_ts > window_seconds) BEFORE lookup.
//   - Evicts oldest entries while size >= max_hashes BEFORE lookup.
//   - Does NOT refresh timestamp or FIFO position on replay match.
//   - Safely keeps entries when timestamps go backwards (full scan once out-of-order).
class ReplayWindow {
public:
    static constexpr std::size_t kDefaultMaxHashes = 10000;
    static constexpr std::size_t kDefaultMaxEntryBytes = 4096;
    static constexpr double kDefaultWindowSeconds = 60.0;

    ReplayWindow(
        double window_seconds = kDefaultWindowSeconds,
        std::size_t max_hashes = kDefaultMaxHashes,
        std::size_t max_entry_bytes = kDefaultMaxEntryBytes,
        HashFn hash_fn = {});

    ReplayResult check(const std::uint8_t* payload, std::size_t len, double timestamp);

    std::size_t size() const noexcept { return order_.size(); }
    const ReplayStats& stats() const noexcept { return stats_; }

private:
    struct Entry {
        std::string sha256;
        double first_seen_ts = 0.0;
        bool bytes_stored = false;
        std::vector<std::uint8_t> payload;
    };

    double window_seconds_;
    std::size_t max_hashes_;
    std::size_t max_entry_bytes_;
    HashFn hash_fn_;

    std::list<Entry> order_;
    std::unordered_map<std::string, std::list<Entry>::iterator> index_;

    bool has_last_ts_ = false;
    double last_ts_ = 0.0;
    bool saw_out_of_order_ = false;
    ReplayStats stats_{};
};

}  // namespace caissa::replay
