# Anki handheld

A pocket Anki reviewer: a LilyGO T4 V1.3 (ESP32, 320 x 240 screen) in a 3D printed case, with a colored button for
Again, Hard, Good and Easy. A server on your computer, next to your Anki collection, turns today's due cards into
pictures. The handheld downloads them, you review anywhere without a network, and it sends your answers back.

![A drawing of the finished handheld, made from the case's 3D model](cad/out/handheld.png)

**It hasn't been built yet.** The server, the device's logic (in a simulator on the Mac), the firmware and the case are
written and tested against each other, but nothing has run on a real board, nothing has been printed, and it has never
synced with the real AnkiWeb. The picture is a model, not a photo.

## Where to start

1. [Shopping list](docs/shopping-list.md): what to buy, and what to wait with.
2. [Build guide](docs/build-guide.md): from the bare board to reviewing your own cards, in order. **Read the warnings
   before you touch a battery or your collection.**

## More

| | |
| --- | --- |
| [Wiring drawing](docs/wiring.svg) | The six buttons and the board's header |
| [The case](cad/README.md) | Measuring, printing and assembling |
| [The firmware](firmware/README.md) | Flashing, the self-test and what to change |
| [AnkiWeb](docs/ankiweb.md) | Syncing with your phone and desktop |
| [Design](docs/design.md) | How it all works, and why |
| [AGENTS.md](AGENTS.md) | For working on the code: the check, the tests and the simulator |
