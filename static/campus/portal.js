import { theme } from "./theme.js";
theme();
const $ = (id) => document.getElementById(id);
const files = {
  timetable: ["Class timetable", "Academic calendar · PDF · 21.7 KiB", "timetable.pdf"],
  notice: ["Campus notice", "Demonstration file · BIN · 256 KiB", "notice.bin"],
  sample1m: ["Small transfer sample", "Network lab · BIN · 1 MiB", "sample1m.bin"],
  sample8m: ["Large transfer sample", "Network lab · BIN · 8 MiB", "sample8m.bin"],
};
const ticket = new URLSearchParams(location.hash.slice(1)).get("client");
if (ticket) history.replaceState(null, "", "/");
let ws,
  secret,
  role,
  active = false,
  enhanced = false,
  sdk,
  joined,
  href;
const send = (data) => {
  if (ws.readyState === 1) ws.send(JSON.stringify(data));
};
function buttons() {
  document
    .querySelectorAll("#files button, .tabs button")
    .forEach((b) => (b.disabled = active || !secret || !!ticket));
}
for (const [rid, [title, desc]] of Object.entries(files)) {
  const row = document.createElement("div");
  row.className = "row";
  const pdf = rid === "timetable";
  row.innerHTML =
    '<div class="meta"><span class="file ' +
    (pdf ? "pdf" : "") +
    '">' +
    (pdf ? "PDF" : "BIN") +
    "</span><div><b>" +
    title +
    "</b><small>" +
    desc +
    '</small></div></div><button id="' +
    rid +
    '">Download ↓</button>';
  row.querySelector("button").onclick = () => download(rid, enhanced);
  $("files").append(row);
}
for (const mode of ["direct", "sdk"]) {
  $(mode).onclick = () => {
    enhanced = mode === "sdk";
    $("direct").setAttribute("aria-pressed", String(!enhanced));
    $("sdk").setAttribute("aria-pressed", String(enhanced));
    if (!enhanced) {
      sdk?.leave();
      joined = null;
      send({ type: "identity", peer: "" });
    }
    $("explain").textContent = enhanced
      ? "Share the latest verified file with peers while this tab is open. Switch to Direct HTTP to leave."
      : "Direct download from the university server.";
  };
}
async function connectSDK(rid) {
  const { Delivery, manifestFor } = await import("/static/sdk/client.js");
  if (!sdk) {
    sdk = new Delivery();
    // The SDK refreshes its signaling session before expiry. Keep the visitor
    // alias attached to the new identity without starting another transfer.
    sdk.status = () => {
      if (!ticket && joined && sdk.sessionId) send({ type: "identity", peer: sdk.sessionId });
    };
    sdk.onLink = (peer, open) => send({ type: "link", peer, open });
  }
  if (joined !== rid || !sdk.sessionId) {
    joined = null;
    await sdk.join(await manifestFor(rid));
    joined = rid;
  }
}
async function post(endpoint, data) {
  const res = await fetch("/campus/" + endpoint, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(data),
    signal: AbortSignal.timeout(46000),
  });
  if (!res.ok)
    throw Error(
      res.status === 409
        ? "File in use by the demo. Try again after the run."
        : "Session unavailable. Reconnect and try again.",
    );
  return res.json();
}
async function direct(rid, id) {
  const signal = AbortSignal.timeout(60000);
  const info = await fetch("/v1/catalog/" + rid, { cache: "no-store", signal });
  if (!info.ok) throw Error("File unavailable");
  const m = await info.json();
  if (m.rid !== rid || !/^[a-f0-9]{64}$/.test(m.version) || m.size > 8388608) throw Error("Invalid manifest");
  const r = await fetch("/v1/objects/" + m.version, {
    headers: { "X-ABED-Request-Id": id },
    signal,
    cache: "no-store",
  });
  if (r.status !== 200 || Number(r.headers.get("Content-Length")) !== m.size) throw Error("Invalid download");
  const data = await r.arrayBuffer();
  const digest = Array.from(new Uint8Array(await crypto.subtle.digest("SHA-256", data)), (v) =>
    v.toString(16).padStart(2, "0"),
  ).join("");
  if (digest !== m.version || data.byteLength !== m.size) throw Error("Integrity check failed");
  return {
    blob: new Blob([data], { type: rid === "timetable" ? "application/pdf" : "application/octet-stream" }),
    source: "Origin",
    event: { origin: data.byteLength, peer: 0, cache: 0 },
  };
}
async function download(rid, useSDK) {
  if (active) return;
  active = true;
  buttons();
  const token = secret;
  let id,
    peers,
    reported = false,
    first = null,
    last = -10;
  const bar = document.querySelector("progress");
  $("title").textContent = files[rid][0];
  $("receipt").hidden = false;
  $("save").hidden = $("preview").hidden = true;
  if (href) URL.revokeObjectURL(href);
  $("state").textContent = "Requesting";
  $("details").textContent = ticket ? "Waiting for the synchronized transfer…" : "Preparing your file…";
  if (!ticket) $("receipt").scrollIntoView({ behavior: "smooth", block: "nearest" });
  bar.value = 0;
  try {
    ({ id, peers } = await post("begin", { secret: token, rid, sdk: useSDK }));
    $("state").textContent = "Receiving";
    $("details").textContent = useSDK ? "Checking available delivery paths…" : "Downloading from origin…";
    performance.clearResourceTimings();
    const start = performance.now();
    function progress(n, total) {
      first ??= performance.now();
      bar.value = Math.floor((100 * n) / total);
      if (bar.value >= last + 10) {
        send({ type: "progress", percent: bar.value });
        last = bar.value;
      }
    }
    if (useSDK && !ticket) {
      try {
        await connectSDK(rid);
        send({ type: "ready", peer: sdk.sessionId, rid });
      } catch {
        if (!sdk) throw Error("SDK unavailable");
        sdk.leave();
        joined = null;
      }
    }
    const r = useSDK
      ? await sdk.load(rid, {
          requestId: id,
          consent: true,
          policy: role === "Sender" ? "whole" : "auto",
          progress,
          trial: role === "Receiver" ? { id, peers, setupMs: 2500 } : null,
        })
      : await direct(rid, id);
    const end = performance.now();
    const response =
      Math.min(
        end,
        first ?? end,
        ...performance
          .getEntriesByType("resource")
          .filter((x) => x.name.includes("/v1/objects/") && x.responseStart >= start)
          .map((x) => x.responseStart),
      ) - start;
    const { origin, peer, cache } = r.event;
    const sources = {};
    for (const a of r.attempts ?? []) if (a.bytes) sources[a.peer] = (sources[a.peer] ?? 0) + a.bytes;
    const choices = (r.choice?.rows ?? []).slice(0, 3).map((row) => ({ peer: row.id, score: row.value }));
    const result = { response, duration: end - start, origin, peer, cache, sources, choices };
    reported = true;
    await post("finish", { secret: token, id, result });
    bar.value = 100;
    $("state").textContent = "Verified";
    $("details").textContent =
      r.source +
      " · " +
      Math.round(result.duration) +
      " ms · " +
      r.blob.size.toLocaleString("en-US") +
      " bytes · SHA-256 matched";
    if (!ticket) {
      href = URL.createObjectURL(r.blob);
      $("save").download = files[rid][2];
      $("save").href = href;
      $("save").hidden = false;
      if (rid === "timetable") {
        $("preview").href = href;
        $("preview").hidden = false;
      }
    }
    return true;
  } catch (err) {
    if (id && !reported) await post("finish", { secret: token, id, result: null }).catch(() => {});
    $("state").textContent = "Interrupted";
    $("details").textContent = err.message;
    if (ticket) send({ type: "error" });
    return false;
  } finally {
    active = false;
    buttons();
  }
}
function connect() {
  buttons();
  ws = new WebSocket(
    location.origin.replace(/^http/, "ws") +
      "/campus/session" +
      (ticket ? "?client=" + encodeURIComponent(ticket) : ""),
  );
  ws.onmessage = async (e) => {
    const m = JSON.parse(e.data);
    if (m.type === "hello") {
      secret = m.secret;
      role = m.role;
      buttons();
      $("connection").textContent = "Connected";
      if (ticket) {
        $("participant").hidden = false;
        $("participant").textContent = m.name + " · Managed demo client";
        $("prefs").hidden = document.querySelector(".library").hidden = true;
      } else if (m.dashboard) {
        $("dashboard").href = m.dashboard;
        $("dashboard").hidden = false;
      }
    } else if (m.type === "prepare") {
      try {
        await connectSDK("notice");
        if (role === "Sender" && !(await download("notice", true))) return;
        send({ type: "ready", peer: sdk.sessionId, rid: "notice" });
      } catch {
        send({ type: "error" });
      }
    } else if (m.type === "download") await download("notice", m.sdk);
  };
  ws.onclose = () => {
    secret = null;
    sdk?.leave();
    joined = null;
    buttons();
    $("connection").textContent = "Reconnecting…";
    if (!ticket) setTimeout(connect, 1200);
  };
}
connect();
