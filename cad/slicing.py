"""Slices the STLs with PrusaSlicer's own profiles for the Prusa Mini, never with the user's settings."""

import re
import subprocess
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

APP = Path("/Applications/PrusaSlicer.app/Contents")
PRINTER = "Original Prusa MINI & MINI+"
MATERIAL = "Generic PLA"
QUALITY = "0.20mm QUALITY @MINI"
BRIMS = {"plunger": 3}  # mm. It's tall for its foot


def installed():
    return (APP / "MacOS/PrusaSlicer").exists()


def slice_one(stl):
    """Minutes, grams, and anything the slicer warned about."""
    with tempfile.TemporaryDirectory() as folder:
        # A new settings folder each time, with only the built-in profiles
        profiles = Path(folder) / "vendor"
        profiles.mkdir()
        (profiles / "PrusaResearch.ini").write_bytes((APP / "Resources/profiles/PrusaResearch.ini").read_bytes())
        (Path(folder) / "PrusaSlicer.ini").write_text("[vendor:PrusaResearch]\nmodel:MINI = 0.4\n")
        return _slice(stl, folder)


def _slice(stl, folder):
    gcode = Path(folder) / f"{Path(stl).stem}.gcode"
    command = [
        APP / "MacOS/PrusaSlicer", "--datadir", folder, "--printer-profile", PRINTER, "--print-profile", QUALITY,
        "--material-profile", MATERIAL, "--no-binary-gcode", "--brim-width", BRIMS.get(Path(stl).stem, 0),
        "-g", "-o", gcode, stl,
    ]  # fmt: skip
    done = subprocess.run([str(word) for word in command], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, timeout=300)
    if done.returncode or not gcode.exists():
        raise RuntimeError(f"PrusaSlicer failed on {stl}:\n{done.stdout}")
    text = gcode.read_text()

    def setting(name):
        return re.search(rf"^; {re.escape(name)} = (.*)$", text, re.M).group(1)

    assert setting("printer_settings_id").strip('"') == PRINTER and setting("support_material") == "0"
    assert ";TYPE:Support material" not in text
    units = {"d": 1440, "h": 60, "m": 1, "s": 1 / 60}
    time = setting("estimated printing time (normal mode)")
    minutes = sum(int(number) * units[unit] for number, unit in re.findall(r"(\d+)([dhms])", time))
    warnings = done.stdout.partition("print warning: ")[2].partition(" => ")[0]
    return minutes, float(setting("filament used [g]")), warnings


def slice_all(stls):
    """Name -> (minutes, grams, warnings)."""
    with ThreadPoolExecutor(4) as pool:
        return dict(zip((Path(stl).stem for stl in stls), pool.map(slice_one, stls)))
