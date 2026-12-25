import {serveChannel} from "./sdk/channel.js";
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
    if(!this.links.has(pc))return;
    const entry=this.links.get(pc);
    clearTimeout(entry?.idle);
    clearTimeout(entry?.total);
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

  progress(pc){
    const state=this.links.get(pc);
    if(!state)return;
    clearTimeout(state.idle);
    state.idle=setTimeout(()=>this.close(pc),1800);
  }
  async serve(offer,ws){
    const pc=this.connection();
    this.links.set(pc,{total:setTimeout(()=>this.close(pc),this.manifest.size>1048576?60000:15000)});
    this.progress(pc);
    pc.ondatachannel=({channel})=>{
      pc.ondatachannel=()=>this.close(pc);
      serveChannel(this,pc,channel,offer);
    };
    try{
      await pc.setRemoteDescription({type:"offer",sdp:offer.sdp});
      const sdp=await localSDP(pc,await pc.createAnswer());
      if(ws===this.ws && this.links.has(pc))ws.send(JSON.stringify({...offer,type:"ANSWER",sdp}));
    }catch{this.close(pc);}
  }

  async open(peer,id,signal,until,attempt){
    signal.throwIfAborted();
    const ws=this.ws,pc=this.connection();
    const abort=new AbortController();
    const die=()=>{abort.abort();this.close(pc);};
    const setup=setTimeout(die,Math.max(0,until-performance.now()));
    signal.addEventListener("abort",die,{once:true});
    let lease,stage="reservation";
    try{
      lease=await reserve(this,peer,id,die,attempt);
      abort.signal.throwIfAborted();
      stage="offer";
      const channel=pc.createDataChannel("abed.v1",{ordered:true});
      channel.binaryType="arraybuffer";
      const sdp=await localSDP(pc,await pc.createOffer(),abort.signal);
      stage="answer";
      const answer=await this.message("ANSWER",750,abort.signal,()=>
        ws.send(JSON.stringify({type:"OFFER",...lease,sdp})),lease.lease_id);
      stage="ice";
      await pc.setRemoteDescription({type:"answer",sdp:answer.sdp});
      if(channel.readyState!=="open")await waitFor(channel,"open",750,undefined,abort.signal);
      abort.signal.throwIfAborted();
      stage="ping";
      const stamp=performance.now();
      await waitFor(channel,"message",500,e=>e.data==="pong",abort.signal,()=>
        channel.send(JSON.stringify({seq:0,index:-1,lease:lease.lease_id,version:this.manifest.version})));
      this.onLink?.(peer.peer_id,true);
      return {pc,channel,lease,ping_ms:performance.now()-stamp,close:()=>{
        this.onLink?.(peer.peer_id,false);
        die();
        return lease.release();
      }};
    }catch(error){
      die();
      lease?.release();
      throw Object.assign(Error(error.message),{stage});
    }finally{
      clearTimeout(setup);
      signal.removeEventListener("abort",die);
    }
  }
}
