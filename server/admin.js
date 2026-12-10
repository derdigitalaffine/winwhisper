"use strict";
const $=id=>document.getElementById(id);
let token="",generation=0,busy=false,refreshFlight=null;
const rights=["models:read","jobs:submit","jobs:read","jobs:cancel","jobs:delete"];
for(const scope of rights){const label=document.createElement("label"),input=document.createElement("input");input.type="checkbox";input.value=scope;input.checked=true;label.append(input,document.createTextNode(scope));$("scopes").append(label);}
function say(s){$("message").textContent=s;}
async function call(route,body){
  const res=await fetch(route,{method:body===undefined?"GET":"POST",headers:{Authorization:"Bearer "+token,...(body===undefined?{}:{"Content-Type":"application/json"})},body:body===undefined?undefined:JSON.stringify(body),cache:"no-store",redirect:"error",credentials:"omit",signal:AbortSignal.timeout(20000)});
  if(!res.ok)throw Error("Serveranfrage fehlgeschlagen (HTTP "+res.status+").");
  return res.json();
}
function cell(row,value){const td=document.createElement("td");td.textContent=String(value??"");row.append(td);return td;}
function button(text,action){const b=document.createElement("button");b.type="button";b.textContent=text;b.addEventListener("click",action);return b;}
function metric(label,value){const d=document.createElement("div");d.className="metric";d.append(document.createTextNode(label));const s=document.createElement("strong");s.textContent=value;d.append(s);$("metrics").append(d);}
const date=t=>new Date(t*1000).toLocaleString("de-DE");
function clearSecret(){$("secret").textContent="";$("newToken").hidden=true;}
function logout(){generation++;token="";$("token").value="";clearSecret();$("dashboard").hidden=true;$("login").hidden=false;for(const id of ["metrics","models","tokens","jobs","gpu","services","config"])$(id).replaceChildren();say("Abgemeldet.");}
async function mutate(route,data,success){
  if(busy||!token)return;
  busy=true;const g=generation;
  try{const r=await call(route,data);if(g!==generation)return;if(r.token){$("secret").textContent=r.token;$("newToken").hidden=false;}if(refreshFlight?.generation===generation)await refreshFlight.promise.catch(()=>{});await refresh();if(g===generation)say(success);}
  catch(e){if(g===generation)say(e.message);}
  finally{busy=false;}
}
function refresh(){
  if(refreshFlight?.generation===generation)return refreshFlight.promise;
  const g=generation;
  const promise=refreshData().finally(()=>{if(refreshFlight?.promise===promise)refreshFlight=null;});
  refreshFlight={generation:g,promise};
  return promise;
}
async function refreshData(){
  const g=generation;
  const [d,keys]=await Promise.all([call("/api/dashboard"),call("/api/tokens")]);
  if(g!==generation)return;
  const {config:c,queue:q,system:s,download}=d;
  $("metrics").replaceChildren();
  metric("Gateway",s.gateway?"Erreichbar":"Offline");metric("Profil",c.profile.toUpperCase());metric("Wartend",q.available?q.counts.queued||0:"—");metric("Aktiv",q.available?(q.counts.running||0)+(q.counts.cancelling||0):"—");metric("Fertig",q.available?q.counts.succeeded||0:"—");metric("Freier Speicher",s.disk?(s.disk.free/1024**3).toFixed(1)+" GiB":"—");
  $("models").replaceChildren();
  for(const [type,models] of [["llm",c.llm_models],["asr",c.asr?["tiny","base","small","medium","large-v3"]:[]]]){
    for(const model of models){
      const installed=s.models.some(m=>m.id===model&&m.type===type),row=document.createElement("div");row.className="model";
      const text=document.createElement("span");text.textContent=(type==="llm"?"LLM":"Whisper")+" · "+model+" · "+(installed?"verfügbar":s.gateway?"nicht verfügbar":"unbekannt");
      const b=button("Herunterladen",()=>{if(confirm("Modell "+model+" herunterladen?"))mutate("/api/download",{type,model},"Download gestartet.");});b.disabled=download.state==="running"||installed;
      row.append(text,b);$("models").append(row);
    }
  }
  $("download").textContent=download.state==="idle"?"Kein Download aktiv.":download.model+" · "+({running:"wird geladen",succeeded:"abgeschlossen",failed:"fehlgeschlagen (CLI prüfen)"}[download.state]||download.state);
  $("tokens").replaceChildren();
  for(const k of keys){
    const row=document.createElement("tr");cell(row,k.label);cell(row,k.revoked?"Widerrufen":k.expires_at<=Date.now()/1000?"Abgelaufen":"Aktiv");cell(row,date(k.expires_at));cell(row,k.scopes.join(", "));
    const td=cell(row,"");if(!k.revoked){td.append(button("Rotieren",()=>{if(confirm("Altes Token sofort ersetzen?"))mutate("/api/tokens",{action:"rotate",id:k.id,days:Number($("days").value)},"Token rotiert.");}),button("Widerrufen",()=>{if(confirm("Token wirklich widerrufen?"))mutate("/api/tokens",{action:"revoke",id:k.id},"Token widerrufen.");}));}
    $("tokens").append(row);
  }
  $("jobs").replaceChildren();for(const j of q.recent){const row=document.createElement("tr");for(const v of [j.id,j.kind,j.model,j.state,date(j.created)])cell(row,v);$("jobs").append(row);}
  $("gpu").replaceChildren();for(const gpu of s.gpu){const p=document.createElement("p");p.textContent=gpu.name+" · "+gpu.utilization+" % GPU · "+gpu.used_mib+" / "+gpu.total_mib+" MiB VRAM · "+gpu.temperature+" °C";$("gpu").append(p);}if(!s.gpu.length)$("gpu").textContent="Keine NVIDIA-Messwerte verfügbar.";
  $("services").textContent=s.services;
  $("config").textContent=JSON.stringify(c,null,2);
}
$("loginForm").addEventListener("submit",async e=>{e.preventDefault();generation++;token=$("token").value.trim();$("token").value="";const g=generation;try{await refresh();if(g!==generation)return;$("dashboard").hidden=false;$("login").hidden=true;say("Verbunden.");}catch(e){if(g===generation){logout();say(e.message);}}});
$("refresh").addEventListener("click",()=>refresh().catch(e=>say(e.message)));
setInterval(()=>{
  if(!token||busy||document.hidden||$("dashboard").hidden||!$("autoRefresh").checked)return;
  refresh().catch(e=>say("Aktualisierung fehlgeschlagen: "+e.message));
},15000);
window.addEventListener("pagehide",()=>{token="";clearSecret();});
$("logout").addEventListener("click",logout);
$("clearSecret").addEventListener("click",clearSecret);
$("issueForm").addEventListener("submit",e=>{e.preventDefault();clearSecret();mutate("/api/tokens",{action:"issue",label:$("label").value,days:Number($("days").value),scopes:[...$("scopes").querySelectorAll("input:checked")].map(x=>x.value)},"Token erstellt.");});
