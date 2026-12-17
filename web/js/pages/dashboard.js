import { h, api, every, bytes, meter } from "../core.js";
import { logo, address } from "./apps.js";

const history = { cpu: [], mem: [], down: [], up: [] };

function spark(values, max) {
  const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
  svg.setAttribute("viewBox", "0 0 100 30");
  svg.setAttribute("preserveAspectRatio", "none");
  const line = document.createElementNS(svg.namespaceURI, "polyline");
  const top = max || Math.max(...values, 1);
  line.setAttribute("points", values.map((v, i) => `${(i / 59) * 100},${29 - (v / top) * 27}`).join(" "));
  line.setAttribute("fill", "none");
  line.setAttribute("stroke", "var(--accent)");
  line.setAttribute("stroke-width", "1.4");
  line.setAttribute("vector-effect", "non-scaling-stroke");
  svg.append(line);
  return svg;
}
const card = (title, value, detail, chart) => h("div", { class: "panel glass stat" },
  h("h2", { class: "soft" }, title), h("b", {}, value), h("div", { class: "small soft" }, detail), chart);

export default async function dashboard(page) {
  const top = h("div", { class: "grid" });
  const lower = h("div", { class: "grid", style: "grid-template-columns:repeat(auto-fit,minmax(340px,1fr))" });
  page.append(h("div", { class: "head" }, h("h1", {}, "Dashboard")), top, lower);
  const draw = async () => {
    const data = await api("/api/dashboard");
    const live = data.live;
    const mem = (100 * live.mem_used) / live.mem_total;
    for (const [key, value] of [["cpu", live.cpu], ["mem", mem], ["down", live.down], ["up", live.up]]) {
      history[key].push(value);
      if (history[key].length > 60) history[key].shift();
    }
    const days = Math.floor(live.uptime / 86400);
    top.replaceChildren(
      card("Processor", `${Math.round(live.cpu)}%`, `${live.cores} kernen · belasting ${live.load.toFixed(2)}`, spark(history.cpu, 100)),
      card("Geheugen", `${Math.round(mem)}%`, `${bytes(live.mem_used)} van ${bytes(live.mem_total)}`, spark(history.mem, 100)),
      card("Download", `${bytes(live.down)}/s`, live.address, spark(history.down)),
      card("Upload", `${bytes(live.up)}/s`, `aan sinds ${days} d ${Math.floor(live.uptime / 3600) % 24} u`, spark(history.up)));
    lower.replaceChildren(
      h("div", { class: "panel glass" }, h("h2", {}, "Opslag"), h("div", { class: "rows" }, data.storage.map((s) =>
        h("a", { class: "row", href: "#/schijven" }, h("span", { class: "cut", style: "width:30%" }, s.name), h("span", { class: "grow" }, meter(s.percent)),
          h("span", { class: "small soft" }, `${bytes(s.used)} / ${bytes(s.total)}`))))),
      h("div", { class: "panel glass" }, h("h2", {}, "Apps"), h("div", { class: "rows" }, data.apps.length ? data.apps.map((a) =>
        h("a", { class: "row", href: address(a) || "#/apps", target: address(a) ? "_blank" : null, rel: "noopener" },
          h("span", { class: `dot ${a.state}` }), logo(a, 24), h("span", { class: "grow cut" }, a.title),
          h("span", { class: "small soft" }, a.state === "aan" ? "actief" : a.state === "deels" ? "deels actief" : "gestopt")))
        : h("a", { class: "row link", href: "#/app" }, "Eerste app toevoegen"))));
  };
  await draw();
  every(page, 2500, draw);
}
