const colors = { cyan: "var(--cyan)", purple: "var(--purple)", blue: "var(--blue)", amber: "var(--amber)" };
function axis(t) {
  if (t === 0) return "0";
  return Math.abs(t) >= 10000 ? (t / 1000).toFixed(1) + "k" : String(Math.round(t));
}
function plot(id, series, lines, base = 4) {
  const node = document.querySelector("#" + id + " .plot");
  const width = node.clientWidth,
    height = node.clientHeight;
  if (!series.length || width < 90 || height < 70) return;
  const big = node.parentElement.classList.contains("expanded") && width > 640;
  const left = big ? 66 : 39,
    right = width - 10,
    top = 12,
    bottom = height - (big ? 39 : 27);
  const end = series.at(-1)[0],
    start = end - 60000;
  let high = base;
  for (const [, select] of lines) for (const row of series) high = Math.max(high, select(row) ?? 0);
  const unit = 10 ** Math.floor(Math.log10(high / 4));
  high = Math.ceil(high / (4 * unit)) * 4 * unit;
  const x = (t) => left + ((right - left) * (t - start)) / 60000;
  const y = (v) => bottom - ((bottom - top) * v) / high;
  const chart = [];
  for (let i = 0; i <= 4; i++) {
    const value = (high * i) / 4,
      pos = y(value);
    chart.push(
      '<path d="M' + left + " " + pos + "H" + right + '" stroke="var(--line)" />',
      '<text x="' + (left - 10) + '" y="' + (pos + 4) + '" text-anchor="end">' + axis(value) + "</text>",
    );
    const tick = x(start + i * 15000);
    if (width > 340 || i % 2 === 0) {
      chart.push(
        '<text text-anchor="' +
          (i === 4 ? "end" : "middle") +
          '" x="' +
          tick +
          '" y="' +
          (height - 3) +
          '">' +
          (i === 4 ? "0s" : (i - 4) * 15 + "s") +
          "</text>",
      );
    }
  }
  for (const [key, select] of lines) {
    const color = colors[key];
    if (key === "amber") {
      const pos = y(select(series.at(-1)));
      chart.push(
        '<path d="M' +
          left +
          " " +
          pos +
          "H" +
          right +
          '" stroke="' +
          color +
          '" stroke-width="1.7" stroke-dasharray="6 5"/>',
      );
      continue;
    }
    let d = "",
      prev = null,
      first = null,
      last = null;
    for (const row of series) {
      const v = select(row);
      if (row[0] < start || v == null || !Number.isFinite(v)) {
        prev = null;
        continue;
      }
      const xx = +x(row[0]).toFixed(1),
        yy = +y(v).toFixed(1);
      if (first == null) first = xx;
      d += prev === null ? "M" + xx + " " + yy : "H" + xx + (prev !== yy ? "V" + yy : "");
      prev = yy;
      last = [xx, yy];
    }
    if (!d) continue;
    if (id === "demand") {
      chart.push('<path d="' + d + "V" + bottom + "H" + first + 'Z" fill="' + color + '" opacity=".09"/>');
    }
    chart.push(
      '<path d="' +
        d +
        '" stroke="' +
        color +
        '" stroke-width="' +
        (big ? 4 : 2.5) +
        '" fill="none" stroke-linejoin="round"/>',
    );
    if (prev !== null)
      chart.push(
        '<circle cx="' + last[0] + '" cy="' + last[1] + '" r="' + (big ? 6 : 4) + '" fill="' + color + '"/>',
      );
  }
  node.innerHTML =
    '<svg width="' +
    width +
    '" height="' +
    height +
    '" role="img" aria-label="' +
    node.parentElement.querySelector("h2").textContent +
    ' over 60 seconds">' +
    chart.join("") +
    "</svg>";
}
export function graphs(s) {
  const series = s.series;
  plot(
    "demand",
    series,
    [
      ["purple", (r) => r[2]],
      ["cyan", (r) => r[1]],
      ["amber", () => s.threshold],
    ],
    12,
  );
  const rate = document.getElementById("rate").getAttribute("aria-pressed") === "true";
  const lines = [
    ["blue", (r) => r[5] / 1024],
    ["purple", (r) => (r[3] + (!s.review ? r[10] : 0)) / 1024],
    ["cyan", (r) => r[4] / 1024],
  ];
  if (rate) {
    let j = 0;
    const speeds = series.map((row, i) => {
      while (j < i && row[0] - series[j + 1][0] >= 1000) j++;
      const prev = series[j];
      const seconds = Math.max(1, (row[0] - prev[0]) / 1000);
      return [
        row[0],
        ...lines.map(([, get]) => Math.max(0, get(row) - (prev[8] === row[8] ? get(prev) : 0)) / seconds),
      ];
    });
    plot(
      "bytes",
      speeds,
      lines.map(([color], i) => [color, (r) => r[i + 1]]),
      256,
    );
  } else plot("bytes", series, lines, 256);
  plot(
    "latency",
    series,
    [
      ["purple", (r) => (!s.review || r[8] === "direct" ? r[9] : null)],
      ["cyan", (r) => (r[8] === "sdk" ? r[6] : null)],
    ],
    100,
  );
}
