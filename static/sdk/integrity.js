export const CHUNK = 4096;
export const LIMIT = 8 * 1024 * 1024;
const hashPattern = /^[a-f0-9]{64}$/;
const resources = new Map([
  ["timetable", "application/pdf"], ["notice", "application/octet-stream"],
  ["sample1m", "application/octet-stream"], ["sample8m", "application/octet-stream"]
]);

export function validateManifest(input, rid) {
  const hash = value => typeof value === "string" && hashPattern.test(value);
  if (!resources.has(rid) || input?.schema !== 1 || input.rid !== rid ||
      input.mime !== resources.get(rid) || !hash(input.version) ||
      !Number.isSafeInteger(input.size) || input.size < 0 || input.size > LIMIT ||
      ![CHUNK,8192].includes(input.chunk_size) || !Array.isArray(input.chunks) ||
      input.chunks.length !== Math.ceil(input.size / input.chunk_size) ||
      !Array.from(input.chunks).every(hash)) throw Error("Invalid resource manifest");
  return Object.freeze({rid, schema:1, mime:input.mime, version:input.version,
    size:input.size, chunk_size:input.chunk_size, chunks:Object.freeze(input.chunks.slice())});
}

export async function digest(bytes) {
  const out = await crypto.subtle.digest("SHA-256", bytes);
  return Array.from(new Uint8Array(out), n => n.toString(16).padStart(2,"0")).join("");
}

// Stop reading a lying response before materializing an unbounded ArrayBuffer.
export async function readBody(response, limit, exact = true, signal) {
  const len = response.headers.get("content-length");
  if (!response.headers.has("content-encoding") && len !== null &&
      (Number(len) > limit || (exact && Number(len) !== limit))) {
    response.body?.cancel().catch(() => {});
    throw Error("Unexpected payload length");
  }
  const result = new Uint8Array(limit);
  let used = 0;
  if (response.body) {
    const stream = response.body.getReader();
    try {
      while (true) {
        signal?.throwIfAborted();
        const {done, value} = await stream.read();
        if (done) break;
        if (used + value.byteLength > limit) throw Error("Response exceeds the pinned size");
        result.set(value, used);
        used += value.byteLength;
      }
    } catch (err) {
      stream.cancel().catch(() => {});
      throw err;
    } finally { stream.releaseLock(); }
  }
  if (exact && used !== limit) throw Error("Truncated response");
  return result.subarray(0, used);
}

export async function verifyWhole(m, bytes) {
  if (bytes.byteLength !== m.size || await digest(bytes) !== m.version)
    throw Error("Final verification failed");
}

export function chunkLength(m, index) {
  if (!Number.isSafeInteger(index) || index < 0 || index >= m.chunks.length)
    throw RangeError("Invalid chunk index");
  return Math.min(m.chunk_size, m.size - index * m.chunk_size);
}

const MISSING = 0, IN_FLIGHT = 1, HASHING = 2, VERIFIED = 3;

export class Assembler {
  #bytes;
  #state;
  #generation;
  #hash;
  #canceled = false;
  #counts = {origin:0, peer:0, discarded:0};
  #completed = 0;
  #staged = 0;
  #peak = 0;

  constructor(manifest, hashChunk = digest) {
    this.m = validateManifest(manifest, manifest.rid);
    this.#bytes = new Uint8Array(this.m.size);
    this.#state = new Uint8Array(this.m.chunks.length);
    this.#generation = new Uint32Array(this.m.chunks.length);
    this.#hash = hashChunk;
  }

  discard(n) { this.#counts.discarded+=n; }
  get counts() { return {...this.#counts}; }
  get committed() { return this.#completed; }
  get peakHashBytes() { return this.#peak; }
  get allocated() { return this.#bytes.byteLength; }
  has(i) { return this.#state[i] === VERIFIED; }

  claim(i) {
    chunkLength(this.m, i);
    if (this.#canceled || this.#state[i] !== MISSING) throw Error("Chunk unavailable");
    this.#state[i] = IN_FLIGHT;
    return ++this.#generation[i];
  }

  invalidate(i, generation) {
    if (this.#generation[i] !== generation || this.has(i)) return false;
    this.#generation[i]++;
    this.#state[i] = MISSING;
    return true;
  }

  cancel() { this.#canceled = true; }

  async acceptChunk(i, generation, payload, source) {
    const length = chunkLength(this.m, i);
    if (!(payload instanceof ArrayBuffer || payload instanceof Uint8Array) ||
        (source !== "origin" && source !== "peer")) throw TypeError("Invalid frame");
    const current = state => !this.#canceled && this.#generation[i] === generation && this.#state[i] === state;
    const discard = reason => {
      this.#counts.discarded += payload.byteLength;
      return reason;
    };
    if (!current(IN_FLIGHT)) return discard("stale");
    if (payload.byteLength !== length) {
      this.invalidate(i, generation);
      return discard("corrupt");
    }
    this.#state[i] = HASHING;
    // Copy before awaiting Web Crypto. Neither the sender nor another callback owns this slice.
    const copy = payload.slice();
    this.#staged += length;
    this.#peak = Math.max(this.#peak, this.#staged);
    let actual;
    try { actual = await this.#hash(copy); }
    catch (err) { this.invalidate(i, generation); throw err; }
    finally { this.#staged -= length; }
    if (!current(HASHING)) return discard("stale");
    if (actual !== this.m.chunks[i]) {
      this.invalidate(i, generation);
      return discard("corrupt");
    }
    // No await between the generation check and the write.
    this.#bytes.set(new Uint8Array(copy), i * this.m.chunk_size);
    this.#state[i] = VERIFIED;
    this.#completed++;
    this.#counts[source] += length;
    return "accepted";
  }

  async finish() {
    if (this.#canceled || this.#completed !== this.#state.length) throw Error("Incomplete object");
    await verifyWhole(this.m, this.#bytes);
    if (this.#canceled) throw new DOMException("Canceled", "AbortError");
    return new Blob([this.#bytes], {type:this.m.mime});
  }
}
