"""Bricked No More hub.

Keeps Bluetooth LE connections to abandoned ("bricked") smart devices, using a
driver file per device type, and serves a web page plus a JSON API.

  GET    /                                  dashboard (your devices, find devices)
  GET    /explorer.html?address=..          guided explorer for an unknown device
  GET    /api/devices                       your devices and their channel states
  POST   /api/devices                       {"address", "driver", "name"?} add one
  DELETE /api/devices/<id>                  remove one
  POST   /api/devices/<id>/<channel>/<on|off|toggle>
  GET    /api/events                        server-sent events, one device per message
  POST   /api/scan                          {"seconds"?} nearby Bluetooth devices
  GET    /api/drivers                       known drivers
  POST   /api/drivers                       save a driver made with the explorer
  POST   /api/explore/<address>/connect|read|try|close   explorer (see explorer.py)

Run:  python bnm_hub.py      (settings: data/config.json)
"""

import asyncio
import json
import logging
import re
import time
from pathlib import Path

from aiohttp import web
from bleak import BleakClient, BleakScanner

import explorer

HERE = Path(__file__).resolve().parent
DATA = HERE / "data"
BUILTIN_DRIVERS = HERE / "drivers"
USER_DRIVERS = DATA / "drivers"
DEVICES_FILE = DATA / "devices.json"

CONFIG = {"host": "0.0.0.0", "port": 8765, "poll_seconds": 30}

log = logging.getLogger("bnm")


def norm_uuid(u: str) -> str:
    u = u.lower()
    if re.fullmatch(r"[0-9a-f]{4}", u):
        return f"0000{u}-0000-1000-8000-00805f9b34fb"
    return u


def is_on(data: bytes, on_hex: str) -> bool:
    return bytes(data).hex().startswith(on_hex.lower())


# ---------------------------------------------------------------- drivers --
DRIVERS: dict = {}


def load_drivers():
    DRIVERS.clear()
    for folder, source in ((BUILTIN_DRIVERS, "built-in"), (USER_DRIVERS, "yours")):
        if not folder.exists():
            continue
        for f in sorted(folder.glob("*.json")):
            try:
                d = json.loads(f.read_text(encoding="utf-8"))
                d["_source"] = source
                DRIVERS[d["id"]] = d
            except Exception as e:  # noqa: BLE001
                log.error("bad driver %s: %s", f.name, e)
    log.info("drivers: %s", ", ".join(DRIVERS) or "none")


def match_driver(service_uuids, name):
    uu = {norm_uuid(u) for u in service_uuids or []}
    for d in DRIVERS.values():
        m = d.get("match", {})
        if uu & {norm_uuid(u) for u in m.get("service_uuids", [])}:
            return d
        rx = m.get("name_regex")
        if rx and name and re.search(rx, name):
            return d
    return None


# ---------------------------------------------------------------- devices --
class Device:
    def __init__(self, hub, dev_id, address, driver, name):
        self.hub, self.id, self.address, self.driver, self.name = hub, dev_id, address.upper(), driver, name
        self.client = None
        self.lock = asyncio.Lock()
        self.connected_evt = asyncio.Event()
        self.connected = False
        self.error = None
        self.values = {ch["key"]: None for ch in driver["channels"]}
        self.updated = None
        self.task = None

    def snapshot(self):
        return {
            "id": self.id, "name": self.name, "address": self.address,
            "driver": self.driver["id"], "driver_name": self.driver["name"],
            "connected": self.connected, "error": self.error, "updated": self.updated,
            "channels": [{"key": c["key"], "name": c["name"], "kind": c.get("kind", "plug"),
                          "on": self.values[c["key"]]} for c in self.driver["channels"]],
        }

    def _changed(self):
        self.updated = time.time()
        self.hub.broadcast(self.snapshot())

    def _set_values(self, **kw):
        if any(self.values.get(k) != v for k, v in kw.items()):
            self.values.update(kw)
            self._changed()

    def _set_conn(self, ok, error=None):
        if ok != self.connected or error != self.error:
            self.connected, self.error = ok, error
            self._changed()

    def start(self):
        self.task = asyncio.create_task(self.run())

    async def stop(self):
        if self.task:
            self.task.cancel()
        if self.client:
            try:
                await self.client.disconnect()
            except Exception:  # noqa: BLE001
                pass

    async def run(self):
        delay = 2
        while True:
            try:
                await self._connect_once()
                delay = 2
                await self._stay_connected()
                self._set_conn(False, "disconnected")
            except asyncio.CancelledError:
                raise
            except Exception as e:  # noqa: BLE001
                log.warning("%s: %s", self.id, e)
                self._set_conn(False, str(e))
            self.connected_evt.clear()
            await asyncio.sleep(delay)
            delay = min(delay * 2, 30)

    async def _connect_once(self):
        dev = await BleakScanner.find_device_by_address(self.address, timeout=15)
        if dev is None:
            raise RuntimeError("not found (is it powered and in range?)")
        self._disc = asyncio.Event()
        client = BleakClient(dev, disconnected_callback=lambda _c: self._disc.set(), timeout=20)
        await client.connect()
        self.client = client
        for ch in self.driver["channels"]:
            if ch.get("notify"):
                await client.start_notify(norm_uuid(ch["notify"]), self._notify_cb(ch))
        await self._read_all()
        self._set_conn(True)
        self.connected_evt.set()
        log.info("%s connected %s", self.id, self.values)

    def _notify_cb(self, ch):
        def cb(_c, data):
            self._set_values(**{ch["key"]: is_on(data, ch.get("notify_on", ch["on"]))})
        return cb

    async def _read_all(self):
        vals = {}
        for ch in self.driver["channels"]:
            v = await self.client.read_gatt_char(norm_uuid(ch.get("read", ch["write"])))
            vals[ch["key"]] = is_on(v, ch.get("read_on", ch["on"]))
        self._set_values(**vals)

    async def _stay_connected(self):
        while not self._disc.is_set():
            try:
                await asyncio.wait_for(self._disc.wait(), timeout=CONFIG["poll_seconds"])
            except asyncio.TimeoutError:
                async with self.lock:
                    await self._read_all()

    async def set(self, key, on):
        ch = next((c for c in self.driver["channels"] if c["key"] == key), None)
        if ch is None:
            raise KeyError(key)
        try:
            await asyncio.wait_for(self.connected_evt.wait(), timeout=20)
        except asyncio.TimeoutError:
            raise RuntimeError("device is not connected")
        async with self.lock:
            await self.client.write_gatt_char(norm_uuid(ch["write"]), bytes.fromhex(ch["on"] if on else ch["off"]),
                                              response=True)
            v = await self.client.read_gatt_char(norm_uuid(ch.get("read", ch["write"])))
        self._set_values(**{key: is_on(v, ch.get("read_on", ch["on"]))})
        return self.snapshot()


class Hub:
    def __init__(self):
        self.devices: dict[str, Device] = {}
        self.listeners = set()

    def broadcast(self, snap):
        for q in list(self.listeners):
            q.put_nowait(snap)

    def save(self):
        DATA.mkdir(exist_ok=True)
        rows = [{"id": d.id, "address": d.address, "driver": d.driver["id"], "name": d.name}
                for d in self.devices.values()]
        DEVICES_FILE.write_text(json.dumps(rows, indent=2), encoding="utf-8")

    def load(self):
        if not DEVICES_FILE.exists():
            return
        for r in json.loads(DEVICES_FILE.read_text(encoding="utf-8")):
            drv = DRIVERS.get(r["driver"])
            if not drv:
                log.error("device %s needs missing driver %s", r["id"], r["driver"])
                continue
            d = Device(self, r["id"], r["address"], drv, r.get("name") or drv["name"])
            self.devices[d.id] = d
            d.start()

    def new_id(self, slug):
        i, cand = 1, slug
        while cand in self.devices:
            i += 1
            cand = f"{slug}-{i}"
        return cand

    async def add(self, address, driver_id, name=None):
        drv = DRIVERS.get(driver_id)
        if not drv:
            raise KeyError(f"unknown driver {driver_id}")
        if any(d.address == address.upper() for d in self.devices.values()):
            raise ValueError("that device is already added")
        await explorer.SESSION.close_if(address)
        slug = drv.get("slug") or re.sub(r"[^a-z0-9]+", "-", drv["id"].lower()).strip("-")
        d = Device(self, self.new_id(slug), address, drv, name or drv["name"])
        self.devices[d.id] = d
        self.save()
        d.start()
        self.broadcast(d.snapshot())
        return d.snapshot()

    async def remove(self, dev_id):
        d = self.devices.pop(dev_id)
        await d.stop()
        self.save()
        self.broadcast({"id": dev_id, "removed": True})


HUB = Hub()


# -------------------------------------------------------------------- web --
def jerr(msg, status=400):
    return web.json_response({"error": msg}, status=status)


async def r_devices(_r):
    return web.json_response([d.snapshot() for d in HUB.devices.values()])


async def r_add(req):
    b = await req.json()
    try:
        return web.json_response(await HUB.add(b["address"], b["driver"], b.get("name")))
    except (KeyError, ValueError) as e:
        return jerr(str(e))


async def r_remove(req):
    if req.match_info["id"] not in HUB.devices:
        return jerr("no such device", 404)
    await HUB.remove(req.match_info["id"])
    return web.json_response({"ok": True})


async def r_command(req):
    d = HUB.devices.get(req.match_info["id"])
    key, action = req.match_info["channel"], req.match_info["action"]
    if not d or key not in d.values or action not in ("on", "off", "toggle"):
        return jerr("use /api/devices/<id>/<channel>/on|off|toggle", 404)
    on = (not d.values[key]) if action == "toggle" else action == "on"
    try:
        return web.json_response(await d.set(key, on))
    except Exception as e:  # noqa: BLE001
        return web.json_response({"error": str(e), **d.snapshot()}, status=503)


async def r_events(req):
    resp = web.StreamResponse(headers={"Content-Type": "text/event-stream", "Cache-Control": "no-cache"})
    await resp.prepare(req)
    q = asyncio.Queue()
    HUB.listeners.add(q)
    try:
        for d in HUB.devices.values():
            await resp.write(f"data: {json.dumps(d.snapshot())}\n\n".encode())
        while True:
            try:
                s = await asyncio.wait_for(q.get(), timeout=20)
                await resp.write(f"data: {json.dumps(s)}\n\n".encode())
            except asyncio.TimeoutError:
                await resp.write(b": ping\n\n")
    except (ConnectionResetError, asyncio.CancelledError):
        pass
    finally:
        HUB.listeners.discard(q)
    return resp


async def r_scan(req):
    try:
        b = await req.json()
    except Exception:  # noqa: BLE001
        b = {}
    secs = max(3, min(float(b.get("seconds", 8)), 30))
    found = await BleakScanner.discover(timeout=secs, return_adv=True)
    mine = {d.address: d.id for d in HUB.devices.values()}
    rows = []
    for dev, adv in found.values():
        name = adv.local_name or dev.name or ""
        drv = match_driver(adv.service_uuids, name)
        rows.append({
            "address": dev.address.upper(), "name": name, "rssi": adv.rssi,
            "service_uuids": adv.service_uuids,
            "manufacturer_ids": sorted(adv.manufacturer_data.keys()),
            "driver": drv["id"] if drv else None, "driver_name": drv["name"] if drv else None,
            "added_as": mine.get(dev.address.upper()),
        })
    rows.sort(key=lambda r: (r["driver"] is None, -(r["rssi"] or -999)))
    return web.json_response(rows)


async def r_drivers(_r):
    return web.json_response(list(DRIVERS.values()))


async def r_save_driver(req):
    d = await req.json()
    if not re.fullmatch(r"[a-z0-9][a-z0-9-]{1,60}", d.get("id", "")):
        return jerr("driver id must be lowercase letters, digits and dashes")
    if DRIVERS.get(d["id"], {}).get("_source") == "built-in":
        return jerr("a built-in driver already uses this name; change the device name")
    if not d.get("channels"):
        return jerr("a driver needs at least one channel")
    for ch in d["channels"]:
        for k in ("key", "name", "write", "on", "off"):
            if not ch.get(k):
                return jerr(f"channel is missing {k}")
    d.pop("_source", None)
    USER_DRIVERS.mkdir(parents=True, exist_ok=True)
    (USER_DRIVERS / f"{d['id']}.json").write_text(json.dumps(d, indent=2), encoding="utf-8")
    load_drivers()
    return web.json_response(DRIVERS[d["id"]])


def static(name):
    async def h(_r):
        return web.FileResponse(HERE / "static" / name)
    return h


async def main():
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(message)s", datefmt="%H:%M:%S")
    cfg = DATA / "config.json"
    if cfg.exists():
        CONFIG.update(json.loads(cfg.read_text(encoding="utf-8")))
    load_drivers()
    HUB.load()
    explorer.configure(HUB, norm_uuid)
    app = web.Application()
    app.add_routes([
        web.get("/", static("index.html")),
        web.get("/explorer.html", static("explorer.html")),
        web.get("/api/devices", r_devices),
        web.post("/api/devices", r_add),
        web.delete("/api/devices/{id}", r_remove),
        web.post("/api/devices/{id}/{channel}/{action}", r_command),
        web.get("/api/events", r_events),
        web.post("/api/scan", r_scan),
        web.get("/api/drivers", r_drivers),
        web.post("/api/drivers", r_save_driver),
        *explorer.routes(),
    ])
    runner = web.AppRunner(app)
    await runner.setup()
    await web.TCPSite(runner, CONFIG["host"], CONFIG["port"]).start()
    log.info("Bricked No More on http://localhost:%s", CONFIG["port"])
    await asyncio.Event().wait()


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        pass
