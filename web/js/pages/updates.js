import { h, api, attempt, button, dialog, every, jobNote, toast } from "../core.js";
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

async function showRelease(version, verb = "Bijwerken", path = "/api/updates/glassos") {
  const data = await api("/api/updates");
  const release = data.glassos.new?.version === version ? data.glassos.new : null;
  const box = dialog(`glassOS ${version}`, h("pre", {}, release?.notes || `Terug naar versie ${version}.`), [
    button(verb, async () => { if (await attempt(() => api(path, { version }))) { box.close(); waitFor(version); } }, "primary")]);
}

export default async function updates(page) {
  const own = h("div", { class: "panel glass" });
  const system = h("div", { class: "panel glass" });
  const apps = h("div", { class: "panel glass" });
  const notes = h("div");
  page.append(h("div", { class: "head" }, h("h1", { class: "grow" }, "Updates"), button("Zoeken", async () => {
    // Elk onderdeel apart: is het ene nog bezig, dan zoekt het andere toch.
    await attempt(() => api("/api/app-updates/check", {}));
    await attempt(() => api("/api/updates/refresh", {}));
    await attempt(() => draw(true));
  })), notes, own, system, apps);
  let busy = false, shown = "";
  async function draw(fresh) {
    const data = await api(`/api/updates${fresh ? "?fresh=1" : ""}`);
    const signature = JSON.stringify(data);
    if (signature === shown) return;  // niets nieuws: een geopende keuzelijst blijft staan
    shown = signature;
    const g = data.glassos;
    const was = busy;
    busy = data.job?.status === "bezig";
    // Klaar is een korte melding; alleen bezig en mislukt blijven staan.
    if (was && data.job?.status === "klaar") toast(`${data.job.titel}: klaar`);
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
    const working = data.apps.some((a) => a.wacht || a.job?.status === "bezig");
    const line = (text) => h("div", { class: "row" }, h("span", { class: "grow soft" }, text));
    apps.replaceChildren(h("div", { class: "head" }, h("h2", { class: "grow" }, "Apps"),
      data.apps.length > 1 ? button("Alles bijwerken", () => attempt(async () => { await api("/api/app-updates/all", {}); await draw(); }), "primary",
        { disabled: working }) : null),
      h("div", { class: "rows" }, data.apps.length ? data.apps.map((a) => {
        const [now, next] = a.versie;
        const version = !next ? "Nieuwe versie" : !now ? next : now === next ? `${next}, vernieuwd` : `${now} → ${next}`;
        const failed = a.job?.status === "mislukt";
        const soft = (text) => h("span", { class: "small soft" }, text);
        return h("div", { class: "row" }, logo(a, 32), h("span", { class: "grow cut" }, a.title),
          failed ? h("span", { class: "small error", title: a.job.fout }, "Bijwerken mislukt") : soft(version),
          a.job?.status === "bezig" ? soft("Bezig met bijwerken…") : a.wacht ? soft("Wacht op de vorige")
            : button("Bijwerken", async () => { await act(a.name, "update"); await draw(); }, "primary"));
      }) : data.zoekt ? line("Apps controleren…") : Object.keys(data.problemen).length ? null : line("Alle apps zijn actueel"),
      Object.entries(data.problemen).map(([reason, titles]) => line(`Niet te controleren: ${titles.join(", ")} (${reason})`))));
  }
  await draw();
  every(page, 3000, () => draw());
}
