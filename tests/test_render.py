"""What cards look like on the 320x240 screen. Every picture here is drawn by the test."""

import io
import math

import pytest
from conftest import Anki
from PIL import Image, ImageChops, ImageDraw

from server import render
from server.render import CardError, Renderer, read_card

GREEN, BLUE, MAGENTA, TEAL, ORANGE = (0, 160, 0), (0, 0, 255), (200, 0, 200), (0, 160, 160), (255, 128, 0)
RED = (255, 0, 0)
ASKED, OTHER = (0xFF, 0x8E, 0x8E), (0xFF, 0xEB, 0xA2)  # Anki's colors for the masks


@pytest.fixture(scope="module")
def cards(tmp_path_factory):
    return Cards(tmp_path_factory.mktemp("render") / "collection")


@pytest.fixture(scope="module", autouse=True)
def browser(cards):
    # One browser for the whole file, because starting it is slow.
    with Renderer(cards.media) as cards.renderer:
        yield


class Cards(Anki):
    def __init__(self, folder):
        super().__init__(folder)
        self.media = folder / "collection.media"
        self.media.mkdir(exist_ok=True)

    def add(self, front, back="Answer", css="", model="Basic", **templates):
        """A new note's first card. Another look or template gets its own note type."""
        with self.open() as col:
            kind = col.models.by_name(model)
            if css or templates:
                kind = col.models.copy(kind)
                kind["css"] += css
                kind["tmpls"][0].update(templates)
                col.models.update_dict(kind)
            note = col.new_note(col.models.get(kind["id"]))
            note.fields[0], note.fields[1] = front, back
            col.add_note(note, col.decks.id("Default"))
            return note.cards()[0].id

    def draw(self, card_id):
        with self.open() as col:
            html = read_card(col, card_id)
        pages = self.renderer.render(html)
        assert 0 <= pages.back_start < len(pages.back)
        return [_open(page) for page in pages.front], [_open(page) for page in pages.back], pages.back_start

    def draw_new(self, *args, **kwargs):
        return self.draw(self.add(*args, **kwargs))


def _open(jpeg):
    assert b"\xff\xc0" in jpeg and b"\xff\xc2" not in jpeg  # baseline, not progressive
    image = Image.open(io.BytesIO(jpeg))
    assert (image.format, image.size) == ("JPEG", (320, 240))
    image = image.convert("RGB")
    assert any(low < 200 or high - low > 60 for low, high in image.getextrema()), "a blank page"
    return image


def _is(pixel, color):
    return all(abs(a - b) < 45 for a, b in zip(pixel, color))


def _count(image, color):
    """How many pixels have this color, or nearly."""
    channels = ImageChops.difference(image, Image.new("RGB", image.size, color)).split()
    furthest = ImageChops.lighter(ImageChops.lighter(channels[0], channels[1]), channels[2])
    return sum(furthest.histogram()[:45])


def _lines(image, left=0, right=320):
    """The height of each line of text on a page, from where the dark pixels are."""
    gray = image.crop((left, 0, right, 240)).convert("L").point(lambda value: 255 if value < 130 else 0)
    dark = [gray.crop((0, y, right - left, y + 1)).getbbox() is not None for y in range(240)]
    heights, height = [], 0
    for is_dark in dark + [False]:
        if is_dark:
            height += 1
        elif height:
            heights.append(height)
            height = 0
    return heights


# Image occlusion

W, H = 800, 600
SHAPES = {
    1: ("rect", GREEN, "rect:left=.05:top=.05:width=.25:height=.2"),
    2: ("turned rect", BLUE, "rect:left=.45:top=.05:width=.3:height=.12:angle=500"),
    3: ("ellipse", MAGENTA, "ellipse:left=.05:top=.4:rx=.12:ry=.15"),
    4: ("turned ellipse", TEAL, "ellipse:left=.55:top=.4:rx=.15:ry=.06:angle=9500"),
    # Its points don't start at its left and top: those say where it is.
    5: ("polygon", ORANGE, "polygon:left=.4:top=.65:points=.1,.1 .3,.1 .35,.25 .2,.35 .12,.3"),
}


def _answers():
    """An image where each answer has exactly its mask's outline, less a pixel for the edge."""
    image = Image.new("RGB", (W, H), "white")
    draw = ImageDraw.Draw(image)

    def turned(left, top, degrees, points):
        angle = math.radians(degrees)
        return [
            (left + x * math.cos(angle) - y * math.sin(angle), top + x * math.sin(angle) + y * math.cos(angle))
            for x, y in points
        ]

    def oval(rx, ry):
        steps = [math.radians(degrees) for degrees in range(0, 360, 5)]
        return [(rx + (rx - 2) * math.cos(a), ry + (ry - 2) * math.sin(a)) for a in steps]

    def box(width, height):
        return [(2, 2), (width - 2, 2), (width - 2, height - 2), (2, height - 2)]

    draw.polygon(turned(0.05 * W, 0.05 * H, 0, box(0.25 * W, 0.2 * H)), GREEN)
    draw.polygon(turned(0.45 * W, 0.05 * H, 18, box(0.3 * W, 0.12 * H)), BLUE)
    draw.polygon(turned(0.05 * W, 0.4 * H, 0, oval(0.12 * W, 0.15 * H)), MAGENTA)
    draw.polygon(turned(0.55 * W, 0.4 * H, -18, oval(0.15 * W, 0.06 * H)), TEAL)
    draw.polygon([(0.31 * W, 0.56 * H), (0.49 * W, 0.56 * H), (0.53 * W, 0.69 * H), (0.41 * W, 0.78 * H)], "white")
    outline = [(0.4, 0.65), (0.6, 0.65), (0.65, 0.8), (0.5, 0.9), (0.42, 0.85)]
    center = [sum(p[i] for p in outline) / 5 for i in (0, 1)]
    draw.polygon([tuple((c + (v - c) * 0.97) * size for v, c, size in zip(p, center, (W, H))) for p in outline], ORANGE)
    return image


def _clozes(hide_all, shapes=SHAPES):
    return "<br>".join(
        f"{{{{c{number}::image-occlusion:{shape}{':oi=1' if hide_all else ''}}}}}"
        for number, (_name, _color, shape) in shapes.items()
    )


def _one(shape, image=None, **note):
    """The clozes for a single shape."""
    return {"occlusions": f"{{{{c1::image-occlusion:{shape}}}}}", "image": image or _answers(), **note}


@pytest.fixture(scope="module", params=[True, False], ids=["hide all", "hide one"])
def occlusion_note(request, cards):
    return request.param, cards.add_occlusion(_answers(), _clozes(request.param))


@pytest.mark.parametrize("number", SHAPES, ids=[name for name, *_ in SHAPES.values()])
def test_an_occlusion_hides_the_answer_and_then_shows_it(cards, occlusion_note, number):
    hide_all, card_ids = occlusion_note
    front, back, back_start = cards.draw(card_ids[number])
    color = SHAPES[number][1]
    others = [c for n, (_name, c, _shape) in SHAPES.items() if n != number]

    # Each side is the whole image, then a close-up around the answer.
    assert (len(front), len(back), back_start) == (2, 2, 0)
    for page in front:
        assert _count(page, color) == 0
        assert _count(page, ASKED) > 1000
    for page in back:
        assert _count(page, color) > 1000
        assert _count(page, ASKED) < 400  # only an outline
    assert _count(back[1], color) > 3.5 * _count(back[0], color)
    for page in (front[0], back[0]):
        for other in others:
            assert (_count(page, other) == 0) == hide_all
        assert (_count(page, OTHER) > 4000) == hide_all


def test_labels_and_text_shapes(cards):
    image = Image.new("RGB", (W, H), GREEN)
    shapes = "<br>".join(
        [
            "{{c0::image-occlusion:text:left=.1:top=.1:text=A\\: label:scale=1:fs=.1:fill=#0000ff}}",
            "{{c1::image-occlusion:text:left=.5:top=.5:text=Two words:scale=2:fs=.08}}",
        ]
    )
    front, back, _start = cards.draw(cards.add_occlusion(image, shapes)[1])
    for page in (front[0], back[0]):
        # The image is at 13, 10 and 293 x 220. Both texts have a white box behind them.
        label, asked = page.crop((47, 37, 115, 56)), page.crop((166, 126, 290, 160))
        for box, color in ((label, BLUE), (asked, (0, 0, 0))):
            assert _count(box, GREEN) == 0 and _count(box, color) > 15


def test_an_answer_under_another_mask_still_shows(cards):
    shapes = {n: ("", GREEN, SHAPES[1][2]) for n in (1, 2)}  # one on top of the other
    for card_id in cards.add_occlusion(_answers(), _clozes(True, shapes)).values():
        front, back, _start = cards.draw(card_id)
        assert [_count(page, GREEN) for page in front] == [0, 0]
        assert all(_count(page, GREEN) > 1000 for page in back)


def test_a_small_occlusion_image_has_no_close_up(cards):
    front, back, _start = cards.draw(cards.add_occlusion(_answers().resize((400, 300)), _clozes(True))[1])
    assert (len(front), len(back)) == (1, 1)
    assert _count(front[0], GREEN) == 0 and _count(back[0], GREEN) > 1000


def test_an_occlusion_fits_under_its_header_with_the_rest_after_it(cards):
    tall = Image.new("RGB", (300, 900), GREEN)
    note = _one("rect:left=.1:top=.8:width=.5:height=.1", tall)
    front, back, _start = cards.draw(cards.add_occlusion(**note, header="The header", extra="Something extra")[1])
    assert (len(front), len(back)) == (2, 3)
    for page in (front[0], back[0]):
        assert _is(page.getpixel((160, 225)), GREEN) and not _is(page.getpixel((160, 236)), GREEN)
        assert 8 < _lines(page.crop((0, 0, 320, 36)).resize((320, 240)))[0]  # the header is there
    assert _count(front[1], ASKED) > 2000  # the close-up found the shape, near the bottom
    assert _count(back[2], GREEN) == 0

    # Under a header that fills most of a screen, it gets the next page to itself.
    front, _back, _start = cards.draw(cards.add_occlusion(**note, header="Long header " * 14)[1])
    assert _count(front[0], GREEN) == 0
    assert _is(front[1].getpixel((160, 15)), GREEN) and _is(front[1].getpixel((160, 225)), GREEN)


def test_an_occlusion_that_starts_on_half_a_pixel_is_kept(cards):
    css = ".card, .card div { font-size: 15px; line-height: 1.5 }"  # the image starts at 32.5
    front, back, _start = cards.draw(cards.add_occlusion(**_one(SHAPES[1][2]), header="The header", css=css)[1])
    assert _count(front[0], GREEN) == 0 and _count(back[0], GREEN) > 1000


def test_the_template_doesnt_have_to_ask_for_the_masks(cards):
    for script in ("", "anki.setupImageCloze();", "throw new Error('broken');"):
        card_id = cards.add_occlusion(**_one(SHAPES[1][2]), script=script)[1]
        front, _back, _start = cards.draw(card_id)
        assert _count(front[0], GREEN) == 0 and _count(front[0], ASKED) > 1000


def test_a_back_with_nowhere_to_draw_is_an_ordinary_one(cards):
    front, back, _start = cards.draw(cards.add_occlusion(**_one(SHAPES[1][2]), back="<i hidden>{{cloze:Occlusion}}</i>{{Image}}")[1])
    assert _count(front[0], GREEN) == 0 and any(_count(page, GREEN) > 1000 for page in back)


GOOD = SHAPES[1][2]


@pytest.mark.parametrize(
    "shape, css, script, reason",
    [
        ("rect:left=.1:top=.1", "", None, "damaged"),
        ("rect:left=.1:top=.1:width=x:height=.2", "", None, "damaged"),
        ("ellipse:left=.1:top=.1:rx=.1", "", None, "damaged"),
        ("polygon:left=.1:top=.1:points=.1,.1 .2,.2", "", None, "damaged"),
        ("star:left=.1:top=.1:width=.2:height=.2", "", None, "damaged"),
        ("rect:left=1.1:top=.1:width=.2:height=.2", "", None, "outside"),
        (GOOD, "#image-occlusion-canvas { --active-shape-color: transparent !important }", None, "show the answer"),
        (GOOD, "#image-occlusion-canvas { --active-shape-color: #ff8e8ee0 !important }", None, "show the answer"),
        (GOOD, "#image-occlusion-container img { z-index: 5 }", None, "show the answer"),
        (GOOD, "#image-occlusion-canvas { opacity: .5 }", None, "too small"),
        (GOOD, "#image-occlusion-canvas { display: none }", None, "too small"),
        (GOOD, "", "document.querySelectorAll('.cloze').forEach((e) => e.remove());", "no shape"),
        (GOOD, "", "document.querySelector('canvas').remove();", "nowhere to draw"),
        (GOOD, "", "document.querySelector('#image-occlusion-container img').src = 'gone.png';", "loaded"),
    ],
)
def test_a_front_that_cant_be_covered_is_never_made(cards, shape, css, script, reason):
    card_id = cards.add_occlusion(**_one(shape), css=css, script=script)[1]
    with pytest.raises(CardError, match=reason):
        cards.draw(card_id)


def test_the_older_add_ons_occlusion_cards(cards):
    """Image Occlusion Enhanced lays a picture of the masks over the image, and shows both when they've loaded."""
    _answers().save(cards.media / "original.png")
    masks = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    ImageDraw.Draw(masks).rectangle((0.05 * W, 0.05 * H, 0.3 * W, 0.25 * H), (*RED, 255))
    masks.save(cards.media / "masks.png")
    css = """
        #io-overlay { position: absolute; top: 0; width: 100%; z-index: 3 }
        #io-original { position: relative; top: 0; width: 100%; z-index: 2; visibility: hidden }
        #io-wrapper { position: relative; width: 100% }"""
    image = '<img src="original.png">'
    side = f"""
        <div id="io-wrapper"><div id="io-overlay">%s</div><div id="io-original">{image}</div></div>
        <script>
            const mask = document.querySelector("#io-overlay>img");
            const show = () => {{ document.querySelector("#io-original").style.visibility = "visible"; }};
            if (mask === null || mask.complete) show(); else mask.addEventListener("load", show);
        </script>"""
    back = side % "" + '<button id="io-revl-btn">Toggle Masks</button>'

    front_pages, back_pages, _start = cards.draw_new('<img src="masks.png">', css=css, qfmt=side % "{{Front}}", afmt=back)
    assert (len(front_pages), len(back_pages)) == (1, 1)
    assert _count(front_pages[0], GREEN) == 0 and _count(front_pages[0], RED) > 1000
    assert _count(front_pages[0], BLUE) > 1000 and _count(back_pages[0], GREEN) > 1000

    with pytest.raises(CardError, match="covers its image"):
        cards.draw_new('<img src="gone.png">', css=css, qfmt=side % "{{Front}}", afmt=back)


# Pages


@pytest.mark.parametrize("spacing", ["1", "1.15", "1.5", "2.3"])
def test_pages_break_between_lines(cards, spacing):
    front, _back, _start = cards.draw_new("Ifgjp<br>" * 40, css=f".card {{ line-height: {spacing} }}")
    lines = [_lines(page) for page in front]
    assert sum(map(len, lines)) == 40
    assert len({len(page) for page in lines[:-1]}) == 1  # every page but the last is as full as the others
    heights = [height for page in lines for height in page]
    assert max(heights) - min(heights) <= 1  # one that was cut would be shorter


def test_columns_whose_lines_dont_match(cards):
    table = '<table><tr><td>{}</td><td style="font-size: 13px">{}</td></tr></table>'
    front, _back, _start = cards.draw_new(table.format("Ifgjp<br>" * 25, "Ifgjp<br>" * 40))
    for left, right, count in ((10, 53, 25), (53, 320, 40)):
        lines = [height for page in front for height in _lines(page, left, right)]
        assert len(lines) >= count  # none is lost. Some are on two pages
        assert max(lines) - min(lines) <= 1


def test_only_pictures_taller_than_the_screen_are_cut(cards):
    for name, height in (("fits.png", 225), ("tall.png", 500)):
        Image.new("RGB", (300, height), GREEN).save(cards.media / name)
    front, _back, _start = cards.draw_new('One<br>two<br><img src="fits.png"><br>three')
    assert [_count(page, GREEN) > 0 for page in front] == [False, True, False]
    assert abs(_count(front[1], GREEN) - 300 * 225) < 1500

    front, _back, _start = cards.draw_new('<img src="tall.png">')
    assert len(front) == 3
    assert abs(sum(_count(page, GREEN) for page in front) - 300 * 500) < 3000


@pytest.mark.parametrize(
    "front",
    [
        "Short" + "<br>" * 60,
        '<div style="margin: 500px 0">Far down</div>',
        '<div style="height: 100vh">As tall as the screen</div>',
        '<div style="border: 1px solid; padding-bottom: 400px">A box with room to spare</div>',
        '<div style="position: absolute; top: 700px">Out of place</div>',
    ],
)
def test_there_are_no_blank_pages(cards, front):
    pages, _back, _start = cards.draw_new(front)  # which checks each page
    assert len(pages) == 1


def test_a_blank_side_leaves_the_card_out(cards):
    with pytest.raises(CardError, match="front is blank"):
        cards.draw_new("[sound:only.mp3]")
    with pytest.raises(CardError, match="back is blank"):
        cards.draw_new("Front", "[sound:only.mp3]", afmt="{{Back}}")


def test_the_back_starts_at_the_answer(cards):
    assert cards.draw_new("Short")[2] == 0
    front, back, start = cards.draw_new("line<br>" * 20, f'<b style="background: rgb{BLUE}">Answer</b>')
    assert start == len(front) - 1 > 0
    assert [_count(page, BLUE) > 20 for page in back] == [i == start for i in range(len(back))]
    # The line stays with the answer, even if there was room for it at the end of the page before.
    Image.new("RGB", (300, 200), GREEN).save(cards.media / "answer.png")
    _front, back, start = cards.draw_new("line<br>line", '<img src="answer.png">')
    assert start == 1 and _count(back[1], GREEN) > 50000
    assert cards.draw_new("line<br>" * 20, "No line", afmt="{{FrontSide}}{{Back}}")[2] == 0


# Width

# A red block, because it's easier to count than letters.
END = f'<b style="display: inline-block; padding: 10px 20px; background: rgb{RED}"></b>'


@pytest.mark.parametrize(
    "front",
    [
        f"<pre>def function(first_argument, second_argument, third_argument): return {END}</pre>",
        f'<div style="white-space: nowrap">{"words that never wrap " * 5}{END}</div>',
        f"{'x' * 200}{END}",
        f'<div style="width: 900px; text-align: right">{END}</div>',
        f'<table border="1"><tr>{"<td>Seven</td>" * 6}<td>{END}</td></tr></table>',
        f'<table width="2000"><tr>{"<td>Word</td>" * 3}<td align="right">{END}</td></tr></table>',
        f'<table><tr><td width="700">Wide</td><td>{"y" * 90}</td><td>{END}</td></tr></table>',
        f"<table><tr><td><pre>{'code = code + 1; ' * 9}{END}</pre></td></tr></table>",
        f'<div style="display: grid; grid-template-columns: 200px 200px">{"<i>cell</i>" * 3}{END}</div>',
        '<svg width="500" height="200" viewBox="0 0 500 200"><rect x="440" y="80" width="60" height="50" fill="red"/></svg>',
        f'<div style="overflow: auto; height: 50px">{"scroll<br>" * 12}{END}</div>',
    ],
)
def test_everything_fits_the_width(cards, front):
    pages, _back, _start = cards.draw_new(front)
    (shown,) = [page for page in pages if _count(page, RED) > 100]
    (left, _top, right, _bottom) = shown.convert("HSV").split()[1].point(lambda v: 255 if v > 200 else 0).getbbox()
    assert left >= 5 and right <= 315
    # All of it, at 60% of its size or more.
    assert _count(shown, RED) > 40 * 20 * 0.6 * 0.6 * 0.7


def test_a_table_shrinks_only_as_much_as_it_must(cards):
    def letter_height(columns):
        front, _back, _start = cards.draw_new(f"<table><tr>{'<td>WWW</td>' * columns}</tr></table>")
        return _lines(front[0])[0]

    normal, less, least, broken = (letter_height(columns) for columns in (3, 6, 8, 14))
    assert normal > less > least
    assert broken >= normal * 0.5  # never under 60%, give or take a pixel


# Placeholders


def _sides(cards, *args, **kwargs):
    card_id = cards.add(*args, **kwargs)
    with cards.open() as col:
        card = read_card(col, card_id)
    return card.front.split('<body class="card">')[1], card.back.split('<body class="card">')[1]


def test_sounds_are_removed(cards):
    front, back = _sides(cards, "One [sound:a.mp3]", "Two [sound:b.mp3]")
    assert "One" in front and "Two" in back
    assert "[" not in front + back


def test_typed_answers(cards):
    typing = "Basic (type in the answer)"
    front, back = _sides(cards, "Question", "The <i>answer</i> [sound:a.mp3]", model=typing)
    assert "[[" not in front and "answer" not in front
    assert "[" not in back and back.index("<hr id=answer>") < back.index("<div>The <i>answer</i> </div>")

    # The placeholder came with the front, so the line has to move above it.
    _front, back = _sides(cards, "Question", "Word", model=typing, afmt="{{FrontSide}}<hr id=answer>More")
    assert back.index("Question") < back.index("<hr id=answer>") < back.index("Word") < back.index("More")
    # In both places, it's only shown after the line.
    _front, back = _sides(cards, "Question", "Word", model=typing, afmt='{{FrontSide}}<hr id="answer">{{type:Back}}')
    assert back.count("Word") == 1 and back.index('<hr id="answer">') < back.index("Word")
    _front, back = _sides(cards, "Question", "Word", model=typing, afmt="{{type:nc:Back}}")
    assert back.count("Word") == 1 and "[" not in back

    template = "{{cloze:Text}} {{type:cloze:Text}}"
    text = "{{c1::Rome}} is in {{c2::Italy}}, not {{c1::Paris::which}}"
    front, back = _sides(cards, text, "", model="Cloze", qfmt=template, afmt=template)
    assert "[[" not in front + back and "<div>Rome, Paris</div>" in back


# Loading


def test_a_card_that_never_finishes_is_left_out(cards, monkeypatch):
    monkeypatch.setattr(render, "CARD_SECONDS", 0.5)
    for script in ("while (true) {}", "setTimeout(() => { while (true) {} }, 0)"):
        with pytest.raises(CardError, match="longer than"):
            cards.draw_new(f"Stuck <script>{script}</script>")


def test_pictures_added_by_a_script_and_fade_ins_are_waited_for(cards):
    Image.new("RGB", (100, 100), GREEN).save(cards.media / "late.png")
    fade = "<style>@keyframes in { from { opacity: 0 } } b { animation: in 9s; background: blue }</style><b>____</b>"
    script = "<script>const i = new Image(); i.src = 'late.png'; document.body.append(i);</script>"
    front, _back, _start = cards.draw_new(fade + script)
    assert _count(front[0], GREEN) > 9000 and _count(front[0], BLUE) > 300
