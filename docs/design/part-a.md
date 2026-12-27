# Part A Design — C++17 Offline TCP Replay Detector

Branch: `feat/cpp-replay-detector`
Status: **APPROVED FOR CODING (revised per review)**
Owner folder: `native/replay/` (CI: `.github/workflows/ci-replay.yml`, tests: `tests/native/test_replay_*.py`)
Shared contract: [contracts.md](./contracts.md)

---

## 1. Goal & Scope
Build a small, readable C++17 offline `.pcap` replay detector matching Python's [replay_attack_detector.py](../../security/anomaly/replay_attack_detector.py) rule.

**In scope:**
- Offline `.pcap` file reading via `libpcap` (`pcap_open_offline`, `pcap_next_ex`, linktype `DLT_EN10MB = 1`).
- Ethernet → IPv4 → TCP header parsing with strict bounds checks on every length and offset.
- **Skipping IPv4 fragments** (required): packets with `MF` (More Fragments, `0x2000`) or non-zero fragment offset (`0x1FFF`) are skipped and counted as `packets_skipped`.
- Non-empty TCP payload hashing using **OpenSSL SHA-256** (`libcrypto`, `EVP` API) with bounded sliding window (`MAX_HASHES = 10000`, `REPLAY_WINDOW_SECONDS = 60`).
- Collision safety in C++: byte-for-byte payload comparison after SHA-256 match, with `MAX_PAYLOAD_BYTES_PER_ENTRY = 4096` (bounded worst case `10000 × 4096 = 40,960,000` bytes ≈ 39.06 MiB; no separate `MAX_STORED_BYTES` cap so C++ never evicts entries Python would keep).
- JSON Lines output to stdout (one object per analyzed packet) + final summary JSON on stderr.
- Python wrapper integration behind `REPLAY_ENGINE=cpp` (`python` remains default and automatic fallback).
- Profiling (`perf`/`callgrind`) and optional x86 CRC32 pre-filter **only after** measuring baseline median of 5 runs, with runtime CPUID detection and portable fallback.

**Out of scope:**
- No TCP stream reassembly, no IPv6, no VLAN stacking beyond skipping non-`0x0800` EtherType, no live packet capture, no TLS decryption.

---

## 2. Exact Python Parity Notes (Verified Line Citations)
From [replay_attack_detector.py](../../security/anomaly/replay_attack_detector.py):
- **Storage (lines `40, 60, 111`):** Python stores only `sha256_hex -> first_seen_ts` in `OrderedDict[str, float]`.
- **(a) Full-table eviction order (lines `62–72` before `74`):** Python evicts expired entries, **then** evicts oldest entries while `len(self._seen) >= MAX_HASHES`, **before** looking up `msg_hash`. Thus, replaying the oldest entry when the table is full evicts it first and reports `is_replay = False`. C++ matches this exact order.
- **(b) Replay match refresh (lines `74–109`):** A replay match returns immediately without calling `move_to_end` and without updating `first_seen_ts`. C++ does **not** refresh timestamp or FIFO position on a replay match.
- **(c) Backwards timestamps (lines `63–68`):** Python scans **all** entries (`[h for h, t in self._seen.items() if now - t > REPLAY_WINDOW_SECONDS]`). When `now < t`, `now - t` is negative (not `> REPLAY_WINDOW_SECONDS`), so entries are kept untouched. C++ tracks `last_ts_` (monotonic fast path) and performs a full scan whenever `ts < last_ts_`, matching Python exactly.

---

## 3. Architecture & File Layout (`native/replay/`)
```text
native/replay/
├── CMakeLists.txt           # C++17, links libpcap + OpenSSL::Crypto, ASan/UBSan option
├── include/
│   ├── packet_parser.hpp    # Pure bounds-checked Ethernet/IPv4/TCP parser (no libpcap dependency)
│   ├── replay_window.hpp    # std::list<Entry> + std::unordered_map iterator index (exact OrderedDict mirror)
│   └── sha256.hpp           # OpenSSL EVP SHA-256 wrapper (lowercase 64-hex output)
├── src/
│   ├── packet_parser.cpp
│   ├── replay_window.cpp
│   ├── sha256.cpp
│   └── main.cpp             # CLI: --pcap <file> [--window 60] [--max-hashes 10000] [--max-entry-bytes 4096]
└── tests/
    └── test_replay.cpp      # CTest executable: parser bounds, replay rule, expiry, collision, caps, oversized
```

Fixed choices:
- **Data structure:** `std::list<Entry>` + `std::unordered_map<std::string, std::list<Entry>::iterator>` (O(1) lookup, O(1) FIFO eviction, direct mirror of Python `OrderedDict`).
- **SHA-256 library:** OpenSSL (`OpenSSL::Crypto`, EVP API). No custom SHA-256 implementation.
- **Reason values (exact match to [contracts.md](./contracts.md)):** `"new"`, `"replay"`, `"replay_digest_only"`, `"collision_not_replay"`, `"expired_then_new"`.

---

## 4. `PacketView` Validation Order
All unsigned arithmetic; check remaining length before every field read:
1. `caplen >= 14` (Ethernet). Check `ethertype == 0x0800` (IPv4); else skip.
2. `caplen >= 14 + 20`. Check `version == 4` and `ihl = (b & 0x0F) * 4 >= 20`.
3. Read IPv4 `total_len` (must satisfy `total_len >= ihl` and `14 + total_len <= caplen`).
4. **Check IPv4 fragmentation:** `flags_frag = ntohs(ip[6..7])`. If `(flags_frag & 0x3FFF) != 0` (MF bit or non-zero fragment offset), **skip** and increment `packets_skipped`.
5. Check `protocol == 6` (TCP); else skip.
6. Verify `tcp_segment_len = total_len - ihl >= 20`. Read `data_offset = (tcp[12] >> 4) * 4` (must satisfy `20 <= data_offset <= tcp_segment_len`).
7. `payload_len = tcp_segment_len - data_offset`. If `payload_len == 0`, skip.

---

## 5. `ReplayWindow::check(payload, len, ts)` Exact Step Order
1. Compute `sha256_hex = hash_fn_(payload, len)` (OpenSSL SHA-256 by default; injectable for deterministic collision unit test).
2. `oversized = (len > max_payload_bytes_per_entry_)`. If oversized, increment `oversized_`.
3. **Evict expired entries** (`ts - entry.first_seen_ts > window_seconds_`):
   - If `ts >= last_ts_` (monotonic fast path): pop from front while `!list_.empty() && (ts - list_.front().first_seen_ts > window_seconds_)`.
   - Else (timestamps went backwards): scan entire `list_` and erase only entries where `ts - entry.first_seen_ts > window_seconds_`.
   - Track whether `sha256_hex` was evicted during this step (`was_expired`).
   - Update `last_ts_ = ts` (only if `ts > last_ts_` or first packet — keep high-water mark so subsequent packets stay consistent).
4. **Enforce `MAX_HASHES` BEFORE lookup** (matches Python lines `71–72`):
   - While `list_.size() >= max_hashes_`, pop front (`evictions_full_++`).
5. **Lookup `sha256_hex` in `index_`:**
   - **Found:**
     - Do **not** refresh `first_seen_ts` or move entry in `list_` (matches Python lines `74–109`).
     - If both stored and current have `bytes_stored`: byte-compare (`len == entry.payload.size() && memcmp == 0`). Match → `is_replay = true, reason = "replay"`. Mismatch → `is_replay = false, reason = "collision_not_replay", collisions_++` (do not overwrite existing entry).
     - Else (at least one oversized): `is_replay = true, reason = "replay_digest_only"`.
   - **Not found:**
     - Push new entry to back of `list_` (storing raw bytes only if `!oversized`) and insert into `index_`.
     - Return `is_replay = false, reason = was_expired ? "expired_then_new" : "new"`.

---

## 6. Interfaces
### CLI
```text
replay_detector --pcap <path> [--window 60] [--max-hashes 10000] [--max-entry-bytes 4096]
```
- **stdout:** JSON Lines (`index`, `ts`, `src_ip`, `dst_ip`, `src_port`, `dst_port`, `payload_len`, `sha256`, `is_replay`, `reason`, `bytes_stored`, `oversized_payload`).
- **stderr:** Summary JSON (`packets_total`, `packets_analyzed`, `packets_skipped`, `replays`, `evictions_expired`, `evictions_full`, `collisions`, `oversized`).
- **Exit codes:** `0` success, `1` I/O or libpcap error, `2` invalid CLI args or unsupported linktype.

---

## 7. Test Plan (Including Parity Requirements)
All `.pcap` fixtures are generated at runtime in tests (never committed).
1. **Normal replay:** Two identical TCP payloads inside window → `"new"`, `"replay"`.
2. **Hash collision (injected hash):** Same hash, different bytes → `"collision_not_replay"`, `is_replay = false`.
3. **Expiry boundary:** `dt == 60.0` → `"replay"`; `dt == 60.001` → `"expired_then_new"`.
4. **Full-table eviction before lookup:** Fill `MAX_HASHES`, replay the **oldest** entry → evicted before lookup, returns `"new"` (`is_replay = false`).
5. **Replay does not refresh timestamp or position:** Replay entry A at `t=30`, then fill table (or advance to `t=60.001`) → A still expires at `t=60.001` and is evicted first on FIFO.
6. **Backwards timestamps:** Insert at `t=100`, check at `t=50` → entry stays active and is NOT deleted.
7. **Oversized payload (`> 4096` B):** `bytes_stored = false`, `oversized_payload = true`, second copy emits `"replay_digest_only"`, `is_replay = true`.
8. **IPv4 fragments & malformed/truncated packets:** MF flag set, non-zero fragment offset, `caplen < 14`, bad IP version, `ihl < 20`, `total_len > caplen`, `total_len < ihl`, `data_offset < 20`, UDP/IPv6/empty payload → skipped cleanly, zero crashes.
9. **Sanitizers:** Build & run `test_replay` with `-fsanitize=address,undefined -fno-omit-frame-pointer`.
10. **Python ↔ C++ parity (`tests/native/test_replay_parity.py`):** Generated `.pcap` covering normal replays, **full table**, **expiry boundary**, **backwards timestamps**, and **large payloads (`> 4096` B)**; feed identical pcap timestamps into both detectors and assert identical `is_replay` and `sha256` for **every single packet**.
