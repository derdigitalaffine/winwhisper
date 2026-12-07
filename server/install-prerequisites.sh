#!/usr/bin/env bash
# Explicit opt-in host setup for clean Debian/Ubuntu servers.
set -Eeuo pipefail
die(){ printf 'FEHLER: %s\n' "$*" >&2; exit 1; }
yes=0
case "${1:-}" in
  --yes) yes=1;;
  -h|--help) echo "install-prerequisites.sh [--yes]"; exit 0;;
  "") ;;
  *) die "Unbekannte Option";;
esac
(($# <= 1)) || die "Zu viele Argumente."
[[ "$(uname -s)" == Linux ]] || die "Linux erforderlich."
[[ -r /etc/os-release ]] || die "Distribution unbekannt."
. /etc/os-release
case "$ID" in debian|ubuntu) ;; *) die "Für diese Distribution Docker manuell installieren: https://docs.docker.com/engine/install/";; esac
codename="${VERSION_CODENAME:-}"
[[ "$codename" =~ ^[a-z][a-z0-9-]+$ ]] || die "Release-Codename fehlt."
if (( EUID == 0 )); then elevate=(); else command -v sudo >/dev/null || die "sudo fehlt."; elevate=(sudo); fi
if command -v docker >/dev/null && docker compose version >/dev/null 2>&1 &&
   command -v python3 >/dev/null && command -v flock >/dev/null; then
  echo "Voraussetzungen vorhanden; keine Hoständerung."
  exit 0
fi
printf 'Installiere fehlende Voraussetzungen auf %s (%s).\n' "$ID" "$codename"
printf 'Docker-Pakete werden ausschließlich aus dem offiziellen signierten APT-Repository bezogen.\n'
if (( ! yes )); then
  read -r -p 'Host-Pakete installieren? [j/N] ' answer
  [[ "$answer" == j || "$answer" == J || "$answer" == ja ]] || die "Abgebrochen."
fi
if command -v docker >/dev/null; then
  if ! docker compose version >/dev/null 2>&1; then
    die "Bestehende Docker-Installation ohne Compose erkannt. Compose passend zur Installation ergänzen; keine automatische Migration."
  fi
  "${elevate[@]}" apt-get update
  "${elevate[@]}" apt-get install -y --no-install-recommends python3 util-linux
  exit 0
fi
# Never remove conflicting packages or overwrite an existing container installation.
for pkg in docker.io docker-ce docker-ce-cli podman-docker containerd containerd.io runc docker-compose docker-compose-v2; do
  if dpkg-query -W -f='${db:Status-Status}' "$pkg" 2>/dev/null | grep -qx installed; then
    die "Bestehendes Paket $pkg erkannt; manuelle Prüfung erforderlich."
  fi
done
[[ ! -e /etc/apt/sources.list.d/docker.sources && ! -e /etc/apt/sources.list.d/docker.list && ! -e /etc/apt/keyrings/docker.asc && ! -L /etc/apt/keyrings/docker.asc ]] ||
  die "Bestehende Docker-APT-Konfiguration erkannt; nicht überschrieben."
"${elevate[@]}" apt-get update
"${elevate[@]}" apt-get install -y --no-install-recommends ca-certificates curl python3 util-linux
tmp="$(mktemp -d)"
trap 'rm -rf -- "$tmp"' EXIT
curl --fail --silent --show-error --location --proto '=https' --proto-redir '=https' "https://download.docker.com/linux/$ID/gpg" -o "$tmp/docker.asc"
printf 'Types: deb\nURIs: https://download.docker.com/linux/%s\nSuites: %s\nComponents: stable\nArchitectures: %s\nSigned-By: /etc/apt/keyrings/docker.asc\n' "$ID" "$codename" "$(dpkg --print-architecture)" >"$tmp/docker.sources"
"${elevate[@]}" install -m 0755 -d /etc/apt/keyrings
"${elevate[@]}" install -m 0644 "$tmp/docker.asc" /etc/apt/keyrings/docker.asc
"${elevate[@]}" install -m 0644 "$tmp/docker.sources" /etc/apt/sources.list.d/docker.sources
"${elevate[@]}" apt-get update
"${elevate[@]}" apt-get install -y --no-install-recommends docker-ce docker-ce-cli containerd.io docker-buildx-plugin docker-compose-plugin
docker compose version
echo "Docker installiert. Docker-Zugriff für das vorgesehene Benutzerkonto durch den Administrator einrichten."
echo "Keine automatische Gruppenaufnahme (Docker-Zugriff ist root-äquivalent). Danach ./bootstrap.sh ausführen."
