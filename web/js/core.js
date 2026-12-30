// Kleine hulpmiddelen: elementen, API, iconen, dialogen.
export function h(tag, props = {}, ...children) {
  const el = document.createElement(tag);
  for (const [key, value] of Object.entries(props || {})) {
    if (value === undefined || value === null || value === false) continue;
    if (key.startsWith("on")) el.addEventListener(key.slice(2), value);
    else if (key === "class") el.className = value;
    else if (["value", "checked", "disabled", "readOnly"].includes(key)) el[key] = value;
    else el.setAttribute(key, value === true ? "" : value);
  }
  el.append(...children.flat(Infinity).filter((c) => c !== null && c !== undefined && c !== false));
  return el;
}

const PATHS = {
  download: "M12 3v12M7 10l5 5 5-5M4 21h16",
  home: "M3 11l9-8 9 8M5 9v12h14V9", apps: "M4 4h6v6H4zM14 4h6v6h-6zM4 14h6v6H4zM14 14h6v6h-6z",
  disk: "M4 6h16v12H4zM4 13h16M8 16h.01", users: "M16 20v-2a4 4 0 00-4-4H6a4 4 0 00-4 4v2M9 10a4 4 0 100-8 4 4 0 000 8zM22 20v-2a4 4 0 00-3-3.9",
  share: "M18 8a3 3 0 100-6 3 3 0 000 6zM6 15a3 3 0 100-6 3 3 0 000 6zM18 22a3 3 0 100-6 3 3 0 000 6zM8.6 13.5l6.8 4M15.4 6.5l-6.8 4",
  folder: "M3 6a2 2 0 012-2h4l2 3h8a2 2 0 012 2v9a2 2 0 01-2 2H5a2 2 0 01-2-2z", file: "M6 2h8l5 5v15H6zM14 2v5h5",
  tasks: "M3 12h4l3 8 4-16 3 8h4", update: "M21 12a9 9 0 11-3-6.7M21 3v6h-6", gear: "M12 15a3 3 0 100-6 3 3 0 000 6zM19 12l2 1-2 4-2-1-2 1v3H9v-3l-2-1-2 1-2-4 2-1v-2L3 9l2-4 2 1 2-1V2h6v3l2 1 2-1 2 4-2 1z",
  terminal: "M4 6l6 6-6 6M12 19h8", log: "M8 6h13M8 12h13M8 18h13M3 6h.01M3 12h.01M3 18h.01",
  edit: "M12 20h9M16.5 3.5a2.1 2.1 0 013 3L7 19l-4 1 1-4z", restart: "M3 12a9 9 0 109-9 9 9 0 00-6.7 3M3 3v5h5",
  stop: "M6 6h12v12H6z", play: "M7 4l13 8-13 8z", info: "M12 22a10 10 0 100-20 10 10 0 000 20zM12 16v-5M12 8h.01",
  dots: "M5 12h.01M12 12h.01M19 12h.01", plus: "M12 5v14M5 12h14", trash: "M3 6h18M8 6V4h8v2M19 6l-1 15H6L5 6",
  x: "M6 6l12 12M18 6L6 18", menu: "M4 7h16M4 12h16M4 17h16", sun: "M12 17a5 5 0 100-10 5 5 0 000 10zM12 1v2M12 21v2M4 4l2 2M18 18l2 2M1 12h2M21 12h2M4 20l2-2M18 6l2-2",
  moon: "M21 13A9 9 0 1111 3a7 7 0 0010 10z", logout: "M9 21H5V3h4M16 17l5-5-5-5M21 12H9",
  copy: "M9 9h12v12H9zM5 15H3V3h12v2", cut: "M6 9a3 3 0 100-6 3 3 0 000 6zM6 21a3 3 0 100-6 3 3 0 000 6zM20 4L8 16M14 14l6 6M8 8l4 4",
  shield: "M12 22s8-4 8-10V5l-8-3-8 3v7c0 6 8 10 8 10z", back: "M19 12H5M12 19l-7-7 7-7",
};
export function icon(name) {
  const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
  for (const [k, v] of Object.entries({ viewBox: "0 0 24 24", fill: "none", stroke: "currentColor", "stroke-width": name === "dots" ? 3 : 1.7, "stroke-linecap": "round", "stroke-linejoin": "round", "aria-hidden": "true" })) svg.setAttribute(k, v);
  const path = document.createElementNS(svg.namespaceURI, "path");
  path.setAttribute("d", PATHS[name]);
  svg.append(path);
  return svg;
}
export const iconButton = (name, label, onclick, extra = {}) =>
  h("button", { type: "button", class: "icon", title: label, "aria-label": label, onclick, ...extra }, icon(name));
// Regels die aandacht vragen, op het dashboard en de Monitor.
export const attentionRows = (items) => items.map((i) => h("a", { class: "row", href: i.link },
  h("span", { class: `dot ${i.update ? "nieuw" : "deels"}` }), h("span", { class: "grow" }, i.tekst), h("span", { class: "link" }, "Bekijken")));
// Een knop met een trage actie toont "Bezig…" en is dan uitgeschakeld, zodat je niet twee keer klikt.
export const button = (label, onclick, kind = "", { symbol, ...extra } = {}) => {
  const face = symbol ? [icon(symbol), label] : [label];
  const el = h("button", { type: "button", class: `btn ${kind}`, ...extra, onclick: async (event) => {
    if (el.disabled) return;
    el.disabled = true;
    el.textContent = "Bezig…";
    try { await onclick(event); } finally { el.disabled = false; el.replaceChildren(...face); }
  } }, face);
  return el;
};

export class ApiError extends Error {
  constructor(message, data, status) { super(message); this.data = data; this.status = status; }
}
// Antwoordt de server? Een server die uit staat geeft vaak geen fout maar helemaal niets, vandaar de tijdslimiet.
export async function alive() {
  try { return (await fetch("/api/session", { cache: "no-store", signal: AbortSignal.timeout(6000) })).ok; } catch (e) { return false; }
}
// Bij een verbroken verbinding stoppen de wachtende opvragingen, zodat de pagina daarna meteen weer ververst.
let reading = new AbortController();
export function dropReads() { reading.abort(); reading = new AbortController(); }

export async function api(path, body) {
  let response;
  try {
    response = await fetch(path, body === undefined ? { signal: reading.signal } : { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
  } catch (e) {
    throw new ApiError("Geen verbinding met de server", {}, 0);
  }
  const data = await response.json().catch(() => ({}));
  if (response.status === 401 && path !== "/api/login") { location.reload(); }
  if (!response.ok) throw new ApiError(data.error || "Er ging iets mis", data, response.status);
  return data;
}

export function toast(message, kind = "") {
  const el = h("div", { class: `toast ${kind}` }, message);
  const box = document.getElementById("toasts");
  box.append(el);
  // Een venster ligt boven alles; de meldingen moeten er dus ook boven, anders zie je een fout niet.
  if (box.showPopover) { box.hidePopover(); box.showPopover(); }
  setTimeout(() => el.remove(), kind ? 7000 : 3000);
}
// Voer een actie uit en toon een fout in gewone taal.
export async function attempt(work, done) {
  try { const result = await work(); if (done) toast(done); return result ?? true; }
  catch (error) { toast(error.message, "error"); return false; }
}

export function dialog(title, content, actions = [], wide = false) {
  const close = () => { el.close(); el.remove(); };
  const el = h("dialog", { class: wide ? "wide" : "", onclose: () => el.remove() },
    h("div", { class: "head" }, h("h1", { class: "grow" }, title), iconButton("x", "Sluiten", () => close())),
    content, actions.length ? h("div", { class: "actions" }, actions) : null);
  document.body.append(el);
  el.showModal();
  return { el, close };
}
export function confirmDialog(title, text, label, work) {
  const box = dialog(title, h("div", {}, text), [
    button("Annuleren", () => box.close()),
    button(label, async () => { if (await attempt(work)) box.close(); }, "danger"),
  ]);
}
// Klein formulier in een venster.
export function formDialog(title, fields, label, submit) {
  const inputs = {};
  const rows = fields.map((f) => {
    if (f.type === "checkbox") {
      inputs[f.name] = h("input", { type: "checkbox", name: f.name });
      return h("label", { class: "check" }, inputs[f.name], f.label);
    }
    inputs[f.name] = h("input", { type: f.type || "text", name: f.name, value: f.value || "", autocomplete: f.type === "password" ? "new-password" : "off" });
    return h("label", { class: "field" }, f.label, inputs[f.name]);
  });
  const send = async (event) => {
    event.preventDefault();
    const values = Object.fromEntries(Object.entries(inputs).map(([k, i]) => [k, i.type === "checkbox" ? i.checked : i.value]));
    if (await attempt(() => submit(values))) box.close();
  };
  const box = dialog(title, h("form", { onsubmit: send }, rows,
    h("div", { class: "actions" }, h("button", { class: "btn primary", type: "submit" }, label))));
}

export function menu(anchor, items) {
  document.querySelector(".menu")?.remove();
  const el = h("div", { class: "menu" }, items.filter(Boolean).map(([name, label, run]) =>
    h("button", { type: "button", onclick: () => { close(); run(); } }, icon(name), label)));
  // Dicht bij een klik ernaast, bij Escape en bij scrollen.
  const away = (e) => { if (e.type === "keydown" ? e.key === "Escape" : !el.contains(e.target)) close(); };
  const close = () => { el.remove(); for (const type of ["click", "keydown", "scroll"]) removeEventListener(type, away, true); };
  document.body.append(el);
  const rect = anchor.getBoundingClientRect();
  el.style.top = `${Math.min(rect.bottom + 4, innerHeight - el.offsetHeight - 8)}px`;
  el.style.left = `${Math.max(8, Math.min(rect.right - el.offsetWidth, innerWidth - el.offsetWidth - 8))}px`;
  setTimeout(() => { if (el.isConnected) for (const type of ["click", "keydown", "scroll"]) addEventListener(type, away, true); });
}

// Netwerksnelheid: bytes per seconde in, getoond in bits per seconde.
export const bits = (n) => {
  const units = ["bit/s", "kbit/s", "Mbit/s", "Gbit/s"];
  let value = n * 8, i = 0;
  while (value >= 999.5 && i < units.length - 1) { value /= 1000; i++; }
  return `${value.toLocaleString("nl-NL", { maximumFractionDigits: i && value < 10 ? 1 : 0 })} ${units[i]}`;
};
export const bytes = (n) => {
  const units = ["B", "kB", "MB", "GB", "TB"];
  let i = 0;
  while (n >= 1000 && i < units.length - 1) { n /= 1000; i++; }
  return `${n.toLocaleString("nl-NL", { maximumFractionDigits: n < 10 && i ? 1 : 0 })} ${units[i]}`;
};
export const meter = (percent) => h("div", { class: "meter" }, h("i", { class: percent >= 90 ? "full" : "", style: `width:${percent}%` }));

// Vervang alleen wat veranderd is. De rest blijft staan, zodat een klik tijdens het verversen niet verloren gaat.
export function renew(box, items, make, facts = (item) => item) {
  const next = new Map(items.map((item) => {
    const key = JSON.stringify(facts(item));
    return [key, box.drawn?.get(key) || make(item)];
  }));
  box.drawn = next;
  const wanted = [...next.values()];
  for (const el of [...box.children]) if (!wanted.includes(el)) el.remove();
  wanted.forEach((el, i) => { if (box.children[i] !== el) box.insertBefore(el, box.children[i] || null); });
}

// Herhaal zolang de pagina open is.
export function every(page, ms, work) {
  const tick = async () => {
    if (!page.isConnected) return;
    // Een tabblad op de achtergrond hoeft niets te verversen.
    try { if (!document.hidden) await work(); } catch (e) { /* volgende ronde opnieuw */ }
    setTimeout(tick, ms);
  };
  setTimeout(tick, ms);
}

// Kleurthema's; de kleuren zelf staan in css/colors.css.
const COLORS = [["", "Standaard"], ["staal", "Staal"], ["grafiet", "Grafiet"], ["marine", "Marine"], ["bos", "Bos"], ["koper", "Koper"]];
export function colorPicker() {
  const chosen = document.documentElement.dataset;
  const finish = h("div", { class: "segment", role: "group", "aria-label": "Afwerking" });
  const box = h("div", { class: "samples", role: "group", "aria-label": "Kleurthema" });
  const draw = () => {
    finish.replaceChildren(...[["glas", "Glas"], ["effen", "Effen"]].map(([value, name]) =>
      h("button", { type: "button", class: chosen.finish === value ? "active" : "", "aria-pressed": String(chosen.finish === value), onclick: () => { window.setFinish(value); draw(); } }, name)));
    box.replaceChildren(...COLORS.map(([value, name]) =>
      h("button", { type: "button", "aria-pressed": String(chosen.color === value), onclick: () => { window.setColor(value); draw(); } },
        h("span", { class: "sample", "data-color": value }), name)));
  };
  draw();
  return h("div", { class: "panel glass" }, h("div", { class: "head" }, h("h2", { class: "grow" }, "Kleurthema"), finish), box);
}

export function themeSwitch() {
  const box = h("div", { class: "segment", role: "group", "aria-label": "Thema" });
  const draw = () => box.replaceChildren(...[["auto", "Auto", "Volg het systeem"], ["licht", null, "Licht"], ["donker", null, "Donker"]].map(([value, text, label]) =>
    h("button", { type: "button", title: label, "aria-label": label, class: document.documentElement.dataset.keuze === value ? "active" : "", onclick: () => { window.setTheme(value); draw(); } },
      text || icon(value === "licht" ? "sun" : "moon"))));
  draw();
  return box;
}

// Voortgang van een achtergrondtaak onder een onderdeel.
// Klaar zonder bijzonderheden hoeft niemand te lezen; bezig en mislukt wel.
export function jobNote(job, after) {
  if (!job || (job.status === "klaar" && !job.meldingen.length)) return null;
  const busy = job.status === "bezig";
  return h("div", { class: `note ${job.status === "mislukt" ? "error" : ""}` },
    h("div", { class: "row" }, `${job.titel}: ${busy ? "bezig…" : job.status === "mislukt" ? job.fout : "klaar"} `,
      h("button", { type: "button", class: "link", onclick: () => attempt(async () => {
        const { lines } = await api(`/api/jobs/output?key=${encodeURIComponent(job.key)}`);
        dialog(job.titel, h("pre", {}, lines.join("\n") || "Nog geen uitvoer"), [], true);
      }) }, "Logboek"),
      !busy && after ? [" · ", h("button", { type: "button", class: "link", onclick: after }, "Sluiten")] : null),
    job.meldingen.map((m) => h("div", {}, m)));
}

export function pickFolder(start, choose) {
  let path = start && start.startsWith("/") ? start : "/";
  const list = h("div", { class: "rows" });
  const where = h("div", { class: "soft mono" });
  const load = async (next) => {
    try {
      const data = await api(`/api/files?path=${encodeURIComponent(next)}`);
      path = data.path;
      where.textContent = path;
      const up = path === "/" ? null : h("button", { type: "button", class: "row", onclick: () => load(path.split("/").length > 2 ? path.slice(0, path.lastIndexOf("/")) : "/") }, icon("back"), "Terug");
      list.replaceChildren(...[up, ...data.entries.filter((e) => e.dir).map((e) =>
        h("button", { type: "button", class: "row", onclick: () => load(`${path === "/" ? "" : path}/${e.name}`) }, icon("folder"), e.name))].filter(Boolean));
    } catch (error) {
      if (next !== "/") load("/"); else toast(error.message, "error");
    }
  };
  const box = dialog("Kies een map", h("div", { class: "stack" }, where, h("div", { style: "max-height:50vh;overflow:auto" }, list)), [
    button("Kies deze map", () => { if (path === "/") return; box.close(); choose(path); }, "primary"),
  ]);
  load(path);
}
