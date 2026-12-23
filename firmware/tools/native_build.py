"""Build settings for the tests and the simulator that platformio.ini has no words for."""

import os
import sys

Import("env")  # noqa: F821, PlatformIO provides it
env = env  # noqa: F821

# Apple's compiler picks the newest SDK it finds, which can be one that its own linker can't read. The SDK with no
# version in its name is the one that belongs to it.
SDK = "/Library/Developer/CommandLineTools/SDKs/MacOSX.sdk"
if sys.platform == "darwin" and "SDKROOT" not in os.environ and os.path.isdir(SDK):
    env["ENV"]["SDKROOT"] = SDK

# The ESP32 build has neither. As plain build flags they would reach the C files too.
if env["PIOENV"] == "sim":
    env.Append(CXXFLAGS=["-fno-exceptions", "-fno-rtti"])
