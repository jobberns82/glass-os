// Schil: inloggen, bovenbalk met tabbladen, meldingen en routes.
import { h, icon, api, attempt, button, iconButton, themeSwitch, every, dialog } from "./core.js";
import dashboard from "./pages/dashboard.js";
import apps from "./pages/apps.js";
import editor from "./pages/editor.js";
import disks from "./pages/disks.js";
import { users, shares } from "./pages/accounts.js";
import files from "./pages/files.js";
import { tasks, log, settings, terminal } from "./pages/system.js";
import updates, { showRelease } from "./pages/updates.js";
import setup from "./pages/setup.js";

const NAV = [["dashboard", "home", "Dashboard", dashboard], ["apps", "apps", "Apps", apps], ["schijven", "disk", "Schijven", disks],
  ["gebruikers", "users", "Gebruikers", users], ["shares", "share", "Shares", shares], ["bestanden", "folder", "Bestanden", files],
  ["taakbeheer", "tasks", "Taakbeheer", tasks], ["updates", "update", "Updates", updates], ["instellingen", "gear", "Instellingen", settings],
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
    banners.unshift(h("div", { class: "banner glass" }, h("span", { class: "grow" }, `glassOS ${data.update} is beschikbaar`),
      button("Bekijken", () => showRelease(data.update), "primary"),
      button("Negeren", () => { try { localStorage.setItem("glassos-negeren", data.update); } catch (e) { /* geen opslag */ } alerts(box); })));
  }
  box.replaceChildren(...banners);
}

// Vaste tabbladen bovenin; de rest staat achter het tandwiel.
const TABS = ["dashboard", "apps", "schijven", "gebruikers", "shares", "bestanden", "updates"];

function shell() {
  const main = h("main");
  const banners = h("div", { class: "banners" });
  const view = h("div");
  main.append(banners, view);
  const link = (id, symbol, label, cls = "") => h("a", { href: `#/${id}`, "data-id": id, class: cls }, symbol ? icon(symbol) : null, h("span", {}, label));
  const tabs = NAV.filter((n) => TABS.includes(n[0])).map(([id, , label]) => link(id, null, label));
  const extra = NAV.filter((n) => !TABS.includes(n[0])).map(([id, symbol, label]) => link(id, symbol, label));
  // Op een smal scherm staan alle onderdelen in het menu achter de menuknop.
  const narrow = NAV.filter((n) => TABS.includes(n[0])).map(([id, symbol, label]) => link(id, symbol, label, "narrow-only"));
  const toggle = (open) => { more.classList.toggle("open", open); gear.setAttribute("aria-expanded", String(open)); };
  const gear = h("button", { type: "button", class: "icon gear", title: "Menu", "aria-label": "Menu", "aria-expanded": "false",
    onclick: (event) => { event.stopPropagation(); toggle(!more.classList.contains("open")); } }, icon("gear"));
  const more = h("nav", { class: "more glass" }, narrow, extra,
    h("button", { type: "button", class: "out", title: "Uitloggen", onclick: async () => { await attempt(() => api("/api/logout", {})); start(); } }, icon("logout"), h("span", {}, "Uitloggen")));
  document.addEventListener("click", (event) => { if (!more.contains(event.target)) toggle(false); });
  const top = h("header", { class: "top" },
    h("div", { class: "brand" }, h("img", { src: "logo.svg", alt: "" }), h("span", { class: "word" }, h("span", { class: "thin" }, "glass"), "OS")),
    h("nav", { class: "topnav" }, tabs),
    h("div", { class: "right" }, themeSwitch(), gear), more);
  root.replaceChildren(h("div", { class: "shell" }, top, main));
  const route = () => {
    const [id = "dashboard", ...rest] = location.hash.replace(/^#\//, "").split("/");
    document.querySelectorAll("dialog, .menu").forEach((d) => d.remove());
    toggle(false);
    const page = h("section");
    view.replaceChildren(page);
    const known = id === "app" ? editor : NAV.find((n) => n[0] === id)?.[3] || dashboard;
    const current = id === "app" ? "apps" : id || "dashboard";
    top.querySelectorAll("[data-id]").forEach((a) => a.classList.toggle("active", a.dataset.id === current));
    gear.classList.toggle("active", extra.some((a) => a.dataset.id === current));
    attempt(() => known(page, rest.map(decodeURIComponent), session));
  };
  window.onhashchange = route;
  route();
  attempt(() => alerts(banners));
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
