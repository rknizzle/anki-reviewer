# Shopping list

Every link was opened and every price seen on **2026-12-23**, in US dollars, before shipping and tax. Prices and stock
change.

**Already have:** the LilyGO T4 V1.3 (`board`).

**Don't order everything at once.** Buy the first table, look at your board ([step 1 of the build
guide](build-guide.md#1-look-at-the-board)) and run the self-test, then buy the second. What the board turns out to have
decides the battery's plug, whether the ribbon fits, and whether the case (and so the screws) stays as it is.

The first column is the part's name in [`cad/params.py`](../cad/params.py), where its size is.

## Buy now

| Part | What to buy | Qty | Price | If you can't get it |
| --- | --- | --- | --- | --- |
| `switch` | [Tactile switch 6 mm, pack of 20](https://www.pishop.us/product/tactile-button-switch-6mm-20-pack/) (6 x 6 x 5 mm) | 1 pack (6 used) | $2.55 | [SparkFun COM-00097](https://www.sparkfun.com/mini-pushbutton-switch.html), $0.50 each. Measure it: it must be 5 mm from the board to the top of the stem |
| `resistor` | [10k 1/4 W resistors, pack of 25](https://www.adafruit.com/product/2784) | 1 pack (4 used) | $0.75 | [SparkFun resistor kit](https://www.sparkfun.com/resistor-kit-1-4w-500-total.html), $9.95 |
| `perfboard` | [SparkFun snappable protoboard](https://www.sparkfun.com/sparkfun-snappable-protoboard.html), big enough for both pieces | 1 | $13.50 | Any 2.54 mm grid perfboard, 1.6 mm thick, that 65 x 20 mm and 25.4 x 10 mm can be cut from |
| (wire) | [Thin stranded wire, 30 AWG silicone, 50 ft](https://www.adafruit.com/product/3164) | 1 | $4.95 | [The same in white](https://www.adafruit.com/product/3169), $4.95. Or the wires you cut off the ribbon |
| `sd_card` | [SanDisk 32 GB microSD](https://www.pishop.us/product/microsd-card-32-gb-class-10-blank/) | 1 | $13.95 | Any microSD card of 32 GB or less that you have. It must be FAT32 |
| (USB cable) | [USB A to Micro-B, 3 ft](https://www.adafruit.com/product/592) | 1 | $2.95 | Any micro USB cable that carries data, not only power |
| `pla` | [Polymaker PolyLite PLA, white, 1.75 mm, 1 kg](https://shop.polymaker.com/products/polylite-pla) (about 80 g used) | 1 | $19.99 | [3D-Fuel Standard PLA+](https://www.3dfuel.com/search?q=PLA+sample) in white, $22.95, or any white 1.75 mm PLA |
| `pla` | 50 g sample coils from Atomic Filament: [red](https://atomicfilament.com/products/sample-coil-pla-perfect-red), [gray](https://atomicfilament.com/products/sample-coil-pla-gray-1), [green](https://atomicfilament.com/products/sample-coil-pla-reprap-green), [light blue](https://atomicfilament.com/products/sample-coil-pla-baby-blue) (4 left) | 1 of each | $13.56 | [Atomic's other 50 g coils](https://atomicfilament.com/search?q=sample), or any red, gray, green and light blue 1.75 mm PLA. Gray stands in for blue-gray |

**Subtotal: $72.20**

## Buy after measuring

| Part | What to buy | Qty | Price | If you can't get it |
| --- | --- | --- | --- | --- |
| `battery` | [YDL 503450, 1000 mAh, with protection board](https://ydlbattery.com/products/3-7v-1000mah-503450-lithium-polymer-ion-battery). **Choose the plug's pitch you measured** (standard is 2.0 mm; "Molex 1.25-2P" for 1.25). 4 is the smallest order | 4 (1 used) | $17.08 ($4.27 each) | [eElectronicParts 503450 with protection](https://www.eelectronicparts.com/products/1000mah-3-7v-lipo-rechargeable-battery-503450-polymer-lithium-li-po-usa), $6.99, sold out on the day. Or read [the smaller cell](#the-smaller-cell) first |
| `ribbon` | [GPIO ribbon cable, 2x10 IDC, 12 in](https://www.adafruit.com/product/5294). Cut one plug off | 1 | $1.95 | Any 20-pin (2 x 10) 2.54 mm IDC ribbon cable with a socket no bigger than 30.2 x 6.1 x 10 mm |
| `screw_m2x8` | [M2 x 8 pan head self-tapping screws, 50](https://www.harfington.com/products/p-1038609) (head 3.5 x 1 mm) | 1 pack (4 used) | $7.21 | [The same length, another pack](https://www.harfington.com/products/p-1798620), $5.59, ships later. Check its head is at most 3.8 x 1.6 mm |
| `screw_m2x5` | [M2 x 5 pan head self-tapping screws, 50](https://www.harfington.com/products/p-1799480). The page gives no head size: it must be at most 3.8 x 1.6 mm | 1 pack (10 used) | $6.12 | [Another M2 x 5 pack](https://www.harfington.com/products/p-1046683), $6.64 |
| `foam_tape` | [Acrylic foam tape, 0.4 mm thick, 20 mm wide, 3 rolls](https://www.harfington.com/products/p-2102723). Cut a strip 5 to 10 mm wide | 1 pack | $9.56 | Any double-sided foam tape about 0.5 mm thick |

**Subtotal: $41.92. Parts in all: $114.12**, plus shipping. The screw, tape and battery shops ship from outside the US or
may, so allow extra time and shipping. Harfington's page offers free shipping from $30.

### The smaller cell

**No US shop was found with a protected 503450 cell in stock.** [Adafruit's 500 mAh
cell](https://www.adafruit.com/product/1578) ($7.95, 29 x 36 x 4.75 mm, protected, 2.0 mm plug) is in stock in the US and
fits the case, but it holds half as much, and the board's charger can push far more current than it's made for: Adafruit
says to charge it at 500 mA or less. Read [the charge current](build-guide.md#how-fast-the-board-charges) before choosing it.
If you use it, give its size to `battery` in `cad/params.py`.

## Tools

Not counted above. Skip what you have.

| Tool | What to buy | Price |
| --- | --- | --- |
| Multimeter with a continuity beep (needed) | [SparkFun digital multimeter](https://www.sparkfun.com/digital-multimeter-basic.html) | $21.50 |
| Soldering iron, adjustable | [SparkFun 60 W](https://www.sparkfun.com/soldering-iron-60w-adjustable-temperature.html). Cheaper: [30 W](https://www.sparkfun.com/soldering-iron-30w-us-110v.html), $11.50 | $25.95 |
| Solder | [Leaded, 100 g](https://www.sparkfun.com/solder-leaded-100-gram-spool.html), or [lead free](https://www.sparkfun.com/solder-lead-free-100-gram-spool.html) at the same price | $24.95 |
| Flush cutters | [Adafruit CHP170](https://www.adafruit.com/product/152) | $7.25 |
| Wire stripper to 30 AWG | [Adafruit multi-size stripper](https://www.adafruit.com/product/147) | $6.95 |
| Digital calipers | [SparkFun 6 in](https://www.sparkfun.com/6-digital-calipers.html). Backordered on the day: any digital caliper does | $19.95 |
| 2.2 mm drill bit (and something to turn it) | [Harfington 2.2 mm, 6 pieces](https://www.harfington.com/products/p-1226107?variant=44902719783161) | $8.66 |
| Small Phillips screwdriver | [Adafruit precision set](https://www.adafruit.com/product/424) | $7.95 |
| Heat shrink, to cover cut wires | [Adafruit heat shrink pack](https://www.adafruit.com/product/344) | $4.95 |
| USB current meter, for [the charge current](build-guide.md#how-fast-the-board-charges) | [Adafruit USB voltage and current meter](https://www.adafruit.com/product/2690) | $19.95 |

**Tools, if you need all of them: $148.06.** A 3D printer is needed too: the case is sized for a Prusa Mini.
