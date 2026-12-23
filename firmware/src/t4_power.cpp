#include "t4_power.h"

#include <Arduino.h>
#include <Wire.h>
#include <driver/gpio.h>
#include <esp_sleep.h>

#include "pins.h"

using core::Light;
using core::Start;

namespace {

// The power chip. The two values are the ones LilyGO's example writes.
constexpr uint8_t kChip = 0x75;
constexpr uint8_t kControl = 0x00, kStaysOn = 0x37, kMaySwitchOff = 0x35;
constexpr uint8_t kCharging = 0x70, kFull = 0x71, kYes = 0x08;

constexpr int kLightChannel = 0, kLightHz = 5000, kLightBits = 8;
constexpr uint32_t kFullLight = 255, kDimLight = 25;

RTC_DATA_ATTR core::Place saved_place = {};

bool writeChip(uint8_t address, uint8_t value) {
  for (int tries = 0; tries < 3; ++tries) {
    Wire.beginTransmission(kChip);
    Wire.write(address);
    Wire.write(value);
    if (Wire.endTransmission() == 0) return true;
  }
  return false;
}

// -1 if it doesn't answer.
int readChip(uint8_t address) {
  Wire.beginTransmission(kChip);
  Wire.write(address);
  if (Wire.endTransmission(false) != 0 || Wire.requestFrom(kChip, uint8_t(1)) != 1) return -1;
  return Wire.read();
}

bool chipSays(uint8_t address) {
  const int value = readChip(address);
  return value >= 0 && (value & kYes);
}

}  // namespace

void T4Power::begin() {
  // Low first, and only then let go of, so that neither comes on for a moment.
  for (int pin : {pins::kSpeakerAmp, pins::kBacklight}) {
    pinMode(pin, OUTPUT);
    digitalWrite(pin, LOW);
    gpio_hold_dis(gpio_num_t(pin));
  }
  gpio_deep_sleep_hold_dis();
  Wire.begin(pins::kI2cData, pins::kI2cClock, 100000U);
  Wire.setTimeOut(50);
}

Start T4Power::start() const {
  switch (esp_sleep_get_wakeup_cause()) {
    case ESP_SLEEP_WAKEUP_EXT1: return Start::kButton;
    case ESP_SLEEP_WAKEUP_TIMER: return Start::kTimer;
    default: return Start::kTurnedOn;
  }
}

const core::Place& T4Power::place() const { return saved_place; }

core::Battery T4Power::battery() {
  constexpr int kReadings = 32;
  uint32_t total = 0;
  for (int i = 0; i < kReadings; ++i) total += analogReadMilliVolts(pins::kBatteryVoltage);  // calibrated
  return {int(total * 2 / kReadings), chipSays(kCharging) || chipSays(kFull)};
}

bool T4Power::chipAnswers() { return readChip(kControl) >= 0; }

void T4Power::setLight(Light light) {
  if (light == light_) return;
  if (light_ == Light::kOff) {
    ledcSetup(kLightChannel, kLightHz, kLightBits);
    ledcAttachPin(pins::kBacklight, kLightChannel);
  }
  light_ = light;
  ledcWrite(kLightChannel, light == Light::kFull ? kFullLight : light == Light::kDim ? kDimLight : 0);
}

void T4Power::keepOn(bool keep) {
  // Some IP5306 chips don't have I2C. Those turn everything off by themselves soon after it falls asleep.
  bool good = writeChip(kControl, keep ? kStaysOn : kMaySwitchOff);
  Serial.printf("Power chip: %s %s\n", keep ? "stay on" : "may switch off", good ? "" : "- it doesn't answer");
}

void T4Power::sleep(const core::Place& place, uint32_t wake_after_ms) {
  saved_place = place;
  display_.off();
  ledcDetachPin(pins::kBacklight);
  for (int pin : {pins::kSpeakerAmp, pins::kBacklight}) {
    pinMode(pin, OUTPUT);
    digitalWrite(pin, LOW);
    gpio_hold_en(gpio_num_t(pin));
  }
  gpio_deep_sleep_hold_en();

  // A button that's stuck down, in a bag say, would wake it again at once and empty the battery.
  uint64_t wake = 0;
  for (int pin : pins::kFront) {
    if (digitalRead(pin) == LOW) wake |= uint64_t(1) << pin;
  }
  if (wake) esp_sleep_enable_ext1_wakeup(wake, ESP_EXT1_WAKEUP_ANY_HIGH);
  if (wake_after_ms) esp_sleep_enable_timer_wakeup(uint64_t(wake_after_ms) * 1000);
  Serial.printf("Asleep%s\n", wake_after_ms ? "" : ", until a front button or the power chip");
  Serial.flush();
  esp_deep_sleep_start();
}
