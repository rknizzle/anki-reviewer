#pragma once

#include <string>

#include "font.h"
#include "platform.h"

namespace core {

constexpr uint16_t rgb(uint32_t color) {
  return uint16_t((color >> 8 & 0xf800) | (color >> 5 & 0x07e0) | (color >> 3 & 0x001f));
}

constexpr uint16_t kWhite = rgb(0xffffff), kBlack = rgb(0x000000), kQuiet = rgb(0x5f6b73), kLight = rgb(0xdfe4e7);
constexpr uint16_t kAgainColor = rgb(0xd32f2f), kHardColor = rgb(0x455a64), kGoodColor = rgb(0x4caf50), kEasyColor = rgb(0x03a9f4);

enum class Align { kLeft, kCenter, kRight };

// One line on a white background. x is its left edge, middle or right edge.
void drawText(Display& display, const Font& font, int x, int y, const std::string& text, uint16_t color, Align align = Align::kLeft);

// Breaks lines between words. Returns the y below the last one, and stops with "..." after most_lines.
int drawParagraph(Display& display, const Font& font, int y, const std::string& text, uint16_t color, int most_lines,
                  Align align = Align::kLeft);

void drawDot(Display& display, int center_x, int center_y, int radius, uint16_t color);

// Marks in the right margin, which the server keeps empty: there's more of this side above or below.
void drawMoreAbove(Display& display);
void drawMoreBelow(Display& display);

}  // namespace core
