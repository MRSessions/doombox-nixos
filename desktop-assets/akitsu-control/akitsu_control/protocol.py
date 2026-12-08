from __future__ import annotations

import fcntl
import os
import threading
import time
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Callable, Iterable


VID = 0x373E
WIRED_PID = 0x0066
RECEIVER_PID = 0x0067
SUPPORTED_PIDS = {WIRED_PID, RECEIVER_PID}

REPORT_LENGTH = 65
WEB_REPORT_LENGTH = 64
PROFILE_MIN = 1
PROFILE_MAX = 3

POLLING_HZ_TO_CODE = {
    125: 8,
    250: 4,
    500: 2,
    1000: 1,
    2000: 32,
    4000: 64,
    8000: 128,
}
POLLING_CODE_TO_HZ = {code: hz for hz, code in POLLING_HZ_TO_CODE.items()}


class AkitsuError(RuntimeError):
    pass


class DeviceNotFoundError(AkitsuError):
    pass


class DeviceAccessError(AkitsuError):
    pass


class ProtocolError(AkitsuError):
    pass


class VerificationError(AkitsuError):
    pass


@dataclass(frozen=True)
class DeviceInfo:
    path: Path
    pid: int
    product: str
    serial: str
    feature_interface: str
    readable: bool
    writable: bool

    @property
    def is_wired(self) -> bool:
        return self.pid == WIRED_PID

    @property
    def label(self) -> str:
        mode = "Wired mouse" if self.is_wired else "Receiver / dock"
        serial = f" · {self.serial}" if self.serial else ""
        return f"{mode}{serial}"


@dataclass
class MouseSettings:
    profile: int
    polling_hz: int
    debounce_ms: int
    sleep_minutes: int | None
    lod_mm: float
    motion_sync: bool
    ripple_control: bool
    angle_snap: bool
    tracking_20k: bool
    active_dpi_stage: int
    dpi_stages: list[int]
    firmware: str = ""
    receiver_firmware: str = ""

    def to_dict(self) -> dict[str, object]:
        return asdict(self)


def _hid_feature_ioctl(number: int, length: int) -> int:
    ioc_read_write = 3
    ioc_type_hid = ord("H")
    return (
        (ioc_read_write << 30)
        | (length << 16)
        | (ioc_type_hid << 8)
        | number
    )


HIDIOCSFEATURE = _hid_feature_ioctl(0x06, REPORT_LENGTH)
HIDIOCGFEATURE = _hid_feature_ioctl(0x07, REPORT_LENGTH)


def _read_text(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8").strip()
    except OSError:
        return ""


def _usb_parent(device_path: Path) -> Path | None:
    for parent in [device_path, *device_path.parents]:
        if (parent / "idVendor").is_file() and (parent / "idProduct").is_file():
            return parent
    return None


def discover_devices() -> list[DeviceInfo]:
    devices: list[DeviceInfo] = []
    hidraw_root = Path("/sys/class/hidraw")
    if not hidraw_root.is_dir():
        return devices

    for sysfs_node in sorted(hidraw_root.glob("hidraw*")):
        try:
            device_path = (sysfs_node / "device").resolve(strict=True)
        except OSError:
            continue

        usb_parent = _usb_parent(device_path)
        if usb_parent is None:
            continue

        try:
            vendor = int(_read_text(usb_parent / "idVendor"), 16)
            pid = int(_read_text(usb_parent / "idProduct"), 16)
        except ValueError:
            continue
        if vendor != VID or pid not in SUPPORTED_PIDS:
            continue

        interface = next(
            (part for part in device_path.parts if ":1." in part),
            "",
        )
        if not interface.endswith(":1.2"):
            continue

        dev_path = Path("/dev") / sysfs_node.name
        devices.append(
            DeviceInfo(
                path=dev_path,
                pid=pid,
                product=_read_text(usb_parent / "product") or "Akitsu Medium 3950",
                serial=_read_text(usb_parent / "serial"),
                feature_interface=interface,
                readable=os.access(dev_path, os.R_OK),
                writable=os.access(dev_path, os.W_OK),
            )
        )

    return sorted(devices, key=lambda device: (not device.is_wired, str(device.path)))


class HidTransport:
    """Feature-report transport for the vendor configuration interface."""

    def __init__(self, path: str | Path):
        self.path = Path(path)
        self._device = None
        self._lock = threading.Lock()

    def __enter__(self) -> HidTransport:
        self.open()
        return self

    def __exit__(self, exc_type, exc, traceback) -> None:
        self.close()

    def open(self) -> None:
        if self._device is not None:
            return
        try:
            self._device = self.path.open("r+b", buffering=0)
        except PermissionError as exc:
            raise DeviceAccessError(
                f"No read/write access to {self.path}. Reload the Akitsu udev rule "
                "or reconnect the device."
            ) from exc
        except OSError as exc:
            raise DeviceAccessError(f"Could not open {self.path}: {exc}") from exc

    def close(self) -> None:
        if self._device is not None:
            self._device.close()
            self._device = None

    def exchange(
        self,
        web_report: bytes | bytearray,
        *,
        expected_command: int,
        initial_delay: float = 0.03,
    ) -> bytes:
        if len(web_report) != WEB_REPORT_LENGTH:
            raise ValueError(f"Expected a {WEB_REPORT_LENGTH}-byte WebHID report")
        if not 0 <= expected_command <= 0xFF:
            raise ValueError("Expected command must be one byte")

        self.open()
        assert self._device is not None
        request = bytearray(REPORT_LENGTH)
        request[1:] = web_report

        with self._lock:
            last_response = bytes(REPORT_LENGTH)
            for send_attempt in range(3):
                try:
                    fcntl.ioctl(
                        self._device.fileno(), HIDIOCSFEATURE, request, True
                    )
                except OSError as exc:
                    raise ProtocolError(f"Feature report write failed: {exc}") from exc

                time.sleep(initial_delay if send_attempt == 0 else 0.05)
                for _ in range(12):
                    response = bytearray(REPORT_LENGTH)
                    response[0] = 0
                    try:
                        fcntl.ioctl(
                            self._device.fileno(), HIDIOCGFEATURE, response, True
                        )
                    except OSError as exc:
                        raise ProtocolError(f"Feature report read failed: {exc}") from exc
                    last_response = bytes(response)
                    if response[1] in (0xA1, 0x02) and response[6] == expected_command:
                        return last_response
                    time.sleep(0.02)

            status = last_response[1]
            command = last_response[6]
            raise ProtocolError(
                "The device did not return the expected response "
                f"status=0x{status:02x} command=0x{command:02x} "
                f"expected=0x{expected_command:02x}. Close the Arbiter web app if it "
                "is polling the same device, then try again."
            )


class AkitsuDevice:
    """Guarded implementation of the Akitsu Medium 3950 settings protocol."""

    def __init__(
        self,
        info: DeviceInfo,
        transport: HidTransport | None = None,
        logger: Callable[[str], None] | None = None,
    ):
        self.info = info
        self.transport = transport or HidTransport(info.path)
        self.log = logger or (lambda _message: None)

    def close(self) -> None:
        self.transport.close()

    @staticmethod
    def _new_report() -> bytearray:
        return bytearray(WEB_REPORT_LENGTH)

    @staticmethod
    def _validate_profile(profile: int) -> None:
        if profile < PROFILE_MIN or profile > PROFILE_MAX:
            raise ValueError(f"Profile must be {PROFILE_MIN} through {PROFILE_MAX}")

    def _exchange(self, report: bytearray, command: int, delay: float = 0.03) -> bytes:
        return self.transport.exchange(
            report,
            expected_command=command,
            initial_delay=delay,
        )

    def firmware_version(self, target: int = 0) -> str:
        if target not in (0, 1, 2):
            raise ValueError("Firmware target must be 0, 1, or 2")
        report = self._new_report()
        report[2] = target
        report[3] = 0x10
        report[5] = 0x81
        response = self._exchange(report, 0x81, delay=0.1)
        return ".".join(str(value) for value in response[7:11])

    def active_profile(self) -> int:
        report = self._new_report()
        report[2] = 2
        report[3] = 1
        report[5] = 0x85
        return self._exchange(report, 0x85)[7]

    def polling_rate(self, profile: int) -> int:
        self._validate_profile(profile)
        report = self._new_report()
        report[2] = 2
        report[3] = 2
        report[4] = 1
        report[5] = 0x80
        report[6] = profile
        code = self._exchange(report, 0x80)[8]
        if code == 16:
            code = 1
        if code not in POLLING_CODE_TO_HZ:
            raise ProtocolError(f"Unknown polling-rate code 0x{code:02x}")
        return POLLING_CODE_TO_HZ[code]

    def debounce_time(self, profile: int) -> int:
        self._validate_profile(profile)
        report = self._new_report()
        report[2] = 2
        report[3] = 2
        report[5] = 0x88
        report[6] = profile
        return self._exchange(report, 0x88)[8]

    def sleep_time(self, profile: int) -> int | None:
        self._validate_profile(profile)
        report = self._new_report()
        report[2] = 2
        report[3] = 3
        report[5] = 0x87
        report[6] = profile
        response = self._exchange(report, 0x87)
        seconds = (response[8] << 8) | response[9]
        if seconds in (0, 0xFF00, 0xFFFF):
            return None
        return max(1, round(seconds / 60))

    def lod(self, profile: int) -> float:
        self._validate_profile(profile)
        report = self._new_report()
        report[2] = 2
        report[3] = 2
        report[4] = 1
        report[5] = 0x88
        report[6] = profile
        encoded = self._exchange(report, 0x88)[8]
        return (encoded - 128) / 10 if encoded >= 128 else float(encoded)

    def _get_toggle(self, profile: int, command: int) -> bool:
        self._validate_profile(profile)
        report = self._new_report()
        report[2] = 2
        report[3] = 2
        report[4] = 1
        report[5] = command
        report[6] = profile
        return self._exchange(report, command)[8] == 1

    def angle_snap(self, profile: int) -> bool:
        return self._get_toggle(profile, 0x84)

    def motion_sync(self, profile: int) -> bool:
        return self._get_toggle(profile, 0x89)

    def tracking_20k(self, profile: int) -> bool:
        return self._get_toggle(profile, 0x93)

    def ripple_control(self, profile: int) -> bool:
        return self._get_toggle(profile, 0x8A)

    def active_dpi(self, profile: int) -> int:
        self._validate_profile(profile)
        for _ in range(3):
            report = self._new_report()
            report[2] = 2
            report[3] = 2
            report[4] = 1
            report[5] = 0x82
            report[6] = profile
            stage = self._exchange(report, 0x82)[8]
            if 1 <= stage <= 6:
                return stage
            time.sleep(0.05)
        raise ProtocolError("The mouse returned an invalid active DPI stage")

    def dpi_stages(self, profile: int) -> list[int]:
        self._validate_profile(profile)
        report = self._new_report()
        report[2] = 2
        report[3] = 10
        report[4] = 1
        report[5] = 0x81
        report[6] = profile
        report[7] = 6
        response = self._exchange(report, 0x81, delay=0.1)
        count = response[8]
        if count < 1 or count > 6:
            raise ProtocolError(f"Invalid DPI stage count {count}")
        stages = []
        for index in range(count):
            offset = 9 + index * 4
            stages.append((response[offset] << 8) | response[offset + 1])
        return stages

    def read_settings(self, profile: int = 1) -> MouseSettings:
        self._validate_profile(profile)
        self.log(f"Reading profile {profile}")
        receiver_firmware = ""
        if self.info.pid == RECEIVER_PID:
            receiver_firmware = self.firmware_version(0)
            firmware = self.firmware_version(1)
        else:
            firmware = self.firmware_version(0)

        return MouseSettings(
            profile=profile,
            polling_hz=self.polling_rate(profile),
            debounce_ms=self.debounce_time(profile),
            sleep_minutes=self.sleep_time(profile),
            lod_mm=self.lod(profile),
            motion_sync=self.motion_sync(profile),
            ripple_control=self.ripple_control(profile),
            angle_snap=self.angle_snap(profile),
            tracking_20k=self.tracking_20k(profile),
            active_dpi_stage=self.active_dpi(profile),
            dpi_stages=self.dpi_stages(profile),
            firmware=firmware,
            receiver_firmware=receiver_firmware,
        )

    def _set_simple(
        self,
        profile: int,
        *,
        data_length: int,
        group: int,
        command: int,
        values: Iterable[int],
    ) -> None:
        self._validate_profile(profile)
        report = self._new_report()
        report[2] = 2
        report[3] = data_length
        report[4] = group
        report[5] = command
        report[6] = profile
        for offset, value in enumerate(values, start=7):
            report[offset] = value
        self._exchange(report, command)

    def set_polling_rate(self, profile: int, hz: int) -> None:
        allowed = {500, 1000} if self.info.is_wired else {500, 1000, 2000, 4000, 8000}
        if hz not in allowed:
            raise ValueError(f"{hz} Hz is not available for this connection")
        self._set_simple(
            profile,
            data_length=2,
            group=1,
            command=0x00,
            values=[POLLING_HZ_TO_CODE[hz]],
        )
        actual = self.polling_rate(profile)
        if actual != hz:
            raise VerificationError(f"Polling rate read back as {actual} Hz, expected {hz} Hz")

    def set_debounce_time(self, profile: int, milliseconds: int) -> None:
        if milliseconds < 0 or milliseconds > 15:
            raise ValueError("Debounce must be between 0 and 15 ms")
        self._set_simple(
            profile,
            data_length=2,
            group=0,
            command=0x08,
            values=[milliseconds],
        )
        actual = self.debounce_time(profile)
        if actual != milliseconds:
            raise VerificationError(f"Debounce read back as {actual} ms")

    def set_sleep_time(self, profile: int, minutes: int | None) -> None:
        if minutes is not None and (minutes < 1 or minutes > 30):
            raise ValueError("Sleep time must be between 1 and 30 minutes")
        seconds = 0xFFFF if minutes is None else minutes * 60
        self._set_simple(
            profile,
            data_length=3,
            group=0,
            command=0x07,
            values=[(seconds >> 8) & 0xFF, seconds & 0xFF],
        )
        actual = self.sleep_time(profile)
        if actual != minutes:
            raise VerificationError(f"Sleep time read back as {actual}")

    def set_lod(self, profile: int, millimeters: float) -> None:
        if millimeters not in (0.7, 1.0, 2.0):
            raise ValueError("LOD must be 0.7, 1, or 2 mm")
        encoded = int(millimeters) if millimeters >= 1 else (int(millimeters * 10) | 0x80)
        self._set_simple(
            profile,
            data_length=2,
            group=1,
            command=0x08,
            values=[encoded],
        )
        actual = self.lod(profile)
        if actual != millimeters:
            raise VerificationError(f"LOD read back as {actual} mm")

    def _set_toggle(self, profile: int, command: int, enabled: bool, getter) -> None:
        self._set_simple(
            profile,
            data_length=2,
            group=1,
            command=command,
            values=[int(enabled)],
        )
        actual = getter(profile)
        if actual is not enabled:
            raise VerificationError(f"Toggle 0x{command:02x} did not read back correctly")

    def set_angle_snap(self, profile: int, enabled: bool) -> None:
        self._set_toggle(profile, 0x04, enabled, self.angle_snap)

    def set_motion_sync(self, profile: int, enabled: bool) -> None:
        self._set_toggle(profile, 0x09, enabled, self.motion_sync)

    def set_tracking_20k(self, profile: int, enabled: bool) -> None:
        self._set_toggle(profile, 0x13, enabled, self.tracking_20k)

    def set_ripple_control(self, profile: int, enabled: bool) -> None:
        self._set_toggle(profile, 0x0A, enabled, self.ripple_control)

    def set_dpi_stages(self, profile: int, stages: list[int]) -> None:
        if not 1 <= len(stages) <= 5:
            raise ValueError("This mouse supports one through five DPI stages")
        if any(value < 50 or value > 30000 or value % 50 for value in stages):
            raise ValueError("DPI values must be 50 through 30000 in steps of 50")

        report = self._new_report()
        report[2] = 2
        report[3] = 26
        report[4] = 1
        report[5] = 1
        report[6] = profile
        report[7] = len(stages)
        for index, value in enumerate(stages):
            offset = 8 + index * 4
            report[offset] = (value >> 8) & 0xFF
            report[offset + 1] = value & 0xFF
            report[offset + 2] = (value >> 8) & 0xFF
            report[offset + 3] = value & 0xFF
        self._exchange(report, 0x01)

        actual = self.dpi_stages(profile)
        if actual != stages:
            raise VerificationError(f"DPI stages read back as {actual}")

    def set_active_dpi(self, profile: int, stage: int) -> None:
        stages = self.dpi_stages(profile)
        if stage < 1 or stage > len(stages):
            raise ValueError(f"Active DPI stage must be 1 through {len(stages)}")
        self._set_simple(
            profile,
            data_length=2,
            group=1,
            command=0x02,
            values=[stage],
        )
        actual = self.active_dpi(profile)
        if actual != stage:
            raise VerificationError(f"Active DPI stage read back as {actual}")

    def set_active_profile(self, profile: int) -> None:
        self._validate_profile(profile)
        report = self._new_report()
        report[2] = 2
        report[3] = 1
        report[5] = 5
        report[6] = profile
        self._exchange(report, 5, delay=0.2)
        actual = self.active_profile()
        if actual != profile:
            raise VerificationError(f"Active profile read back as {actual}")

    def apply_settings(self, desired: MouseSettings) -> MouseSettings:
        profile = desired.profile
        before = self.read_settings(profile)
        if desired.polling_hz == 8000 and desired.motion_sync:
            raise ValueError("Motion Sync cannot be enabled at 8000 Hz")

        operations: list[tuple[str, Callable[[], None]]] = []
        if before.polling_hz != desired.polling_hz:
            operations.append(("polling rate", lambda: self.set_polling_rate(profile, desired.polling_hz)))
        if before.debounce_ms != desired.debounce_ms:
            operations.append(("debounce", lambda: self.set_debounce_time(profile, desired.debounce_ms)))
        if before.sleep_minutes != desired.sleep_minutes:
            operations.append(("sleep time", lambda: self.set_sleep_time(profile, desired.sleep_minutes)))
        if before.lod_mm != desired.lod_mm:
            operations.append(("LOD", lambda: self.set_lod(profile, desired.lod_mm)))
        if before.motion_sync != desired.motion_sync:
            operations.append(("Motion Sync", lambda: self.set_motion_sync(profile, desired.motion_sync)))
        if before.ripple_control != desired.ripple_control:
            operations.append(("Ripple Control", lambda: self.set_ripple_control(profile, desired.ripple_control)))
        if before.angle_snap != desired.angle_snap:
            operations.append(("Angle Snap", lambda: self.set_angle_snap(profile, desired.angle_snap)))
        if before.tracking_20k != desired.tracking_20k:
            operations.append(("20K FPS", lambda: self.set_tracking_20k(profile, desired.tracking_20k)))
        if before.dpi_stages != desired.dpi_stages:
            operations.append(("DPI stages", lambda: self.set_dpi_stages(profile, desired.dpi_stages)))
        if before.active_dpi_stage != desired.active_dpi_stage:
            operations.append(("active DPI stage", lambda: self.set_active_dpi(profile, desired.active_dpi_stage)))

        self.log(f"Applying {len(operations)} changed settings")
        for label, operation in operations:
            self.log(f"Writing {label}")
            operation()
        return self.read_settings(profile)
