#pragma once

#include <cstdint>

namespace core {

struct Glyph {
  uint16_t offset;        // in the font's data: 4 bits of darkness for each pixel, two pixels to a byte
  uint8_t width, height;  // of the picture. The width is even
  int8_t left, top;       // from the pen, and from the top of the line
  uint8_t advance;
};

struct Font {
  uint8_t line_height;
  const Glyph* glyphs;  // for the characters from space to ~
  const uint8_t* data;
};

extern const Font kSmallFont;
extern const Font kLargeFont;

}  // namespace core
