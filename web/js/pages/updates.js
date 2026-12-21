import { h, api, attempt, button, bytes, confirmDialog, dialog, every, jobNote, toast } from "../core.js";
import { act, logo } from "./apps.js";

// Na bijwerken of terugdraaien wachten tot de nieuwe versie antwoordt.
function waitFor(version) {
  dialog("Bijwerken", h("div", {}, `glassOS ${version} wordt geïnstalleerd. De pagina ververst vanzelf.`));
  let tries = 0;
  const poll = async () => {
    tries++;
    try {
      const session = await api("/api/session");
      if (session.version === version) return location.reload();
    } catch (e) { /* de dienst herstart */ }
    if (tries > 150) return toast("Het bijwerken duurt te lang. Kijk in het logboek.", "error");
    setTimeout(poll, 2000);
  };
  setTimeout(poll, 2000);
}

export async function showRelease(version, verb = "Bijwerken", path = "/api/updates/glassos") {
  const data = await api("/api/updates");
  const release = data.glassos.new?.version === version ? data.glassos.new : null;
  const box = dialog(`glassOS ${version}`, h("pre", {}, release?.notes || `Terug naar versie ${version}.`), [
    button(verb, async () => { if (await attempt(() => api(path, { version }))) { box.close(); waitFor(version); } }, "primary")]);
}

export default async function updates(page) {
  const own = h("div", { class: "panel glass" });
  const system = h("div", { class: "panel glass" });
  const apps = h("div", { class: "panel glass" });
  const images = h("div", { class: "panel glass" });
  const notes = h("div");
  page.append(h("div", { class: "head" }, h("h1", { class: "grow" }, "Updates"), button("Zoeken", () => attempt(async () => {
    await api("/api/updates/refresh", {});
    await api("/api/app-updates/check", {});
    await draw(true);
  }))), notes, own, system, apps, images);
  let busy = false;
  async function draw(fresh) {
    const data = await api(`/api/updates${fresh ? "?fresh=1" : ""}`);
    const g = data.glassos;
    busy = data.job?.status === "bezig";
    notes.replaceChildren(jobNote(data.job) || "");
    const older = h("select", { style: "width:auto", "aria-label": "Oudere versie" }, g.older.map((v) => h("option", { value: v }, v)));
    if (g.previous) older.value = g.previous;
    own.replaceChildren(h("h2", {}, "glassOS"), h("div", { class: "rows" },
      h("div", { class: "row" }, h("span", { class: "grow" }, `Versie ${g.current}${g.problem ? ` · ${g.problem}` : g.new ? "" : " · actueel"}`),
        g.new ? button("Bekijken", () => showRelease(g.new.version), "primary") : null),
      g.older.length || g.previous ? h("div", { class: "row" }, h("span", { class: "grow" }, "Terugdraaien"),
        g.older.length ? older : h("span", {}, g.previous),
        button("Terugdraaien", () => { const v = g.older.length ? older.value : g.previous; attempt(() => showRelease(v, "Terugdraaien", "/api/updates/rollback")); })) : null));
    system.replaceChildren(h("h2", {}, "Systeem"), h("div", { class: "rows" },
      h("div", { class: "row" }, h("span", { class: "grow" }, data.system.length ? `${data.system.length} updates beschikbaar` : "Geen updates bekend"),
        data.system.length ? button("Systeem bijwerken", () => attempt(async () => { await api("/api/updates/system", {}); await draw(); }), "primary", { disabled: busy }) : null),
      data.system.map((p) => h("div", { class: "row small" }, h("span", { class: "grow" }, p.name), h("span", { class: "soft" }, `${p.old} → ${p.new}`)))));
    apps.replaceChildren(h("div", { class: "head" }, h("h2", { class: "grow" }, "Apps"),
      data.apps.length > 1 ? button("Alles bijwerken", () => attempt(async () => { await api("/api/app-updates/all", {}); await draw(); }), "primary") : null),
      h("div", { class: "rows" }, data.apps.length ? data.apps.map((a) => {
        const [now, next] = a.versie || [];
        return h("div", { class: "row" }, logo(a, 32), h("span", { class: "grow cut" }, a.title),
          h("span", { class: "small soft" }, next ? (now ? `${now} → ${next}` : next) : "Nieuwe versie"),
          button("Bijwerken", async (e) => { e.currentTarget.disabled = true; await act(a.name, "update"); await draw(); }, "primary"));
      }) : h("div", { class: "row" }, h("span", { class: "grow soft" }, "Alle apps zijn actueel"))));
  }
  async function drawImages() {
    const { items, total } = await api("/api/images");
    images.replaceChildren(h("h2", {}, "Docker-images"), h("div", { class: "rows" },
      h("div", { class: "row" }, h("span", { class: "grow" }, items.length ? `${items.length} ongebruikt · ${bytes(total)}` : "Niets om op te ruimen"),
        items.length ? button("Opruimen", () => confirmDialog("Ongebruikte images verwijderen",
          `${items.length} images (${bytes(total)}) die geen enkele app gebruikt. Wat een app nodig heeft, blijft staan.`, "Verwijderen",
          async () => {
            const r = await api("/api/images/clean", {});
            toast(r.failed.length ? `${r.removed} verwijderd, ${r.failed.length} geweigerd door Docker: ${r.failed[0]}` : `${r.removed} images verwijderd, ${bytes(r.freed)} vrijgemaakt`, r.failed.length ? "error" : "");
            await drawImages();
          })) : null),
      items.map((i) => h("div", { class: "row small" }, h("span", { class: "grow cut" }, i.tags.join(", ") || i.id.replace("sha256:", "").slice(0, 12)),
        h("span", { class: "soft" }, bytes(i.size))))));
  }
  await draw();
  await drawImages();
  every(page, 3000, draw);
}
