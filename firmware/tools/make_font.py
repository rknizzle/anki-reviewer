"""Makes lib/core/src/font.cpp: venv/bin/python firmware/tools/make_font.py

The letters are Aileron Regular's, a font its maker put in the public domain (CC0), from the copy inside Pillow.
"""

from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

SIZES = {"kSmall": 17, "kLarge": 27}
OUT = Path(__file__).parent.parent / "lib/core/src/font.cpp"


def make(name, size):
    font = ImageFont.load_default(size)
    ascent, descent = font.getmetrics()
    glyphs, data = [], []
    for code in range(32, 127):
        char = chr(code)
        left, top, right, bottom = font.getbbox(char, anchor="ls")
        width, height = right - left, bottom - top
        image = Image.new("L", (width + width % 2 or 2, height or 1))
        ImageDraw.Draw(image).text((-left, -top), char, 255, font, anchor="ls")
        offset = len(data)
        if char != " ":
            pixels = [value >> 4 for value in image.tobytes()]
            data += [pixels[i] << 4 | pixels[i + 1] for i in range(0, len(pixels), 2)]
        else:
            image, height = Image.new("L", (0, 0)), 0
        glyphs.append((offset, image.width, height, left, ascent + top, round(font.getlength(char))))
    lines = [f"const uint8_t {name}Data[] = {{"]
    lines += ["    " + ", ".join(map(str, data[i : i + 32])) + "," for i in range(0, len(data), 32)]
    lines += ["};", f"const Glyph {name}Glyphs[] = {{"]
    lines += ["    " + " ".join("{%d, %d, %d, %d, %d, %d}," % glyph for glyph in glyphs[i : i + 5]) for i in range(0, len(glyphs), 5)]
    lines += ["};"]
    return "\n".join(lines), f"const Font {name}Font = {{{ascent + descent + 2}, {name}Glyphs, {name}Data}};"


tables, fonts = zip(*(make(name, size) for name, size in SIZES.items()))
OUT.write_text(
    '// Made by tools/make_font.py from Aileron Regular (CC0). Don\'t edit it.\n#include "font.h"\n\nnamespace core {\nnamespace {\n\n'
    + "\n".join(tables)
    + "\n\n}  // namespace\n\n"
    + "\n".join(fonts)
    + "\n\n}  // namespace core\n"
)
