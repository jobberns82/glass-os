// Map aanmaken, kopiëren, knippen, plakken en verwijderen.
import { h, api, attempt, button, iconButton, formDialog, confirmDialog, jobNote, every, bytes, icon } from "../core.js";

let clipboard = null;

export default async function files(page, [start]) {
  let path = start || "/";
  const selected = new Set();
  const crumbs = h("div", { class: "crumbs grow" });
  const notes = h("div");
  const list = h("div", { class: "rows" });
  const full = (name) => `${path === "/" ? "" : path}/${name}`;
  const mark = (move) => { if (selected.size) { clipboard = { sources: [...selected].map(full), move }; bar(); } };
  const remove = () => {
    if (!selected.size) return;
    const sources = [...selected].map(full);
    const what = sources.length === 1 ? selected.values().next().value : `${sources.length} items`;
    confirmDialog("Verwijderen", `${what} definitief verwijderen? Dit kan niet ongedaan worden gemaakt.`, "Verwijderen", async () => {
      await api("/api/files/delete", { sources });
      if (clipboard) clipboard.sources = clipboard.sources.filter((s) => !sources.includes(s));
      setTimeout(() => attempt(poll), 500);
    });
  };
  const tools = h("div", { style: "display:flex;gap:4px" });
  function bar() {
    tools.replaceChildren(...(path === "/" ? [] : [
      iconButton("plus", "Nieuwe map", () => formDialog("Nieuwe map", [{ name: "name", label: "Naam" }], "Aanmaken", async (v) => { await api("/api/files/folder", { path, name: v.name }); await draw(); })),
      iconButton("copy", "Kopiëren", () => mark(false)), iconButton("cut", "Knippen", () => mark(true)),
      iconButton("trash", "Verwijderen", remove),
      clipboard ? button(`Plakken (${clipboard.sources.length})`, () => attempt(async () => {
        await api("/api/files/paste", { path, ...clipboard });
        if (clipboard.move) clipboard = null;
        bar();
        setTimeout(() => attempt(poll), 500);
      }), "primary") : null].filter(Boolean)));
  }
  page.append(h("div", { class: "head" }, h("h1", {}, "Bestanden"), crumbs, tools), notes, h("div", { class: "panel glass" }, list));
  async function draw() {
    const data = await api(`/api/files?path=${encodeURIComponent(path)}`);
    path = data.path;
    selected.clear();
    const parts = path.split("/").filter(Boolean);
    crumbs.replaceChildren(h("button", { type: "button", class: "link", onclick: () => open("/") }, "Start"),
      ...parts.flatMap((p, i) => [h("span", { class: "soft" }, "/"), h("button", { type: "button", class: "link", onclick: () => open(`/${parts.slice(0, i + 1).join("/")}`) }, p)]));
    list.replaceChildren(...(data.entries.length ? data.entries.map((e) => {
      const box = path === "/" ? null : h("input", { type: "checkbox", "aria-label": `${e.name} selecteren`, onchange: (ev) => ev.target.checked ? selected.add(e.name) : selected.delete(e.name) });
      const symbol = icon(e.dir ? "folder" : "file");
      symbol.style.width = "17px";
      symbol.style.height = "17px";
      return h("div", { class: "row" }, box, symbol,
        e.dir ? h("button", { type: "button", class: "grow cut", style: "text-align:left", onclick: () => open(full(e.name)) }, e.name) : h("span", { class: "grow cut" }, e.name),
        h("span", { class: "small soft" }, e.dir ? "" : bytes(e.size)),
        h("span", { class: "small soft", style: "width:90px;text-align:right" }, e.mtime ? new Date(e.mtime * 1000).toLocaleDateString("nl-NL") : ""));
    }) : [h("div", { class: "row soft" }, "Lege map")]));
    bar();
  }
  const open = (next) => { path = next; attempt(draw); };
  async function poll() {
    const { jobs } = await api("/api/jobs");
    const job = jobs.bestanden;
    notes.replaceChildren(job && job.status !== "klaar" ? jobNote(job) : "");
    if (job && job.status !== "bezig") await draw();
    if (job && job.status === "klaar") await api("/api/jobs/clear", { key: "bestanden" });
  }
  await draw();
  every(page, 1500, async () => { const { jobs } = await api("/api/jobs"); if (jobs.bestanden) await poll(); });
}
