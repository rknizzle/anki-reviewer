"""Making bundles of card pictures in the background, and keeping the last few on disk."""

import hashlib
import json
import logging
import re
import secrets
import shutil
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from server.ankiweb import AnkiWeb
from server.collection import media_dir, open_collection
from server.config import Config
from server.errors import NotFound, NotReady, ServerError
from server.ledger import Ledger
from server.queue import ChosenCard, choose_cards
from server.render import CardHtml, Renderer, read_card

log = logging.getLogger(__name__)

KEEP = 3
COLLECTION_WAIT_S = 120  # nobody is waiting for a reply here, so give a slow sync time to finish
MEDIA_WAIT_S = 120
MANIFEST = "manifest.json"
PACK = "pack.bin"
_ID = re.compile(r"[0-9]{13}-[0-9a-f]{8}")  # when it was asked for, so that names sort by age, and a random part


@dataclass
class _Job:
    """A bundle that isn't on disk: still building, or failed."""

    bundle_id: str
    done: int = 0
    total: int = 0
    error: Optional[str] = None


class Bundles:
    def __init__(self, config: Config, ankiweb: AnkiWeb):
        self._config = config
        self._ankiweb = ankiweb
        self._cache = config.cache_dir
        self._lock = threading.Lock()  # guards the two below and what's in the cache folder
        self._building: Optional[_Job] = None
        self._failed: Dict[str, _Job] = {}
        self._cache.mkdir(parents=True, exist_ok=True)
        for leftover in self._cache.glob("*.tmp"):
            shutil.rmtree(leftover)

    def start(self, limit: int) -> str:
        """Starts making a bundle and returns its ID, or the ID of the one already being made."""
        with self._lock:
            if self._building is None:
                # The thread opens it again later. This is only so that the device hears at once if it's busy.
                with open_collection(self._config.collection_dir):
                    pass
                job = _Job(f"{_now_ms():013d}-{secrets.token_hex(4)}")
                threading.Thread(target=self._run, args=(job, limit), name="bundle", daemon=True).start()
                self._building = job
            return self._building.bundle_id

    def status(self, bundle_id: str) -> dict:
        with self._lock:
            job = self._job(bundle_id)
            if job:
                status = "failed" if job.error else "building"
                return {"status": status, "done": job.done, "total": job.total, "error": job.error}
            manifest = json.loads((self._folder(bundle_id) / MANIFEST).read_text())
            count = len(manifest["cards"])
            return {"status": "ready", "done": count, "total": count, "error": None}

    def file(self, bundle_id: str, name: str) -> Path:
        """The path of a ready bundle's MANIFEST or PACK."""
        with self._lock:
            if self._job(bundle_id):
                raise NotReady("That bundle isn't ready.")
            return self._folder(bundle_id) / name

    def _job(self, bundle_id: str) -> Optional[_Job]:
        if self._building and self._building.bundle_id == bundle_id:
            return self._building
        return self._failed.get(bundle_id)

    def _folder(self, bundle_id: str) -> Path:
        folder = self._cache / bundle_id
        if not _ID.fullmatch(bundle_id) or not folder.is_dir():
            raise NotFound("There is no such bundle. It may have been deleted.")
        return folder

    # Everything below runs on the bundle's thread.

    def _run(self, job: _Job, limit: int) -> None:
        temporary = self._cache / f"{job.bundle_id}.tmp"
        try:
            temporary.mkdir()
            created_at_ms, cards = self._read_cards(job, limit)
            if cards:
                self._ankiweb.sync_media(MEDIA_WAIT_S)  # the pictures on them. This leaves the collection free
            self._write(job, temporary, created_at_ms, cards)
            with self._lock:
                temporary.rename(self._cache / job.bundle_id)
                self._building = None
                self._delete_old(job.bundle_id)
            log.info("Bundle %s is ready: %d cards", job.bundle_id, job.total)
        except BaseException as error:  # whatever happens, the device must not wait forever
            log.exception("Bundle %s failed", job.bundle_id)
            shutil.rmtree(temporary, ignore_errors=True)
            with self._lock:
                if self._building is job:
                    job.error = error.code if isinstance(error, ServerError) else ServerError.code
                    self._building = None
                    self._failed[job.bundle_id] = job
                    for old in list(self._failed)[:-KEEP]:
                        del self._failed[old]

    def _read_cards(self, job: _Job, limit: int) -> Tuple[int, List[Tuple[ChosenCard, CardHtml]]]:
        """Chooses the cards and reads them in one opening, so that nothing can change in between."""
        directory = self._config.collection_dir
        with open_collection(directory, wait_s=COLLECTION_WAIT_S) as col:
            # If this fails, the cards here are still worth studying: an upload checks again for reviews done elsewhere.
            self._ankiweb.try_sync(col)
            created_at_ms = _now_ms()
            chosen = choose_cards(col, self._config.decks, limit)
            cards = []
            for card in chosen:
                try:
                    cards.append((card, read_card(col, card.card_id)))
                except Exception as error:
                    log.warning("Left card %s out of the bundle: %s", card.card_id, error)
            if chosen and not cards:
                raise RuntimeError("None of the cards could be read")
            job.total = len(cards)
            last_revlog_ids = {
                card.card_id: col.db.scalar("select max(id) from revlog where cid = ?", card.card_id) or 0
                for card, _html in cards
            }
            with Ledger(directory) as ledger:
                ledger.add_bundle(job.bundle_id, created_at_ms, last_revlog_ids)
        return created_at_ms, cards

    def _write(
        self, job: _Job, folder: Path, created_at_ms: int, cards: List[Tuple[ChosenCard, CardHtml]]
    ) -> None:
        entries = []
        size = 0
        digest = hashlib.sha256()
        with (folder / PACK).open("wb") as pack:

            def add(pages: List[bytes]) -> List[List[int]]:
                nonlocal size
                places = []
                for page in pages:
                    pack.write(page)
                    digest.update(page)
                    places.append([size, len(page)])
                    size += len(page)
                return places

            if cards:
                with Renderer(media_dir(self._config.collection_dir)) as renderer:
                    for card, html in cards:
                        try:
                            pages = renderer.render(html)
                        except Exception as error:
                            if not renderer.alive:
                                raise
                            log.warning("Left card %s out of the bundle: %s", card.card_id, error)
                            job.total -= 1
                            continue
                        entries.append(
                            {
                                "card_id": str(card.card_id),
                                "front": add(pages.front),
                                "back": add(pages.back),
                                "back_start": pages.back_start,
                                "steps_left": card.steps_left,
                                "fail_steps": card.fail_steps,
                            }
                        )
                        job.done += 1
                if not entries:
                    raise RuntimeError("None of the cards could be turned into pictures")
        manifest = {
            "version": 1,
            "bundle_id": job.bundle_id,
            "created_at_ms": created_at_ms,
            "pack_size": size,
            "pack_sha256": digest.hexdigest(),
            "cards": entries,
        }
        (folder / MANIFEST).write_text(json.dumps(manifest, separators=(",", ":")))

    def _delete_old(self, newest: str) -> None:
        # The newest is kept by name, in case the computer's clock went back. The ledger remembers the others.
        others = sorted(p.name for p in self._cache.iterdir() if _ID.fullmatch(p.name) and p.name != newest)
        for name in others[: -(KEEP - 1)]:
            shutil.rmtree(self._cache / name, ignore_errors=True)


def _now_ms() -> int:
    return int(time.time() * 1000)
