// The page for finding out what's wrong with the hardware: hold page up while turning on. It needs none of it to work
// but the screen, and it changes nothing on the SD card.
#pragma once

#include <string>

#include "config.h"
#include "platform.h"

namespace core {

class SelfTest : private HttpReceiver {
 public:
  explicit SelfTest(Platform& platform) : platform_(platform) {}

  void begin();
  // Over and over. False when nobody has pressed anything for ten minutes: then it's time for the App.
  bool loop();

 private:
  static constexpr int kColors = 5;

  void test();
  void testStorage();
  void testNetwork();
  void draw();
  void drawButtons();
  void drawBattery();
  void drawResult(int row, const char* name, const std::string& result, bool good);
  void drawColor();
  void watchButtons();

  // HttpReceiver
  bool begin(int status, int64_t range_start) override;
  bool write(const uint8_t* data, size_t size) override;
  bool keepGoing() override;

  struct Result {
    std::string text;
    bool good = true;
  };

  Platform& platform_;
  Config config_;
  Result storage_, wifi_, server_;
  std::string detail_;  // what to do about it
  int color_ = -1;      // the color that fills the screen, or -1 for the results
  uint8_t down_ = 0, seen_ = 0;
  bool again_ = false, stop_ = false;
  uint32_t pressed_at_ = 0, measured_at_ = 0;
  int status_ = 0;
  std::string reply_;
};

}  // namespace core
