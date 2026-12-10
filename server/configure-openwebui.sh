#!/usr/bin/env bash
set -Eeuo pipefail
cd -- "$(dirname -- "$0")"
umask 077
die(){ printf 'FEHLER: %s\n' "$*" >&2; exit 1; }
(( EUID != 0 )) || die "Als normaler Benutzer mit Docker-Zugriff starten."
[[ $# == 1 && -f "$1" && ! -L "$1" ]] || die "Aufruf: ./configure-openwebui.sh /pfad/WinWhisper-Serverzugang.txt"
[[ -f .env && ! -L .env ]] || die "Bitte zuerst ./bootstrap.sh ausführen."
[[ ! -L .state/openwebui.api_key ]] || die "OpenWebUI-Secret darf kein symbolischer Link sein."

python3 - "$1" <<'PY'
from pathlib import Path
import os, re, sys, tempfile

source=Path(sys.argv[1])
secret=Path('.state/openwebui.api_key')
env=Path('.env')
text=source.read_text(encoding='utf-8')
matches=re.findall(r'^API-Schlüssel:\s*([A-Za-z0-9._-]{20,256})\s*$',text,re.M)
if len(matches)!=1:
    raise SystemExit('Zugangstext muss genau einen OpenWebUI-API-Schlüssel enthalten.')
key=matches[0]
if secret.exists() and (secret.is_symlink() or not secret.is_file()):
    raise SystemExit('OpenWebUI-Secret ist kein reguläres File.')

def atomic(path, content):
    fd,name=tempfile.mkstemp(prefix=path.name+'.',dir=path.parent)
    try:
        os.fchmod(fd,0o600)
        with os.fdopen(fd,'w',encoding='utf-8') as f:
            f.write(content); f.flush(); os.fsync(f.fileno())
        os.replace(name,path)
    finally:
        try: os.unlink(name)
        except FileNotFoundError: pass

atomic(secret,key+'\n')
models=','.join((
 'offen-qwen3.5-35b-a3b-q3km:latest',
 'devstral-small-2:24b',
 'gpt-oss:20b',
 'deepseek-r1:32b',
 'glm-4.7-flash:latest',
 'qwen3.5:35b-a3b',
 'qwen3-coder:30b',
 'mistral-small3.1:24b-instruct-2503-q4_K_M',
 'phi4-mini:latest',
 'llama3.1:8b',
 'qwen3:30b-a3b',
 'llama3.2:3b',
 'gemma4:26b-a4b-it-qat-thinking',
 'gemma4:26b-a4b-it-qat',
))
lines=env.read_text(encoding='utf-8').splitlines()
updates={'WW_LLM_MODELS':models,'WW_OPENWEBUI_API_KEY_FILE':'/run/secrets/openwebui_api_key'}
seen=set(); result=[]
for line in lines:
    keyname=line.partition('=')[0]
    if keyname in updates:
        if keyname not in seen: result.append(keyname+'='+updates[keyname]); seen.add(keyname)
    else: result.append(line)
for keyname,value in updates.items():
    if keyname not in seen: result.append(keyname+'='+value)
atomic(env,'\n'.join(result)+'\n')
print('OpenWebUI-Secret installiert (Modus 0600); 14 freigegebene Textmodelle konfiguriert.')
PY

./stack.sh up
./stack.sh doctor
