// Vóór het tekenen, zodat er geen flits is.
(function () {
  let choice = "auto";
  try { choice = localStorage.getItem("glassos-thema") || "auto"; } catch (e) { /* geen opslag */ }
  const media = matchMedia("(prefers-color-scheme: dark)");
  const apply = () => {
    document.documentElement.dataset.theme = choice === "auto" ? (media.matches ? "donker" : "licht") : choice;
    document.documentElement.dataset.keuze = choice;
  };
  media.addEventListener("change", apply);
  window.setTheme = (value) => {
    choice = value;
    try { localStorage.setItem("glassos-thema", value); } catch (e) { /* geen opslag */ }
    apply();
  };
  apply();
})();
