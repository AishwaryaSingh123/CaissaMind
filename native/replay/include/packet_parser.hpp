#pragma once

#include <cstddef>
#include <cstdint>
#include <string>

namespace caissa::replay {

enum class ParseStatus {
    Ok,
    SkipNonIpv4,
    SkipFragment,
    SkipNonTcp,
    SkipEmptyPayload,
    MalformedTruncated,
    MalformedHeader,
};

struct ParsedPacket {
    std::string src_ip;
    std::string dst_ip;
    std::uint16_t src_port = 0;
    std::uint16_t dst_port = 0;
    const std::uint8_t* payload = nullptr;
    std::size_t payload_len = 0;
};

// Strictly bounds-checked Ethernet (DLT_EN10MB) -> IPv4 -> TCP payload parser.
// Never reads past frame_len and skips IPv4 fragments (MF bit or offset != 0).
ParseStatus parse_ethernet_ipv4_tcp(
    const std::uint8_t* frame,
    std::size_t frame_len,
    ParsedPacket& out);

}  // namespace caissa::replay
