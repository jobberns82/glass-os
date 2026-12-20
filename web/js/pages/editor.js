// Nieuwe app en bewerken: de compose-tekst is de baas, het formulier volgt.
import { h, api, attempt, button, iconButton, toast, jobNote, every, icon } from "../core.js";
import { actions, logo } from "./apps.js";
import { createSync } from "./compose-sync.js";
import { createForm } from "./compose-form.js";

export default async function editor(page, [name]) {
  const existing = name ? await api(`/api/apps/${name}`) : null;
  const app = existing || { name: "", title: "", url: "", text: "", logo: 0, auto: false };
  let logoData = "";

  const slug = h("input", { name: "name", value: app.name, readOnly: !!existing, placeholder: "bijv. jellyfin", autocomplete: "off" });
  const title = h("input", { name: "title", value: app.title, placeholder: app.name || "Weergavenaam" });
  const url = h("input", { name: "url", value: app.url, placeholder: "Automatisch (eerste poort)" });
  const file = h("input", { type: "file", accept: "image/*", hidden: true });
  const preview = h("button", { type: "button", class: "icon", style: "width:38px;height:38px", title: "Logo kiezen (max. 3 MB)", onclick: () => file.click() }, app.name ? logo(app, 36) : icon("plus"));
  file.addEventListener("change", () => {
    const chosen = file.files[0];
    if (!chosen) return;
    if (chosen.size > 3 * 1024 * 1024) return toast("Het logo is groter dan 3 MB", "error");
    const reader = new FileReader();
    reader.onload = () => { logoData = reader.result; preview.replaceChildren(h("img", { class: "logo", style: "width:36px;height:36px", src: logoData, alt: "" })); };
    reader.readAsDataURL(chosen);
  });
  const auto = h("input", { type: "checkbox", checked: app.auto });

  const text = h("textarea", { class: "code", name: "compose", spellcheck: "false", autocapitalize: "off", autocomplete: "off", placeholder: "Plak hier een docker-compose.yml", value: app.text });
  const problem = h("div", { class: "note", hidden: true });
  const formBox = h("div");
  const notes = h("div");

  const sync = createSync({
    text, isNew: !existing,
    onForm: (data) => form.render(data),
    onProblem: (message) => {
      problem.hidden = !message;
      problem.textContent = message ? `${message}. Het formulier toont de laatste geldige stand.` : "";
      form.lock(!!message);
    },
    onName: (suggestion) => { if (!existing && !slug.value) slug.value = suggestion; },
  });
  const form = createForm(formBox, sync);
  text.addEventListener("input", () => sync.typed());
  // Een yaml-bestand in het veld slepen vervangt de tekst, net als plakken.
  const over = (on) => text.classList.toggle("dropping", on);
  text.addEventListener("dragover", (e) => { if (e.dataTransfer?.types.includes("Files")) { e.preventDefault(); over(true); } });
  text.addEventListener("dragleave", () => over(false));
  text.addEventListener("drop", async (e) => {
    const dropped = e.dataTransfer?.files?.[0];
    if (!dropped) return;
    e.preventDefault();
    over(false);
    if (dropped.size > 1024 * 1024) return toast("Dit bestand is te groot voor een compose", "error");
    const content = await dropped.text();
    if (content.includes("\0")) return toast("Dit is geen tekstbestand", "error");
    text.value = content;
    sync.typed();
  });

  const save = button(existing ? "Opslaan" : "Installeren", async () => {
    save.disabled = true;
    try {
      await sync.settled();
      await api("/api/apps", { name: slug.value.trim(), title: title.value, url: url.value, auto: auto.checked, logo: logoData, text: text.value, new: !existing });
      location.hash = "#/apps";
    } catch (error) {
      toast(error.message, "error");
      form.mark((error.data.missing || []).map((m) => m.name));
      notes.replaceChildren(h("div", { class: "note error" }, error.message));
    } finally { save.disabled = false; }
  }, "primary");

  const toolbar = existing ? h("div", { class: "row" }) : null;
  page.className = "editor";
  page.append(
    h("div", { class: "head" }, iconButton("back", "Terug", () => { location.hash = "#/apps"; }),
      h("h1", { class: "grow" }, existing ? app.title || app.name : "Nieuwe app"), toolbar, save),
    notes,
    h("div", { class: "panel glass meta" },
      h("label", { class: "field" }, "Naam", slug), h("label", { class: "field" }, "Weergavenaam", title),
      h("label", { class: "field" }, "Link", url), h("div", { class: "field" }, preview, file),
      h("label", { class: "check" }, auto, "Automatisch bijwerken")),
    h("div", { class: "panel glass" },
      h("div", { class: "line" }, h("h2", { class: "grow" }, "Compose"),
        existing ? h("a", { class: "icon", href: `/api/apps/${name}/compose`, title: "Compose downloaden", "aria-label": "Compose downloaden", download: "" }, icon("download")) : null),
      text),
    problem, formBox);

  if (existing) {
    const refresh = async () => {
      const data = await api("/api/apps");
      const current = data.apps.find((a) => a.name === name);
      if (!current) return;
      toolbar.replaceChildren(...actions(current).filter((a) => a[0] !== "edit").map((a) => iconButton(...a)));
      const job = data.jobs[`app:${name}`];
      if (job && (job.status !== "klaar" || job.meldingen.length)) notes.replaceChildren(jobNote(job));
      else if (job) notes.replaceChildren();
    };
    attempt(refresh);
    every(page, 3000, refresh);
  }
  sync.typed(true);
}
