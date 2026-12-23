import {schedule} from "./scheduler.js";
import {repair} from "./recovery.js";
import {observe} from "./control.js";
import {PeerNetwork} from "../peers.js";
import {Events, headersFor} from "../events.js";
import {Assembler, chunkLength, validateManifest, readBody} from "./integrity.js";
import {VerifiedCache, cacheKey} from "./cache.js";

export async function manifestFor(rid, signal) {
  if (!/^(notice|timetable|sample1m|sample8m)$/.test(rid)) throw Error("Unknown resource");
  const response = await fetch("/v1/catalog/" + rid, {signal,cache:"no-store"});
  if (response.status !== 200) throw Error("Manifest unavailable");
  const bytes = await readBody(response, 160000, false, signal);
  return validateManifest(JSON.parse(new TextDecoder().decode(bytes)), rid);
}

// A cancellation detaches only the matching subscriber. The last one stops the work.
function subscribe(map, key, create, signal, subscriber) {
  signal.throwIfAborted();
  let task = map.get(key);
  if (!task) {
    task = {controller:new AbortController(), members:new Set(), transfer:crypto.randomUUID()};
    map.set(key, task);
    task.promise = Promise.resolve().then(() => {
      task.controller.signal.throwIfAborted();
      return create(task);
    }).finally(() => {
      task.done = true;
      if (map.get(key) === task) map.delete(key);
    });
  }
  if (subscriber.event) subscriber.event.transfer_id = task.transfer;
  task.members.add(subscriber);
  return new Promise((resolve, reject) => {
    const detach = () => {
      signal.removeEventListener("abort", onAbort);
      task.members.delete(subscriber);
      if (!task.members.size && !task.done) {
        if (map.get(key) === task) map.delete(key);
        task.controller.abort();
        task.reportFailure?.(subscriber.event);
      }
    };
    const onAbort = () => {
      detach();
      reject(signal.reason);
    };
    signal.addEventListener("abort", onAbort, {once:true});
    task.promise.then(value => {
      detach();
      resolve({value,task});
    }, error => {
      if (!signal.aborted) task.reportFailure?.(subscriber.event);
      detach();
      reject(error);
    });
  });
}

export class Delivery {
  #reads = new Map();
  #transfers = new Map();
  #cache;
  #net = null;
  #epoch = 0;
  #activeBytes = 0;
  #peakBytes = 0;
  #peakHash = 0;

  constructor(runId = crypto.randomUUID(), report, status = () => {}) {
    this.events = new Events(runId, report);
    this.status = status;
    this.#cache = new VerifiedCache(key => {
      if (this.#net && cacheKey(this.#net.manifest) === key) this.#net.withdraw();
    });
  }

  diagnostics() {
    return {...this.#cache.snapshot(), manifestReads:this.#reads.size, transfers:this.#transfers.size,
      activeBuffers:this.#activeBytes, peakBuffers:this.#peakBytes, peakHashBytes:this.#peakHash};
  }
  clearMemory() { this.#cache.clearMemory(); }
  async join(m) {
    this.leave();
    const manifest = validateManifest(m, m.rid);
    const net = new PeerNetwork(manifest, () => this.#cache.peek(manifest),
      text => { if (this.#net === net) this.status(text); });
    this.#net = net;
    try { await net.join(); }
    catch (err) {
      if (net === this.#net) this.leave();
      throw err;
    }
  }
  leave() {
    this.#epoch++;
    this.#net?.leave();
    this.#net = null;
  }

  async load(rid, {policy="auto", consent=false, signal, progress, manual=false, credit=4, deadlineMs} = {}) {
    if (![1,4,8].includes(credit) || !["auto","whole","chunks"].includes(policy) || (deadlineMs!==undefined && (!Number.isFinite(deadlineMs) || deadlineMs <= 0)))
      throw TypeError("Invalid policy or deadline");
    const event = this.events.start(rid, policy);
    const local = new AbortController();
    const cancel = () => local.abort(new DOMException("Delivery canceled","AbortError"));
    const timeout=()=>local.abort(new DOMException("Deadline exceeded","TimeoutError"));
    let timer=setTimeout(timeout,deadlineMs??15000);
    if (signal?.aborted) cancel();
    else signal?.addEventListener("abort",cancel,{once:true});
    const active = local.signal;
    let result;
    try {
      const {value:m} = await subscribe(this.#reads,rid,
        task => manifestFor(rid,task.controller.signal),active,{});
      event.version = m.version;
      if(deadlineMs===undefined && m.size>1048576){
        clearTimeout(timer);
        timer=setTimeout(timeout,Math.max(0,60000-(performance.now()-event.scheduled_ms)));
      }
      const peer = consent && this.#net?.manifest.version === m.version && this.#net.manifest.rid === rid
        ? this.#net : null;
      const decision=observe(m,event.request_id,peer,Boolean(this.#cache.peek(m)));
      decision.then(d=>{if(peer && this.#net===peer) this.onDecision?.(d);});
      const key = [cacheKey(m),policy,manual,credit,peer ? this.#epoch : "private"].join(":");
      const {value,task} = await subscribe(this.#transfers,key,
        t => this.#transfer(t,m,policy,peer,event,decision,manual,credit),active,{event,progress});
      active.throwIfAborted();
      // Only one successful subscriber owns the accounting debit for this transfer.
      event.shared = Boolean(task.charged);
      if (!task.charged) Object.assign(event,value.bytes);
      task.charged = true;
      event.source = value.source;
      event.outcome = "ok";
      result = {...value,manifest:m,version:m.version,timing:{elapsed_ms:0}};
    } catch (err) {
      if (active.aborted) {
        event.outcome = active.reason.name === "TimeoutError" ? "timeout" : "canceled";
        throw active.reason;
      }
      throw err;
    } finally {
      signal?.removeEventListener("abort",cancel);
      clearTimeout(timer);
      const terminal = this.events.finish(event);
      if (result) {
        result.event = terminal;
        result.timing.elapsed_ms = terminal.elapsed_ms;
      }
    }
    return result;
  }

  async #transfer(task,m,policy,net,owner,decision,manual,credit) {
    const signal = task.controller.signal;
    const auto = policy === "auto";
    if (auto) {
      const hit = await this.#cache.get(m,signal);
      signal.throwIfAborted();
      if (hit) {
        this.#advertise(m);
        return {blob:hit.blob, source:"Local cache", tier:hit.tier,
          bytes:{origin:0,peer:0,cache:m.size,discarded:0},
          note:hit.tier==="memory" ? "Memory" : "Cache Storage"};
      }
    }
    const assembled = new Assembler(m);
    task.reportFailure = event => {
      if (!task.charged && event) {
        const counts = assembled.counts;
        event.discarded = counts.peer + counts.origin + counts.discarded;
        task.charged = true;
      }
    };
    const stop = () => assembled.cancel();
    signal.addEventListener("abort",stop,{once:true});
    const account = delta => {
      this.#activeBytes += delta;
      this.#peakBytes = Math.max(this.#peakBytes,this.#activeBytes);
    };
    account(m.size);
    const request = async (url,size) => {
      const response = await fetch(url,{signal,cache:"no-store",headers:headersFor(owner)});
      if (response.status !== 200) throw Error("Origin unavailable. Try again.");
      return readBody(response,size,true,signal);
    };
    const accept = async (index,data,source) => {
      signal.throwIfAborted();
      const outcome = await assembled.acceptChunk(index,assembled.claim(index),data,source);
      signal.throwIfAborted();
      if (outcome !== "accepted") throw Error("Rejected " + outcome + " chunk");
      notify();
    };
    const notify=()=>{
      const counts = assembled.counts;
      for (const member of task.members) {
        try { member.progress?.(counts.origin+counts.peer,m.size); } catch { /* Observer only. */ }
      }
    };
    let note = "";
    const attempts=[];
    const until=owner.scheduled_ms+750;
    try {
      if (auto && net && net === this.#net) {
        try {
          const result=await decision;
          signal.throwIfAborted();
          if(manual || result.mode==="assisted")
            await schedule(net,assembled,result.peers,owner,
              AbortSignal.any([signal,AbortSignal.timeout(m.size>1048576?45000:10000)]),
              manual==="legacy"?1:credit,notify,until,attempts);
          if(attempts.length && assembled.committed<m.chunks.length)note="Peer interrupted";
        }
        catch { signal.throwIfAborted(); note = "Peer interrupted"; }
      }
      signal.throwIfAborted();
      if(auto && manual!=="legacy"){
        await repair(assembled,owner,signal,accept,account);
      }else if (policy==="whole" || (auto && !net)) {
        const file = await request("/v1/objects/"+m.version,m.size);
        account(file.byteLength);
        try {
          for (let i=0;i<m.chunks.length;++i)
            await accept(i,file.subarray(i*m.chunk_size,(i+1)*m.chunk_size),"origin");
        } finally { account(-file.byteLength); }
      } else {
        // Preserve the opted-in sequential regression, including its issued-GET counts.
        for (let i=0;i<m.chunks.length;++i) {
          if (assembled.has(i)) continue;
          const data = await request("/assets/"+m.version+"/"+i,chunkLength(m,i));
          await accept(i,data,"origin");
        }
      }
      signal.throwIfAborted();
      const blob = await assembled.finish();
      const tier = await this.#cache.storeVerified(m,blob,signal);
      signal.throwIfAborted();
      this.#advertise(m);
      const bytes = {...assembled.counts,cache:0};
      const source = bytes.peer ? (bytes.origin ? "Peer + Origin" : "Peer") : "Origin";
      if (tier === "memory") note = (note ? note+" · " : "")+"Memory only";
      return {blob,tier,source,bytes,note,attempts};
    } finally {
      signal.removeEventListener("abort",stop);
      account(-m.size);
      if(attempts.length)this.onAttempts?.(attempts);
      this.#peakHash = Math.max(this.#peakHash,assembled.peakHashBytes);
    }
  }

  #advertise(m) {
    if (this.#net?.manifest.rid === m.rid && this.#net.manifest.version === m.version &&
        this.#cache.peek(m)) this.#net.advertise();
  }
}
