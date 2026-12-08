#!/usr/bin/env bash
set -Eeuo pipefail
cd -- "$(dirname -- "$0")"
die(){ printf 'FEHLER: %s\n' "$*" >&2; exit 1; }
[[ -f .env && ! -L .env ]] || die "Zuerst ./bootstrap.sh ausführen."
read_env(){ sed -n "s/^$1=//p" .env | head -n 1; }
profile="$(read_env WW_PROFILE)"; port="$(read_env WW_PORT)"
[[ "$profile" == cpu || "$profile" == nvidia ]] || die "Ungültiges Profil."
[[ "$port" =~ ^[0-9]{1,5}$ ]] || die "Ungültiger Port."
(( 10#$port >= 1024 && 10#$port <= 65535 )) || die "Ungültiger Port."
asr="$(read_env WW_ASR_ENABLED)"
asr="${asr:-0}"
[[ "$asr" == 0 || "$asr" == 1 ]] || die "Ungültige ASR-Konfiguration."
unset COMPOSE_PROFILES WW_UID WW_GID WW_PROFILE WW_PORT WW_LLM_MODELS WW_ASR_ENABLED
compose=(docker compose --env-file .env -f compose.yaml --profile "$profile")
if [[ "$asr" == 1 ]]; then
  compose+=(-f compose.asr.yaml)
  [[ "$profile" != nvidia ]] || compose+=(-f compose.asr-nvidia.yaml)
fi
tls=0
unset WW_TLS_BIND WW_TLS_PORT
if [[ -f .state/tls.env && ! -L .state/tls.env ]]; then
  tls=1
  compose+=(--env-file .state/tls.env -f compose.tls.yaml)
fi
service="ollama-$profile"
case "${1:-status}" in
  up)
    inactive=ollama-nvidia; [[ "$profile" == nvidia ]] && inactive=ollama-cpu
    docker compose --env-file .env --profile cpu --profile nvidia rm --stop --force "$inactive"
    services=(gateway "$service")
    [[ "$tls" == 0 ]] || services+=(tls)
    "${compose[@]}" up -d --build --wait --wait-timeout 180 "${services[@]}";;
  tls-up)
    [[ "$tls" == 1 ]] || die "Zuerst ./configure-tls.sh ausführen."
    "${compose[@]}" up -d --force-recreate tls
    "${compose[@]}" exec -T tls nginx -t;;
  tls-down)
    [[ "$tls" == 1 ]] || die "Keine TLS-Konfiguration."
    "${compose[@]}" stop tls;;
  admin) shift; PYTHONPATH=.. python3 -m server.admin "$@";;
  tokens) shift; PYTHONPATH=.. python3 -m server.auth "$@";;
  status) "${compose[@]}" ps;;
  logs) "${compose[@]}" logs --tail=100 -f "${2:-gateway}";;
  restart)
    services=(gateway "$service")
    [[ "$tls" == 0 ]] || services+=(tls)
    "${compose[@]}" restart "${services[@]}";;
  down) "${compose[@]}" down;;
  doctor)
    docker compose version
    "${compose[@]}" config --quiet
    "${compose[@]}" ps
    WW_CHECK_PORT="$port" python3 - <<'PY'
import json, os, urllib.request, urllib.error
from pathlib import Path
base = "http://127.0.0.1:" + os.environ["WW_CHECK_PORT"]
token = Path(".state/discovery.token").read_text().strip()
opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
for route in ("/health/live", "/health/ready", "/v1/capabilities"):
    request = urllib.request.Request(base + route, headers={"Authorization": "Bearer " + token})
    try:
        with opener.open(request, timeout=5) as response:
            print(route, response.status, json.loads(response.read()))
    except urllib.error.HTTPError as error:
        if route == "/health/ready" and error.code == 503:
            print(route, "503 (no allowed model installed or worker unavailable)")
        else:
            raise
PY
    ;;
  pull-asr)
    [[ "$asr" == 1 ]] || die "Zuerst ./bootstrap.sh --asr ausführen."
    model="${2:-}"
    case "$model" in tiny|base|small|medium|large-v3) ;; *) die "Whisper-Modell: tiny, base, small, medium, large-v3";; esac
    "${compose[@]}" exec -T gateway python -m whisperx_studio.model_download "$model";;
  test-asr)
    [[ "$asr" == 1 ]] || die "Zuerst ./bootstrap.sh --asr ausführen."
    [[ $# -ge 2 ]] || die "Aufruf: ./stack.sh test-asr TEST.wav [MODEL] [auto|de|en]"
    PYTHONPATH=.. python3 smoke_asr.py "$port" "$2" "${3:-small}" "${4:-auto}";;
  test-llm) python3 smoke_llm.py "$port" "${2:-}";;
  models) "${compose[@]}" exec -T "$service" ollama list;;
  pull)
    model="${2:-}"; [[ "$model" =~ ^[A-Za-z0-9][A-Za-z0-9_.:/-]{0,127}$ ]] || die "Modell-ID erforderlich."
    "${compose[@]}" exec -T "$service" ollama pull "$model";;
  *) die "Aufruf: $0 {up|status|logs [service]|restart|down|doctor|models|pull MODEL|pull-asr MODEL|test-llm [MODEL]|test-asr WAV [MODEL] [LANG]|tokens COMMAND|admin [--port PORT]|tls-up|tls-down}";;
esac
