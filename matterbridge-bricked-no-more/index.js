// Matterbridge plugin for Bricked No More.
// Reads the hub's devices over HTTP and exposes every channel as a Matter
// plug or light, so Google Home, Alexa, Apple Home or SmartThings can use it.
// Follows the hub's event stream so changes made on the device show up too.

import { MatterbridgeDynamicPlatform, MatterbridgeEndpoint, onOffPlugInUnit, onOffLight, bridgedNode, powerSource } from 'matterbridge';

export default function initializePlugin(matterbridge, log, config) {
  return new BrickedNoMorePlatform(matterbridge, log, config);
}

export class BrickedNoMorePlatform extends MatterbridgeDynamicPlatform {
  constructor(matterbridge, log, config) {
    super(matterbridge, log, config);
    this.hubUrl = (config.hubUrl || 'http://127.0.0.1:8765').replace(/\/$/, '');
    this.endpoints = new Map(); // "<device>-<channel>" -> endpoint
    this.abort = null;
    this.log.info(`Bricked No More hub at ${this.hubUrl}`);
  }

  async onStart(reason) {
    this.log.info(`onStart ${reason ?? ''}`);
    await this.ready;
    await this.clearSelect();
    try {
      const list = await (await fetch(`${this.hubUrl}/api/devices`)).json();
      for (const d of list) await this.ensure(d);
    } catch (e) {
      this.log.warn(`hub not reachable yet (${e.message}); devices will appear when it is`);
    }
    this.listen();
  }

  async onShutdown(reason) {
    await super.onShutdown(reason);
    this.abort?.abort();
    if (this.config.unregisterOnShutdown) await this.unregisterAllDevices();
  }

  async ensure(dev) {
    for (const ch of dev.channels) {
      const id = `${dev.id}-${ch.key}`;
      if (this.endpoints.has(id)) continue;
      const ep = new MatterbridgeEndpoint([ch.kind === 'light' ? onOffLight : onOffPlugInUnit, bridgedNode, powerSource], { id })
        .createDefaultBridgedDeviceBasicInformationClusterServer(ch.name, `BNM-${id}`.slice(0, 32), 0xfff1, 'Bricked No More', dev.driver_name.slice(0, 32))
        .createDefaultOnOffClusterServer(!!ch.on)
        .addRequiredClusters();
      ep.addCommandHandler('OnOff.on', async () => this.send(dev.id, ch.key, 'on'));
      ep.addCommandHandler('OnOff.off', async () => this.send(dev.id, ch.key, 'off'));
      ep.addCommandHandler('OnOff.toggle', async () => this.send(dev.id, ch.key, 'toggle'));
      await this.registerDevice(ep);
      this.endpoints.set(id, ep);
      this.log.info(`added ${ch.name} (${id})`);
    }
  }

  async send(devId, key, action) {
    const r = await fetch(`${this.hubUrl}/api/devices/${devId}/${key}/${action}`, { method: 'POST' });
    const s = await r.json();
    if (!r.ok) {
      this.log.error(`${devId}/${key} ${action} failed: ${s.error}`);
      throw new Error(s.error || 'command failed');
    }
  }

  async apply(dev) {
    if (dev.removed) return; // keep the endpoint so Google Home names and rooms survive a re-add
    await this.ensure(dev);
    for (const ch of dev.channels) {
      const ep = this.endpoints.get(`${dev.id}-${ch.key}`);
      if (ep && typeof ch.on === 'boolean') await ep.setAttribute('onOff', 'onOff', ch.on, this.log);
    }
  }

  async listen() {
    for (;;) {
      this.abort = new AbortController();
      try {
        const r = await fetch(`${this.hubUrl}/api/events`, { signal: this.abort.signal });
        const reader = r.body.getReader();
        const dec = new TextDecoder();
        let buf = '';
        for (;;) {
          const { value, done } = await reader.read();
          if (done) break;
          buf += dec.decode(value, { stream: true });
          let i;
          while ((i = buf.indexOf('\n\n')) >= 0) {
            const line = buf.slice(0, i).split('\n').find((l) => l.startsWith('data: '));
            buf = buf.slice(i + 2);
            if (line) await this.apply(JSON.parse(line.slice(6)));
          }
        }
      } catch (e) {
        if (this.abort.signal.aborted) return;
        this.log.warn(`event stream: ${e.message}`);
      }
      await new Promise((res) => setTimeout(res, 5000));
    }
  }
}
