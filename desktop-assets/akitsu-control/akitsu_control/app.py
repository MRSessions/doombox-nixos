from __future__ import annotations

import json
import os
import sys
from concurrent.futures import Future, ThreadPoolExecutor
from dataclasses import fields
from datetime import datetime
from pathlib import Path
from typing import Callable

from PySide6.QtCore import QPointF, QTimer, Qt, Signal
from PySide6.QtGui import QCloseEvent, QIcon, QWheelEvent
from PySide6.QtWidgets import (
    QApplication,
    QButtonGroup,
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFrame,
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QRadioButton,
    QScrollArea,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from .protocol import (
    AkitsuDevice,
    AkitsuError,
    DeviceInfo,
    MouseSettings,
    RECEIVER_PID,
    discover_devices,
)


APP_NAME = "Akitsu Control"


SETTING_GUIDE_SECTIONS = (
    (
        "Profiles",
        (
            (
                "Profile",
                "The mouse stores three independent profiles. Reading a profile loads its settings "
                "into this form. Set active chooses which profile the mouse uses.",
            ),
        ),
    ),
    (
        "Sensor and timing",
        (
            (
                "Polling rate",
                "How often the mouse reports movement to the computer. Higher rates shorten the time "
                "between reports, but use more battery and more CPU time. The receiver supports up to "
                "8,000 Hz.",
            ),
            (
                "Debounce",
                "The delay used to filter switch bounce after a click. Lower values register clicks "
                "sooner, but may expose unwanted duplicate clicks if a switch is worn or noisy.",
            ),
            (
                "Sleep timer",
                "How long the wireless mouse can sit idle before it enters its low-power state. "
                "Disabling sleep keeps it awake and uses more battery.",
            ),
            (
                "Lift-off distance",
                "How far the mouse can be lifted before the sensor stops tracking. A lower value "
                "reduces cursor movement while repositioning the mouse. Surface compatibility can vary.",
            ),
        ),
    ),
    (
        "Sensor processing",
        (
            (
                "Motion Sync",
                "Aligns sensor samples with USB report timing for more consistent motion updates. "
                "Akitsu Control turns it off at 8,000 Hz because that mode does not allow it.",
            ),
            (
                "Ripple Control",
                "Applies extra sensor filtering to reduce visible jitter, especially at high DPI. "
                "The tradeoff is motion that feels less raw.",
            ),
            (
                "Angle Snap",
                "Straightens movement that is close to a horizontal or vertical line. It can help "
                "with drawing, but it changes the path of small hand movements and is usually left off for aiming.",
            ),
            (
                "20K FPS mode",
                "Keeps the sensor processing at 20,000 frames per second. It can improve consistency "
                "during fast movement, but uses more power.",
            ),
        ),
    ),
    (
        "DPI",
        (
            (
                "DPI stages",
                "Five stored sensitivity values. Higher DPI moves the pointer farther for the same "
                "physical mouse movement. Each stage can be set from 50 to 30,000 DPI.",
            ),
            (
                "Active DPI stage",
                "The selected radio button marks the stage the mouse uses now. Selecting a stage and "
                "editing its DPI value are both saved when you apply the form.",
            ),
        ),
    ),
    (
        "Safety and recovery",
        (
            (
                "Troubleshooting presets",
                "Loads a 500 Hz or 1,000 Hz comparison setup into the form and turns off the processing "
                "toggles. Nothing is written until you review and apply the changes.",
            ),
            (
                "Snapshots",
                "Save snapshot records the settings last read from the mouse. Restore latest writes the "
                "newest snapshot for this device and profile after confirmation.",
            ),
            (
                "Review changes",
                "Shows every difference before writing. The app saves the current profile first, writes "
                "only after confirmation, and reads the settings back to verify them.",
            ),
        ),
    ),
)

SETTING_EXPLANATIONS = {
    title: description
    for _section, entries in SETTING_GUIDE_SECTIONS
    for title, description in entries
}


STYLE = """
QWidget {
    color: #e8ebf1;
    font-family: "Inter", "Noto Sans", sans-serif;
    font-size: 14px;
}
QMainWindow, QWidget#appRoot, QScrollArea, QScrollArea > QWidget > QWidget {
    background: #0d0f14;
}
QLabel, QCheckBox {
    background: transparent;
}
QFrame#header {
    background: qlineargradient(x1:0, y1:0, x2:1, y2:1,
        stop:0 #1b1b29, stop:0.58 #171a22, stop:1 #14231f);
    border: 1px solid #303344;
    border-radius: 18px;
}
QLabel#brandIcon {
    background: #11141a;
    border: 1px solid #343745;
    border-radius: 14px;
    padding: 5px;
}
QLabel#eyebrow {
    color: #a897ff;
    font-size: 11px;
    font-weight: 700;
}
QLabel#title {
    font-size: 28px;
    font-weight: 700;
    color: #ffffff;
}
QLabel#subtitle, QLabel#muted {
    color: #9aa3b5;
}
QLabel#statusOk {
    color: #7bedb7;
    background: #15382c;
    border: 1px solid #2b6a51;
    border-radius: 11px;
    padding: 9px 14px;
    font-weight: 600;
}
QLabel#statusWarn {
    color: #ffd38a;
    background: #3a2c17;
    border: 1px solid #6f542b;
    border-radius: 11px;
    padding: 9px 14px;
    font-weight: 600;
}
QGroupBox {
    background: #161920;
    border: 1px solid #292e3a;
    border-radius: 14px;
    margin-top: 18px;
    padding: 20px 16px 16px 16px;
    font-weight: 700;
}
QGroupBox::title {
    subcontrol-origin: margin;
    left: 16px;
    padding: 0 7px;
    color: #d8ddea;
    background: #161920;
}
QLabel#fieldLabel {
    color: #aeb6c6;
    font-size: 12px;
    font-weight: 600;
}
QLabel#sectionHint {
    color: #8f98aa;
    font-size: 13px;
}
QComboBox, QSpinBox, QLineEdit, QPlainTextEdit {
    background: #0c0e13;
    border: 1px solid #363c49;
    border-radius: 9px;
    padding: 8px 10px;
    selection-background-color: #755cff;
}
QComboBox, QSpinBox {
    min-height: 20px;
}
QComboBox::drop-down, QSpinBox::up-button, QSpinBox::down-button {
    background: #171a22;
    border-left: 1px solid #2c313d;
}
QComboBox::drop-down {
    width: 30px;
    border-top-right-radius: 8px;
    border-bottom-right-radius: 8px;
}
QComboBox::down-arrow {
    image: url(__CHEVRON_DOWN__);
    width: 12px;
    height: 8px;
}
QSpinBox::up-button, QSpinBox::down-button {
    width: 24px;
}
QSpinBox::up-arrow {
    image: url(__CHEVRON_UP__);
    width: 10px;
    height: 7px;
}
QSpinBox::down-arrow {
    image: url(__CHEVRON_DOWN__);
    width: 10px;
    height: 7px;
}
QComboBox QAbstractItemView {
    background: #171a22;
    border: 1px solid #3b4251;
    selection-background-color: #7157ef;
    padding: 4px;
}
QComboBox:hover, QSpinBox:hover {
    border-color: #6255a8;
}
QComboBox:focus, QSpinBox:focus, QLineEdit:focus, QPlainTextEdit:focus {
    border: 1px solid #8b7aff;
}
QPushButton {
    background: #242934;
    border: 1px solid #3b4251;
    border-radius: 10px;
    padding: 9px 15px;
    font-weight: 600;
}
QPushButton:hover {
    background: #303642;
    border-color: #626c7d;
}
QPushButton:pressed {
    background: #1c2028;
}
QPushButton:disabled {
    color: #626a79;
    background: #181b22;
    border-color: #272c36;
}
QPushButton#primary {
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0,
        stop:0 #7157ef, stop:1 #8268f4);
    border-color: #9b89ff;
    color: white;
    padding: 10px 18px;
}
QPushButton#primary:hover {
    background: #826bf7;
}
QPushButton#helpButton {
    background: #1c2030;
    border-color: #3f4560;
    color: #c8c0ff;
    padding: 8px 13px;
}
QPushButton#helpButton:hover {
    background: #272b3e;
    border-color: #68618f;
}
QPushButton#preset {
    background: #202036;
    border-color: #48456c;
    color: #c8c0ff;
}
QPushButton#preset:hover {
    background: #292744;
    border-color: #6f68a3;
}
QCheckBox {
    spacing: 9px;
    padding: 6px 0;
    font-weight: 500;
}
QCheckBox::indicator {
    width: 18px;
    height: 18px;
}
QCheckBox::indicator:unchecked {
    background: #0d0f14;
    border: 1px solid #465064;
    border-radius: 5px;
}
QCheckBox::indicator:checked {
    background: #7157ef;
    border: 1px solid #a494ff;
    border-radius: 5px;
}
QRadioButton#stageSelector {
    color: #b6becd;
    font-size: 12px;
    font-weight: 600;
    spacing: 7px;
    padding: 0;
}
QRadioButton#stageSelector:checked {
    color: #c8c0ff;
}
QRadioButton#stageSelector::indicator {
    width: 18px;
    height: 18px;
}
QRadioButton#stageSelector::indicator:unchecked {
    image: url(__RADIO_UNCHECKED__);
}
QRadioButton#stageSelector::indicator:checked {
    image: url(__RADIO_CHECKED__);
}
QFrame#notice {
    background: #151b27;
    border: 1px solid #303d56;
    border-radius: 12px;
}
QLabel#noticeIcon {
    background: #27344c;
    border: 1px solid #435778;
    border-radius: 13px;
    color: #b9caff;
    font-weight: 700;
}
QLabel#noticeTitle {
    color: #dce3f2;
    font-weight: 700;
}
QFrame#actionBar {
    background: #191c25;
    border: 1px solid #303544;
    border-radius: 13px;
}
QDialog {
    background: #0d0f14;
}
QLabel#dialogTitle {
    color: #ffffff;
    font-size: 24px;
    font-weight: 700;
}
QLabel#guideSectionTitle {
    color: #a897ff;
    font-size: 12px;
    font-weight: 700;
    padding-top: 8px;
}
QFrame#guideItem {
    background: #161920;
    border: 1px solid #292e3a;
    border-radius: 11px;
}
QLabel#guideItemTitle {
    color: #e6e9f0;
    font-weight: 700;
}
QLabel#guideItemBody {
    color: #a3acbc;
}
QLabel#guideEmpty {
    color: #8f98aa;
    padding: 24px;
}
QToolTip {
    color: #e8ebf1;
    background: #1b1f29;
    border: 1px solid #42495a;
    padding: 7px;
}
QPlainTextEdit {
    color: #b8c0ce;
    font-family: "JetBrains Mono", "Noto Sans Mono", monospace;
    font-size: 12px;
    padding: 10px;
}
QScrollBar:vertical {
    background: #0d0f14;
    width: 12px;
    margin: 4px 2px;
}
QScrollBar::handle:vertical {
    background: #343b49;
    min-height: 52px;
    border-radius: 5px;
}
QScrollBar::handle:vertical:hover {
    background: #4a5364;
}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {
    height: 0;
}
QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {
    background: transparent;
}
""".replace(
    "__CHEVRON_DOWN__", str(Path(__file__).with_name("chevron-down.svg"))
).replace(
    "__CHEVRON_UP__", str(Path(__file__).with_name("chevron-up.svg"))
).replace(
    "__RADIO_CHECKED__", str(Path(__file__).with_name("radio-checked.svg"))
).replace(
    "__RADIO_UNCHECKED__", str(Path(__file__).with_name("radio-unchecked.svg"))
)


def data_root() -> Path:
    configured = os.environ.get("XDG_DATA_HOME")
    if configured:
        return Path(configured) / "akitsu-control"
    return Path.home() / ".local" / "share" / "akitsu-control"


class ScrollSafeComboBox(QComboBox):
    """Let the containing page handle wheel input instead of changing the field."""

    def wheelEvent(self, event: QWheelEvent) -> None:
        forward_wheel_to_scroll_area(self, event)


class ScrollSafeSpinBox(QSpinBox):
    """Let the containing page handle wheel input instead of changing the field."""

    def wheelEvent(self, event: QWheelEvent) -> None:
        forward_wheel_to_scroll_area(self, event)


def forward_wheel_to_scroll_area(widget: QWidget, event: QWheelEvent) -> None:
    parent = widget.parentWidget()
    while parent is not None and not isinstance(parent, QScrollArea):
        parent = parent.parentWidget()
    if parent is None:
        event.ignore()
        return

    viewport = parent.viewport()
    viewport_position = viewport.mapFromGlobal(event.globalPosition().toPoint())
    forwarded = QWheelEvent(
        QPointF(viewport_position),
        event.globalPosition(),
        event.pixelDelta(),
        event.angleDelta(),
        event.buttons(),
        event.modifiers(),
        event.phase(),
        event.inverted(),
    )
    QApplication.sendEvent(viewport, forwarded)
    event.setAccepted(forwarded.isAccepted())


class SettingsGuideDialog(QDialog):
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Mouse setting guide")
        self.setMinimumSize(620, 600)
        self.resize(720, 720)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(22, 20, 22, 18)
        layout.setSpacing(12)

        title = QLabel("Mouse setting guide")
        title.setObjectName("dialogTitle")
        intro = QLabel(
            "Plain-language notes for the Akitsu controls. Arbiter does not publish the exact "
            "firmware tuning behind every processing toggle, so those descriptions follow the "
            "usual behavior of PixArt gaming-mouse implementations."
        )
        intro.setObjectName("muted")
        intro.setWordWrap(True)

        self.search = QLineEdit()
        self.search.setPlaceholderText("Search settings")
        self.search.setClearButtonEnabled(True)

        layout.addWidget(title)
        layout.addWidget(intro)
        layout.addWidget(self.search)

        scroll = QScrollArea()
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        content = QWidget()
        content_layout = QVBoxLayout(content)
        content_layout.setContentsMargins(0, 4, 6, 4)
        content_layout.setSpacing(9)

        self.guide_entries: list[tuple[QFrame, str, str]] = []
        self.guide_sections: list[tuple[QLabel, list[QFrame]]] = []
        for section_name, entries in SETTING_GUIDE_SECTIONS:
            section_label = QLabel(section_name)
            section_label.setObjectName("guideSectionTitle")
            content_layout.addWidget(section_label)
            section_frames: list[QFrame] = []
            for entry_title, description in entries:
                item = QFrame()
                item.setObjectName("guideItem")
                item_layout = QVBoxLayout(item)
                item_layout.setContentsMargins(13, 11, 13, 11)
                item_layout.setSpacing(4)

                item_title = QLabel(entry_title)
                item_title.setObjectName("guideItemTitle")
                item_body = QLabel(description)
                item_body.setObjectName("guideItemBody")
                item_body.setWordWrap(True)

                item_layout.addWidget(item_title)
                item_layout.addWidget(item_body)
                content_layout.addWidget(item)
                section_frames.append(item)
                self.guide_entries.append(
                    (item, entry_title, f"{entry_title} {description}".lower())
                )
            self.guide_sections.append((section_label, section_frames))

        self.empty_label = QLabel("No settings match that search.")
        self.empty_label.setObjectName("guideEmpty")
        self.empty_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.empty_label.hide()
        content_layout.addWidget(self.empty_label)
        content_layout.addStretch(1)
        scroll.setWidget(content)
        layout.addWidget(scroll, 1)

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        buttons.rejected.connect(self.close)
        layout.addWidget(buttons)

        self.search.textChanged.connect(self._filter_entries)

    def _filter_entries(self, text: str) -> None:
        query = text.strip().lower()
        any_visible = False
        for section_label, frames in self.guide_sections:
            section_visible = False
            for frame in frames:
                haystack = next(
                    entry_haystack
                    for entry_frame, _entry_title, entry_haystack in self.guide_entries
                    if entry_frame is frame
                )
                visible = not query or query in haystack
                frame.setVisible(visible)
                section_visible = section_visible or visible
                any_visible = any_visible or visible
            section_label.setVisible(section_visible)
        self.empty_label.setVisible(not any_visible)


class MainWindow(QMainWindow):
    log_message = Signal(str)

    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle(APP_NAME)
        self.setMinimumSize(860, 760)
        self.resize(980, 880)

        icon_path = Path(__file__).with_name("akitsu-control.svg")
        if icon_path.exists():
            self.setWindowIcon(QIcon(str(icon_path)))

        self.executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="akitsu-hid")
        self.future: Future | None = None
        self.future_timer = QTimer(self)
        self.future_timer.setInterval(50)
        self.future_timer.timeout.connect(self._check_future)
        self.future_success: Callable[[object], None] | None = None
        self.future_label = ""

        self.devices: list[DeviceInfo] = []
        self.device: AkitsuDevice | None = None
        self.loaded: MouseSettings | None = None
        self.busy = False
        self._loading_form = False
        self.settings_guide: SettingsGuideDialog | None = None

        self.log_message.connect(self._append_log)
        self._build_ui()
        self._connect_signals()
        self.refresh_devices()

    def _build_ui(self) -> None:
        root = QWidget()
        root.setObjectName("appRoot")
        layout = QVBoxLayout(root)
        layout.setContentsMargins(24, 22, 24, 24)
        layout.setSpacing(16)

        header = QFrame()
        header.setObjectName("header")
        header_layout = QGridLayout(header)
        header_layout.setContentsMargins(22, 20, 22, 20)
        header_layout.setHorizontalSpacing(16)
        header_layout.setVerticalSpacing(2)

        brand_icon = QLabel()
        brand_icon.setObjectName("brandIcon")
        brand_icon.setPixmap(self.windowIcon().pixmap(44, 44))
        brand_icon.setAlignment(Qt.AlignmentFlag.AlignCenter)
        brand_icon.setFixedSize(56, 56)
        eyebrow = QLabel("AKITSU MEDIUM 3950")
        eyebrow.setObjectName("eyebrow")
        title = QLabel(APP_NAME)
        title.setObjectName("title")
        subtitle = QLabel("Local mouse settings for Linux")
        subtitle.setObjectName("subtitle")
        self.status = QLabel("Looking for devices")
        self.status.setObjectName("statusWarn")
        self.status.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.status.setMinimumWidth(158)
        self.help_button = QPushButton("Setting guide")
        self.help_button.setObjectName("helpButton")
        self.help_button.setToolTip("Open explanations for every mouse setting")

        header_layout.addWidget(brand_icon, 0, 0, 3, 1)
        header_layout.addWidget(eyebrow, 0, 1)
        header_layout.addWidget(title, 1, 1)
        header_layout.addWidget(subtitle, 2, 1)
        header_layout.addWidget(
            self.help_button,
            0,
            2,
            3,
            1,
            Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
        )
        header_layout.addWidget(self.status, 0, 3, 3, 1)
        header_layout.setColumnStretch(2, 1)
        layout.addWidget(header)

        notice = QFrame()
        notice.setObjectName("notice")
        notice_layout = QHBoxLayout(notice)
        notice_layout.setContentsMargins(14, 12, 16, 12)
        notice_layout.setSpacing(12)
        notice_icon = QLabel("i")
        notice_icon.setObjectName("noticeIcon")
        notice_icon.setAlignment(Qt.AlignmentFlag.AlignCenter)
        notice_icon.setFixedSize(26, 26)
        notice_copy = QVBoxLayout()
        notice_copy.setSpacing(2)
        notice_title = QLabel("Before you connect")
        notice_title.setObjectName("noticeTitle")
        notice_text = QLabel(
            "Keep Arbiter Web HUB on its home screen, or close it, while Akitsu Control is open. "
            "Two configurators using the same HID interface can mix responses."
        )
        notice_text.setWordWrap(True)
        notice_text.setObjectName("muted")
        notice_copy.addWidget(notice_title)
        notice_copy.addWidget(notice_text)
        notice_layout.addWidget(notice_icon, 0, Qt.AlignmentFlag.AlignTop)
        notice_layout.addLayout(notice_copy, 1)
        layout.addWidget(notice)

        connection = QGroupBox("Connection")
        connection_layout = QGridLayout(connection)
        connection_layout.setHorizontalSpacing(12)
        connection_layout.setVerticalSpacing(10)

        self.device_combo = ScrollSafeComboBox()
        self.refresh_button = QPushButton("Refresh")
        self.profile_combo = ScrollSafeComboBox()
        for profile in range(1, 4):
            self.profile_combo.addItem(f"Profile {profile}", profile)
        self.read_button = QPushButton("Read settings")
        self.active_profile_button = QPushButton("Set active")
        self.firmware_label = QLabel("Firmware: unknown")
        self.firmware_label.setObjectName("muted")

        device_label = QLabel("DEVICE")
        device_label.setObjectName("fieldLabel")
        profile_label = QLabel("PROFILE")
        profile_label.setObjectName("fieldLabel")
        profile_help = SETTING_EXPLANATIONS["Profile"]
        profile_label.setToolTip(profile_help)
        self.profile_combo.setToolTip(profile_help)
        self.active_profile_button.setToolTip(profile_help)
        connection_layout.addWidget(device_label, 0, 0)
        connection_layout.addWidget(self.device_combo, 0, 1, 1, 2)
        connection_layout.addWidget(self.refresh_button, 0, 3)
        connection_layout.addWidget(profile_label, 1, 0)
        connection_layout.addWidget(self.profile_combo, 1, 1)
        connection_layout.addWidget(self.read_button, 1, 2)
        connection_layout.addWidget(self.active_profile_button, 1, 3)
        connection_layout.addWidget(self.firmware_label, 2, 1, 1, 3)
        connection_layout.setColumnStretch(1, 1)
        layout.addWidget(connection)

        settings_row = QHBoxLayout()
        settings_row.setSpacing(14)

        timing = QGroupBox("Sensor and timing")
        timing_layout = QGridLayout(timing)
        timing_layout.setVerticalSpacing(10)

        self.polling_combo = ScrollSafeComboBox()
        self.debounce_spin = ScrollSafeSpinBox()
        self.debounce_spin.setRange(0, 15)
        self.debounce_spin.setSuffix(" ms")
        self.sleep_enabled = QCheckBox("Enable sleep")
        self.sleep_spin = ScrollSafeSpinBox()
        self.sleep_spin.setRange(1, 30)
        self.sleep_spin.setSuffix(" min")
        self.lod_combo = ScrollSafeComboBox()
        for lod in (0.7, 1.0, 2.0):
            self.lod_combo.addItem(f"{lod:g} mm", lod)

        polling_label = QLabel("Polling rate")
        polling_label.setObjectName("fieldLabel")
        debounce_label = QLabel("Debounce")
        debounce_label.setObjectName("fieldLabel")
        lod_label = QLabel("Lift-off distance")
        lod_label.setObjectName("fieldLabel")
        polling_help = SETTING_EXPLANATIONS["Polling rate"]
        debounce_help = SETTING_EXPLANATIONS["Debounce"]
        sleep_help = SETTING_EXPLANATIONS["Sleep timer"]
        lod_help = SETTING_EXPLANATIONS["Lift-off distance"]
        polling_label.setToolTip(polling_help)
        self.polling_combo.setToolTip(polling_help)
        debounce_label.setToolTip(debounce_help)
        self.debounce_spin.setToolTip(debounce_help)
        self.sleep_enabled.setToolTip(sleep_help)
        self.sleep_spin.setToolTip(sleep_help)
        lod_label.setToolTip(lod_help)
        self.lod_combo.setToolTip(lod_help)
        timing_layout.addWidget(polling_label, 0, 0)
        timing_layout.addWidget(self.polling_combo, 0, 1)
        timing_layout.addWidget(debounce_label, 1, 0)
        timing_layout.addWidget(self.debounce_spin, 1, 1)
        timing_layout.addWidget(self.sleep_enabled, 2, 0)
        timing_layout.addWidget(self.sleep_spin, 2, 1)
        timing_layout.addWidget(lod_label, 3, 0)
        timing_layout.addWidget(self.lod_combo, 3, 1)
        timing_layout.setColumnStretch(1, 1)

        filters = QGroupBox("Sensor processing")
        filters_layout = QVBoxLayout(filters)
        self.motion_sync = QCheckBox("Motion Sync")
        self.ripple_control = QCheckBox("Ripple Control")
        self.angle_snap = QCheckBox("Angle Snap")
        self.tracking_20k = QCheckBox("20K FPS mode")
        self.motion_sync.setToolTip(SETTING_EXPLANATIONS["Motion Sync"])
        self.ripple_control.setToolTip(SETTING_EXPLANATIONS["Ripple Control"])
        self.angle_snap.setToolTip(SETTING_EXPLANATIONS["Angle Snap"])
        self.tracking_20k.setToolTip(SETTING_EXPLANATIONS["20K FPS mode"])
        for control in (
            self.motion_sync,
            self.ripple_control,
            self.angle_snap,
            self.tracking_20k,
        ):
            filters_layout.addWidget(control)
        filters_layout.addStretch(1)

        settings_row.addWidget(timing, 1)
        settings_row.addWidget(filters, 1)
        layout.addLayout(settings_row)

        dpi = QGroupBox("DPI stages")
        dpi_layout = QGridLayout(dpi)
        dpi_layout.setHorizontalSpacing(10)
        dpi_layout.setVerticalSpacing(7)
        self.dpi_spins: list[QSpinBox] = []
        self.dpi_stage_radios: list[QRadioButton] = []
        self.active_dpi_group = QButtonGroup(self)
        self.active_dpi_group.setExclusive(True)
        for index in range(5):
            stage = index + 1
            selector = QRadioButton(f"Stage {stage}")
            selector.setObjectName("stageSelector")
            selector.setToolTip(
                f"Make Stage {stage} active. {SETTING_EXPLANATIONS['Active DPI stage']}"
            )
            self.dpi_stage_radios.append(selector)
            self.active_dpi_group.addButton(selector, stage)
            spin = ScrollSafeSpinBox()
            spin.setRange(50, 30000)
            spin.setSingleStep(50)
            spin.setSuffix(" DPI")
            spin.setToolTip(
                f"Set the sensitivity stored in Stage {stage}. "
                f"{SETTING_EXPLANATIONS['DPI stages']}"
            )
            self.dpi_spins.append(spin)
            dpi_layout.addWidget(selector, 0, index)
            dpi_layout.addWidget(spin, 1, index)
            dpi_layout.setColumnStretch(index, 1)
        layout.addWidget(dpi)

        presets = QGroupBox("Troubleshooting presets")
        presets_layout = QHBoxLayout(presets)
        presets_layout.setSpacing(10)
        preset_hint = QLabel(
            "Load a clean polling baseline into the form. Nothing is written until you review it."
        )
        preset_hint.setObjectName("sectionHint")
        preset_hint.setWordWrap(True)
        self.preset_500 = QPushButton("500 Hz baseline")
        self.preset_500.setObjectName("preset")
        self.preset_1000 = QPushButton("1,000 Hz baseline")
        self.preset_1000.setObjectName("preset")
        preset_help = SETTING_EXPLANATIONS["Troubleshooting presets"]
        self.preset_500.setToolTip(preset_help)
        self.preset_1000.setToolTip(preset_help)
        presets_layout.addWidget(preset_hint, 1)
        presets_layout.addWidget(self.preset_500)
        presets_layout.addWidget(self.preset_1000)
        layout.addWidget(presets)

        action_bar = QFrame()
        action_bar.setObjectName("actionBar")
        action_row = QHBoxLayout(action_bar)
        action_row.setContentsMargins(14, 12, 14, 12)
        action_row.setSpacing(10)
        self.backup_button = QPushButton("Save snapshot")
        self.restore_button = QPushButton("Restore latest")
        self.apply_button = QPushButton("Review changes")
        self.apply_button.setObjectName("primary")
        snapshot_help = SETTING_EXPLANATIONS["Snapshots"]
        self.backup_button.setToolTip(snapshot_help)
        self.restore_button.setToolTip(snapshot_help)
        self.apply_button.setToolTip(SETTING_EXPLANATIONS["Review changes"])
        action_row.addWidget(self.backup_button)
        action_row.addWidget(self.restore_button)
        action_row.addStretch(1)
        action_row.addWidget(self.apply_button)
        layout.addWidget(action_bar)

        log_group = QGroupBox("Activity log")
        log_layout = QVBoxLayout(log_group)
        self.log = QPlainTextEdit()
        self.log.setReadOnly(True)
        self.log.setMaximumBlockCount(300)
        self.log.setFixedHeight(112)
        log_layout.addWidget(self.log)
        layout.addWidget(log_group)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.setWidget(root)
        self.setCentralWidget(scroll)

        self._set_settings_enabled(False)

    def _connect_signals(self) -> None:
        self.help_button.clicked.connect(self.show_setting_guide)
        self.refresh_button.clicked.connect(self.refresh_devices)
        self.device_combo.currentIndexChanged.connect(self._select_device)
        self.profile_combo.currentIndexChanged.connect(self.read_settings)
        self.read_button.clicked.connect(self.read_settings)
        self.active_profile_button.clicked.connect(self.make_active_profile)
        self.sleep_enabled.toggled.connect(self.sleep_spin.setEnabled)
        self.polling_combo.currentIndexChanged.connect(self._polling_changed)
        self.preset_500.clicked.connect(lambda: self.load_diagnostic_preset(500))
        self.preset_1000.clicked.connect(lambda: self.load_diagnostic_preset(1000))
        self.backup_button.clicked.connect(self.save_snapshot)
        self.restore_button.clicked.connect(self.restore_latest)
        self.apply_button.clicked.connect(self.apply_changes)

    def show_setting_guide(self) -> None:
        if self.settings_guide is None:
            self.settings_guide = SettingsGuideDialog(self)
            self.settings_guide.setWindowIcon(self.windowIcon())
        self.settings_guide.show()
        self.settings_guide.raise_()
        self.settings_guide.activateWindow()

    def _append_log(self, message: str) -> None:
        timestamp = datetime.now().strftime("%H:%M:%S")
        self.log.appendPlainText(f"{timestamp}  {message}")

    def _set_status(self, text: str, ok: bool) -> None:
        self.status.setText(text)
        self.status.setObjectName("statusOk" if ok else "statusWarn")
        self.status.style().unpolish(self.status)
        self.status.style().polish(self.status)

    def _set_settings_enabled(self, enabled: bool) -> None:
        controls = [
            self.profile_combo,
            self.read_button,
            self.active_profile_button,
            self.polling_combo,
            self.debounce_spin,
            self.sleep_enabled,
            self.sleep_spin,
            self.lod_combo,
            self.motion_sync,
            self.ripple_control,
            self.angle_snap,
            self.tracking_20k,
            *self.dpi_stage_radios,
            *self.dpi_spins,
            self.preset_500,
            self.preset_1000,
            self.backup_button,
            self.restore_button,
            self.apply_button,
        ]
        for control in controls:
            control.setEnabled(enabled and not self.busy)
        if enabled and not self.busy:
            self.sleep_spin.setEnabled(self.sleep_enabled.isChecked())
            self._polling_changed()

    def _set_busy(self, busy: bool, label: str = "") -> None:
        self.busy = busy
        self.refresh_button.setEnabled(not busy)
        self.device_combo.setEnabled(not busy and bool(self.devices))
        self._set_settings_enabled(self.loaded is not None)
        if busy:
            self._set_status(label or "Working", False)

    def refresh_devices(self) -> None:
        if self.busy:
            return
        current_path = self.device_combo.currentData()
        self.devices = discover_devices()
        self.device_combo.blockSignals(True)
        self.device_combo.clear()
        for device in self.devices:
            access = "" if device.readable and device.writable else " · access blocked"
            self.device_combo.addItem(device.label + access, str(device.path))
        self.device_combo.blockSignals(False)

        if not self.devices:
            self.device = None
            self.loaded = None
            self._set_settings_enabled(False)
            self._set_status("No device found", False)
            self._append_log("No Akitsu settings interface is connected")
            return

        index = self.device_combo.findData(current_path)
        self.device_combo.setCurrentIndex(index if index >= 0 else 0)
        self._select_device()

    def _select_device(self) -> None:
        if self.busy or self.device_combo.currentIndex() < 0:
            return
        if self.device is not None:
            self.device.close()
        info = self.devices[self.device_combo.currentIndex()]
        self.device = AkitsuDevice(info, logger=self.log_message.emit)
        self.loaded = None
        self._populate_polling_options(info)
        self._set_settings_enabled(False)
        self._append_log(f"Selected {info.label} on {info.path}")
        self.read_settings()

    def _populate_polling_options(self, info: DeviceInfo) -> None:
        current = self.polling_combo.currentData()
        rates = [500, 1000] if info.is_wired else [500, 1000, 2000, 4000, 8000]
        self.polling_combo.blockSignals(True)
        self.polling_combo.clear()
        for rate in rates:
            self.polling_combo.addItem(f"{rate:,} Hz", rate)
        index = self.polling_combo.findData(current)
        self.polling_combo.setCurrentIndex(index if index >= 0 else 0)
        self.polling_combo.blockSignals(False)

    def _run_task(
        self,
        label: str,
        function: Callable[[], object],
        on_success: Callable[[object], None],
    ) -> None:
        if self.busy:
            return
        self._set_busy(True, label)
        self.future_label = label
        self.future_success = on_success
        self.future = self.executor.submit(function)
        self.future_timer.start()

    def _check_future(self) -> None:
        if self.future is None or not self.future.done():
            return
        self.future_timer.stop()
        future = self.future
        success = self.future_success
        self.future = None
        self.future_success = None
        self._set_busy(False)
        try:
            result = future.result()
        except Exception as exc:
            self._set_status("Read or write failed", False)
            self._append_log(f"Error: {exc}")
            QMessageBox.critical(self, APP_NAME, str(exc))
            return
        if success is not None:
            success(result)

    def read_settings(self) -> None:
        if self.device is None or self.busy:
            return
        profile = int(self.profile_combo.currentData())
        self._run_task(
            f"Reading profile {profile}",
            lambda: self.device.read_settings(profile),
            self._settings_loaded,
        )

    def _settings_loaded(self, result: object) -> None:
        assert isinstance(result, MouseSettings)
        self.loaded = result
        self._loading_form = True
        try:
            self._set_combo_data(self.polling_combo, result.polling_hz)
            self.debounce_spin.setValue(result.debounce_ms)
            self.sleep_enabled.setChecked(result.sleep_minutes is not None)
            self.sleep_spin.setValue(result.sleep_minutes or 5)
            self._set_combo_data(self.lod_combo, result.lod_mm)
            self.motion_sync.setChecked(result.motion_sync)
            self.ripple_control.setChecked(result.ripple_control)
            self.angle_snap.setChecked(result.angle_snap)
            self.tracking_20k.setChecked(result.tracking_20k)
            for index, spin in enumerate(self.dpi_spins):
                visible = index < len(result.dpi_stages)
                spin.setValue(result.dpi_stages[index] if visible else 50)
                spin.setVisible(visible)
                self.dpi_stage_radios[index].setVisible(visible)
            active_stage = result.active_dpi_stage
            if active_stage < 1 or active_stage > len(result.dpi_stages):
                active_stage = 1
            self._set_active_dpi_stage(active_stage)
        finally:
            self._loading_form = False

        receiver = (
            f" · receiver {result.receiver_firmware}" if result.receiver_firmware else ""
        )
        self.firmware_label.setText(f"Mouse firmware {result.firmware}{receiver}")
        self._set_status("Settings loaded", True)
        self._set_settings_enabled(True)
        self._append_log(
            f"Profile {result.profile}: {result.polling_hz} Hz, "
            f"{result.debounce_ms} ms debounce, LOD {result.lod_mm:g} mm"
        )

    @staticmethod
    def _set_combo_data(combo: QComboBox, value: object) -> None:
        index = combo.findData(value)
        if index >= 0:
            combo.setCurrentIndex(index)

    def _set_active_dpi_stage(self, stage: int) -> None:
        button = self.active_dpi_group.button(stage)
        if button is not None:
            button.setChecked(True)

    def _polling_changed(self) -> None:
        if self._loading_form:
            return
        is_8k = self.polling_combo.currentData() == 8000
        if is_8k:
            self.motion_sync.setChecked(False)
        self.motion_sync.setEnabled(not is_8k and not self.busy and self.loaded is not None)

    def collect_settings(self) -> MouseSettings:
        if self.loaded is None:
            raise AkitsuError("Read the device before collecting settings")
        stages = [spin.value() for spin in self.dpi_spins if spin.isVisible()]
        active_stage = self.active_dpi_group.checkedId()
        if active_stage < 1:
            active_stage = 1
        return MouseSettings(
            profile=int(self.profile_combo.currentData()),
            polling_hz=int(self.polling_combo.currentData()),
            debounce_ms=self.debounce_spin.value(),
            sleep_minutes=self.sleep_spin.value() if self.sleep_enabled.isChecked() else None,
            lod_mm=float(self.lod_combo.currentData()),
            motion_sync=self.motion_sync.isChecked(),
            ripple_control=self.ripple_control.isChecked(),
            angle_snap=self.angle_snap.isChecked(),
            tracking_20k=self.tracking_20k.isChecked(),
            active_dpi_stage=active_stage,
            dpi_stages=stages,
            firmware=self.loaded.firmware,
            receiver_firmware=self.loaded.receiver_firmware,
        )

    @staticmethod
    def _differences(before: MouseSettings, after: MouseSettings) -> list[str]:
        labels = {
            "polling_hz": "Polling rate",
            "debounce_ms": "Debounce",
            "sleep_minutes": "Sleep time",
            "lod_mm": "LOD",
            "motion_sync": "Motion Sync",
            "ripple_control": "Ripple Control",
            "angle_snap": "Angle Snap",
            "tracking_20k": "20K FPS",
            "active_dpi_stage": "Active DPI stage",
            "dpi_stages": "DPI stages",
        }
        changes = []
        for field in fields(MouseSettings):
            if field.name not in labels:
                continue
            old = getattr(before, field.name)
            new = getattr(after, field.name)
            if old != new:
                changes.append(f"{labels[field.name]}: {old} -> {new}")
        return changes

    def load_diagnostic_preset(self, rate: int) -> None:
        if self.loaded is None:
            return
        if self.polling_combo.findData(rate) < 0:
            QMessageBox.information(
                self,
                APP_NAME,
                f"{rate} Hz is not available for this connection.",
            )
            return
        self._set_combo_data(self.polling_combo, rate)
        self.motion_sync.setChecked(False)
        self.ripple_control.setChecked(False)
        self.angle_snap.setChecked(False)
        self.tracking_20k.setChecked(False)
        self._append_log(
            f"Loaded the {rate} Hz diagnostic preset into the form. Nothing has been written."
        )

    def _snapshot_path(self, settings: MouseSettings) -> Path:
        if self.device is None:
            raise AkitsuError("No device selected")
        timestamp = datetime.now().strftime("%Y%m%d-%H%M%S")
        serial = self.device.info.serial or f"pid-{self.device.info.pid:04x}"
        folder = data_root() / "backups"
        folder.mkdir(parents=True, exist_ok=True)
        return folder / f"{timestamp}-{serial}-profile-{settings.profile}.json"

    def _write_snapshot(self, settings: MouseSettings) -> Path:
        if self.device is None:
            raise AkitsuError("No device selected")
        path = self._snapshot_path(settings)
        payload = {
            "created_at": datetime.now().astimezone().isoformat(),
            "device": {
                "pid": f"{self.device.info.pid:04x}",
                "serial": self.device.info.serial,
                "path": str(self.device.info.path),
            },
            "settings": settings.to_dict(),
        }
        path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
        return path

    def save_snapshot(self) -> None:
        if self.loaded is None:
            return
        path = self._write_snapshot(self.loaded)
        self._append_log(f"Saved snapshot {path.name}")
        QMessageBox.information(self, APP_NAME, f"Snapshot saved to:\n{path}")

    def _latest_snapshot(self) -> Path | None:
        if self.device is None:
            return None
        serial = self.device.info.serial or f"pid-{self.device.info.pid:04x}"
        backups = sorted((data_root() / "backups").glob(f"*-{serial}-profile-*.json"))
        return backups[-1] if backups else None

    @staticmethod
    def _settings_from_snapshot(path: Path) -> MouseSettings:
        payload = json.loads(path.read_text(encoding="utf-8"))
        return MouseSettings(**payload["settings"])

    def apply_changes(self) -> None:
        if self.device is None or self.loaded is None or self.busy:
            return
        desired = self.collect_settings()
        changes = self._differences(self.loaded, desired)
        if not changes:
            QMessageBox.information(self, APP_NAME, "The form matches the device.")
            return

        detail = "\n".join(f"• {change}" for change in changes)
        answer = QMessageBox.question(
            self,
            "Apply mouse settings?",
            "The app will save the current profile, write only the listed changes, "
            f"and read them back.\n\n{detail}",
        )
        if answer != QMessageBox.StandardButton.Yes:
            return

        device = self.device

        def write() -> tuple[MouseSettings, Path, str]:
            before = device.read_settings(desired.profile)
            backup = self._write_snapshot(before)
            try:
                result = device.apply_settings(desired)
                return result, backup, ""
            except Exception as original:
                rollback_error = ""
                try:
                    device.apply_settings(before)
                except Exception as rollback:
                    rollback_error = str(rollback)
                if rollback_error:
                    raise AkitsuError(
                        f"Write failed: {original}\nRollback also failed: {rollback_error}\n"
                        f"Snapshot: {backup}"
                    ) from original
                raise AkitsuError(
                    f"Write failed and the previous snapshot was restored: {original}"
                ) from original

        def written(result: object) -> None:
            settings, backup, _rollback = result
            assert isinstance(settings, MouseSettings)
            self._settings_loaded(settings)
            self._append_log(f"Verified changes. Backup: {backup.name}")
            QMessageBox.information(
                self,
                APP_NAME,
                "Changes were written and verified by reading them back.",
            )

        self._run_task("Writing and verifying", write, written)

    def restore_latest(self) -> None:
        if self.device is None or self.busy:
            return
        path = self._latest_snapshot()
        if path is None:
            QMessageBox.information(self, APP_NAME, "No snapshots exist for this device.")
            return
        settings = self._settings_from_snapshot(path)
        answer = QMessageBox.question(
            self,
            "Restore snapshot?",
            f"Restore profile {settings.profile} from {path.name}?",
        )
        if answer != QMessageBox.StandardButton.Yes:
            return

        self.profile_combo.blockSignals(True)
        self.profile_combo.setCurrentIndex(settings.profile - 1)
        self.profile_combo.blockSignals(False)
        device = self.device

        def restore() -> tuple[MouseSettings, Path]:
            current = device.read_settings(settings.profile)
            current_backup = self._write_snapshot(current)
            restored = device.apply_settings(settings)
            return restored, current_backup

        def restored(result: object) -> None:
            restored_settings, current_backup = result
            assert isinstance(restored_settings, MouseSettings)
            self._settings_loaded(restored_settings)
            self._append_log(
                f"Restored {path.name}. Previous state saved as {current_backup.name}"
            )

        self._run_task("Restoring snapshot", restore, restored)

    def make_active_profile(self) -> None:
        if self.device is None or self.loaded is None or self.busy:
            return
        profile = int(self.profile_combo.currentData())
        answer = QMessageBox.question(
            self,
            "Change active profile?",
            f"Make profile {profile} active on the mouse?",
        )
        if answer != QMessageBox.StandardButton.Yes:
            return

        device = self.device

        def change() -> int:
            device.set_active_profile(profile)
            return profile

        def changed(result: object) -> None:
            self._set_status(f"Profile {result} active", True)
            self._append_log(f"Profile {result} is now active")

        self._run_task("Changing active profile", change, changed)

    def closeEvent(self, event: QCloseEvent) -> None:
        if self.busy:
            QMessageBox.warning(self, APP_NAME, "Wait for the device operation to finish.")
            event.ignore()
            return
        if self.device is not None:
            self.device.close()
        self.executor.shutdown(wait=False, cancel_futures=True)
        event.accept()


def main() -> int:
    app = QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    app.setOrganizationName("Local")
    app.setStyleSheet(STYLE)
    window = MainWindow()
    window.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
