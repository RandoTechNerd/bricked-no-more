"""Guided explorer for an unknown Bluetooth LE device.

One device at a time. It lists every service and characteristic with its
current value, listens to every notification, and lets you "try" a value on a
writable characteristic: it writes it, waits, and puts the original back,
reporting what was read back, any notifications, and whether the device
dropped the connection (often a restart command).

Writes are refused on the standard Bluetooth services and on firmware-update
(DFU) services, which are the ways to really brick a device.

  POST /api/explore/<address>/connect
  POST /api/explore/<address>/read   {"char"}
  POST /api/explore/<address>/try    {"char", "hex", "seconds"?}
  POST /api/explore/<address>/close
"""

import asyncio
import time

from aiohttp import web
from bleak import BleakClient, BleakScanner

HUB = None
norm_uuid = None

STD = "-0000-1000-8000-00805f9b34fb"
BLOCKED_SERVICES = {
    "00001800" + STD: "Generic Access (standard)",
    "00001801" + STD: "Generic Attribute (standard)",
    "0000180a" + STD: "Device Information (standard)",
    "0000180f" + STD: "Battery (standard)",
    "0000fe59" + STD: "Nordic firmware update (DFU)",
    "00001530-1212-efde-1523-785feabcd123": "Nordic legacy firmware update (DFU)",
    "0000fd5a" + STD: "Firmware update",
}
BLOCKED_CHAR_PREFIXES = ("8ec9000",)  # Nordic secure DFU control/packet points

DEVINFO = {"00002a29" + STD: "manufacturer", "00002a24" + STD: "model", "00002a26" + STD: "firmware",
           "00002a27" + STD: "hardware", "00002a28" + STD: "software", "00002a00" + STD: "device_name"}


def configure(hub, norm):
    global HUB, norm_uuid
    HUB, norm_uuid = hub, norm


def printable(b: bytes) -> str:
    return b.decode("ascii") if b and all(32 <= x < 127 for x in b) else ""


class Session:
    def __init__(self):
        self.address = None
        self.client = None
        self.disc = asyncio.Event()
        self.notes = []
        self.blocked_chars = {}
        self.lock = asyncio.Lock()

    async def close(self):
        if self.client:
            try:
                await self.client.disconnect()
            except Exception:  # noqa: BLE001
                pass
        self.client, self.address = None, None

    async def close_if(self, address):
        if self.address and self.address == address.upper():
            await self.close()

    def _note(self, ch, data):
        self.notes.append({"t": time.time(), "char": ch.uuid, "hex": bytes(data).hex()})
        del self.notes[:-200]

    async def connect(self, address):
        await self.close()
        dev = await BleakScanner.find_device_by_address(address, timeout=15)
        if dev is None:
            raise RuntimeError("device not found (is it powered, in range and not connected to a phone?)")
        self.disc = asyncio.Event()
        client = BleakClient(dev, disconnected_callback=lambda _c: self.disc.set(), timeout=20)
        await client.connect()
        self.client, self.address, self.notes = client, address.upper(), []
        info, services = {}, []
        self.blocked_chars = {}
        for s in client.services:
            blocked = BLOCKED_SERVICES.get(s.uuid.lower())
            chars = []
            for ch in s.characteristics:
                u = ch.uuid.lower()
                why = blocked or ("firmware update" if u.startswith(BLOCKED_CHAR_PREFIXES) else None)
                if why:
                    self.blocked_chars[u] = why
                row = {"uuid": u, "props": ch.properties, "blocked": why}
                if "read" in ch.properties:
                    try:
                        v = bytes(await client.read_gatt_char(ch))
                        row["hex"], row["text"] = v.hex(), printable(v)
                        if u in DEVINFO:
                            info[DEVINFO[u]] = printable(v) or v.hex()
                    except Exception as e:  # noqa: BLE001
                        row["error"] = str(e)
                if ("notify" in ch.properties or "indicate" in ch.properties) and not why:
                    try:
                        await client.start_notify(ch, self._note)
                        row["listening"] = True
                    except Exception:  # noqa: BLE001
                        pass
                chars.append(row)
            services.append({"uuid": s.uuid.lower(), "description": s.description, "blocked": blocked,
                             "characteristics": chars})
        custom = [s["uuid"] for s in services if not s["uuid"].endswith(STD)]
        return {"address": self.address, "info": info, "services": services, "custom_services": custom}

    def _check(self, address, char):
        if not self.client or not self.client.is_connected or self.address != address.upper():
            raise RuntimeError("not connected; press Connect first")
        u = norm_uuid(char)
        if u in self.blocked_chars:
            raise PermissionError(f"writes to {self.blocked_chars[u]} are blocked to protect the device")
        return u

    async def read(self, address, char):
        if not self.client or self.address != address.upper():
            raise RuntimeError("not connected; press Connect first")
        return bytes(await self.client.read_gatt_char(norm_uuid(char))).hex()

    async def try_value(self, address, char, hex_value, seconds):
        u = self._check(address, char)
        props = self.client.services.get_characteristic(u).properties
        new = bytes.fromhex(hex_value)
        async with self.lock:
            orig = bytes(await self.client.read_gatt_char(u)) if "read" in props else None
            mark = time.time()
            await self.client.write_gatt_char(u, new, response="write" in props)
            readback = None
            try:
                await asyncio.wait_for(self.disc.wait(), timeout=1.0)
            except asyncio.TimeoutError:
                if "read" in props:
                    readback = bytes(await self.client.read_gatt_char(u)).hex()
            if not self.disc.is_set():
                try:
                    await asyncio.wait_for(self.disc.wait(), timeout=max(1.0, seconds - 1))
                except asyncio.TimeoutError:
                    pass
            disconnected = self.disc.is_set()
            restored = None
            if not disconnected and orig is not None:
                await self.client.write_gatt_char(u, orig, response="write" in props)
                restored = bytes(await self.client.read_gatt_char(u)).hex()
        notes = [n for n in self.notes if n["t"] >= mark]
        if disconnected:
            self.client, self.address = None, None
        return {
            "char": u, "original": orig.hex() if orig is not None else None, "written": new.hex(),
            "readback": readback, "restored": restored, "disconnected": disconnected,
            "notifications": notes,
            "warning": ("The device dropped the connection right after this write. That usually means a "
                        "restart or reset command. Treat this characteristic as dangerous.") if disconnected else None,
        }


SESSION = Session()


def _guard(address):
    if HUB and any(d.address == address.upper() for d in HUB.devices.values()):
        raise PermissionError("this device is already added to the hub; remove it before exploring")


async def r_connect(req):
    a = req.match_info["address"]
    try:
        _guard(a)
        return web.json_response(await SESSION.connect(a))
    except Exception as e:  # noqa: BLE001
        return web.json_response({"error": str(e)}, status=409 if isinstance(e, PermissionError) else 503)


async def r_read(req):
    b = await req.json()
    try:
        return web.json_response({"hex": await SESSION.read(req.match_info["address"], b["char"])})
    except Exception as e:  # noqa: BLE001
        return web.json_response({"error": str(e)}, status=503)


async def r_try(req):
    b = await req.json()
    try:
        secs = max(2.0, min(float(b.get("seconds", 6)), 30.0))
        return web.json_response(await SESSION.try_value(req.match_info["address"], b["char"], b["hex"], secs))
    except PermissionError as e:
        return web.json_response({"error": str(e)}, status=403)
    except Exception as e:  # noqa: BLE001
        return web.json_response({"error": str(e)}, status=503)


async def r_close(_req):
    await SESSION.close()
    return web.json_response({"ok": True})


def routes():
    return [
        web.post("/api/explore/{address}/connect", r_connect),
        web.post("/api/explore/{address}/read", r_read),
        web.post("/api/explore/{address}/try", r_try),
        web.post("/api/explore/{address}/close", r_close),
    ]
