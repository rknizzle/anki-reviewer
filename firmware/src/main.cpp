// The handheld on the LilyGO T4 V1.3: puts the hardware behind lib/core's interfaces, and starts the app or the
// self-test. README.md says how to flash it.
#include <Arduino.h>
#include <bootloader_random.h>
#include <esp_system.h>

#include <memory>

#include "app.h"
#include "random_pool.h"
#include "self_test.h"
#include "t4_buttons.h"
#include "t4_clock.h"
#include "t4_display.h"
#include "t4_http.h"
#include "t4_power.h"
#include "t4_storage.h"

// Arduino's 8 kB is close for a sync, with JSON, the SD card and the network on top of each other.
SET_LOOP_TASK_STACK_SIZE(16 * 1024);

namespace {

core::RandomPool random_pool;

// An ID that comes up twice would lose an answer. With the Wi-Fi off, the ESP32's generator only gives real noise while
// its ADC feeds it, so that's done once at every start, before anything else needs the ADC. The rest is in case it fails.
void seedRandom() {
  RTC_DATA_ATTR static uint32_t starts = 0;
  uint32_t seed[20] = {};
  bootloader_random_enable();
  for (int i = 0; i < 16; ++i) {
    delayMicroseconds(50);
    seed[i] = esp_random();
  }
  bootloader_random_disable();
  seed[16] = ++starts;
  seed[17] = uint32_t(T4Clock().now());
  esp_efuse_mac_get_default(reinterpret_cast<uint8_t*>(&seed[18]));
  random_pool.add(seed, sizeof seed);
}

void randomBytes(uint8_t* data, size_t size) {
  const uint32_t more[] = {esp_random(), esp_random(), micros()};
  random_pool.add(more, sizeof more);
  random_pool.take(data, size);
}

const char* deviceId() {
  static char id[24];
  snprintf(id, sizeof id, "t4-%012llx", static_cast<unsigned long long>(ESP.getEfuseMac()));
  return id;
}

T4Display display;
T4Storage storage;
T4Clock device_clock;
T4Http http(device_clock);
T4Buttons buttons;
T4Power power(display);
core::Platform platform{storage, http, display, device_clock, buttons, power, randomBytes, deviceId()};
core::App app(platform);
std::unique_ptr<core::SelfTest> self_test;

}  // namespace

void setup() {
  seedRandom();
  power.begin();
  Serial.begin(115200);
  const core::Start start = power.start();
  Serial.printf("\nAnki handheld, %s. Reset reason %d, %u bytes free\n",
                start == core::Start::kButton ? "woken by a button" : start == core::Start::kTimer ? "asleep for an hour" : "turned on",
                int(esp_reset_reason()), unsigned(ESP.getFreeHeap()));
  if (start == core::Start::kTimer) return app.begin(start, power.place());  // sleeps again, with the screen off
  buttons.begin();
  display.begin();
  if (start == core::Start::kTurnedOn && buttons.pageUpHeld()) {
    Serial.println("Self-test");
    self_test.reset(new core::SelfTest(platform));
    return self_test->begin();
  }
  app.begin(start, power.place());
}

void loop() {
  if (!self_test) {
    app.loop();
  } else if (!self_test->loop()) {
    self_test.reset();
    app.begin();
  }
  delay(5);
}
