#!/usr/bin/env bash
# Install an operator-provided certificate; never disable client verification.
set -Eeuo pipefail
cd -- "$(dirname -- "$0")"
umask 077
die(){ printf 'FEHLER: %s\n' "$*" >&2; exit 1; }
[[ -f .env && ! -L .env ]] || die "Zuerst bootstrap.sh ausführen."
(( EUID != 0 )) || die "Als Installationsbenutzer ausführen."
command -v openssl >/dev/null || die "OpenSSL installieren."
cert=""; key=""; bind="127.0.0.1"; port="8443"
while (($#)); do
  case "$1" in
    --cert) (($# >= 2)) || die "Zertifikat fehlt"; cert="$2"; shift 2;;
    --key) (($# >= 2)) || die "Schlüssel fehlt"; key="$2"; shift 2;;
    --bind) (($# >= 2)) || die "Bind-Adresse fehlt"; bind="$2"; shift 2;;
    --port) (($# >= 2)) || die "Port fehlt"; port="$2"; shift 2;;
    -h|--help) echo "configure-tls.sh --cert /path/fullchain.pem --key /path/privkey.pem [--bind IPv4] [--port 8443]"; exit 0;;
    *) die "Unbekannte Option: $1";;
  esac
done
[[ -f "$cert" && -r "$cert" && -f "$key" && -r "$key" ]] || die "Lesbares Zertifikat und Schlüssel erforderlich."
WW_TLS_BIND_CHECK="$bind" WW_TLS_PORT_CHECK="$port" python3 - <<'PY'
import ipaddress, os
address = ipaddress.IPv4Address(os.environ["WW_TLS_BIND_CHECK"])
port = int(os.environ["WW_TLS_PORT_CHECK"])
if address.is_multicast or not 1024 <= port <= 65535:
    raise SystemExit("Ungültige IPv4-Adresse oder Port.")
PY
port="$(python3 -c 'import sys; print(int(sys.argv[1]))' "$port")"
if [[ "$port" == "$(sed -n 's/^WW_PORT=//p' .env)" && ( "$bind" == 127.0.0.1 || "$bind" == 0.0.0.0 ) ]]; then
  die "TLS-Port kollidiert mit Gateway-Port."
fi
[[ ! -L .state/tls && ! -L .state/tls.env ]] || die "TLS-Konfiguration darf kein symbolischer Link sein."
openssl x509 -in "$cert" -noout -checkend 86400 || die "Zertifikat läuft innerhalb 24 Stunden ab."
cert_pub="$(openssl x509 -in "$cert" -pubkey -noout | openssl pkey -pubin -outform DER | openssl dgst -sha256)"
key_pub="$(openssl pkey -in "$key" -passin pass: -pubout -outform DER | openssl dgst -sha256)"
[[ "$cert_pub" == "$key_pub" ]] || die "Zertifikat und Schlüssel passen nicht zusammen."
exec 9>.state/bootstrap.lock
flock -n 9 || die "Eine Einrichtung läuft bereits."
mkdir -p .state/tls; chmod 700 .state/tls
for f in fullchain.pem privkey.pem; do [[ ! -L ".state/tls/$f" ]] || die "TLS-Datei darf kein Symlink sein."; done
# Copy to private temporaries before replacing; running nginx keeps its loaded
# certificate until explicitly restarted by the operator.
tmp="$(mktemp -d .state/tls-new.XXXXXX)"
trap 'rm -rf -- "$tmp"' EXIT
install -m 0600 "$cert" "$tmp/fullchain.pem"
install -m 0600 "$key" "$tmp/privkey.pem"
printf 'WW_TLS_BIND=%s\nWW_TLS_PORT=%s\n' "$bind" "$port" >"$tmp/tls.env"
mv -f "$tmp/fullchain.pem" .state/tls/fullchain.pem
mv -f "$tmp/privkey.pem" .state/tls/privkey.pem
mv -f "$tmp/tls.env" .state/tls.env
echo "TLS eingerichtet: $bind:$port. Zertifikatskette und Hostname müssen am Client vertrauenswürdig sein."
echo "Aktivieren oder erneuern: ./stack.sh tls-up"
echo "Nur Entwicklungsvorschau; keine Freigabe für echte Verwaltungsdaten."
