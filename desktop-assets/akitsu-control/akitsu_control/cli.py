from __future__ import annotations

import argparse
import json

from .protocol import AkitsuDevice, DeviceNotFoundError, discover_devices


def main() -> int:
    parser = argparse.ArgumentParser(description="Read Akitsu Medium 3950 settings")
    parser.add_argument("--pid", type=lambda value: int(value, 16))
    parser.add_argument("--profile", type=int, default=1)
    args = parser.parse_args()

    devices = discover_devices()
    if args.pid is not None:
        devices = [device for device in devices if device.pid == args.pid]
    if not devices:
        raise DeviceNotFoundError("No matching Akitsu configuration interface found")

    info = devices[0]
    device = AkitsuDevice(info)
    try:
        settings = device.read_settings(args.profile)
    finally:
        device.close()

    output = {
        "device": {
            "label": info.label,
            "path": str(info.path),
            "pid": f"{info.pid:04x}",
            "serial": info.serial,
        },
        "settings": settings.to_dict(),
    }
    print(json.dumps(output, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
