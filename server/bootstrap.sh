#!/usr/bin/env bash
set -Eeuo pipefail
cd -- "$(dirname -- "$0")"
umask 077
die(){ printf 'FEHLER: %s\n' "$*" >&2; exit 1; }
profile=""; port=""; models=""; asr=""; openwebui_key_file=""; start=1
while (($#)); do
  case "$1" in
    --profile) (($# >= 2)) || die "Profil fehlt"; profile="$2"; shift 2;;
    --port) (($# >= 2)) || die "Port fehlt"; port="$2"; shift 2;;
    --llm-models) (($# >= 2)) || die "Modellliste fehlt"; models="$2"; shift 2;;
    --asr) asr=1; shift;;
    --no-asr) asr=0; shift;;
    --no-start) start=0; shift;;
    -h|--help) echo "bootstrap.sh [--profile auto|cpu|nvidia] [--port 8765] [--llm-models MODEL,MODEL] [--asr|--no-asr] [--no-start]"; exit 0;;
    *) die "Unbekannte Option: $1";;
  esac
done
[[ "$(uname -s)" == Linux ]] || die "Linux erforderlich."
(( EUID != 0 )) || die "Als normaler Benutzer mit Docker-Zugriff starten."
for tool in python3 docker flock; do command -v "$tool" >/dev/null || die "$tool fehlt (siehe server/README.md)."; done
docker compose version >/dev/null || die "Docker Compose v2 fehlt."
docker info >/dev/null 2>&1 || die "Docker-Daemon oder Benutzerberechtigung prüfen."
[[ ! -L .state && ! -L .env ]] || die "Symbolische Links sind nicht zulässig."
mkdir -p .state; chmod 700 .state
[[ ! -L .state/jobs ]] || die "Job-Verzeichnis darf kein symbolischer Link sein."
mkdir -p .state/jobs; chmod 700 .state/jobs
[[ ! -L .state/auth ]] || die "Auth-Verzeichnis darf kein symbolischer Link sein."
mkdir -p .state/auth; chmod 700 .state/auth
[[ ! -L .state/openwebui.api_key ]] || die "OpenWebUI-Secret darf kein symbolischer Link sein."
if [[ ! -e .state/openwebui.api_key ]]; then install -m 600 /dev/null .state/openwebui.api_key; fi
exec 9>.state/bootstrap.lock
flock -n 9 || die "Eine Einrichtung läuft bereits."
python3 - <<'PY'
from pathlib import Path
import os
path = Path(".state/auth/keys.json")
if path.is_symlink():
    raise SystemExit("Token-Registry darf kein symbolischer Link sein.")
if not path.exists():
    with path.open("x", encoding="utf-8") as f:
        f.write('{"version":1,"keys":[]}\n')
os.chmod(path, 0o600)
PY
read_env(){ sed -n "s/^$1=//p" .env 2>/dev/null | head -n 1 || true; }
if [[ -f .env ]]; then
  [[ "$(read_env WW_UID)" == "$(id -u)" && "$(read_env WW_GID)" == "$(id -g)" ]] || die "Anderer Installationsbenutzer."
  profile="${profile:-$(read_env WW_PROFILE)}"
  port="${port:-$(read_env WW_PORT)}"
  models="${models:-$(read_env WW_LLM_MODELS)}"
  asr="${asr:-$(read_env WW_ASR_ENABLED)}"
  openwebui_key_file="${openwebui_key_file:-$(read_env WW_OPENWEBUI_API_KEY_FILE)}"
fi
profile="${profile:-auto}"; port="${port:-8765}"
models="${models:-gemma4:e2b,qwen3:14b-q4_K_M}"
asr="${asr:-0}"
[[ "$asr" == 0 || "$asr" == 1 ]] || die "Ungültige ASR-Konfiguration."
if [[ "$asr" == 1 ]]; then
  [[ ! -L .state/asr-models ]] || die "Modellcache darf kein symbolischer Link sein."
  mkdir -p .state/asr-models; chmod 700 .state/asr-models
fi
WW_MODELS_CHECK="$models" python3 - <<'PY'
import os, re
models = os.environ["WW_MODELS_CHECK"].split(",")
if len(models) > 16 or len(set(models)) != len(models) or any(not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.:/-]{0,127}", m) or m.lower().endswith(("-cloud", ":cloud")) for m in models):
    raise SystemExit("Ungültige Modellliste: höchstens 16 unterschiedliche lokale Modell-IDs, komma-getrennt.")
PY
[[ "$port" =~ ^[0-9]{1,5}$ ]] || die "Ungültiger Port."
(( 10#$port >= 1024 && 10#$port <= 65535 )) || die "Port: 1024–65535."
port="$((10#$port))"
has_nvidia(){
  command -v nvidia-smi >/dev/null && nvidia-smi -L >/dev/null 2>&1 &&
    docker info --format '{{json .Runtimes}}' | grep -q '"nvidia"'
}
case "$profile" in
  auto) if has_nvidia; then profile=nvidia; else profile=cpu; fi;;
  cpu) ;;
  nvidia) has_nvidia || die "NVIDIA-Treiber oder Container Toolkit fehlt.";;
  *) die "Profil: auto, cpu oder nvidia.";;
esac
for f in .state/discovery.token .state/discovery.sha256; do
  [[ ! -L "$f" ]] || die "Secret darf kein symbolischer Link sein."
done
python3 - <<'PY'
import hashlib, os, re, secrets
from pathlib import Path
token_file = Path(".state/discovery.token")
hash_file = Path(".state/discovery.sha256")
if token_file.exists():
    token = token_file.read_text().strip()
    if not re.fullmatch(r"[A-Za-z0-9_-]{43}", token):
        raise SystemExit("Bestehendes Token ungültig.")
elif hash_file.exists():
    raise SystemExit("Token fehlt, Hash existiert; Wiederherstellung erforderlich.")
else:
    token = secrets.token_urlsafe(32)
    with token_file.open("x") as f:
        f.write(token + "\n")
digest = hashlib.sha256(token.encode()).hexdigest()
if hash_file.exists() and hash_file.read_text().strip() != digest:
    raise SystemExit("Token und Hash stimmen nicht überein.")
if not hash_file.exists():
    with hash_file.open("x") as f:
        f.write(digest + "\n")
os.chmod(token_file, 0o600)
os.chmod(hash_file, 0o600)
PY
tmp="$(mktemp .env.XXXXXX)"
trap 'rm -f -- "$tmp"' EXIT
printf 'WW_UID=%s\nWW_GID=%s\nWW_PROFILE=%s\nWW_PORT=%s\nWW_LLM_MODELS=%s\nWW_ASR_ENABLED=%s\nWW_OPENWEBUI_API_KEY_FILE=%s\n' "$(id -u)" "$(id -g)" "$profile" "$port" "$models" "$asr" "$openwebui_key_file" >"$tmp"
mv -f -- "$tmp" .env
unset COMPOSE_PROFILES WW_UID WW_GID WW_PROFILE WW_PORT WW_LLM_MODELS WW_ASR_ENABLED WW_OPENWEBUI_API_KEY_FILE
compose=(docker compose --env-file .env -f compose.yaml --profile "$profile")
if [[ "$asr" == 1 ]]; then
  compose+=(-f compose.asr.yaml)
  [[ "$profile" != nvidia ]] || compose+=(-f compose.asr-nvidia.yaml)
fi
"${compose[@]}" config --quiet
printf 'Profil: %s\nGateway: http://127.0.0.1:%s\n' "$profile" "$port"
if (( start )); then ./stack.sh up; ./stack.sh status; fi
printf 'Token: server/.state/discovery.token (nicht weitergeben)\nDiagnose: ./stack.sh doctor\nLLM-Vorschau: ./stack.sh pull MODEL. ASR optional: --asr und ./stack.sh pull-asr MODEL. Keine Verwaltungsdaten.\n'
