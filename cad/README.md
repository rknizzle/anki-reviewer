# The case

The 3D printed case of the Anki handheld: 82 x 108 x 23 mm, in PLA, for a Prusa Mini. Ten printed parts, all lying flat, no
supports.

![The finished case](out/handheld.png)

**Nobody has printed it yet, and nobody has measured the board.** The board's sizes come from drawings and photos. So measure
first, then print the small fit test, and only then the big parts.

| File | What it is |
| --- | --- |
| [`params.py`](params.py) | Every size, and `BOUGHT`, the list of what to buy |
| [`out/`](out/) | What you print, pictures, the assembly as a STEP file, and [print times](out/print-times.md) |
| `parts.py`, `bought.py` | The printed parts, and models of the bought ones |
| `fit_test.py`, `assembly.py` | The fit test's pieces, and the order of assembly |
| `build.py`, `pictures.py`, `slicing.py`, `shapes.py`, `meshes.py` | How `out/` is made |

After changing a size, from the project's root:

```sh
uv sync --project cad --locked                              # once
cad/.venv/bin/python -m cad.build                           # makes out/ again, about 10 s
cd cad && .venv/bin/python -m pytest -q -n 4                # does everything still fit?
.venv/bin/python -m pytest -q -m slicing                    # and slice?
```

## 1. Measure

Do this with calipers, with USB and the battery unplugged. Hold the board with the screen toward you and USB on top. Positions
marked "from the middle" are from the middle of the board's four holes: right and up are plus, left and down are minus. If a
number is off by more than 0.3 mm, change it in `params.py` and build again.

`outline`, `antenna_margin` and `board_margin` are under `PANELS` in `params.py`, on the line of your screen.

**Before you buy anything**

| Name | We think | Measure |
| --- | --- | --- |
| `panel` | `"2.4"` | The part of the screen that lights up. 49 x 37 mm is `"2.4"`, 45 x 34 mm is `"2.2"` |
| `outline` | 60.26 x 42.72 x 2.55; `"2.2"`: 55.3 x 40.1 x 2.5 | The screen's whole panel, not the board: along the board's length, across it, and its own thickness |
| `antenna_margin` | 3.0; `"2.2"`: 3.7 | Along the board, from the edge of the lit picture to the panel's edge, at the antenna end. With the self-test on, stick a bit of tape on the glass up to where the picture ends, unplug, then measure |
| `board_margin` | 0.0; `"2.2"`: 5.0 | Along the board, from that edge of the panel to the board's own edge at the antenna end. Plus if the board sticks out past the panel, minus if the panel sticks out past the board |
| `header_base`, `plug_size` | 2.54; 30.2 x 6.1 x 10 | Is a 2 x 10 pin header fitted, pointing away from the screen? If it has no pins, or they point the other way, stop: the case has to change. The plug's height counts without its clip |
| `socket_height` | 6 | The battery socket with its plug in, from the board. Also measure between its two pins, before you buy a battery: sources disagree on whether it's 1.25 or 2.0 mm. The case has room for either |
| `battery` | 50 x 34 x 5 | The battery. At most 52 x 35 x 5: a longer or thicker one needs its real size here |
| `switch_height` | 5 | From the perfboard to the top of the switch's stem. **The caps rattle or jam if this is wrong** |

**Where things are on the board**

| Name | We think | Measure |
| --- | --- | --- |
| `board_length`, `board_width`, `board_thickness` | 65.9, 40.8, 1.6 | The green board alone. The screen sticks out past it, to about 43 mm |
| `holes_long`, `holes_short`, `hole_diameter` | 61.1, 36.1, 2.0 | From the middle of one hole to the middle of the next |
| `screen_height` | 3.5 | From the front of the board to the glass |
| `usb_x`, `usb_out`, `usb_height` | 6.9, 1.3, 2.8 | The USB socket's middle, from the middle; how far it sticks out over the edge; its height |
| `power_x`, `power_out`, `power_deep` | 25.0, 0.6, 1.75 | The power button, marked RST: its middle, from the middle; how far its tip sticks out over the edge; from the back of the board to the tip's middle |
| `boot_x` | -1.2 | The other button on that edge. The case covers it, so it only has to be clear of the plunger |
| `sd_y`, `sd_out`, `sd_height` | 4.4, 0.4, 1.9 | The SD slot's middle, up from the middle; how far it sticks out; its height |
| `header_x`, `header_y` | 9.0, -15.6 | The middle of the 20 pins, from the middle |

**Other bought parts**

| Name | We think | Measure |
| --- | --- | --- |
| `perfboard_thickness` | 1.6 | The perfboard |
| `screw_head` | 3.8 x 1.6 | A screw's head: across, and its height |

The power button may be up to about 2 mm to either side and the plunger still meets it, but if it's more than 1 mm further right,
run the tests: a post on the back shell is close to it.

### If the screen is the 2.2" one

Set `panel` to `"2.2"` and build. The window gets smaller, the buttons move up about 3 mm with it, and the window sits 2.5 mm left
of the middle. That's because the 2.2" screen isn't in the same place on the board, and centering it would take a body 88 mm wide.
Everything else stays, and the tests cover it.

## 2. Print the fit test

`fit-test.stl` and `plunger.stl`, about an hour. The pieces are cut out of the real parts, so what fits here fits in the case.

![The fit test](out/fit-test.png)

| Try this | It's right if | If not |
| --- | --- | --- |
| Lay the board in the **board frame**, screen down, and look at the front | The whole picture shows, with an even black edge | `panel`, `antenna_margin`, `board_margin` and `outline`; then `holes_long`, `board_length` and `holes_short` |
| Screw it down with two **M2 x 5** screws, on the SD card's side | Both screws go in without bending the board. It can slide 0.5 mm each way | `holes_short`, `holes_long` |
| | The board lies on its two posts, and the glass doesn't touch the frame | `screen_height` |
| Plug in the USB cable you'll use | It goes all the way in | `usb_x`, or `usb_opening` if its plastic end is bigger than 12 x 8 mm. Or use a thinner cable |
| Push the SD card in and take it out | It goes straight in, and a fingernail gets it out | `sd_y`, `sd_opening` |
| Put the **plunger** into its hole from the inside, before the board, and press it | The button clicks, and the plunger comes back | `power_x`, `power_deep`, `power_out`; `plunger_gap` if it's always pressed |
| Drop the **cap** into the **cap hole** from behind. Screw a piece of perfboard with one switch onto the two posts | It clicks when pressed anywhere, comes back, and doesn't rattle | `switch_height`; `cap_gap` if it sticks at the sides |
| Drive an M2 screw into each of the **pilot holes**. They're 1.5, 1.6, 1.7 and 1.8 mm, starting at the cut corner | It cuts its own thread and holds, without splitting the post | `screw_pilot`: the smallest one that turns easily |
| Close the **front corner** with the **back corner** and an M2 x 8 screw | No gap at the seam, and the head is below the surface | `lip_gap`, `screw_head` |

The perfboard's screw holes are grid holes, drilled out to 2.2 mm: 5 holes apart, and 3 holes to the side of the switch's middle.

## 3. Print the rest

PrusaSlicer's own profiles: **Original Prusa MINI**, **0.20mm QUALITY**, **Generic PLA**, no supports. The files already lie the
right way. Times and weights are in [`out/print-times.md`](out/print-times.md): about 6½ hours and 75 g, fit test included.

1. `fit-test.stl` and `plunger.stl`, in white. The plunger needs a 3 mm brim, because it's tall for its foot.
2. `front-cap.stl`, four times, one of each color: red (Again), blue-gray (Hard), green (Good), light blue (Easy). A 0.10 mm
   layer height makes the domes smoother.
3. `side-cap.stl`, twice, in white.
4. `carrier.stl`, in any color.
5. `front-shell.stl`, in white, then `back-shell.stl`.

In the back shell's four screw holes, a thin line of plastic may cross the hole. It's there so that the hole prints without
supports. The screw pushes through it.

## 4. Put it together

![Pulled apart](out/exploded.png)

Solder and test the buttons first. The front ones go on a 65 x 20 mm piece of perfboard, 15.24 mm (6 holes) apart. Its four screw
holes are 12 holes to either side of the middle, 5 holes apart, drilled out to 2.2 mm. The side ones go
on a 25.4 x 10 mm piece, also 15.24 mm apart, turned a quarter so that their legs stay clear of the ends. Cut every wire end to
2.3 mm or less, and to 1.8 mm or less on the side piece.

The steps are in the order that has room. The tests try it, step by step.

1. Lay the front shell on its face. Push the plunger into its hole from the inside, wide end last.
2. Put the two side caps into their holes from the inside. Tape over them on the outside, so they stay.
3. Slide the side buttons' perfboard down into its rails, switches toward the caps.
4. Drop the four front caps in: red, blue-gray, green, light blue, seen from the front. **From behind it's the other way
   round**: with USB on top, red is on the right.
5. Screw the front buttons' perfboard onto its four posts with M2 x 5 screws. Press every button now.
6. Stick foam tape on the case around the window, not over it. Hold the plunger pushed out, lay the board in, and screw it down with two
   **M2 x 5** screws on the SD card's side.
7. Press the ribbon's plug onto the header, the right way round, and fold the ribbon flat.
8. Screw the carrier down with four M2 x 5 screws. No wire may be under it.
9. Stick the battery into the carrier with foam tape, its wires at the end with the gap in the wall. Lead them out through the
   gap. **Check the plug's polarity first**, then plug it in.
10. Look at the picture below, and check that no wire lies on a post, on the rim or under the back shell's two long posts. The side
    buttons' wires pass close to one of those: tape them to their perfboard. Put the back on and close it with four **M2 x 8**
    screws, only until the seam shuts.

![Inside, from the back](out/inside.png)

### What can go wrong

- **An M2 x 8 screw where an M2 x 5 belongs comes out through the front, next to the screen.** The long ones are only for the back.
  Keep them in separate bags.
- **The ribbon has battery and 5 V wires in it.** The buttons need only 8 of its 20 wires. Cut the others off right at the plug and
  cover their ends, so that no two can touch.
- **The ribbon's plug also fits the wrong way round, or one row off.** That could put 5 V on a button's pin. Find which way it goes with the meter
  ([build guide, step 4](../docs/build-guide.md#4-solder-the-buttons)), and mark the plug and the board.
- **Nothing may press on the battery.** It has 1 mm to swell. If the back doesn't close by itself, don't force it with the screws:
  open it and look. Never put a screw or a cut wire end near the battery. A puffy or dented battery doesn't go in at all.
- **Don't tighten hard.** The screws cut their threads into plastic. Stop when the head touches.
- **Weak Wi-Fi?** The side switches sit next to the antenna, on the right. Keep their wires short and away from that edge.

## With the case closed

- The SD card comes out through the slot on the left side. If a fingernail doesn't reach it, use tweezers.
- Flashing doesn't need the case open. Take the SD card out and hold page down, which is on the same pin as the board's boot
  button. [firmware/README.md](../firmware/README.md#flash-it) has the steps.
- The board's own three buttons and its boot button are covered.
