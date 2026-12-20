// Eerste start: waar komt de appdata?
import { h, api, attempt, button, jobNote, bytes, toast } from "../core.js";
import { foundList, restored } from "./system.js";

export default async function setup(root, done) {
  const box = h("div", { class: "glass panel", style: "width:min(520px,94vw)" });
  root.replaceChildren(h("div", { class: "login" }, h("div", { class: "brand" }, h("img", { src: "logo.svg", alt: "" }), "glassOS"), box));
  const choose = async (mount) => { if (await attempt(() => api("/api/appdata", { mount }))) done(); };
  const draw = async () => {
    const [data, { found }] = await Promise.all([api("/api/disks"), api("/api/backup/found")]);
    const rows = [h("div", { class: "row" }, h("span", { class: "grow" }, "Systeemschijf"), button("Kiezen", () => choose(""), "primary"))];
    for (const disk of data.disks.filter((d) => !d.system)) {
      for (const part of disk.parts.filter((p) => p.fstype)) {
        const mounted = part.mounts[0];
        rows.push(h("div", { class: "row" },
          h("span", { class: "grow cut" }, `${part.label || disk.model} · ${bytes(part.size)} · ${part.fstype}`),
          mounted ? button("Kiezen", () => choose(mounted))
            : button("Aankoppelen", () => attempt(() => api("/api/disks/mount", { device: part.path })).then(() => setTimeout(draw, 800)))));
      }
    }
    box.replaceChildren(h("h2", {}, "Waar komt de appdata?"), h("div", { class: "rows" }, rows),
      found.length ? [h("h2", {}, "Of zet een back-up terug"), h("div", { class: "rows" }, foundList(found, (r) => { restored(r); done(); }))] : "", jobNote(data.job) || "");
    if (data.job?.status === "bezig") setTimeout(draw, 1500);
  };
  draw().catch((e) => toast(e.message, "error"));
}
