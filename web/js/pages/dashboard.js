import { h, api, every, bytes, bits, meter } from "../core.js";
import { FORMAT, spark } from "../chart.js";
import { logo, address } from "./apps.js";

const card = (title, value, detail, chart) => h("div", { class: "panel glass stat" },
  h("h2", { class: "soft" }, title), h("b", {}, value), h("div", { class: "small soft" }, detail), chart);

export default async function dashboard(page) {
  const top = h("div", { class: "grid" });
  const lower = h("div", { class: "grid", style: "grid-template-columns:repeat(auto-fit,minmax(340px,1fr))" });
  page.append(h("div", { class: "head" }, h("h1", {}, "Dashboard")), top, lower);
  const draw = async () => {
    const data = await api("/api/dashboard");
    const live = data.live;
    const days = Math.floor(live.uptime / 86400);
    top.replaceChildren(
      card("Processor", `${Math.round(live.cpu)}%`, `${live.threads} threads · belasting ${FORMAT.load(live.load)}`, spark([live.spark.cpu], { max: 100 })),
      card("Geheugen", `${Math.round(live.mem)}%`, `${bytes(live.mem_used)} van ${bytes(live.mem_total)}`, spark([live.spark["mem.pct"]], { max: 100 })),
      card("Download", bits(live.down), live.address, spark([live.spark["net.down"]])),
      card("Upload", bits(live.up), `aan sinds ${days} d ${Math.floor(live.uptime / 3600) % 24} u`, spark([live.spark["net.up"]])));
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
  every(page, 5000, draw);
}
