// The time. The ESP32 keeps it through deep sleep, by an oscillator that can be a few percent off, until the next sync.
#pragma once

#include "platform.h"

class T4Clock : public core::Clock {
 public:
  uint32_t ticks() override;
  void sleep(uint32_t ms) override;
  int64_t now() override;
  core::ClockState state() override;
  void set(int64_t now_ms, core::ClockState state) override;
};
