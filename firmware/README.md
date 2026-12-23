# The handheld's firmware

What the device does is in [docs/design.md](../docs/design.md), and [AGENTS.md](../AGENTS.md) has the simulator and the
tests. This page is about the real thing, the LilyGO T4 V1.3.

**None of this has been tried on a real board yet.** If something here turns out to be wrong, the likely ones are under
[If something's wrong](#if-somethings-wrong).

## Flash it

You need [PlatformIO](https://platformio.org/install/cli) and a micro USB cable that carries data, not just power. From
this folder:

```sh
pio run -e t4 -t upload
```

The first time, this downloads the compiler. It finds the board by itself. If it can't, `pio device list` shows what's
plugged in, and `--upload-port <port>` picks one.

If it finds the board but can't connect:

1. Take the SD card out. It shares a pin (GPIO 2) that has to be low for flashing.
2. Hold the board's boot button, or page down, which is the same thing. Press the power button once, let go of the boot
   button, and run the command again.

## Set it up

Copy [config.example.txt](config.example.txt) to a FAT32 microSD card as `config.txt`, and fill in the four values. Then
hold page down to sync.

`server_url` can have the computer's name, such as `http://my-mac.local:3345`, or its IP address, which is one thing
less that can go wrong.

## The self-test

**Hold page up while turning the device on.** Keep it held until the page shows.

Before anything is soldered, page up is the board's own button on GPIO 39, one of the three in a row. If you don't know
which, try each of them. With the board on USB and no battery:

1. Hold that button.
2. Plug in the USB cable, or press the power button if it's already plugged in, which starts it again.
3. Let go when the page shows.

It needs no SD card, no `config.txt`, no battery and no other buttons. What isn't there is shown in red, and the rest
still works.

| On the page | What it means |
| --- | --- |
| The six button names | A line above a name while that button is down, and a line below it once it has been. **Before they're soldered, Good and Easy can light up by themselves, and so can Again and Hard:** nothing is connected to their pins |
| Battery | Its voltage, measured every second. Under 2.5 V there's no battery. On USB without one, the charger may show some other voltage |
| Power chip | Whether the IP5306 answers. If it doesn't, see [below](#if-somethings-wrong) |
| SD card | It wrote a small file, read it back and deleted it. Nothing else on the card is touched |
| Wi-Fi, Server | It joined the network in `config.txt`, and the server took the access key |

- **Page down** tests again, for example after putting an SD card in.
- **Page up** fills the screen with red, green, blue, white and black in turn, with the name of the color in the middle.
  Then it goes back to the results.

To leave it, press the power button. After ten minutes without page up or page down, it leaves by itself.

Don't judge the normal app before the front buttons and their resistors are soldered: the loose pins press buttons
by themselves, and keep it from sleeping.

## The serial log

```sh
pio device monitor -e t4
```

It says why the device started, what the SD card and the power chip answered, every request, and how much memory was
left after a sync. It never has the Wi-Fi's name or password, or the access key.

## Sleeping and turning off

Without a press, the screen dims after 1 minute, and the device sleeps after 3. A colored button wakes it on the same
card, and that press does nothing else. After an hour asleep it lets the power chip turn everything off, and then only the
power button turns it on. That's never while an answer isn't saved, or during a sync.

**Page down is also the chip's boot pin (GPIO 0).** If it's held while the device turns on or restarts, the device waits
to be flashed instead: the screen stays black. Let go and press the power button again. Nothing is lost. The chip looks at
two more pins at that moment, 12 (the screen) and 2 (the SD card), but no button is wired to them.

## If something's wrong

The screen's settings are at the end of [src/pins.h](src/pins.h). Change one, and flash again.

| What you see | What to do |
| --- | --- |
| The picture is upside down, with USB on the top edge | `kUpsideDown = true` |
| The self-test's "Red" is blue and its "Blue" is red | `kSwapRedAndBlue = true` |
| "White" is black and "Black" is white | `kNegative = true` |
| The screen stays black | Is page down held or stuck? Look at the serial log: if it says `Anki handheld`, the chip runs, and it's the screen |
| Specks or shifted pictures | Lower `kSpeed` in `src/t4_display.cpp` from `40000000` to `20000000` |
| "Power chip: doesn't answer" | Some IP5306 chips can't be talked to. The rest works, but the device probably turns fully off soon after it falls asleep, and then only the power button turns it on. No answers are lost |
| SD card "can't be read or written" | Format it as FAT32. Cards over 32 GB usually come as exFAT |
| "Can't join the Wi-Fi" | It has to be a 2.4 GHz network. The log's `status` is 1 if there's no network with that name |
| It wakes by itself | A front button's resistor to GND is missing or loose |
