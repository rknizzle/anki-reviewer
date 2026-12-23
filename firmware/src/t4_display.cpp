#include "t4_display.h"

#include <Arduino.h>

#include <algorithm>

#include "pins.h"

using core::kScreenHeight;
using core::kScreenWidth;

namespace {

// LilyGO's example uses 60 MHz. These pins go through the ESP32's pin switch, which is good for 40.
const SPISettings kSpeed(40000000, MSBFIRST, SPI_MODE0);

constexpr uint8_t kSleepIn = 0x10, kSleepOut = 0x11, kNegativeOn = 0x21, kDisplayOff = 0x28, kDisplayOn = 0x29;
constexpr uint8_t kColumns = 0x2a, kRows = 0x2b, kWrite = 0x2c, kDirection = 0x36;

// Landscape, with the USB socket on the top edge. LilyGO's photo of the T4 shows its example's text upright with the
// buttons at the bottom and USB on the left. This is that, turned until USB is on top.
constexpr uint8_t kUsbOnTop = 0xe0, kUsbBelow = 0x20, kBlueFirst = 0x08;
constexpr uint8_t kDirectionValue =
    (screen_setup::kUpsideDown ? kUsbBelow : kUsbOnTop) | (screen_setup::kSwapRedAndBlue ? 0 : kBlueFirst);

// Voltages, timing and gamma, as in TFT_eSPI 2.5.43, the library LilyGO's example uses: the command, how many bytes
// follow, and those bytes.
constexpr uint8_t kSetup[] = {
    0xef, 3,  0x03, 0x80, 0x02,
    0xcf, 3,  0x00, 0xc1, 0x30,
    0xed, 4,  0x64, 0x03, 0x12, 0x81,
    0xe8, 3,  0x85, 0x00, 0x78,
    0xcb, 5,  0x39, 0x2c, 0x00, 0x34, 0x02,
    0xf7, 1,  0x20,
    0xea, 2,  0x00, 0x00,
    0xc0, 1,  0x23,
    0xc1, 1,  0x10,
    0xc5, 2,  0x3e, 0x28,
    0xc7, 1,  0x86,
    0x3a, 1,  0x55,  // 16 bits for each pixel
    0xb1, 2,  0x00, 0x13,
    0xb6, 3,  0x08, 0x82, 0x27,
    0xf2, 1,  0x00,
    0x26, 1,  0x01,
    0xe0, 15, 0x0f, 0x31, 0x2b, 0x0c, 0x0e, 0x08, 0x4e, 0xf1, 0x37, 0x07, 0x10, 0x03, 0x0e, 0x09, 0x00,
    0xe1, 15, 0x00, 0x0e, 0x14, 0x03, 0x11, 0x07, 0x31, 0xc1, 0x48, 0x08, 0x0f, 0x0c, 0x31, 0x36, 0x0f,
};

}  // namespace

void T4Display::begin() {
  for (int pin : {pins::kScreenSelect, pins::kScreenCommand, pins::kScreenReset}) {
    pinMode(pin, OUTPUT);
    digitalWrite(pin, HIGH);
  }
  // All of the pins, because one that's left out gets a default, and one of those turns on the speaker amp.
  spi_.begin(pins::kScreenClock, pins::kScreenDataIn, pins::kScreenDataOut, pins::kScreenSelect);
  delay(5);
  digitalWrite(pins::kScreenReset, LOW);
  delay(20);
  digitalWrite(pins::kScreenReset, HIGH);
  delay(150);
  for (size_t i = 0; i < sizeof kSetup; i += 2 + kSetup[i + 1]) command(kSetup[i], kSetup + i + 2, kSetup[i + 1]);
  command(kDirection, &kDirectionValue, 1);
  if (screen_setup::kNegative) command(kNegativeOn);
  command(kSleepOut);
  delay(120);
  on_ = true;
  fill(0, 0, kScreenWidth, kScreenHeight, 0xffff);
  command(kDisplayOn);
}

void T4Display::off() {
  if (!on_) return;
  on_ = false;
  command(kDisplayOff);
  command(kSleepIn);
  delay(5);
}

void T4Display::command(uint8_t code, const uint8_t* data, size_t size) {
  spi_.beginTransaction(kSpeed);
  digitalWrite(pins::kScreenSelect, LOW);
  digitalWrite(pins::kScreenCommand, LOW);
  spi_.write(code);
  digitalWrite(pins::kScreenCommand, HIGH);
  if (size) spi_.writeBytes(data, size);
  digitalWrite(pins::kScreenSelect, HIGH);
  spi_.endTransaction();
}

// What's written next goes here, row by row.
void T4Display::window(int x, int y, int width, int height) {
  auto range = [this](uint8_t code, int first, int last) {
    const uint8_t data[] = {uint8_t(first >> 8), uint8_t(first), uint8_t(last >> 8), uint8_t(last)};
    command(code, data, sizeof data);
  };
  range(kColumns, x, x + width - 1);
  range(kRows, y, y + height - 1);
  command(kWrite);
  spi_.beginTransaction(kSpeed);
  digitalWrite(pins::kScreenSelect, LOW);
}

void T4Display::fill(int x, int y, int width, int height, uint16_t color) {
  if (width <= 0 || height <= 0) return;
  uint16_t line[kScreenWidth];
  std::fill_n(line, std::min(width * height, kScreenWidth), color);
  window(x, y, width, height);
  for (int left = width * height; left > 0; left -= kScreenWidth) spi_.writePixels(line, uint32_t(std::min(left, kScreenWidth)) * 2);
  digitalWrite(pins::kScreenSelect, HIGH);
  spi_.endTransaction();
}

void T4Display::pixels(int x, int y, int width, int height, const uint16_t* colors) {
  if (width <= 0 || height <= 0) return;
  window(x, y, width, height);
  spi_.writePixels(colors, uint32_t(width * height) * 2);
  digitalWrite(pins::kScreenSelect, HIGH);
  spi_.endTransaction();
}
