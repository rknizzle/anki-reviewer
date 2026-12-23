#include "t4_clock.h"

#include <Arduino.h>
#include <sys/time.h>

namespace {

// Kept through deep sleep and set back to this by every other kind of start. After some of those the ESP32 still has
// the time, but then it isn't trusted, which is the safe way round.
RTC_DATA_ATTR core::ClockState clock_state = core::ClockState::kUnknown;

}  // namespace

uint32_t T4Clock::ticks() { return millis(); }
void T4Clock::sleep(uint32_t ms) { delay(ms); }

int64_t T4Clock::now() {
  timeval time;
  gettimeofday(&time, nullptr);
  return int64_t(time.tv_sec) * 1000 + time.tv_usec / 1000;
}

core::ClockState T4Clock::state() { return clock_state; }

void T4Clock::set(int64_t now_ms, core::ClockState state) {
  timeval time;
  time.tv_sec = time_t(now_ms / 1000);
  time.tv_usec = suseconds_t(now_ms % 1000 * 1000);
  settimeofday(&time, nullptr);
  clock_state = state;
}
