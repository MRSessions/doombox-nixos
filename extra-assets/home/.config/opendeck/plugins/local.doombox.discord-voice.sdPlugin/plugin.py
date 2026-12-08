#!/etc/doombox-streaming/python
import argparse
import asyncio
from pathlib import Path
import runpy

from aiohttp import ClientSession, WSMsgType


HELPER = Path.home() / ".local/bin/discord-voice-toggle"
ACTIONS = {
    "local.doombox.discord-voice.mute": ("mute", "Mute"),
    "local.doombox.discord-voice.deafen": ("deafen", "Deafen"),
}
UNAVAILABLE = 2


class VoiceControls:
    def __init__(self):
        helper = runpy.run_path(str(HELPER))
        self.find_control = helper["find_control"]
        self.atspi = helper["Atspi"]
        self.error = helper["GLib"].Error
        self.controls = {}

    def state(self, name):
        try:
            control = self.controls.get(name)
            if control is not None:
                control.clear_cache()
                states = control.get_state_set()
                if not states.contains(self.atspi.StateType.DEFUNCT):
                    return int(states.contains(self.atspi.StateType.CHECKED))

            control = self.find_control(name)
            if control is not None:
                self.controls[name] = control
                states = control.get_state_set()
                if not states.contains(self.atspi.StateType.DEFUNCT):
                    return int(states.contains(self.atspi.StateType.CHECKED))
        except (AttributeError, self.error):
            # Discord can close or refresh its accessibility tree between calls.
            pass

        self.controls.pop(name, None)
        return UNAVAILABLE


async def monitor(socket, controls, active, published, changed):
    while True:
        changed.clear()
        if active:
            states = {name: controls.state(name) for _, name in set(active.values())}
            for context, (_, name) in list(active.items()):
                state = states[name]
                if context in active and published.get(context) != state:
                    await socket.send_json({"event": "setState", "context": context, "payload": {"state": state}})
                    print(f"Discord {name} button state: {state}", flush=True)
                    published[context] = state

        try:
            await asyncio.wait_for(changed.wait(), timeout=0.75 if active else None)
        except TimeoutError:
            pass


async def main(args):
    controls = VoiceControls()
    active = {}
    published = {}
    changed = asyncio.Event()
    async with ClientSession() as session:
        async with session.ws_connect(f"http://127.0.0.1:{args.port}") as socket:
            await socket.send_json({"event": args.registerEvent, "uuid": args.pluginUUID})
            watcher = asyncio.create_task(monitor(socket, controls, active, published, changed))
            try:
                async for message in socket:
                    if message.type != WSMsgType.TEXT:
                        continue
                    event = message.json()
                    action = ACTIONS.get(event.get("action"))
                    if action is None:
                        continue
                    context = event["context"]
                    match event["event"]:
                        case "willAppear":
                            active[context] = action
                            published.pop(context, None)
                            changed.set()
                        case "willDisappear":
                            active.pop(context, None)
                            published.pop(context, None)
                            changed.set()
                        case "keyDown" if context in active:
                            toggle = await asyncio.create_subprocess_exec(str(HELPER), action[0])
                            await toggle.wait()
                            changed.set()
            finally:
                watcher.cancel()
                await asyncio.gather(watcher, return_exceptions=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("-port", type=int, required=True)
    parser.add_argument("-pluginUUID", required=True)
    parser.add_argument("-registerEvent", required=True)
    parser.add_argument("-info")
    asyncio.run(main(parser.parse_args()))
