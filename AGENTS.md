# AGENTS.md

A pocket Anki reviewer: a LilyGO T4 V1.3 (ESP32, 320x240 screen) in a 3D printed case with four rating buttons.
A server on the user's computer, next to a local Anki collection, renders due cards to JPEGs; the device downloads
them, reviews them offline and sends the answers back.

**Read [docs/design.md](docs/design.md) first.** It has the design, the hardware and pins, how the device and
server talk, the file layout and the decisions so far. If you change one of its decisions, update its Decisions
section, and the sections it affects, in the same PR.

It's all built: the server, which makes bundles of today's cards for download, applies reviews and can sync with AnkiWeb
(off by default), the device's logic, which also runs in a simulator on the Mac, the firmware for the T4, the 3D printed
case, and the guides for buying and building it. The firmware compiles and the case slices, but nobody has tried either on
real hardware, and sync has never met the real AnkiWeb.

## Never touch the real collection

In the main checkout, `db/` holds the user's real Anki collection, and `db2/` and `db-backup/` hold copies.
They are gitignored and can't be recovered from git.

- Work in a worktree, where `db/` doesn't exist, and seed a throwaway collection (below).
- Never copy, symlink, edit or delete the main checkout's `db/`, `db2/` or `db-backup/`, and don't start the
  server or run the scripts there: `POST /api/v1/reviews` changes card scheduling for good.
- Never read, print or commit `anki_credentials.json` (the AnkiWeb login) or `ankiweb_login.json` (its login key), or
  commit `server_config.json` (the server's access key) or a `config.txt` (the device's Wi-Fi password and key). The
  GitHub repo is public.
- Never contact the real AnkiWeb. Use Anki's own sync server on this computer, as below.

## Stack

- Python 3.9 in `venv/`, Flask served by waitress, the official `anki` package, Playwright (headless Chromium),
  Pillow and pytest.
- The firmware is C++17 in PlatformIO 6.2 (`pio`), with doctest. Every library version is exact.
- The case is build123d on Python 3.13, a uv project of its own in `cad/` with its own `.venv` and lock file.
- No frontend app, database migrations, CI or deploy.

| Path | What it is |
| --- | --- |
| `sync_server.py` | Starts the server |
| `server/app.py` | The HTTP endpoints and the access key check |
| `server/config.py` | Settings, from `server_config.json` |
| `server/collection.py` | Opens the collection. Everything that needs it goes through here |
| `server/queue.py` | Chooses today's cards |
| `server/bundles.py` | Makes bundles in the background |
| `server/render.py`, `server/card.js` | Turn a card into pictures: the Python side, and the part that runs in the browser |
| `server/reviews.py`, `server/ledger.py` | Apply an upload exactly once; the records that make that possible |
| `server/ankiweb.py` | Syncs with AnkiWeb, and the `status`, `sync` and `first-download` commands |
| `tests/` | pytest tests, on temporary collections |
| `scripts/check.py` | The check: runs all of its parts at the same time |
| `firmware/lib/core/` | Everything the device does, without the hardware. `platform.h` is what it needs from the hardware, `journal.cpp` keeps the answers, `sync.cpp` and `socket_http.cpp` talk to the server, `app.cpp` has the screens, the buttons and sleep, and `self_test.cpp` is the page for finding hardware problems |
| `firmware/src/` | The T4's version of `platform.h`, and nothing that could be decided in `lib/core`. `pins.h` has every pin; a pin number anywhere else is a mistake |
| `firmware/README.md` | The user's guide to flashing, the self-test and what to change if the hardware differs |
| `firmware/lib/tjpgd/` | A JPEG decoder by ChaN, copied unchanged. Don't edit it |
| `firmware/sim/` | The simulator |
| `firmware/test/test_core/` | Tests of `lib/core`. `fakes.h` has an SD card, a server and a user that go wrong on purpose |
| `cad/params.py` | Every size of the case, with `unconfirmed` on the guesses, and `BOUGHT`, the one list of parts to buy. Standard library only |
| `cad/parts.py`, `cad/bought.py`, `cad/assembly.py` | The printed parts, models of the bought ones, and the order they go together in |
| `cad/README.md`, `cad/out/` | The user's guide to measuring, printing and assembling; the files to print, pictures and print times, made by `cad/build.py` |
| `docs/` | The design doc, drawings, and the user's guides: `shopping-list.md`, `build-guide.md` and `ankiweb.md`. `wiring.svg` is made by `scripts/wiring.py`: don't edit it |
| `scripts/e2e.py` | The whole project end to end, on a throwaway collection and a local sync server |
| `scripts/wiring.py` | Draws the wiring from `pins.h`. Run it after changing a pin |
| `README.md` | What the project is and where the user starts |
| `exporter_poc.py` | The proof of concept it grew from; renders one due card to `export_output/` |
| `verify_scheduling.py` | Rates two due cards in a copy of the collection and prints the scheduling change |
| `debug.py` | Prints card, note and deck counts |
| `raspberry_pi_v1_archive/` | The old Raspberry Pi app. Archived: don't change it unless a ticket says to |
| `context.md` | Hardware and design notes for the Raspberry Pi version; it predates the ESP32 server |

Endpoints, all under `/api/v1/` and all needing `Authorization: Bearer <key>`. Their fields and errors are in the
[Protocol](docs/design.md#protocol) section of the design doc:

- `GET status`
- `POST reviews`
- `POST bundles`, then `GET bundles/<id>`, `bundles/<id>/manifest` and `bundles/<id>/pack`

## Commands

Factory worktrees are set up already (`[worktrees] setup` in `factory.toml`). By hand:

```sh
uv venv --python 3.9 venv
uv pip install --python venv/bin/python -r requirements.txt pytest pytest-xdist
venv/bin/playwright install chromium
pio pkg install -d firmware
uv sync --project cad --locked
```

Check, which must pass before a PR:

```sh
python3 scripts/check.py
```

It runs these at the same time, and fails if any of them does. To run one alone:

```sh
uvx ruff@0.17.8 check --select E9,F63,F7,F82 .
venv/bin/python -W ignore -m pytest -q -n 4 --dist worksteal
cad/.venv/bin/python -m pytest -c cad/pyproject.toml -q -n 2 --dist worksteal cad/tests
pio test -d firmware -e native
pio run -d firmware -e t4
```

End to end, by hand, after a change that crosses the server, the device's logic, the firmware or the case (it needs
PrusaSlicer, takes under a minute once things are built, and isn't part of the check):

```sh
venv/bin/python -W ignore scripts/e2e.py
```

It names the folder with its pictures: look at them. It only ever syncs with a sync server it starts itself.

Warnings in `firmware/src` fail the T4 build. Only the user has the board: agents never flash anything or open a serial port.

pytest runs in 4 processes, so no test may rely on another, on a fixed port or on a file outside its own temporary
folder, and a test's parameters can't be random. Leave out `-n 4 --dist worksteal` to debug one test.

Ruff's default rules report existing problems. Don't fix those in an unrelated ticket.

## Testing

The tests in `tests/` make a new collection in a temporary folder each time: use the `anki`, `device` and
`record_bundle` fixtures in `tests/conftest.py`, and never open a collection anywhere else. `fake_renderer` skips the
browser, for tests that aren't about pictures. `tests/test_ankiweb.py` syncs with `python -m anki.syncserver`; the
`only_local_syncs` fixture fails any test that would sync with anything else or do a full upload. A change to what an
endpoint does also needs a try on a running server, as below. `raspberry_pi_v1_archive/test_anki.py` is a script, not
a test.

`pio test` covers `firmware/lib/core`. Its tests cut the power, fail the SD card and lose requests at every single point
of a session, and check that every answer reaches Anki once. A change to `journal.cpp`, `sync.cpp` or `session.cpp` needs
its new cases in those sweeps (`runEverything` in `test_app.cpp`). `tests/test_simulator.py` builds the simulator and
runs it against the real server.

`test_power.cpp` covers sleep, the battery and the buttons' timing, `test_self_test.cpp` the self-test, and
`test_pins.cpp` checks `src/pins.h` against the ESP32's rules. What's in `firmware/src` can't be tested here, so keep it
small, and put any decision in `lib/core`.

`tests/test_scheduling.py` compares the server's answers with Anki's own scheduler, the same day and late. A change to how
`server/reviews.py` answers needs its new cases there, and `test_a_server_killed_at_any_point...` in `tests/test_reviews.py`
must still find every card untouched or right.

`tests/test_docs.py` fails if the pin tables or `docs/wiring.svg` differ from `pins.h`, if the shopping list lacks a part
of `BOUGHT`, if the build guide and the pages it links to don't name every size marked `unconfirmed`, or if a link between
the documents is broken.

`cad/tests` builds the case for the board as we think it is, 1 mm bigger, 1 mm smaller and with the 2.2" panel. For each it checks
walls, gaps, overlaps with the bought parts, and that everything can go in, in the order `cad/README.md` gives.

Two traps in the `anki` package: import `anki.collection` before any other `anki` module (`server/__init__.py` does),
and don't answer cards in the same opening of the collection that built the study queue.

## Running the server

From the root of a worktree, never the main checkout.

1. Seed a throwaway collection with three due cards. It stops if this isn't a worktree or `db/` has a collection:

   ```sh
   test -f .git && venv/bin/python -W ignore - <<'PY'
   import os
   from anki.collection import Collection
   os.makedirs("db/collection.media", exist_ok=True)
   path = "db/collection.anki2"
   assert not os.path.exists(path), "db/ already has a collection"
   col = Collection(path)
   for i in range(3):
       note = col.new_note(col.models.by_name("Basic"))
       note["Front"], note["Back"] = f"Question {i}", f"Answer {i}<br>" + "long line<br>" * 20
       col.add_note(note, col.decks.id("Default"))
       card = note.cards()[0]
       card.type = card.queue = 2
       card.due, card.ivl, card.factor = 0, 1, 2500
       col.update_card(card)
   print("due card ids:", list(col.find_cards("is:due")))
   col.close()
   PY
   ```

2. The port is 3345 unless `server_config.json` says otherwise. If something else has it (`nc -z 127.0.0.1 3345`
   succeeds), don't stop it, since it may be the user's own server. Pick another port:

   ```sh
   test -e server_config.json || echo '{"port": 3399}' > server_config.json
   ```

3. Start the server in the background. The first time, it makes an access key, saves it in `server_config.json` and
   prints it. It listens on the whole network, so stop it when you're done:

   ```sh
   venv/bin/python -W ignore sync_server.py
   ```

4. Try it, with the port from step 2:

   ```sh
   KEY=$(venv/bin/python -c 'import json; print(json.load(open("server_config.json"))["access_key"])')
   api() { curl -s -H "Authorization: Bearer $KEY" "http://127.0.0.1:3399/api/v1/$1" "${@:2}"; }
   api status
   api bundles -d '{"limit": 20}'          # prints a bundle_id
   api bundles/<bundle_id>                 # until it says ready
   api bundles/<bundle_id>/manifest
   api bundles/<bundle_id>/pack -o "$TMPDIR/pack.bin"
   ```

   For a change to how cards look, cut the pages out of the pack with the manifest's offsets and look at them.

   For a change to sync, run `python -m anki.syncserver` on a free port, with `SYNC_USER1=<name>:<password>`,
   `SYNC_HOST=127.0.0.1`, `SYNC_PORT` and `SYNC_BASE` (a temporary folder) in its environment. Set `"ankiweb": true` and
   `"ankiweb_endpoint": "http://127.0.0.1:<port>/"` in `server_config.json`, and put the made-up login in this worktree's
   `anki_credentials.json`. **Without the endpoint, the server syncs with the real AnkiWeb.** As a second lock, start it
   with `HTTPS_PROXY=http://127.0.0.1:9 NO_PROXY=127.0.0.1`.

5. Stop the server process you started. To seed again, first run `test -f .git && rm -rf db`. The `test` keeps
   it from deleting the real collection in the main checkout.

## Running the simulator

With the server running as above:

```sh
pio run -d firmware -e sim
mkdir -p "$TMPDIR/sd" "$TMPDIR/screens"
cp firmware/config.example.txt "$TMPDIR/sd/config.txt"   # then set server_url and access_key
sim() { firmware/.pio/build/sim/program --sd "$TMPDIR/sd" --out "$TMPDIR/screens" "$@"; }
sim hold-down                                # sync
sim good good wait 500 again                 # start, flip, rate
sim good wait 200000 good                    # fall asleep on a card and wake up on it
sim --self-test up                           # the self-test, and its first color
sim --interactive                            # with the keyboard, in a terminal at least 160 wide
sim --help                                   # every command, including power cuts and other faults
```

Each run starts as if the device had just been turned on, and the folder is all it remembers. After a change to a screen,
look at its PNG in the `--out` folder.

## Changing the case

```sh
cad/.venv/bin/python -m cad.build                                                    # about 10 s
cad/.venv/bin/python -m pytest -c cad/pyproject.toml -q -m slicing cad/tests         # about 20 s
```

The first makes `cad/out/` again: commit what it changes, and look at every picture. A test fails if the STLs are out of date. The
second slices every part with PrusaSlicer's own MINI profile, and isn't in the check. Both run PrusaSlicer from the command line with
a temporary settings folder: never open the user's. Don't upload the models to any service or tool.

If the body's size changes, `docs/design.md`, `docs/sketches/handheld-mockup.svg` and `cad/README.md` say it too.

## High-risk areas

Rate a ticket `risk:high` if it changes:

- Writes to the collection: `server/reviews.py`, or anything else that answers or changes a card. A bug corrupts
  the user's review history. Never write to `revlog` directly.
- The records in `handheld.sqlite3` (`server/ledger.py`): a wrong row counts a review twice or loses it. The device
  deletes a review on any of the four statuses, so a wrong `skipped` or `rejected` loses an answer for good.
- The device's record of answers: `firmware/lib/core/src/journal.cpp`, `sync.cpp`, and what `app.cpp` does when a save
  fails, such as never sleeping until it's saved. A bug loses answers, or sends one twice under a new ID, which the server
  can't notice. An ID that repeats loses an answer too: `random_pool.cpp`, and `seedRandom` in `firmware/src/main.cpp`.
- AnkiWeb sync or credentials (`server/ankiweb.py`): a full sync overwrites one side with the other. The only one in the
  code is `first-download`'s, into a collection with no cards. Never add another, and never a full upload.
- Network exposure: the server listens on `0.0.0.0`. The access key check in `server/app.py` covers every request,
  nothing serves media files, and Flask's debugger must never be on.
- Anything that deletes, moves or replaces files in `db/`, `db2/` or `db-backup/`.

## Commit style

Short imperative subject with a capital letter and no prefix or period, like `Update labels on buttons`. One
logical change per commit.
