import { theme } from "./theme.js";
import { graphs } from "./graphs.js";
theme("dark");
const $ = (id) => document.getElementById(id);
const fmt = (n) => (n == null ? "—" : n.toLocaleString("en-US", { maximumFractionDigits: 1 }));
const ms = (n) => (n == null ? "—" : fmt(n) + " ms");
const pct = (n) => (n == null ? "—" : fmt(n) + "%");
const size = (n) =>
  n == null
    ? "—"
    : n >= 1048576
      ? fmt(n / 1048576) + " MiB"
      : n >= 1024
        ? fmt(n / 1024) + " KiB"
        : fmt(n) + " B";
function put(id, text) {
  if ($(id).textContent !== String(text)) $(id).textContent = text;
}
function html(node, value) {
  if (node._content !== value) {
    node.innerHTML = value;
    node._content = value;
  }
}
function escape(text) {
  const span = document.createElement("span");
  span.textContent = text;
  return span.innerHTML;
}
const options = (min, max) =>
  Array.from({ length: max - min + 1 }, (_, i) => "<option>" + (min + i) + "</option>").join("");
$("threshold").innerHTML = options(1, 11);
$("threshold").value = "8";
$("count").innerHTML = options(9, 12);
$("count").value = "12";
let state,
  ws,
  pending = false,
  lastSeen = 0,
  expanded = null;
function controls() {
  const busy = state?.running,
    offline = !state || ws?.readyState !== 1;
  for (const id of ["burst", "step", "compare", "reset", "focus", "threshold", "count", "visible"]) {
    $(id).disabled = !!(busy || offline || pending || !state?.online);
  }
  $("stop").disabled = !busy || offline || pending;
  $("next").hidden = !(busy && state.manual && state.stage === "boundary");
  $("next").disabled = offline || pending;
  $("step").hidden = !$("next").hidden;
}
async function run(action) {
  if (pending) return;
  pending = true;
  controls();
  put("error", "");
  try {
    const count = +$("count").value,
      threshold = +$("threshold").value;
    const res = await fetch("/control/run", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        action,
        count,
        threshold,
        visible: $("visible").value === "1",
        rid: $("focus").value,
      }),
    });
    if (!res.ok) throw Error((await res.json()).error || "Cannot start demo");
  } catch (e) {
    put("error", e.message);
  } finally {
    pending = false;
    controls();
  }
}
for (const id of ["compare", "burst", "step", "next", "stop", "reset"]) $(id).onclick = () => run(id);
function range(high) {
  const last = +$("count").value;
  $("count").innerHTML = options(high + 1, 12);
  $("count").value = String(Math.max(high + 1, last));
}
$("threshold").onchange = () => {
  range(+$("threshold").value);
  run("threshold");
};
$("focus").onchange = () => run("focus");
function presentation(active) {
  document.body.classList.toggle("presenting", active);
  $("present").setAttribute("aria-pressed", String(active));
  put("present", active ? "Exit presentation" : "⛶  Present");
  if (state) graphs(state);
}
$("present").onclick = async () => {
  const activate = !document.body.classList.contains("presenting");
  presentation(activate);
  if (activate) await document.documentElement.requestFullscreen?.().catch(() => {});
  else if (document.fullscreenElement) await document.exitFullscreen();
};
function expand(card) {
  if (expanded) {
    expanded.classList.remove("expanded");
    expanded.querySelector("button.expand").textContent = "⛶";
  }
  expanded = card;
  document.body.classList.toggle("zoom", !!card);
  if (card) {
    card.classList.add("expanded");
    card.querySelector("button.expand").textContent = "Close ×";
    card.scrollTop = 0;
  }
  if (state) graphs(state);
}
for (const button of document.querySelectorAll(".expand"))
  button.onclick = () => expand(expanded ? null : button.closest(".card"));
document.addEventListener("fullscreenchange", () => {
  if (!document.fullscreenElement) {
    expand(null);
    presentation(false);
  }
});
window.addEventListener("keydown", (e) => {
  if (e.key === "Escape") {
    if (expanded) expand(null);
    else presentation(false);
  }
});
window.addEventListener("resize", () => {
  if (state) graphs(state);
});
$("rate").onclick = () => {
  const rate = $("rate").getAttribute("aria-pressed") !== "true";
  $("rate").setAttribute("aria-pressed", String(rate));
  put("rate", rate ? "Volume" : "Rate");
  put("bandLabel", rate ? "Payload over the last second · KiB/s" : "Cumulative payload per arm · KiB");
  if (state) graphs(state);
};
function status(s, current) {
  const d = s.detector,
    high = s.threshold,
    n = d.active ?? 0,
    assisted = d.mode === "assisted";
  let label = "Normal",
    tone = "cyan",
    rule = "Triggers at " + (high + 1) + " ABED requests";
  if (!s.online) {
    label = "Tracker offline";
    tone = "red";
    rule = "HTTP fallback available";
  } else if (assisted && d.cooldown_ms != null) {
    label = "Recovering";
    tone = "purple";
    rule = Math.ceil(d.cooldown_ms / 1000) + " s remaining at ≤ " + d.low + " active";
  } else if (assisted && (s.senders || current.peer)) {
    label = "Mitigation active";
    tone = "blue";
    rule = "WebRTC + origin fallback";
  } else if (assisted) {
    label = "Flash crowd detected";
    tone = "red";
    rule = "Above " + high + " · selecting peers";
  } else if (n >= Math.max(1, high - 2)) {
    label = n === high ? "At threshold" : "Near threshold";
    tone = "amber";
    rule = "Normal · " + (high + 1 - n) + " more to trigger";
  } else if (s.review && s.arm === "direct") {
    label = "Direct HTTP";
    tone = "purple";
    rule = "Control run · Redis bypassed";
  }
  put("mode", label);
  $("status").style.setProperty("--tone", "var(--" + tone + ")");
  put("rule", rule);
  put("active", n + s.plain);
  put(
    "peak",
    n + " ABED · " + s.plain + " direct · peak " + Math.max(s.totals.sdk.peak, s.totals.direct.peak),
  );
  put("browsers", s.connected);
  put("peers", s.senders + " sending now · " + current.contributors + " contributed");
  const total = current.origin + current.peer + current.cache;
  put("saving", total ? pct((100 * (current.peer + current.cache)) / total) : "—");
  put("saved", size(current.peer) + " peer · " + size(current.cache) + " cache");
  put("tracker", s.online ? "Redis online · updates every 200 ms" : "Redis unavailable");
  put("axis", s.stage === "complete" ? "Final 60 seconds · held for review" : "Live · last 60 seconds");
  put("key", "Threshold " + high);
}
function distribution(s, c) {
  const total = c.origin + c.peer + c.cache;
  const share = (v) => (total ? (v * 100) / total : 0);
  const a = share(c.origin),
    b = share(c.peer);
  document.querySelector(".ring").style.background = !total
    ? "var(--field)"
    : "conic-gradient(var(--purple) 0 " +
      a +
      "%,var(--cyan) " +
      a +
      "% " +
      (a + b) +
      "%,var(--blue) " +
      (a + b) +
      "% 100%)";
  put("verified", c.verified);
  put(
    "arm",
    !s.review
      ? "Portal · verified bytes"
      : (s.arm === "sdk" ? "ABED" : "Direct HTTP") + " · verified receiver bytes",
  );
  html(
    $("shares"),
    [
      ["Origin", c.origin, "purple"],
      ["Peer", c.peer, "cyan"],
      ["Cache", c.cache, "blue"],
    ]
      .map(
        ([name, value, color]) =>
          '<span class="source ' +
          color +
          '">' +
          name +
          "</span><p>" +
          size(value) +
          " · " +
          pct(share(value)) +
          "</p>",
      )
      .join(""),
  );
  put(
    "routing",
    "Origin GETs · worker 1 × " +
      c.workers[0] +
      " · worker 2 × " +
      c.workers[1] +
      " · " +
      c.failed +
      " failed",
  );
}
function comparison(s) {
  const { direct: a, sdk: b } = s.totals;
  const matched = s.review && a.verified === s.target && b.verified === s.target && !a.failed && !b.failed;
  const cost = (c) => c.issued + c.seedBytes;
  const ok = (c) => (c.verified + c.failed ? (100 * c.verified) / (c.verified + c.failed) : null);
  const rows = [
    ["Mean response", (c) => c.response, ms],
    ["Mean delivery", (c) => c.delivery, ms],
    ["p95 delivery", (c) => c.p95, ms],
    ["Peer delivery", (c) => c.peerTime, ms],
    ["Mean origin queue", (c) => (c.gets ? c.queue : null), ms],
    ["Receiver GETs", (c) => c.gets, fmt],
    ["Origin payload", (c) => c.issued, size],
    ["Peer payload", (c) => c.peer, size],
    ["Cache payload", (c) => c.cache, size],
    ["All-in origin GETs", (c) => c.gets + c.seedGets, fmt],
    ["All-in origin bytes", cost, size],
    ["Verified files", (c) => c.verified, fmt],
    ["Success rate", ok, pct],
  ];
  put(
    "method",
    !s.review
      ? "Portal activity · use Run comparison for matched trials"
      : a.peak || s.arm === "direct"
        ? s.target + " receivers per arm · cold caches · synchronized release"
        : "ABED only · run a comparison for the HTTP baseline",
  );
  html(
    $("compareRows"),
    rows
      .map(([title, get, format]) => {
        const x = a.peak ? get(a) : null,
          y = b.peak ? get(b) : null;
        const scale = Math.max(x ?? 0, y ?? 0, 1);
        const bar = (v, color) =>
          '<td class="measure ' +
          color +
          '" style="--size:' +
          ((v ?? 0) * 100) / scale +
          '%">' +
          (v == null ? "—" : format(v)) +
          "</td>";
        const delta = matched && x > 0 && y != null ? ((y - x) * 100) / x : null;
        return (
          "<tr><td>" +
          title +
          "</td>" +
          bar(x, "purple") +
          bar(y, "cyan") +
          '<td class="' +
          (delta < 0 ? "cyan" : "") +
          '">' +
          (delta > 0 ? "+" : "") +
          pct(delta) +
          "</td></tr>"
        );
      })
      .join(""),
  );
  put(
    "seed",
    "Sender setup · " +
      size(b.seedBytes) +
      " in " +
      b.seedGets +
      " GETs. " +
      (matched
        ? (cost(a) >= cost(b) ? size(cost(a) - cost(b)) + " less" : size(cost(b) - cost(a)) + " more") +
          " origin traffic including setup."
        : "All-in totals include this cost."),
  );
}
function network(s, current) {
  put(
    "netnote",
    s.review
      ? "Two sender sessions in addition to " +
          s.target +
          " receivers · " +
          (s.running ? "live" : "last run retained")
      : "Live portal sessions · one row per browser tab",
  );
  const routes = [
    ["Origin", current.origin, "purple"],
    ...Object.entries(current.allocation).map(([name, n]) => [name, n, "cyan"]),
    ["Cache", current.cache, "blue"],
  ];
  const total = current.origin + current.peer + current.cache;
  html(
    $("topology"),
    routes
      .map(
        ([name, value, color]) =>
          '<div class="route">' +
          escape(name) +
          " → Receivers · " +
          size(value) +
          '<i class="' +
          color +
          '" style="width:' +
          (total ? (100 * value) / total : 0) +
          '%"></i></div>',
      )
      .join(""),
  );
  html(
    $("clients"),
    s.clients
      .map((c) => {
        const ranking = c.ranking
          .map((r) => escape(r.name) + " " + r.score.toFixed(3) + (r.bytes ? " ✓" : ""))
          .join(" / ");
        return (
          "<tr><td>" +
          escape(c.name) +
          "</td><td>" +
          escape(c.agent) +
          "</td><td>" +
          escape(c.state) +
          (c.state === "Receiving" ? " " + c.progress + "%" : "") +
          (c.connected ? "" : "<small>Closed</small>") +
          "</td><td>" +
          escape(c.source || "—") +
          "</td><td>" +
          ms(c.duration) +
          "</td><td>" +
          size(c.sent) +
          "</td><td>" +
          (ranking || "—") +
          "</td></tr>"
        );
      })
      .join("") ||
      '<tr><td colspan="7">No connected browsers. Open the resource portal or start a demo.</td></tr>',
  );
}
function render(s) {
  state = s;
  lastSeen = Date.now();
  put("live", "Live");
  $("live").classList.remove("off");
  put("clock", new Date().toLocaleTimeString("en-GB"));
  $("portal").href = s.portal;
  if (!pending) {
    if (+$("threshold").value !== s.threshold) {
      $("threshold").value = s.threshold;
      range(s.threshold);
    }
    if (s.running) $("count").value = s.target;
    $("focus").value = s.focus;
  }
  put("step", "Start " + s.threshold + (s.threshold === 1 ? " request" : " requests"));
  put("next", "Add request " + (s.threshold + 1));
  put(
    "phase",
    s.note +
      (s.stage === "boundary" && s.manual ? " · advance within 28 seconds or continue automatically" : ""),
  );
  $("milestones").hidden = !s.review;
  $("detected").classList.toggle("done", s.detector.mode_epoch >= 1);
  $("mitigated").classList.toggle("done", s.totals.sdk.peer > 0);
  $("recovered").classList.toggle("done", s.detector.mode_epoch >= 2 && s.detector.mode === "normal");
  $("phase").classList.toggle("red", s.stage === "error");
  controls();
  const current = { ...s.totals[s.arm] };
  if (!s.review)
    for (const key of ["verified", "failed", "origin", "gets"]) current[key] += s.totals.direct[key];
  if (!s.review) current.workers = current.workers.map((n, i) => n + s.totals.direct.workers[i]);
  status(s, current);
  distribution(s, current);
  graphs(s);
  comparison(s);
  network(s, current);
  html(
    $("log"),
    s.events
      .map(
        (e) =>
          "<li><time>" +
          escape(e.time) +
          '</time><span class="' +
          (e.text.includes("Flash detected") ? "red" : e.text.includes("Mitigation") ? "cyan" : "") +
          '">' +
          escape(e.text) +
          "</span></li>",
      )
      .join("") || "<li>Start a demo to record detection, mitigation and recovery.</li>",
  );
}
function connect() {
  ws = new WebSocket(location.origin.replace(/^http/, "ws") + "/control/live");
  ws.onmessage = (e) => render(JSON.parse(e.data));
  ws.onclose = () => {
    put("live", "Disconnected");
    $("live").classList.add("off");
    put("phase", "Reconnecting · displaying the last snapshot");
    controls();
    setTimeout(connect, 1200);
  };
  controls();
}
setInterval(() => {
  if (lastSeen && Date.now() - lastSeen > 6000 && ws.readyState === 1) {
    lastSeen = 0;
    ws.close();
  }
}, 2000);
connect();
