"""Apply the RAM lighting and read both controllers back independently."""
import json
import re
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

openrgb, detector_config = sys.argv[1:]
addresses = {"0x71", "0x73"}
bus = Path("/dev/doombox-ram-i2c").resolve(strict=True).name
location_pattern = re.compile(r"SMBus I801 adapter at 0000:80:1f\.4.*?/dev/" + re.escape(bus) + r"\).*?address (0x[0-9a-f]+)", re.I)

with tempfile.TemporaryDirectory(dir=Path.cwd()) as tmp:
    config = Path(tmp)
    shutil.copyfile(detector_config, config / "OpenRGB.json")
    cli = [openrgb, "--config", tmp, "--noautoconnect", "--loglevel", "error"]

    def read_controllers():
        profile = config / "profiles" / "readback.json"
        profile.unlink(missing_ok=True)
        subprocess.run([*cli, "--save-profile", "readback"], check=True)
        items = json.loads(profile.read_text()).get("controllers") or []
        found = {}
        for item in items:
            match = location_pattern.search(item.get("location", ""))
            if item.get("name") != "ENE DRAM" or not match or match[1] not in addresses or match[1] in found:
                raise RuntimeError("Unexpected controller in the RAM-only detection profile")
            found[match[1]] = item
        return found

    for attempt in range(6):
        detected = read_controllers()
        if detected.keys() == addresses:
            break
        if attempt == 5:
            raise RuntimeError(f"Expected both G.Skill controllers; found {sorted(detected)}")
        time.sleep(2)

    subprocess.run([*cli, "--device", "ENE DRAM", "--mode", "Static", "--color", "00FF00"], check=True)
    time.sleep(1)
    actual = read_controllers()
    if actual.keys() != addresses:
        raise RuntimeError("Lost a RAM controller during verification")
    for address, item in sorted(actual.items()):
        mode = item["modes"][item["active_mode"]]["name"]
        colors = item["colors"]
        if mode != "Static" or colors != [0x00FF00] * 8:
            raise RuntimeError(f"{address}: read back mode {mode!r} and LED colors {colors!r}")
        print(f"{address}: verified Static #00FF00 on all {len(colors)} LEDs")
