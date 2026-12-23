#include "draw.h"

#include <algorithm>
#include <vector>

#include "bundle.h"
#include "tjpgd.h"

namespace core {
namespace {

constexpr int kMargin = 14;

// Text from the server is UTF-8. The font only has ASCII, so anything else shows as one question mark.
std::string toAscii(const std::string& text) {
  std::string plain;
  for (size_t i = 0; i < text.size(); ++i) {
    uint8_t c = uint8_t(text[i]);
    if (c >= ' ' && c <= '~') plain += char(c);
    else if (c < ' ') plain += ' ';
    else if ((c & 0xc0) != 0x80) plain += '?';
  }
  return plain;
}

int width(const Font& font, const std::string& text) {
  int total = 0;
  for (char c : text) total += font.glyphs[c - ' '].advance;
  return total;
}

uint16_t onWhite(uint16_t color, int darkness) {
  auto mix = [&](int shift, int most) { return (most * (15 - darkness) + (color >> shift & most) * darkness) / 15 << shift; };
  return uint16_t(mix(11, 31) | mix(5, 63) | mix(0, 31));
}

struct JpegSource {
  Display& display;
  File& file;
  uint32_t position, end;
};

size_t readJpeg(JDEC* decoder, uint8_t* data, size_t size) {
  auto& source = *static_cast<JpegSource*>(decoder->device);
  size = std::min<size_t>(size, source.end - source.position);
  if (!data) {  // skip
    source.position += uint32_t(size);
    return source.file.seek(source.position) ? size : 0;
  }
  size_t done = 0;
  while (done < size) {
    int got = source.file.read(data + done, size - done);
    if (got <= 0) break;
    done += size_t(got);
  }
  source.position += uint32_t(done);
  return done;
}

int drawBlock(JDEC* decoder, void* pixels, JRECT* place) {
  auto& source = *static_cast<JpegSource*>(decoder->device);
  source.display.pixels(place->left, place->top, place->right - place->left + 1, place->bottom - place->top + 1,
                        static_cast<uint16_t*>(pixels));
  return 1;
}

void drawArrow(Display& display, int y, int direction) {
  // White around it, so that it also shows on a dark card.
  constexpr int kMiddle = kScreenWidth - 6;
  for (int row = -1; row < 6; ++row) {
    int half = row < 0 ? 5 : 5 - std::max(0, row - 1);
    display.fill(kMiddle - half, y + direction * row, half * 2 + 1, 1, kWhite);
    if (row >= 0 && row < 5) display.fill(kMiddle - (4 - row), y + direction * row, (4 - row) * 2 + 1, 1, kAgainColor);
  }
}

}  // namespace

void drawText(Display& display, const Font& font, int x, int y, const std::string& raw, uint16_t color, Align align) {
  std::string text = toAscii(raw);
  if (align == Align::kCenter) x -= width(font, text) / 2;
  if (align == Align::kRight) x -= width(font, text);
  for (char c : text) {
    const Glyph& glyph = font.glyphs[c - ' '];
    uint16_t row[64];
    const uint8_t* data = font.data + glyph.offset;
    int left = x + glyph.left;
    if (left >= 0 && left + glyph.width <= kScreenWidth && glyph.width <= 64) {
      for (int line = 0; line < glyph.height; ++line) {
        for (int i = 0; i < glyph.width; i += 2, ++data) {
          row[i] = onWhite(color, *data >> 4);
          row[i + 1] = onWhite(color, *data & 15);
        }
        display.pixels(left, y + glyph.top + line, glyph.width, 1, row);
      }
    }
    x += glyph.advance;
  }
}

int drawParagraph(Display& display, const Font& font, int y, const std::string& raw, uint16_t color, int most_lines, Align align) {
  constexpr int kWidth = kScreenWidth - 2 * kMargin;
  std::string text = toAscii(raw);
  size_t start = 0;
  for (int number = 1; start < text.size() && number <= most_lines; ++number) {
    size_t end = start, space = std::string::npos;
    int used = 0;
    while (end < text.size() && (used += font.glyphs[text[end] - ' '].advance) <= kWidth) {
      if (text[end] == ' ') space = end;
      ++end;
    }
    if (end < text.size() && space != std::string::npos) end = space;
    std::string line = text.substr(start, end - start);
    start = text.find_first_not_of(' ', end);
    if (start == std::string::npos) start = text.size();
    if (number == most_lines && start < text.size()) {
      while (!line.empty() && width(font, line + "...") > kWidth) line.pop_back();
      line += "...";
    }
    drawText(display, font, align == Align::kCenter ? kScreenWidth / 2 : kMargin, y, line, color, align);
    y += font.line_height;
  }
  return y;
}

void drawDot(Display& display, int center_x, int center_y, int radius, uint16_t color) {
  for (int y = -radius; y <= radius; ++y) {
    int half = 0;
    while ((half + 1) * (half + 1) + y * y <= radius * radius + radius) ++half;
    display.fill(center_x - half, center_y + y, half * 2 + 1, 1, color);
  }
}

void drawMoreAbove(Display& display) { drawArrow(display, 9, -1); }
void drawMoreBelow(Display& display) { drawArrow(display, kScreenHeight - 10, 1); }

bool Display::page(File& pack, const Page& page) {
  if (!pack.seek(page.offset)) return false;
  JpegSource source{*this, pack, page.offset, page.offset + page.length};
  std::vector<uint8_t> work(TJPGD_WORKSPACE_SIZE + 500);  // pointers are bigger on a computer
  JDEC decoder{};
  if (jd_prepare(&decoder, readJpeg, work.data(), work.size(), &source) != JDR_OK) return false;
  if (decoder.width != kScreenWidth || decoder.height != kScreenHeight) return false;
  return jd_decomp(&decoder, drawBlock, 0) == JDR_OK;
}

}  // namespace core
