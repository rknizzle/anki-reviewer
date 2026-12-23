#include "random_pool.h"

#include <algorithm>
#include <cstring>

#include "hash.h"

namespace core {

// The state is a hash of everything that was ever added, so one good source is enough.
void RandomPool::add(const void* data, size_t size) {
  Sha256 hash;
  hash.add(state_, sizeof state_);
  hash.add(static_cast<const uint8_t*>(data), size);
  hash.digest(state_);
}

void RandomPool::take(uint8_t* data, size_t size) {
  uint8_t part[32];
  while (size > 0) {
    ++taken_;
    add(&taken_, sizeof taken_);
    Sha256 hash;  // not the state itself, which would give away what comes next
    const uint8_t mark = 'r';
    hash.add(&mark, 1);
    hash.add(state_, sizeof state_);
    hash.digest(part);
    size_t used = std::min(size, sizeof part);
    memcpy(data, part, used);
    data += used, size -= used;
  }
}

}  // namespace core
