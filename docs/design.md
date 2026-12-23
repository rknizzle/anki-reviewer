# Design: the Anki handheld

A pocket Anki reviewer: a LilyGO T4 V1.3 in a 3D printed case with four colored rating buttons under the screen.
This file is what the server, firmware, simulator, case and guides have to agree on. **All of it is built**, and
[`scripts/e2e.py`](../scripts/e2e.py) runs it end to end on a Mac. What has only been done that way:

| Section | State |
| --- | --- |
| Protocol, applying reviews, card pictures, SD card files | Done, and tested |
| Syncing with AnkiWeb | Done, and tested against Anki's own sync server. Never tried with AnkiWeb |
| Behavior, buttons and pins | Done in the simulator and in the T4's firmware, which compiles. Never run on a board |
| The case | Done as a model that slices. Never printed, and the board never measured |
| The [shopping list](shopping-list.md), [wiring](wiring.svg) and [build guide](build-guide.md) | Written. Nobody has followed them |

[Unconfirmed](#unconfirmed) lists what only real hardware can answer.

## The design now

### Parts of the system

- **Server**, on the user's Mac next to an Anki collection. It does everything that needs Anki: chooses today's
  cards, turns them into pictures, applies reviews and syncs with AnkiWeb. It may move to a cloud server later,
  so nothing may depend on being on the same machine or network.
- **Device**, the T4. It downloads a bundle of card pictures, reviews them offline and sends the answers back.
  It never needs the server while reviewing.
- **Simulator**, the device's own logic built for the Mac, with a folder standing in for the SD card.
- **Case**, printed on a Prusa Mini (180 x 180 x 180 mm, one color) in PLA.

Device and server talk over plain HTTP on 2.4 GHz Wi-Fi, using [the protocol](#protocol).

### Look

See [the mockup](sketches/handheld-mockup.svg), drawn to scale.

| What | Size |
| --- | --- |
| Body | 82 x 108 x 23 mm, 8 mm corners, white |
| Screen area | 48.96 x 36.72 mm, centered across, top edge 12 mm below the body's top edge |
| Front buttons | Four round caps, 11.6 mm across, centers 15.24 mm apart (6 perfboard holes) and 20 mm below the screen area's bottom edge |
| Side buttons | Two, 5 x 12 mm, on the right side, level with the screen, halfway through the body's depth |

| Front button, left to right | Color |
| --- | --- |
| Again | red `#d32f2f` |
| Hard | blue-gray `#455a64` |
| Good | green `#4caf50` |
| Easy | light blue `#03a9f4` |

The side buttons are page up and page down. USB and the power button are on the top edge.

### The case

[cad/README.md](../cad/README.md) is the user's guide to measuring, printing and assembling it. `cad/params.py` has every size
and why it's what it is.

- **Printed parts**, ten: front shell, back shell, carrier, four front caps, two side caps and the power button's plunger.
- **Front shell.** Everything is mounted on it from behind. Two posts hold the board at its left end, four hold the front buttons'
  perfboard, four the carrier, and two rails the side buttons' perfboard.
- **Carrier.** It holds the battery, and its floor is the wall between the battery and the buttons' solder joints. There's a
  wall all round the battery, 1 mm for it to swell, and nothing touches it but its tape.
- **Back shell.** Two posts on it hold down the board's right end, and two ribs the side buttons' perfboard. Four M2 x 8 screws
  close it. The seam has a lip inside, so no light shows.
- **Openings.** USB (12 x 8 mm) and the plunger on top, the SD card's slot on the left. The card can be changed with the case
  closed. The board's own three buttons and its boot button are covered.
- **What sets the size.** The width comes from the board, which sits 5.5 mm off the screen's middle, and the side buttons beside it.
  The depth comes from the battery behind the front buttons, and the plug on the board's header.

### Behavior

- Any front button flips the card, then the four buttons rate it. The card fills the whole screen, with no rating
  labels. Page up and page down move within a side, and a small arrow in the right margin shows there's more above or
  below. For 300 ms after a flip the front buttons do nothing, so a double press can't rate the card.
- The back opens on the page where the answer starts. A rating may be given from any page of the back.
- Holding page down syncs, from any screen. Page up cancels it.
- Turning on shows the home screen: cards left, answers to send, battery and last sync. A front button starts.
- Problems are plain sentences that say what to do. If an answer can't be saved, the device says so and stays there
  until it is.
- Without a press the screen dims after 1 minute and the device sleeps after 3. Any front button wakes it on the same
  side and page of the same card, and that press does nothing else. After 1 hour asleep it turns fully off, and the
  power button turns it on. It never sleeps or turns off while an answer isn't saved, or during a sync.
- With the battery under 3.4 V and USB out, it says "Charge me" and won't sync. Reviewing still works.
- Holding page up while turning on opens the self-test. [firmware/README.md](../firmware/README.md) explains it.
- Cards are studied in the manifest's order. A card with passes left comes back after 10 other cards, or at the
  end. A failed card keeps coming back until it's passed.
- All decks, following Anki's own daily limits and new cards. A server setting chooses decks.
- If a card was also reviewed somewhere else after the download, that review wins and the device's is skipped.
- Setup is a text file on the SD card: Wi-Fi, server address and access key.

### Out of scope

Audio, math, typing answers, a deck picker on the device, cloud hosting, HTTPS, undo, over-the-air updates.

## Hardware

Checked against [LilyGo_Txx](https://github.com/Xinyuan-LilyGO/LilyGo_Txx) at commit `52cb618`
(`schematic/T4_v1.3.pdf`, `LilyGo_Txx/T4_V13.h`, `User_Setups/T4_V13.h`, `LilyGo_Txx/LilyGo_Txx.ino`). Where
those disagree with this section, or don't say, it's listed under [Unconfirmed](#unconfirmed). Nothing has been
measured or tried on a real board.

- About 66 x 43 x 12 mm. The 43 is the screen's panel: the bare board is about 65.9 x 40.8 mm.
- ESP32, 4 MB flash, 8 MB PSRAM.
- ILI9341 screen, 320x240, 2.4".
- microSD slot, IP5306 charger, micro USB.
- Battery plug: 1.25 mm, 2-pin. **Check it before buying a battery** (see [Unconfirmed](#unconfirmed)).
- Four 2 mm mounting holes, about 61 x 36 mm apart. In photos the panel covers the two at the antenna's end.
- Battery voltage is read on GPIO 35 through a divider that halves it (two 100k resistors).

**How the board sits:** seen from the front with USB on the top edge, the SD slot, battery plug and the board's
own three buttons are on the left and the antenna is on the right. (Unconfirmed.)

**Power chip:** the IP5306 is at I2C address `0x75`. Write `0x37` to register `0x00` to keep its output on at low
load, and `0x35` to let it switch itself off. LilyGO's example writes these two values. The firmware writes `0x37`
whenever it starts or wakes. When it has been asleep for an hour, a timer wakes the chip, which writes `0x35` and sleeps
again. Bit 3 of registers `0x70` (charging) and `0x71` (full) says that USB is in; that's from other boards' code.

## Pins

Numbers are ESP32 GPIO numbers.

| Use | Pins |
| --- | --- |
| Screen (SPI) | SCLK 18, MOSI 23, MISO 12, CS 27, DC 32, RST 5 |
| Backlight | 4, high = on |
| SD card, on its own SPI bus | MISO 2, MOSI 15, SCLK 14, CS 13 |
| I2C, shared with the IP5306 | SDA 21, SCL 22 |
| Speaker amp enable | 19: keep low |
| Battery voltage | 35 (input), half the battery's voltage |

### Buttons

| Button | GPIO | Wiring |
| --- | --- | --- |
| Again | 33 | Switch to 3V3, 10k resistor to GND |
| Hard | 26 | Switch to 3V3, 10k resistor to GND |
| Good | 36 | Switch to 3V3, 10k resistor to GND (input only, no internal resistors) |
| Easy | 34 | Switch to 3V3, 10k resistor to GND (input only, no internal resistors) |
| Page up | 39 | Switch to GND. The board has a 4.7k pull-up |
| Page down | 0 | Switch to GND, internal pull-up |

- The front four are active high because the ESP32 can only wake on "any of these pins" when they go high
  (`ESP_EXT1_WAKEUP_ANY_HIGH`). They're the only wake buttons. Page up and page down are active low.
- GPIO 0 is a boot pin: never a wake source, and holding it while turning on enters flashing mode. GPIO 2 (SD card)
  and 12 (screen) are boot pins too, but no button is on them. An SD card may hold 2 high, which stops flashing.
- GPIO 36 and 39 can give very short false pulses, which debouncing has to reject.
- GPIO 39 is also wired to one of the board's own three buttons (the other two are on 37 and 38), and GPIO 0 to
  its boot button. Those work as page up and page down too.

### The 20-pin header

It carries 36, 39, RST, 34, 35, 32, 33, 26, TXD, RXD, 0, 19, 4, 3V3, GND, VBAT and 5V. The buttons use only the
pins in the table above, plus 3V3 and GND. 32 (screen DC), 35 (battery), 4 (backlight) and 19 (speaker amp) are
already in use on the board.

Pin numbers from the schematic (`JP1`). Which of the two rows is pins 1 to 10, and which end pin 1 is at, are
unconfirmed: the [build guide](build-guide.md#4-solder-the-buttons) finds out with a meter.

| Pin | Signal | Pin | Signal |
| --- | --- | --- | --- |
| 1 | 5V | 20 | VBAT |
| 2 | GND | 19 | VCC_IO |
| 3 | 3V3 | 18 | 4 |
| 4 | 19 | 17 | GND |
| 5 | RXD | 16 | 0 |
| 6 | TXD | 15 | GND |
| 7 | 26 | 14 | 33 |
| 8 | 32 | 13 | 35 |
| 9 | 34 | 12 | RST |
| 10 | 39 | 11 | 36 |

## Protocol

Version 1.

### Rules for every request

- Plain HTTP. The server's port is 3345 unless its settings say otherwise.
- Every `/api/v1/` request needs `Authorization: Bearer <key>`.
- Request and reply bodies are UTF-8 JSON (`Content-Type: application/json`), except the pack.
- Times ending in `_ms` are integers: milliseconds since 1970-01-01 UTC for a moment, plain milliseconds for a
  length of time. They don't fit in 32 bits.
- `card_id` is a string of decimal digits: it doesn't fit in 32 bits.
- `bundle_id` is a string the server makes, 1 to 64 characters from `A-Z a-z 0-9 _ -`.

### Errors

Every error reply is `{"error": "<code>", "message": "<plain sentence>"}`.

| Status | `error` | When |
| --- | --- | --- |
| 400 | `bad_request` | The request is badly formed: not JSON, a missing field, a wrong type or a value out of range. Nothing is applied |
| 401 | `unauthorized` | The key is missing or wrong |
| 404 | `not_found` | No such route, or no such bundle (it may have been deleted) |
| 409 | `not_ready` | Manifest or pack of a bundle that isn't `ready` |
| 416 | `bad_range` | The pack's `Range` starts at or past its end |
| 500 | `internal_error` | Anything unexpected |
| 503 | `collection_busy` | Something else, such as Anki itself or a sync in progress, has the collection open |
| 503 | `sync_failed` | The AnkiWeb sync before an upload failed. Nothing is applied |
| 503 | `needs_attention` | AnkiWeb wants a full sync, which the server never does. Nothing is applied |

`POST /api/v1/reviews`, `POST /api/v1/bundles` and `GET /api/v1/status` open the collection, so they can answer
`collection_busy`. The device treats that code the same way from any endpoint: try again later. A request waits up to
10 seconds for a sync or another request to finish before it gets that answer.

### `POST /api/v1/reviews`

Request:

```json
{"device_id": "t4-1",
 "reviews": [{"review_id": "9f1c0a5be2d44c7a8b3e6f0d12a4c789", "bundle_id": "b1", "card_id": "1700000000000",
              "rating": 3, "answered_at_ms": 1790000000000, "time_exact": true, "time_taken_ms": 4200}]}
```

| Field | Type | Meaning |
| --- | --- | --- |
| `device_id` | string, 1 to 64 characters | Which device this is |
| `reviews` | array, 0 to 200 items | In the order they were answered. The device sends at most 50 at a time |
| `review_id` | string, 32 lowercase hex digits | Random, made on the device when the card is answered, and never changed |
| `bundle_id` | string | The bundle the card came from |
| `card_id` | string | |
| `rating` | integer | 1 Again, 2 Hard, 3 Good, 4 Easy |
| `answered_at_ms` | integer, ms since 1970 | When it was answered |
| `time_exact` | boolean | `false` if the device didn't know the time and estimated it |
| `time_taken_ms` | integer, ms, 0 or more | How long the answer took |

The server keeps the time it gives Anki no later than now and no earlier than when the bundle was made. How it
applies each review is under [Applying reviews](#applying-reviews).

Reply 200, with one result for each review, in the same order:

```json
{"results": [{"review_id": "9f1c0a5be2d44c7a8b3e6f0d12a4c789", "status": "applied", "reason": null}]}
```

| `status` | `reason` | Meaning |
| --- | --- | --- |
| `applied` | `null` | Added to Anki's history |
| `duplicate` | `null` | This `review_id` was already dealt with |
| `skipped` | `reviewed_elsewhere` | The card was reviewed somewhere else after the bundle was made |
| `skipped` | `suspended` | The card is now suspended |
| `rejected` | `card_missing` | The card no longer exists |
| `rejected` | `bad_rating` | `rating` is an integer outside 1 to 4 |
| `rejected` | `unknown_bundle` | The server has no record of this card in that bundle |

The server keeps its record of which cards each bundle held after it deletes the bundle's files, so a review can
be uploaded days later.

**The device deletes a review only when its ID comes back with one of the four statuses. Any other reply, or no
reply: it keeps them all** and sends them again, with the same IDs.

### `POST /api/v1/bundles`

Request: `{"limit": 100}`. `limit` is the most cards to include, an integer from 1 to 200.

Reply 202: `{"bundle_id": "b1", "status": "building"}`.

A bundle can take a minute to make, so it isn't one long request. The server makes one at a time: asking again
while one is building returns that one's ID. It keeps the last 3 bundles.

### `GET /api/v1/bundles/<id>`

Reply 200: `{"status": "building", "done": 12, "total": 100, "error": null}`.

| Field | Type | Meaning |
| --- | --- | --- |
| `status` | `building`, `ready` or `failed` | |
| `done` | integer | Cards made so far |
| `total` | integer | Cards in the bundle; 0 until they're chosen |
| `error` | string or `null` | An error code from the table above when `failed`, else `null` |

With AnkiWeb sync on, a bundle can stay at `done` 0 for a few minutes while the collection and its pictures sync. If
that sync fails the bundle is still made, from what the server has.

### `GET /api/v1/bundles/<id>/manifest`

```json
{"version": 1, "bundle_id": "b1", "created_at_ms": 1790000000000,
 "pack_size": 37000, "pack_sha256": "<64 lowercase hex digits>",
 "cards": [{"card_id": "1700000000000", "front": [[0, 9000]], "back": [[9000, 14000], [23000, 14000]],
            "back_start": 0, "steps_left": 1, "fail_steps": 1}]}
```

| Field | Type | Meaning |
| --- | --- | --- |
| `version` | integer, 1 | |
| `created_at_ms` | integer, ms since 1970 | When the cards were chosen |
| `pack_size` | integer, bytes | |
| `pack_sha256` | string | SHA-256 of the whole pack, lowercase hex |
| `cards` | array | In study order, each card once. Empty when nothing is due |
| `front`, `back` | array of `[offset, length]` integers, in bytes | One per page of that side, top to bottom, at least one. Each is one JPEG inside the pack |
| `back_start` | integer, from 0 | The index in `back` of the page where the answer starts |
| `steps_left` | integer, 1 or more | Passes that finish the card this session |
| `fail_steps` | integer, 1 or more | What `steps_left` becomes after Again |

`steps_left` is 1 for a review card, and the remaining learning steps for a new or learning card. Each rating
does this:

| Rating | `steps_left` |
| --- | --- |
| Again | becomes `fail_steps` |
| Hard | finishes the card if it's 1, otherwise unchanged |
| Good | goes down by 1; at 0 the card is finished |
| Easy | finishes the card |

### `GET /api/v1/bundles/<id>/pack`

The JPEGs back to back, as `application/octet-stream`. Each page is a 320x240 baseline JPEG (the device can't
decode progressive ones). Without `Range`: 200 and the whole pack. With `Range: bytes=<first byte>-`: 206 with
`Content-Range`, so a broken download resumes.

### `GET /api/v1/status`

```json
{"server_time_ms": 1790000000000, "due": 42, "ankiweb": "off", "message": ""}
```

| Field | Type | Meaning |
| --- | --- | --- |
| `server_time_ms` | integer, ms since 1970 | The device sets its clock from this |
| `due` | integer | Cards there are to study today, new ones included, within Anki's limits |
| `ankiweb` | string | `off` (sync not turned on), `ok`, `error` (the last sync failed) or `needs_attention` |
| `message` | string | A plain sentence about the AnkiWeb state, or empty |

### How the device syncs

1. Set the clock from `/api/v1/status`. If this run started without knowing the time, correct its unsent answers
   and mark them exact.
2. Upload unsent reviews in batches of 50, waiting up to 60 seconds for each reply. Mark only the ones the server
   named as sent. If there were any, ask for the status again: its time is later than all of those answers.
3. If none are left unsent, ask for a new bundle, poll it for as long as it's `building`, and download the manifest and
   pack, resuming if the download breaks. Otherwise don't download a new one. A 404 means ask for another.
4. Refuse a bundle whose `created_at_ms` is before the last status, and ask again. The server gives the same bundle to
   everyone who asks while it's being made, and one whose cards were chosen before the upload would bring them back.
5. Switch to the new bundle only after the pack's SHA-256 matches. The old one stays usable until then, with its
   progress. A pack that doesn't match is downloaded once more, then given up on.

A download that was interrupted is carried on by the next sync, if nothing has been answered since and it's less than an
hour old.

## On the SD card

All files are in the root of the card (FAT32). `config.txt` is the user's, and the device makes the rest.

| File | What it is |
| --- | --- |
| `config.txt` | The settings: `wifi_ssid`, `wifi_password`, `server_url` and `access_key`, as `name = value` lines. `firmware/config.example.txt` is an example |
| `reviews_a.log` or `reviews_b.log` | The journal. Usually only one of them exists |
| `manifest_a.json` and `pack_a.bin`, `manifest_b.json` and `pack_b.bin` | The bundle in use, and room for the next one |

### The journal

The one record of everything that has to survive a power cut. One line for each event, added to the end and flushed
before the next card shows. A line is a letter, its fields, and the CRC-32 (8 hex digits) of everything before the last
space, all separated by single spaces.

| Line | Fields | Meaning |
| --- | --- | --- |
| `R` | `review_id bundle_id card_id rating answered_at_ms time_exact time_taken_ms` | An answer that hasn't been sent. `time_exact` is 0 or 1 |
| `S` | `review_id bundle_id card_id rating` | An answer the server has dealt with |
| `B` | `bundle_id slot now_ms` | This bundle is in use from here on. `slot` is `a` or `b` |
| `D` | `bundle_id floor_ms` | A download was started. Its cards must have been chosen at `floor_ms` or later. `- 0` gives it up |
| `C` | `estimated_ms` | The clock had lost the time. Answers after this have estimated times, until a sync corrects them |
| `T` | `now_ms` | A time to carry on from |
| `J` | `generation` | The lines above are everything the older file had |

- **Progress** is the `R` and `S` lines of the bundle in use, applied to its manifest in order. So a session carries on
  after an upload that works and a download that doesn't, and a power cut can't make a finished card come back.
- **Switching bundles** is adding one `B` line. `S` lines of older bundles mean nothing from then on, and are dropped the
  next time the journal is rewritten. `R` lines of any bundle stay until the server has named them.
- **A damaged line** is skipped. What's added after it starts on a new line. A last line that only lacks its newline
  counts. The same `R` line twice in a row counts once: that's a save that was repeated because the first one failed.
- **Rewriting** (marking answers as sent, correcting times, dropping old lines) writes the whole journal to the other
  file, reads it back, adds the `J` line and then deletes the older file. A file without a `J` line isn't finished and is
  ignored; if both have one, the higher generation wins. So at every moment exactly one file is in charge.
- After any failed write the journal is read again before anything else is written to it.

## Applying reviews

The server's own records are in `handheld.sqlite3`, next to the collection. Rows are never deleted.

| Table | What it holds |
| --- | --- |
| `reviews` | One row for every review a device sent, whatever became of it: what the device sent, the time given to Anki, `state` (`pending`, `applied`, `skipped` or `rejected`), `reason` and `revlog_id`, the ID of its row in Anki's history |
| `bundles` | When each bundle's cards were chosen |
| `bundle_cards` | Which cards each bundle held, and each card's newest review at that moment |

- **Once only.** A review is saved as `pending` before Anki is touched, and gets its final state after. If the
  server stops in between, the review is still `pending` when it's sent again, and the server first looks for it in
  Anki's history. All of this happens while the collection is open, so two uploads can't overlap.
- **Reviewed elsewhere** means the card has a review in Anki's history that is newer than the bundle's record and
  isn't in the server's own records. Entries that aren't reviews don't count: a due date changed by hand, or an
  answer in a cramming deck that doesn't reschedule.
- **Late answers.** Anki only answers as of now: it counts the days since the card's last review, and the next due
  date, from today. An answer given on an earlier day of Anki's (they start at 4 am, or as set in Anki) still has to
  get the interval, due date, memory state and history that it would have got then, with FSRS and without. So the
  server moves the card's last review and due date nearer by as much as the answer is late, lets Anki answer that, and
  moves the new due date back.
- **All or nothing.** Those steps, and the one under "Daily limits", are one SQLite transaction. If the server stops
  anywhere in it, the collection is as it was, and the answer is applied when it's sent again. The moved dates are never
  saved: Anki replaces both when it answers. An answer given today needs none of this and is one step of Anki's own.
- **Where a late answer still differs from Anki:**
  - A learning step that lasts past the end of the day is logged in days, not seconds. If a step only lasts past the end
    of the day of the upload, it's logged as a day all the same. And the "previous interval" of an answer to a card in
    learning is written as of the upload. This only changes how the history reads, not when the card comes back: it's
    due by the upload either way.
  - A card to repeat in a cramming deck that doesn't reschedule comes back a minute or so after the upload.
  - If a deck buries related cards, they're buried on the day of the upload.
- **Fuzz.** Anki varies each interval a little, and the server gives the same variation. But while you review in Anki
  itself, it also picks the quieter days within that range. The server doesn't, for any answer, so an interval can be a
  few days from the one Anki shows.
- **Daily limits.** Anki counts every answer against today's new and review limits, whenever it was given. If it was
  given on an earlier day, the server takes back what it added, for the deck and its parents, so a late upload
  doesn't use up today's cards. Answers given today still count.
- **Leeches.** If a failed answer makes Anki suspend the card as a leech, the device's later answers for it are
  `skipped` as `suspended`, since Anki wouldn't have shown it again either.

## Syncing with AnkiWeb

Off unless `server_config.json` has `"ankiweb": true`. [ankiweb.md](ankiweb.md) is the user's guide.

- **Normal syncs only.** Anki merges both sides' changes. When it can't, it asks for a full sync, where one side replaces
  the other. The server never does that: it changes nothing, reports `needs_attention` and says what to do. The code has
  no full upload at all, and its one full download is the `first-download` command, which refuses if there are cards.
- **Upload.** The server syncs, applies the reviews and syncs again, all in one opening of the collection, so nothing
  can change it in between. If the first sync fails, nothing is applied, because "reviewed elsewhere" can't be judged.
  If the second fails, the reviews count all the same, the status says `error`, and the next sync sends them.
- **Bundle.** The server syncs, then chooses the cards. Then it syncs media files for up to 120 seconds before drawing.
  What hasn't arrived by then carries on arriving in the background. Which file a picture's name means is decided when
  its card is drawn, so files that have just arrived count.
- **The collection stays free during a media sync**, so other requests are answered. During the rest of a sync they wait
  up to 10 seconds, then get `collection_busy`. A sync gives up after 20 seconds without a byte from AnkiWeb, and a login
  after 30.
- **Login.** The user name and password come from `anki_credentials.json`. The server keeps only the login key it gets
  for them, and logs in again if that's refused. No password, key or email goes into a log or a reply.
- **Backups.** Before the first sync of each day, into `handheld-backups/` next to the collection. The last 14 stay. If a
  backup fails, there's no sync.

## Card pictures

The server draws each side of a card in a headless browser and cuts it into 320x240 pages. `server/card.js` runs in the
browser: it covers occlusions, fits the width and measures. `server/render.py` does the rest.

- **Look.** 20 px text, black on white unless the card's own styles say otherwise. JPEG quality 85, never progressive.
- **Paging.** Pages break between lines of text, table rows and pictures. A table row or box taller than half a screen
  can break between its lines, and a picture is only cut if it's taller than a screen. If two columns have no gap at
  the same height, a line that doesn't fit is left off the page and is on the next one whole, so some lines are on both.
  There are no blank pages.
- **Width.** Long lines of code and long words wrap. A wide table shrinks to fit, down to 60%, and after that its words
  break.
- **Image occlusion.** The image fits one screen with its header. If that makes it less than half its natural size, the
  next page is a close-up, twice as big, around the shape being asked. Both sides do this.
- **Never show the answer.** Each occlusion front is checked in the finished picture: hiding the image must change
  nothing where the masks are. If it does, or anything about the masks is in doubt, the card is left out of the bundle.
- **Placeholders.** Sounds are removed. Where Anki would ask for a typed answer, the front has nothing and the back has
  the answer.
- **Time.** A card gets 5 seconds, for both sides together.

## Files

| Path | What it is |
| --- | --- |
| `sync_server.py` | How the server is started |
| `server/` | The server's code |
| `server_config.json` | The server's settings and access key, made on first start. Not in git; `server_config.example.json` is |
| `ankiweb_login.json` | The AnkiWeb login key, readable only by the user. Not in git |
| `handheld.sqlite3`, `handheld-backups/` | Next to the collection: the server's records, and its daily backups. Not in git |
| `bundle_cache/` | The last 3 bundles. Not in git, and safe to delete while the server is stopped |
| `tests/` | The server's tests |
| `scripts/check.py` | Runs every check at the same time |
| `scripts/e2e.py` | The whole project end to end, on a throwaway collection and a local sync server |
| `scripts/wiring.py` | Draws `docs/wiring.svg` from `firmware/src/pins.h` |
| `firmware/` | PlatformIO project: `lib/core` (device logic, no Arduino code), `lib/tjpgd` (JPEG decoder), `src` (the T4; `pins.h` has every pin), `sim` (the simulator), `test` (tests of `lib/core`) |
| `cad/` | The case, in build123d, as its own uv project. `cad/out/` has the files to print, pictures and print times |
| `docs/` | This file, the drawings and the guides |
| `README.md` | What it is and where to start |

### Libraries

The firmware's, with exact versions in `firmware/platformio.ini`:

| Library | Used for | License |
| --- | --- | --- |
| PlatformIO's espressif32 6.12.0 | Building for the T4 | Apache 2.0 |
| Arduino core for the ESP32 2.0.17, with its SPI, Wire, SD and WiFi libraries | The T4's hardware | LGPL 2.1 or later; SD is Apache 2.0 |
| ESP-IDF 4.4, inside the Arduino core (with FreeRTOS, lwIP, FatFs and Mbed TLS) | The same | Apache 2.0; MIT, BSD, FatFs's own (BSD-like), Apache 2.0 |
| The ILI9341's start-up values in `t4_display.cpp`, from TFT_eSPI 2.5.43 | Turning the screen on | MIT and BSD |
| ArduinoJson 7.4.3 | JSON | MIT |
| TJpgDec R0.03, copied into `firmware/lib/tjpgd` from TJpg_Decoder 1.1.0 | Drawing pages | Its own: free for any use if the notice stays in the source |
| Aileron Regular, made into `font.cpp` from the copy in Pillow | Text on the device's own screens | CC0 |
| doctest 2.4.12 | Tests only | MIT |
| zlib, macOS's own | Simulator only | zlib |

The case's, with exact versions in `cad/uv.lock`. They only run on the user's computer: nothing of them is in the repo or in the
files they make.

| Library | Used for | License |
| --- | --- | --- |
| build123d 0.15.0 | The shapes | Apache 2.0 |
| Open CASCADE, inside nanocct 8.0.2 | The same | LGPL 2.1 with an exception |
| manifold3d 4.0.0 | Overlaps and cuts | Apache 2.0 |
| trimesh 5.2.6 | Meshes | MIT |
| PyVista 0.49.3 and VTK 9.7.3 | Pictures | MIT and BSD |
| Pillow 13.0.0 | Labels in the pictures | MIT-CMU |
| pytest 9.2.0 and pytest-xdist 3.9.0 | Tests only | MIT |

PrusaSlicer (AGPL 3) isn't a library here: the build runs the user's own copy, if there is one, for the print times.

## Decisions

Each ticket that decides something adds a `### <ticket> (<date>)` block at the end of this section. A decision
that changes an earlier one says which, and the sections above are updated in the same PR.

### ANKI-1 (2026-12-23): the user's own

**Look** (the user approved the mockup)

- White body, about 78 x 108 x 20 mm, screen wide at the top, four round buttons in a row below it. No logo, no
  numbers or labels on the buttons, no separate black outline part (the screen's own black edge may show).
- Buttons left to right, in AnkiDroid's colors: Again red `#d32f2f`, Hard blue-gray `#455a64`, Good green
  `#4caf50`, Easy light blue `#03a9f4`. The Prusa Mini has no multicolor, so the caps are separate parts, printed
  from a multi-color PLA sample pack. Close shades are fine.
- Two small side buttons on the right: page up, page down. USB and the power button on the top edge.

**Behavior**

- Any front button flips the card, then the four buttons rate it. The card fills the whole screen: no rating
  labels.
- Holding page down syncs. Any front button wakes the device. After a long idle it turns fully off and the power
  button turns it on.
- A failed card comes back later in the session until it's passed.
- All decks, following Anki's own daily limits and new cards, with a server setting to choose decks.
- If a card was also reviewed somewhere else after the download, that review wins and the device's is skipped.
- Setup is a text file on the SD card (Wi-Fi, server address, access key).
- The server runs on the user's Mac now and may move to a cloud server later, so nothing may depend on being on
  the same machine or network.

**Out of scope:** audio, math, typing answers, a deck picker on the device, cloud hosting, HTTPS, undo,
over-the-air updates.

### ANKI-2 (2026-12-23): this document

- Front button centers are 15.24 mm apart, 6 holes of 2.54 mm perfboard. The approved picture had 16 mm.
- The mockup's side buttons are 4 mm apart, centered on the screen's height and across the body's depth.
- Error codes `bad_request`, `unauthorized`, `not_found`, `not_ready`, `bad_range` and `internal_error`, and
  `rejected` reasons `bad_rating` and `unknown_bundle`, complete the lists in the protocol.
- A `limit` outside 1 to 200, or more than 200 reviews in one upload, is `bad_request` rather than trimmed.
- A failed bundle's `error` is an error code, not a sentence.

### ANKI-3 (2026-12-23): downloads and uploads

- The rules under [Applying reviews](#applying-reviews), including that hand-changed due dates and cramming answers
  don't count as reviews done elsewhere: skipping loses the device's answer for good.
- Late learning cards kept Anki's own due date, and only review cards were corrected. ANKI-9 changed that: every late
  answer is now scheduled as of the day it was given.
- Answers from an earlier day don't count against today's limits. The server measures what each one added to its
  deck's counts and takes back exactly that. For a card in a filtered deck, that's the filtered deck.
- That correction is in the same transaction as the late answer (since ANKI-9), so a stop can't come between them.
- `POST /api/v1/bundles` opens the collection briefly, to answer `collection_busy` at once. The cards are chosen
  afterwards in the background, so a bundle can still fail with `collection_busy`.
- A card is left out of a bundle, with a line in the server's log, if Anki can't render it, its front is blank or
  the browser can't draw it. If that leaves no cards, or the browser dies, the bundle fails, so the device keeps
  the one it has. A missing media file doesn't leave a card out: it shows as it does in Anki.
- A picture loads whatever its file name, `%`, `#` and `?` included. If a name in a card is exactly a file's name,
  that file is used. Otherwise it's read as Anki reads it, where `%20` means a space.
- Pictures, styles and fonts that a card links to on the web are loaded, as in Anki. Nothing else is.
- Every request without the right key is 401, even for an address that doesn't exist. A wrong method is
  `not_found`.
- If the `decks` setting lists a deck and one of its subdecks, the subdeck's own entry is ignored, so the parent's
  limits hold.
- A card in a cramming deck that doesn't reschedule has `steps_left` and `fail_steps` of 1, because Anki sends it
  home after one pass and a second would be a real review.

### ANKI-4 (2026-12-23): card pictures

- The rules under [Card pictures](#card-pictures).
- Occlusions are drawn as Anki 25.09.5 draws them, by our own code. Its source has no tag of its own: the package was
  built from commit `217701ba`, whose occlusion code is the same as tag `25.09.4`.
- Two differences from Anki. On the back, a mask that overlaps the answer is cut away from it, because the device has no
  "Toggle Masks" button. And a template that changes the shapes through `anki.imageOcclusion.setup()`'s callbacks is
  ignored: the shapes are drawn as they are stored.
- An occlusion whose image is missing is left out. This narrows ANKI-3's rule that a missing file doesn't leave a card
  out, as does the older add-on's card if the picture of its masks is missing.
- The older add-on's cards aren't scaled to one screen and get no close-up. Their masks are a picture, so the server
  can't tell which one is being asked.
- A card is also left out if either side has nothing to show (such as only a sound), if it isn't drawn within 5 seconds
  (such as a web picture that never arrives), or if a side is over 66 screens long.

### ANKI-5 (2026-12-23): AnkiWeb sync

- The rules under [Syncing with AnkiWeb](#syncing-with-ankiweb).
- A bundle is still made when the sync before it fails, whatever the reason. That's safe, because an upload has to sync
  first and then skips what was reviewed elsewhere.
- The second sync of an upload only happens if a review was applied.
- Anki finds "no changes" by comparing the milliseconds at which each side last changed. An answer in the very
  millisecond a sync ended would never be noticed, so before a sync the server looks for unsent reviews and cards, and
  moves the collection's time on by 1 ms if Anki would miss them.
- Media files are synced through an empty collection in memory that points at the real media folder. Anki stops a media
  sync when its collection closes, and keeping the real one open would block every other request.
- If the media folder is empty but Anki's records say it had files, media isn't synced. Anki would take them all for
  deleted, and delete them on AnkiWeb and every device.
- `first-download` first asks AnkiWeb with a new, throwaway collection. The real one may be empty because its cards were
  deleted, and even asking with it would delete them on AnkiWeb too.
- A problem with media files alone leaves `ankiweb` at `ok` and explains itself in `message`.
- The state in `/api/v1/status` isn't saved. After a restart it's `ok`, with a message that nothing has synced yet.
- The login key is kept with the sync address it belongs to, and never sent to another. AnkiWeb can move an account to
  another of its addresses, and that one is remembered too.

### ANKI-6 (2026-12-23): the device app and the simulator

- The file names, the journal's format and its rules under [On the SD card](#on-the-sd-card).
- The journal alternates between two files instead of being replaced by a rename. On FAT, a power cut during a rename can
  leave two names for the same data, and then deleting either one destroys both.
- Sent answers of the bundle in use stay in the journal. Without them, an upload that works before a download that
  doesn't would bring finished cards back, to be answered again under new IDs.
- The device refuses a bundle whose cards were chosen before its last upload (step 4 of
  [How the device syncs](#how-the-device-syncs)). Asking for the status a second time gives it a time from the server's
  own clock to compare with, so the device's clock doesn't matter.
- The pack is checked by reading it back from the SD card, so a card that loses what it's given is found too.
- If the SD card fills up during a download, what has arrived is deleted, so that there's room for answers.
- The device always asks for 200 cards, the most the protocol allows. Anki's daily limits decide how many there are.
- Every rating counts for the session, whatever the server makes of it: a `skipped` or `rejected` answer doesn't bring
  its card back.
- "Last synced" is how long ago, not a time of day, because the device doesn't know its time zone. While its clock is
  estimated, it says "over", since it doesn't know how long it was off.
- `server_url` is `http://` and a host, with no path.
- `lib/core` draws every screen itself, text included, so the simulator's pictures are what the T4 will show.
- `lib/core` doesn't handle sleep. ANKI-7 can turn the device back on with `App::begin()`, which shows the home screen
  with the same card next. (Changed by ANKI-7: it does now.)

### ANKI-7 (2026-12-23): the T4

- `lib/core` decides when to dim, sleep and turn off, and has the self-test, the buttons' timing and the battery's
  percentage. `firmware/src` only talks to the hardware. So all of it runs in the simulator and the tests.
- The HTTP client is our own, on plain sockets, and the simulator uses it too instead of libcurl. Without a board, that's
  the only way to try the T4's network code. The ESP32's own clients also can't be cancelled while they connect.
- The screen's driver is our own as well: about 100 lines, with TFT_eSPI's start-up values. TFT_eSPI itself wants its
  pins as build settings, and every pin should be in `pins.h`.
- The screen runs at 40 MHz, not LilyGO's 60, which is over what the ESP32 promises for these pins. The SD card runs at
  20 MHz, and at 4 after the first problem that isn't a missing or full card.
- The rotation comes from LilyGO's photo of the T4, where text is upright with the buttons below and USB on the left.
- The PSRAM isn't used. A sync needs at most 65 kB on top of the Wi-Fi, and about 175 kB should be free by then.
- What goes through deep sleep is the clock, the card, its side and page, and how long it had been looked at. Everything
  else is worked out again from the SD card. A sleep doesn't count towards how long an answer took, and neither does the
  time from the last press until it fell asleep.
- The clock counts as exact after a sleep. The chip's own oscillator keeps it, which can be a few percent off, so after an
  hour asleep it may be off by a few minutes until the next sync.
- A front button that's stuck down when the device falls asleep can't wake it that time. Otherwise it would wake at once,
  over and over, until the battery is empty.
- While an answer can't be saved, the device stays on, dimmed, until it's saved or the battery is empty.
- "Charge me" isn't shown when the power chip says that USB is in, or under 2.5 V, where there can't be a battery. If the
  chip doesn't answer and the charger makes the voltage jump about without a battery, it can still show by mistake.
- Review IDs come from a hash of the chip's noise, read at every start before the ADC or the Wi-Fi is used, its serial
  number, a counter, the time, and more from the generator for each ID. A repeated ID would lose an answer.
- The device calls itself `t4-` and its serial number.
- The self-test leaves after 10 minutes without page up or page down. The front buttons don't count, because their pins
  are loose until they're soldered.

### ANKI-8 (2026-12-23): the case

- The body is 82 x 108 x 23 mm, not the mockup's 78 x 108 x 20. This changes ANKI-1's size, within the 4 mm its ticket allowed. The
  board sits 5.5 mm off the screen's middle, so with the screen centered it needs 82 mm. The battery lies behind the buttons, and
  the two together need 23. The caps, their colors and spacing, and their distance from the screen stay as they were.
- The width and depth follow from the parts' sizes, with 82 and 23 as the least. A board 1 mm bigger makes the body 84 mm wide.
- Two screws hold the board, not four, because the panel covers the other two holes. Their posts have slots, so the board can slide
  0.5 mm each way. The window shows 1 mm around the picture, which hides the rest of an error.
- The front buttons' perfboard is screwed to the front shell and not to the carrier, so that a press doesn't bend the carrier over
  the battery.
- The header's wires leave through a 20-pin ribbon plug without its clip. Dupont plugs are 14 mm long, and would make the body 27 mm
  deep. Only 8 of the ribbon's 20 wires are used. The others, with the battery's voltage and 5 V in them, have to be cut off at
  the plug.
- If the panel is the 2.2" one, the window is 2.5 mm left of the middle. Centering it would take an 88 mm body.
- The side switches are beside the antenna, where the mockup has them. They may weaken the Wi-Fi a little.
- The plunger sticks out 2 mm, and stops short of the panel's edge, not just of the button. Otherwise the panel would catch on it
  when the board goes in.
- The fit test is cut out of the real shells instead of being drawn on its own, so it can't disagree with them.
- The build gives the same files every time. The STEP file has no colors, because they come out in a random order.
- PrusaSlicer runs from the command line with a new, empty settings folder each time, so the user's settings are never read or
  changed. The check doesn't slice: `pytest -m slicing` does.
- Nothing is uploaded: the models are checked and sliced on this computer.

### ANKI-9 (2026-12-23): the guides and the end-to-end check

- The shopping list comes in two parts. What depends on the board (the battery's plug, the ribbon, the screws) is bought
  after it has been measured and has run the self-test.
- The wiring drawing is made by `scripts/wiring.py` from `pins.h`. Neither the header's row of pins 1 to 10 nor pin 1's
  end is known, and the plug goes on either way round, so it gives the ribbon's wire numbers for all four cases. Which
  three wires are ground tells them apart, before any wire is cut; any of the four will do. The board's own boot and
  GPIO 39 buttons check the result.
- On the handheld, the real server's key and the real cards come before the first real review, and answers from another
  collection are sent to its own server first ([ankiweb.md](ankiweb.md#turning-it-on)).
- Late answers were scheduled as if given at the upload: with FSRS, 3 days late, a card due after 48 days got 55. Now
  the card's past is moved nearer, inside one transaction with the answer ([Applying reviews](#applying-reviews)). Reading
  the next states from a moved card and undoing the move, then answering the real one, was the other idea. It logs an
  answer given early in a filtered deck as a normal review, because Anki takes that from the card it answers.
- `tests/test_scheduling.py` compares late answers with Anki answering a copy whose whole past is moved. That stand-in was
  itself checked once, outside the repo: Anki 25.09.5 with its clock set to each answer's moment, against the server, on
  5,600 random cards and uploads, around both clock changes, in four time zones. It found only the differences listed
  there, and one stability that was off by 0.0001 from rounding.
- The tests in `tests/test_docs.py` hold the drawing, the pin tables, the shopping list and the list of sizes to measure to
  the code.
- The first run is on a clone of the project, which has no `db/`, rather than on another `collection_dir` in the real
  folder, where one forgotten setting would put test reviews into the real collection.
- The charging current is unconfirmed and may be far too high for the cell: the IP5306's data sheet gives 2.1 A, the cell
  takes 0.5 A at most, and the firmware doesn't limit it. The build guide has the user measure it and charge only from a
  source measured at 0.4 A or less. Limiting it in the firmware isn't done: it isn't known that this chip takes it.
- No US shop had the protected 503450 cell in stock, so the list points to its maker, with a smaller US cell as the second
  choice.
- `scripts/e2e.py` uses the tests' own helpers for the collection, the sync server, the server and the simulator. It isn't
  part of the check.

## Unconfirmed

Check these on the real board. The case and firmware should leave room for each to be wrong.

Unplug USB and the battery before any continuity or resistance check. Don't plug a battery into the board until its
polarity is checked. The self-test is the firmware's test page (hold page up while turning on).

| What | Why it's unsure | How to check |
| --- | --- | --- |
| Board size (66 x 43 x 12 mm), and where the holes, screen, USB, SD slot, buttons and header are | Not measured. The user has a T4 V1.3 but not to hand | With everything unplugged, measure the size and each position from two edges with calipers |
| What the case assumes about the board: the header is fitted and its pins face away from the screen; the panel covers the holes at the antenna's end; the power button is the one marked RST, 25 mm right of the holes' middle | From product photos, an article's pinout picture and LilyGO's own case | Look and measure before printing: [cad/README.md](../cad/README.md#1-measure) lists every size, and its fit test shows what's still off |
| How the case prints and closes: gaps, screw holes, caps | Checked in the model and sliced, never printed | Print the fit test and go through its table |
| Wi-Fi with the side switches beside the antenna | It depends on the wires | With the case closed, in the place the device will be used, the self-test should still connect to the Wi-Fi and get the server's reply |
| The screen panel's outline, thickness and place on the board | From LilyGO's drawing and photos | Measure them: [cad/README.md](../cad/README.md#1-measure) |
| Screen size, 2.4" | LilyGO's drawing of the panel is `T4V1.3-2.4inch.dwg`, but the schematic names the panel `TM022HDH26`, which looks like a 2.2" part number | On USB, show the self-test's colors and measure the lit area: about 49 x 37 mm is 2.4", 45 x 34 mm is 2.2" |
| Battery plug, 1.25 mm pitch | An article's pinout picture says 1.25 mm, but the schematic's connectors are labeled `PH-2-WO`, and PH is normally a 2.0 mm family. The case has room for either | With everything unplugged, measure between the centers of the socket's two pins with calipers, before buying |
| Battery plug polarity | Sellers wire these both ways | With everything unplugged, find the socket contact that beeps to the USB socket's shell: that's minus. It must meet the battery's minus wire (meter on DC volts at the loose battery's plug; don't let the probes touch). Check the board's marks agree |
| How fast the board charges | The IP5306's data sheet gives 2.1 A typical; the 1000 mAh cell takes 0.5 A at most. Whether the T4 limits it isn't known, and the firmware doesn't | Measure the USB current with a partly used battery connected: [build-guide.md](build-guide.md#how-fast-the-board-charges) |
| PSRAM, 8 MB | The schematic's memory part is `PN18S32`, which may be 4 MB. The ESP32 maps only 4 MB directly either way, so don't rely on more | Read the part number on the memory chip and look up its size |
| How the board sits (USB on top, SD, plug and buttons left, antenna right) | Derived from LilyGO's pinout picture and photo. Screen rotation depends on it | Hold it screen up, USB on top, and look. On USB, the self-test should be upright. If not, change `kUpsideDown` in `firmware/src/pins.h` |
| Screen colors | The order of red and blue differs between panels | On USB, go through the self-test's colors with page up: each should match its name. If not, see [firmware/README.md](../firmware/README.md#if-somethings-wrong) |
| Which button is the power button, and where it is | The schematic's `reset` switch is wired to both the IP5306's key input and the ESP32's reset | On USB, press the board's buttons: the one that restarts the screen is it |
| The IP5306 answers over I2C, and how long it takes to switch off with `0x35` | Only some IP5306 chips have I2C. LilyGO's example comments call `0x37` the default next to the line that writes `0x35` | The self-test says whether it answers. Then on a checked battery, USB unplugged: a front button should wake it after 10 idle minutes (`0x37` works), and not after 65 (`0x35` works; that's 2 minutes for it to switch off). If it still wakes after 65, try 75 |
| The power chip's signs that USB is in (registers `0x70` and `0x71`) | From other boards' code, not from LilyGO | With a checked battery, the self-test's battery line should end in "USB in" on USB, and not without it |
| Battery voltage on USB without a battery | It depends on what the charger does with nothing to charge | On USB with no battery, look at the self-test's battery line. "Charge me" must not show on the home screen |
| Which row of the header is pins 1 to 10, which end pin 1 is at, and whether a header is fitted | Not on the schematic | Look for the header. With everything unplugged, one row has a single pin that beeps to the USB socket's shell: it's pin 2, 2nd from pin 1's end |
| Which ribbon wire reaches which pin | It depends on the row above, on which way round the plug goes, and on the usual wiring of such a plug (odd wires to one row, even to the other) | The three ground wires, then the board's boot and GPIO 39 buttons: [build-guide.md](build-guide.md#4-solder-the-buttons) |
| Button pins and wiring ([Buttons](#buttons)) | Not wired or tried yet | With everything unplugged, each front button's pin reads about 10k to GND, and beeps to 3V3 while pressed. Then each button shows in the self-test |
| Page up's 4.7k pull-up on GPIO 39 | Read from the schematic only | With everything unplugged, measure from header pin 10 to 3V3: about 4.7k |
| Battery voltage on GPIO 35, halved | Read from the schematic only | Measure the loose battery's voltage, plug it in (polarity checked), leave USB unplugged: the self-test should read about the same |
| The board's own buttons | `T4_V13.h` and the schematic say 37, 38 and 39. The pin table in LilyGO's README disagrees; it's not used here | In the self-test, one of the three should show as page up (39), and the boot button as page down |
| Everything else on real hardware | Nothing here has been tried on it | Run every part of the self-test: buttons, colors, SD, battery, Wi-Fi and the server's reply |
| A large collection, and a long first sync of its media | Only tried with a few cards | After turning sync on, time the first `sync` and the first download to the handheld |
| Cards from the image occlusion add-on | Tested with a copy made by hand, never with a real one | Look at some on the handheld: the front must not show the answer |
| Scheduling on your own collection, above all with FSRS | Compared with Anki on made-up cards, on one computer | [ankiweb.md](ankiweb.md#if-you-use-fsrs) |
| The real AnkiWeb | Sync has not been tried with it | Follow [ankiweb.md](ankiweb.md): back up the collection, turn sync on, review one card, sync, and find that review on the phone |
