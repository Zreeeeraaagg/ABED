import {inspect} from "./sdk/inspector.js";
import {Delivery, manifestFor} from "./sdk/client.js";

const el = id => document.getElementById(id);
const labels = {timetable:"Weekly timetable", notice:"Campus notice", sample1m:"1 MiB sample", sample8m:"8 MiB sample"};
const fmt = n => n.toLocaleString() + " B";
const history = [];
const attempts=[];
const run = crypto.randomUUID?.() ?? "insecure-context";
const client = new Delivery(run, record, status => el("sharing").textContent = status);
let current, view = 0, controller, url;
el("run").textContent = "Run " + run.slice(0, 8);

client.onRanking=inspect;
el("selector").onchange=()=>client.selector=el("selector").value;
client.onAttempts=rows=>{attempts.unshift(...rows);attempts.length=Math.min(attempts.length,200);};
client.onDecision=d=>el("candidates").textContent="Last lookup · "+d.peers.length+" candidates · "+d.peers.reduce((a,p)=>a+p.free,0)+" free slots";
function record(event) {
  history.unshift(event);
  if (history.length > 200) history.pop();
  el("empty").hidden = true;
  el("export").disabled = false;
  const row = document.createElement("li");
  for (const text of [labels[event.rid], event.policy, event.outcome === "ok" ? event.source : event.outcome,
      Math.round(event.elapsed_ms) + " ms", event.request_id.slice(0, 8)]) {
    const span = document.createElement("span");
    span.textContent = text;
    row.append(span);
  }
  el("history").prepend(row);
  if (el("history").children.length > 8) el("history").lastChild.remove();
}
el("export").onclick = () => {
  const link = document.createElement("a");
  link.href = URL.createObjectURL(new Blob([history.slice().reverse().concat(attempts.map(a=>({kind:"attempt",...a}))).map(r => JSON.stringify(r)).join("\n") + "\n"],
    {type:"application/x-ndjson"}));
  link.download = "delivery-" + run + ".jsonl";
  link.click();
  setTimeout(() => URL.revokeObjectURL(link.href), 1000);
};

async function metrics() {
  try {
    const res = await fetch("/api/metrics", {cache:"no-store"});
    const data = await res.json();
    if(data.gateway){
      const global=await fetch("/gateway/metrics",{cache:"no-store"}).then(r=>r.json());
      data.origin_bytes=global.bytes;
      data.origin_requests=global.gets;
    }
    el("total").textContent = fmt(data.origin_bytes);
    el("holders").textContent = data.holders;
    el("gets").textContent = data.origin_requests;
    el("health").textContent = data.log_errors ? "Logging unavailable" : "Origin online";
    el("health").className = data.log_errors ? "" : "ok";
    if(current){
      const rid=current.rid;
      const t=await fetch("/v1/status/"+rid,{cache:"no-store"}).then(r=>r.json());
      if(rid===current?.rid) el("tracker").textContent=t.ready?
        t.mode+" · "+t.window_count+" loads / 10 s · epoch "+t.mode_epoch+" · "+t.holders+" holders · "+t.busy+"/"+4*t.holders+" slots busy":
        "Tracker offline · HTTP available";
    }
  } catch {
    el("health").textContent = "Origin offline";
    el("health").className = "";
  }
}

function showCache() {
  const d = client.diagnostics();
  el("entries").textContent = d.entries + " / 2";
  el("retained").textContent = fmt(d.retainedBytes);
  el("release").disabled = !d.entries || !el("cancel").hidden;
}
el("release").onclick = () => {
  client.clearMemory();
  reset();
  el("detail").textContent = "Memory released. Load again to check browser storage.";
  showCache();
  metrics();
};

function clearLink() {
  el("open").hidden = true;
  el("open").removeAttribute("href");
  if (url) URL.revokeObjectURL(url);
  url = null;
}

function reset() {
  clearLink();
  el("progress").value = 0;
  el("source").textContent = "Ready";
  el("source").dataset.state = "";
  for (const name of ["origin", "peer", "cache", "elapsed", "waste", "tier"]) el(name).textContent = "—";
}

function describe(m) {
  current = m;
  const pdf = m.mime === "application/pdf";
  el("format").textContent = pdf ? "PDF" : "BIN";
  el("size").textContent = fmt(m.size);
  el("geometry").textContent = m.chunks.length + (m.chunks.length === 1 ? " chunk" : " chunks") + " · 4 KiB limit";
  el("version").textContent = m.version;
  el("load").textContent = "Load " + (m.rid.startsWith("sample") ? "sample" : m.rid);
}

async function select() {
  const token = ++view;
  controller?.abort();
  client.leave();
  current = null;
  el("candidates").textContent="";
  reset();
  el("cancel").hidden = true;
  el("load").disabled = el("share").disabled = true;
  el("share").checked = false;
  el("policy").disabled = false;
  el("sharing").textContent = "Sharing off";
  el("detail").textContent = "Reading manifest…";
  el("size").textContent = "Reading catalog…";
  el("geometry").textContent = el("version").textContent = "—";
  try {
    const manifest = await manifestFor(el("resource").value);
    if (token !== view) return;
    describe(manifest);
    showCache();
    el("detail").textContent = "Load a resource to verify its contents.";
    el("share").disabled = !window.RTCPeerConnection;
    if (el("share").disabled) el("sharing").textContent = "WebRTC unavailable · origin and cache enabled";
    el("load").disabled = false;
  } catch {
    if (token === view) el("detail").textContent = "Invalid or unavailable manifest. Choose a resource again.";
  }
}

el("share").onchange = async () => {
  const token = view;
  if (!el("share").checked) {
    client.leave();
    el("sharing").textContent = "Sharing off";
    return;
  }
  el("share").disabled = true;
  el("sharing").textContent = "Connecting…";
  try { await client.join(current); }
  catch {
    if (token === view) {
      client.leave();
      el("share").checked = false;
      el("sharing").textContent = "Could not connect. Try again.";
    }
  } finally { if (token === view) el("share").disabled = false; }
};

el("policy").onchange = () => {
  el("hint").textContent = ["manual","legacy"].includes(el("policy").value) ? "Enable sharing to try an eligible peer even in normal mode." : el("policy").value === "auto"
    ? "Use a verified local copy first, then a peer during a burst if sharing is on."
    : "Bypass browser and peer reads for this origin measurement.";
};

el("cancel").onclick = () => controller?.abort();
el("load").onclick = async () => {
  const token = view;
  controller = new AbortController();
  reset();
  el("source").textContent = "Loading";
  el("load").textContent="Load again";
  el("detail").textContent = "Checking the selected version…";
  el("load").disabled = el("policy").disabled = true;
  el("cancel").hidden = false;
  showCache();
  try {
    const result = await client.load(current.rid, {
      policy:["manual","legacy"].includes(el("policy").value)?"auto":el("policy").value,manual:el("policy").value==="legacy"?"legacy":el("policy").value==="manual", signal:controller.signal, consent:el("share").checked,
      progress:(n, total) => { if (view === token) el("progress").value = total ? n / total : 1; }
    });
    if (token !== view) return;
    const {manifest, blob, event, note} = result;
    if (manifest.version !== current.version) {
      client.leave();
      el("share").checked = false;
      el("sharing").textContent = "Updated file · reconnect to share";
    }
    describe(manifest);
    url = URL.createObjectURL(blob);
    const link = el("open");
    link.href = url;
    link.hidden = false;
    link.removeAttribute("download");
    link.textContent = "Open PDF";
    if (manifest.mime !== "application/pdf") {
      link.download = manifest.rid + ".bin";
      link.textContent = "Download BIN";
    }
    el("source").textContent = event.source;
    el("detail").textContent = "SHA-256 verified" + (note ? " · " + note : "") + " · Request " + event.request_id.slice(0,8);
    el("elapsed").textContent = Math.round(event.elapsed_ms) + " ms";
    for (const name of ["origin","peer","cache"]) el(name).textContent = fmt(result.bytes[name]);
    el("progress").value = 1;
    el("tier").textContent = result.tier === "memory" ? "Tab memory" : "Cache Storage";
    el("waste").textContent = fmt(result.bytes.discarded);
  } catch (err) {
    if (token !== view) return;
    el("source").textContent = err.name === "AbortError" ? "Canceled" : "Failed";
    el("source").dataset.state = "failed";
    el("load").textContent="Retry download";
    el("detail").textContent = err.name === "AbortError" ? "Delivery canceled." : err.message;
  } finally {
    if (token === view) {
      el("load").disabled = el("policy").disabled = false;
      el("cancel").hidden = true;
      showCache();
      metrics();
    }
  }
};
addEventListener("pagehide", () => { controller?.abort(); client.leave(); clearLink(); });
addEventListener("pageshow", e => { if (e.persisted) select(); });

async function init() {
  if (!window.isSecureContext || !crypto.subtle) throw Error("Use localhost or a trusted HTTPS address.");
  const items = await (await fetch("/v1/catalog", {cache:"no-store"})).json();
  const picker = el("resource");
  picker.replaceChildren(...items.map(m => new Option(labels[m.rid], m.rid)));
  picker.onchange = select;
  picker.disabled = false;
  await select();
  metrics();
  setInterval(() => { if (!document.hidden) metrics(); }, 2500);
}
init().catch(err => el("detail").textContent = err.message);
