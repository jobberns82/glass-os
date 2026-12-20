// Virtuele machines: overzicht, nieuwe machine, ISO-bestanden en het scherm.
import { h, api, attempt, button, iconButton, menu, dialog, confirmDialog, every, jobNote, toast, bytes, icon } from "../core.js";

const act = (name, action) => attempt(() => api(`/api/machines/${name}/action`, { action }));

function row(m) {
  const on = m.state === "aan";
  const facts = [m.title, m.memory && `${m.memory} GB`, m.cpus && `${m.cpus} ${m.cpus === 1 ? "kern" : "kernen"}`, m.disk && `${m.disk} GB schijf`].filter(Boolean).join(" · ");
  return h("div", { class: "row" },
    h("span", { class: `dot ${on ? "aan" : ""}`, title: on ? "Aan" : m.state === "pauze" ? "Gepauzeerd" : "Uit" }),
    h("b", { class: "cut name" }, m.name), h("span", { class: "grow small soft cut facts" }, facts),
    iconButton("screen", "Scherm", () => { location.hash = `#/machines/${m.name}`; }, { disabled: !on }),
    iconButton(on ? "stop" : "play", on ? "Afsluiten" : "Starten", () => act(m.name, on ? "stop" : "start")),
    iconButton("dots", "Meer", (e) => menu(e.currentTarget, [
      on && ["restart", "Herstarten", () => act(m.name, "restart")],
      on && ["x", "Uitzetten", () => confirmDialog(`${m.name} uitzetten`, "De machine gaat direct uit, zoals de stekker eruit trekken. Niet opgeslagen werk gaat verloren.", "Uitzetten", () => api(`/api/machines/${m.name}/action`, { action: "off" }))],
      m.iso && ["back", "ISO uitwerpen", () => act(m.name, "eject")],
      ["trash", "Verwijderen", () => on ? toast("Zet de machine eerst uit", "error")
        : confirmDialog(`${m.name} verwijderen`, "De machine en de virtuele schijf worden gewist. Dit is niet terug te draaien.", "Verwijderen", () => api(`/api/machines/${m.name}/action`, { action: "delete" }))],
    ])));
}

const isoOptions = (list) => [h("option", { value: "" }, list.length ? "Kies een ISO" : "Nog geen ISO"),
  ...list.map((i) => h("option", { value: i.path }, `${i.name} · ${bytes(i.size)} · ${i.place}`))];

// ISO kiezen: uit de lijst, uploaden, uit een map of via een link.
function isoPicker(data, place, refresh) {
  const select = h("select", { name: "iso" }, isoOptions(data.isos));
  const status = h("span", { class: "small soft" });
  const file = h("input", { type: "file", accept: ".iso", hidden: true, onchange: () => upload(file.files[0]) });
  const upload = (chosen) => {
    if (!chosen) return;
    const request = new XMLHttpRequest();
    request.open("PUT", `/api/machines/iso?place=${encodeURIComponent(place())}&name=${encodeURIComponent(chosen.name)}`);
    request.upload.onprogress = (e) => { status.textContent = `Uploaden ${Math.floor((e.loaded / e.total) * 100)} %`; };
    request.onload = async () => {
      let answer = {};
      try { answer = JSON.parse(request.responseText); } catch (e) { /* geen JSON */ }
      if (request.status !== 200) { status.textContent = ""; return toast(answer.error || "Uploaden mislukt", "error"); }
      status.textContent = "";
      await refresh(`/${chosen.name}`);
    };
    request.onerror = () => { status.textContent = ""; toast("Uploaden mislukt", "error"); };
    request.send(chosen);
  };
  const fromFolder = () => pickIso((path) => { select.append(h("option", { value: path }, path)); select.value = path; });
  const fromLink = () => {
    const url = h("input", { type: "url", placeholder: "https://…/systeem.iso", required: true });
    const box = dialog("ISO via link", h("form", { onsubmit: async (e) => {
      e.preventDefault();
      if (await attempt(() => api("/api/machines/iso/download", { url: url.value, place: place() }))) { box.close(); status.textContent = "Downloaden…"; }
    } }, h("label", { class: "field" }, "Link", url), h("div", { class: "actions" }, h("button", { class: "btn primary", type: "submit" }, "Downloaden"))));
    url.focus();
  };
  return { select, status, element: h("div", { class: "stack" }, select,
    h("div", { class: "line small" }, h("button", { type: "button", class: "link", onclick: () => file.click() }, "Uploaden"), " · ",
      h("button", { type: "button", class: "link", onclick: fromFolder }, "Uit een map"), " · ",
      h("button", { type: "button", class: "link", onclick: fromLink }, "Via link"), status, file)) };
}

function pickIso(choose) {
  let path = "/";
  const list = h("div", { class: "rows" });
  const where = h("div", { class: "soft mono" });
  const load = async (next) => {
    const data = await api(`/api/files?path=${encodeURIComponent(next)}`);
    path = data.path;
    where.textContent = path;
    const join = (name) => `${path === "/" ? "" : path}/${name}`;
    const up = path === "/" ? null : h("button", { type: "button", class: "row", onclick: () => attempt(() => load(path.slice(0, path.lastIndexOf("/")) || "/")) }, icon("back"), "Terug");
    list.replaceChildren(...[up, ...data.entries.filter((e) => e.dir || /\.iso$/i.test(e.name)).map((e) => h("button", { type: "button", class: "row",
      onclick: () => e.dir ? attempt(() => load(join(e.name))) : (box.close(), choose(join(e.name))) }, icon(e.dir ? "folder" : "file"), e.name, e.dir ? null : h("span", { class: "grow" }), e.dir ? null : h("span", { class: "small soft" }, bytes(e.size))))].filter(Boolean));
    for (const svg of list.querySelectorAll("svg")) svg.style.width = "16px";
  };
  const box = dialog("Kies een ISO", h("div", { class: "stack" }, where, h("div", { style: "max-height:50vh;overflow:auto" }, list)));
  attempt(() => load(path));
}

function create(data, done) {
  const field = (label, input) => h("label", { class: "field" }, label, input);
  const name = h("input", { name: "name", placeholder: "bijvoorbeeld windows", autocomplete: "off", required: true });
  const system = h("select", { name: "system" }, Object.entries(data.systems).map(([key, s]) => h("option", { value: key }, s.title)));
  const preferred = data.places.find((p) => !p.system) || data.places[0];
  const place = h("select", { name: "place" }, data.places.map((p) => h("option", { value: p.mount }, `${p.label} · ${bytes(p.free)} vrij`)));
  place.value = preferred.mount;
  const number = (key) => h("input", { name: key, type: "number", min: 1, required: true });
  const memory = number("memory"), cpus = number("cpus"), disk = number("disk");
  const defaults = () => { const s = data.systems[system.value]; memory.value = s.memory; cpus.value = s.cpus; disk.value = s.disk; };
  system.onchange = defaults;
  defaults();
  const iso = isoPicker(data, () => place.value, async (chosen) => {
    const fresh = await api("/api/machines");
    data.isos = fresh.isos;
    iso.select.replaceChildren(...isoOptions(fresh.isos));
    const match = fresh.isos.find((i) => i.path.endsWith(chosen));
    if (match) iso.select.value = match.path;
  });
  // Een download via een link loopt op de achtergrond; de lijst volgt vanzelf.
  const watch = setInterval(async () => {
    if (!box.el.isConnected) return clearInterval(watch);
    const fresh = await api("/api/machines");
    const job = fresh.jobs.iso;
    if (job?.status === "bezig") iso.status.textContent = `Downloaden ${job.regels.at(-1) || ""}`;
    else if (iso.status.textContent.startsWith("Downloaden")) {
      iso.status.textContent = job?.status === "mislukt" ? job.fout : "";
      const keep = iso.select.value;
      data.isos = fresh.isos;
      iso.select.replaceChildren(...isoOptions(fresh.isos));
      iso.select.value = keep || fresh.isos.at(-1)?.path || "";
    }
  }, 2000);
  const send = async (event) => {
    event.preventDefault();
    const values = { name: name.value.trim(), system: system.value, place: place.value, iso: iso.select.value,
      memory: memory.value, cpus: cpus.value, disk: disk.value };
    if (!values.iso) return toast("Kies een ISO", "error");
    if (await attempt(() => api("/api/machines", values))) { box.close(); done(); }
  };
  const box = dialog("Nieuwe machine", h("form", { class: "stack", onsubmit: send },
    h("div", { class: "grid two" }, field("Naam", name), field("Systeem", system)),
    field("Opslag", place), field("ISO", iso.element),
    h("div", { class: "grid three" }, field("Geheugen (GB)", memory), field("Kernen", cpus), field("Schijf (GB)", disk)),
    h("div", { class: "actions" }, h("button", { class: "btn primary", type: "submit" }, "Maken"))));
  name.focus();
}

async function screen(page, name) {
  const { default: RFB } = await import("../../vendor/novnc/core/rfb.js");
  const view = h("div", { class: "vnc" });
  const status = h("span", { class: "small soft" }, "Verbinden…");
  const frame = h("div", { class: "console" });
  const full = () => {
    if (document.fullscreenElement) return document.exitFullscreen();
    if (frame.requestFullscreen) return frame.requestFullscreen().catch(() => frame.classList.toggle("full"));
    frame.classList.toggle("full");  // iPhone: geen volledig-schermfunctie voor pagina's
  };
  let rfb;
  frame.append(h("div", { class: "head" },
    iconButton("back", "Terug", () => { location.hash = "#/machines"; }), h("h1", { class: "grow cut" }, name), status,
    button("Ctrl+Alt+Del", () => rfb?.sendCtrlAltDel()), iconButton("expand", "Volledig scherm", full)), view);
  page.append(frame);
  const url = `${location.protocol === "https:" ? "wss" : "ws"}://${location.host}/ws/machine?name=${encodeURIComponent(name)}`;
  rfb = new RFB(view, url, { wsProtocols: ["binary"] });
  rfb.scaleViewport = true;
  rfb.background = "transparent";
  rfb.addEventListener("connect", () => { status.textContent = ""; rfb.focus(); });
  rfb.addEventListener("disconnect", () => { status.textContent = "Verbinding verbroken"; });
  addEventListener("hashchange", () => rfb.disconnect(), { once: true });
}

export default async function machines(page, [name]) {
  if (name) return screen(page, name);
  const notes = h("div");
  const list = h("div", { class: "rows machines" });
  let data;
  page.append(h("div", { class: "head" }, h("h1", { class: "grow" }, "Machines"),
    button("Nieuwe machine", () => data.problem ? toast(data.problem, "error") : create(data, draw), "primary")),
    notes, h("div", { class: "panel glass" }, list));
  let shown = "";
  async function draw() {
    data = await api("/api/machines");
    const signature = JSON.stringify([data.machines, data.jobs, data.problem]);
    if (signature === shown) return;
    shown = signature;
    notes.replaceChildren(data.problem ? h("div", { class: "note" }, data.problem) : "",
      ...Object.values(data.jobs).filter((j) => j.key !== "iso" && (j.status !== "klaar" || j.meldingen.length))
        .map((j) => jobNote(j, async () => { await api("/api/jobs/clear", { key: j.key }); shown = ""; draw(); })));
    list.replaceChildren(...(data.machines.length ? data.machines.map(row) : [h("div", { class: "row soft" }, "Nog geen machines")]));
  }
  await draw();
  every(page, 2500, draw);
}
