#pragma once

#include <cstddef>
#include <cstdint>
#include <string>

namespace caissa::replay {

// Returns the lowercase 64-character hex SHA-256 digest computed via OpenSSL EVP.
std::string sha256_hex(const std::uint8_t* data, std::size_t len);

}  // namespace caissa::replay
