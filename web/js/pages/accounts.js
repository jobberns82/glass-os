// Gebruikers en shares.
import { h, api, attempt, button, iconButton, dialog, confirmDialog, formDialog, jobNote, every, pickFolder, toast } from "../core.js";

export async function users(page) {
  const list = h("div", { class: "rows" });
  const post = async (body) => { await api("/api/users", body); await draw(); };
  page.append(h("div", { class: "head" }, h("h1", { class: "grow" }, "Gebruikers"),
    button("Nieuwe gebruiker", () => formDialog("Nieuwe gebruiker", [{ name: "name", label: "Gebruikersnaam" }, { name: "full", label: "Volledige naam" }, { name: "password", label: "Wachtwoord", type: "password" }], "Aanmaken",
      (v) => post({ action: "create", ...v })), "primary")), h("div", { class: "panel glass" }, list));
  async function draw() {
    const data = await api("/api/users");
    list.replaceChildren(...data.users.map((u) => h("div", { class: "row" }, h("b", { style: "width:180px" }, u.name), h("span", { class: "grow soft cut" }, u.full),
      u.samba ? h("span", { class: "small soft" }, "share-wachtwoord ingesteld") : null,
      iconButton("edit", "Wijzigen", () => formDialog(u.name, [{ name: "full", label: "Volledige naam", value: u.full }, { name: "password", label: "Nieuw wachtwoord (leeg = niet wijzigen)", type: "password" }], "Opslaan",
        (v) => post({ action: "change", name: u.name, ...v }))),
      data.installed ? iconButton("share", "Share-wachtwoord instellen", () => sambaPassword(u.name, draw)) : null,
      u.name === data.me ? null : iconButton("trash", "Verwijderen", () => formDialog(`${u.name} verwijderen`, [{ name: "home", label: "Ook de persoonlijke map en bestanden wissen", type: "checkbox" }], "Verwijderen",
        (v) => post({ action: "delete", name: u.name, home: v.home }))))));
  }
  await draw();
}

function sambaPassword(user, done) {
  formDialog(`Share-wachtwoord voor ${user}`, [{ name: "password", label: "Wachtwoord voor netwerkshares", type: "password" }], "Instellen",
    async (v) => { await api("/api/shares/password", { user, password: v.password }); toast("Wachtwoord ingesteld"); await done(); });
}

export async function shares(page) {
  const notes = h("div");
  const list = h("div", { class: "rows" });
  const add = button("Nieuwe share", () => editShare(data, null, draw), "primary");
  page.append(h("div", { class: "head" }, h("h1", { class: "grow" }, "Shares"), add), notes, h("div", { class: "panel glass" }, list));
  let data;
  async function draw() {
    data = await api("/api/shares");
    add.disabled = !data.installed;
    notes.replaceChildren(...[
      (!data.installed || !data.visible) && h("div", { class: "note" },
        data.installed ? "Shares zijn niet zichtbaar in het netwerk. " : "Voor shares is Samba nodig. ",
        h("button", { type: "button", class: "link", onclick: () => attempt(() => api("/api/install", { what: "samba" }), "Installeren gestart") }, "Installeren")),
      data.job?.status !== "klaar" && jobNote(data.job)].filter(Boolean));
    list.replaceChildren(...(data.shares.length ? data.shares.map((s) => h("div", { class: "row" },
      h("b", { style: "width:180px" }, s.name), h("span", { class: "grow cut" }, s.path, h("div", { class: "small soft" }, `\\\\${data.host}\\${s.name}`)),
      h("span", { class: "small soft" }, [...s.write, ...s.read.map((u) => `${u} (lezen)`)].join(", ")),
      iconButton("edit", "Wijzigen", () => editShare(data, s, draw)),
      iconButton("trash", "Verwijderen", () => confirmDialog(`Share ${s.name} verwijderen`, "Alleen de share verdwijnt. De bestanden blijven staan.", "Verwijderen",
        async () => { await api("/api/shares/delete", { name: s.name }); await draw(); }))))
      : [h("div", { class: "row soft" }, "Nog geen shares")]));
  }
  await draw();
  every(page, 3000, async () => { if (!data.installed || !data.visible || data.job?.status === "bezig") await draw(); });
}

function editShare(data, share, done) {
  const name = h("input", { value: share?.name || "", readOnly: !!share, "aria-label": "Naam" });
  const path = h("input", { value: share?.path || "", placeholder: "/mnt/Media", "aria-label": "Map", onchange: () => check() });
  const rights = {};
  const state = h("div");
  const own = h("input", { type: "checkbox", checked: true });
  const rows = data.users.map((user) => {
    const select = h("select", { style: "width:auto", "aria-label": user, onchange: () => check() }, [["", "geen toegang"], ["read", "lezen"], ["write", "lezen en schrijven"]].map(([v, t]) => h("option", { value: v }, t)));
    select.value = share?.write.includes(user) ? "write" : share?.read.includes(user) ? "read" : "";
    rights[user] = select;
    return h("div", { class: "row" }, h("span", { class: "grow" }, user),
      data.samba.includes(user) ? null : h("button", { type: "button", class: "link small", onclick: () => sambaPassword(user, async () => { data.samba.push(user); }) }, "wachtwoord instellen"), select);
  });
  const chosen = (kind) => Object.entries(rights).filter(([, s]) => s.value === kind).map(([u]) => u);
  async function check() {
    if (!path.value) return state.replaceChildren();
    try {
      const info = await api("/api/shares/inspect", { path: path.value, write: chosen("write") });
      state.replaceChildren(h("div", { class: "note" }, info.warning || `Eigenaar: ${info.owner}`,
        info.warning ? h("label", { class: "check", style: "white-space:normal" }, own, "Eigenaar wijzigen naar schrijver (recursief)") : null));
    } catch (error) { state.replaceChildren(h("div", { class: "note error" }, error.message)); }
  }
  const box = dialog(share ? `Share ${share.name}` : "Nieuwe share", h("div", { class: "stack" },
    h("label", { class: "field" }, "Naam", name),
    h("div", { class: "line" }, path, iconButton("folder", "Map kiezen", () => pickFolder(path.value, (p) => { path.value = p; if (!name.value) name.value = p.split("/").pop(); check(); }))),
    h("div", { class: "rows" }, rows), state), [
    button("Opslaan", async () => {
      const ok = await attempt(async () => {
        await api("/api/shares", { name: name.value, path: path.value, read: chosen("read"), write: chosen("write"), own: own.checked, new: !share });
        await done();
      });
      if (ok) box.close();
    }, "primary")]);
  check();
}
