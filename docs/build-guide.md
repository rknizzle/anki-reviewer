# Build guide

How to go from a LilyGO T4 V1.3 to a handheld Anki reviewer, in order. Each step says what to do and what can hurt; the
details are in the pages it links to.

**Nobody has built one yet.** The firmware compiles, the case slices and a simulator runs against the real server, but
none of it has been tried on a board or a printer. Expect to correct something.

You need: a Mac, a 3D printer (the case is sized for a Prusa Mini), a soldering iron and a multimeter. The parts and
tools are in the [shopping list](shopping-list.md). On the Mac, install [uv](https://docs.astral.sh/uv/),
[PlatformIO](https://platformio.org/install/cli) and [PrusaSlicer](https://github.com/prusa3d/PrusaSlicer/releases).

## The four things that can hurt

1. **A battery plugged in the wrong way round** can destroy the board or start a fire. Check it with the meter first
   ([step 5](#5-the-battery)).
2. **The board may charge the battery too fast.** Measure before you let it charge unattended
   ([how fast](#how-fast-the-board-charges)).
3. **The ribbon carries battery voltage and 5 V** next to the button signals. A plug the wrong way round, or a loose
   wire, puts them where they don't belong ([step 4](#4-solder-the-buttons)).
4. **The server changes your Anki scheduling for good.** Try everything on a test collection first
   ([step 7](#7-first-run-on-a-test-collection)).

Unplug USB **and** the battery before you solder or touch the board with a probe.

## 1. Look at the board

Unplugged, with calipers. Check:

- It says **T4 V1.3**.
- A 2 x 10 pin **header** is fitted, and its pins point away from the screen. **If not, stop:** the case has to change.
- Which **screen** it has: the lit area (you can also measure it in step 2) is about 49 x 37 mm for 2.4", 45 x 34 mm
  for 2.2".
- The **battery socket's pitch**, between the centers of its two pins: 1.25 or 2.0 mm. It decides which plug to buy.

Then fill in the sizes. Where each one is measured from is in [cad/README.md](../cad/README.md#1-measure). All of these
are guesses until you've measured them. Where yours differs by more than 0.3 mm, change it in
[`cad/params.py`](../cad/params.py) before you print.

| Name | We think (mm) | Yours |
| --- | --- | --- |
| `panel` | "2.4" (inches) | |
| `outline`, the panel's (width x height x thickness) | 60.26 x 42.72 x 2.55 (2.2": 55.3 x 40.1 x 2.5) | |
| `antenna_margin` (mark the picture's edge with tape in step 2) | 3.0 (2.2": 3.7) | |
| `board_margin` | 0.0 (2.2": 5.0) | |
| `board_length` | 65.9 | |
| `board_width` | 40.8 | |
| `board_thickness` | 1.6 | |
| `holes_long` | 61.1 | |
| `holes_short` | 36.1 | |
| `hole_diameter` | 2.0 | |
| `screen_height` | 3.5 | |
| `usb_x` | 6.9 | |
| `usb_out` | 1.3 | |
| `usb_height` | 2.8 | |
| `power_x` | 25.0 | |
| `power_out` | 0.6 | |
| `power_deep` | 1.75 | |
| `boot_x` | -1.2 | |
| `sd_y` | 4.4 | |
| `sd_out` | 0.4 | |
| `sd_height` | 1.9 | |
| `header_x` | 9.0 | |
| `header_y` | -15.6 | |
| `header_base` | 2.54 | |
| `socket_height` | 6.0 | |
| `plug_size` | 30.2 x 6.1 x 10 (the ribbon's plug: measure when it arrives) | |
| `switch_height` | 5.0 (when the switches arrive) | |
| `battery` | 50 x 34 x 5 (when it arrives) | |
| `perfboard_thickness` | 1.6 (when it arrives) | |
| `screw_head` | 3.8 x 1.6 (when they arrive) | |

## 2. Flash it and run the self-test

Before any soldering, on USB power, with **no battery** and the SD card out. Follow
[firmware/README.md](../firmware/README.md#flash-it) to flash it, then start
[the self-test](../firmware/README.md#the-self-test): hold the board's GPIO 39 button (one of the three in a row) while
plugging in USB.

**Only the self-test is usable now.** With no buttons soldered, the loose pins press buttons by themselves in the normal
app and keep it awake, and Good, Easy, Again or Hard may light up on the test page.

Check that the picture is upright with USB on top, and that each color matches its name (page up shows them). If not,
[firmware/README.md](../firmware/README.md#if-somethings-wrong) says what to change. Then put in an SD card with
[`config.txt`](../firmware/config.example.txt) ([how](../firmware/README.md#set-it-up)): SD card and Wi-Fi shouldn't be
red. Server stays red until a server runs (step 7).

**Now buy [the rest of the parts](shopping-list.md#buy-after-measuring).**

## 3. Print the fit test

About an hour: [cad/README.md](../cad/README.md#2-print-the-fit-test) has the files and a table of what to try and which
size to change. Change `cad/params.py`, rebuild and print the piece again until it fits.

## 4. Solder the buttons

Everything unplugged. The drawing is seen **from the back** of the board, USB up, so left and right are swapped: Again is
on the right.

![Wiring](wiring.svg)

1. **Find pin 1 of the header.** Which of its two rows is pins 1 to 10, and which end pin 1 is at, aren't known. Find
   the header pins that beep to the USB socket's metal shell: they're ground. One row has a single one: that's pin 2, in
   the row of pins 1 to 10, and the end it's 2nd from is pin 1's end. The other row has two, 4th and 6th from that same
   end (pins 17 and 15). Mark pin 1 on the board. If you find something else, stop.
2. **Prepare the ribbon.** Cut one plug off, pull the wires apart at the cut end, and number them 1 to 20 from the marked
   (usually red) edge. Strip a little off each end, and keep the ends from touching.
3. **Find out which way the plug is on.** Push it onto the header. With the meter, try all 20 wires against the USB
   socket's shell, note which beep, and find that set in this table. **Exactly those three must beep, and no others.**

   | Ground wires that beep | GND | 3V3 | Hard | Easy | Page up | Good | Again | Page down |
   | --- | --- | --- | --- | --- | --- | --- | --- | --- |
   | 3, 8, 12 | 3 | 5 | 13 | 17 | 19 | 20 | 14 | 10 |
   | 9, 13, 18 | 18 | 16 | 8 | 4 | 2 | 1 | 7 | 11 |
   | 4, 7, 11 | 4 | 6 | 14 | 18 | 20 | 19 | 13 | 9 |
   | 10, 14, 17 | 17 | 15 | 7 | 3 | 1 | 2 | 8 | 12 |

   **If your set is none of the four, the plug is one off, or something else is wrong. Move it and try again. If it still
   doesn't match, stop, and don't cut anything.** Any of the four is fine, as long as the plug stays that way round: mark
   the plug and the board so that it always goes on the same way, and write down your row of the table.
4. **Check it a second way.** The table follows the usual way such a plug is wired, which nobody has measured on this
   board. With everything still unplugged and the plug on, put one probe on the USB socket's shell:
   - The wire in your row's **Page down** column must beep while you press the board's **boot button**, and not without it.
   - The wire in your row's **Page up** column must beep while you press the board's **GPIO 39 button** (one of the three
     in a row: try each), and not without it.

   If either doesn't, stop, and don't cut anything.
5. **Cut off the 12 wires you don't use** right at the plug, with the plug off the board. Keep only the 8 wires of your
   row of the table. Cover every cut end with heat shrink or tape, so that no two can ever touch: VBAT and 5 V are among
   them.
6. **Solder the two boards** as in the drawing. Their sizes, hole positions and how short to cut the wire ends are in
   [cad/README.md](../cad/README.md#4-put-it-together). The four 10k resistors go from each front button's signal to GND.
7. **Check with the meter before plugging in.** Between the 3V3 and GND wires: no beep, ever, whatever you press. Each
   front button's wire: about 10k to GND, and beeps to 3V3 while pressed. Page up and page down: beep to GND only while
   pressed.
8. Push the plug on the way you marked, plug in USB, and run the self-test again. Press all six: each gets a line above
   its name while down and below it afterwards, and no name lights up by itself.

## 5. The battery

**Use only a lithium polymer cell with a protection circuit** (a small board under the tape where the wires leave). Never
charge, or keep using, a cell that's unprotected, puffy, dented, torn, hot or smells sweet. Don't pierce, bend or
squeeze it.

**A bad cell:** don't charge it. Put it by itself on or in something that won't burn (a metal or ceramic pot, on stone),
away from anything that will, tape its contacts, and take it to a battery recycling or household hazardous waste point.
Not in the trash. If it swells, smokes or gets hot while connected, unplug USB only if you can do it safely, get away,
and call the fire service.

### Check the polarity

Sellers wire these plugs both ways, and the colors of the wires prove nothing. **Don't plug the battery in until you've
done all of this.**

1. Unplug USB. With the meter's beep, find which contact of the **board's** socket beeps to the USB socket's metal shell.
   That one is minus. It must agree with any + and - marked on the board. If it doesn't, stop and find out why.
2. Set the meter to DC volts. With the battery plugged into nothing, put a probe on each contact of its plug, without
   letting the probes touch each other or both touch one contact. About +3.7 V means the red probe is on plus; a minus
   sign means it's on minus.
3. Hold the plug the way it goes into the socket. The battery's minus must land on the board's minus.

**If it's the other way round**, swap the two pins in the plug: lift the little plastic latch over one pin with a needle,
pull that wire out, and cover its metal end with tape. Do the same with the other, then put each into the other's slot
until it clicks. Only ever one bare end at a time, and never cut both wires at once. Then check again from step 2.

If the plug doesn't fit the socket, it's the wrong pitch. Don't force it.

Then, with USB unplugged, plug it in, turn the board on with the self-test's button held, and compare the battery's
voltage with what your meter read: they should be about the same.

### How fast the board charges

The board charges through an IP5306 chip, and the firmware doesn't limit it. Its
[data sheet](https://www.electrokit.com/upload/quick/12/91/662c_IP5306.pdf) (Injoinic, V1.10) gives a typical charging
current of **2.1 A**, lowered only when the chip gets hot or the USB voltage sags. The suggested 1000 mAh cell is made
to charge at 0.2 A, and **at most 0.5 A** ([maker's
page](https://ydlbattery.com/products/3-7v-1000mah-503450-lithium-polymer-ion-battery)). What the T4 actually draws is
**unconfirmed**: nobody has measured it. So, the first time:

1. Put the [USB current meter](shopping-list.md#tools) between a charger and the board, with a partly used battery
   (about 3.7 V) connected, on a surface that won't burn, and stay there.
2. Read the current. **0.4 A or less** means the cell gets no more than about 0.5 A.
3. If it's more, unplug it. Try a weaker source, such as a USB 2.0 port or a plain USB hub without its own power, and
   measure again. **Charge only from a source that you have measured at 0.4 A or less.** A Mac's port or a phone charger
   can supply much more.
4. If nothing gives 0.4 A or less, don't charge with this board until you've settled it: for example with a cell whose
   maker allows the current you measured.

Flashing and reading the serial log charge the battery too, so the same applies to the computer's port. Each time you
charge, feel the case now and then at first, and unplug it if it gets hot.

## 6. Print the rest and put it together

[cad/README.md](../cad/README.md#3-print-the-rest) has the print settings and
[the order of assembly](../cad/README.md#4-put-it-together). Read [what can go wrong](../cad/README.md#what-can-go-wrong)
first. Above all:

- **M2 x 8 screws are only for the back.** One in place of an M2 x 5 comes out through the front, by the screen.
- The battery goes in only after its polarity check, and nothing may press on it or poke it.
- Run the self-test once more before you close the back, and again after.

## 7. First run, on a test collection

The server writes your reviews into the Anki collection in its `db` folder, and that can't be undone. So the first run
uses a **second copy of this project**, which has none of your data. From the project's folder:

```sh
git clone . ../anki-handheld-test
cd ../anki-handheld-test
uv venv --python 3.9 venv
uv pip install --python venv/bin/python -r requirements.txt
venv/bin/playwright install chromium
```

Make a collection of twelve made-up due cards. It stops if there's already a collection:

```sh
test ! -e db && venv/bin/python -W ignore - <<'PY'
import os
from anki.collection import Collection
os.makedirs("db/collection.media")
col = Collection("db/collection.anki2")
for i in range(12):
    note = col.new_note(col.models.by_name("Basic"))
    note["Front"], note["Back"] = f"Test question {i}", f"Answer {i}<br>" + "a long line<br>" * (i % 3 * 10)
    col.add_note(note, col.decks.id("Default"))
    card = note.cards()[0]
    card.type = card.queue = 2
    card.due, card.ivl, card.factor = 0, 1, 2500
    col.update_card(card)
col.close()
PY
```

Start the server, from the test folder:

```sh
venv/bin/python -W ignore sync_server.py
```

The first time, it prints an access key. Then:

- **The address.** `ipconfig getifaddr en0` prints the Mac's address on Wi-Fi (or see System Settings > Wi-Fi >
  Details). On the SD card's `config.txt`, set `server_url = http://<that address>:3345` and `access_key` to the printed
  key, with your Wi-Fi's name and password. The network has to be 2.4 GHz, and the same one the Mac is on (not a guest
  network).
- **The firewall.** The device has to reach port 3345 on the Mac. If macOS asks whether Python may accept incoming
  connections, allow it; if it's on and didn't ask, see System Settings > Network > Firewall > Options. To test, open
  `http://<that address>:3345/api/v1/status` on a phone on the same Wi-Fi: any reply, even a refusal, means it gets
  through.
- **It's plain HTTP:** anyone who can watch your network's traffic can read the access key and then use your server, so
  run it only on a home network you trust, and stop it when you're not syncing.

Now on the handheld: hold page down to sync, review ten cards (rate a few Again), and hold page down again to send the
answers. Stop the server with Ctrl+C, and count what arrived. It should be one for every rating you pressed:

```sh
venv/bin/python -W ignore -c 'import anki.collection as c; col = c.Collection("db/collection.anki2"); print(col.db.scalar("select count() from revlog"), "reviews"); col.close()'
```

## 8. Move to your real collection

Only when step 7 worked.

1. **Send what the handheld still has to the test server:** with it running, hold page down, until the home screen no
   longer says that there are answers to send. Then stop it. The real server rejects answers for test cards, and the
   handheld then deletes them. Don't rate anything more until the handheld has your own cards.
2. Go back to the project's own folder (`cd ../anki-reviewer`, or whatever yours is called), and set it up there with the
   same three install commands as in step 7.
3. **Quit Anki, and copy your collection somewhere safe before anything else.** In Anki, File > Export, "Anki collection
   package", with media. If `db` in this folder already holds a collection, copy that too:
   `cp -Rp db ~/anki-collection-backup`.
4. **If you use FSRS**, read [this](ankiweb.md#if-you-use-fsrs) first: sync on the day you review.
5. Follow [ankiweb.md](ankiweb.md#turning-it-on), every step in order. It turns on syncing with AnkiWeb, or downloads
   your collection from it, starts this server, has you put **this server's** access key in `config.txt` and download
   your own cards, and then check one review on your phone. Syncing with the real AnkiWeb has never been tried.

## If something's wrong

Also see [firmware/README.md](../firmware/README.md#if-somethings-wrong), [the case's
list](../cad/README.md#what-can-go-wrong) and [ankiweb.md](ankiweb.md#if-something-is-wrong).

| What you see | What to check |
| --- | --- |
| The screen stays black | Page down was held while it turned on (it's the boot pin): let go and press power. Or the battery is flat |
| Nothing happens on battery, but it works on USB | Polarity or pitch (step 5), or the battery is flat |
| A button does nothing | Its joint, and that you used two diagonally opposite legs. Beep it from the ribbon's wire |
| Two buttons act as one | A solder bridge on the perfboard or between ribbon wires |
| It wakes, flips or rates by itself | A front button's 10k resistor is missing or loose |
| "Can't sync" | Is the server running, and the Mac awake? Has the Mac's address changed? The firewall, the port and the key (step 7). Guest networks often block devices from each other |
| Cards are missing on the handheld | A card the server can't render is left out, and **only the server's output says so** ("Left card ... out of the bundle") |
| "Charge me" although it's on USB | The power chip may not answer: see the self-test's "Power chip" line |
| The back doesn't close | A wire on a post or rim, or something over the battery. Don't force it |
| Weak Wi-Fi with the case closed | The side switches sit by the antenna: shorten their wires and move them away from that edge |

## Checks still open

Things only real hardware can answer. The full list, with why each is unsure and how to check it, is under
[Unconfirmed in the design doc](design.md#unconfirmed). Note what you find.

| Check | How |
| --- | --- |
| Charging current | [Above](#how-fast-the-board-charges) |
| Sleep drain | Note the battery's voltage in the self-test, use it normally for a few days, and compare. A sleeping device that empties a full battery within a day is wrong |
| Turning off after an hour | Unplugged from USB: after 10 idle minutes a colored button should wake it; after 65 it shouldn't, and the power button should start it with every answer still there. If a colored button still wakes it, try after 75 |
| Small text on your real image occlusion cards | After step 8, review some, and see whether the labels can be read. Page down scrolls long cards |
| Wi-Fi with the case closed | Sync where you'll use it |
| Least free memory | After a sync with a full day's cards, read the [serial log](../firmware/README.md#the-serial-log) and note "Least memory free" |
| A large collection | After step 8, note how long the first sync takes, and the first download to the handheld, and that both finish |
| A long first sync of pictures and sounds | Let `sync` or `first-download` run to the end: it exits with an error if media is missing. Cards drawn before their pictures arrive show without them |
| A card from the image occlusion add-on | Only a copy made by hand has been tried. Look at some on the handheld: the front must hide the answer, and the text must be readable |
| FSRS, if you use it | [Sync the day you review, and compare one card](ankiweb.md#if-you-use-fsrs): a late upload gets too long an interval |
| The real AnkiWeb | Step 8 |
