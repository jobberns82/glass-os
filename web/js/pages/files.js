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
      return h("div", { class: "row" }, box, icon(e.dir ? "folder" : "file"),
        e.dir ? h("button", { type: "button", class: "grow cut", style: "text-align:left", onclick: () => open(full(e.name)) }, e.name) : h("span", { class: "grow cut" }, e.name),
        h("span", { class: "small soft" }, e.dir ? "" : bytes(e.size)),
        h("span", { class: "small soft", style: "width:90px;text-align:right" }, e.mtime ? new Date(e.mtime * 1000).toLocaleDateString("nl-NL") : ""));
    }) : [h("div", { class: "row soft" }, "Lege map")]));
    bar();
  }
  const open = (next) => { path = next; attempt(draw); };
  const clear = () => api("/api/jobs/clear", { key: "bestanden" });
  let before = "";
  async function poll() {
    const job = (await api("/api/jobs")).jobs.bestanden;
    const now = job?.status || "";
    if (now === before) return;
    before = now;
    notes.replaceChildren(jobNote(job, async () => { await clear(); await poll(); }) || "");
    // Alleen verversen als een taak net afgelopen is; anders raak je steeds je selectie kwijt.
    if (now === "klaar") { await clear(); before = ""; }
    if (now === "klaar" || now === "mislukt") await draw();
  }
  await draw();
  await poll();
  every(page, 1500, poll);
}
