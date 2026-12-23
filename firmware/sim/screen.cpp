#include "screen.h"

#include <algorithm>
#include <cstdio>
#include <cstdlib>
#include <sys/ioctl.h>
#include <sys/stat.h>
#include <unistd.h>
#include <zlib.h>

using core::kScreenHeight;
using core::kScreenWidth;

Screen::Screen(std::string folder, bool in_terminal)
    : rgb_(size_t(kScreenWidth) * kScreenHeight * 3), folder_(std::move(folder)), in_terminal_(in_terminal) {}

void Screen::fill(int x, int y, int width, int height, uint16_t color) {
  std::vector<uint16_t> row(size_t(width), color);
  for (int i = 0; i < height; ++i) pixels(x, y + i, width, 1, row.data());
}

void Screen::pixels(int x, int y, int width, int height, const uint16_t* colors) {
  if (x < 0 || y < 0 || x + width > kScreenWidth || y + height > kScreenHeight) {
    fprintf(stderr, "Drew outside the screen: %d %d %d %d\n", x, y, width, height);
    abort();
  }
  for (int row = y; row < y + height; ++row) {
    for (int column = x; column < x + width; ++column, ++colors) {
      uint8_t* pixel = &rgb_[size_t(row * kScreenWidth + column) * 3];
      int red = *colors >> 11, green = *colors >> 5 & 63, blue = *colors & 31;
      pixel[0] = uint8_t(red << 3 | red >> 2);
      pixel[1] = uint8_t(green << 2 | green >> 4);
      pixel[2] = uint8_t(blue << 3 | blue >> 2);
    }
  }
}

void Screen::show(const char* name) {
  if (in_terminal_) print();
  if (folder_.empty() || rgb_ == saved_) return;
  // Numbered on from what an earlier run left there.
  struct stat info;
  char path[32];
  do {
    snprintf(path, sizeof path, "/%04d.png", ++number_);
  } while (stat((folder_ + path).c_str(), &info) == 0);
  last_file_ = folder_ + path;
  if (!savePng(last_file_)) {
    fprintf(stderr, "Can't write %s\n", last_file_.c_str());
    exit(1);
  }
  printf("  %s %s\n", path + 1, name);
  saved_ = rgb_;
}

bool Screen::savePng(const std::string& path) const {
  std::string raw;
  for (int row = 0; row < kScreenHeight; ++row) {
    raw += '\0';  // no filter
    raw.append(reinterpret_cast<const char*>(&rgb_[size_t(row) * kScreenWidth * 3]), size_t(kScreenWidth) * 3);
  }
  uLongf size = compressBound(raw.size());
  std::string packed(size, '\0');
  if (compress(reinterpret_cast<Bytef*>(&packed[0]), &size, reinterpret_cast<const Bytef*>(raw.data()), raw.size()) != Z_OK) return false;
  packed.resize(size);

  auto number = [](uint32_t value) {
    return std::string{char(value >> 24), char(value >> 16), char(value >> 8), char(value)};
  };
  auto chunk = [&](const std::string& type, const std::string& data) {
    std::string body = type + data;
    return number(uint32_t(data.size())) + body + number(uint32_t(crc32(0, reinterpret_cast<const Bytef*>(body.data()), uInt(body.size()))));
  };
  std::string png = "\x89PNG\r\n\x1a\n" + chunk("IHDR", number(kScreenWidth) + number(kScreenHeight) + std::string("\x08\x02\x00\x00\x00", 5)) +
                    chunk("IDAT", packed) + chunk("IEND", "");
  FILE* file = fopen(path.c_str(), "wb");
  if (!file) return false;
  bool good = fwrite(png.data(), 1, png.size(), file) == png.size();
  return fclose(file) == 0 && good;
}

// Two pixels to a character, one above the other, as large as fits.
void Screen::print() const {
  winsize window{};
  ioctl(STDOUT_FILENO, TIOCGWINSZ, &window);
  int columns = std::max<int>(window.ws_col, 80), rows = std::max<int>(window.ws_row, 24) - 4;
  int scale = std::max({1, (kScreenWidth + columns - 1) / columns, (kScreenHeight / 2 + rows - 1) / rows});
  auto average = [&](int x, int y, int channel) {
    int total = 0, count = 0;
    for (int row = y; row < std::min(y + scale, kScreenHeight); ++row) {
      for (int column = x; column < std::min(x + scale, kScreenWidth); ++column, ++count) {
        total += rgb_[size_t(row * kScreenWidth + column) * 3 + size_t(channel)];
      }
    }
    return count ? total / count : 0;
  };
  std::string text = "\x1b[H\x1b[2J";
  for (int y = 0; y < kScreenHeight; y += 2 * scale) {
    for (int x = 0; x < kScreenWidth; x += scale) {
      char cell[64];
      snprintf(cell, sizeof cell, "\x1b[38;2;%d;%d;%d;48;2;%d;%d;%dm\u2580", average(x, y, 0), average(x, y, 1), average(x, y, 2),
               average(x, y + scale, 0), average(x, y + scale, 1), average(x, y + scale, 2));
      text += cell;
    }
    text += "\x1b[0m\r\n";
  }
  fputs(text.c_str(), stdout);
  fflush(stdout);
}
