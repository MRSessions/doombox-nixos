#!/etc/doombox-streaming/python
"""Publish the local FiiO player feed on the desktop MPRIS bus."""
from hashlib import sha256
import json
import re
from urllib.request import ProxyHandler, build_opener

from gi.repository import Gio, GLib


BUS_NAME = "org.mpris.MediaPlayer2.fiio"
OBJECT_PATH = "/org/mpris/MediaPlayer2"
ROOT_INTERFACE = "org.mpris.MediaPlayer2"
PLAYER_INTERFACE = ROOT_INTERFACE + ".Player"
BASE_URL = "http://127.0.0.1:18765"
ARTWORK_PATH = re.compile(r"/art/[0-9a-f]{20}\.jpg")
HTTP = build_opener(ProxyHandler({}))
PLAYBACK_STATUS = {"playing": "Playing", "paused": "Paused", "buffering": "Paused"}
FALSE = GLib.Variant("b", False)
ONE = GLib.Variant("d", 1.0)
ROOT_PROPERTIES = {
    "Identity": GLib.Variant("s", "FiiO M21"),
    "CanQuit": FALSE,
    "CanRaise": FALSE,
    "HasTrackList": FALSE,
    "SupportedUriSchemes": GLib.Variant("as", []),
    "SupportedMimeTypes": GLib.Variant("as", []),
}
PLAYER_PROPERTIES = {
    "PlaybackStatus": GLib.Variant("s", "Stopped"),
    "Metadata": GLib.Variant("a{sv}", {}),
    "Rate": ONE,
    "MinimumRate": ONE,
    "MaximumRate": ONE,
    "Volume": ONE,
    "Position": GLib.Variant("x", 0),
    "CanControl": FALSE,
    "CanGoNext": FALSE,
    "CanGoPrevious": FALSE,
    "CanPlay": FALSE,
    "CanPause": FALSE,
    "CanSeek": FALSE,
}


def read_feed():
    try:
        with HTTP.open(BASE_URL + "/state", timeout=0.6) as response:
            sample = json.loads(response.read(16_384))
    except (OSError, ValueError):
        return {}
    return sample if isinstance(sample, dict) else {}


def track_properties(sample):
    title = sample.get("title") or ""
    status = PLAYBACK_STATUS.get(sample.get("status"), "Stopped")
    metadata = {}
    if title and status != "Stopped":
        artist = sample.get("artist") or ""
        album = sample.get("album") or ""
        track_key = json.dumps([title, artist, album]).encode()
        track_path = OBJECT_PATH + "/track/t" + sha256(track_key).hexdigest()
        metadata = {
            "mpris:trackid": GLib.Variant("o", track_path),
            "xesam:title": GLib.Variant("s", title),
            "xesam:artist": GLib.Variant("as", [artist] if artist else []),
            "xesam:album": GLib.Variant("s", album),
        }
        artwork = sample.get("artwork") or ""
        if ARTWORK_PATH.fullmatch(artwork):
            metadata["mpris:artUrl"] = GLib.Variant("s", BASE_URL + artwork)
    else:
        status = "Stopped"

    return {
        "PlaybackStatus": GLib.Variant("s", status),
        "Metadata": GLib.Variant("a{sv}", metadata),
    }


def unsupported(_connection, _sender, _path, _interface, _method, _parameters, invocation):
    invocation.return_dbus_error("org.freedesktop.DBus.Error.NotSupported", "Read-only media feed")


def register_interface(connection, name, properties, methods):
    property_xml = "".join(
        f'<property name="{key}" type="{value.get_type_string()}" access="read"/>'
        for key, value in properties.items()
    )
    node = Gio.DBusNodeInfo.new_for_xml(
        f'<node><interface name="{name}">{methods}{property_xml}</interface></node>'
    )

    def get_property(_connection, _sender, _path, _interface, key):
        return properties[key]

    connection.register_object(OBJECT_PATH, node.interfaces[0], unsupported, get_property, None)


def main():
    connection = Gio.bus_get_sync(Gio.BusType.SESSION, None)
    player = dict(PLAYER_PROPERTIES)

    def refresh():
        current = track_properties(read_feed())
        changed = {key: value for key, value in current.items() if not value.equal(player[key])}
        if changed:
            player.update(changed)
            connection.emit_signal(
                None, OBJECT_PATH, "org.freedesktop.DBus.Properties", "PropertiesChanged",
                GLib.Variant("(sa{sv}as)", (PLAYER_INTERFACE, changed, [])),
            )
        return GLib.SOURCE_CONTINUE

    player.update(track_properties(read_feed()))
    register_interface(connection, ROOT_INTERFACE, ROOT_PROPERTIES, '<method name="Raise"/><method name="Quit"/>')
    register_interface(connection, PLAYER_INTERFACE, player, """
        <method name="Next"/>
        <method name="Previous"/>
        <method name="Pause"/>
        <method name="PlayPause"/>
        <method name="Stop"/>
        <method name="Play"/>
        <method name="Seek"><arg name="Offset" type="x" direction="in"/></method>
        <method name="SetPosition">
            <arg name="TrackId" type="o" direction="in"/>
            <arg name="Position" type="x" direction="in"/>
        </method>
        <method name="OpenUri"><arg name="Uri" type="s" direction="in"/></method>
        <signal name="Seeked"><arg name="Position" type="x"/></signal>
    """)
    reply = connection.call_sync(
        "org.freedesktop.DBus", "/org/freedesktop/DBus", "org.freedesktop.DBus", "RequestName",
        GLib.Variant("(su)", (BUS_NAME, 4)), GLib.VariantType.new("(u)"),
        Gio.DBusCallFlags.NONE, 2000, None,
    )
    if reply.unpack() != (1,):
        raise RuntimeError(f"Could not own {BUS_NAME}")

    GLib.timeout_add_seconds(1, refresh)
    GLib.MainLoop().run()


if __name__ == "__main__":
    main()
