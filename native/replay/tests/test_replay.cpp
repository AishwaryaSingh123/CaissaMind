#include "packet_parser.hpp"
#include "replay_window.hpp"

#include <cassert>
#include <cstdint>
#include <cstring>
#include <iostream>
#include <string>
#include <vector>

using caissa::replay::ParsedPacket;
using caissa::replay::ParseStatus;
using caissa::replay::ReplayWindow;

namespace {

std::vector<std::uint8_t> make_ipv4_tcp_frame(
    const std::string& payload,
    std::uint16_t ethertype = 0x0800,
    std::uint8_t ip_version_ihl = 0x45,
    std::uint16_t flags_frag = 0x0000,
    std::uint8_t protocol = 6,
    std::uint8_t tcp_data_offset_byte = 0x50,
    std::uint16_t override_total_len = 0) {
    const std::size_t ihl = static_cast<std::size_t>(ip_version_ihl & 0x0F) * 4;
    const std::size_t ip_hdr_len = (ihl >= 20) ? ihl : 20;
    const std::size_t tcp_off = static_cast<std::size_t>(tcp_data_offset_byte >> 4) * 4;
    const std::size_t tcp_hdr_len = (tcp_off >= 20) ? tcp_off : 20;
    const std::size_t total_len = ip_hdr_len + tcp_hdr_len + payload.size();

    std::vector<std::uint8_t> frame(14 + total_len, 0);
    frame[12] = static_cast<std::uint8_t>((ethertype >> 8) & 0xFF);
    frame[13] = static_cast<std::uint8_t>(ethertype & 0xFF);

    std::uint8_t* ip = frame.data() + 14;
    ip[0] = ip_version_ihl;
    const std::uint16_t wire_total_len =
        (override_total_len != 0) ? override_total_len : static_cast<std::uint16_t>(total_len);
    ip[2] = static_cast<std::uint8_t>((wire_total_len >> 8) & 0xFF);
    ip[3] = static_cast<std::uint8_t>(wire_total_len & 0xFF);
    ip[6] = static_cast<std::uint8_t>((flags_frag >> 8) & 0xFF);
    ip[7] = static_cast<std::uint8_t>(flags_frag & 0xFF);
    ip[9] = protocol;
    ip[12] = 192; ip[13] = 0; ip[14] = 2; ip[15] = 10;
    ip[16] = 127; ip[17] = 0; ip[18] = 0; ip[19] = 1;

    std::uint8_t* tcp = ip + ip_hdr_len;
    tcp[0] = 0xC3; tcp[1] = 0x50;  // 50000
    tcp[2] = 0x1F; tcp[3] = 0x40;  // 8000
    tcp[12] = tcp_data_offset_byte;

    if (!payload.empty()) {
        std::memcpy(tcp + tcp_hdr_len, payload.data(), payload.size());
    }
    return frame;
}

void test_parser_valid_and_skips() {
    auto ok = make_ipv4_tcp_frame("e4");
    ParsedPacket out;
    assert(caissa::replay::parse_ethernet_ipv4_tcp(ok.data(), ok.size(), out) == ParseStatus::Ok);
    assert(out.src_ip == "192.0.2.10");
    assert(out.dst_ip == "127.0.0.1");
    assert(out.src_port == 50000);
    assert(out.dst_port == 8000);
    assert(out.payload_len == 2);

    // Non-IPv4 (IPv6)
    auto v6 = make_ipv4_tcp_frame("e4", 0x86DD);
    assert(caissa::replay::parse_ethernet_ipv4_tcp(v6.data(), v6.size(), out) == ParseStatus::SkipNonIpv4);

    // IPv4 fragments (MF bit and non-zero offset)
    auto frag_mf = make_ipv4_tcp_frame("e4", 0x0800, 0x45, 0x2000);
    assert(caissa::replay::parse_ethernet_ipv4_tcp(frag_mf.data(), frag_mf.size(), out) == ParseStatus::SkipFragment);
    auto frag_off = make_ipv4_tcp_frame("e4", 0x0800, 0x45, 0x0001);
    assert(caissa::replay::parse_ethernet_ipv4_tcp(frag_off.data(), frag_off.size(), out) == ParseStatus::SkipFragment);

    // Non-TCP (UDP)
    auto udp = make_ipv4_tcp_frame("e4", 0x0800, 0x45, 0x0000, 17);
    assert(caissa::replay::parse_ethernet_ipv4_tcp(udp.data(), udp.size(), out) == ParseStatus::SkipNonTcp);

    // Empty TCP payload
    auto empty = make_ipv4_tcp_frame("");
    assert(caissa::replay::parse_ethernet_ipv4_tcp(empty.data(), empty.size(), out) == ParseStatus::SkipEmptyPayload);

    // Truncated / malformed
    assert(caissa::replay::parse_ethernet_ipv4_tcp(ok.data(), 10, out) == ParseStatus::MalformedTruncated);
    assert(caissa::replay::parse_ethernet_ipv4_tcp(ok.data(), 25, out) == ParseStatus::MalformedTruncated);
    assert(caissa::replay::parse_ethernet_ipv4_tcp(ok.data(), ok.size() - 1, out) == ParseStatus::MalformedTruncated);

    auto bad_ver = make_ipv4_tcp_frame("e4", 0x0800, 0x65);
    assert(caissa::replay::parse_ethernet_ipv4_tcp(bad_ver.data(), bad_ver.size(), out) == ParseStatus::MalformedHeader);

    auto bad_ihl = make_ipv4_tcp_frame("e4", 0x0800, 0x43);
    assert(caissa::replay::parse_ethernet_ipv4_tcp(bad_ihl.data(), bad_ihl.size(), out) == ParseStatus::MalformedHeader);

    auto bad_tot = make_ipv4_tcp_frame("e4", 0x0800, 0x45, 0x0000, 6, 0x50, 10);
    assert(caissa::replay::parse_ethernet_ipv4_tcp(bad_tot.data(), bad_tot.size(), out) == ParseStatus::MalformedHeader);

    auto bad_doff = make_ipv4_tcp_frame("e4", 0x0800, 0x45, 0x0000, 6, 0x30);
    assert(caissa::replay::parse_ethernet_ipv4_tcp(bad_doff.data(), bad_doff.size(), out) == ParseStatus::MalformedHeader);
}

void test_normal_replay_and_expiry_boundary() {
    ReplayWindow w(60.0, 100, 4096);
    const std::string msg = "move:e4";
    auto r1 = w.check(reinterpret_cast<const std::uint8_t*>(msg.data()), msg.size(), 100.0);
    assert(!r1.is_replay && r1.reason == "new");
    assert(r1.sha256.size() == 64);

    // Exact boundary dt == 60.0 is STILL active (Python: `now - t > window`).
    auto r2 = w.check(reinterpret_cast<const std::uint8_t*>(msg.data()), msg.size(), 160.0);
    assert(r2.is_replay && r2.reason == "replay");

    // Replay MUST NOT refresh timestamp — at 160.001 it must expire even though replayed at 160.0.
    auto r3 = w.check(reinterpret_cast<const std::uint8_t*>(msg.data()), msg.size(), 160.001);
    assert(!r3.is_replay && r3.reason == "expired_then_new");
}

void test_full_table_eviction_before_lookup_and_no_position_refresh() {
    // Table size 2: verify oldest entry is evicted BEFORE lookup (Python lines 71-72 before 74).
    ReplayWindow w(60.0, 2, 4096);
    const std::string a = "A";
    const std::string b = "B";
    const std::string c = "C";

    auto ra1 = w.check(reinterpret_cast<const std::uint8_t*>(a.data()), a.size(), 1.0);
    assert(!ra1.is_replay && ra1.reason == "new");
    auto rb1 = w.check(reinterpret_cast<const std::uint8_t*>(b.data()), b.size(), 2.0);
    assert(!rb1.is_replay && rb1.reason == "new");

    // Now table is FULL ([A, B]). Replaying A evicts A BEFORE lookup -> NOT a replay!
    auto ra2 = w.check(reinterpret_cast<const std::uint8_t*>(a.data()), a.size(), 3.0);
    assert(!ra2.is_replay && ra2.reason == "new");
    assert(w.stats().evictions_full == 1);

    // Table is now [B, A]; checking B evicts B BEFORE lookup -> NOT a replay.
    auto rb2 = w.check(reinterpret_cast<const std::uint8_t*>(b.data()), b.size(), 4.0);
    assert(!rb2.is_replay && rb2.reason == "new");
    assert(w.stats().evictions_full == 2);

    // Use size 3 to prove a replay match does NOT refresh FIFO position.
    ReplayWindow w3(60.0, 3, 4096);
    w3.check(reinterpret_cast<const std::uint8_t*>(a.data()), a.size(), 1.0);
    w3.check(reinterpret_cast<const std::uint8_t*>(b.data()), b.size(), 2.0);
    auto ra_rep = w3.check(reinterpret_cast<const std::uint8_t*>(a.data()), a.size(), 3.0);  // replay A; order stays [A, B]
    assert(ra_rep.is_replay && ra_rep.reason == "replay");
    auto rc1 = w3.check(reinterpret_cast<const std::uint8_t*>(c.data()), c.size(), 4.0);     // [A, B, C]
    assert(!rc1.is_replay && rc1.reason == "new");
    // Next check of A evicts front (A) before lookup -> NOT a replay (proves replay didn't move A to back).
    auto ra_after = w3.check(reinterpret_cast<const std::uint8_t*>(a.data()), a.size(), 5.0);
    assert(!ra_after.is_replay && ra_after.reason == "new");
}

void test_backwards_timestamps() {
    ReplayWindow w(60.0, 100, 4096);
    const std::string a = "first";
    const std::string b = "second";
    w.check(reinterpret_cast<const std::uint8_t*>(a.data()), a.size(), 100.0);
    // Timestamp jumps backwards: entry A must remain active (100 - 50 < 0, not > 60).
    auto rb = w.check(reinterpret_cast<const std::uint8_t*>(b.data()), b.size(), 50.0);
    assert(!rb.is_replay && rb.reason == "new");
    auto ra = w.check(reinterpret_cast<const std::uint8_t*>(a.data()), a.size(), 55.0);
    assert(ra.is_replay && ra.reason == "replay");
    // At t=111, B (t=50) IS expired (111 - 50 = 61 > 60), while A (t=100) is NOT!
    auto rb2 = w.check(reinterpret_cast<const std::uint8_t*>(b.data()), b.size(), 111.0);
    assert(!rb2.is_replay && rb2.reason == "expired_then_new");
    auto ra2 = w.check(reinterpret_cast<const std::uint8_t*>(a.data()), a.size(), 112.0);
    assert(ra2.is_replay && ra2.reason == "replay");
}

void test_collision_with_injected_hash() {
    auto constant_hash = [](const std::uint8_t*, std::size_t) {
        return std::string(64, 'a');
    };
    ReplayWindow w(60.0, 100, 4096, constant_hash);
    const std::string p1 = "payload-one";
    const std::string p2 = "payload-two";

    auto r1 = w.check(reinterpret_cast<const std::uint8_t*>(p1.data()), p1.size(), 1.0);
    assert(!r1.is_replay && r1.reason == "new");
    auto r2 = w.check(reinterpret_cast<const std::uint8_t*>(p2.data()), p2.size(), 2.0);
    assert(!r2.is_replay && r2.reason == "collision_not_replay");
    assert(w.stats().collisions == 1);
    auto r3 = w.check(reinterpret_cast<const std::uint8_t*>(p1.data()), p1.size(), 3.0);
    assert(r3.is_replay && r3.reason == "replay");
}

void test_oversized_payload_digest_only() {
    ReplayWindow w(60.0, 100, 16);
    const std::string big(32, 'X');
    auto r1 = w.check(reinterpret_cast<const std::uint8_t*>(big.data()), big.size(), 1.0);
    assert(!r1.is_replay && r1.reason == "new");
    assert(!r1.bytes_stored && r1.oversized_payload);
    auto r2 = w.check(reinterpret_cast<const std::uint8_t*>(big.data()), big.size(), 2.0);
    assert(r2.is_replay && r2.reason == "replay_digest_only");
    assert(w.stats().oversized == 2);
}

}  // namespace

int main() {
    test_parser_valid_and_skips();
    test_normal_replay_and_expiry_boundary();
    test_full_table_eviction_before_lookup_and_no_position_refresh();
    test_backwards_timestamps();
    test_collision_with_injected_hash();
    test_oversized_payload_digest_only();
    std::cout << "ALL test_replay checks passed.\n";
    return 0;
}
