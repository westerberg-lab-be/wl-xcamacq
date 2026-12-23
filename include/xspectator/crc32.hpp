#pragma once

// CRC-32 as zlib computes it (`zlib.crc32` in Python): the reflected polynomial 0xEDB88320, starting from all ones and
// inverted at the end. Written once here; the signals message's table id uses it, and so do the video files' sums.
// Written from the polynomial, by the usual table method; checked against the standard check value and against
// Python's zlib in the tests.

#include <array>
#include <cstddef>
#include <cstdint>
#include <span>
#include <string_view>

namespace xspectator {

namespace detail {
inline constexpr std::array<std::uint32_t, 256> crc32_table = [] {
  std::array<std::uint32_t, 256> table{};
  for (std::uint32_t n = 0; n < 256; ++n) {
    std::uint32_t c = n;
    for (int k = 0; k < 8; ++k) c = (c & 1u) ? 0xEDB88320u ^ (c >> 1) : c >> 1;
    table[n] = c;
  }
  return table;
}();
}  // namespace detail

/// The CRC-32 of `bytes`, carried on from `crc`, the CRC of what came before them (0 for nothing), as zlib's
/// `crc32(crc, buf, len)`: `crc32(b, crc32(a)) == crc32(a + b)`. No allocation.
constexpr std::uint32_t crc32(std::span<const std::byte> bytes, std::uint32_t crc = 0) noexcept {
  std::uint32_t c = crc ^ 0xFFFFFFFFu;
  for (const std::byte b : bytes) c = detail::crc32_table[(c ^ static_cast<std::uint8_t>(b)) & 0xFFu] ^ (c >> 8);
  return c ^ 0xFFFFFFFFu;
}

inline std::uint32_t crc32(std::string_view text, std::uint32_t crc = 0) noexcept {
  return crc32(std::as_bytes(std::span(text.data(), text.size())), crc);
}

}  // namespace xspectator
