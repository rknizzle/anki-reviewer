# AGENTS.md

A pocket Anki reviewer: a LilyGO T4 V1.3 (ESP32, 320x240 screen) in a 3D printed case with four rating buttons.
A server on the user's computer, next to a local Anki collection, renders due cards to JPEGs; the device downloads
them, reviews them offline and sends the answers back.

**Read [docs/design.md](docs/design.md) first.** It has the design, the hardware and pins, how the device and
server talk, the file layout and the decisions so far. If you change one of its decisions, update its Decisions
section, and the sections it affects, in the same PR.

It isn't all built yet. Today there is only `sync_server.py`: it renders due cards for download and takes reviews
back, with the old endpoints below rather than the protocol in the design doc.

## Never touch the real collection

In the main checkout, `db/` holds the user's real Anki collection, and `db2/` and `db-backup/` hold copies.
They are gitignored and can't be recovered from git.

- Work in a worktree, where `db/` doesn't exist, and seed a throwaway collection (below).
- Never copy, symlink, edit or delete the main checkout's `db/`, `db2/` or `db-backup/`, and don't start the
  server or run the scripts there: `POST /api/upload_log` changes card scheduling for good.
- Never read, print or commit `anki_credentials.json` (the AnkiWeb login). The GitHub repo is public.

## Stack

- Python 3.9 in `venv/`, Flask, the official `anki` package, Playwright (headless Chromium) and Pillow.
- No frontend app, database migrations, CI or deploy.

| Path | What it is |
| --- | --- |
| `sync_server.py` | The current app |
| `docs/` | The design doc and drawings |
| `exporter_poc.py` | The proof of concept it grew from; renders one due card to `export_output/` |
| `verify_scheduling.py` | Rates two due cards in a copy of the collection and prints the scheduling change |
| `debug.py` | Prints card, note and deck counts |
| `raspberry_pi_v1_archive/` | The old Raspberry Pi app. Archived: don't change it unless a ticket says to |
| `context.md` | Hardware and design notes for the Raspberry Pi version; it predates the ESP32 server |

`sync_server.py` endpoints:

- `GET /api/get_bundle?limit=20`: a zip of the due cards' image slices plus `schedule.json`
- `POST /api/upload_log`: a JSON list of `{"card_id", "rating" (1-4), "time_taken_ms"}`
- `GET /internal/render_card?id=<card id>&side=front|back`: the card's HTML, which Playwright screenshots

## Commands

Factory worktrees are set up already (`[worktrees] setup` in `factory.toml`). By hand:

```sh
uv venv --python 3.9 venv
uv pip install --python venv/bin/python -r requirements.txt playwright pillow
venv/bin/playwright install chromium
```

Check, which must pass before a PR:

```sh
uvx ruff@0.17.8 check --select E9,F63,F7,F82 . && venv/bin/python -W ignore -c 'import sync_server'
```

Ruff's default rules report existing problems. Don't fix those in an unrelated ticket.

## Testing

There is no test suite, and the check only proves that the code parses and the server imports. For a change to
`sync_server.py`, run the server as below and call the endpoints you changed. A ticket that adds tests should
use pytest with a temporary collection, and add pytest to `check` in `factory.toml`.
`raspberry_pi_v1_archive/test_anki.py` is a script, not a test.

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

2. Check that port 3345 is free (`nc -z 127.0.0.1 3345` fails), then start the server in the background:

   ```sh
   venv/bin/python -W ignore -m flask --app sync_server run --port 3345
   ```

   `get_bundle` only works on 3345, because the port is hardcoded in the URLs it renders. If 3345 is taken,
   wait: it may be another worktree or the user's own server, so don't stop it. The other two endpoints work on
   any `--port`. Don't use `python sync_server.py`: it listens on the whole network with Flask's debugger on.

3. It's ready when this prints a status code. 500 is expected, since there is no card 0:

   ```sh
   curl -s -o /dev/null -w '%{http_code}\n' 'http://127.0.0.1:3345/internal/render_card?id=0&side=front'
   ```

4. Try it, with a card id from step 1. There is no login.

   ```sh
   curl -s -o "$TMPDIR/bundle.zip" 'http://127.0.0.1:3345/api/get_bundle?limit=2' && unzip -l "$TMPDIR/bundle.zip"
   curl -s -H 'Content-Type: application/json' -d '[{"card_id": <id>, "rating": 3}]' http://127.0.0.1:3345/api/upload_log
   ```

   For a change to how cards look, open the `render_card` URL in a browser at 320x240, and look at the JPEGs in
   the zip.

5. Stop the server process you started. To seed again, first run `test -f .git && rm -rf db`. The `test` keeps
   it from deleting the real collection in the main checkout.

## High-risk areas

Rate a ticket `risk:high` if it changes:

- Writes to the collection: `upload_log`, or anything else that calls `answerCard`. A bug corrupts the user's
  review history.
- AnkiWeb sync or credentials: a full sync overwrites one side with the other.
- Network exposure: the endpoints have no authentication, and running `sync_server.py` directly listens on
  `0.0.0.0` with `debug=True`.
- Anything that deletes, moves or replaces files in `db/`, `db2/` or `db-backup/`.

## Commit style

Short imperative subject with a capital letter and no prefix or period, like `Update labels on buttons`. One
logical change per commit.
