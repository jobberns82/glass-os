# glassOS: architectuur

## Indeling
- `glassos/core/`    paden, opslag, commando's uitvoeren, logboek, taken, validatie
- `glassos/compose/` compose lezen en ter plekke wijzigen
- `glassos/apps/`    apps beheren, rechten, app-updates
- `glassos/disks/`   schijven, fstab, SMART
- `glassos/machines/` virtuele machines (libvirt) en het scherm (VNC via websocket)
- `glassos/system/`  login, gebruikers, shares, updates, metingen, terminal, bestanden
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
| Appdata op de systeemschijf | `/srv/glassos/appdata` |
| Appdata op een schijf | `<aankoppelpunt>/appdata` |
| Machines en ISO's | `<aankoppelpunt>/machines` of `/srv/glassos/machines` |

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
- De compose-tekst is de bron. Wijzigingen worden op YAML-posities in de tekst gezet.
- Lege aankoppelmappen zijn vergrendeld (`chattr +i`), zodat Docker niets op de
  systeemschijf kan aanmaken als een schijf ontbreekt. Docker wacht bij het opstarten
  op de appdata-schijf.
- App-updates worden gevonden door de nieuwe image alvast te downloaden en te vergelijken.
- Machines draaien met KVM/QEMU via libvirt (`qemu:///system`), op het standaard NAT-netwerk van
  libvirt: geen netwerkbrug en geen wijziging aan het netwerk van de server. Docker weigert standaard
  doorgestuurd verkeer; glassOS zet daarom twee regels voor `virbr0` in `DOCKER-USER`, de keten die
  Docker daarvoor bedoelt. Het scherm (VNC) luistert alleen op 127.0.0.1 en gaat via de websocket
  `/ws/machine`, achter de login. Windows krijgt UEFI, TPM (swtpm) en SATA/e1000e, zodat er geen
  extra stuurprogramma's nodig zijn.
- Shares schrijven als de eigenaar van de gedeelde map (`force user`), zodat bestaande
  bestanden niet aangepast hoeven te worden.
