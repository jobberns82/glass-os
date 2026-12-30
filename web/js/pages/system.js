// Logboek, instellingen en terminal.
import { h, api, alive, colorPicker, attempt, button, bytes, toast, dialog, confirmDialog, formDialog } from "../core.js";

export async function log(page) {
  const list = h("div", { class: "rows" });
  page.append(h("div", { class: "head" }, h("h1", {}, "Logboek")), h("div", { class: "panel glass" }, list));
  const { entries } = await api("/api/log");
  list.replaceChildren(...entries.map((e) => h("div", { class: "row entry" },
    h("span", { class: "small soft when" }, new Date(e.tijd * 1000).toLocaleString("nl-NL", { dateStyle: "short", timeStyle: "medium" })),
    h("span", { class: "small soft kind" }, e.soort),
    h("span", { class: "text", style: e.niveau === "fout" ? "color:var(--red)" : "" }, e.tekst))));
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
  const security = h("label", { class: "check" }, h("input", { type: "checkbox", checked: data.security_updates,
    onchange: async (e) => { const box = e.currentTarget; if (!await attempt(() => api("/api/settings", { security_updates: box.checked }), "Opgeslagen")) box.checked = !box.checked; } }),
    "Automatisch installeren");
  const notify = h("div", { class: "stack" });
  drawNotify(notify);
  const cleaning = h("div", { class: "stack" });
  attempt(() => drawImages(cleaning));
  const card = (title, content, action) => h("div", { class: "panel glass card" }, h("h2", {}, title), content, h("div", { class: "foot" }, action));
  page.append(h("div", { class: "head" }, h("h1", {}, "Instellingen")), h("div", { class: "panel glass" }, h("h2", {}, "Kleurthema"), colorPicker()), h("div", { class: "grid cards" },
    card("Servernaam", hostname, button("Opslaan", () => attempt(() => api("/api/settings", { hostname: hostname.value }), "Opgeslagen"))),
    card("Tijdzone", zone, button("Opslaan", () => attempt(() => api("/api/settings", { timezone: zone.value }), "Opgeslagen"))),
    card("Appdata", [appdata, h("div", { class: "small soft" }, "Wijzigen verplaatst niets. Bestaande apps blijven op hun plek.")],
      button("Opslaan", () => attempt(() => api("/api/appdata", { mount: appdata.value }), "Opgeslagen"))),
    card("Veiligheidsupdates", [security, h("div", { class: "small soft" }, "Installeert alleen veiligheidsupdates van de distributie, zonder de server te herstarten.")], ""),
    card("Meldingen", notify, ""),
    card("Docker-images", cleaning, ""),
    card("Wachtwoord", h("div", { class: "soft" }, data.user), button("Wijzigen", () => formDialog("Wachtwoord wijzigen",
      [{ name: "old", label: "Huidig wachtwoord", type: "password" }, { name: "new", label: "Nieuw wachtwoord", type: "password" }], "Wijzigen",
      async (v) => { await api("/api/password", v); toast("Wachtwoord gewijzigd"); }))),
    card("Back-up", [h("div", { class: "soft" }, "Apps, shares, gebruikers en instellingen in één bestand. Zonder appdata."),
      h("div", { class: "small soft" }, "Het bestand bevat wachtwoordhashes en wachtwoorden uit compose-bestanden: bewaar het veilig.")],
      [h("a", { class: "btn", href: "/api/backup", download: "" }, "Downloaden"),
        h("a", { class: "btn", href: "/api/backup/composes", download: "" }, "Alle composes (zip)"), button("Terugzetten", restore)]),
    card("Server", h("div", { class: "soft" }, data.hostname), [
      button("Herstarten", () => confirmDialog("Server herstarten", "Alle apps stoppen even. glassOS is na de herstart vanzelf weer bereikbaar.", "Herstarten",
        async () => { await api("/api/power", { what: "restart" }); waitForServer(); })),
      button("Afsluiten", () => confirmDialog("Server afsluiten", "De server gaat uit. Aanzetten kan alleen met de aan-knop op de server zelf.", "Afsluiten",
        async () => { await api("/api/power", { what: "shutdown" }); toast("De server wordt afgesloten"); }))])));
}

const fromBase64 = (text) => Uint8Array.from(atob(text.replace(/-/g, "+").replace(/_/g, "/")), (c) => c.charCodeAt(0));

// Ongebruikte Docker-images: alleen wat geen enkele container of app nodig heeft.
async function drawImages(box) {
  const { items, total } = await api("/api/images");
  if (!items.length) return box.replaceChildren(h("div", { class: "soft" }, "Niets om op te ruimen"));
  box.replaceChildren(h("div", { class: "soft" }, `${items.length} ongebruikt · ${bytes(total)}`),
    h("div", { class: "foot" }, button("Opruimen", () => confirmDialog("Ongebruikte images verwijderen",
      `${items.length} images (${bytes(total)}) die geen enkele app gebruikt. Wat een app nodig heeft, blijft staan.`, "Verwijderen",
      async () => {
        const r = await api("/api/images/clean", {});
        toast(r.failed.length ? `${r.removed} verwijderd, ${r.failed.length} geweigerd door Docker: ${r.failed[0]}` : `${r.removed} images verwijderd, ${bytes(r.freed)} vrijgemaakt`, r.failed.length ? "error" : "");
        await drawImages(box);
      }))));
}

// Meldingen in de browser: per apparaat aan of uit.
async function drawNotify(box) {
  const ready = window.isSecureContext && "serviceWorker" in navigator && "PushManager" in window && "Notification" in window;
  if (!ready) return box.replaceChildren(h("div", { class: "soft" }, "Meldingen werken alleen via een https-adres, niet via het IP-adres. Op een iPhone eerst de pagina aan het beginscherm toevoegen."));
  let reg, sub;
  try {
    reg = await navigator.serviceWorker.register("/sw.js");
    sub = await reg.pushManager.getSubscription();
  } catch (error) {
    return box.replaceChildren(h("div", { class: "soft" }, "Deze browser ondersteunt geen meldingen."));
  }
  const again = () => drawNotify(box);
  box.replaceChildren(h("div", { class: "soft" }, sub ? "Aan op dit apparaat" : "Uit op dit apparaat"),
    h("div", { class: "small soft" }, "Alleen bij echte problemen, gebundeld, en niet tussen 23:00 en 07:00."),
    h("div", { class: "foot" }, sub ? [
      button("Testmelding", () => attempt(() => api("/api/push/test", {}), "Testmelding verstuurd")),
      button("Uitzetten", () => attempt(async () => { await api("/api/push/unsubscribe", { endpoint: sub.endpoint }); await sub.unsubscribe(); await again(); }))
    ] : button("Aanzetten", () => attempt(async () => {
      if ((await Notification.requestPermission()) !== "granted") throw new Error("Meldingen zijn geweigerd in de browser");
      const { key } = await api("/api/push");
      const made = await reg.pushManager.subscribe({ userVisibleOnly: true, applicationServerKey: fromBase64(key) });
      await api("/api/push/subscribe", made.toJSON());
      await again();
    }), "primary")));
}

// Kies een back-upbestand en zet terug wat nog niet bestaat.
function restore() {
  const input = h("input", { type: "file", accept: ".json,application/json" });
  input.onchange = () => attempt(async () => {
    let backup;
    try { backup = JSON.parse(await input.files[0].text()); } catch { throw new Error("Dit is geen back-up van glassOS"); }
    const { done, skipped } = await api("/api/backup/restore", { backup });
    dialog("Back-up teruggezet", h("div", { class: "rows" },
      done.length ? done.map((d) => h("div", { class: "row" }, d)) : h("div", { class: "row soft" }, "Niets teruggezet"),
      skipped.map((s) => h("div", { class: "row soft" }, `Overgeslagen: ${s}`))));
  });
  input.click();
}

// Wacht tot de server weg is en weer terugkomt, en laad dan opnieuw.
function waitForServer() {
  dialog("Server herstart", h("div", { class: "soft" }, "Even geduld. Deze pagina laadt vanzelf opnieuw zodra de server terug is."));
  let gone = false;
  const check = async () => {
    if (!await alive()) gone = true;
    else if (gone) return location.reload();
    setTimeout(check, 3000);
  };
  setTimeout(check, 3000);
}

// xterm is groot en alleen voor een terminal nodig, dus pas dan ophalen.
let loading = null;
const script = (src) => new Promise((resolve, reject) => {
  document.head.append(h("script", { src, onload: resolve, onerror: () => reject(new Error("De terminal kon niet worden geladen")) }));
});
function loadXterm() {
  if (!loading) {
    const style = new Promise((resolve) => document.head.append(h("link", { rel: "stylesheet", href: "vendor/xterm.css", onload: resolve, onerror: resolve })));
    loading = Promise.all([style, script("vendor/xterm.js").then(() => script("vendor/addon-fit.js"))]);
    loading.catch(() => { loading = null; });
  }
  return loading;
}

// Verbind een xterm met de server. Zonder container vraagt de server eerst het wachtwoord. Geeft de functie om te stoppen.
export function connect(box, container = "") {
  let stop = null, stopped = false;
  attempt(async () => {
    await loadXterm();
    if (!stopped) stop = open(box, container);
  });
  return () => { stopped = true; if (stop) stop(); stop = null; };
}

function open(box, container) {
  const term = new window.Terminal({ cursorBlink: true, fontSize: 13, theme: { background: "#10141f" } });
  const fit = new window.FitAddon.FitAddon();
  term.loadAddon(fit);
  const inner = h("div");  // zonder witruimte, anders past er een regel te veel in
  box.append(inner);
  term.open(inner);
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
