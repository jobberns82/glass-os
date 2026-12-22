// Grafieken voor de monitor: kleine lijn voor in een tegel en een grafiek met uitlezing bij aanwijzen.
import { h, bits, bytes } from "./core.js";

const NS = "http://www.w3.org/2000/svg";
const svg = (tag, attrs = {}) => {
  const el = document.createElementNS(NS, tag);
  for (const [key, value] of Object.entries(attrs)) el.setAttribute(key, value);
  return el;
};
const number = (n, digits = 0) => n.toLocaleString("nl-NL", { maximumFractionDigits: digits });

export const FORMAT = {
  pct: (n) => `${number(n, n < 10 ? 1 : 0)}%`,
  bytes: (n) => bytes(n),
  bits: (n) => bits(n),
  rate: (n) => `${bytes(n)}/s`,
  temp: (n) => `${number(n)} °C`,
  mhz: (n) => (n >= 1000 ? `${number(n / 1000, 2)} GHz` : `${number(n)} MHz`),
  load: (n) => number(n, 2),
  watt: (n) => `${number(n, 1)} W`,
  rpm: (n) => `${number(n)} rpm`,
};

// Een rond maximum voor de as: 1, 2 of 5 keer een tiental.
export function nice(max) {
  if (!(max > 0)) return 1;
  const power = 10 ** Math.floor(Math.log10(max));
  const factor = max / power;
  return (factor <= 1 ? 1 : factor <= 2 ? 2 : factor <= 5 ? 5 : 10) * power;
}

const W = 600;
// Punt i van n, rechts uitgelijnd: met weinig geschiedenis groeit de lijn van rechts naar links in beeld.
const place = (i, n, full) => ((full - n + i) / Math.max(full - 1, 1)) * W;

export function spark(lines, { max, full = 60, height = 36 } = {}) {
  const top = max || nice(Math.max(...lines.flat(), 0));
  const el = svg("svg", { viewBox: `0 0 ${W} ${height}`, preserveAspectRatio: "none", class: "spark", "aria-hidden": "true" });
  lines.forEach((values, index) => {
    if (values.length < 2) return;
    const points = values.map((v, i) => `${place(i, values.length, full).toFixed(1)},${(height - 2 - (Math.min(v, top) / top) * (height - 4)).toFixed(1)}`);
    if (index === 0) el.append(svg("polygon", { points: `${points[0].split(",")[0]},${height} ${points.join(" ")} ${W},${height}`, class: "area" }));
    el.append(svg("polyline", { points: points.join(" "), class: `ln c${index + 1}` }));
  });
  return el;
}

const RANGE_TEXT = { "5m": "5 min geleden", "1u": "1 uur geleden", "24u": "24 uur geleden" };
function when(ms, range) {
  const date = new Date(ms);
  if (range === "24u") return date.toLocaleString("nl-NL", { weekday: "short", hour: "2-digit", minute: "2-digit" });
  return date.toLocaleTimeString("nl-NL", range === "5m" ? { hour: "2-digit", minute: "2-digit", second: "2-digit" } : { hour: "2-digit", minute: "2-digit" });
}

// lines: [{ key, label }]. max: vaste bovengrens (anders een rond getal boven de hoogste waarde).
export function chart({ title, unit, lines, max, small = false }) {
  const height = small ? 54 : 130;
  const format = FORMAT[unit];
  let data = { series: {}, range: "5m", full: 60, step: 5, at: Date.now() };
  let hover = null;
  const readout = h("div", { class: "readout" });
  const grid = [0.25, 0.5, 0.75].map((f) => svg("line", { x1: 0, x2: W, y1: height * f, y2: height * f, class: "gl" }));
  const picture = svg("svg", { viewBox: `0 0 ${W} ${height}`, preserveAspectRatio: "none", "aria-hidden": "true" });
  const top = h("span", { class: "ymax small soft" });
  const plot = h("div", { class: "plot", style: `height:${height}px` }, picture, top, h("span", { class: "ymin small soft" }, "0"));
  const from = h("span", {});
  const stats = h("div", { class: "small soft stats" });
  const el = h("div", { class: `chart${small ? " small" : ""}` },
    h("div", { class: "chart-head" }, h("h2", {}, title), readout), plot,
    small ? null : h("div", { class: "axis small soft" }, from, h("span", {}, "nu")), small ? null : stats);

  const values = (line) => data.series[line.key]?.[data.range] || [];
  function draw() {
    const all = lines.flatMap(values);
    const factor = unit === "bits" ? 8 : 1;                       // ronde as in de getoonde eenheid
    const limit = max || nice(Math.max(...all, 0) * 1.05 * factor) / factor;
    top.textContent = format(limit);
    picture.replaceChildren(...grid);
    lines.forEach((line, index) => {
      const list = values(line);
      if (list.length < 2) return;
      const points = list.map((v, i) => `${place(i, list.length, data.full).toFixed(1)},${(height - 2 - (Math.min(v, limit) / limit) * (height - 4)).toFixed(1)}`);
      if (index === 0) picture.append(svg("polygon", { points: `${points[0].split(",")[0]},${height} ${points.join(" ")} ${W},${height}`, class: "area" }));
      picture.append(svg("polyline", { points: points.join(" "), class: `ln c${index + 1}` }));
    });
    if (hover !== null) picture.append(svg("line", { x1: hover, x2: hover, y1: 0, y2: height, class: "cursor" }));
    from.textContent = RANGE_TEXT[data.range];
    // Uitlezing: bij aanwijzen de waarde op dat moment, anders de laatste.
    let at = null;
    if (hover !== null) at = Math.round((hover / W) * (data.full - 1));
    const shown = lines.map((line, index) => {
      const list = values(line);
      const i = at === null ? list.length - 1 : at - (data.full - list.length);
      const value = list[i];
      return h("span", { class: `c${index + 1}` }, lines.length > 1 ? `${line.label} ` : "", value === undefined ? "–" : format(value));
    });
    const moment = at === null ? [] : [h("span", { class: "soft small" }, when(data.at - (data.full - 1 - at) * data.step * 1000, data.range))];
    readout.replaceChildren(...moment, ...shown);
    stats.replaceChildren(...lines.map((line) => {
      const list = values(line);
      if (!list.length) return h("span", {}, "");
      const average = list.reduce((a, b) => a + b, 0) / list.length;
      return h("span", {}, `${lines.length > 1 ? `${line.label}: ` : ""}gemiddeld ${format(average)} · hoogste ${format(Math.max(...list))}`);
    }));
  }
  const point = (event) => {
    const box = plot.getBoundingClientRect();
    hover = Math.max(0, Math.min(W, ((event.clientX - box.left) / box.width) * W));
    draw();
  };
  plot.addEventListener("pointermove", point);
  plot.addEventListener("pointerdown", point);
  plot.addEventListener("pointerleave", () => { hover = null; draw(); });
  draw();
  return {
    el,
    update(series, range, ranges) {
      const info = ranges[range];
      data = { series, range, full: info.points, step: info.step, at: Date.now() };
      draw();
    },
  };
}
