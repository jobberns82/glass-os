// Houdt tekst en formulier gelijk. Wijzigingen gaan één voor één naar de server;
// een antwoord waarover intussen heen getypt is, wordt nooit toegepast.
import { api, toast } from "../core.js";

export function createSync({ text, isNew, onForm, onProblem, onName }) {
  const queue = [];
  let version = 0, busy = false, parseTimer = null, needParse = false, waiting = [];
  const sync = {
    form: null,
    bindings: {},   // variabele -> {places, value, placeholder}
    fieldVar: {},   // veld -> variabele waarmee het gevuld is
    get pending() { return queue.length > 0 || busy || needParse; },
    typed(now = false) {
      version++;
      needParse = true;
      clearTimeout(parseTimer);
      parseTimer = setTimeout(pump, now ? 0 : 250);
    },
    // Veldwijziging; opeenvolgende toetsaanslagen in hetzelfde veld smelten samen.
    set(key, field) {
      const last = queue[queue.length - 1];
      if (last && last.key === key) Object.assign(last, field);
      else queue.push({ key, ...field });
      pump();
    },
    add(service, section, row) { queue.push({ op: "add", service, section, row }); pump(); },
    remove(service, section, index) { queue.push({ op: "remove", service, section, index }); pump(); },
    settled() {
      return sync.pending ? new Promise((resolve) => { waiting.push(resolve); clearTimeout(parseTimer); pump(); }) : Promise.resolve();
    },
  };

  function accept(result) {
    onProblem(result.problem || "");
    if (!result.form) return;
    sync.form = result.form;
    if (result.form.name) onName(result.form.name.toLowerCase().replace(/[^a-z0-9_-]/g, ""));
    else if (result.form.services.length) onName(result.form.services[0].name.toLowerCase().replace(/[^a-z0-9_-]/g, ""));
  }

  function build(item) {
    if (item.op) return { op: item.op, service: item.service, section: item.section, index: item.index, row: item.row };
    const name = sync.fieldVar[item.key] || item.variable;
    if (name) {
      const bound = sync.bindings[name];
      if (bound) return { op: "refill", name, places: bound.places, old: bound.value, value: item.value };
      return { op: "fill", name, value: item.value };
    }
    return { op: "set", service: item.service, section: item.section, index: item.index, part: item.part, value: item.value };
  }

  function learn(item, edit, result) {
    if (edit.op === "fill" && edit.value !== "") {
      sync.bindings[edit.name] = { places: result.places, value: edit.value, placeholder: item.placeholder };
      for (const key of item.linked) sync.fieldVar[key] = edit.name;
    } else if (edit.op === "refill") {
      if (edit.value === "") {
        delete sync.bindings[edit.name];
        for (const [key, name] of Object.entries(sync.fieldVar)) if (name === edit.name) delete sync.fieldVar[key];
      } else sync.bindings[edit.name].value = edit.value;
    } else if (edit.op === "remove") {
      shift(edit);
    }
  }

  // Na het verwijderen van een rij schuiven de onthouden plekken mee.
  function shift({ service, section, index }) {
    for (const bound of Object.values(sync.bindings)) {
      bound.places = bound.places.filter((p) => !(p.path[1] === service && p.path[2] === section && p.path[3] === index));
      for (const place of bound.places) if (place.path[1] === service && place.path[2] === section && place.path[3] > index) place.path[3]--;
    }
    const moved = {};
    for (const [key, name] of Object.entries(sync.fieldVar)) {
      const [s, sec, i, part] = key.split("|");
      if (s !== service || sec !== section || Number(i) < index) moved[key] = name;
      else if (Number(i) > index) moved[[s, sec, Number(i) - 1, part].join("|")] = name;
    }
    sync.fieldVar = moved;
  }

  async function pump() {
    if (busy) return;
    busy = true;
    try {
      while (needParse || queue.length) {
        const started = version;
        if (needParse) {
          needParse = false;
          const result = await api("/api/compose/parse", { text: text.value, new: isNew });
          if (started !== version) { needParse = true; continue; }
          if (result.text !== text.value) replace(result.text);
          accept(result);
        } else {
          const item = queue.shift();
          const edit = build(item);
          let result;
          try { result = await api("/api/compose/edit", { text: text.value, edit }); }
          catch (error) {
            if (error.status === 0) { queue.unshift(item); await new Promise((r) => setTimeout(r, 1500)); continue; }
            if (started === version) toast(error.message, "error");
            continue;
          }
          // tekst intussen met de hand gewijzigd: dezelfde wijziging opnieuw op de nieuwste stand
          if (started !== version) { queue.unshift(item); needParse = false; continue; }
          replace(result.text);
          learn(item, edit, result);
          accept(result);
        }
        if (!queue.length && !needParse && sync.form) onForm(sync.form);
      }
    } catch (error) {
      toast(error.message, "error");
    } finally {
      busy = false;
      waiting.splice(0).forEach((resolve) => resolve());
    }
  }

  function replace(value) {
    const { selectionStart, selectionEnd, scrollTop } = text;
    text.value = value;
    if (document.activeElement === text) text.setSelectionRange(selectionStart, selectionEnd);
    text.scrollTop = scrollTop;
  }
  return sync;
}
