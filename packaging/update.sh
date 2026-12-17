#!/bin/sh
# Draait als eigen systemd-taak; installeert alleen een pakket uit de eigen pakketmap.
set -eu
case "$1" in
  /var/lib/glassos/pakketten/glassos_[0-9]*_all.deb) ;;
  *) echo "Geweigerd: $1" >&2; exit 1 ;;
esac
case "$1" in *..*) exit 1 ;; esac
export DEBIAN_FRONTEND=noninteractive
apt-get -o DPkg::Lock::Timeout=600 update || true
apt-get install -y --allow-downgrades -o DPkg::Lock::Timeout=600 -o Dpkg::Options::=--force-confold "$1"
