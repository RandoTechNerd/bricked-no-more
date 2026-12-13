<p align="center">
  <img src="assets/logo.svg" alt="A brick with NO MORE spray painted on it" width="440">
</p>

<h1 align="center">Bricked No More</h1>

**Local control for smart devices whose company or app is gone.**

When a smart-home company shuts down, its app and servers go with it, and perfectly good
hardware turns into a brick. Many of those devices still speak plain Bluetooth Low Energy
(BLE). Bricked No More talks to them directly from a Windows (or Mac/Linux) PC, gives you a
web page to switch them, and puts them into **Google Home, Alexa, Apple Home or
SmartThings** through [Matter](https://csa-iot.org/all-solutions/matter/), with no cloud account.

It also has a guided **explorer** for devices nobody has supported yet: it probes an unknown
device one setting at a time, always puts the original value back, and turns what you find
into a driver file you can share.

```
your old device  <-- Bluetooth LE -->  hub/  (Python: web page + API, port 8765)
                                         |
                                       matterbridge-bricked-no-more/  (Matterbridge plugin)
                                         |  Matter, local network only
                                       Google Home / Alexa / Apple Home / SmartThings
```

## Supported devices

| Device | Driver | What works |
|---|---|---|
| Switchmate Smart Outlet DRSM004 ("Receptacle") | [`switchmate-receptacle`](hub/drivers/switchmate-receptacle.json) | Top outlet, bottom outlet, backlight; physical buttons sync back |

Got a dead device working with the explorer? Please share its driver (see [Adding a device](#adding-a-device)).

## Quick start (Windows)

You need [Python 3.10+](https://www.python.org/downloads/), [Node.js 20+](https://nodejs.org/) and a PC with Bluetooth.

```powershell
git clone https://github.com/randotechnerd/bricked-no-more
cd bricked-no-more
python -m pip install -r hub/requirements.txt
.\start.ps1
```

Open **http://localhost:8765**, press **Scan**, and **Add** any supported device. From a phone on
the same Wi-Fi, use `http://<your PC's IP>:8765`. Windows may ask to allow Python through the
firewall: allow **Private networks**.

The PC has to stay on, awake and within Bluetooth range (about 10 m) of the devices.

## Add to Google Home (or another Matter app)

One-time setup:

```powershell
npm install -g matterbridge
cd matterbridge-bricked-no-more
npm link matterbridge
matterbridge -add .
cd ..
.\start.ps1 -Matter
```

1. Open **http://localhost:8283** (the Matterbridge page). It shows a QR code and a manual pairing code.
2. Google Home app: **+** > **Device** > **New device** > your home > **Matter-enabled device**, then scan the QR code.
   If it warns the device is not certified, choose **Set up anyway**.
3. Every switch of every device you added appears as its own plug or light.

Google Home needs a Matter hub on your network (a Nest speaker or display, or a Google TV Streamer).
If Windows asks about Node.js network access, allow **Private networks**.

## Adding a device

1. On the dashboard, press **Scan**. Unknown devices have an **Explore** button.
2. Unplug anything risky from the device (use a lamp, not a heater), then press **Connect**.
3. Press **Try** on one setting at a time. The explorer writes a value, waits a few seconds and
   puts the original back. Watch the device and answer **what happened**.
4. Name the device and press **Save driver and add this device**. Your driver is saved in
   `hub/data/drivers/` and the device appears on the dashboard and in Google Home.
5. Share it: open a pull request adding the JSON file to [`hub/drivers/`](hub/drivers/), or attach
   it to an issue.

### Safety

- Writes to the standard Bluetooth services and to **firmware update (DFU)** services are
  blocked. Those are the ways to truly brick a device.
- Some settings restart or factory-reset a device. If the device drops the connection right
  after a write, the explorer flags that setting as dangerous and the driver records it.
- Only explore devices you own.

## Driver format

A driver is one JSON file. The Switchmate one is a good example:

```json
{
  "id": "switchmate-receptacle",
  "slug": "switchmate",
  "name": "Switchmate Smart Outlet (DRSM004, \"Receptacle\")",
  "maker": "Switchmate (company and app discontinued)",
  "transport": "ble",
  "match": { "service_uuids": ["a22bd383-ebdd-49ac-b2e7-40eb55f5d0ab"], "model": "Receptacle" },
  "channels": [
    { "key": "top", "name": "Top outlet", "kind": "plug",
      "write": "a22b0090-ebdd-49ac-b2e7-40eb55f5d0ab", "on": "01", "off": "00",
      "notify": "a22b0070-ebdd-49ac-b2e7-40eb55f5d0ab", "notify_on": "01" }
  ],
  "danger": [ { "char": "a22b0060-ebdd-49ac-b2e7-40eb55f5d0ab", "note": "Writing 01 restarts the outlet." } ]
}
```

| Field | Meaning |
|---|---|
| `match.service_uuids` | advertised service UUIDs that identify the device in a scan |
| `match.name_regex` | optional: match on the advertised name instead |
| `channels[].write` | characteristic to write; `on` / `off` are hex bytes |
| `channels[].read` | optional: characteristic to read the state from (defaults to `write`), with `read_on` |
| `channels[].notify` | optional: characteristic that reports state changes (physical buttons), with `notify_on` |
| `channels[].kind` | `plug`, `light` or `switch`; decides how it shows up in Google Home |
| `danger` | characteristics not to touch, with why |

## API

| Call | Does |
|---|---|
| `GET /api/devices` | your devices and the on/off state of each channel |
| `POST /api/devices` `{"address","driver","name"}` | add a device |
| `DELETE /api/devices/<id>` | remove a device |
| `POST /api/devices/<id>/<channel>/on` (`off`, `toggle`) | switch a channel |
| `GET /api/events` | server-sent events, one device state per change |
| `POST /api/scan` | nearby Bluetooth devices, supported ones first |
| `GET /api/drivers`, `POST /api/drivers` | list drivers, save a new one |

Settings such as the port go in `hub/data/config.json`, for example `{"port": 8765}`.

## Similar projects

- [Home Assistant](https://www.home-assistant.io/) has rescued many dead clouds (Insteon and others)
  and is the right tool if you want a full smart-home server.
- [Theengs Decoder](https://github.com/theengs/decoder) decodes 100+ BLE sensors (read only).
- [tuya-cloudcutter](https://github.com/tuya-cloudcutter/tuya-cloudcutter) frees Wi-Fi Tuya devices from the cloud.

Bricked No More is smaller: a single PC, Bluetooth devices you can switch, a guided way to
figure out new ones, and Matter for whatever voice assistant you use.

## License

MIT. Not affiliated with Switchmate or any other device maker; device names are used only to
describe compatibility.

Made by [RandoTechNerd](https://github.com/randotechnerd).
