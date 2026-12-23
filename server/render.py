"""Turning a card into 320x240 pictures. The part that runs in the browser is card.js."""

import io
import logging
import re
import time
from dataclasses import dataclass
from html import unescape
from pathlib import Path
from typing import Any, List, Match, NamedTuple, Optional, Tuple
from urllib.parse import quote, unquote, urlsplit

from anki._backend import RustBackend
from anki.cards import Card
from anki.collection import Collection
from anki.media import MediaManager
from anki.sound import strip_av_refs
from PIL import Image, ImageChops, ImageDraw
from playwright.sync_api import Error, Page, Route, TimeoutError, sync_playwright

log = logging.getLogger(__name__)

WIDTH = 320
HEIGHT = 240
MARGIN = 10
CARD_SECONDS = 5  # the longest one card may take
_MAX_HEIGHT = 16000  # of a side. The browser can't take a taller picture, and it's 66 screens

# A made-up host. Nothing is sent to it: every request for it is answered here, from memory or the media folder.
_HOST = "card.invalid"
_PAGE_URL = f"http://{_HOST}/"
_REMOTE_TYPES = {"image", "stylesheet", "font"}

_CARD_JS = (Path(__file__).parent / "card.js").read_text(encoding="utf-8")

_TYPE_ANSWER = re.compile(r"\[\[type:(.+?)\]\]")
_ANSWER_LINE = re.compile(r"<hr\s[^>]*\bid\s*=\s*[\"']?answer\b[^>]*>", re.IGNORECASE)
# What Anki makes of its own image occlusion shapes, and the element its template draws them on.
_OCCLUSION = re.compile(r'<div class="cloze(-inactive|-highlight)?" data-ordinal=|image-occlusion-canvas')


class CardError(Exception):
    """This card can't be shown. Leave it out."""


@dataclass(frozen=True)
class CardHtml:
    card_id: int
    front: str  # the page, with media file names as the card has them. render() makes addresses of them
    back: str
    is_occlusion: bool = False  # Anki's own image occlusion, which card.js has to draw


@dataclass(frozen=True)
class CardPages:
    front: List[bytes]  # one JPEG per page
    back: List[bytes]
    back_start: int  # the page of the back where the answer starts


def read_card(col: Collection, card_id: int) -> CardHtml:
    """Everything render() needs from the collection, so that it can be closed first."""
    # Card.question() doesn't raise if the template is broken: it returns the error's text. This does raise.
    rendered = col._backend.render_existing_card(card_id=card_id, browser=False, partial_render=True)
    if rendered.is_empty:
        raise CardError("its front is blank")
    card = col.get_card(card_id)
    output = card.render_output()
    front = _TYPE_ANSWER.sub("", strip_av_refs(output.question_text))
    back = _show_typed_answer(col, card, strip_av_refs(output.answer_text))
    is_occlusion = bool(_OCCLUSION.search(front))
    front, back = (_page_html(side, output.css) for side in (front, back))
    return CardHtml(card_id, front, back, is_occlusion)


def _show_typed_answer(col: Collection, card: Card, back: str) -> str:
    """Puts the right answer where Anki would compare it with what was typed. It can be the only place it is."""
    places = list(_TYPE_ANSWER.finditer(back))
    line = _ANSWER_LINE.search(back)
    if places and line and places[0].start() < line.start():
        # The first came with the front.
        if places[-1].start() > line.start():
            back = _TYPE_ANSWER.sub("", back[: line.start()]) + back[line.start() :]
        else:
            # As in Anki, the line moves to above the answer.
            back = back[: places[0].start()] + line[0] + back[places[0].start() : line.start()] + back[line.end() :]
    return _TYPE_ANSWER.sub(lambda match: f"<div>{_typed_answer(col, card, match[1])}</div>", back)


def _typed_answer(col: Collection, card: Card, reference: str) -> str:
    """The answer to a `{{type:...}}`, such as `Back`, `nc:Back` or `cloze:Text`."""
    *filters, name = reference.split(":")
    note = card.note()
    if name not in note:
        return ""
    text = note[name]
    if "cloze" in filters:
        text = col.extract_cloze_for_typing(text, card.ord + 1)
    return re.sub(r"\[sound:.*?\]", "", text)


def _is_file(path: Path) -> bool:
    try:
        return path.is_file()
    except (OSError, ValueError):  # such as a data: address, which is too long for a file name
        return False


def _page_html(body: str, css: str) -> str:
    # The card's own styles have a tag to themselves, because @import only works at the start of one.
    return f"""<!DOCTYPE html>
<html>
<head>
    <meta charset="utf-8">
    <style>
        body {{
            font-family: Arial, sans-serif;
            background-color: white;
            color: black;
            overflow-wrap: break-word;
        }}
        li {{ text-align: start; }}
        pre {{ text-align: left; }}
    </style>
    <style>{css}</style>
    <style>
        html, body {{
            height: auto !important;
            overflow: visible !important;
        }}
        body {{
            margin: 0 !important;
            padding: {MARGIN}px !important;
            width: {WIDTH}px !important;
            min-width: 0 !important;
            max-width: none !important;
            box-sizing: border-box !important;
        }}
        .card {{
            text-align: center;
            font-size: 20px;
        }}
        img {{
            max-width: 100%;
            height: auto;
        }}
    </style>
</head>
<body class="card">
{body}
</body>
</html>
"""


class Renderer:
    """A headless browser. Use it in a `with` block, on one thread."""

    def __init__(self, media_dir: Path):
        self._media_dir = media_dir.resolve()
        # Anki only escapes names with a collection open. An empty one in memory leaves the real one free.
        self._anki = RustBackend()
        self._anki.open_collection(collection_path=":memory:", media_folder_path="", media_db_path="")

    def __enter__(self) -> "Renderer":
        self._playwright = sync_playwright().start()
        try:
            self._browser = self._playwright.chromium.launch(headless=True)
        except BaseException:
            self._playwright.stop()
            raise
        return self

    def __exit__(self, *_exc) -> None:
        try:
            self._browser.close()
        finally:
            self._playwright.stop()

    @property
    def alive(self) -> bool:
        return self._browser.is_connected()

    def render(self, card: CardHtml) -> CardPages:
        # A new page each time, so that one card's scripts can't affect the next.
        page = self._browser.new_page(viewport={"width": WIDTH, "height": HEIGHT})
        try:
            tab = _Tab(page, time.monotonic() + CARD_SECONDS)
            page.add_init_script(_CARD_JS)
            page.route("**/*", lambda route: self._answer_request(route, card.card_id, html))
            html = self._escape_media_names(card.front)
            front, _start = _render_side(tab, "front", card.is_occlusion)
            html = self._escape_media_names(card.back)
            back, back_start = _render_side(tab, "back", card.is_occlusion)
            return CardPages(front, back, back_start)
        except TimeoutError as error:
            raise CardError(f"it took longer than {CARD_SECONDS} seconds to draw") from error
        finally:
            page.close()

    def _escape_media_names(self, text: str) -> str:
        """Makes the media file names in a card's HTML work as addresses: `C# chord.png` has to be `C%23%20chord.png`.

        It depends on which files there are, so it has to wait until new ones have been synced.
        """

        def escape(match: Match) -> str:
            name = unescape(match["fname"])
            if not _is_file(self._media_dir / name):
                return match[0]
            start, end = (at - match.start() for at in match.span("fname"))
            return match[0][:start] + quote(name) + match[0][end:]

        # Anki's own escaping leaves % and ? alone, since the name may be escaped already or be a web address. A name
        # that is a file's exact name can't be either, so escape all of it first.
        for pattern in MediaManager.html_media_regexps:
            text = re.sub(pattern, escape, text)
        return self._anki.encode_iri_paths(text)

    def _answer_request(self, route: Route, card_id: int, html: str) -> None:
        url = urlsplit(route.request.url)
        if url.hostname != _HOST:
            # Pictures that a card links to on the web still work, as in Anki.
            if route.request.resource_type in _REMOTE_TYPES:
                route.continue_()
            else:
                route.abort()
        elif url.path == "/":
            route.fulfill(content_type="text/html; charset=utf-8", body=html)
        else:
            file = self._media_file(unquote(url.path))
            if file:
                route.fulfill(path=file)
            else:
                log.warning("Card %s uses a media file that isn't there", card_id)
                route.fulfill(status=404)

    def _media_file(self, url_path: str) -> Optional[Path]:
        try:
            file = (self._media_dir / url_path.lstrip("/")).resolve()
            return file if self._media_dir in file.parents and file.is_file() else None
        except (OSError, ValueError):
            return None


class _Tab:
    """A browser page that gives up at the deadline, even if the card's scripts never finish."""

    def __init__(self, page: Page, deadline: float):
        self._page = page
        self._deadline = deadline

    def _milliseconds_left(self) -> float:
        return max(1.0, (self._deadline - time.monotonic()) * 1000)  # 0 would mean no limit

    def load(self) -> None:
        self._page.goto(_PAGE_URL, wait_until="load", timeout=self._milliseconds_left())

    def call(self, function: str, *args) -> Any:
        """Calls one of card.js's functions."""
        # Not page.evaluate(), which has no time limit.
        script = f"(args) => handheld.{function}(args)"
        try:
            return self._page.wait_for_function(script, arg=args, timeout=self._milliseconds_left()).json_value()
        except TimeoutError:
            raise
        except Error as error:
            message = str(error).splitlines()[0]
            raise CardError(message.split("Error: ", 1)[-1]) from error

    def screenshot(self, left: float = 0, top: float = 0, width: float = WIDTH, height: float = HEIGHT) -> Image.Image:
        clip = {"x": left, "y": top, "width": width, "height": height}
        png = self._page.screenshot(full_page=True, clip=clip, timeout=self._milliseconds_left())
        return Image.open(io.BytesIO(png)).convert("RGB")


def _render_side(tab: _Tab, side: str, is_occlusion: bool) -> Tuple[List[bytes], int]:
    """The side's pages, and which of them has the start of the answer."""
    is_front = side == "front"
    tab.load()
    layout = tab.call("layout", is_front, is_occlusion)
    if layout["height"] > _MAX_HEIGHT:
        raise CardError(f"its {side} is too long")
    image = tab.screenshot(height=max(HEIGHT, layout["height"]))
    pages = _split(image, [_Block(*block) for block in layout["blocks"]], layout["answer"])
    if not pages:
        raise CardError(f"its {side} is blank")

    if layout["occlusion"]:
        left, top, width, height = layout["occlusion"]
        if is_front:
            box = [round(at) for at in (left, top, left + width, top + height)]
            _check_covered(tab, image.crop(box), (box[0], box[1], box[2] - box[0], box[3] - box[1]))
        if layout["zoom"]:
            tab.call("zoom")
            zoomed = tab.screenshot()
            if is_front:
                _check_covered(tab, zoomed, (0, 0, WIDTH, HEIGHT))
            shown_on = next(i for i, page in enumerate(pages) if page.bottom > top)
            pages.insert(shown_on + 1, _Page(top, top, zoomed))

    answer_page = 0
    if layout["answer"]:
        answer_page = next((i for i, page in enumerate(pages) if page.bottom > layout["answer"][0]), 0)
    return [_jpeg(page.image) for page in pages], answer_page


def _check_covered(tab: _Tab, picture: Image.Image, place: Tuple[float, float, float, float]) -> None:
    """Raises CardError unless hiding the image changes nothing where the answer is.

    This looks at the finished picture, so it doesn't matter why the image would show: a see-through color, the
    card's own styles, or a mistake in card.js.
    """
    tab.call("hideImage")
    changed = ImageChops.difference(picture, tab.screenshot(*place)).convert("L")
    tab.call("showAskedShapes")
    # Only where the shape covers the whole pixel, not on its edge.
    asked = tab.screenshot(*place).convert("L").point(lambda value: 255 if value == 0 else 0)
    if not asked.getbbox():
        raise CardError("its masks are too small to see, or something hides them")
    if ImageChops.multiply(changed, asked).getextrema()[1] > 8:
        raise CardError("its front would show the answer")


# Cutting a side into pages

class _Block(NamedTuple):
    """Something a page shouldn't cut through: a line of text, a picture, a table row."""

    left: float
    top: float
    right: float
    bottom: float
    is_text: bool

    @property
    def height(self) -> float:
        return self.bottom - self.top

    @property
    def slack(self) -> float:
        """How far it may reach into its neighbors. Tightly set lines of text overlap a little."""
        return self.height * 0.2 if self.is_text else 0.5


class _Page(NamedTuple):
    top: float
    bottom: float
    image: Image.Image


def _split(image: Image.Image, blocks: List[_Block], answer: Optional[List[float]]) -> List[_Page]:
    image = image.copy()
    fill = image.getpixel((0, 0))
    blocks = blocks + _keep_answer_line_with_answer(blocks, answer)
    small = [block for block in blocks if block.height <= HEIGHT]
    # How much there is to see in each row of pixels.
    seen = ImageChops.difference(image, Image.new("RGB", image.size, fill)).convert("L")
    rows = list(seen.resize((1, image.height), Image.BOX).getdata())
    pages: List[_Page] = []
    start = 0
    while True:
        rest = image.crop((0, start, WIDTH, max(image.height, start + 1)))
        ink = ImageChops.difference(rest, Image.new("RGB", rest.size, fill)).getbbox()
        # Borders alone aren't worth another page.
        if start >= image.height or not ink or (pages and not any(block.bottom > start + 1 for block in blocks)):
            return pages
        first = start + ink[1]
        top = first - _margin(blocks, start, first)
        limit = top + HEIGHT
        end: Optional[int] = limit
        if any(block.bottom > limit for block in blocks):
            end = _last_cut(rows, blocks, first, limit)
            if end is None and not any(block.top < limit < block.bottom for block in small):
                end = limit  # only something taller than a screen is in the way, so cut it
            if end is None:
                end = _last_cut(rows, small, first, limit)
        cut_off: List[_Block] = []
        following = end
        if end is None:
            # There's no clean cut, such as between two columns whose lines don't match. Leave out what doesn't fit,
            # and start the next page early enough to show it whole.
            end = limit
            cut_off = [block for block in small if block.top < limit < block.bottom]
            following = max(first + 1, int(min(block.top for block in cut_off)))

        page = Image.new("RGB", (WIDTH, HEIGHT), fill)
        page.paste(image.crop((0, start, WIDTH, min(end, image.height))), (0, start - top))
        _erase(page, cut_off, top, fill)
        pages.append(_Page(top, end, page))
        if cut_off:
            _erase(image, [b for b in small if b.top < following - 0.5 and following < b.bottom <= limit + 0.5], 0, fill)
        start = following


def _keep_answer_line_with_answer(blocks: List[_Block], answer: Optional[List[float]]) -> List[_Block]:
    if not answer:
        return []
    line, after = answer
    following = min((block for block in blocks if block.top >= after - 0.5), key=lambda b: b.top, default=None)
    if not following or following.bottom - line > HEIGHT:
        return []
    return [_Block(0, line, WIDTH, following.bottom - following.slack, False)]


def _margin(blocks: List[_Block], start: int, first: int) -> int:
    """How much space to leave above a page's first row: less if a picture needs it, none in the middle of one."""
    opening = [block for block in blocks if block.top < first + 1 and block.bottom > first + 1]
    if any(block.height > HEIGHT and block.top < start for block in opening):
        return 0
    tallest = max((block.bottom - first for block in opening if block.height <= HEIGHT), default=0)
    return max(0, min(MARGIN, int(HEIGHT - tallest)))


def _last_cut(rows: List[int], blocks: List[_Block], first: int, limit: int) -> Optional[int]:
    """The lowest place down to `limit` where a page can end without cutting through a block."""
    for y in sorted({block.top for block in blocks if first < block.top <= limit}, reverse=True):
        above = [block for block in blocks if block.top < y and block.bottom - block.slack <= y]
        below = [block for block in blocks if block.top + block.slack >= y and block not in above]
        if len(above) + len(below) < len(blocks):
            continue  # it goes through one
        lowest, highest = max((block.bottom for block in above), default=y), min(block.top for block in below)
        cut = round(highest)
        if lowest > highest:
            # They overlap, but the letters in them mostly don't.
            choices = range(cut, max(cut, min(round(lowest), limit, len(rows) - 1)) + 1)
            cut = min(choices, key=lambda row: (rows[row], -row))
            if rows[cut] and not (_meet(above, below, cut) and _meet(below, above, cut)):
                continue  # they're side by side, not one above the other, so this would cut one for nothing
        if first < cut <= limit:
            return cut
    return None


def _meet(blocks: List[_Block], others: List[_Block], y: int) -> bool:
    """Whether every block that reaches past `y` runs into one of the others."""
    return all(
        any(o.left < b.right and b.left < o.right and o.top < b.bottom and b.top < o.bottom for o in others)
        for b in blocks
        if b.top < y - 0.5 and b.bottom > y + 0.5
    )


def _erase(image: Image.Image, blocks: List[_Block], top: int, fill: Tuple[int, int, int]) -> None:
    draw = ImageDraw.Draw(image)
    for block in blocks:
        draw.rectangle((block.left - 1, block.top - top - 1, block.right + 1, block.bottom - top + 1), fill=fill)


def _jpeg(image: Image.Image) -> bytes:
    jpeg = io.BytesIO()
    # Not progressive: the device can't decode those.
    image.save(jpeg, "JPEG", quality=85, progressive=False)
    return jpeg.getvalue()
