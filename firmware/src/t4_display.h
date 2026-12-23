// The ILI9341 screen.
#pragma once

#include <SPI.h>

#include "platform.h"

class T4Display : public core::Display {
 public:
  void begin();
  void off();  // it uses next to nothing until begin()

  void fill(int x, int y, int width, int height, uint16_t color) override;
  void pixels(int x, int y, int width, int height, const uint16_t* colors) override;
  void show(const char*) override {}  // everything is on the screen as soon as it's drawn

 private:
  void command(uint8_t code, const uint8_t* data = nullptr, size_t size = 0);
  void window(int x, int y, int width, int height);

  SPIClass spi_{VSPI};
  bool on_ = false;
};
