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
  if(u.username||u.password||u.search||u.hash||u.pathname!=='/'||
    (u.protocol!=='https:'&&!(u.protocol==='http:'&&loopback)))
    throw Error('HTTPS-Serveradresse ohne Pfad, Zugangsdaten oder Parameter erforderlich. HTTP ist nur auf Loopback erlaubt.');
  return u.origin;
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
async function jsonRequest(fetcher,url,token,route){
  // Fixed discovery routes only. Never follow redirects with credentials.
  if(!['/v1/me','/v1/capabilities','/v1/models'].includes(route))throw Error('Unbekannte Serverabfrage.');
  const abort=new AbortController(),timer=setTimeout(()=>abort.abort(),12000);
  try{
    let response;
    try{response=await fetcher(url+route,{method:'GET',headers:{Authorization:'Bearer '+token,Accept:'application/json'},redirect:'error',cache:'no-store',credentials:'omit',signal:abort.signal});}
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
    asr:cap.features?.asr===true,llm:cap.features?.llm===true,diarization:cap.features?.diarization===true,
    live:cap.features?.live===true,models:list,scopes,missingScopes:SCOPES.filter(s=>!scopes.includes(s))};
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
    if(!secureAvailable(this.storage))throw Error('Sichere Windows-Zugangsdatenablage nicht verfügbar.');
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
  async test(data={}){
    let url,token;
    if(data.id){
      const p=this.find(data.id);
      url=endpoint(data.url||p.url);
      if(!data.token&&url!==p.url)throw Error('Bei geänderter Adresse bitte Token erneut eingeben.');
      token=data.token?tokenValue(data.token):this.decrypt(p);
    }else{url=endpoint(data.url);token=tokenValue(data.token);}
    return discover(this.fetcher,url,token);
  }
}
module.exports={RemoteProfiles,endpoint,discover,secureAvailable};
