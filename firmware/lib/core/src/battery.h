// What the battery's voltage means.
#pragma once

#include "platform.h"

namespace core {

// Under this a lithium cell is nearly empty, and a sync could end with the power going.
constexpr int kLowMillivolts = 3400;
// A battery's own protection cuts it off above this. So if the device is running, it's running from USB alone.
constexpr int kNoBatteryMillivolts = 2500;

int batteryPercent(int millivolts);  // roughly. -1 if there's no battery
bool tooLowToSync(const Battery& battery);

}  // namespace core
