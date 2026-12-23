// Every pin of the LilyGO T4 V1.3, and which way up its screen is. Nothing else in the firmware has a pin number.
// docs/design.md says where they come from, and test/test_core/test_pins.cpp checks that they can do their jobs.
#pragma once

#include <cstdint>

namespace pins {

// The screen, on one SPI bus
constexpr int kScreenClock = 18, kScreenDataOut = 23, kScreenDataIn = 12, kScreenSelect = 27, kScreenCommand = 32, kScreenReset = 5;
constexpr int kBacklight = 4;  // high is on

// The SD card, on another
constexpr int kCardClock = 14, kCardDataOut = 15, kCardDataIn = 2, kCardSelect = 13;

// The power chip
constexpr int kI2cData = 21, kI2cClock = 22;

constexpr int kSpeakerAmp = 19;      // high is on, and it's never wanted
constexpr int kBatteryVoltage = 35;  // half of it

// The front four go high when they're pressed. They're the ones that wake it.
constexpr int kAgain = 33, kHard = 26, kGood = 36, kEasy = 34;
// These two go low.
constexpr int kPageUp = 39, kPageDown = 0;

constexpr int kFront[] = {kAgain, kHard, kGood, kEasy};  // in the order of core::Button

enum class Use { kInput, kOutput, kInputWithPullUp, kAnalog, kWake };
struct Pin {
  int number;
  Use use;
};
constexpr Pin kAll[] = {
    {kScreenClock, Use::kOutput}, {kScreenDataOut, Use::kOutput},  {kScreenDataIn, Use::kInput}, {kScreenSelect, Use::kOutput},
    {kScreenCommand, Use::kOutput}, {kScreenReset, Use::kOutput},  {kBacklight, Use::kOutput},   {kCardClock, Use::kOutput},
    {kCardDataOut, Use::kOutput}, {kCardDataIn, Use::kInput},      {kCardSelect, Use::kOutput},  {kI2cData, Use::kInputWithPullUp},
    {kI2cClock, Use::kInputWithPullUp}, {kSpeakerAmp, Use::kOutput}, {kBatteryVoltage, Use::kAnalog}, {kAgain, Use::kWake},
    {kHard, Use::kWake},          {kGood, Use::kWake},             {kEasy, Use::kWake},          {kPageUp, Use::kInput},
    {kPageDown, Use::kInputWithPullUp},
};

}  // namespace pins

// What to change if the picture is wrong. README.md says when.
namespace screen_setup {

constexpr bool kUpsideDown = false;
constexpr bool kSwapRedAndBlue = false;
constexpr bool kNegative = false;

}  // namespace screen_setup
