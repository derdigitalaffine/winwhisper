"use strict";
// Main-process only. Never return credentials to the renderer or include them in errors.
const fs=require('node:fs');
const path=require('node:path');
const {randomUUID}=require('node:crypto');

const TOKEN=/^[A-Za-z0-9_-]{1,256}$/;
const ID=/^[a-f0-9]{8}-[a-f0-9]{4}-[a-f0-9]{4}-[a-f0-9]{4}-[a-f0-9]{12}$/;
const MAX_RESPONSE=1024*1024;
const MAX_PROFILES=16;
const SCOPES=['models:read','jobs:submit','jobs:read','jobs:cancel','jobs:delete'];

function endpoint(value){
  if(typeof value!=='string'||value.length>512)throw Error('Ungültige Serveradresse.');
  let u;try{u=new URL(value.trim());}catch{throw Error('Ungültige Serveradresse.');}
  const loopback=['127.0.0.1','[::1]','localhost'].includes(u.hostname);
  const path=u.pathname.replace(/\/$/,'');
  if(u.username||u.password||u.search||u.hash||!['','/winwhisper'].includes(path)||
    (u.protocol!=='https:'&&!(u.protocol==='http:'&&loopback)))
    throw Error('HTTPS-Serveradresse ohne Zugangsdaten oder Parameter erforderlich; optional ist nur der Pfad /winwhisper. HTTP ist nur auf Loopback erlaubt.');
  return u.origin+path;
}
function label(value){
  if(typeof value!=='string'||!value.trim()||value.trim().length>80||/[\x00-\x1f\x7f]/.test(value))throw Error('Bitte einen gültigen Profilnamen angeben.');
  return value.trim();
}
function tokenValue(value){
  if(typeof value!=='string'||!TOKEN.test(value))throw Error('Ungültiges Zugriffstoken.');
  return value;
}
function secureAvailable(storage){
  return !!storage?.isEncryptionAvailable?.()&&storage.getSelectedStorageBackend?.()!=='basic_text';
}
function readProfiles(file){
  if(!fs.existsSync(file))return [];
  const stat=fs.lstatSync(file);
  if(!stat.isFile()||stat.size>256*1024)throw Error('Serverprofile können nicht gelesen werden.');
  let doc;try{doc=JSON.parse(fs.readFileSync(file,'utf8'));}catch{throw Error('Serverprofile sind beschädigt.');}
  if(doc?.version!==1||!Array.isArray(doc.profiles)||doc.profiles.length>MAX_PROFILES)throw Error('Unbekanntes Serverprofilformat.');
  const ids=new Set();
  for(const p of doc.profiles){
    if(!p||!ID.test(p.id)||ids.has(p.id)||typeof p.encryptedToken!=='string'||p.encryptedToken.length>8192||
      !/^[A-Za-z0-9+/]+={0,2}$/.test(p.encryptedToken)||endpoint(p.url)!==p.url||label(p.name)!==p.name)
      throw Error('Serverprofile sind beschädigt.');
    ids.add(p.id);
  }
  return doc.profiles;
}
function publicProfile(p){return {id:p.id,name:p.name,url:p.url,hasToken:true};}
function persist(file,profiles){
  fs.mkdirSync(path.dirname(file),{recursive:true,mode:0o700});
  const tmp=file+'.'+randomUUID()+'.tmp';
  try{
    fs.writeFileSync(tmp,JSON.stringify({version:1,profiles}),{flag:'wx',mode:0o600});
    fs.renameSync(tmp,file);
  }finally{try{fs.unlinkSync(tmp);}catch(e){if(e.code!=='ENOENT')throw e;}}
}
const JOB_ID=/^[a-f0-9]{32}$/;
const MODEL=/^[A-Za-z0-9][A-Za-z0-9_.:/-]{0,127}$/;
function jobPath(id,suffix=''){
  if(!JOB_ID.test(id||''))throw Error('Ungültige Auftrags-ID.');
  return '/v1/jobs/'+id+suffix;
}
async function jsonRequest(fetcher,url,token,route,{method='GET',body,key}={}){
  // Never follow redirects or allow arbitrary routes with credentials.
  const allowed=(method==='GET'&&(['/v1/me','/v1/capabilities','/v1/models'].includes(route)||/^\/v1\/jobs\/[a-f0-9]{32}(?:\/result)?$/.test(route)))||
    (method==='POST'&&(route==='/v1/jobs'||/^\/v1\/jobs\/[a-f0-9]{32}\/cancel$/.test(route)))||
    (method==='DELETE'&&/^\/v1\/jobs\/[a-f0-9]{32}$/.test(route));
  if(!allowed)throw Error('Unbekannte Serverabfrage.');
  const abort=new AbortController(),timer=setTimeout(()=>abort.abort(),12000);
  try{
    let response;
    try{response=await fetcher(url+route,{method,headers:{Authorization:'Bearer '+token,Accept:'application/json',...(body===undefined?{}:{'Content-Type':'application/json'}),...(key?{'Idempotency-Key':key}:{})},...(body===undefined?{}:{body:JSON.stringify(body)}),redirect:'error',cache:'no-store',credentials:'omit',signal:abort.signal});}
    catch{throw Error('Server nicht erreichbar oder TLS-Zertifikat nicht vertrauenswürdig. Adresse, Netzwerk und Zertifikat prüfen.');}
    if(response.status===401)throw Error('Zugriffstoken ungültig, abgelaufen oder widerrufen.');
    if(response.status===403)throw Error('Zugriffstoken hat nicht die nötigen Berechtigungen.');
    if(!response.ok)throw Error('Serverabfrage fehlgeschlagen (HTTP '+response.status+').');
    const reader=response.body?.getReader();
    if(!reader)throw Error('Server lieferte keine Daten.');
    const chunks=[];let size=0;
    try{
      while(true){
        const {done,value}=await reader.read();
        if(done)break;
        size+=value.byteLength;
        if(size>MAX_RESPONSE){await reader.cancel();throw Error('Serverantwort zu groß.');}
        chunks.push(Buffer.from(value));
      }
    }finally{reader.releaseLock();}
    try{return JSON.parse(Buffer.concat(chunks).toString('utf8'));}catch{throw Error('Serverantwort ist kein gültiges JSON.');}
  }finally{clearTimeout(timer);abort.abort();}
}
async function discover(fetcher,url,token){
  const [me,cap,models]=await Promise.all(['/v1/me','/v1/capabilities','/v1/models'].map(route=>jsonRequest(fetcher,url,token,route)));
  if(!me||typeof me.owner!=='string'||!Array.isArray(me.scopes)||!cap||typeof cap.api_version!=='string'||
    !/^1\.\d+$/.test(cap.api_version)||!models||!Array.isArray(models.models))
    throw Error('Der Server verwendet eine nicht unterstützte oder ungültige API.');
  const list=models.models.filter(m=>m&&['asr','llm'].includes(m.type)&&typeof m.id==='string'&&/^[A-Za-z0-9][A-Za-z0-9_.:/-]{0,127}$/.test(m.id)).slice(0,128)
    .map(m=>({id:m.id,type:m.type}));
  const scopes=SCOPES.filter(s=>me.scopes.includes(s));
  return {apiVersion:cap.api_version,ready:cap.inference_ready===true,profile:cap.configured_profile==='nvidia'?'nvidia':'cpu',
    asr:cap.features?.asr===true,llm:cap.features?.llm===true,reports:cap.features?.reports===true,diarization:cap.features?.diarization===true,
    live:cap.features?.live===true,models:list,scopes,missingScopes:SCOPES.filter(s=>!scopes.includes(s))};
}
class RemoteJobs{
  constructor(fetcher,url,token){this.fetcher=fetcher;this.url=endpoint(url);this.token=tokenValue(token);}
  request(route,options){return jsonRequest(this.fetcher,this.url,this.token,route,options);}
  submitLLM(model,text,key=randomUUID()){
    if(typeof model!=='string'||!MODEL.test(model)||typeof text!=='string'||!text.trim()||[...text].length>24000||typeof key!=='string'||! /^[A-Za-z0-9_-]{16,128}$/.test(key))
      throw Error('Ungültiger LLM-Auftrag.');
    return this.request('/v1/jobs',{method:'POST',body:{type:'llm',model,text},key});
  }
  status(id){return this.request(jobPath(id));}
  result(id){return this.request(jobPath(id,'/result'));}
  cancel(id){return this.request(jobPath(id,'/cancel'),{method:'POST'});}
  remove(id){return this.request(jobPath(id),{method:'DELETE'});}
}
class RemoteLive{
  constructor(fetcher,url,token){this.fetcher=fetcher;this.url=endpoint(url);this.token=tokenValue(token);}
  async request(route,{method='GET',body,sequence}={}){
    if(!/^\/v1\/live(?:\/[a-f0-9]{32}(?:\/(?:audio|stop))?)?(?:\?after=[0-9]{1,10})?$/.test(route) ||
      !['GET','POST','DELETE'].includes(method)) throw Error('Ungültige Live-ASR-Anfrage.');
    const raw=Buffer.isBuffer(body)||body instanceof Uint8Array;
    const headers={Authorization:'Bearer '+this.token,Accept:'application/json',...(raw?{'Content-Type':'audio/ogg; codecs=opus'}:body===undefined?{}:{'Content-Type':'application/json'}),...(sequence===undefined?{}:{'X-WW-Sequence':String(sequence)})};
    const controller=new AbortController(),timer=setTimeout(()=>controller.abort(),30000);
    try{
      let response;
      try{response=await this.fetcher(this.url+route,{method,headers,...(body===undefined?{}:{body:raw?Buffer.from(body):JSON.stringify(body)}),redirect:'error',cache:'no-store',credentials:'omit',signal:controller.signal});}
      catch{throw Error('Live-Verbindung zum Server unterbrochen.');}
      if(response.status===401)throw Error('Servertoken ungültig oder abgelaufen.');
      if(response.status===403)throw Error('Servertoken hat keine Live-ASR-Berechtigung.');
      if(!response.ok)throw Error(response.status===409?'Server-ASR ist belegt oder die Live-Aufnahme wurde geschlossen.':'Live-ASR-Anfrage fehlgeschlagen (HTTP '+response.status+').');
      try{return await response.json();}catch{throw Error('Ungültige Antwort vom Live-ASR-Server.');}
    }finally{clearTimeout(timer);controller.abort();}
  }
  start(model,language){return this.request('/v1/live',{method:'POST',body:{model,language}});}
  append(id,sequence,pcm){return this.request('/v1/live/'+id+'/audio',{method:'POST',sequence,body:pcm});}
  poll(id,after){return this.request('/v1/live/'+id+'?after='+after);}
  stop(id){return this.request('/v1/live/'+id+'/stop',{method:'POST'});}
  delete(id){return this.request('/v1/live/'+id,{method:'DELETE'});}
}
async function smokeLLM(fetcher,url,token,model,{pause=ms=>new Promise(r=>setTimeout(r,ms)),clock=Date.now,timeout=240000}={}){
  const discovered=await discover(fetcher,url,token);
  if(discovered.missingScopes.length)throw Error('Für den Auftragstest sind alle fünf Berechtigungen erforderlich.');
  const available=discovered.models.filter(m=>m.type==='llm');
  if(!discovered.llm||!available.length)throw Error('Kein freigegebenes LLM auf dem Server verfügbar.');
  model=model||available[0].id;
  if(!available.some(m=>m.id===model))throw Error('Das Testmodell ist nicht verfügbar.');
  const jobs=new RemoteJobs(fetcher,url,token);
  const created=await jobs.submitLLM(model,'Dies ist ein synthetischer WinWhisper-Verbindungstest. Antworte mit einem kurzen Begrüßungssatz.');
  const id=created?.id;
  jobPath(id);
  const deadline=clock()+timeout;
  let terminal=false;
  try{
    while(clock()<deadline){
      const job=await jobs.status(id);
      if(job.state==='succeeded'){
        terminal=true;
        const result=await jobs.result(id);
        if(result.type!=='llm'||result.model!==model||typeof result.text!=='string'||!result.text.trim())throw Error('Ungültiges LLM-Testergebnis.');
        return {model,success:true};
      }
      if(['failed','cancelled'].includes(job.state)){
        terminal=true;
        throw Error('Der Server konnte den synthetischen Auftrag nicht abschließen.');
      }
      if(!['queued','running','cancelling'].includes(job.state))throw Error('Unbekannter Auftragsstatus.');
      await pause(1500);
    }
    throw Error('Zeitlimit des Auftragstests erreicht.');
  }finally{
    try{if(terminal)await jobs.remove(id);else await jobs.cancel(id);}
    catch{throw Error('Bereinigung des Testauftrags nicht bestätigt. Bitte Serverdiagnose prüfen. Auftrags-ID: '+id);}
  }
}
class RemoteProfiles{
  constructor({file,storage,fetcher}){this.file=file;this.storage=storage;this.fetcher=fetcher;}
  list(){return {profiles:readProfiles(this.file).map(publicProfile),secureStorage:secureAvailable(this.storage)};}
  find(id){
    if(!ID.test(id||''))throw Error('Ungültiges Serverprofil.');
    const p=readProfiles(this.file).find(p=>p.id===id);
    if(!p)throw Error('Serverprofil nicht gefunden.');
    return p;
  }
  decrypt(p){
    if(!secureAvailable(this.storage))throw Error('Sichere lokale Zugangsdatenablage nicht verfügbar.');
    try{return tokenValue(this.storage.decryptString(Buffer.from(p.encryptedToken,'base64')));}
    catch{throw Error('Zugriffstoken kann nicht entschlüsselt werden. Bitte neu hinterlegen.');}
  }
  save(data={}){
    if(!secureAvailable(this.storage))throw Error('Sichere Zugangsdatenablage nicht verfügbar. Es wird kein Klartexttoken gespeichert.');
    const name=label(data.name),url=endpoint(data.url),profiles=readProfiles(this.file);
    let p;
    if(data.id){
      p=this.find(data.id);
      if(!data.token&&url!==p.url)throw Error('Bei einer neuen Serveradresse muss das Token erneut eingegeben werden.');
    }else if(profiles.length>=MAX_PROFILES)throw Error('Maximal 16 Serverprofile möglich.');
    const encryptedToken=data.token?this.storage.encryptString(tokenValue(data.token)).toString('base64'):p?.encryptedToken;
    if(!encryptedToken)throw Error('Bitte ein Zugriffstoken angeben.');
    const updated={id:p?.id||randomUUID(),name,url,encryptedToken};
    persist(this.file,[...profiles.filter(item=>item.id!==updated.id),updated]);
    return publicProfile(updated);
  }
  remove(id){this.find(id);persist(this.file,readProfiles(this.file).filter(p=>p.id!==id));return true;}
  credentials(data={}){
    let url,token;
    if(data.id){
      const p=this.find(data.id);
      url=endpoint(data.url||p.url);
      if(!data.token&&url!==p.url)throw Error('Bei geänderter Adresse bitte Token erneut eingeben.');
      token=data.token?tokenValue(data.token):this.decrypt(p);
    }else{url=endpoint(data.url);token=tokenValue(data.token);}
    return {url,token};
  }
  async test(data={}){const {url,token}=this.credentials(data);return discover(this.fetcher,url,token);}
  async smoke(data={}){const {url,token}=this.credentials(data);return smokeLLM(this.fetcher,url,token,data.model);}
}
module.exports={RemoteProfiles,RemoteJobs,RemoteLive,endpoint,discover,secureAvailable,smokeLLM};
