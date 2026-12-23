// The IP5306 power chip, the battery, the backlight and deep sleep.
#pragma once

#include "app.h"
#include "platform.h"
#include "t4_display.h"

class T4Power : public core::Power {
 public:
  explicit T4Power(T4Display& display) : display_(display) {}

  void begin();
  core::Start start() const;         // why the chip started
  const core::Place& place() const;  // what sleep() was given, if it's waking up

  core::Battery battery() override;
  bool chipAnswers() override;
  void setLight(core::Light light) override;
  void keepOn(bool keep) override;
  void sleep(const core::Place& place, uint32_t wake_after_ms) override;

 private:
  T4Display& display_;
  core::Light light_ = core::Light::kOff;
};
