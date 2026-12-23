"""Build settings for the tests and the simulator that platformio.ini has no words for."""

import os
import sys

Import("env")  # noqa: F821, PlatformIO provides it
env = env  # noqa: F821

# Apple's compiler picks the newest SDK it finds, which can be one that its own linker can't read. The SDK with no
# version in its name is the one that belongs to it. Apple's python3, which may be running scripts/check.py, also puts
# the newest one in SDKROOT. One from anywhere else is somebody's choice, and is kept.
SDKS = "/Library/Developer/CommandLineTools/SDKs/"
if sys.platform == "darwin" and os.environ.get("SDKROOT", SDKS).startswith(SDKS) and os.path.isdir(SDKS + "MacOSX.sdk"):
    env["ENV"]["SDKROOT"] = SDKS + "MacOSX.sdk"

# The ESP32 build has neither. As plain build flags they would reach the C files too.
if env["PIOENV"] == "sim":
    env.Append(CXXFLAGS=["-fno-exceptions", "-fno-rtti"])
