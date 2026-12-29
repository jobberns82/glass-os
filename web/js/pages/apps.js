import { h, api, attempt, button, icon, iconButton, menu, toast, dialog, confirmDialog, every, renew, jobNote } from "../core.js";

export function logo(app, size = 52) {
  const style = `width:${size}px;height:${size}px;${size < 40 ? "border-radius:7px;font-size:12px" : ""}`;
  return app.logo ? h("img", { class: "logo", style, src: `/api/apps/${app.name}/logo?v=${app.logo}`, alt: "" })
    : h("span", { class: "logo", style }, (app.title || app.name).slice(0, 1).toUpperCase());
}
export const address = (app) => app.url || (app.port ? `${location.protocol === "https:" ? "http:" : location.protocol}//${location.hostname}:${app.port}` : "");

export const act = (name, action, service) => attempt(() => api(`/api/apps/${name}/action`, { action, service }));

export async function showLogs(name, service) {
  const data = await api(`/api/apps/${name}/logs${service ? `?service=${encodeURIComponent(service)}` : ""}`);
  const pre = h("pre", {}, data.logs || "Nog geen logregels");
  dialog(`Logs · ${service || name}`, pre, [], true);
  pre.scrollTop = pre.scrollHeight;
}

export async function showInfo(name) {
  const data = await api(`/api/apps/${name}/info`);
  dialog(`Info · ${name}`, h("div", { class: "stack" },
    h("dl", { class: "kv" }, h("dt", {}, "Appdata"), h("dd", {}, data.appdata), h("dt", {}, "Compose"), h("dd", {}, data.folder),
      data.containers.map((c) => [h("dt", {}, c.service), h("dd", {}, `${c.image} · ${c.status}`)])),
    h("h2", {}, "Mappen"), h("div", { class: "mono" }, data.mounts.map((m) => h("div", {}, m.host)))), [], true);
}

export function openTerminal(container) {
  import("./system.js").then(({ connect }) => {
    const box = h("div", { class: "terminal small-terminal" });
    const d = dialog(`Terminal · ${container}`, box, [], true);
    const stop = connect(box, container);
    d.el.addEventListener("close", stop);
  });
}

// De zes acties van een app, ook boven de editor gebruikt.
export function actions(app) {
  const running = app.state !== "uit";
  return [
    ["restart", "Herstarten", () => act(app.name, "restart")],
    [running ? "stop" : "play", running ? "Stoppen" : "Starten", () => act(app.name, running ? "stop" : "start")],
    ["edit", "Compose", () => { location.hash = `#/app/${app.name}`; }],
    ["info", "Info", () => attempt(() => showInfo(app.name))],
    ["log", "Logs", () => attempt(() => showLogs(app.name))],
    ["terminal", "Terminal", () => {
      const list = app.containers.filter((c) => c.state === "running");
      if (list.length) openTerminal(list[0].name);
      else attempt(async () => { throw new Error("De app draait niet"); });
    }],
  ];
}

function containers(app) {
  const d = dialog(`Containers · ${app.title}`, h("div", { class: "rows" }, app.containers.map((c) => h("div", { class: "row" },
    h("span", { class: `dot ${c.state === "running" ? "aan" : ""}` }), h("span", { class: "grow cut" }, c.service),
    h("span", { class: "small soft" }, c.status),
    iconButton("restart", "Herstarten", () => { act(app.name, "restart", c.service); d.close(); }),
    iconButton(c.state === "running" ? "stop" : "play", c.state === "running" ? "Stoppen" : "Starten", () => { act(app.name, c.state === "running" ? "stop" : "start", c.service); d.close(); }),
    iconButton("log", "Logs", () => attempt(() => showLogs(app.name, c.service))),
    iconButton("terminal", "Terminal", () => openTerminal(c.name))))), [], true);
}

function more(anchor, app) {
  const [restart, power, edit, info, logs, terminal] = actions(app);
  menu(anchor, [["edit", "Bewerken", edit[2]], restart, power, info, logs, terminal,
    app.containers.length > 1 && ["apps", "Containers", () => containers(app)],
    ["home", app.pinned ? "Van dashboard halen" : "Op dashboard tonen", () => attempt(() => api(`/api/apps/${app.name}/pin`, { on: !app.pinned }),
      app.pinned ? "Staat niet meer vast op het dashboard" : "Staat vast op het dashboard")],
    ["download", "Compose downloaden", () => { location.href = `/api/apps/${app.name}/compose`; }],
    ["shield", "Rechten herstellen", () => act(app.name, "rechten")],
    ["trash", "Verwijderen", () => confirmDialog(`${app.title} verwijderen`, "De containers en de compose worden verwijderd. De appdata blijft staan.", "Verwijderen",
      () => api(`/api/apps/${app.name}/action`, { action: "delete" }))],
  ]);
}

function tile(app) {
  const link = address(app);
  const state = app.state === "aan" ? "Actief" : app.state === "deels" ? "Deels actief" : "Gestopt";
  return h("div", { class: "tile glass", "data-app": app.name },
    link ? h("a", { class: "open", href: link, target: "_blank", rel: "noopener", draggable: "false", title: `${app.title} openen`, "aria-label": `${app.title} openen` }) : null,
    logo(app, 44),
    h("div", { class: "text" }, h("div", { class: "name cut" }, app.title),
      h("div", { class: "small soft cut" }, h("span", { class: `dot status ${app.state}`, title: state }), link ? new URL(link).host : state)),
    h("div", { class: "tools" }, iconButton("dots", "Meer", (e) => more(e.currentTarget, app))));
}

// Volgorde slepen: met de muis na een kleine beweging, met een vinger na even vasthouden.
// Een gewone klik opent de app zoals altijd.
function sortable(grid, done) {
  let tile = null, start = null, timer = 0, moved = false;
  const stopScroll = (e) => e.preventDefault();
  const noClick = (e) => { e.preventDefault(); e.stopPropagation(); };
  const begin = () => { moved = true; tile.classList.add("dragging"); addEventListener("touchmove", stopScroll, { passive: false }); };
  const end = () => {
    clearTimeout(timer);
    for (const [type, fn] of [["pointermove", move], ["pointerup", end], ["pointercancel", end], ["touchmove", stopScroll]]) removeEventListener(type, fn);
    if (tile && moved) {
      tile.classList.remove("dragging");
      addEventListener("click", noClick, { capture: true, once: true });
      setTimeout(() => removeEventListener("click", noClick, true), 50);
      done([...grid.children].map((t) => t.dataset.app));
    }
    tile = null;
  };
  const move = (e) => {
    const far = Math.hypot(e.clientX - start[0], e.clientY - start[1]) > 6;
    if (!moved && far) { if (e.pointerType === "mouse") begin(); else return end(); }
    if (!moved) return;
    const over = document.elementFromPoint(e.clientX, e.clientY)?.closest(".tile");
    if (!over || over === tile || over.parentNode !== grid) return;
    const box = over.getBoundingClientRect();
    if (e.clientX > box.left + box.width / 2) over.after(tile); else over.before(tile);
  };
  grid.addEventListener("pointerdown", (e) => {
    if (e.button || e.target.closest("button")) return;
    tile = e.target.closest(".tile");
    if (!tile) return;
    start = [e.clientX, e.clientY];
    moved = false;
    if (e.pointerType !== "mouse") timer = setTimeout(begin, 400);
    addEventListener("pointermove", move);
    addEventListener("pointerup", end);
    addEventListener("pointercancel", end);
  });
  return () => tile !== null;  // al vanaf het indrukken: de tegel onder de muis mag niet vervangen worden
}

// Beschikbare updates, per app een regel boven de tegels. Zonder updates staat er niets.
function updateRow(app, job, waits, redraw) {
  const [now, next] = app.versie;
  const version = !next ? "Nieuwe versie" : !now ? next : now === next ? `${next}, vernieuwd` : `${now} → ${next}`;
  const soft = (text) => h("span", { class: "small soft" }, text);
  return h("div", { class: "row" }, logo(app, 28), h("b", { class: "cut" }, app.title), h("span", { class: "grow cut small soft" }, version),
    job?.status === "mislukt" ? h("span", { class: "small error" }, "Bijwerken mislukt") : null,
    job?.status === "bezig" ? soft("Bezig met bijwerken…") : waits ? soft("Wacht op de vorige")
      : button("Bijwerken", async () => { await act(app.name, "update"); await redraw(); }, "primary", { symbol: "update" }));
}

export default async function apps(page) {
  const notes = h("div");
  const updates = h("div");
  const grid = h("div", { class: "tiles" });
  page.append(h("div", { class: "head" }, h("h1", { class: "grow" }, "Apps"),
    button("Updates zoeken", search), h("a", { class: "btn primary", href: "#/app" }, icon("plus"), "Nieuwe app")), notes, updates, grid);
  let shown = "", last = null, updating = new Set();
  const dragging = sortable(grid, (names) => attempt(() => api("/api/apps/order", { names })));
  const draw = async () => {
    const data = last = await api("/api/apps");
    if (dragging()) return;  // pas na het ophalen kijken: het slepen kan intussen begonnen zijn
    const signature = JSON.stringify(data);
    if (signature === shown) return;
    shown = signature;
    const fresh = data.apps.filter((a) => a.update);
    const busy = (a) => data.jobs[`app:${a.name}`]?.status === "bezig" || data.wacht.includes(a.name);
    for (const app of data.apps) if (updating.has(app.name) && !app.update && !busy(app)) toast(`${app.title} is bijgewerkt`);
    updating = new Set(fresh.filter(busy).map((a) => a.name));
    updates.replaceChildren(...(fresh.length ? [h("div", { class: "panel glass" },
      fresh.length > 1 ? h("div", { class: "head" }, h("h2", { class: "grow" }, "Updates"),
        button("Alles bijwerken", async () => { await attempt(() => api("/api/app-updates/all", {})); await draw(); }, "", { symbol: "update", disabled: fresh.some(busy) })) : null,
      h("div", { class: "rows" }, fresh.map((a) => updateRow(a, data.jobs[`app:${a.name}`], data.wacht.includes(a.name), draw))))] : []));
    notes.replaceChildren(...Object.values(data.jobs).filter((j) => j.key.startsWith("app") && !(j.status === "bezig" && fresh.some((a) => j.key === `app:${a.name}`)))
      .map((j) => jobNote(j, async () => { await api("/api/jobs/clear", { key: j.key }); shown = ""; draw(); })).filter(Boolean));
    for (const app of data.apps) {
      for (const outside of app.outside) {
        notes.append(h("div", { class: "note" }, `${app.title} gebruikt ${outside.pad} buiten de appdata. `,
          h("button", { type: "button", class: "link", onclick: () => confirmDialog("Eigenaar aanpassen", `Alles in ${outside.pad} krijgt eigenaar ${outside.uid}:${outside.gid}. Alleen nodig als de app er niet in kan schrijven.`, "Aanpassen",
            () => api(`/api/apps/${app.name}/give`, { path: outside.pad })) }, "Eigenaar aanpassen")));
      }
    }
    renew(grid, data.apps, tile, ({ update, versie, controle, ...rest }) => rest);  // updates staan niet op de tegel
  };
  // Zoeken gebeurt op de server; elke halve seconde kijken of het klaar is, zodat een update meteen verschijnt.
  async function searched(body) {
    await api("/api/app-updates/check", body);
    do { await draw(); if (last.zoekt) await new Promise((done) => setTimeout(done, 500)); } while (last.zoekt && page.isConnected);
  }
  async function search() {
    if (!await attempt(() => searched({}))) return;
    const unknown = last.apps.filter((a) => a.controle);
    if (unknown.length) toast(`Niet te controleren: ${unknown.map((a) => `${a.title} (${a.controle})`).join(", ")}`, "error");
    else if (!last.apps.some((a) => a.update)) toast("Alle apps zijn actueel");
  }
  await draw();
  every(page, 2500, draw);
  searched({ open: true }).catch(() => { /* de knop meldt fouten, dit gebeurt vanzelf */ });
}
