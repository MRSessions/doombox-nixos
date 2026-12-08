#!/etc/doombox-streaming/python
import argparse
import asyncio
import base64
from datetime import datetime

from aiohttp import ClientSession, WSMsgType


ACTION = "local.doombox.clock.time"


def clock_label(moment):
    return f"{moment.hour % 12 or 12}:{moment.minute:02}", "AM" if moment.hour < 12 else "PM"


def draw(label):
    time, period = label
    return f'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 144 144">
      <rect width="144" height="144" rx="12" fill="#151a23"/>
      <g text-anchor="middle" font-family="sans-serif" font-weight="700">
        <text x="72" y="81" fill="#f4f7fd" font-size="42">{time}</text>
        <text x="72" y="110" fill="#a8c7f0" font-size="20">{period}</text>
      </g>
    </svg>'''


async def tick(socket, visible, changed):
    while True:
        if not visible:
            await changed.wait()
        changed.clear()

        label = clock_label(datetime.now())
        for context, previous in list(visible.items()):
            if context not in visible or previous == label:
                continue
            image = "data:image/svg+xml;base64," + base64.b64encode(draw(label).encode()).decode("ascii")
            await socket.send_json({"event": "setImage", "context": context, "payload": {"image": image}})
            if context in visible and visible[context] == previous:
                visible[context] = label
            if previous is None:
                print(f"Current Time key initialized: {' '.join(label)}.", flush=True)

        try:
            await asyncio.wait_for(changed.wait(), timeout=1 if visible else None)
        except TimeoutError:
            pass


async def main(args):
    visible = {}
    changed = asyncio.Event()
    async with ClientSession() as client:
        async with client.ws_connect(f"http://127.0.0.1:{args.port}") as socket:
            await socket.send_json({"event": args.registerEvent, "uuid": args.pluginUUID})
            async with asyncio.TaskGroup() as tasks:
                clock = tasks.create_task(tick(socket, visible, changed))
                try:
                    async for message in socket:
                        if message.type != WSMsgType.TEXT:
                            continue
                        event = message.json()
                        if event.get("action") != ACTION:
                            continue
                        context = event["context"]
                        if event["event"] == "willAppear":
                            visible[context] = None
                            changed.set()
                        elif event["event"] == "willDisappear":
                            visible.pop(context, None)
                            changed.set()
                finally:
                    clock.cancel()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("-port", type=int, required=True)
    parser.add_argument("-pluginUUID", required=True)
    parser.add_argument("-registerEvent", required=True)
    parser.add_argument("-info")
    asyncio.run(main(parser.parse_args()))
