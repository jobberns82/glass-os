// Monitor: overzicht met tegels, containers en processen; per onderdeel een eigen pagina met grafieken.
import { h, api, every, bits, bytes, icon, iconButton, dialog, button, attempt } from "../core.js";
import { chart, spark, FORMAT } from "../chart.js";

const num = (n, digits = 0) => n.toLocaleString("nl-NL", { maximumFractionDigits: digits });
const pct = (n) => FORMAT.pct(n);
const rate = (n) => FORMAT.rate(n);
const speed = (mbit) => (mbit >= 1000 ? `${num(mbit / 1000, 1)} Gbit/s` : `${num(mbit)} Mbit/s`);
const CHIP = { k10temp: "Processor", coretemp: "Processor", zenpower: "Processor", cpu_thermal: "Processor", amdgpu: "GPU", nouveau: "GPU", nvidia: "GPU", nvme: "NVMe", acpitz: "Moederbord" };
const PLAIN = ["Composite", "temp1", "edge", "Package id 0", "Tctl"];
const sensorName = (t) => { const chip = CHIP[t.chip] || t.chip; return PLAIN.includes(t.label) ? chip : `${chip} ${t.label}`; };
const span = (cls, ...content) => h("span", { class: cls }, ...content);
let chosen = "5m";
let showSystem = false;

// --- Overzicht ---

function tile(href, title, aside, big, picture, details, beside) {
  return h("a", { class: "panel glass mtile", href },
    h("div", { class: "mt-head" }, h("h2", {}, title), span("small soft", aside)),
    h("div", { class: `big${Array.isArray(big) ? " two" : ""}` }, big, beside), picture,
    h("div", { class: "small soft details" }, details.filter(Boolean).map((d) => span("", d))));
}

function tiles(now) {
  const s = now.spark || {};
  const { cpu, mem, net, disk } = now;
  const hot = now.temps.filter((t) => t.value != null);
  const cores = cpu.cores.length ? h("div", { class: "cores" }, cpu.cores.slice(0, 64).map((v, i) =>
    h("i", { title: `Kern ${i + 1}: ${pct(v)}` }, h("b", { style: `height:${Math.max(v, 2)}%` })))) : null;
  const list = [
    tile("#/monitor/cpu", "Processor", `${cpu.count} threads`, pct(cpu.total), spark([s.cpu || []], { max: 100 }),
      [cpu.freq ? FORMAT.mhz(cpu.freq) : null, cpu.temp != null ? FORMAT.temp(cpu.temp) : null, `iowait ${pct(cpu.iowait)}`, `belasting ${FORMAT.load(cpu.load[0])}`], cores),
    tile("#/monitor/mem", "Geheugen", bytes(mem.total), pct(mem.percent), spark([s["mem.pct"] || []], { max: 100 }),
      [`${bytes(mem.used)} in gebruik`, `cache ${bytes(mem.cached)}`, mem.swap_total ? `swap ${bytes(mem.swap_used)} van ${bytes(mem.swap_total)}` : null]),
    tile("#/monitor/net", "Netwerk", `${net.interfaces.length} ${net.interfaces.length === 1 ? "kaart" : "kaarten"}`,
      [span("c1", "↓ ", bits(net.down)), span("c2", "↑ ", bits(net.up))], spark([s["net.down"] || [], s["net.up"] || []]),
      net.interfaces.slice(0, 2).map((i) => `${i.name}${i.speed ? ` · ${speed(i.speed)}` : ""}`)),
    tile("#/monitor/schijf", "Schijfsnelheid", `${disk.devices.length} ${disk.devices.length === 1 ? "schijf" : "schijven"}`,
      [span("c1", span("unit", "lezen "), rate(disk.read)), span("c2", span("unit", "schrijven "), rate(disk.write))], spark([s["disk.read"] || [], s["disk.write"] || []]),
      disk.devices.slice().sort((a, b) => b.busy - a.busy).slice(0, 2).map((d) => `${d.name} ${pct(d.busy)} bezet`)),
  ];
  if (hot.length) {
    const top = cpu.temp != null ? cpu.temp : Math.max(...hot.map((t) => t.value));
    // Per soort sensor de hoogste waarde, zonder de processor (die staat al groot in beeld).
    const hottest = new Map();
    for (const t of hot) { const name = CHIP[t.chip] || t.chip; if (name !== "Processor" && !(hottest.get(name) >= t.value)) hottest.set(name, t.value); }
    const others = [...hottest].slice(0, 3).map(([name, value]) => `${name} ${FORMAT.temp(value)}`);
    list.push(tile("#/monitor/temp", "Temperaturen", `${hot.length} sensoren${now.fans.length ? ` · ${now.fans.length} ventilatoren` : ""}`, FORMAT.temp(top), spark([s["cpu.temp"] || []]), others));
  }
  now.gpus.forEach((g) => list.push(tile("#/monitor/gpu", now.gpus.length > 1 ? `GPU ${g.index + 1}` : "GPU", g.name, g.busy != null ? pct(g.busy) : "–",
    spark([s[`gpu.${g.index}.busy`] || []], { max: 100 }),
    [g.vram_total ? `vram ${bytes(g.vram_used)} van ${bytes(g.vram_total)}` : null, g.temp != null ? FORMAT.temp(g.temp) : null, g.power != null ? FORMAT.watt(g.power) : null, g.clock ? FORMAT.mhz(g.clock) : null])));
  return list;
}

const ago = (seconds) => { const d = Math.floor(seconds / 86400), u = Math.floor(seconds / 3600) % 24, m = Math.floor(seconds / 60) % 60; return d ? `${d} d ${u} u` : u ? `${u} u ${m} min` : `${m} min`; };
function facts(rows) {
  return h("dl", { class: "kv" }, rows.filter((r) => r[1] !== null && r[1] !== undefined && r[1] !== "").flatMap(([k, v]) => [h("dt", {}, k), h("dd", {}, v)]));
}

function sorter(state, redraw, columns) {
  return h("div", { class: "mrow mhead" }, columns.map(([key, label, cls]) => (key
    ? h("button", { type: "button", class: cls || "", onclick: () => { if (state.key === key) state.dir *= -1; else { state.key = key; state.dir = key === "name" || key === "user" ? 1 : -1; } redraw(); } },
      label + (state.key === key ? (state.dir > 0 ? " ↑" : " ↓") : ""))
    : h("span", {}))));
}
const order = (list, state) => list.slice().sort((a, b) => {
  const x = a[state.key], y = b[state.key];
  return (typeof x === "string" ? x.localeCompare(y) : x - y) * state.dir || a.name.localeCompare(b.name);
});

function stateOf(c) {
  if (c.state === "restarting") return ["fout", "herstart steeds"];
  if (c.health === "niet gezond") return ["deels", "niet gezond"];
  if (c.state === "running") return ["aan", c.restarts > 2 ? `${c.restarts}× herstart` : ""];
  return ["", c.state === "paused" ? "gepauzeerd" : "gestopt"];
}

// Strook met vaste gegevens van de server. Lange namen worden ingekort; de volledige staat in de tooltip.
function system(now) {
  const i = now.info;
  const cpu = i.cpu.replace(/\((R|TM)\)/gi, "").replace(/ (with|w\/) .*$/i, "").replace(/ CPU| Processor/g, "").replace(/\s+/g, " ").trim();
  const bios = i.bios.replace(/(\d\d)\/(\d\d)\/(\d{4})/, "$2-$1-$3");
  const since = new Date(i.boot * 1000).toLocaleDateString("nl-NL", { day: "numeric", month: "short" });
  const rows = [["Naam", i.host], ["Systeem", i.system], ["Processor", cpu, i.cpu], ["Moederbord", i.board || i.product], ["BIOS", bios],
    ["Netwerkadres", i.address], ["Kernel", i.kernel, `${i.kernel} · ${i.arch}`], ["Docker", i.docker], ["glassOS", i.version], ["Aan sinds", `${since} (${ago(now.uptime)})`]];
  return rows.filter((row) => row[1]).map(([label, value, full]) => h("div", {}, h("dt", {}, label), h("dd", { class: "cut", title: full || value }, value)));
}

function overview(page) {
  const status = h("button", { type: "button", class: "status" });
  const statusList = h("div", { class: "panel glass rows", hidden: true });
  status.onclick = () => { statusList.hidden = !statusList.hidden || !statusList.children.length; };
  const systemBox = h("dl", { class: "panel glass strip" });
  const tilesBox = h("div", { class: "mtiles" });
  const containersBox = h("div", { class: "panel glass mlist containers" });
  const processBox = h("div", { class: "panel glass mlist processes" });
  page.append(h("div", { class: "head" }, h("h1", {}, "Monitor"), h("div", { class: "grow statusbox" }, status)), statusList, systemBox, tilesBox, containersBox, processBox);

  // Containers
  let containers = [], docker = true;
  const cState = { key: "cpu", dir: -1 };
  const cBody = h("div");
  const cTitle = h("h2", {}, "Containers");
  containersBox.append(h("div", { class: "mbar" }, cTitle), sorter(cState, drawContainers, [[null, ""], ["name", "Naam"], ["cpu", "Processor", "num"], ["mem", "Geheugen", "num"], ["net", "Netwerk", "num sm-hide"], ["read", "Lezen", "num sm-hide"], ["write", "Schrijven", "num sm-hide"]]), cBody);
  function drawContainers() {
    const running = containers.filter((c) => c.state === "running");
    cTitle.replaceChildren(`Containers `, span("small soft", `${running.length} actief${containers.length > running.length ? `, ${containers.length - running.length} gestopt` : ""}`));
    const top = (key) => Math.max(1e-9, ...running.map((c) => c[key]));
    const cell = (c, key, text, cls = "") => h("span", { class: `num ${cls}${c.state === "running" ? " bar" : ""}`, style: `--w:${c.state === "running" ? Math.min(100, (c[key] / top(key)) * 100) : 0}%` }, c.state === "running" ? text : "–");
    cBody.replaceChildren(...order(containers, cState).map((c) => {
      const [dot, note] = stateOf(c);
      return h("a", { class: "mrow", href: `#/monitor/container/${encodeURIComponent(c.name)}`, title: c.image },
        h("span", { class: `dot ${dot}` }), h("span", { class: "cut" }, c.name, note ? span(`small ${dot === "fout" ? "bad" : "soft"} note`, note) : null),
        cell(c, "cpu", pct(c.cpu)), cell(c, "mem", bytes(c.mem)), cell(c, "net", bits(c.net), "sm-hide"), cell(c, "read", rate(c.read), "sm-hide"), cell(c, "write", rate(c.write), "sm-hide"));
    }));
    if (!containers.length) cBody.replaceChildren(h("div", { class: "soft empty-note" }, docker ? "Er zijn geen containers" : "Docker antwoordt niet"));
  }

  // Taakbeheer
  let processes = [];
  const pState = { key: "cpu", dir: -1 };
  const systemButton = h("button", { type: "button", class: "btn", onclick: () => { showSystem = !showSystem; drawProcesses(); } });
  const filter = h("input", { type: "search", placeholder: "Zoeken", "aria-label": "Processen zoeken", oninput: () => drawProcesses() });
  const pBody = h("div");
  const pTitle = h("h2", {}, "Taakbeheer");
  processBox.append(h("div", { class: "mbar" }, pTitle, h("div", { class: "grow" }), systemButton, filter),
    sorter(pState, drawProcesses, [["name", "Naam"], ["user", "Gebruiker", "sm-hide"], ["cpu", "Processor", "num"], ["mem", "Geheugen", "num"], ["pid", "PID", "num sm-hide"], [null, ""]]), pBody);
  function drawProcesses() {
    const text = filter.value.trim().toLowerCase();
    const hidden = processes.filter((p) => p.system).length;
    systemButton.textContent = showSystem ? "Systeemprocessen verbergen" : `Systeemprocessen tonen (${hidden})`;
    const found = processes.filter((p) => (showSystem || !p.system) && (!text || `${p.name} ${p.user} ${p.pid} ${p.cmd}`.toLowerCase().includes(text)));
    const shown = found;
    pTitle.replaceChildren("Taakbeheer ", span("small soft", `${found.length}`));
    pBody.replaceChildren(...order(shown, pState).map((p) => h("div", { class: "mrow", title: p.cmd },
      h("span", { class: "cut" }, p.name), h("span", { class: "cut soft sm-hide" }, p.user), span("num", pct(p.cpu)), span("num", bytes(p.mem)), span("num soft sm-hide", String(p.pid)),
      iconButton("stop", "Beëindigen", () => stopProcess(p)))));
    if (!found.length) pBody.replaceChildren(h("div", { class: "soft empty-note" }, showSystem || !hidden ? "Geen processen gevonden" : "Geen processen van gebruikers. Toon de systeemprocessen om alles te zien."));
  }

  async function load() {
    const now = await api("/api/monitor");
    const items = now.status;
    status.replaceChildren(h("span", { class: `dot ${items.length ? "deels" : "aan"}` }), span("", items.length ? `${items[0].tekst}${items.length > 1 ? ` en ${items.length - 1} meer` : ""}` : "Alles in orde"));
    statusList.replaceChildren(...items.map((i) => h("a", { class: "row", href: i.link }, h("span", { class: "dot deels" }, ""), h("span", { class: "grow" }, i.tekst), span("link", "Bekijken"))));
    if (!items.length) statusList.hidden = true;
    systemBox.replaceChildren(...system(now));
    tilesBox.replaceChildren(...tiles(now));
    containers = now.containers || [];
    docker = now.docker !== false;
    drawContainers();
  }
  const loadProcesses = async () => { processes = (await api("/api/monitor/processes")).processes; drawProcesses(); };
  return Promise.all([load(), loadProcesses()]).then(() => { every(page, 5000, load); every(page, 5000, loadProcesses); });
}

function stopProcess(p) {
  const hard = h("input", { type: "checkbox" });
  const box = dialog("Proces beëindigen", h("div", { class: "stack" },
    h("div", {}, `${p.name} (PID ${p.pid}) vragen te stoppen. Niet opgeslagen werk van dit programma kan verloren gaan.`),
    h("label", { class: "check" }, hard, "Geforceerd (zonder het proces de kans te geven op te ruimen)")), [
    button("Annuleren", () => box.close()),
    button("Beëindigen", async () => { if (await attempt(() => api("/api/monitor/stop", { pid: p.pid, start: p.start, hard: hard.checked }), "Verzonden")) box.close(); }, "danger"),
  ]);
}

// --- Pagina per onderdeel ---

const gauge = (key, title, unit, extra = {}) => ({ title, unit, lines: [{ key, label: title }], ...extra });

const SPECS = {
  cpu: (now) => ({
    title: "Processor", prefix: "cpu",
    sections: [
      { charts: [gauge("cpu", "Totaal", "pct", { max: 100 })], wide: true },
      { charts: [gauge("cpu.user", "Gebruiker", "pct", { max: 100 }), gauge("cpu.system", "Systeem", "pct", { max: 100 }), gauge("cpu.iowait", "Iowait", "pct", { max: 100 }),
        gauge("cpu.load", "Belasting (1 min)", "load"), now.cpu.freq ? gauge("cpu.freq", "Frequentie", "mhz") : null, now.cpu.temp != null ? gauge("cpu.temp", "Temperatuur", "temp") : null] },
      { title: "Per kern", cores: true, charts: now.cpu.cores.map((_, i) => gauge(`cpu.core.${i}`, `Kern ${i + 1}`, "pct", { max: 100, small: true })) },
    ],
  }),
  mem: (now) => ({
    title: "Geheugen", prefix: "mem,swap",
    facts: (n) => facts([["Totaal", bytes(n.mem.total)], ["In gebruik", bytes(n.mem.used)], ["Beschikbaar", bytes(n.mem.available)], ["Cache", bytes(n.mem.cached)], ["Buffers", bytes(n.mem.buffers)],
      ["Swap", n.mem.swap_total ? `${bytes(n.mem.swap_used)} van ${bytes(n.mem.swap_total)}` : "Geen"]]),
    sections: [{ charts: [gauge("mem", "In gebruik", "bytes", { max: now.mem.total }), now.mem.swap_total ? gauge("swap", "Swap", "bytes", { max: now.mem.swap_total }) : null], wide: true }],
  }),
  net: (now) => ({
    title: "Netwerk", prefix: "net.",
    sections: [{ charts: [{ title: "Totaal", unit: "bits", lines: [{ key: "net.down", label: "↓" }, { key: "net.up", label: "↑" }] }], wide: true },
      { title: "Per kaart", charts: now.net.interfaces.map((i) => ({ title: i.speed ? `${i.name} · ${speed(i.speed)}` : i.name, unit: "bits", lines: [{ key: `net.${i.name}.down`, label: "↓" }, { key: `net.${i.name}.up`, label: "↑" }] })) }],
  }),
  schijf: (now) => ({
    title: "Schijfsnelheid", prefix: "disk.",
    sections: [{ charts: [{ title: "Totaal", unit: "rate", lines: [{ key: "disk.read", label: "Lezen" }, { key: "disk.write", label: "Schrijven" }] }], wide: true },
      ...now.disk.devices.map((d) => ({ title: d.name, charts: [{ title: "Lezen en schrijven", unit: "rate", lines: [{ key: `disk.${d.name}.read`, label: "Lezen" }, { key: `disk.${d.name}.write`, label: "Schrijven" }] },
        gauge(`disk.${d.name}.busy`, "Bezet", "pct", { max: 100 })] }))],
  }),
  temp: (now) => ({
    title: "Temperaturen", prefix: "temp.,fan.",
    sections: [{ charts: now.temps.map((t) => gauge(t.key, sensorName(t), "temp")) }, now.fans.length ? { title: "Ventilatoren", charts: now.fans.map((f) => gauge(f.key, `${CHIP[f.chip] || f.chip} ${f.label}`, "rpm")) } : null],
  }),
  gpu: (now) => ({
    title: "GPU", prefix: "gpu.",
    sections: now.gpus.map((g) => ({ title: now.gpus.length > 1 ? `GPU ${g.index + 1} · ${g.name}` : g.name, charts: [
      g.busy != null ? gauge(`gpu.${g.index}.busy`, "Belasting", "pct", { max: 100 }) : null,
      g.vram_total ? gauge(`gpu.${g.index}.vram`, "Videogeheugen", "bytes", { max: g.vram_total }) : null,
      g.temp != null ? gauge(`gpu.${g.index}.temp`, "Temperatuur", "temp") : null,
      g.power != null ? gauge(`gpu.${g.index}.power`, "Verbruik", "watt") : null,
      g.clock ? gauge(`gpu.${g.index}.clock`, "Kloksnelheid", "mhz") : null] })),
  }),
};

function containerSpec(now, name) {
  const c = (now.containers || []).find((x) => x.name === name);
  if (!c) return null;
  return {
    title: name, prefix: `ct.${name}.`,
    facts: (n) => { const x = (n.containers || []).find((y) => y.name === name) || c; return facts([["Status", x.status], ["Gezondheid", x.health], ["Herstarts", x.restarts], ["App", x.project], ["Dienst", x.service], ["Image", x.image]]); },
    sections: [{ charts: [gauge(`ct.${name}.cpu`, "Processor", "pct"), gauge(`ct.${name}.mem`, "Geheugen", "bytes"),
      { title: "Netwerk", unit: "bits", lines: [{ key: `ct.${name}.rx`, label: "↓" }, { key: `ct.${name}.tx`, label: "↑" }] },
      { title: "Schijf", unit: "rate", lines: [{ key: `ct.${name}.read`, label: "Lezen" }, { key: `ct.${name}.write`, label: "Schrijven" }] }] }],
  };
}

async function detail(page, id, name) {
  const now = await api("/api/monitor");
  const spec = id === "container" ? containerSpec(now, name) : SPECS[id]?.(now);
  if (!spec) { location.hash = "#/monitor"; return; }
  const built = [];
  const content = [];
  let factsBox = null;
  if (spec.facts) { factsBox = h("div", { class: "panel glass" }, spec.facts(now)); content.push(factsBox); }
  for (const section of spec.sections.filter(Boolean)) {
    const charts = section.charts.filter(Boolean).map((c) => { const made = chart(c); made.el.classList.add("panel", "glass"); built.push(made); return made.el; });
    if (!charts.length) continue;
    if (section.title) content.push(h("h2", { class: "section" }, section.title));
    content.push(h("div", { class: `charts${section.wide ? " one" : ""}${section.cores ? " cores" : ""}` }, charts));
  }
  if (!built.length) content.push(h("div", { class: "panel glass soft" }, "Hier is niets te meten"));
  const ranges = h("div", { class: "segment", role: "group", "aria-label": "Periode" });
  let last = null;
  const paint = () => {
    ranges.replaceChildren(...[["5m", "5 min"], ["1u", "1 uur"], ["24u", "24 uur"]].map(([value, text]) =>
      h("button", { type: "button", class: chosen === value ? "active" : "", onclick: () => { chosen = value; paint(); } }, text)));
    if (last) built.forEach((c) => c.update(last.series, chosen, last.ranges));
  };
  page.append(h("div", { class: "head" }, h("a", { class: "icon", href: "#/monitor", title: "Terug", "aria-label": "Terug" }, icon("back")), h("h1", { class: "grow" }, spec.title), ranges), ...content);
  const refresh = async () => {
    last = await api(`/api/monitor/history?prefix=${encodeURIComponent(spec.prefix)}`);
    paint();
    if (factsBox) factsBox.replaceChildren(spec.facts(await api("/api/monitor")));
  };
  paint();
  await refresh();
  every(page, 5000, refresh);
}

export default function monitor(page, args = []) {
  const [id, name] = args;
  if (!id) return overview(page);
  return detail(page, id, name);
}
