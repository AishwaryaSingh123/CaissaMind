#include "replay_window.hpp"

#include "sha256.hpp"

#include <cstring>
#include <stdexcept>
#include <utility>

namespace caissa::replay {

ReplayWindow::ReplayWindow(
    double window_seconds,
    std::size_t max_hashes,
    std::size_t max_entry_bytes,
    HashFn hash_fn)
    : window_seconds_(window_seconds),
      max_hashes_(max_hashes),
      max_entry_bytes_(max_entry_bytes),
      hash_fn_(hash_fn ? std::move(hash_fn) : HashFn(&sha256_hex)) {
    if (max_hashes_ == 0) {
        throw std::invalid_argument("max_hashes must be > 0");
    }
}

ReplayResult ReplayWindow::check(const std::uint8_t* payload, std::size_t len, double timestamp) {
    ReplayResult result;
    result.sha256 = hash_fn_(payload, len);

    const bool oversized = (len > max_entry_bytes_);
    result.oversized_payload = oversized;
    result.bytes_stored = !oversized;
    if (oversized) {
        ++stats_.oversized;
    }

    if (has_last_ts_ && timestamp < last_ts_) {
        saw_out_of_order_ = true;
    }
    if (!has_last_ts_ || timestamp > last_ts_) {
        has_last_ts_ = true;
        last_ts_ = timestamp;
    }

    // Step 1: Evict expired entries strictly matching Python's `now - t > window`.
    // Use O(1)-amortized front eviction while monotonic; full scan once out-of-order.
    bool was_expired = false;
    if (!saw_out_of_order_) {
        while (!order_.empty() && (timestamp - order_.front().first_seen_ts > window_seconds_)) {
            if (order_.front().sha256 == result.sha256) {
                was_expired = true;
            }
            index_.erase(order_.front().sha256);
            order_.pop_front();
            ++stats_.evictions_expired;
        }
    } else {
        for (auto it = order_.begin(); it != order_.end();) {
            if (timestamp - it->first_seen_ts > window_seconds_) {
                if (it->sha256 == result.sha256) {
                    was_expired = true;
                }
                index_.erase(it->sha256);
                it = order_.erase(it);
                ++stats_.evictions_expired;
            } else {
                ++it;
            }
        }
    }

    // Step 2: Full-table FIFO eviction BEFORE lookup (replay_attack_detector.py:71-72).
    while (order_.size() >= max_hashes_) {
        index_.erase(order_.front().sha256);
        order_.pop_front();
        ++stats_.evictions_full;
    }

    // Step 3: Lookup without refreshing timestamp or FIFO position (lines 74-109).
    const auto found = index_.find(result.sha256);
    if (found != index_.end()) {
        const Entry& existing = *found->second;
        if (existing.bytes_stored && !oversized) {
            const bool exact_match =
                (existing.payload.size() == len) &&
                (len == 0 || std::memcmp(existing.payload.data(), payload, len) == 0);
            if (exact_match) {
                result.is_replay = true;
                result.reason = "replay";
                ++stats_.replays;
            } else {
                result.is_replay = false;
                result.reason = "collision_not_replay";
                ++stats_.collisions;
            }
        } else {
            // At least one side exceeded max_entry_bytes_, so raw bytes cannot be compared.
            result.is_replay = true;
            result.reason = "replay_digest_only";
            ++stats_.replays;
        }
        return result;
    }

    // Step 4: Insert new entry at back (raw bytes only when not oversized).
    Entry entry;
    entry.sha256 = result.sha256;
    entry.first_seen_ts = timestamp;
    entry.bytes_stored = !oversized;
    if (!oversized && len > 0) {
        entry.payload.assign(payload, payload + len);
    }
    order_.push_back(std::move(entry));
    auto inserted_it = std::prev(order_.end());
    index_.emplace(inserted_it->sha256, inserted_it);

    result.is_replay = false;
    result.reason = was_expired ? "expired_then_new" : "new";
    return result;
}

}  // namespace caissa::replay
