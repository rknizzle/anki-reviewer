#include "button_reader.h"

namespace core {

int ButtonReader::look(uint32_t now_ms, uint8_t pressed, ButtonEvent (&events)[kButtons]) {
  int count = 0;
  if (!started_) {
    started_ = true;
    down_ = used_ = pressed;
  }
  for (int i = 0; i < kButtons; ++i) {
    const uint8_t bit = uint8_t(1 << i);
    const Button button = Button(i);
    if (((pressed ^ down_) & bit) == 0) {
      changing_ &= uint8_t(~bit);
    } else if (!(changing_ & bit)) {
      changing_ |= bit;
      changed_at_[i] = now_ms;
    } else if (now_ms - changed_at_[i] >= kSteadyMs) {
      changing_ &= uint8_t(~bit);
      down_ ^= bit;
      if (down_ & bit) {
        if (button == Button::kPageDown) down_at_ = changed_at_[i];
        else events[count++] = {button, false};
      } else {
        // Page down only now, because until it was let go it could have become a hold.
        if (button == Button::kPageDown && !(used_ & bit)) events[count++] = {button, false};
        used_ &= uint8_t(~bit);
      }
    }
    // Not while it may be on its way up.
    if (button == Button::kPageDown && (down_ & ~used_ & ~changing_ & bit) && now_ms - down_at_ >= kHoldMs) {
      used_ |= bit;
      events[count++] = {button, true};
    }
  }
  return count;
}

}  // namespace core
