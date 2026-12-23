"""Turning a card into 320x240 pictures."""

import io
import logging
import re
from dataclasses import dataclass
from html import unescape
from pathlib import Path
from typing import List, Match, Optional
from urllib.parse import quote, unquote, urlsplit

from anki.collection import Collection
from PIL import Image
from playwright.sync_api import Page, Route, sync_playwright

log = logging.getLogger(__name__)

WIDTH = 320
HEIGHT = 240

# A made-up host. Nothing is sent to it: every request for it is answered here, from memory or the media folder.
_HOST = "card.invalid"
_PAGE_URL = f"http://{_HOST}/"
_REMOTE_TYPES = {"image", "stylesheet", "font"}


class CardError(Exception):
    """This card can't be shown. Leave it out."""


@dataclass(frozen=True)
class CardHtml:
    card_id: int
    front: str
    back: str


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
    output = col.get_card(card_id).render_output()
    front, back = _escape_media_names(col, output.question_text), _escape_media_names(col, output.answer_text)
    return CardHtml(card_id, _page_html(front, output.css), _page_html(back, output.css))


def _escape_media_names(col: Collection, text: str) -> str:
    """Makes the media file names in a card's HTML work as addresses: `C# chord.png` has to be `C%23%20chord.png`."""
    media = Path(col.media.dir())

    def escape(match: Match) -> str:
        name = unescape(match["fname"])
        if not _is_file(media / name):
            return match[0]
        start, end = (at - match.start() for at in match.span("fname"))
        return match[0][:start] + quote(name) + match[0][end:]

    # Anki's own escaping leaves % and ? alone, since the name may be escaped already or be a web address. A name that
    # is a file's exact name can't be either, so escape all of it first.
    for pattern in col.media.html_media_regexps:
        text = re.sub(pattern, escape, text)
    return col.media.escape_media_filenames(text)


def _is_file(path: Path) -> bool:
    try:
        return path.is_file()
    except (OSError, ValueError):  # such as a data: address, which is too long for a file name
        return False


def _page_html(body: str, css: str) -> str:
    return f"""<!DOCTYPE html>
<html>
<head>
    <meta charset="utf-8">
    <style>
        body {{
            margin: 0;
            padding: 10px;
            width: {WIDTH}px;
            box-sizing: border-box;
            font-family: Arial, sans-serif;
            background-color: white;
            color: black;
        }}
        {css}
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
        return CardPages(front=self._render_side(card, card.front), back=self._render_side(card, card.back), back_start=0)

    def _render_side(self, card: CardHtml, html: str) -> List[bytes]:
        # A new page each time, so that one card's scripts can't affect the next.
        page = self._browser.new_page(viewport={"width": WIDTH, "height": 3000})
        try:
            page.route("**/*", lambda route: self._answer_request(route, card.card_id, html))
            page.goto(_PAGE_URL, wait_until="networkidle")
            return _slice(_screenshot(page))
        finally:
            page.close()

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


def _screenshot(page: Page) -> Image.Image:
    height = max(HEIGHT, page.evaluate("document.body.scrollHeight"))
    png = page.screenshot(full_page=True, clip={"x": 0, "y": 0, "width": WIDTH, "height": height})
    return Image.open(io.BytesIO(png)).convert("RGB")


def _slice(image: Image.Image) -> List[bytes]:
    pages = []
    for top in range(0, image.height, HEIGHT):
        page = Image.new("RGB", (WIDTH, HEIGHT), (255, 255, 255))
        page.paste(image.crop((0, top, WIDTH, min(top + HEIGHT, image.height))), (0, 0))
        jpeg = io.BytesIO()
        # Not progressive: the device can't decode those.
        page.save(jpeg, "JPEG", quality=85, progressive=False)
        pages.append(jpeg.getvalue())
    return pages
