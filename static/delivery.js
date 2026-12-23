import {PeerNetwork} from "./peers.js";
import {Events, headersFor} from "./events.js";

async function hash(data) {
  const bytes = await crypto.subtle.digest("SHA-256", data);
  return Array.from(new Uint8Array(bytes), b => b.toString(16).padStart(2, "0")).join("");
}

export async function manifestFor(rid, signal) {
  const response = await fetch("/v1/catalog/" + encodeURIComponent(rid), {cache:"no-store",signal});
  if (!response.ok) throw Error("Unknown resource");
  const m = await response.json();
  if (m.schema !== 1 || m.rid !== rid || !/^[a-f0-9]{64}$/.test(m.version) ||
      !Number.isSafeInteger(m.size) || m.size < 0 || m.size > 8388608 || m.chunk_size !== 4096 ||
      m.mime !== (rid === "timetable" ? "application/pdf" : "application/octet-stream") ||
      !Array.isArray(m.chunks) || m.chunks.length !== Math.ceil(m.size / 4096) ||
      !m.chunks.every(h => /^[a-f0-9]{64}$/.test(h))) throw Error("Invalid manifest");
  return m;
}

export class Delivery {
  constructor(runId, report, status) {
    this.events = new Events(runId, report);
    this.status = status;
  }
  async join(m) {
    this.leave();
    this.net = new PeerNetwork(m, () => this.saved?.version === m.version ? this.saved.data : null, this.status);
    await this.net.join();
  }
  leave() {
    this.net?.leave();
    this.net = null;
  }
  async load(rid, {signal, consent, policy, progress}) {
    const event = this.events.start(rid, policy);
    let note = "", result;
    try {
      const m = await manifestFor(rid, signal);
      event.version = m.version;
      const auto = policy === "auto";
      const key = "/verified/" + rid + "/" + m.version;
      let store;
      try { store = await caches.open("abed-day1"); } catch { note = "Memory only"; }
      let data;
      if (auto) {
        try {
          const cached = await store?.match(key);
          if (cached) {
            const copy = await cached.arrayBuffer();
            if (await hash(copy) === m.version) data = copy;
          }
        } catch { /* Storage is optional. */ }
      }
      const request = async url => {
        const r = await fetch(url, {signal, headers:headersFor(event),cache:"no-store"});
        if (!r.ok) throw Error("Origin unavailable. Try again.");
        return r.arrayBuffer();
      };
      if (data) {
        event.cache = data.byteLength;
        event.source = "Local cache";
      } else if (policy === "whole") {
        data = await request("/v1/objects/" + m.version);
        event.origin = data.byteLength;
        event.source = "Origin";
      } else {
        const parts = [];
        const accept = async (i, bytes, source) => {
          if (i !== parts.length || !(bytes instanceof ArrayBuffer) || await hash(bytes) !== m.chunks[i]) {
            event.discarded += bytes?.byteLength || 0;
            throw Error("Rejected damaged chunk");
          }
          signal.throwIfAborted();
          parts.push(bytes);
          event[source] += bytes.byteLength;
          progress(event.peer + event.origin, m.size);
        };
        if (auto && consent && this.net?.manifest.version === m.version) {
          try { await this.net.receive((i, bytes) => accept(i, bytes, "peer")); }
          catch { note = "Peer interrupted"; }
        }
        for (let i = parts.length; i < m.chunks.length; ++i) {
          await accept(i, await request("/assets/" + m.version + "/" + i), "origin");
        }
        data = await new Blob(parts).arrayBuffer();
        event.source = event.peer ? (event.origin ? "Peer + Origin" : "Peer") : "Origin";
      }
      if (data.byteLength !== m.size || await hash(data) !== m.version) throw Error("Final verification failed");
      signal.throwIfAborted();
      if (event.source !== "Local cache" && store) {
        try { await store.put(key, new Response(data)); } catch { note = "Memory only"; }
      }
      signal.throwIfAborted();
      this.saved = {version:m.version,data};
      if (this.net?.manifest.version === m.version) this.net.advertise();
      event.outcome = "ok";
      result = {blob:new Blob([data], {type:m.mime}),manifest:m,note};
    } catch (err) {
      if (signal.aborted) event.outcome = "canceled";
      throw err;
    } finally {
      const finished = this.events.finish(event);
      if (result) result.event = finished;
    }
    return result;
  }
}
