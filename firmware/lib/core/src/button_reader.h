// Turns the buttons' pins, looked at every few milliseconds, into presses.
#pragma once

#include "platform.h"

namespace core {

class ButtonReader {
 public:
  static constexpr int kButtons = 6;
  static constexpr uint32_t kSteadyMs = 30;  // a change that doesn't last this long is a bounce or a false pulse
  static constexpr uint32_t kHoldMs = 1500;

  // `pressed`: bit n is Button(n). Returns how many events it put in `events`. What's down at the very first look
  // doesn't count until it's let go.
  int look(uint32_t now_ms, uint8_t pressed, ButtonEvent (&events)[kButtons]);
  uint8_t down() const { return down_; }

 private:
  bool started_ = false;
  uint8_t down_ = 0;      // after debouncing
  uint8_t changing_ = 0;  // different from down_ since changed_at_
  uint8_t used_ = 0;      // down, and won't be reported any more
  uint32_t changed_at_[kButtons] = {};
  uint32_t down_at_ = 0;  // page down's
};

}  // namespace core
