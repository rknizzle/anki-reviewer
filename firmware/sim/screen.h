// The screen, as PNG files and in the terminal.
#pragma once

#include <string>
#include <vector>

#include "platform.h"

class Screen : public core::Display {
 public:
  // Without a folder it saves nothing.
  Screen(std::string folder, bool in_terminal);

  void fill(int x, int y, int width, int height, uint16_t color) override;
  void pixels(int x, int y, int width, int height, const uint16_t* colors) override;
  void show(const char* name) override;
  const std::string& lastFile() const { return last_file_; }

 private:
  bool savePng(const std::string& path) const;
  void print() const;

  std::vector<uint8_t> rgb_;  // 3 bytes a pixel
  std::vector<uint8_t> saved_;
  std::string folder_, last_file_;
  bool in_terminal_;
  int number_ = 0;
};
