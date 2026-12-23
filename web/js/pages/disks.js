// Elke schijf een eigen veld; alles verder op de pagina van die schijf.
import { h, api, attempt, button, icon, dialog, confirmDialog, every, bytes, meter, jobNote, toast } from "../core.js";

const health = (d) => d.health === false ? h("span", { style: "color:var(--red)" }, "SMART-probleem") : d.health ? "gezond" : "";

export default async function disks(page, [name]) {
  return name ? detail(page, name) : overview(page);
}

async function overview(page) {
  const notes = h("div");
  const grid = h("div", { class: "disks" });
  page.append(h("div", { class: "head" }, h("h1", {}, "Schijven")), notes, grid);
  let shown = "";
  const draw = async () => {
    const data = await api("/api/disks");
    const signature = JSON.stringify(data);
    if (signature === shown) return;
    shown = signature;
    notes.replaceChildren(...[
      !data.smart && h("div", { class: "note" }, "SMART is nog niet geïnstalleerd. ", h("button", { type: "button", class: "link", onclick: () => attempt(() => api("/api/install", { what: "smart" }), "Installeren gestart") }, "Installeren")),
      jobNote(data.job, async () => { await api("/api/jobs/clear", { key: "schijf" }); shown = ""; draw(); }),
    ].filter(Boolean));
    grid.replaceChildren(...data.disks.map((d) => {
      const used = d.parts.reduce((sum, p) => sum + p.used, 0);
      const size = d.parts.reduce((sum, p) => sum + p.fssize, 0);
      return h("a", { class: "panel glass", href: `#/schijven/${d.name}` },
        h("div", {}, h("b", {}, d.model), h("div", { class: "soft" }, bytes(d.size))),
        size ? meter((100 * used) / size) : h("div", { class: "meter" }),
        h("div", { class: "small soft" }, d.system ? "Systeemschijf" : d.mounts.join(", ") || "Niet aangekoppeld", d.health === null ? "" : [" · ", health(d)]));
    }));
  };
  await draw();
  every(page, 5000, draw);
}

async function detail(page, name) {
  const body = h("div");
  const notes = h("div");
  const title = h("h1", { class: "grow" }, name);
  page.append(h("div", { class: "head" }, h("a", { class: "icon", href: "#/schijven", title: "Terug", "aria-label": "Terug" }, icon("back")), title), notes, body);
  let wasBusy = false;
  const draw = async () => {
    const data = await api(`/api/disks/${name}`);
    const d = data.disk, s = data.smart;
    title.textContent = d.model;
    notes.replaceChildren(jobNote(data.job, async () => { await api("/api/jobs/clear", { key: "schijf" }); await draw(); }) || "");
    wasBusy = data.job?.status === "bezig";
    const start = async (path, payload) => { await api(path, payload); setTimeout(() => attempt(draw), 700); };
    const partRow = (p) => {
      const mount = p.mounts[0];
      const controls = [];
      if (!d.system && mount) controls.push(
        button("Als appdata gebruiken", () => appdata(mount, draw)),
        button("Afkoppelen", () => unmount(mount, data.users, start)));
      if (!d.system && !mount && p.fstype) controls.push(button("Aankoppelen", () => mountDialog(p, start), "primary"));
      return h("div", { class: "row stack" },
        h("span", { class: "grow" }, h("b", {}, p.label || p.name), h("div", { class: "small soft" },
          [p.fstype || "geen bestandssysteem", bytes(p.size), mount, p.used ? `${bytes(p.used)} in gebruik` : "", p.files !== undefined ? (p.known ? `${p.files.toLocaleString("nl-NL")}${p.files >= 100000 ? "+" : ""} bestanden` : "inhoud onbekend") : ""].filter(Boolean).join(" · "))),
        mount ? h("a", { class: "btn", href: `#/bestanden/${encodeURIComponent(mount)}` }, "Inhoud") : null, controls);
    };
    body.replaceChildren(
      h("div", { class: "panel glass" }, h("dl", { class: "kv" },
        [["Model", d.model], ["Serienummer", d.serial || "onbekend"], ["Grootte", bytes(d.size)], ["Apparaat", d.path], ["Aansluiting", d.transport || "onbekend"],
          ["Gebruikt door", [data.users.appdata && "appdata", ...data.users.apps, ...data.users.shares].filter(Boolean).join(", ") || "niets"]]
          .map(([k, v]) => [h("dt", {}, k), h("dd", {}, v)]))),
      h("div", { class: "panel glass" }, h("h2", {}, "Partities"), h("div", { class: "rows" }, d.parts.length ? d.parts.map(partRow) : h("div", { class: "row soft" }, "Geen partities"))),
      sleepPanel(d, data.sleep, draw),
      h("div", { class: "panel glass" }, h("h2", {}, "SMART"),
        !s.beschikbaar ? button("SMART installeren", () => attempt(() => api("/api/install", { what: "smart" }), "Installeren gestart"))
          : s.slaapt ? h("div", { class: "soft" }, "De schijf slaapt. SMART wordt gelezen zodra hij weer actief is.")
          : !s.ondersteund ? h("div", { class: "soft" }, "Deze schijf geeft geen SMART-gegevens.")
          : [h("p", {}, s.goed ? "Gezond" : h("b", { style: "color:var(--red)" }, "Probleem gemeld"),
              s.temperatuur ? ` · ${s.temperatuur} °C` : "", s.uren ? ` · ${s.uren.toLocaleString("nl-NL")} draaiuren` : ""),
            s.kenmerken.length ? h("div", { class: "rows small" }, s.kenmerken.map((k) => h("div", { class: "row" }, h("span", { class: "grow" }, k.naam), k.waarde))) : null]),
      d.system ? "" : h("div", { class: "panel glass" }, h("h2", {}, "Formatteren en partitioneren"),
        d.refuse ? h("div", { class: "soft" }, d.refuse) : !d.code ? h("div", { class: "soft" }, "Er wordt nu aan een schijf gewerkt.") : button("Formatteren…", () => format(d, start), "danger")));
  };
  await draw();
  every(page, 2000, async () => { if (wasBusy) await draw(); });
}

// Slaapstand: alleen voor draaiende schijven die dit laten instellen.
function sleepPanel(d, sleep, draw) {
  if (!sleep?.mogelijk) return "";
  if (!sleep.geinstalleerd) return h("div", { class: "panel glass" }, h("h2", {}, "Slapen"),
    button("hdparm installeren", () => attempt(() => api("/api/install", { what: "hdparm" }), "Installeren gestart")));
  const label = (m) => (m === 0 ? "Uit" : m === 60 ? "Na 1 uur" : `Na ${m} minuten`);
  const pick = h("select", { style: "width:auto", "aria-label": "Slapen na" }, sleep.opties.map((m) => h("option", { value: m }, label(m))));
  pick.value = sleep.minuten;
  pick.onchange = () => attempt(async () => { await api("/api/disks/sleep", { device: d.path, minutes: Number(pick.value) }); await draw(); }, "Opgeslagen");
  return h("div", { class: "panel glass" }, h("h2", {}, "Slapen"), h("div", { class: "rows" },
    h("div", { class: "row" }, h("span", { class: "grow" }, "Schijf laten slapen", h("div", { class: "small soft" },
      `Nu ${sleep.nu}. Een app of share die vaak leest houdt de schijf wakker.`)), pick)));
}

function mountDialog(part, start) {
  const name = h("input", { value: part.suggest || "", "aria-label": "Naam" });
  const journal = h("input", { type: "checkbox" });
  const box = dialog("Aankoppelen", h("div", { class: "stack" },
    h("label", { class: "field" }, "Aankoppelen als /mnt/…", name),
    h("div", { class: "soft" }, "Er wordt niets aan de bestanden of eigenaren veranderd."),
    part.fstype.startsWith("ext") ? h("label", { class: "check" }, journal, "Journaal bijwerken (alleen na niet netjes afkoppelen)") : null), [
    button("Alleen-lezen", () => go(true)),
    button("Aankoppelen", () => go(false), "primary")]);
  async function go(readonly) {
    if (await attempt(() => start("/api/disks/mount", { device: part.path, name: name.value, readonly, journal: journal.checked }))) box.close();
  }
}

function unmount(mountpoint, users, start) {
  const used = [users.appdata && "de appdata", ...users.apps, ...users.shares].filter(Boolean);
  confirmDialog("Afkoppelen", used.length
    ? `${mountpoint} wordt gebruikt door ${used.join(", ")}. Alleen die apps worden gestopt, daarna wordt afgekoppeld. Er wordt niets geforceerd.`
    : `${mountpoint} wordt afgekoppeld.`, used.length ? "Apps stoppen en afkoppelen" : "Afkoppelen",
    () => start("/api/disks/unmount", { mountpoint, stop: used.length > 0 }));
}

async function appdata(mount, done) {
  const data = await api("/api/appdata");
  confirmDialog("Appdata-schijf wijzigen", `Er wordt niets verplaatst. Nieuwe apps gebruiken ${mount}. ${data.apps.length ? `Deze apps blijven op hun huidige plek: ${data.apps.join(", ")}.` : ""}`,
    "Wijzigen", async () => { await api("/api/appdata", { mount }); toast("Appdata-schijf gewijzigd"); await done(); });
}

function format(d, start) {
  const rows = h("div", { class: "stack" });
  const parts = [];
  const addPart = () => {
    const label = h("input", { value: parts.length ? `Data ${parts.length + 1}` : "Data", maxlength: 16, "aria-label": "Label" });
    const gb = h("input", { type: "number", min: 0, placeholder: "rest", "aria-label": "Grootte in GB" });
    parts.push({ label, gb });
    rows.append(h("div", { class: "line" }, label, gb, h("span", { class: "soft" }, "GB")));
  };
  addPart();
  const code = h("input", { "aria-label": "Controletekens", autocomplete: "off" });
  const data = h("input", { type: "checkbox" });
  const erase = d.parts.length ? d.parts.map((p) => `${p.label || p.name} (${p.fstype || "onbekend"}, ${bytes(p.size)}, ${p.known ? `${p.files} bestanden, ${bytes(p.used)}` : "inhoud onbekend"})`).join("; ") : "geen partities";
  const box = dialog(`${d.model} formatteren`, h("div", { class: "stack" },
    h("dl", { class: "kv" }, [["Schijf", d.path], ["Model", d.model], ["Serienummer", d.serial || "onbekend"], ["Grootte", bytes(d.size)], ["Aangekoppeld", "nee"], ["Wordt gewist", erase], ["Nieuw", "GPT met ext4"]]
      .map(([k, v]) => [h("dt", {}, k), h("dd", {}, v)])),
    rows, h("button", { type: "button", class: "link", onclick: addPart }, "+ partitie"),
    d.data ? h("label", { class: "check" }, data, "Ik begrijp dat op deze schijf data staat en dat die definitief verdwijnt.") : null,
    h("label", { class: "field" }, d.serial ? "Typ de laatste vier tekens van het serienummer" : `Typ de tekens ${d.code}`, code)), [
    button("Annuleren", () => box.close()),
    button("Alles wissen en formatteren", async () => {
      const ok = await attempt(() => start("/api/disks/format", { device: d.path, code: code.value, data: data.checked, partitions: parts.map((p) => ({ label: p.label.value, gb: Number(p.gb.value || 0) })) }));
      if (ok) box.close();
    }, "danger")]);
}
