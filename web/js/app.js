// Schil: inloggen, zijbalk, meldingen en routes.
import { h, icon, api, attempt, button, themeSwitch, every, alive, dropReads } from "./core.js";
import dashboard from "./pages/dashboard.js";
import apps from "./pages/apps.js";
import editor from "./pages/editor.js";
import disks from "./pages/disks.js";
import { users, shares } from "./pages/accounts.js";
import files from "./pages/files.js";
import monitor from "./pages/monitor.js";
import { log, settings, terminal } from "./pages/system.js";
import updates from "./pages/updates.js";
import setup from "./pages/setup.js";

const NAV = [["dashboard", "home", "Dashboard", dashboard], ["monitor", "tasks", "Monitor", monitor], ["apps", "apps", "Apps", apps], ["schijven", "disk", "Schijven", disks],
  ["gebruikers", "users", "Gebruikers", users], ["shares", "share", "Shares", shares], ["bestanden", "folder", "Bestanden", files],
  ["updates", "update", "Updates", updates], ["instellingen", "gear", "Instellingen", settings],
  ["terminal", "terminal", "Terminal", terminal], ["logboek", "log", "Logboek", log]];
const root = document.getElementById("root");
let session;

function login() {
  const user = h("input", { name: "user", placeholder: "Gebruikersnaam", autocomplete: "username", required: true });
  const password = h("input", { name: "password", type: "password", placeholder: "Wachtwoord", autocomplete: "current-password", required: true });
  const error = h("div", { class: "small", style: "color:var(--red)" });
  const submit = async (event) => {
    event.preventDefault();
    try { await api("/api/login", { user: user.value, password: password.value }); start(); }
    catch (e) { error.textContent = e.message; password.select(); }
  };
  root.replaceChildren(h("div", { class: "login" },
    h("form", { class: "glass", onsubmit: submit },
      h("div", { class: "brand" }, h("img", { src: "logo.svg", alt: "" }), h("span", { class: "word" }, h("span", { class: "thin" }, "glass"), "OS")),
      user, password, error, h("button", { class: "btn primary", type: "submit" }, "Inloggen")),
    h("div", { class: "under" }, h("span", { class: "small soft" }, `v${session.version}`), themeSwitch())));
  user.focus();
}

const ignored = () => { try { return localStorage.getItem("glassos-negeren"); } catch (e) { return null; } };

async function alerts(box) {
  const data = await api("/api/warnings");
  const banners = data.warnings.map((w) => h("a", { class: "banner warn glass", href: w.link }, h("b", {}, w.tekst), h("span", { class: "link" }, "Bekijken")));
  if (data.update && data.update !== ignored()) {
    banners.unshift(h("div", { class: "banner glass update" }, h("span", { class: "grow" }, `glassOS ${data.update} is beschikbaar`),
      h("a", { class: "btn primary", href: "#/updates" }, "Bekijken"),
      button("Negeren", () => { try { localStorage.setItem("glassos-negeren", data.update); } catch (e) { /* geen opslag */ } alerts(box); })));
  }
  box.replaceChildren(...banners);
}

// Eén gemiste controle zegt nog niets; bij de tweede verschijnt de melding, met de tijd van de laatste gegevens.
function connection(bar) {
  let missed = 0, seen = new Date();
  return async () => {
    if (await alive()) { missed = 0; seen = new Date(); bar.hidden = true; return; }
    if (++missed < 2) return;
    dropReads();
    if (!bar.hidden) return;
    bar.replaceChildren(h("b", {}, "Geen verbinding met de server"),
      h("span", { class: "small soft" }, `Gegevens van ${seen.toLocaleTimeString("nl-NL", { hour: "2-digit", minute: "2-digit" })}`));
    bar.hidden = false;
  };
}

function shell() {
  const main = h("main");
  const banners = h("div", { class: "banners" });
  const view = h("div");
  const offline = h("div", { class: "banner warn glass offline", role: "status", hidden: true });
  main.append(offline, banners, view);
  const links = NAV.map(([id, symbol, label]) => h("a", { href: `#/${id}`, title: label, "data-id": id }, icon(symbol), h("span", {}, label)));
  // Op een smal scherm klapt het menu achter de menuknop.
  const toggle = (open) => { side.classList.toggle("open", open); burger.setAttribute("aria-expanded", String(open)); };
  const burger = h("button", { type: "button", class: "icon burger", title: "Menu", "aria-label": "Menu", "aria-expanded": "false",
    onclick: () => toggle(!side.classList.contains("open")) }, icon("menu"));
  const side = h("nav", { class: "side glass" },
    h("div", { class: "brand" }, h("img", { src: "logo.svg", alt: "" }), h("span", { class: "word" }, h("span", { class: "thin" }, "glass"), "OS")), burger,
    h("div", { class: "items" }, links,
      h("div", { class: "foot" }, themeSwitch(),
        h("button", { type: "button", class: "out", title: "Uitloggen", onclick: async () => { await attempt(() => api("/api/logout", {})); start(); } }, icon("logout"), h("span", {}, "Uitloggen")))));
  root.replaceChildren(h("div", { class: "shell" }, side, main));
  const route = () => {
    if (location.hash === "#/taakbeheer") return location.replace("#/monitor/taken");  // oude bladwijzers
    const [id = "dashboard", ...rest] = location.hash.replace(/^#\//, "").split("/");
    document.querySelectorAll("dialog").forEach((d) => { d.close(); d.remove(); });  // sluiten verbreekt ook een open terminal
    document.querySelector(".menu")?.remove();
    toggle(false);
    banners.classList.toggle("quiet", !id || id === "dashboard");  // daar staan waarschuwingen al onder Aandacht
    banners.classList.toggle("own", id === "updates");  // daar staat de nieuwe versie zelf al
    const page = h("section");
    view.replaceChildren(page);
    const known = id === "app" ? editor : NAV.find((n) => n[0] === id)?.[3] || dashboard;
    links.forEach((a) => a.classList.toggle("active", a.dataset.id === (id === "app" ? "apps" : id || "dashboard")));
    attempt(() => known(page, rest.map(decodeURIComponent), session));
  };
  window.onhashchange = route;
  route();
  attempt(() => alerts(banners));
  every(offline, 4000, connection(offline));
  every(banners, 30000, () => alerts(banners));
}

async function start() {
  try { session = await api("/api/session"); }
  catch (e) { root.replaceChildren(h("div", { class: "login" }, e.message)); setTimeout(start, 3000); return; }
  document.title = `${session.host} · glassOS`;
  if (!session.user) { window.onhashchange = null; login(); }
  else if (session.setup) setup(root, start);
  else shell();
}
start();
