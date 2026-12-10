(function(){
  'use strict';
  const api=window.studio,body=document.querySelector('#runtimeDialog .setup-body');
  if(!api?.remoteProfile||!body)return;
  const panel=document.createElement('details');
  panel.className='remote-setup';
  panel.innerHTML='<summary>Zentraler KI-Server · Verbindung einrichten (Vorschau)</summary>'+
    '<p>Serverprofile vorbereiten und Verbindung, Berechtigungen und Modelle prüfen. Eine geöffnete Aufnahme kann nach ausdrücklicher Freigabe serverseitig transkribiert werden. Für serverseitige ASR genügt die schlanke Windows-Projektlaufzeit; nur freigegebene Testdaten verwenden.</p>'+
    '<label class="input-group"><span>Gespeichertes Profil</span><select data-remote="profiles"></select></label>'+
    '<label class="input-group"><span>Profilname</span><input data-remote="name" maxlength="80" placeholder="z. B. Rathaus-KI"></label>'+
    '<label class="input-group"><span>Serveradresse</span><input data-remote="url" type="url" maxlength="512" placeholder="https://ki.intern:8443"></label>'+
    '<label class="input-group"><span>Zugriffstoken</span><input data-remote="token" type="password" maxlength="256" autocomplete="off" spellcheck="false" placeholder="Token vom Administrator"></label>'+
    '<p>HTTPS mit gültigem Zertifikat erforderlich; HTTP nur für lokale Tests. Gespeicherte Tokens werden nicht angezeigt. Eine Adressänderung erfordert ein neu eingegebenes Token.</p>'+
    '<div class="setup-actions"><button class="btn btn-teal" data-remote="test">Verbindung prüfen</button><button class="btn btn-white" data-remote="smoke">LLM-Testauftrag</button><button class="btn btn-white" data-remote="transcribe">Aktuelle Aufnahme auf Server transkribieren</button><button class="btn btn-white" data-remote="save">Profil speichern</button><button class="btn btn-white" data-remote="remove">Profil löschen</button></div>'+
    '<p data-remote="status" role="status" aria-live="polite"></p><div data-remote="result" class="remote-result"></div>';
  body.prepend(panel);
  const el=key=>panel.querySelector('[data-remote="'+key+'"]');
  let profiles=[],busy=false,secure=false;
  document.getElementById('runtimeDialog').addEventListener('close',()=>{el('token').value='';});
  const say=value=>{el('status').textContent=value;};
  function renderSelected(){
    const p=profiles.find(p=>p.id===el('profiles').value);
    el('name').value=p?.name||'';el('url').value=p?.url||'';el('token').value='';
    el('token').placeholder=p?'Gespeichertes Token beibehalten':'Token vom Administrator';
    el('result').textContent='';
    el('remove').disabled=busy||!p;el('transcribe').disabled=busy||!p;
  }
  async function refresh(selected=''){
    const data=await api.remoteProfile('list');
    profiles=data.profiles;secure=data.secureStorage;
    el('profiles').replaceChildren();
    for(const p of [{id:'',name:'Neues Serverprofil'},...profiles]){
      const option=document.createElement('option');option.value=p.id;option.textContent=p.name;el('profiles').append(option);
    }
    el('profiles').value=profiles.some(p=>p.id===selected)?selected:'';
    renderSelected();
    if(!secure)say('Sichere Zugangsdatenablage nicht verfügbar. Speichern deaktiviert; Verbindungstest mit neu eingegebenem Token bleibt möglich.');
    el('save').disabled=busy||!secure;
  }
  function values(){return {id:el('profiles').value||undefined,name:el('name').value,url:el('url').value,token:el('token').value};}
  function showResult(r){
    const lines=['API '+r.apiVersion+' · '+(r.ready?'Modelldienst bereit':'Noch keine Inferenz bereit'),
      'Serverprofil: '+(r.profile==='nvidia'?'NVIDIA':'CPU'),
      'Spracherkennung: '+(r.asr?'verfügbar':'nicht verfügbar')+' · LLM: '+(r.llm?'verfügbar':'nicht verfügbar'),
      'Strukturierte Auswertungen: '+(r.reports?'verfügbar':'nicht verfügbar'),
      'Sprechertrennung: '+(r.diarization?'ja':'nein')+' · Live: '+(r.live?'ja':'nein')];
    if(r.missingScopes.length)lines.push('Fehlende Rechte: '+r.missingScopes.join(', '));
    for(const type of ['asr','llm'])lines.push((type==='asr'?'Whisper-Modelle: ':'LLM-Modelle: ')+(r.models.filter(m=>m.type===type).map(m=>m.id).join(', ')||'keine'));
    el('result').textContent=lines.join('\n');
  }
  async function task(action){
    if(busy)return;busy=true;
    for(const k of ['profiles','name','url','token','test','smoke','transcribe','save','remove'])el(k).disabled=true;
    el('result').textContent='';say(action==='smoke'?'Synthetischer LLM-Auftrag läuft …':'Serverprofil wird geprüft …');
    try{
      const data=values();
      if(action==='test'){showResult(await api.remoteProfile('test',data));say('Verbindung erfolgreich geprüft.');}
      if(action==='smoke'){
        if(!window.confirm('Einen synthetischen Testtext an den angegebenen Server senden? Es werden keine Projekt- oder Aufnahmedaten übertragen.')){say('Test abgebrochen.');return;}
        const r=await api.remoteProfile('smoke',data);
        say('LLM-Testauftrag erfolgreich und bereinigt · '+r.model);
      }
      if(action==='transcribe'){
        if(!data.id)throw Error('Bitte ein gespeichertes Serverprofil auswählen.');
        if(window.StudioActions&&(await window.StudioActions.flushEditor())===false)return;
        if(await api.remoteProfile('transcribe',{id:data.id})){
          say('Servertranskription gestartet. Fortschritt im Arbeitsbereich.');
          document.getElementById('runtimeDialog').close();
        }else say('Übertragung abgebrochen.');
      }
      if(action==='save'){const p=await api.remoteProfile('save',data);await refresh(p.id);say('Profil sicher gespeichert.');}
      if(action==='remove'){
        if(!data.id||!window.confirm('Serverprofil und gespeichertes Token auf diesem Rechner löschen?')){say('Nicht gelöscht.');return;}
        await api.remoteProfile('remove',{id:data.id});await refresh();say('Profil entfernt. Server-Token bleibt bis zum Widerruf gültig.');
      }
    }catch(error){say(String(error.message||error));}
    finally{
      if(action==='save'||action==='remove')el('token').value='';
      busy=false;
      for(const k of ['profiles','name','url','token','test','smoke'])el(k).disabled=false;
      el('save').disabled=!secure;el('remove').disabled=!el('profiles').value;el('transcribe').disabled=!el('profiles').value;
    }
  }
  el('profiles').addEventListener('change',renderSelected);
  for(const k of ['test','smoke','transcribe','save','remove'])el(k).addEventListener('click',()=>task(k));
  refresh().catch(error=>{say(String(error.message||error));el('save').disabled=true;});
})();
