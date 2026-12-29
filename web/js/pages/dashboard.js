import { h, api, attempt, attentionRows, every, renew, bytes, bits, meter } from "../core.js";
import { FORMAT, spark } from "../chart.js";
import { logo, address } from "./apps.js";

const card = (href, title, value, detail, chart) => h("a", { class: "panel glass stat", href },
  h("h2", { class: "soft" }, title), h("b", {}, value), h("div", { class: "small soft" }, detail || "\u00a0"), chart);  // ook leeg een regel hoog, dan staan de grafieken gelijk

// Vierkante tegel van een vastgezette app: klik opent de app.
const square = (app) => {
  const link = address(app);
  const state = app.state === "aan" ? "actief" : app.state === "deels" ? "deels actief" : "gestopt";
  return h("a", { class: "square glass", href: link || "#/apps", target: link ? "_blank" : null, rel: "noopener", title: `${app.title} · ${state}` },
    h("span", { class: `dot ${app.state}` }), logo(app, 52), h("span", { class: "name cut" }, app.title));
};

export default async function dashboard(page) {
  const top = h("div", { class: "grid" });
  const todo = h("div", { class: "rows" }, h("div", { class: "row soft" }, "Controleren…"));
  const tiles = h("div", { class: "squares" });
  const storage = h("div", { class: "rows" });
  page.append(h("div", { class: "head" }, h("h1", {}, "Dashboard")), top, h("div", { class: "panel glass" }, h("h2", {}, "Aandacht"), todo), tiles,
    h("div", { class: "panel glass" }, h("h2", {}, "Opslag"), storage));
  const draw = async () => {
    const data = await api("/api/dashboard");
    const live = data.live;
    const days = Math.floor(live.uptime / 86400);
    top.replaceChildren(
      card("#/monitor/cpu", "Processor", `${Math.round(live.cpu)}%`, `${live.threads} threads · belasting ${FORMAT.load(live.load)}`, spark([live.spark.cpu], { max: 100 })),
      card("#/monitor/mem", "Geheugen", `${Math.round(live.mem)}%`, `${bytes(live.mem_used)} van ${bytes(live.mem_total)}`, spark([live.spark["mem.pct"]], { max: 100 })),
      card("#/monitor/net", "Download", bits(live.down), live.address, spark([live.spark["net.down"]])),
      card("#/monitor/net", "Upload", bits(live.up), `aan sinds ${days} d ${Math.floor(live.uptime / 3600) % 24} u`, spark([live.spark["net.up"]])));
    renew(tiles, data.apps.length ? data.apps : [null], (app) => app ? square(app)
      : h("a", { class: "panel glass soft none", href: "#/apps" }, "Nog geen apps vastgezet. Kies bij Apps onder de drie puntjes voor Op dashboard tonen."));
    storage.replaceChildren(...data.storage.map((s) =>
      h("a", { class: "row", href: "#/schijven" }, h("span", { class: "cut", style: "width:30%" }, s.name), h("span", { class: "grow" }, meter(s.percent)),
        h("span", { class: "small soft" }, `${bytes(s.used)} / ${bytes(s.total)}`))));
  };
  // Los van de rest: zoeken naar systeemupdates kan even duren.
  const check = async () => {
    const { items } = await api("/api/attention");
    todo.replaceChildren(...items.length ? attentionRows(items) : [h("div", { class: "row" }, h("span", { class: "dot aan" }), "Alles in orde")]);
  };
  attempt(check);
  await draw();
  every(page, 5000, draw);
  every(page, 30000, check);
}
