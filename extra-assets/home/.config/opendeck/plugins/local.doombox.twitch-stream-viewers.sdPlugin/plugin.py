#!/etc/doombox-streaming/python
import argparse
import asyncio
import base64
from dataclasses import dataclass
import json
from pathlib import Path
import time
from xml.sax.saxutils import escape

from aiohttp import ClientError, ClientSession, ClientTimeout, WSMsgType


ACTION = "local.doombox.twitch-stream-viewers.count"
SETTINGS = Path.home() / ".config/opendeck/settings/xyz.enfalion.twitchviewer.sdPlugin.json"
VALIDATE = "https://id.twitch.tv/oauth2/validate"
STREAMS = "https://api.twitch.tv/helix/streams"
POLL_SECONDS = 30


@dataclass(frozen=True)
class Display:
    label: str
    count: int | None = None


OFFLINE = Display("Offline")
SIGN_IN = Display("Sign in to Twitch")
UNAVAILABLE = Display("Unavailable")


def parse_streams(response, channel_id):
    streams = response["data"]
    if not isinstance(streams, list):
        raise ValueError("Invalid Twitch stream data.")
    if not streams:
        return OFFLINE

    stream = next((row for row in streams if row["user_id"] == channel_id), None)
    if stream is None or stream["type"] != "live":
        raise ValueError("Twitch returned an unexpected stream.")
    count = stream["viewer_count"]
    if type(count) is not int or count < 0:
        raise ValueError("Twitch returned an invalid viewer count.")
    return Display("Live", count)


class TwitchViewer:
    def __init__(self, client):
        self.client = client
        self.token = None
        self.identity = None
        self.validate_after = 0

    async def read(self, channel_id):
        try:
            settings = json.loads(SETTINGS.read_text())
            token = settings.get("accessToken")
        except FileNotFoundError:
            return SIGN_IN
        except (OSError, ValueError, AttributeError):
            return UNAVAILABLE
        if not isinstance(token, str) or not token:
            self.token = self.identity = None
            return SIGN_IN

        try:
            now = time.monotonic()
            if token != self.token or self.identity is None or now >= self.validate_after:
                async with self.client.get(VALIDATE, headers={"Authorization": f"OAuth {token}"}, allow_redirects=False) as response:
                    if response.status == 401:
                        self.token = self.identity = None
                        return SIGN_IN
                    if response.status != 200:
                        return UNAVAILABLE
                    identity = await response.json()
                if not identity.get("user_id") or not identity.get("client_id"):
                    return SIGN_IN
                self.token, self.identity = token, identity
                self.validate_after = now + min(45 * 60, int(identity["expires_in"]))

            target = channel_id or self.identity["user_id"]
            headers = {"Authorization": f"Bearer {token}", "Client-Id": self.identity["client_id"]}
            async with self.client.get(STREAMS, headers=headers, params={"user_id": target}, allow_redirects=False) as response:
                if response.status == 401:
                    self.token = self.identity = None
                    return SIGN_IN
                if response.status != 200:
                    return UNAVAILABLE
                return parse_streams(await response.json(), target)
        except (ClientError, TimeoutError, ValueError, KeyError, TypeError, AttributeError):
            return UNAVAILABLE


def draw(display):
    if display.count is None:
        label = "Sign in" if display == SIGN_IN else display.label
        size = 22 if display == UNAVAILABLE else 29
        text = f'<text x="72" y="38" fill="#bd9bff" font-size="17" font-weight="600">Twitch</text>'
        text += f'<text x="72" y="84" fill="#e4ddef" font-size="{size}" font-weight="700">{escape(label)}</text>'
    else:
        number = f"{display.count:,}"
        size = min(64, int(182 / len(number)))
        text = f'''<circle cx="44" cy="29" r="4" fill="#ef6e9d"/>
          <text x="77" y="35" fill="#efb4d3" font-size="17" font-weight="700">LIVE</text>
          <text x="72" y="94" fill="#fff" font-size="{size}" font-weight="700">{number}</text>
          <text x="72" y="120" fill="#d8c3f5" font-size="17">{'viewer' if display.count == 1 else 'viewers'}</text>'''
    return f'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 144 144">
      <rect width="144" height="144" rx="12" fill="#16101f"/>
      <g text-anchor="middle" font-family="sans-serif">{text}</g>
    </svg>'''


async def monitor(socket, viewer, visible, changed):
    while True:
        if not visible:
            await changed.wait()
        changed.clear()
        if not visible:
            continue

        for channel in {entry[0] for entry in visible.values()}:
            display = await viewer.read(channel)
            for context, (current_channel, previous) in list(visible.items()):
                if current_channel != channel or previous == display:
                    continue
                image = "data:image/svg+xml;base64," + base64.b64encode(draw(display).encode()).decode("ascii")
                await socket.send_json({"event": "setImage", "context": context, "payload": {"image": image}})
                if visible.get(context) == (current_channel, previous):
                    visible[context] = (channel, display)
                if previous is None:
                    print(f"Twitch Viewers key initialized: {display.label}.", flush=True)

        try:
            await asyncio.wait_for(changed.wait(), timeout=POLL_SECONDS)
        except TimeoutError:
            pass


async def main(args):
    visible = {}
    changed = asyncio.Event()
    async with ClientSession(timeout=ClientTimeout(total=8)) as client:
        viewer = TwitchViewer(client)
        async with client.ws_connect(f"http://127.0.0.1:{args.port}") as socket:
            await socket.send_json({"event": args.registerEvent, "uuid": args.pluginUUID})
            async with asyncio.TaskGroup() as tasks:
                watcher = tasks.create_task(monitor(socket, viewer, visible, changed))
                try:
                    async for message in socket:
                        if message.type != WSMsgType.TEXT:
                            continue
                        event = message.json()
                        if event.get("action") != ACTION:
                            continue
                        context = event["context"]
                        if event["event"] in ("willAppear", "didReceiveSettings"):
                            settings = event.get("payload", {}).get("settings", {})
                            visible[context] = (str(settings.get("channelId") or ""), None)
                            changed.set()
                        elif event["event"] == "willDisappear":
                            visible.pop(context, None)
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
