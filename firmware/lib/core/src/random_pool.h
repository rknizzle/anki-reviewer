// Random bytes that don't repeat, even if one of the sources they come from turns out to be bad.
#pragma once

#include "platform.h"

namespace core {

class RandomPool {
 public:
  void add(const void* data, size_t size);
  void take(uint8_t* data, size_t size);

 private:
  uint8_t state_[32] = {};
  uint32_t taken_ = 0;
};

}  // namespace core
