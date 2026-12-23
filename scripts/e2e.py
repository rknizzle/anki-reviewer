"""The whole project, end to end, on this Mac: venv/bin/python -W ignore scripts/e2e.py [--pictures FOLDER]

A throwaway collection, Anki's own sync server in place of AnkiWeb, the real server, and the device's logic in the
simulator. Then the T4 build and the case. Everything it makes is in a temporary folder, except the pictures, which it
keeps and names. It needs what AGENTS.md's Commands section sets up, and PrusaSlicer.
"""

import os

# Before anything imports anki: nothing may leave this computer. Nothing listens on port 9.
os.environ.update({name: "http://127.0.0.1:9" for name in ("HTTP_PROXY", "HTTPS_PROXY", "http_proxy", "https_proxy")})
os.environ.update({name: "127.0.0.1,localhost" for name in ("NO_PROXY", "no_proxy")})

import argparse
import io
import json
import re
import shutil
import subprocess
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "tests")]

# The tests' own helpers: a throwaway collection, the sync server, the server and the simulator.
from conftest import KEY, Anki, now_ms  # noqa: E402
from test_ankiweb import PASSWORD, USERNAME, Copy, SyncServer  # noqa: E402
from test_simulator import Server, Simulator  # noqa: E402

from flask import request  # noqa: E402
from PIL import Image, ImageDraw, ImageFont  # noqa: E402

from server.config import load_config  # noqa: E402

FIRMWARE = ROOT / "firmware"
CAD_PYTEST = [str(ROOT / "cad" / ".venv" / "bin" / "python"), "-m", "pytest", "-c", str(ROOT / "cad" / "pyproject.toml"),
              "-q", "-p", "no:cacheprovider", str(ROOT / "cad" / "tests")]
RATINGS = {"again": 1, "good": 3}
GREEN, BLUE = (0, 150, 0), (0, 60, 220)


def check(condition, what):
    if not condition:
        raise AssertionError(what)


def passed(point, what):
    print(f"PASS {point}: {what}", flush=True)


def command(words, extra_env=None, timeout=900):
    """Runs a build tool. PlatformIO may have to download libraries, so it doesn't get the dead proxy."""
    env = {name: value for name, value in os.environ.items() if not name.lower().endswith("_proxy")}
    env.update(extra_env or {})
    done = subprocess.run(words, env=env, cwd=ROOT, capture_output=True, text=True, timeout=timeout)
    check(done.returncode == 0, f"{' '.join(map(str, words))} failed:\n{done.stdout[-4000:]}{done.stderr[-4000:]}")
    return done.stdout


def settings_for(work, sync_server):
    """server_config.json and a made-up login in the temporary folder, loaded as the server loads them."""
    (work / "anki_credentials.json").write_text(json.dumps({"username": USERNAME, "password": PASSWORD}))
    (work / "server_config.json").write_text(json.dumps(
        {"access_key": KEY, "collection_dir": "server", "ankiweb": True, "ankiweb_endpoint": sync_server.endpoint}
    ))
    config = load_config(work)
    check(config.ankiweb is not None and urlsplit(config.ankiweb.endpoint).hostname == "127.0.0.1",
          "refusing to start: the sync endpoint has to be on 127.0.0.1, or the real AnkiWeb could be contacted")
    folder = config.collection_dir.resolve()
    check(work.resolve() in folder.parents and not {"db", "db2", "db-backup"} & set(folder.parts),
          f"refusing to use the collection in {folder}: only one in the temporary folder")
    return config


def picture(draw_on, size=(640, 480)):
    image = Image.new("RGB", size, "white")
    draw_on(ImageDraw.Draw(image))
    return image


def seed(anki):
    """A plain, a long, an image, a built-in image occlusion and a new card: {card ID: kind}."""
    # Small enough to share the first page with its question: a picture that doesn't fit goes whole onto the next one.
    circle = picture(lambda draw: draw.ellipse((80, 10, 220, 150), fill=BLUE), (300, 160))
    png = io.BytesIO()
    circle.save(png, "PNG")
    with anki.open() as col:
        col.media.write_data("e2e-circle.png", png.getvalue())

    def diagram(draw):
        font = ImageFont.load_default(size=44)
        draw.text((150, 60), "Which part is hidden?", fill="black", font=font)
        draw.rectangle((160, 144, 479, 287), fill=GREEN)
        draw.text((190, 190), "Mitochondrion", fill="white", font=font)

    mask = "{{c1::image-occlusion:rect:left=.25:top=.3:width=.5:height=.3}}"
    return {
        anki.add_review_card(front="What is the capital of France?"): "plain",
        anki.add_review_card(front="A long question<br>" + "with one more line<br>" * 30): "long",
        anki.add_review_card(front='Which shape is this?<br><img src="e2e-circle.png">'): "image",
        anki.add_occlusion(picture(diagram), mask, header="Cell")[1]: "occlusion",
        anki.add_new_card(front="A card never seen before"): "new",
    }


def near(path, color, slack=60):
    """How many pixels of a picture are about this color."""
    with Image.open(path) as image:
        return sum(count for count, pixel in image.convert("RGB").getcolors(1 << 16)
                   if all(abs(a - b) <= slack for a, b in zip(pixel, color)))


def review_everything(simulator):
    """Turns the device on and answers until nothing is left, in one go. The first answer is Again.

    Returns [(card ID, rating)] and {(card ID, side): the picture on the screen}.
    """
    words = ["good"]
    for number in range(30):  # more than are needed: presses on the home screen afterwards do no harm
        words += ["good", "wait 500", "again" if number == 0 else "good"]
    code, states, output = simulator.run_any(*words)
    check(code == 0, output)

    screens, last = {}, None
    state_number = 0
    for line in output.splitlines():
        shown = re.match(r"\s+(\d{4}\.png) ", line)
        if shown:
            last = simulator.out / shown[1]
        elif not line.startswith(" ") and ": screen=" in line:
            state = states[state_number]
            state_number += 1
            if state["screen"] in ("front", "back"):
                screens.setdefault((int(state["card"]), state["screen"]), last)

    answers, unsent = [], 0
    for before, state in zip(states, states[1:]):
        if int(state["unsent"]) > unsent:
            unsent = int(state["unsent"])
            answers.append((int(before["card"]), words[len(answers) * 3 + 3]))
    check(states[-1]["left"] == "0", f"cards are left: {states[-1]}")
    return answers, screens


def history(anki):
    with anki.open() as col:
        return [tuple(row) for row in col.db.all("select id, cid, ease from revlog order by id")]


def the_story(work, pictures):
    """Points 1 to 5."""
    build = FIRMWARE / ".pio" / "build-for-e2e"
    command(["pio", "run", "-s", "-e", "sim", "-d", str(FIRMWARE)], {"PLATFORMIO_BUILD_DIR": str(build)})
    program = work / "program"
    shutil.copy(build / "sim" / "program", program)

    anki = Anki(work / "server")
    kinds = seed(anki)
    (work / "syncserver").mkdir()
    sync_server = SyncServer(work / "syncserver")
    server = None
    try:
        sync_server.replace_with(anki)
        config = settings_for(work, sync_server)
        passed(1, f"a throwaway collection with {', '.join(kinds.values())} cards is on a local sync server")

        uploads = []
        server = Server(config)
        server._app.before_request(
            lambda: uploads.append(request.get_json(silent=True)) if request.path == "/api/v1/reviews" else None
        )
        server.start()
        (work / "device").mkdir()
        simulator = Simulator(program, work / "device", server.port)
        started = now_ms()
        state = simulator.run("hold-down")[-1]
        check((state["screen"], state["left"], state["unsent"]) == ("home", "5", "0"), f"the first sync: {state}")
        server.stop()
        check("Can't reach the server" in simulator.run("hold-down")[-1]["message"], "the server isn't stopped")
        answers, screens = review_everything(simulator)
        # The simulator skips its waits, so the device's clock is ahead by as long as they add up to, and the server would
        # take a time in the future to be now.
        time.sleep(len(answers) * 0.5 + 0.5)
        finished = now_ms()
        check({card for card, _rating in answers} == set(kinds), f"not every card was answered: {answers}")
        failed = answers[0][0]
        check(sum(card == failed for card, _rating in answers) > 1, "the failed card didn't come back")
        check(history(anki) == [], "the collection changed while the server was off")
        passed(2, f"synced, then {len(answers)} answers on {len(kinds)} cards with the server stopped; "
                  f"the {kinds[failed]} card was failed and came back")

        server.start()
        state = simulator.run("lose-reply", "hold-down")[-1]
        check((state["screen"], state["unsent"]) == ("message", str(len(answers))), f"the reply wasn't lost: {state}")
        applied = history(anki)
        check(len(applied) == len(answers), f"the server applied {len(applied)} of {len(answers)} before the cut")
        state = simulator.run("hold-down")[-1]
        check((state["unsent"], state["message"]) == ("0", ""), f"the second upload: {state}")
        applied = history(anki)
        check([(card, ease) for _id, card, ease in applied] == [(card, RATINGS[rating]) for card, rating in answers],
              f"the history {applied} isn't the answers {answers}, each once")
        sent = [review["answered_at_ms"] for review in uploads[0]["reviews"]]
        check(len(uploads) >= 2 and [row[0] for row in applied] == sorted(sent),
              f"the history's times {[row[0] for row in applied]} aren't the device's {sorted(sent)}")
        check(all(started <= row[0] <= finished for row in applied), "an answer's time isn't when it was given")
        passed(3, f"the reply was lost after the server applied the answers; after sending again, all {len(answers)} "
                  "are in Anki's history exactly once, each with the time it was answered")

        phone = Copy(work / "phone", sync_server)
        check(history(phone) == applied, f"the second copy has {history(phone)}")
        passed(4, "a second copy, synced from the local sync server, has the same history")

        occlusion = next(card for card, kind in kinds.items() if kind == "occlusion")
        for name, card, side in [(f"{kind}-front", card, "front") for card, kind in kinds.items()] + [
                (f"{kind}-back", card, "back") for card, kind in kinds.items()]:
            shutil.copy(screens[card, side], pictures / f"{name}.png")
        front, back = (near(screens[occlusion, side], GREEN) for side in ("front", "back"))
        check(front == 0 and back > 1000, f"the occlusion's answer: {front} green pixels in front, {back} behind")
        image = next(card for card, kind in kinds.items() if kind == "image")
        check(near(screens[image, "front"], BLUE) > 1000, "the image card's picture is missing")
        passed(5, f"the occlusion card's front hides the answer ({front} pixels of it) and its back shows it ({back})")
    finally:
        if server:
            server.stop()
        sync_server.stop()


def t4_build():
    command(["pio", "run", "-s", "-e", "t4", "-d", str(FIRMWARE)])


def case_fits():
    output = command([*CAD_PYTEST, "-k", "watertight or bed or overlaps or committed"])
    check("skipped" not in output and "passed" in output, f"the case's checks didn't all run:\n{output}")


def case_slices():
    output = command([*CAD_PYTEST, "-m", "slicing"])
    check("skipped" not in output and "passed" in output, f"slicing didn't run; is PrusaSlicer installed?\n{output}")


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--pictures", type=Path, help="where to keep the pictures (default: a new temporary folder)")
    pictures = parser.parse_args().pictures or Path(tempfile.mkdtemp(prefix="anki-e2e-pictures-"))
    pictures.mkdir(parents=True, exist_ok=True)

    start = time.monotonic()
    with tempfile.TemporaryDirectory(prefix="anki-e2e-") as folder, ThreadPoolExecutor(max_workers=4) as pool:
        builds = [pool.submit(t4_build), pool.submit(case_fits), pool.submit(case_slices)]
        story = pool.submit(the_story, Path(folder), pictures)
        failures = []
        for job in [story, *builds]:
            try:
                job.result()
            except Exception as error:  # report every failure, not only the first
                failures.append(f"{type(error).__name__}: {error}")
        if not failures:
            passed(6, "the T4 firmware compiles; every printed part is watertight, fits a 180 mm bed, slices with "
                      "PrusaSlicer's MINI profile and overlaps nothing")
    print(f"Pictures: {pictures}")
    print(f"{'FAILED' if failures else 'All passed'} in {time.monotonic() - start:.0f} s")
    for failure in failures:
        print(failure, file=sys.stderr)
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
