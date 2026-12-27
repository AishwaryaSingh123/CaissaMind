#include "packet_parser.hpp"

#include <sstream>

namespace caissa::replay {

namespace {

constexpr std::size_t kEthHeaderLen = 14;
constexpr std::size_t kMinIpv4HeaderLen = 20;
constexpr std::size_t kMinTcpHeaderLen = 20;
constexpr std::uint16_t kEtherTypeIpv4 = 0x0800;
constexpr std::uint8_t kIpProtoTcp = 6;
constexpr std::uint16_t kIpv4FragMask = 0x3FFF;  // MF (0x2000) | 13-bit offset (0x1FFF)

std::uint16_t read_be16(const std::uint8_t* p) {
    return static_cast<std::uint16_t>((static_cast<std::uint16_t>(p[0]) << 8) | p[1]);
}

std::string format_ipv4(const std::uint8_t* p) {
    std::ostringstream oss;
    oss << static_cast<unsigned>(p[0]) << '.'
        << static_cast<unsigned>(p[1]) << '.'
        << static_cast<unsigned>(p[2]) << '.'
        << static_cast<unsigned>(p[3]);
    return oss.str();
}

}  // namespace

ParseStatus parse_ethernet_ipv4_tcp(
    const std::uint8_t* frame,
    std::size_t frame_len,
    ParsedPacket& out) {
    out = ParsedPacket{};

    if (!frame || frame_len < kEthHeaderLen) {
        return ParseStatus::MalformedTruncated;
    }

    const std::uint16_t ethertype = read_be16(frame + 12);
    if (ethertype != kEtherTypeIpv4) {
        return ParseStatus::SkipNonIpv4;
    }

    const std::size_t ip_offset = kEthHeaderLen;
    if (frame_len - ip_offset < kMinIpv4HeaderLen) {
        return ParseStatus::MalformedTruncated;
    }

    const std::uint8_t* ip = frame + ip_offset;
    const std::uint8_t version = static_cast<std::uint8_t>(ip[0] >> 4);
    const std::size_t ihl = static_cast<std::size_t>(ip[0] & 0x0F) * 4;
    if (version != 4 || ihl < kMinIpv4HeaderLen) {
        return ParseStatus::MalformedHeader;
    }

    const std::size_t total_len = read_be16(ip + 2);
    if (total_len < ihl) {
        return ParseStatus::MalformedHeader;
    }
    if (total_len > frame_len - ip_offset) {
        return ParseStatus::MalformedTruncated;
    }

    const std::uint16_t flags_frag = read_be16(ip + 6);
    if ((flags_frag & kIpv4FragMask) != 0) {
        return ParseStatus::SkipFragment;
    }

    const std::uint8_t protocol = ip[9];
    if (protocol != kIpProtoTcp) {
        return ParseStatus::SkipNonTcp;
    }

    const std::size_t tcp_offset = ip_offset + ihl;
    const std::size_t tcp_seg_len = total_len - ihl;
    if (tcp_seg_len < kMinTcpHeaderLen) {
        return ParseStatus::MalformedTruncated;
    }

    const std::uint8_t* tcp = frame + tcp_offset;
    const std::size_t data_offset = static_cast<std::size_t>((tcp[12] >> 4) & 0x0F) * 4;
    if (data_offset < kMinTcpHeaderLen || data_offset > tcp_seg_len) {
        return ParseStatus::MalformedHeader;
    }

    const std::size_t payload_len = tcp_seg_len - data_offset;
    if (payload_len == 0) {
        return ParseStatus::SkipEmptyPayload;
    }

    out.src_ip = format_ipv4(ip + 12);
    out.dst_ip = format_ipv4(ip + 16);
    out.src_port = read_be16(tcp);
    out.dst_port = read_be16(tcp + 2);
    out.payload = tcp + data_offset;
    out.payload_len = payload_len;
    return ParseStatus::Ok;
}

}  // namespace caissa::replay
