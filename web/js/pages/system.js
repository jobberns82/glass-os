// Taakbeheer, logboek, instellingen en terminal.
import { h, api, attempt, button, every, bytes, toast, dialog, confirmDialog, formDialog } from "../core.js";

export async function tasks(page) {
  let sort = "cpu";
  let data = { apps: [] };
  const body = h("tbody");
  const head = (key, label) => h("th", { class: key === "name" ? "" : "num", onclick: () => { sort = key; draw(); } }, label);
  page.append(h("div", { class: "head" }, h("h1", {}, "Taakbeheer")), h("div", { class: "panel glass" },
    h("table", {}, h("thead", {}, h("tr", {}, head("name", "App"), head("cpu", "Processor"), head("mem", "Geheugen"), head("net", "Netwerk"))), body)));
  const order = (list, key) => [...list].sort((a, b) => key === "name" ? (a.service || a.name).localeCompare(b.service || b.name) : b[key] - a[key]);
  const row = (item, label, kind) => h("tr", { class: kind }, h("td", {}, label), h("td", { class: "num" }, `${item.cpu.toFixed(1)}%`),
    h("td", { class: "num" }, bytes(item.mem)), h("td", { class: "num" }, `${bytes(item.net)}/s`));
  function draw() {
    body.replaceChildren(...order(data.apps, sort).flatMap((app) => [row(app, h("b", {}, app.name), ""),
      ...(app.containers.length > 1 ? order(app.containers, sort).map((c) => row(c, c.service || c.name, "sub")) : [])]));
    if (!data.apps.length) body.replaceChildren(h("tr", {}, h("td", { class: "soft", colspan: 4 }, "Er draaien geen containers")));
  }
  const load = async () => { data = await api("/api/tasks"); draw(); };
  await load();
  every(page, 3000, load);
}

export async function log(page) {
  const list = h("div", { class: "rows" });
  page.append(h("div", { class: "head" }, h("h1", {}, "Logboek")), h("div", { class: "panel glass" }, list));
  const { entries } = await api("/api/log");
  list.replaceChildren(...entries.map((e) => h("div", { class: "row" },
    h("span", { class: "small soft", style: "width:140px;flex:none" }, new Date(e.tijd * 1000).toLocaleString("nl-NL", { dateStyle: "short", timeStyle: "medium" })),
    h("span", { class: "small soft", style: "width:90px;flex:none" }, e.soort),
    h("span", { style: e.niveau === "fout" ? "color:var(--red)" : "" }, e.tekst))));
}

export async function settings(page) {
  const [data, disks] = await Promise.all([api("/api/settings"), api("/api/disks")]);
  const hostname = h("input", { value: data.hostname, name: "hostname" });
  const zone = h("select", { name: "timezone" }, data.timezones.map((z) => h("option", { value: z }, z)));
  zone.value = data.timezone;
  const mounts = disks.disks.filter((d) => !d.system).flatMap((d) => d.parts.filter((p) => p.mounts.length && /^(ext|xfs|btrfs)/.test(p.fstype)).map((p) => p.mounts[0]));
  const appdata = h("select", { name: "appdata" }, h("option", { value: "" }, "Systeemschijf"), mounts.map((m) => h("option", { value: m }, m)));
  if (disks.appdata && !mounts.includes(disks.appdata)) appdata.append(h("option", { value: disks.appdata }, `${disks.appdata} (niet aangekoppeld)`));
  appdata.value = disks.appdata;
  const auto = (await api("/api/backup/found")).auto;
  const backupDisk = h("select", { name: "backup" }, h("option", { value: "" }, "Automatische back-up uit"), mounts.map((m) => h("option", { value: m }, m)));
  if (auto && !mounts.includes(auto)) backupDisk.append(h("option", { value: auto }, `${auto} (niet aangekoppeld)`));
  backupDisk.value = auto;
  backupDisk.onchange = () => attempt(() => api("/api/backup/auto", { mount: backupDisk.value }), backupDisk.value ? "Back-up wordt gemaakt" : "Opgeslagen");
  const card = (title, content, action) => h("div", { class: "panel glass card" }, h("h2", {}, title), content, h("div", { class: "foot" }, action));
  page.append(h("div", { class: "head" }, h("h1", {}, "Instellingen")), h("div", { class: "grid cards" },
    card("Servernaam", hostname, button("Opslaan", () => attempt(() => api("/api/settings", { hostname: hostname.value }), "Opgeslagen"))),
    card("Tijdzone", zone, button("Opslaan", () => attempt(() => api("/api/settings", { timezone: zone.value }), "Opgeslagen"))),
    card("Appdata", [appdata, h("div", { class: "small soft" }, "Wijzigen verplaatst niets. Bestaande apps blijven op hun plek.")],
      button("Opslaan", () => attempt(() => api("/api/appdata", { mount: appdata.value }), "Opgeslagen"))),
    card("Wachtwoord", h("div", { class: "soft" }, data.user), button("Wijzigen", () => formDialog("Wachtwoord wijzigen",
      [{ name: "old", label: "Huidig wachtwoord", type: "password" }, { name: "new", label: "Nieuw wachtwoord", type: "password" }], "Wijzigen",
      async (v) => { await api("/api/password", v); toast("Wachtwoord gewijzigd"); }))),
    card("Back-up", [h("div", { class: "soft" }, "Apps, shares, gebruikers en instellingen in één bestand. Zonder appdata."),
      backupDisk, h("div", { class: "small soft" }, "Elke nacht een back-up op die schijf, de laatste 7 blijven bewaard. Het bestand bevat wachtwoordhashes en wachtwoorden uit compose-bestanden: bewaar het veilig.")],
      [h("a", { class: "btn", href: "/api/backup", download: "" }, "Downloaden"), button("Terugzetten", restore)]),
    card("Server", h("div", { class: "soft" }, data.hostname), [
      button("Herstarten", () => confirmDialog("Server herstarten", "Alle apps stoppen even. glassOS is na de herstart vanzelf weer bereikbaar.", "Herstarten",
        async () => { await api("/api/power", { what: "restart" }); waitForServer(); })),
      button("Afsluiten", () => confirmDialog("Server afsluiten", "De server gaat uit. Aanzetten kan alleen met de aan-knop op de server zelf.", "Afsluiten",
        async () => { await api("/api/power", { what: "shutdown" }); toast("De server wordt afgesloten"); }))])));
}

// Wat er is teruggezet en wat is overgeslagen.
export function restored(result) {
  const { done, skipped } = result;
  dialog("Back-up teruggezet", h("div", { class: "rows" },
    done.length ? done.map((d) => h("div", { class: "row" }, d)) : h("div", { class: "row soft" }, "Niets teruggezet"),
    skipped.map((s) => h("div", { class: "row soft" }, `Overgeslagen: ${s}`))));
}

// Back-ups die op aangekoppelde schijven staan, met een knop per back-up.
export function foundList(found, onDone) {
  return found.map((f) => h("div", { class: "row" },
    h("span", { class: "grow cut" }, h("div", {}, f.naam), h("div", { class: "small soft" }, `${new Date(f.tijd * 1000).toLocaleString("nl-NL", { dateStyle: "medium", timeStyle: "short" })} · ${bytes(f.grootte)}`)),
    button("Terugzetten", () => attempt(async () => { const result = await api("/api/backup/restore-file", { path: f.path }); onDone(result); }))));
}

// Kies een back-up van een schijf, of een bestand, en zet terug wat nog niet bestaat.
async function restore() {
  const { found } = await api("/api/backup/found");
  const input = h("input", { type: "file", accept: ".json,application/json" });
  input.onchange = () => attempt(async () => {
    let backup;
    try { backup = JSON.parse(await input.files[0].text()); } catch { throw new Error("Dit is geen back-up van glassOS"); }
    restored(await api("/api/backup/restore", { backup }));
  });
  if (!found.length) return input.click();
  dialog("Back-up terugzetten", h("div", { class: "rows" }, foundList(found, restored),
    h("div", { class: "row" }, h("span", { class: "grow soft" }, "Een bestand van je computer"), button("Kiezen…", () => input.click()))));
}

// Wacht tot de server weg is en weer terugkomt, en laad dan opnieuw.
function waitForServer() {
  dialog("Server herstart", h("div", { class: "soft" }, "Even geduld. Deze pagina laadt vanzelf opnieuw zodra de server terug is."));
  let gone = false;
  const check = async () => {
    try { await fetch("/api/session", { cache: "no-store" }); if (gone) return location.reload(); }
    catch { gone = true; }
    setTimeout(check, 3000);
  };
  setTimeout(check, 3000);
}

// Verbind een xterm met de server. Zonder container vraagt de server eerst het wachtwoord.
export function connect(box, container = "") {
  const term = new window.Terminal({ cursorBlink: true, fontSize: 13, theme: { background: "#10141f" } });
  const fit = new window.FitAddon.FitAddon();
  term.loadAddon(fit);
  term.open(box);
  const socket = new WebSocket(`${location.protocol === "https:" ? "wss" : "ws"}://${location.host}/ws/terminal?container=${encodeURIComponent(container)}`);
  socket.binaryType = "arraybuffer";
  const send = (value) => socket.readyState === 1 && socket.send(JSON.stringify(value));
  const resize = () => { if (box.isConnected) { fit.fit(); send({ size: [term.cols, term.rows] }); } };
  socket.onmessage = (e) => term.write(new Uint8Array(e.data));
  term.onData((data) => { send({ in: data }); if (data === "\r") setTimeout(resize, 300); });
  socket.onclose = () => term.write("\r\n[verbinding gesloten]\r\n");
  socket.onopen = () => { setTimeout(resize, 100); term.focus(); };
  const observer = new ResizeObserver(resize);
  observer.observe(box);
  return () => { observer.disconnect(); socket.close(); term.dispose(); };
}

export async function terminal(page) {
  const box = h("div", { class: "terminal" });
  page.append(h("div", { class: "head" }, h("h1", {}, "Terminal")), box);
  const stop = connect(box);
  addEventListener("hashchange", stop, { once: true });
}
