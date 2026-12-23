// The ESP32's rules for pins, for the ones in src/pins.h.
#include <map>
#include <set>
#include <string>
#include <vector>

#include "../../src/pins.h"
#include "doctest.h"

using pins::Pin;
using pins::Use;

static bool isIn(int number, const std::set<int>& numbers) { return numbers.count(number) > 0; }

// The first thing that's wrong, or "".
static std::string problem(const std::vector<Pin>& pins) {
  const std::set<int> exist = {0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16, 17, 18, 19, 21, 22, 23, 25, 26, 27, 32, 33, 34, 35, 36, 37, 38, 39};
  const std::set<int> taken = {1, 3, 6, 7, 8, 9, 10, 11, 16, 17};  // the serial log, the flash and the PSRAM
  const std::set<int> rtc = {0, 2, 4, 12, 13, 14, 15, 25, 26, 27, 32, 33, 34, 35, 36, 37, 38, 39};
  const std::set<int> input_only = {34, 35, 36, 37, 38, 39};  // with no resistors of their own
  const std::set<int> adc1 = {32, 33, 34, 35, 36, 37, 38, 39};  // the other one stops while the Wi-Fi is on
  std::set<int> used;
  for (const Pin& pin : pins) {
    std::string name = "GPIO " + std::to_string(pin.number);
    if (!isIn(pin.number, exist)) return name + " doesn't exist";
    if (isIn(pin.number, taken)) return name + " is taken";
    if (!used.insert(pin.number).second) return name + " is used twice";
    if (pin.use == Use::kWake && pin.number == 0) return "GPIO 0 is a boot pin";
    if (pin.use == Use::kWake && !isIn(pin.number, rtc)) return name + " can't wake the chip";
    if ((pin.use == Use::kOutput || pin.use == Use::kInputWithPullUp) && isIn(pin.number, input_only)) return name + " is only an input";
    if (pin.use == Use::kAnalog && !isIn(pin.number, adc1)) return name + " can't measure while the Wi-Fi is on";
  }
  return "";
}

TEST_CASE("every pin can do its job, and has only one") {
  CHECK(problem({std::begin(pins::kAll), std::end(pins::kAll)}) == "");
  std::set<int> wake;
  for (const Pin& pin : pins::kAll) {
    if (pin.use == Use::kWake) wake.insert(pin.number);
  }
  CHECK(wake == std::set<int>(std::begin(pins::kFront), std::end(pins::kFront)));
}

TEST_CASE("the rules for pins find what's wrong") {
  CHECK(problem({{33, Use::kWake}, {33, Use::kOutput}}) == "GPIO 33 is used twice");
  CHECK(problem({{18, Use::kWake}}) == "GPIO 18 can't wake the chip");
  CHECK(problem({{0, Use::kWake}}) == "GPIO 0 is a boot pin");
  CHECK(problem({{34, Use::kOutput}}) == "GPIO 34 is only an input");
  CHECK(problem({{36, Use::kInputWithPullUp}}) == "GPIO 36 is only an input");
  CHECK(problem({{26, Use::kAnalog}}) == "GPIO 26 can't measure while the Wi-Fi is on");
  CHECK(problem({{6, Use::kInput}}) == "GPIO 6 is taken");
  CHECK(problem({{24, Use::kInput}}) == "GPIO 24 doesn't exist");
}
