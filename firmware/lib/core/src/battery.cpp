#include "battery.h"

namespace core {

int batteryPercent(int millivolts) {
  // A lithium cell while it's lightly used.
  static constexpr struct { int millivolts, percent; } kCurve[] = {{kLowMillivolts, 0}, {3600, 10}, {3700, 25}, {3800, 45}, {3900, 65}, {4000, 80}, {4150, 100}};
  if (millivolts < kNoBatteryMillivolts) return -1;
  int percent = 0, from = 0;
  for (auto point : kCurve) {
    if (millivolts < point.millivolts) {
      return from ? percent + (point.percent - percent) * (millivolts - from) / (point.millivolts - from) : 0;
    }
    from = point.millivolts;
    percent = point.percent;
  }
  return 100;
}

// With USB in, the power can't run out, whatever the voltage. Without a battery the charger may well make it jump about.
bool tooLowToSync(const Battery& battery) {
  return !battery.charging && battery.millivolts >= kNoBatteryMillivolts && battery.millivolts < kLowMillivolts;
}

}  // namespace core
