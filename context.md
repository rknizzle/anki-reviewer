> **This is about the old version**, the Raspberry Pi "Anki Zero", now in `raspberry_pi_v1_archive/`. It's kept for its
> notes. The handheld in this project is described in [README.md](README.md) and [docs/design.md](docs/design.md).

Anki Zero Project Summary & Handover

Project Overview

The "Anki Zero" is a custom, portable, standalone hardware device dedicated entirely to reviewing Anki flashcards. It runs a headless Raspberry Pi OS environment, rendering a custom Python/Flask web app directly to the screen via a lightweight browser (Cog), and uses physical hardware buttons mapped to keyboard inputs for navigation and card rating.

1. Current Hardware Architecture (V1 Prototype)

The V1 prototype focuses on simplicity and "plug-and-play" components to validate the software and ergonomics before designing a custom circuit board.

Core Components

Brain: Raspberry Pi Zero 2 W.

Power Supply: Adafruit PowerBoost 1000C + LiPo Battery.

Display: Waveshare 2.8" (or 3.2") HDMI IPS LCD.

Inputs: 8x Tactile Push Buttons.

Power Switch: SPDT Slide Switch.

Wiring Architecture

Power Distribution:

Battery connects to the BATT port on the PowerBoost.

Slide Switch connects to EN and GND on the PowerBoost for hard power control.

PowerBoost 5V and GND output pins are wired directly to the Raspberry Pi (Physical Pin 4 for 5V, Pin 6 for GND).

Screen Power: Wires run from the PowerBoost 5V/GND directly to the 5V/GND solder pads on the back of the Waveshare screen (bypassing bulky USB power cables).

Video: Connected via the included flat "U-Turn" HDMI adapter (Pi Mini-HDMI to Screen Standard-HDMI).

Buttons: Daisy-chained common ground connected to Pi Physical Pin 39 (GND). Individual data legs connected to specific GPIO pins.

GPIO Button Mapping

Back / Home: ESC (GPIO 26)

Scroll Up: ArrowUp (GPIO 19)

Scroll Down: ArrowDown (GPIO 13)

Show / Select: Enter (GPIO 6)

Rate: Again (1): Q (GPIO 5)

Rate: Hard (2): W (GPIO 25)

Rate: Good (3): E (GPIO 24)

Rate: Easy (4): R (GPIO 23)

2. Software Architecture

The software is split into a Python backend that interacts directly with the local Anki database (collection.anki2), and a lightweight HTML/JS frontend that communicates with the backend via WebSockets.

OS & Environment

OS: Raspberry Pi OS Lite (Bookworm). Headless (no desktop environment).

Display Server: DRM (Direct Rendering Manager) via the cog web browser (cog --platform=drm http://localhost:3344).

The Python Stack

Flask & Flask-SocketIO: Serves the frontend UI and handles real-time bidirectional communication (button presses -> python backend -> UI updates).

Anki Library: The official anki python package is used to open, read, modify, and sync the database locally.

Input Mapping (gpiozero, uinput): A background script (input_mapper.py) listens to physical GPIO pins and emits virtual keyboard keystrokes to the OS.

Key Files in the Codebase

app.py: The main Flask server and SocketIO event router.

config.py: Filepath configurations and directory initialization.

anki_manager.py: Wrapper class (AnkiManager) for the anki.collection API. Handles getting decks, fetching cards, rating cards, and extracting HTML/CSS.

sync_manager.py: Handles AnkiWeb authentication and local/remote synchronization logic.

wifi_manager.py: A utility class using nmcli to scan for and connect to Wi-Fi networks from within Python.

input_mapper.py: The daemon that translates physical GPIO button presses into keyboard events (Q, W, E, R, etc.).

templates/index.html: The single-page frontend. Uses vanilla JS and SocketIO to render card HTML/CSS dynamically and switch between the Deck List and Reviewer screens.

3. Future Roadmap: V2 Custom PCB Architecture

Once V1 is software-complete and ergonomic testing is finished, the project will migrate to a custom PCB (Carrier Board) designed in KiCad.

Goals of V2

Eliminate messy wiring.

Reduce thickness by using a raw LCD panel without HDMI adapters.

Integrate power management into a single motherboard.

V2 PCB Specifications

Power Management: Implement the IP5306 chip (charging, boost, and battery protection in one IC).

Display: Migrate to a 2.4" or 2.8" DPI (RGB TTL) Raw LCD panel utilizing a 40-pin FPC surface-mount connector.

I/O Expansion: Because the DPI screen consumes almost all GPIO pins on the Pi Zero, the physical buttons will be routed through an MCP23017 I2C Port Expander. The Pi will read inputs via I2C (SDA/SCL) instead of direct GPIO.

Connections: Include a USB-C port (Power Only) for charging and a 2x20 header to mount the Raspberry Pi Zero 2 W directly to the carrier board.

Assembly: Board to be manufactured and assembled (PCBA) by JLCPCB/PCBWay.
