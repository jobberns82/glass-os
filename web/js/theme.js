// Vóór het tekenen, zodat er geen flits is.
(function () {
  const read = (key, standard) => { try { return localStorage.getItem(key) || standard; } catch (e) { return standard; } };
  const save = (key, value) => { try { localStorage.setItem(key, value); } catch (e) { /* geen opslag */ } };
  let choice = read("glassos-thema", "auto");
  const root = document.documentElement.dataset, media = matchMedia("(prefers-color-scheme: dark)");
  const apply = () => {
    root.theme = choice === "auto" ? (media.matches ? "donker" : "licht") : choice;
    root.keuze = choice;
  };
  media.addEventListener("change", apply);
  window.setTheme = (value) => { save("glassos-thema", value); choice = value; apply(); };
  window.setColor = (value) => { save("glassos-kleur", value); root.color = value; };
  window.setFinish = (value) => { save("glassos-afwerking", value); root.finish = value; };
  root.color = read("glassos-kleur", "");
  root.finish = read("glassos-afwerking", "glas");
  apply();
})();
