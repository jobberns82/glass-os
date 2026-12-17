# glassOS

Visueel beheerpaneel voor een thuisserver met Debian 13 of Ubuntu 24.04 en nieuwer. Versie 1.0.4.

## Installeren (één keer)

Dit is de enige stap met een commando. Log in op de server (op het scherm of via SSH) en plak één regel.

Ubuntu:

```sh
wget -O /tmp/glassos.deb https://github.com/jobberns82/glass-os/releases/latest/download/glassos.deb && sudo apt update && sudo apt install -y /tmp/glassos.deb
```

Debian zonder `sudo`: typ eerst `su -` met het rootwachtwoord en plak dan:

```sh
wget -O /tmp/glassos.deb https://github.com/jobberns82/glass-os/releases/latest/download/glassos.deb && apt update && apt install -y /tmp/glassos.deb
```

Docker komt vanzelf mee.

## Eerste start

1. Open `http://<ip-van-de-server>:8090`.
2. Log in met je gewone Linux-account (niet `root`).
3. Kies waar de appdata komt: een schijf of de systeemschijf.
4. Ga naar Apps, kies Nieuwe app en plak een compose.

## Goed om te weten

- Alleen voor thuisgebruik. Zet glassOS niet open naar internet; HTTPS regelt een proxy.
- Ieder gewoon Linux-account met een wachtwoord kan inloggen en heeft dan volledig beheer,
  ook accounts die je alleen voor shares aanmaakt.
- Schijfbewerkingen zijn alleen met nagebootste commando's getest. Probeer ze eerst op een testschijf.

## Ontwikkelen

`pytest` draait alle tests (`GLASSOS_BROWSERS="chromium firefox webkit"` voor alle browsers).
`GLASSOS_DEV=1 GLASSOS_ROOT=/tmp/glassos python3 -m glassos` start zonder echte schijven of Docker
(gebruiker `job`, wachtwoord `glassos`). `./bouw.sh` maakt het pakket. Zie `ARCHITECTUUR.md`.
