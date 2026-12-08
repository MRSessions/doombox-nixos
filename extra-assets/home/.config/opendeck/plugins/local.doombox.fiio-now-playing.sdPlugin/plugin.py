#!/etc/doombox-streaming/python
import argparse
import asyncio
import base64
from dataclasses import dataclass
from enum import IntEnum
from io import BytesIO
from pathlib import Path
import re
import runpy
import subprocess

from aiohttp import ClientSession, WSMsgType
import cairo
import gi
from obs_mixer import ObsMixer

gi.require_version("Pango", "1.0")
gi.require_version("PangoCairo", "1.0")
gi.require_foreign("cairo")
from gi.repository import Pango, PangoCairo


ACTION = "local.doombox.fiio-now-playing.display"
PLAYBACK_ACTION = "local.doombox.fiio-now-playing.playpause"
SESSION_HEADER = re.compile(r"^ {4}(.+ \(userId=\d+\))\s*$", re.MULTILINE)
MEDIA_HELPER = Path.home() / ".local/bin/fiio-media"
HELPER = runpy.run_path(str(MEDIA_HELPER))


@dataclass(frozen=True)
class Track:
    title: str
    detail: str = ""
    package: str = ""


def now_playing(dump):
    target = re.search(r"^\s*Media button session is (.+)$", dump, re.MULTILINE)
    parts = SESSION_HEADER.split(dump)
    playing = []
    has_playing_session = False
    for header, session in zip(parts[1::2], parts[2::2], strict=True):
        package = re.search(r"^\s*package=(\S+)\s*$", session, re.MULTILINE)
        if package is None or not re.search(r"^\s*state=PlaybackState \{state=3,", session, re.MULTILINE):
            continue
        if not re.search(r"^\s*active=true\s*$", session, re.MULTILINE):
            continue

        has_playing_session = True
        metadata = re.search(r"^\s*metadata: size=\d+, description=(.*)$", session, re.MULTILINE)
        if metadata is None:
            continue
        # Android prints a MediaDescription as display title, subtitle, and description.
        # Keep the full text when the player uses commas within its metadata.
        fields = [" ".join(field.split()) for field in metadata[1].rsplit(", ", 2)]
        fields = [field for field in fields if field and field != "null"]
        if fields:
            track = Track(fields[0], " · ".join(fields[1:]), package[1])
            if target and header.endswith(" " + target[1]):
                return track
            playing.append(track)

    if playing:
        return playing[0]
    return Track("No track info" if has_playing_session else "Nothing playing")


class ButtonState(IntEnum):
    PLAY = 0
    PAUSE = 1
    UNKNOWN = 2
    OFFLINE = 3


def playback_button_state(dump):
    # Match the same package, session tag and user that Android dispatches to.
    if re.search(r"^Global priority session is (?!null$).+", dump, re.MULTILINE):
        return ButtonState.UNKNOWN
    targets = re.findall(r"^ +Media button session is (.+)$", dump, re.MULTILINE)
    if len(targets) != 1 or targets[0] == "null":
        return ButtonState.UNKNOWN
    parts = SESSION_HEADER.split(dump)
    matches = [session for header, session in zip(parts[1::2], parts[2::2], strict=True)
               if header == targets[0] or header.endswith(" " + targets[0])]
    if len(matches) != 1 or not re.search(r"^ +active=true[ \t]*$", matches[0], re.MULTILINE):
        return ButtonState.UNKNOWN
    status = re.search(r"^ +state=PlaybackState \{state=(\d+),", matches[0], re.MULTILINE)
    if status is None:
        return ButtonState.UNKNOWN
    if status[1] == "3":
        return ButtonState.PAUSE
    if status[1] in ("1", "2"):
        return ButtonState.PLAY
    return ButtonState.UNKNOWN


def read_player():
    adb = HELPER["adb"]
    try:
        target = ("-t", HELPER["fiio_transport"](adb("devices", "-l")), "shell")
        if adb(*target, "getprop", "ro.product.model").strip() != "FiiO M21":
            return Track("FiiO offline"), ButtonState.OFFLINE
        dump = adb(*target, "dumpsys", "media_session")
        return now_playing(dump), playback_button_state(dump)
    except (OSError, RuntimeError, subprocess.SubprocessError):
        return Track("FiiO offline"), ButtonState.OFFLINE


# The driver fits this 200 x 100 canvas into the physical dial segment.
MINT = (117 / 255, 241 / 255, 183 / 255)
PAPER = (0.95, 0.98, 0.97)
SECONDARY = (0.73, 0.83, 0.80)
ALERT = (1.00, 0.59, 0.58)


def text_layout(context, value, size, width, lines=1, weight="Regular"):
    layout = PangoCairo.create_layout(context)
    font = Pango.FontDescription.from_string(f"Noto Sans {weight}")
    font.set_absolute_size(size * Pango.SCALE)
    layout.set_font_description(font)
    layout.set_width(width * Pango.SCALE)
    layout.set_height(-lines)
    layout.set_wrap(Pango.WrapMode.WORD_CHAR)
    layout.set_ellipsize(Pango.EllipsizeMode.END)
    layout.set_text(value, -1)
    return layout


def draw_text(context, layout, x, center_y, color):
    # Center the painted glyphs to allow for fallback fonts with different ascents.
    ink, _ = layout.get_pixel_extents()
    context.move_to(x, round(center_y - ink.height / 2 - ink.y))
    context.set_source_rgb(*color)
    PangoCairo.show_layout(context, layout)


def render(track, level):
    surface = cairo.ImageSurface(cairo.FORMAT_RGB24, 200, 100)
    context = cairo.Context(surface)

    body = cairo.LinearGradient(0, 0, 185, 100)
    body.add_color_stop_rgb(0, 0.13, 0.27, 0.24)
    body.add_color_stop_rgb(1, 0.06, 0.14, 0.13)
    context.set_source(body)
    context.paint()
    context.set_source_rgb(0.06, 0.14, 0.13)
    context.rectangle(0, 0, 200, 28)
    context.fill()
    context.set_source_rgb(0.17, 0.32, 0.30)
    context.rectangle(0, 27, 200, 1)
    context.fill()

    # Silhouette of the M21, with its display and round transport control.
    context.set_source_rgb(*MINT)
    context.rectangle(7, 4, 14, 19)
    context.fill()
    context.set_source_rgb(0.06, 0.14, 0.13)
    context.rectangle(9, 6, 10, 8)
    context.fill()
    context.arc(14, 18.5, 2.5, 0, 6.2832)
    context.fill()
    draw_text(context, text_layout(context, "FiiO", 16, 46, weight="Bold"), 27, 14, MINT)

    level_text = "OBS n/a"
    level_color = SECONDARY
    if level is not None:
        db, muted = level
        if muted:
            level_text = "OBS muted"
            level_color = ALERT
        else:
            displayed_db = 0.0 if abs(db) < 0.05 else db
            level_text = "OBS −∞ dB" if db == float("-inf") else f"OBS {displayed_db:.1f} dB"
            level_color = PAPER
    reading = text_layout(context, level_text, 14, 119, weight="Semi-Bold")
    draw_text(context, reading, 193 - reading.get_pixel_size()[0], 14, level_color)

    title_center = 51 if track.detail else 63
    title = text_layout(context, track.title, 23, 186, weight="Bold")
    if title.is_ellipsized():
        title = text_layout(context, track.title, 17, 186, lines=2, weight="Bold")
    color = SECONDARY if track.title == "FiiO offline" and not track.package else PAPER
    draw_text(context, title, 7, title_center, color)

    if track.detail:
        detail = text_layout(context, track.detail, 15, 186, weight="Medium")
        draw_text(context, detail, 7, 86, SECONDARY)

    output = BytesIO()
    surface.write_to_png(output)
    return output.getvalue()


async def monitor(socket, mixer, visible, buttons, changed):
    while True:
        if not (visible or buttons):
            await changed.wait()
        changed.clear()
        if not (visible or buttons):
            continue

        track, state = await asyncio.to_thread(read_player)
        for context, previous in list(buttons.items()):
            if context in buttons and previous != state:
                await socket.send_json({"event": "setState", "context": context, "payload": {"state": int(state)}})
                if context in buttons:
                    buttons[context] = state
                    print(f"Playback key {context}: {state.name}", flush=True)
        level = await mixer.level() if visible else None
        feedback = (track, level)
        waiting = [context for context, previous in visible.items() if previous != feedback]
        if waiting:
            image = "data:image/png;base64," + base64.b64encode(render(track, level)).decode("ascii")
            for context in waiting:
                if context in visible:
                    await socket.send_json({"event": "setFeedback", "context": context, "payload": {"display": image}})
                    if context in visible:
                        visible[context] = feedback
            print(f"Now Playing feedback sent ({track.package or track.title}, OBS level {level}).", flush=True)

        try:
            await asyncio.wait_for(changed.wait(), timeout=1 if buttons else 2)
        except TimeoutError:
            pass


async def toggle_playback(socket, context):
    try:
        process = await asyncio.create_subprocess_exec(
            str(MEDIA_HELPER), "play-pause", stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        if await process.wait() == 0:
            return
    except OSError:
        pass
    await socket.send_json({"event": "showAlert", "context": context})


async def main(args):
    visible = {}
    buttons = {}
    changed = asyncio.Event()
    async with ClientSession() as client:
        mixer = ObsMixer(client)
        async with client.ws_connect(f"http://127.0.0.1:{args.port}") as socket:
            await socket.send_json({"event": args.registerEvent, "uuid": args.pluginUUID})
            async with asyncio.TaskGroup() as tasks:
                watcher = tasks.create_task(monitor(socket, mixer, visible, buttons, changed))
                try:
                    async for message in socket:
                        if message.type != WSMsgType.TEXT:
                            continue
                        event = message.json()
                        action = event.get("action")
                        if action not in (ACTION, PLAYBACK_ACTION):
                            continue
                        context = event["context"]
                        contexts = buttons if action == PLAYBACK_ACTION else visible
                        if event["event"] == "willAppear":
                            contexts[context] = None
                            changed.set()
                        elif event["event"] == "willDisappear":
                            contexts.pop(context, None)
                            changed.set()
                        elif action == PLAYBACK_ACTION and context in buttons and event["event"] == "keyDown":
                            await toggle_playback(socket, context)
                            changed.set()
                        elif context in visible and event["event"] == "dialDown":
                            await mixer.set_volume_db(-30)
                            changed.set()
                        elif context in visible and event["event"] == "dialRotate":
                            ticks = event["payload"].get("ticks")
                            if type(ticks) is int and ticks:
                                await mixer.rotate(ticks)
                                changed.set()
                finally:
                    watcher.cancel()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("-port", type=int, required=True)
    parser.add_argument("-pluginUUID", required=True)
    parser.add_argument("-registerEvent", required=True)
    parser.add_argument("-info")
    asyncio.run(main(parser.parse_args()))
