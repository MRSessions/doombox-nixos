import asyncio
import base64
import hashlib
import json
from pathlib import Path

from aiohttp import ClientError, ClientWSTimeout, WSMsgType


SOURCE = {"inputName": "Music (FiiO USB)"}
CONNECTION = Path.home() / ".config/opendeck/settings/de.felitendo.obs-tools.sdPlugin.json"


class ObsRequestError(Exception):
    pass


def obs_hash(value):
    return base64.b64encode(hashlib.sha256(value.encode()).digest()).decode("ascii")


class ObsMixer:
    def __init__(self, client):
        self.client = client
        self.socket = None
        self.lock = asyncio.Lock()
        self.next_id = 0

    async def connect(self):
        settings = json.loads(CONNECTION.read_text())
        if settings.get("host") != "127.0.0.1":
            raise OSError("OBS Tools is not configured for the local OBS instance.")
        self.socket = await self.client.ws_connect(
            f"ws://127.0.0.1:{int(settings['port'])}",
            timeout=ClientWSTimeout(ws_receive=1.2, ws_close=0.3),
        )
        message = await self.receive(0)
        identify = {"rpcVersion": 1, "eventSubscriptions": 0}
        if auth := message.get("authentication"):
            secret = obs_hash(settings["password"] + auth["salt"])
            identify["authentication"] = obs_hash(secret + auth["challenge"])
        await self.socket.send_json({"op": 1, "d": identify})
        await self.receive(2)

    async def receive(self, opcode):
        message = await self.socket.receive()
        if message.type != WSMsgType.TEXT:
            raise OSError("OBS WebSocket closed.")
        packet = message.json()
        if packet.get("op") != opcode:
            raise OSError("Unexpected OBS WebSocket response.")
        return packet["d"]

    async def request(self, name, data):
        self.next_id += 1
        request_id = str(self.next_id)
        await self.socket.send_json({"op": 6, "d": {
            "requestType": name,
            "requestId": request_id,
            "requestData": data,
        }})
        response = await self.receive(7)
        if response["requestId"] != request_id:
            raise OSError("Mismatched OBS WebSocket response.")
        if not response["requestStatus"]["result"]:
            raise ObsRequestError(response["requestStatus"]["code"])
        return response.get("responseData", {})

    async def run(self, operation, *, reconnect=False):
        async with self.lock:
            try:
                async with asyncio.timeout(2.5):
                    if self.socket is None or self.socket.closed:
                        if not reconnect:
                            return None
                        await self.connect()
                    return await operation()
            except ObsRequestError:
                return None
            except (ClientError, OSError, TimeoutError, ValueError, KeyError, TypeError):
                if self.socket is not None:
                    await self.socket.close()
                    self.socket = None
                return None

    async def level(self):
        async def read():
            volume = await self.request("GetInputVolume", SOURCE)
            mute = await self.request("GetInputMute", SOURCE)
            db = float(volume["inputVolumeDb"]) if volume["inputVolumeMul"] else float("-inf")
            return db, mute["inputMuted"]

        return await self.run(read, reconnect=True)

    async def rotate(self, ticks):
        async def update():
            volume = await self.request("GetInputVolume", SOURCE)
            db = max(-100, volume["inputVolumeDb"]) if volume["inputVolumeMul"] else -100
            next_db = round(max(-100, min(0, db + ticks)), 5)
            level = {"inputVolumeMul": 0} if next_db == -100 else {"inputVolumeDb": next_db}
            return await self.request("SetInputVolume", {**SOURCE, **level})

        return await self.run(update)

    async def set_volume_db(self, db):
        return await self.run(
            lambda: self.request("SetInputVolume", {**SOURCE, "inputVolumeDb": db}),
            reconnect=True,
        )
