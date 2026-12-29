# glassOS: architectuur

## Indeling
- `glassos/core/`    paden, opslag, commando's uitvoeren, logboek, taken, validatie
- `glassos/compose/` compose lezen en ter plekke wijzigen
- `glassos/apps/`    apps beheren, rechten, app-updates, back-upbestand, ongebruikte images
- `glassos/disks/`   schijven, fstab, SMART, slaapstand (hdparm)
- `glassos/system/`  login, gebruikers, shares, updates, veiligheidsupdates, meldingen (web push), metingen, terminal, bestanden
- `glassos/web/`     HTTP-server en de routes per onderdeel
- `web/`             interface (HTML, CSS, JavaScript, xterm.js)
- `tests/`           automatische tests (unit en browser)
- `packaging/`       bestanden voor het .deb-pakket

## Op de server
| Wat | Waar |
| --- | --- |
| Programma | `/usr/lib/glassos` |
| Instellingen | `/etc/glassos/config.json` |
| Apps (compose, logo), logboek, pakketten | `/var/lib/glassos` |
| Meldingen (sleutel en apparaten, alleen root) | `/var/lib/glassos/push.json` |
| Appdata op de systeemschijf | `/srv/glassos/appdata` |
| Appdata op een schijf | `<aankoppelpunt>/appdata` |

## Macht klein houden
- De dienst draait als root (PAM, schijven, eigenaren van mappen).
- Commando's gaan altijd als lijst met argumenten, nooit door een shell.
- Namen van apps, containers, gebruikers, shares en apparaten worden gevalideerd.
- Bijwerken draait in een eigen systemd-taak (`glassos-update`) met `update.sh`, dat alleen een pakket uit de eigen pakketmap installeert.
- Elke POST en elke websocket heeft een Origin-controle. Geen sudo-regels.

## Pakket en releases
`bouw.sh` maakt `dist/glassos_<versie>_all.deb`. Docker komt mee via `docker.io`,
`docker-cli` (alleen waar die apart is, zoals Debian 13) en `docker-compose-v2` (Ubuntu)
of `docker-compose` 2.x (Debian 13). Wie al Docker van docker.com heeft, houdt die.

De workflow `release.yml` test bij elke push. Verandert `VERSIE` op main en slagen alle
tests (Chromium, Firefox en WebKit), dan komt er een release `vX.Y.Z`.

## Ontwerpkeuzes
- Instellingen wijzigen begint met `store.read_for_change`: een beschadigd bestand geeft een fout en geldt nooit als leeg.
- Bijwerken schrijft de uitvoer naar `/var/lib/glassos/bijwerken.log`; `selfupdate.verify` meldt in het logboek of het lukte.
- De compose-tekst is de bron. Wijzigingen worden op YAML-posities in de tekst gezet.
- Lege aankoppelmappen zijn vergrendeld (`chattr +i`), zodat Docker niets op de
  systeemschijf kan aanmaken als een schijf ontbreekt. Docker wacht bij het opstarten
  op de appdata-schijf.
- App-updates (`apps/updates.py`): glassOS vraagt de registry elk uur om de digest van de nieuwste image en vergelijkt
  die met wat er draait. Zoeken haalt nooit iets op. Lukt vergelijken niet, dan blijft de vorige uitslag staan met de
  reden erbij. Meerdere apps worden na elkaar bijgewerkt. Een app die uit staat, blijft uit. Een mislukte automatische
  update wordt voor dezelfde versie hooguit eens per dag herhaald. App-updates staan alleen op de pagina Apps (`/api/apps`),
  los van glassOS en apt (`/api/updates`), zodat een trage apt ze niet kan ophouden.
- Containers lezen gaat rechtstreeks via de Docker-socket (`core/dockerapi.py`, alleen GET); alles wat iets
  verandert gaat via `docker` en `docker compose`.
- Monitor: `sensors.py` leest /proc en /sys, `monitor.py` meet op de achtergrond en bewaart 24 uur in het geheugen,
  `processes.py` leest processen alleen zolang Taakbeheer open is. Slapende schijven worden niet gewekt.
- De browser bewaart bestanden van de interface en vraagt alleen of ze veranderd zijn (ETag). Logo's hebben een uniek nummer.
- Shares schrijven als de eigenaar van de gedeelde map (`force user`), zodat bestaande
  bestanden niet aangepast hoeven te worden.
