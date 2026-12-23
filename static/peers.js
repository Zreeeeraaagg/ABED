import {connect,reserve} from "./sdk/control.js";
function waitFor(target, name, timeout, test = () => true, signal, send) {
  return new Promise((resolve, reject) => {
    signal?.throwIfAborted();
    const timer = setTimeout(() => finish(Error("Peer timeout")), timeout);
    const arrived = event => {
      try { if (test(event)) finish(null,event); }
      catch (error) { finish(error); }
    };
    const closed = () => finish(Error("Channel closed"));
    const aborted = () => finish(signal.reason);
    function finish(error,value) {
      clearTimeout(timer);
      target.removeEventListener(name,arrived);
      target.removeEventListener("close",closed);
      target.removeEventListener("error",closed);
      signal?.removeEventListener("abort",aborted);
      if (error) reject(error);
      else resolve(value);
    }
    target.addEventListener(name,arrived);
    target.addEventListener("close",closed);
    target.addEventListener("error",closed);
    signal?.addEventListener("abort",aborted,{once:true});
    try { send?.(); } catch (error) { finish(error); }
  });
}

async function localSDP(pc, description, signal) {
  await pc.setLocalDescription(description);
  if (pc.iceGatheringState !== "complete") {
    await waitFor(pc,"icegatheringstatechange",2500,
      () => pc.iceGatheringState === "complete",signal).catch(() => {});
  }
  signal?.throwIfAborted();
  return pc.localDescription.sdp;
}

export class PeerNetwork {
  constructor(manifest, getFile, onStatus) {
    this.manifest = manifest;
    this.getFile = getFile;
    this.onStatus = onStatus;
    this.links = new Map();
  }
  async join() {
    if (!window.RTCPeerConnection) throw Error("WebRTC unavailable");
    this.generation=0;
    await connect(this);
  }
  message(type,timeout,signal,send,from) {
    return waitFor(this.ws,"message",timeout,event => {
      const msg = JSON.parse(event.data);
      return msg.type === type && (!from || msg.lease_id === from);
    },signal,send).then(event => JSON.parse(event.data));
  }

  advertise() {
    if (this.ws?.readyState !== WebSocket.OPEN) return;
    const has = Boolean(this.getFile());
    if (has) this.ws.send(JSON.stringify({type:"HAVE",version:this.manifest.version}));
    this.onStatus(has ? "Sharing this resource" : "Connected · waiting for a file");
  }

  withdraw() {
    if (this.ws?.readyState === WebSocket.OPEN) {
      this.ws.send(JSON.stringify({type:"WITHDRAW"}));
      this.onStatus("Connected · file evicted");
    }
    for (const pc of this.links.keys()) this.close(pc);
  }

  connection() {
    const pc = new RTCPeerConnection({iceServers:[]});
    this.links.set(pc,null);
    return pc;
  }

  close(pc) {
    clearTimeout(this.links.get(pc));
    this.links.delete(pc);
    pc.close();
  }

  leave() { this.generation++; this.reset(); }
  reset() {
    this.token=null;
    clearTimeout(this.retry);
    clearTimeout(this.rotate);
    clearInterval(this.heartbeat);
    const ws = this.ws;
    this.ws = null;
    ws?.close();
    for (const pc of this.links.keys()) this.close(pc);
  }

  async serve(offer,ws) {
    const pc = this.connection();
    const refresh = () => {
      clearTimeout(this.links.get(pc));
      this.links.set(pc,setTimeout(() => this.close(pc),30000));
    };
    refresh();
    pc.ondatachannel = ({channel}) => {
      channel.onclose = () => this.close(pc);
      let busy = false;
      channel.onmessage = async ({data}) => {
        const file = this.getFile();
        const i = Number(data);
        if (busy || !file || typeof data !== "string" || !Number.isInteger(i) ||
            i < 0 || i >= this.manifest.chunks.length) {
          this.close(pc);
          return;
        }
        busy = true;
        try {
          const start = i * this.manifest.chunk_size;
          const bytes = await file.slice(start,start + this.manifest.chunk_size).arrayBuffer();
          if (ws !== this.ws || file !== this.getFile() || !this.links.has(pc)) return;
          refresh();
          channel.send(bytes);
        } catch { this.close(pc); }
        finally { busy = false; }
      };
    };
    try {
      await pc.setRemoteDescription({type:"offer",sdp:offer.sdp});
      const sdp = await localSDP(pc,await pc.createAnswer());
      ws.send(JSON.stringify({...offer,type:"ANSWER",sdp}));
    } catch (error) { this.close(pc); throw error; }
  }

  async receive(accept,signal,peers,id) {
    const ws=this.ws;
    if(!peers.length||ws?.readyState!==1)return;
    const pc=this.connection();
    const cancel=()=>this.close(pc);
    let lease;
    signal.addEventListener("abort",cancel,{once:true});
    try {
      lease=await reserve(this,peers[0],id,cancel);
      signal.throwIfAborted();
      const channel=pc.createDataChannel("abed-public");
      channel.binaryType="arraybuffer";
      const sdp=await localSDP(pc,await pc.createOffer(),signal);
      const reply=await this.message("ANSWER",1500,signal,()=>
        ws.send(JSON.stringify({type:"OFFER",...lease,sdp})),lease.lease_id);
      await pc.setRemoteDescription({type:"answer",sdp:reply.sdp});
      if(channel.readyState!=="open")await waitFor(channel,"open",1000,undefined,signal);
      for(let i=0;i<this.manifest.chunks.length;i++) {
        const msg=await waitFor(channel,"message",1000,undefined,signal,()=>channel.send(String(i)));
        await accept(i,msg.data);
      }
    } finally {
      signal.removeEventListener("abort",cancel);
      this.close(pc);
      await lease?.release();
    }
  }
}
