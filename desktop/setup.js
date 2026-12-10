(function(){
  'use strict';
  const api=window.studio,$=id=>document.getElementById(id);if(!api)return;
  let working=false,stateBusy=false,lastStatus={},activeWhisperStatus='',serviceState={},quickPhase='',initialModelCheck=false,taskError='';

  const body=document.querySelector('#runtimeDialog .setup-body');
  body.innerHTML=`
    <section class="setup-quick" id="setupQuick">
      <p class="eyebrow">EMPFOHLENER SCHNELLSTART</p>
      <h3 id="setupQuickTitle">WinWhisper startklar machen</h3>
      <p id="setupQuickDescription">Wir installieren die lokale Transkriptionsumgebung, erkennen die passende Hardware und laden dein Sprachmodell. Keine Docker- oder WSL-Einrichtung nötig. Internet und mehrere GB freier Speicher werden benötigt; deine Aufnahmen bleiben lokal.</p>
      <ol class="setup-steps" aria-label="Einrichtungsfortschritt">
        <li id="setupStepEngine">1 · Transkriptionsumgebung prüfen</li>
        <li id="setupStepModel">2 · Sprachmodell prüfen</li>
        <li id="setupStepReady">3 · Aufnahme und Transkription</li>
      </ol>
      <label class="input-group"><span>Sprachmodell</span><select id="setupAsrModel"><option value="tiny">Tiny · kleinster Download, sehr schnell</option><option value="base">Base · klein und kompakt</option><option value="small" selected>Small · ausgewogen, Standard</option><option value="medium">Medium · genauer, größer</option><option value="large-v3">Large v3 · höchste Qualität, sehr groß</option></select></label>
      <p id="setupQuickStatus" role="status" aria-live="polite">Voraussetzungen werden geprüft …</p>
      <div class="setup-actions"><button id="setupQuickStart" class="btn btn-teal" data-setup="quick">Automatisch einrichten</button><button id="setupCancelDownload" class="btn btn-white" hidden>Modell-Download abbrechen</button><button id="setupReadyClose" class="btn btn-white" hidden>Zum Studio</button></div>
      <p>KI-Protokolle und Sprechertrennung sind optional und können später eingerichtet werden.</p>
    </section>
    <details id="setupAdvanced"><summary>Erweiterte Einrichtung und Reparatur</summary>
    <p>WhisperX kann direkt unter Windows laufen. <strong>Windows nativ</strong> ist der empfohlene Weg und benötigt weder WSL noch Docker. Docker/WSL bleibt als Kompatibilitätsmodus verfügbar.</p>
    <label class="input-group"><span>Lokale Laufzeit</span><select id="setupRuntime"><option value="native">Windows nativ · empfohlen</option><option value="thin">Zentraler Server · schlanke Projektlaufzeit</option><option value="docker">Docker / WSL 2 · erweitert</option></select></label>
    <div class="setup-status"><span id="setupDocker"></span><span id="setupEngine"></span><span id="setupDevice"></span><span id="setupOllama"></span></div>
    <section data-runtime-native>
      <h3>1 · WhisperX direkt unter Windows</h3>
      <p>WinWhisper richtet eine eigene Python-3.12-Umgebung im Arbeitsordner ein. Fehlt Python, wird die Benutzer-Version über winget installiert. Dafür sind keine Linux-VM und kein Docker Desktop nötig.</p>
      <label>Verarbeitung <select id="setupMode"><option value="auto">Automatisch · NVIDIA-GPU prüfen, sonst CPU</option><option value="cpu">Nur CPU · maximale Kompatibilität</option><option value="gpu">NVIDIA-GPU erforderlich</option></select></label>
      <p>Die erste Einrichtung lädt WhisperX und PyTorch. Bei NVIDIA wird CUDA 12.8 getestet; schlägt der Test im Automatikmodus fehl, bleibt die CPU-Laufzeit verwendbar.</p>
      <div class="setup-actions"><button id="setupPrepare" class="btn btn-teal" data-setup="prepare">Windows-Laufzeit einrichten / reparieren</button><button class="btn btn-white" data-setup="start">Vorhandene Umgebung starten</button><button class="btn btn-white" data-setup="restart">Umgebung neu starten</button><button class="btn btn-white" data-setup="refresh">Prüfen</button></div>
      <h3>2 · Auswertungen optional</h3>
      <p>Aufnahme und Transkription funktionieren ohne Ollama. Für Protokolle, Zusammenfassungen und Aufgabenlisten kann Ollama nativ für den aktuellen Windows-Benutzer installiert werden.</p>
      <div class="setup-actions"><button class="btn btn-white" data-setup="ollama">Ollama optional installieren</button></div>
    </section>
    <section data-runtime-docker hidden>
      <h3>1 · Docker-Kompatibilitätsmodus</h3>
      <p>Nur verwenden, wenn die native Laufzeit auf diesem Rechner nicht eingesetzt werden kann. Dieser Modus benötigt WSL 2, Docker Desktop und Linux-Container.</p>
      <div class="setup-actions"><button class="btn btn-white" data-setup="wsl">WSL 2 einrichten</button><button class="btn btn-white" data-setup="docker">Docker Desktop installieren</button><button class="btn btn-white" data-setup="start-docker">Docker Desktop starten</button><button class="btn btn-white" data-setup="refresh">Prüfen</button></div>
      <label>Verarbeitung <select id="setupDockerMode"><option value="auto">Automatisch · NVIDIA-GPU, sonst CPU</option><option value="cpu">Nur CPU</option><option value="gpu">NVIDIA-GPU erforderlich</option></select></label>
      <div class="setup-actions"><button class="btn btn-teal" data-setup="prepare">Docker-Laufzeit einrichten</button><button class="btn btn-white" data-setup="start">Vorhandene Umgebung starten</button><button class="btn btn-white" data-setup="restart">Umgebung neu starten</button></div>
    </section>
    <section data-runtime-thin hidden><h3>Schlanke Windows-Projektlaufzeit</h3><p>Nur Python, NumPy und FFmpeg für Aufnahme, Import, Schnitt, Projekte und Exporte. WhisperX, PyTorch, CUDA und Ollama werden nicht installiert. Serverprofile oben konfigurieren.</p><div class="setup-actions"><button class="btn btn-teal" data-setup="prepare">Projektlaufzeit einrichten</button><button class="btn btn-white" data-setup="start">Vorhandene Umgebung starten</button></div></section>
    <details id="gpuDiagnosticsPanel" class="gpu-diagnostics">
      <summary>GPU-Diagnose · Live-Auslastung und KI-Beschleunigung</summary>
      <p>Diese Werte werden nur bei geöffnetem Bereich alle 5 Sekunden aktualisiert. Die Auslastung von nvidia-smi gilt für die gesamte Grafikkarte – nicht nur für WinWhisper. Ollama zeigt die Speicherverteilung aktuell geladener Modelle.</p>
      <div class="gpu-diag-grid">
        <section><strong>NVIDIA · VRAM und GPU</strong><p id="gpuHardware">Noch nicht geprüft.</p></section>
        <section><strong>CUDA · PyTorch · CTranslate2</strong><p id="gpuCuda">Noch nicht geprüft.</p></section>
        <section><strong>WhisperX · Transkriptionsgerät</strong><p id="gpuWhisper">Noch nicht geprüft.</p></section>
        <section><strong>Ollama · Protokolle und KI</strong><p id="gpuOllama">Noch nicht geprüft.</p><p id="gpuModels"></p></section>
      </div>
      <p id="gpuAdvice" class="gpu-diag-advice">Während einer Transkription oder KI-Auswertung öffnen, um die Nutzung zu beobachten.</p>
      <h3>Lokalen Whisper-Leistungstest</h3>
      <p>Verarbeitet bis zu 30 Sekunden des geöffneten, behaltenen Audios mit dem ausgewählten Modell und der aktuellen Geräteauswahl. Der Test bleibt lokal und ändert dein Transkript nicht.</p>
      <div class="setup-actions"><button type="button" class="btn btn-teal" id="gpuBenchmark">Leistungstest starten</button><button type="button" class="btn btn-white" id="gpuRefresh">Jetzt prüfen</button><span id="gpuUpdated" class="setup-workspace" aria-live="polite">Noch nicht aktualisiert</span></div>
      <p id="gpuBenchmarkResult" role="status" aria-live="polite">Öffne ein Audioprojekt, um den Test zu starten.</p>
    </details>
    <h3>3 · Whisper-Modell verwalten</h3>
    <p>Wähle das Modell, das für neue Transkriptionen verwendet werden soll. Die Auswahl wird sofort gespeichert. <strong>Tiny</strong> ist die kleinste und schnellste Variante; Small bleibt der ausgewogene Standard.</p>
    <p>Die Modellauswahl befindet sich im Schnellstart oben.</p>
    <p id="setupAsrState" class="setup-workspace">Modellstatus wird gelesen …</p>
    <div class="setup-actions"><button id="setupAsr" class="btn btn-teal" data-setup="asr">Ausgewähltes Whisper-Modell installieren / prüfen</button><button id="setupAsrRemove" class="btn btn-white" data-setup="asr-remove">Ausgewähltes Whisper-Modell entfernen</button><button id="setupGemma" class="btn btn-white" data-setup="gemma">Gemma e2b laden</button><button id="setupQwen" class="btn btn-white" data-setup="qwen">Qwen 14B laden</button></div>
    <p>Auch ein abgebrochener oder unvollständiger Whisper-Download kann über „entfernen“ aus dem lokalen Cache gelöscht und danach sauber neu installiert werden.</p>
    <p>Beim Whisper-Download öffnet sich das Einrichtungsprotokoll automatisch. Dort siehst du Quelle, Cache-Prüfung, Downloadfortschritt, Verifikation und eine konkrete Fehlermeldung.</p>
    <p>Für Sprechertrennung anschließend in den Transkriptionseinstellungen „Sprechermodell einrichten“ wählen.</p>
    </details>
    <details data-setup-log><summary>Einrichtungsprotokoll</summary><pre id="setupLog" class="activity-log"></pre></details>
    <p id="setupWorkspace" class="setup-workspace"></p><button class="text-button" data-setup="workspace">Aufnahmen, Projekte und Modelle im Explorer öffnen</button>`;

  const runtimeSelect=document.getElementById('setupRuntime');
  const ollamaStatus=document.getElementById('setupOllama');
  const nativeSection=body.querySelector('[data-runtime-native]');
  const dockerSection=body.querySelector('[data-runtime-docker]');
  const thinSection=body.querySelector('[data-runtime-thin]');
  const dockerMode=document.getElementById('setupDockerMode');
  const asrModel=document.getElementById('setupAsrModel');
  const logDetails=body.querySelector('[data-setup-log]');
  const gpuPanel=$('gpuDiagnosticsPanel');
  const asrNames={tiny:'Tiny',base:'Base',small:'Small',medium:'Medium','large-v3':'Large v3'};

  function log(text){const box=$('setupLog');box.textContent=(box.textContent+String(text)+'\n').slice(-24000);box.scrollTop=box.scrollHeight;}
  let gpuTimer=null,gpuBusy=false;
  const gpuLabel=value=>value===null||value===undefined?'unbekannt':String(value);
  function showGpuDiagnostics(data){
    const devices=data.gpu?.devices||[];
    $('gpuHardware').textContent=devices.length?devices.map(device=>
      `${device.name} · ${gpuLabel(device.usedMb)} / ${gpuLabel(device.totalMb)} MB VRAM · ${gpuLabel(device.utilization)} % GPU-Auslastung · Treiber ${device.driver}`
    ).join('\n'):(data.gpu?.reason||'Keine NVIDIA-GPU erkannt.');
    const cuda=data.cuda||{};
    $('gpuCuda').textContent=cuda.status==='ok'
      ?`PyTorch ${cuda.torchVersion||'?'} · CUDA ${cuda.cudaVersion||'nicht verfügbar'} · PyTorch GPU: ${cuda.torchCuda?'ja':'nein'} · CTranslate2 GPUs: ${cuda.ct2Devices||0}${cuda.computeTypes?.length?' · '+cuda.computeTypes.join(', '):''}${cuda.error?' · '+cuda.error:''}${cuda.dllPaths?.length?' · DLL: '+cuda.dllPaths.join('; '):''}`
      :(cuda.reason||'CUDA nicht geprüft.');
    const whisper=data.whisperx||{};
    $('gpuWhisper').textContent=`Transkription: ${whisper.selected||'auto'} · Installierte Laufzeit: ${whisper.setupGpu?'GPU':'CPU'} · ${whisper.configured||'unbekannt'}`;
    const models=data.ollama?.models||[];
    $('gpuOllama').textContent=data.ollama?.status==='ok'
      ?models.length?`${models.length} KI-Modell(e) geladen.`:'Dienst erreichbar · aktuell kein Modell geladen. GPU-Zuordnung ist erst mit geladenem Modell messbar.'
      :(data.ollama?.reason||'Ollama nicht erreichbar.');
    $('gpuModels').textContent=models.map(model=>
      `${model.name} · ${model.placement} · ${gpuLabel(model.vramGb)} / ${gpuLabel(model.sizeGb)} GiB VRAM / Modellgröße`
    ).join('\n');
    $('gpuAdvice').textContent=!devices.length
      ?'NVIDIA-Treiber/Grafikkarte prüfen. Ollama kann je nach System auch andere GPUs verwenden.'
      :cuda.status==='ok'&&!cuda.ready
        ?'CUDA/CTranslate2 ist nicht nutzbar. Bei automatischer Auswahl wird auf CPU gewechselt. Die Windows-Laufzeit ggf. mit GPU-Einstellung reparieren.'
        :'Das Auftragsprotokoll zeigt Gerät, Präzision, Batchgröße und Fallback-Gründe. Ollama wählt seine GPU unabhängig von WhisperX; CPU/Hybrid kann auch durch zu wenig VRAM entstehen. Details: logs/ollama-native.log.';
    $('gpuUpdated').textContent='Aktualisiert: '+new Date(data.timestamp).toLocaleTimeString('de-DE');
  }
  async function refreshGpu(){
    if(gpuBusy||!gpuPanel.open||!$('runtimeDialog').open||typeof api.gpuDiagnostics!=='function')return;
    gpuBusy=true;
    $('gpuUpdated').textContent='GPU-Diagnose läuft …';
    try{showGpuDiagnostics(await api.gpuDiagnostics());}
    catch(error){$('gpuUpdated').textContent='Diagnose fehlgeschlagen: '+String(error.message||error);}
    finally{gpuBusy=false;}
  }
  function stopGpuPolling(){if(gpuTimer!==null){clearInterval(gpuTimer);gpuTimer=null;}}
  function gpuPolling(){
    stopGpuPolling();
    if(gpuPanel.open&&$('runtimeDialog').open){refreshGpu();gpuTimer=setInterval(refreshGpu,5000);}
  }
  gpuPanel.addEventListener('toggle',gpuPolling);
  $('gpuRefresh').addEventListener('click',refreshGpu);
  $('gpuBenchmark').addEventListener('click',async()=>{
    $('gpuBenchmark').disabled=true;
    $('gpuBenchmarkResult').textContent='Test wird vorbereitet …';
    try{await api.command('benchmark_asr',{});}
    catch(error){$('gpuBenchmarkResult').textContent=String(error.message||error);}
    finally{$('gpuBenchmark').disabled=!!(serviceState.busy||!serviceState.project);}
  });
  $('runtimeDialog').addEventListener('close',stopGpuPolling);
  async function show(){if(window.StudioActions&&(await window.StudioActions.flushEditor())===false)return;const dialog=$('runtimeDialog');if(!dialog.open)dialog.showModal();refresh();}
  function currentWhisperInfo(){return (serviceState.whisper_models||{})[asrModel.value]||{};}
  function updateWhisperUi(){
    const saved=serviceState.settings&&serviceState.settings.asr_model;
    if(saved&&!quickPhase&&[...(asrModel.options||[])].some(option=>option.value===saved))asrModel.value=saved;
    const info=currentWhisperInfo(),name=asrNames[asrModel.value]||asrModel.value;
    if(lastStatus.mode==='thin'){$('setupAsrState').textContent='Whisper '+name+' · Servermodell bei Auftrag prüfen (keine lokale Installation).';}
    else if(info.installed){$('setupAsrState').textContent=`Whisper ${name} · installiert${info.size_mb?` · model.bin ${info.size_mb} MB`:''} · für Transkriptionen ausgewählt`;}
    else if(info.cached){$('setupAsrState').textContent=`Whisper ${name} · unvollständiger lokaler Cache vorhanden · entfernen und neu installieren empfohlen`;}
    else{$('setupAsrState').textContent=`Whisper ${name} · nicht lokal installiert${saved===asrModel.value?' · ausgewählt':''}`;}
    updateDisabled();
  }
  function maybeOfferModelSetup(){
    if(initialModelCheck||lastStatus.mode==='thin'||!lastStatus.ready||!serviceState.whisper_models)return;
    initialModelCheck=true;
    if(!serviceState.project&&!stateBusy&&!currentWhisperInfo().installed&&!$('runtimeDialog').open)show();
  }
  function updateQuick(){
    const ready=!!lastStatus.ready,installed=!!currentWhisperInfo().installed;
    const downloading=!!serviceState.busy&&serviceState.operation==='Whisper-Modell herunterladen';
    const native=lastStatus.mode!=='docker';
    const thin=lastStatus.mode==='thin';
    $('setupQuickDescription').textContent=thin?'Die schlanke Projektlaufzeit installiert keine KI-Modelle. Aufnahme, Projekte und Audioeditor bleiben lokal; Remote-ASR wird ausdrücklich über ein Serverprofil gestartet.':'Wir installieren die lokale Transkriptionsumgebung, erkennen die passende Hardware und laden dein Sprachmodell. Keine Docker- oder WSL-Einrichtung nötig. Internet und mehrere GB freier Speicher werden benötigt; deine Aufnahmen bleiben lokal.';
    if(thin){
      $('setupQuickTitle').textContent=ready?'Projektlaufzeit bereit':'Projektlaufzeit einrichten';
      $('setupStepEngine').textContent=(ready?'✓':'1 ·')+' Lokaler Projektkern';
      $('setupStepModel').textContent='2 · Serverprofil separat konfigurieren';
      $('setupStepReady').textContent='3 · Servertranskription ausdrücklich starten';
      $('setupQuickStatus').textContent=taskError||(ready?'Projektkern bereit. Zentralen KI-Server konfigurieren.':'Nur die lokalen Audio-Abhängigkeiten installieren.');
      $('setupQuickStart').textContent='Schlanke Projektlaufzeit einrichten';
      $('setupQuickStart').hidden=ready;
      $('setupQuickStart').disabled=working||stateBusy;
      $('setupReadyClose').hidden=!ready||working;
      $('setupCancelDownload').hidden=true;
      return;
    }
    const complete=ready&&installed&&!working&&!downloading&&!taskError;
    $('setupQuickTitle').textContent=complete?'WinWhisper ist startklar':'WinWhisper startklar machen';
    $('setupStepEngine').textContent=(ready?'✓':'1 ·')+' Transkriptionsumgebung '+(ready?'bereit':quickPhase==='engine'?'wird eingerichtet …':'einrichten');
    $('setupStepModel').textContent=(installed?'✓':'2 ·')+' Sprachmodell '+(installed?'bereit':downloading||quickPhase==='model'?'wird geladen …':'installieren');
    $('setupStepReady').textContent=(complete?'✓':'3 ·')+' Aufnahme und Transkription '+(complete?'bereit':'');
    $('setupQuickStatus').textContent=taskError||(complete?'Alles eingerichtet. Du kannst direkt mit einer Aufnahme oder Audiodatei beginnen.':downloading?(serviceState.status||'Sprachmodell wird heruntergeladen …'):quickPhase==='engine'?'Die lokale Umgebung wird eingerichtet. Das kann bei langsamer Verbindung länger dauern.':quickPhase==='model'?'Sprachmodell wird geprüft …':ready?'Die Laufzeit ist bereit. Installiere jetzt das ausgewählte Sprachmodell.':native?'Mit einem Klick beginnen. Bereits installierte Komponenten werden wiederverwendet.':'Docker zuerst in den erweiterten Einstellungen vorbereiten.');
    $('setupQuickStart').textContent=ready?'Sprachmodell installieren / prüfen':'Automatisch einrichten';
    $('setupQuickStart').hidden=complete;
    $('setupQuickStart').disabled=working||stateBusy||(!native&&!ready);
    $('setupReadyClose').hidden=!complete;
    $('setupCancelDownload').hidden=!downloading;
    $('setupCancelDownload').disabled=working;
  }
  function updateDisabled(){
    const ready=!!lastStatus.ready,hasOllama=lastStatus.mode==='docker'||!!lastStatus.ollama,info=currentWhisperInfo();
    $('setupAsr').disabled=working||stateBusy||!ready||lastStatus.mode==='thin';
    $('setupAsrRemove').disabled=working||stateBusy||!ready||!info.cached||lastStatus.mode==='thin';
    asrModel.disabled=working||stateBusy;
    $('setupGemma').disabled=working||stateBusy||!ready||!hasOllama;
    $('setupQwen').disabled=working||stateBusy||!ready||!hasOllama;
    updateQuick();
  }
  function display(status){
    lastStatus=status||{};
    const mode=status.mode||'native';runtimeSelect.value=mode;
    nativeSection.hidden=mode!=='native';dockerSection.hidden=mode!=='docker';if(thinSection)thinSection.hidden=mode!=='thin';
    if(mode==='thin'||mode==='docker'&&!status.ready)$('setupAdvanced').open=true;
    $('setupSummary').textContent=activeWhisperStatus||(status.ready?`${status.runtimeLabel||'Lokale Umgebung'} bereit.`:(status.error||'Lokale Umgebung muss noch eingerichtet werden.'));
    $('setupDocker').textContent=mode==='thin'?'Laufzeit · Projektkern':mode==='native'?'Laufzeit · Windows nativ':(status.docker?(status.linux?'Docker · Linux bereit':'Docker · Linux-Container fehlen'):'Docker · nicht bereit');
    $('setupEngine').textContent=mode==='thin'?(status.ready?'Projektkern · installiert':'Projektkern · fehlt'):(status.engine||status.image)?'WhisperX · installiert':'WhisperX · noch nicht installiert';
    $('setupDevice').textContent=status.gpu?'Verarbeitung · NVIDIA-GPU':'Verarbeitung · CPU / noch ungeprüft';
    ollamaStatus.textContent=mode==='thin'?'KI · zentraler Server':mode==='docker'?(status.ollama?'Ollama · im Container':'Ollama · noch nicht bereit'):(status.ollama?'Ollama · installiert':'Ollama · optional, nicht installiert');
    $('setupWorkspace').textContent=status.workspace||'';
    updateWhisperUi();
    maybeOfferModelSetup();
  }
  async function refresh(){try{display(await api.setup('status'));}catch(e){log(e.message);}}
  async function task(button,work){
    if(working)return;working=true;taskError='';
    const buttons=[...$('runtimeDialog').querySelectorAll('[data-setup]')];buttons.forEach(b=>b.disabled=true);runtimeSelect.disabled=true;asrModel.disabled=true;
    const before=button?.textContent;if(button)button.textContent='Bitte warten …';
    try{await work();}catch(e){taskError=String(e.message||e);log('Fehler: '+taskError);logDetails.open=true;}
    finally{quickPhase='';working=false;buttons.forEach(b=>b.disabled=false);runtimeSelect.disabled=false;if(button)button.textContent=before;await refresh();updateWhisperUi();if(taskError)$('setupSummary').textContent=taskError;}
  }
  runtimeSelect.addEventListener('change',()=>{
    const selected=runtimeSelect.value;
    task(null,async()=>{display(await api.setup('select',{mode:selected}));log(selected==='thin'?'Schlanke Projektlaufzeit ausgewählt. KI-Inferenz erfolgt nur nach explizitem Serverauftrag.':selected==='native'?'Windows nativ ausgewählt. Docker und WSL werden hierfür nicht benötigt.':'Docker / WSL 2 als Kompatibilitätsmodus ausgewählt.');});
  });
  asrModel.addEventListener('change',()=>{
    const model=asrModel.value;
    if(!lastStatus.ready){serviceState.settings={...(serviceState.settings||{}),asr_model:model};updateWhisperUi();return;}
    task(null,async()=>{
      await api.setup('start');
      await api.command('settings',{asr_model:model});
      serviceState.settings={...(serviceState.settings||{}),asr_model:model};
      log(`Whisper ${asrNames[model]||model} als aktives Transkriptionsmodell ausgewählt.`);
      updateWhisperUi();
    });
  });
  document.addEventListener('click',event=>{
    const open=event.target.closest('[data-open-setup]');if(open){show();return;}
    const button=event.target.closest('[data-setup]');if(!button)return;
    const action=button.dataset.setup;
    task(button,async()=>{
      if(action==='refresh')return refresh();
      if(action==='quick'){
        if(lastStatus.mode==='thin'){
          if(!lastStatus.ready)await api.setup('prepare',{device:'cpu'});else await api.setup('start');
          display(await api.setup('status'));return;
        }
        const model=asrModel.value||'small';
        logDetails.open=true;quickPhase='engine';updateQuick();
        if(!lastStatus.ready){
          if(runtimeSelect.value==='docker')throw new Error('Bitte Docker zuerst unter Erweiterte Einrichtung vorbereiten.');
          log('Schritt 1/2: Windows-Laufzeit automatisch einrichten.');
          await api.setup('system',{action:'whisperx',device:'auto'});
        }else await api.setup('start');
        display(await api.setup('status'));
        if(!lastStatus.ready)throw new Error(lastStatus.error||'Die Transkriptionsumgebung ist noch nicht bereit.');
        quickPhase='model';asrModel.value=model;updateQuick();
        await api.command('settings',{asr_model:model});
        serviceState.settings={...(serviceState.settings||{}),asr_model:model};
        if(!currentWhisperInfo().installed){
          log('Schritt 2/2: Whisper '+(asrNames[model]||model)+' herunterladen und prüfen.');
          await api.command('warmup_asr',{model});
        }
      }else if(action==='prepare'){
        const mode=runtimeSelect.value,device=mode==='docker'?dockerMode.value:$('setupMode').value;
        if(mode==='thin'){
          logDetails.open=true;
          await api.setup('prepare',{device:'cpu'});
        }else if(mode==='native'){
          logDetails.open=true;
          log('WhisperX-Setup wird in der externen Setup-Routine gestartet. Bitte den installierten Python-/WhisperX-Ordner nicht parallel im App-Dialog ändern.');
          await api.setup('system',{action:'whisperx',device});
          log('WhisperX-Setup abgeschlossen. Die Umgebung wird geprüft und anschließend gestartet.');
        } else {
          log('Baue die Docker-Engine und prüfe die gewünschte CPU-/NVIDIA-Laufzeit. Docker Desktop muss dafür bereits gestartet sein.');
          await api.setup('prepare',{device});
          log('Docker-Laufzeit eingerichtet und gestartet.');
        }
        display(await api.setup('status'));
      }else if(action==='start'){display(await api.setup('start'));log('Lokaler Hintergrunddienst gestartet.');}
      else if(action==='restart'){if((await window.StudioActions.flushEditor())===false)return;display(await api.setup('restart'));log('Lokale Umgebung neu gestartet und Projekt wiederhergestellt.');}
      else if(action==='workspace')await api.setup('workspace');
      else if(['wsl','docker','start-docker','ollama'].includes(action)){
        log(action==='ollama'?'Ollama wird als optionale Windows-Anwendung für den aktuellen Benutzer eingerichtet.':'Windows-Einrichtung startet. Eventuelle Windows-/Installer-Dialoge bestätigen.');
        await api.setup('system',{action});
        if(action==='ollama')log('Ollama eingerichtet. Der lokale Hintergrunddienst wurde bei Bedarf neu gestartet.');
      }else if(action==='gemma'||action==='qwen'){
        await api.command('model_pull',{model:action==='gemma'?'gemma4:e2b':'qwen3:14b-q4_K_M'});
        log('Download gestartet. Fortschritt unter Aktivitätsprotokoll; „Abbrechen“ stoppt den Auftrag.');
      }else if(action==='asr'){
        const model=asrModel.value;
        logDetails.open=true;
        log(`Whisper-${model}-Download wird gestartet. Der Cache wird zuerst geprüft; danach folgen Download und lokale Verifikation.`);
        await api.command('settings',{asr_model:model});
        serviceState.settings={...(serviceState.settings||{}),asr_model:model};
        log(`Whisper-${model} ist als Transkriptionsmodell ausgewählt.`);
        await api.command('warmup_asr',{model});
        log(`Whisper-${model} läuft im Hintergrund. Alle Fortschritts- und Fehlermeldungen erscheinen hier.`);
      }else if(action==='asr-remove'){
        const model=asrModel.value,name=asrNames[model]||model;
        if(!window.confirm(`Whisper ${name} wirklich vom lokalen Rechner entfernen? Das Modell kann später erneut installiert werden.`))return;
        logDetails.open=true;
        log(`Whisper-${model} wird aus dem lokalen Modell-Cache entfernt.`);
        await api.command('remove_asr',{model});
      }
    });
  });
  $('setupReadyClose').addEventListener('click',()=>{if(!working)$('runtimeDialog').close();});
  $('setupCancelDownload').addEventListener('click',async()=>{
    if(working)return;
    try{await api.command('cancel');}catch(e){taskError=String(e.message||e);log(taskError);updateQuick();}
  });
  $('setupClose').addEventListener('click',()=>{if(!working)$('runtimeDialog').close();});
  $('runtimeDialog').addEventListener('cancel',event=>{if(working)event.preventDefault();});
  api.onEvent(event=>{
    if(event.type==='setup_log')log(event.data);
    else if(event.type==='setup_status'){display(event.data);if(!event.data.ready)show();}
    else if(event.type==='log'&&$('runtimeDialog').open)log(event.data);
    else if(event.type==='error'&&$('runtimeDialog').open){taskError=String(event.data);log('Fehler: '+event.data);$('setupSummary').textContent='Fehler: '+event.data;logDetails.open=true;updateQuick();}
    else if(event.type==='state'){
      serviceState=event.data||{};
      stateBusy=!!(serviceState.busy||serviceState.recording);
      $('gpuBenchmark').disabled=!!(serviceState.busy||serviceState.recording||!serviceState.project||lastStatus.mode==='thin');
      if(serviceState.benchmark_result)$('gpuBenchmarkResult').textContent=serviceState.benchmark_result;
      else if(serviceState.busy&&serviceState.operation==='Lokaler Whisper-Leistungstest')$('gpuBenchmarkResult').textContent=serviceState.status||'Whisper arbeitet …';
      updateWhisperUi();
      maybeOfferModelSetup();
      if(serviceState.busy&&['Whisper-Modell herunterladen','Whisper-Modell entfernen'].includes(serviceState.operation)){
        activeWhisperStatus=serviceState.status||(serviceState.operation==='Whisper-Modell entfernen'?'Whisper-Modell wird entfernt …':'Whisper-Modell wird heruntergeladen …');
        $('setupSummary').textContent=activeWhisperStatus;
        logDetails.open=true;
      }else if(!serviceState.busy){
        activeWhisperStatus='';
        if(serviceState.status?.startsWith('Fehler:'))taskError=serviceState.status;
        if(serviceState.status&&(/Whisper .*lokal bereit/.test(serviceState.status)||/Whisper .*lokal entfernt/.test(serviceState.status)||/Whisper .*nicht lokal installiert/.test(serviceState.status)||serviceState.status.startsWith('Fehler:'))){
          $('setupSummary').textContent=serviceState.status;
          if(serviceState.status.startsWith('Fehler:'))logDetails.open=true;
        }
      }
      updateDisabled();
    }
  });
  api.setup('status').then(status=>{display(status);if(!status.ready)show();}).catch(error=>log(error.message));
})();
