"""The handheld's own logic, in the simulator, against the real server over HTTP: firmware/sim and docs/design.md."""

import fcntl
import json
import os
import shutil
import subprocess
import threading
from collections import Counter
from pathlib import Path

import pytest
import waitress
from conftest import KEY, now_ms
from PIL import Image

from server.app import create_app

FIRMWARE = Path(__file__).parent.parent / "firmware"
POWER_CUT = 9  # the simulator's exit code


@pytest.fixture(scope="session")
def program(tmp_path_factory):
    """Builds the simulator, once for all the test processes and apart from any other build."""
    build = FIRMWARE / ".pio" / "build-for-pytest"
    build.parent.mkdir(exist_ok=True)
    built_for = build.with_suffix(".run")
    this_run = os.environ.get("PYTEST_XDIST_TESTRUNUID", "")
    # A copy, because macOS kills a program whose file is written to while it runs.
    program = tmp_path_factory.mktemp("simulator") / "program"
    with open(build.with_suffix(".lock"), "w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        if not this_run or not built_for.exists() or built_for.read_text() != this_run:
            # conftest.py points the proxies at nothing, but PlatformIO may have to download the libraries.
            env = {name: value for name, value in os.environ.items() if not name.lower().endswith("_proxy")}
            env["PLATFORMIO_BUILD_DIR"] = str(build)
            command = ["pio", "run", "-s", "-e", "sim", "-d", FIRMWARE]
            done = subprocess.run(command, env=env, capture_output=True, text=True)
            assert done.returncode == 0, done.stdout + done.stderr
            built_for.write_text(this_run)
        shutil.copy(build / "sim" / "program", program)
    return program


class Server:
    """The real server, on a port of its own, that can be stopped and started."""

    def __init__(self, config):
        self._app = create_app(config)
        self.port = 0
        self._server = None

    def start(self):
        self._server = waitress.create_server(self._app, host="127.0.0.1", port=self.port, threads=4)
        self.port = self._server.effective_port
        self._thread = threading.Thread(target=self._server.run, daemon=True)
        self._thread.start()

    def stop(self):
        if self._server:
            self._server.trigger.pull_trigger(self._server.close)  # on its own thread
            self._thread.join(10)
            self._server = None


class Simulator:
    def __init__(self, program, folder, port):
        self._program = program
        self.sd, self.out = folder / "sd", folder / "out"
        self.sd.mkdir()
        self.out.mkdir()
        (self.sd / "config.txt").write_text(
            f"wifi_ssid = test\nwifi_password =\nserver_url = http://127.0.0.1:{port}\naccess_key = {KEY}\n"
        )

    def run(self, *commands, expect=0):
        """Turns the device on, does the commands and turns it off. The state after each, the first from turning it on."""
        code, states, output = self.run_any(*commands)
        assert code == expect, output
        return states

    def run_any(self, *commands):
        words = [str(word) for command in commands for word in command.split()]
        done = subprocess.run(
            [self._program, "--sd", self.sd, "--out", self.out, *words], capture_output=True, text=True, timeout=60
        )
        states = []
        for line in done.stdout.splitlines():
            if not line.startswith(" ") and ": screen=" in line:
                text, _, message = line.split(": ", 1)[1].partition(" message=")
                states.append({**dict(part.split("=", 1) for part in text.split()), "message": message})
        return done.returncode, states, f"exit code {done.returncode}\n{done.stdout}{done.stderr}"

    def manifest(self, slot="a"):
        return json.loads((self.sd / f"manifest_{slot}.json").read_text())

    def review(self, rating):
        """Turns it on, answers one card, turns it off. The card's ID and the state after it."""
        states = self.run("good", "good", "wait 500", rating)
        return states[1]["card"], states[-1]


@pytest.fixture
def server(config):
    server = Server(config)
    yield server
    server.stop()


@pytest.fixture
def simulator(program, server, tmp_path):
    server.start()
    return Simulator(program, tmp_path, server.port)


def test_a_day_with_the_device(anki, server, simulator):
    names = {
        anki.add_review_card(front="Plain"): "plain",
        anki.add_review_card(front="Long<br>" * 60): "long",
        anki.add_review_card(front="Failed at first"): "failed",
        anki.add_new_card(front="New"): "new",
    }
    started = now_ms()
    state = simulator.run("hold-down")[-1]
    assert (state["screen"], state["left"], state["unsent"]) == ("home", "4", "0")
    manifest = simulator.manifest()
    assert [len(card["front"]) > 5 for card in manifest["cards"]].count(True) == 1
    steps = {card["card_id"]: card["steps_left"] for card in manifest["cards"]}

    # The server is off. Every answer is followed by turning the device off, and one is cut off in the middle.
    server.stop()
    assert "Can't reach the server" in simulator.run("hold-down")[-1]["message"]
    answers = Counter()
    ratings = {str(card_id): [] for card_id in names}
    left = 4
    while left:
        if sum(answers.values()) == 2:
            # Only half of its line gets onto the SD card, so the card is shown again.
            before = simulator.run()[-1]
            simulator.run("good", "good", "wait 500", "cut-at-write 1", "good", expect=POWER_CUT)
            after = simulator.run()[-1]
            assert (after["left"], after["unsent"]) == (before["left"], before["unsent"])
        front = simulator.run("good")[-1]["card"]
        rating = "again" if names[int(front)] == "failed" and not answers[front] else "good"
        card, state = simulator.review(rating)
        assert card == front
        answers[card] += 1
        ratings[card].append(1 if rating == "again" else 3)
        left = int(state["left"])
    failed = next(str(card_id) for card_id, name in names.items() if name == "failed")
    assert answers == Counter({**steps, failed: 1 + next(c["fail_steps"] for c in manifest["cards"] if c["card_id"] == failed)})
    assert int(state["unsent"]) == sum(answers.values())

    # The server gets the answers, but the device doesn't hear of it, and is turned off.
    server.start()
    state = simulator.run("lose-reply", "hold-down")[-1]
    assert (state["screen"], state["unsent"]) == ("message", str(sum(answers.values())))
    # The next download breaks and carries on, and arrives damaged the first time.
    anki.add_review_card(front="One more")
    state = simulator.run("break-download 3000", "corrupt-download 1", "hold-down")[-1]
    assert (state["unsent"], state["screen"], state["message"]) == ("0", "home", "")

    for card_id in names:
        history = anki.revlog(card_id)
        assert [rating for _id, rating in history] == ratings[str(card_id)]
        # The device was off between the answers, so their times are guesses, but never before the bundle.
        assert all(started <= answered_at <= now_ms() for answered_at, _rating in history)
    assert simulator.manifest("b")["bundle_id"] == state["bundle"]
    assert "One more" not in names and int(state["left"]) >= 1

    pictures = sorted(simulator.out.glob("*.png"))
    assert len(pictures) > 20
    for path in pictures:
        with Image.open(path) as picture:
            picture.load()
            assert picture.size == (320, 240)


def test_a_failed_download_keeps_the_old_bundle_and_its_progress(anki, simulator):
    for number in range(3):
        anki.add_review_card(front=f"Card {number}")
    first = simulator.run("hold-down")[-1]
    done, _state = simulator.review("good")
    state = simulator.run("corrupt-download 2", "hold-down")[-1]
    assert "damaged" in state["message"]
    assert (state["bundle"], state["left"], state["unsent"]) == (first["bundle"], "2", "0")
    cards = {done, *(simulator.review("good")[0] for _ in range(2))}
    assert len(cards) == 3
    state = simulator.run("hold-down")[-1]
    assert (state["left"], state["unsent"], state["message"]) == ("0", "0", "")
    assert [len(anki.revlog(int(card))) for card in cards] == [1, 1, 1]


def test_the_power_goes_at_every_write_of_a_sync(anki, simulator, fake_renderer, monkeypatch):
    jpeg = (FIRMWARE / "test/test_core/blank_page.h").read_text().split("{\n")[1].split("}")[0]
    page = bytes(int(byte) for byte in jpeg.replace("\n", "").split(",") if byte.strip())
    pages = type("Pages", (), {"front": [page], "back": [page], "back_start": 0})
    monkeypatch.setattr(fake_renderer, "render", lambda self, card: pages)
    cards = [anki.add_review_card(front=f"Card {number}") for number in range(3)]
    simulator.run("hold-down")
    answered = {int(simulator.review("good")[0]) for _ in range(2)}
    before = simulator.sd.with_name("before")
    shutil.copytree(simulator.sd, before)
    # Every write is in firmware/test/test_core. This is a sample of them with the real server.
    # The first sync that's cut may already send the answers. From then on, sending them again has to change nothing.
    for write in range(1, 200, 5):
        shutil.rmtree(simulator.sd)
        shutil.copytree(before, simulator.sd)
        code, _states, output = simulator.run_any(f"cut-at-write {write}", "hold-down")
        if code == 0:
            break  # there aren't that many
        assert code == POWER_CUT, output
        state = simulator.run("hold-down")[-1]
        assert (state["screen"], state["left"], state["unsent"]) == ("home", "1", "0")
        assert [len(anki.revlog(card)) for card in cards] == [int(card in answered) for card in cards]
    assert write > 15


def test_it_sleeps_and_wakes_on_the_same_card_and_later_turns_off(anki, simulator):
    cards = [anki.add_review_card(front=f"Card {number}<br>" * 20) for number in range(2)]
    asleep = {"screen": "asleep", "message": ""}
    states = simulator.run("hold-down", "good", "down", "wait 70000", "wait 120000", "up", "good", "good", "wait 500", "good")
    assert [state.get("light") for state in states[3:6]] == ["full", "dim", None]
    assert states[5:7] == [asleep, asleep]  # page up can't wake it
    assert states[7] == states[3]  # the same page of the same card, and the press that woke it did nothing else
    assert (states[8]["screen"], states[-1]["unsent"]) == ("back", "1")

    hour = 3600000
    states = simulator.run("good", "wait 200000", f"wait {hour - 60000}", f"wait {hour}", "good", "power-button")
    assert [state["screen"] for state in states[2:]] == ["asleep", "asleep", "off", "off", "home"]
    assert (states[-1]["left"], states[-1]["unsent"]) == ("1", "1")
    state = simulator.run("hold-down")[-1]
    assert (state["left"], state["unsent"], state["message"]) == ("1", "0", "")
    assert sorted(len(anki.revlog(card)) for card in cards) == [0, 1]


def test_an_answer_that_is_not_saved_keeps_it_awake(anki, simulator):
    anki.add_review_card()
    simulator.run("hold-down")
    states = simulator.run("good", "good", "wait 500", "sd-remove", "good", "wait 9000000", "sd-insert", "good", "wait 200000")
    assert "isn't saved" in states[6]["message"] and states[6]["light"] == "dim"
    assert (states[8]["screen"], states[8]["unsent"], states[9]["screen"]) == ("home", "1", "asleep")


def test_a_full_and_a_missing_card_say_so(anki, simulator):
    anki.add_review_card()
    simulator.run("hold-down")
    states = simulator.run("good", "good", "wait 500", "sd-full", "good", "good", "sd-ok", "good")
    assert ["isn't saved" in state["message"] for state in states] == [False] * 5 + [True] * 3 + [False]
    assert (states[-1]["screen"], states[-1]["unsent"]) == ("home", "1")
    assert "Put the SD card in" in simulator.run("sd-remove", "good", "hold-down")[-1]["message"]
