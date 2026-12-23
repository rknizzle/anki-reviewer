#pragma once

#include <cstddef>
#include <cstdint>
#include <string>

namespace core {

// CRC-32 as in zip files. Pass the last result to carry on.
uint32_t crc32(const void* data, size_t size, uint32_t crc = 0);

class Sha256 {
 public:
  void add(const uint8_t* data, size_t size);
  // One of these, once, at the end. hex() is 64 lowercase digits.
  void digest(uint8_t (&bytes)[32]);
  std::string hex();

 private:
  void block(const uint8_t* data);

  uint32_t state_[8] = {0x6a09e667, 0xbb67ae85, 0x3c6ef372, 0xa54ff53a, 0x510e527f, 0x9b05688c, 0x1f83d9ab, 0x5be0cd19};
  uint8_t buffer_[64];
  size_t buffered_ = 0;
  uint64_t total_ = 0;
};

std::string toHex(const uint8_t* data, size_t size);

}  // namespace core
