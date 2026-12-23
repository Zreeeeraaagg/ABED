// Signaling carries session descriptions. File data travels over the RTC channel.
function waitFor(target, event, timeout, accept = () => true) {
  return new Promise((resolve, reject) => {
    function finish(error, value) {
      clearTimeout(timer);
      target.removeEventListener(event, arrived);
      target.removeEventListener("close", closed);
      target.removeEventListener("error", closed);
      if (error) reject(error);
      else resolve(value);
    }
    function arrived(e) { if (accept(e)) finish(null, e); }
    function closed() { finish(new Error("Connection closed")); }
    const timer = setTimeout(() => finish(new Error("Peer timed out")), timeout);
    target.addEventListener(event, arrived);
    target.addEventListener("close", closed);
    target.addEventListener("error", closed);
  });
}

async function localSDP(pc, description) {
  await pc.setLocalDescription(description);
  if (pc.iceGatheringState !== "complete") {
    await waitFor(pc, "icegatheringstatechange", 2500,
      () => pc.iceGatheringState === "complete").catch(() => {});
  }
  return pc.localDescription.sdp;
}

export class PeerNetwork {
  constructor(manifest, getFile, onStatus) {
    this.manifest = manifest;
    this.getFile = getFile;
    this.onStatus = onStatus;
    this.links = new Set();
  }
  async join() {
    if (!window.RTCPeerConnection) throw new Error("WebRTC unavailable");
    const ws = new WebSocket(location.origin.replace(/^http/, "ws") + "/signal");
    this.ws = ws;
    ws.addEventListener("close", () => {
      if (this.ws !== ws) return;
      this.leave();
      this.onStatus("Disconnected. Toggle sharing to reconnect.");
    });
    ws.addEventListener("message", e => {
      const msg = JSON.parse(e.data);
      if (msg.type === "offer" && this.links.size < 4 && this.getFile()) {
        this.serve(msg, ws).catch(() => {});
      }
    });
    await this.message("ready", 5000);
    this.advertise();
  }
  message(type, timeout, from) {
    return waitFor(this.ws, "message", timeout, e => {
      const m = JSON.parse(e.data);
      return m.type === type && (!from || from === m.from);
    }).then(e => JSON.parse(e.data));
  }
  advertise() {
    if (this.ws?.readyState !== WebSocket.OPEN) return;
    const file = this.getFile();
    if (file) this.ws.send(JSON.stringify({type:"have", version:this.manifest.version}));
    this.onStatus(file ? "Sharing this resource" : "Connected · waiting for a file");
  }
  connection() {
    const pc = new RTCPeerConnection({iceServers: []});
    this.links.add(pc);
    return pc;
  }
  close(pc) {
    pc.close();
    this.links.delete(pc);
  }
  leave() {
    const ws = this.ws;
    this.ws = null;
    ws?.close();
    for (const pc of this.links) this.close(pc);
  }
  async serve(offer, ws) {
    const pc = this.connection();
    const timer = setTimeout(() => this.close(pc), 30000);
    function cleanup() { clearTimeout(timer); }
    pc.ondatachannel = ({channel}) => {
      channel.onclose = () => { cleanup(); this.close(pc); };
      channel.onmessage = ({data}) => {
        const index = Number(data);
        const file = this.getFile();
        if (!file || !Number.isInteger(index) || index < 0 || index >= this.manifest.chunks.length) {
          channel.close();
          return;
        }
        const start = index * this.manifest.chunk_size;
        channel.send(file.slice(start, start + this.manifest.chunk_size));
      };
    };
    try {
      await pc.setRemoteDescription({type:"offer", sdp:offer.sdp});
      const sdp = await localSDP(pc, await pc.createAnswer());
      ws.send(JSON.stringify({type:"answer", version:this.manifest.version, to:offer.from, sdp}));
    } catch (error) { cleanup(); this.close(pc); throw error; }
  }
  async receive(acceptChunk) {
    if (this.ws?.readyState !== WebSocket.OPEN) return;
    const found = this.message("found", 1500);
    this.ws.send(JSON.stringify({type:"find", version:this.manifest.version}));
    const {id} = await found;
    if (!id) return;
    const pc = this.connection();
    try {
      const channel = pc.createDataChannel("timetable");
      channel.binaryType = "arraybuffer";
      const sdp = await localSDP(pc, await pc.createOffer());
      const reply = this.message("answer", 6000, id);
      this.ws.send(JSON.stringify({type:"offer", version:this.manifest.version, to:id, sdp}));
      const answer = await reply;
      await pc.setRemoteDescription({type:"answer", sdp:answer.sdp});
      if (channel.readyState !== "open") await waitFor(channel, "open", 4500);
      for (let i = 0; i < this.manifest.chunks.length; i++) {
        const next = waitFor(channel, "message", 2000);
        channel.send(String(i));
        await acceptChunk(i, (await next).data);
      }
    } finally { this.close(pc); }
  }
}
