#!/etc/doombox-streaming/python
"""Serve the FiiO M21's active media session to a local OBS Browser Source."""
import asyncio
from base64 import b64decode
from contextlib import suppress
from hashlib import sha256
import json
from pathlib import Path
import runpy
import socket
import subprocess

from aiohttp import web


ROOT = Path(__file__).resolve().parent
PORT = 18765
HOST = f"127.0.0.1:{PORT}"
MAX_COVER = 192 * 1024
HELPER = runpy.run_path(str(Path.home() / ".local/bin/fiio-media"))
ADB = HELPER["adb"]


class MediaFeed:
    def __init__(self):
        self.jar = ROOT / "now-playing.jar"
        self.checksum = sha256(self.jar.read_bytes()).hexdigest()
        self.remote = f"/data/local/tmp/doombox-fiio-overlay-{self.checksum[:16]}.jar"
        self.clear("offline")

    def clear(self, status):
        self.track = ()
        self.cover = b""
        self.state = {"status": status}

    def update(self, line):
        sample = json.loads(line)
        status = sample["status"]
        if status not in ("playing", "paused", "buffering") or not sample.get("title"):
            self.clear("idle")
            return

        track = tuple(" ".join(sample[name].split())[:500] for name in ("title", "artist", "album"))
        if track != self.track:
            self.clear(status)
            self.track = track

        artwork = self.state.get("artwork", "")
        if data := sample.get("cover"):
            cover = b64decode(data, validate=True)
            if len(cover) <= MAX_COVER and cover.startswith(b"\xff\xd8\xff"):
                self.cover = cover
                artwork = f"/art/{sha256(cover).hexdigest()[:20]}.jpg"

        title, artist, album = track
        self.state = {"status": status, "title": title, "artist": artist,
                      "album": album, "artwork": artwork}

    def prepare_device(self):
        # Let the existing FiiO USB service own the shared ADB server and scrcpy lifetime.
        with socket.create_connection(("127.0.0.1", 5037), timeout=1):
            pass
        transport = HELPER["fiio_transport"](ADB("devices", "-l"))
        target = ("-t", transport)
        if ADB(*target, "shell", "getprop", "ro.product.model").strip() != "FiiO M21":
            raise RuntimeError("Selected USB transport is no longer the FiiO M21.")
        try:
            matches = ADB(*target, "shell", "sha256sum", self.remote).split()[0] == self.checksum
        except (IndexError, subprocess.CalledProcessError):
            matches = False
        if not matches:
            ADB(*target, "shell", "rm", "-f", self.remote)
            ADB(*target, "push", str(self.jar), self.remote)
        ADB(*target, "shell", "chmod", "0444", self.remote)
        return target

    async def watch(self):
        while True:
            process = None
            try:
                target = await asyncio.to_thread(self.prepare_device)
                process = await asyncio.create_subprocess_exec(
                    "/run/current-system/sw/bin/adb", *target, "shell", "-T",
                    f"CLASSPATH={self.remote} exec app_process /system/bin NowPlaying",
                    stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL,
                    limit=2 * MAX_COVER,
                )
                line = await asyncio.wait_for(process.stdout.readline(), 8)
                while line:
                    self.update(line)
                    line = await asyncio.wait_for(process.stdout.readline(), 5)
            except (OSError, RuntimeError, TypeError, ValueError, KeyError, subprocess.SubprocessError):
                pass
            finally:
                self.clear("offline")
                if process is not None and process.returncode is None:
                    with suppress(ProcessLookupError):
                        process.kill()
                    await process.wait()
            await asyncio.sleep(3)


feed = MediaFeed()


@web.middleware
async def local_only(request, handler):
    if request.host != HOST:
        raise web.HTTPForbidden()
    response = await handler(request)
    response.headers["Content-Security-Policy"] = "default-src 'self'; frame-ancestors 'none'"
    response.headers["X-Content-Type-Options"] = "nosniff"
    return response


async def state(_request):
    return web.json_response(feed.state, headers={"Cache-Control": "no-store"})


async def artwork(request):
    if request.path != feed.state.get("artwork") or not feed.cover:
        raise web.HTTPNotFound()
    return web.Response(body=feed.cover, content_type="image/jpeg",
                        headers={"Cache-Control": "private, max-age=3600"})


async def asset(request):
    name = request.path[1:] or "index.html"
    return web.FileResponse(ROOT / name, headers={"Cache-Control": "no-cache"})


async def media_feed(_app):
    task = asyncio.create_task(feed.watch())
    try:
        yield
    finally:
        task.cancel()
        with suppress(asyncio.CancelledError):
            await task


if __name__ == "__main__":
    app = web.Application(middlewares=[local_only])
    app.add_routes([web.get("/", asset), web.get("/overlay.css", asset), web.get("/overlay.js", asset),
                    web.get("/state", state), web.get("/art/{file}", artwork)])
    app.cleanup_ctx.append(media_feed)
    web.run_app(app, host="127.0.0.1", port=PORT, access_log=None)
