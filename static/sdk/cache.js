import {LIMIT, readBody, verifyWhole} from "./integrity.js";

export const CACHE_NAME = "abed-public-v2";
export const cacheKey = m => "/verified/v2/" + m.rid + "/" + m.version;

// Cache Storage can stall as well as reject. Abandon optional I/O without
// turning an otherwise verified delivery into a page failure.
function optionalIO(operation, signal) {
  signal.throwIfAborted();
  return new Promise((resolve, reject) => {
    const timer = setTimeout(() => done(reject, Error("Storage timeout")), 2500);
    const abort = () => done(reject, signal.reason);
    function done(settle, value) {
      clearTimeout(timer);
      signal.removeEventListener("abort", abort);
      settle(value);
    }
    signal.addEventListener("abort", abort, {once:true});
    Promise.resolve().then(operation).then(v => done(resolve,v), e => done(reject,e));
  });
}

// Only immutable blobs that passed verification enter the LRU.
// The budget covers retained file bytes. In-flight buffers are measured separately.
export class VerifiedCache {
  #memory = new Map();
  #bytes = 0;
  #peak = 0;
  #writes = Promise.resolve();

  constructor(onEviction) { this.onEviction = onEviction; }
  snapshot() {
    return {entries:this.#memory.size, retainedBytes:this.#bytes, peakBytes:this.#peak,
      keys:Array.from(this.#memory.keys())};
  }
  peek(m) { return this.#memory.get(cacheKey(m)); }

  #forget(key) {
    const old = this.#memory.get(key);
    if (!old) return;
    this.#memory.delete(key);
    this.#bytes -= old.size;
    this.onEviction?.(key);
  }

  #retain(m, blob) {
    const key = cacheKey(m);
    if (this.#memory.has(key)) {
      this.#bytes -= this.#memory.get(key).size;
      this.#memory.delete(key);
    }
    while (this.#memory.size >= 2 || this.#bytes + blob.size > 2 * LIMIT)
      this.#forget(this.#memory.keys().next().value);
    this.#memory.set(key, blob);
    this.#bytes += blob.size;
    this.#peak = Math.max(this.#peak, this.#bytes);
  }

  clearMemory() {
    for (const key of Array.from(this.#memory.keys())) this.#forget(key);
  }

  async get(m, signal) {
    const key = cacheKey(m);
    const memory = this.peek(m);
    if (memory) {
      this.#retain(m, memory);
      return {blob:memory, tier:"memory"};
    }
    let storage;
    try {
      storage = await optionalIO(() => caches.open(CACHE_NAME), signal);
      const response = await optionalIO(() => storage.match(key), signal);
      if (!response) return null;
      if (response.status !== 200) throw Error("Invalid cache entry");
      const bytes = await optionalIO(() => readBody(response, m.size, true, signal),signal);
      await verifyWhole(m, bytes);
      signal.throwIfAborted();
      const blob = new Blob([bytes], {type:m.mime});
      this.#retain(m, blob);
      return {blob, tier:"storage"};
    } catch {
      signal.throwIfAborted();
      if (storage) await optionalIO(() => storage.delete(key),signal).catch(() => {});
      return null;
    }
  }

  async storeVerified(m, blob, signal) {
    signal.throwIfAborted();
    if (!(blob instanceof Blob) || blob.size !== m.size || blob.type !== m.mime)
      throw Error("Invalid verified object");
    this.#retain(m, blob);
    const write = async () => {
      signal.throwIfAborted();
      const storage = await optionalIO(() => caches.open(CACHE_NAME), signal);
      const key = cacheKey(m);
      await optionalIO(() => storage.put(key, new Response(blob)),signal);
      // Bound persistent copies as well. This cache namespace belongs only to ABED.
      const entries = await optionalIO(() => storage.keys(),signal);
      const older = entries.filter(r => new URL(r.url).pathname !== key);
      while (older.length > 1) await optionalIO(() => storage.delete(older.shift()),signal);
    };
    const pending = this.#writes.then(write);
    this.#writes = pending.catch(() => {});
    try { await pending; return "storage"; }
    catch { signal.throwIfAborted(); return "memory"; }
  }
}
