"use strict";
const {test}=require('node:test'),assert=require('node:assert/strict');
const fs=require('node:fs'),path=require('node:path'),os=require('node:os');
const {RemoteProfiles,endpoint,discover}=require('../desktop/remote-server.cjs');
const TOKEN='test_token_123456789';
function fixture(t,available=true){
  const dir=fs.mkdtempSync(path.join(os.tmpdir(),'ww-remote-'));t.after(()=>fs.rmSync(dir,{recursive:true,force:true}));
  // Test double deliberately uses reversible bytes, not actual Windows DPAPI.
  const storage={isEncryptionAvailable:()=>available,encryptString:s=>Buffer.from(s).reverse(),decryptString:b=>Buffer.from(b).reverse().toString()};
  const file=path.join(dir,'profiles.json'),calls=[];
  const fetcher=async(url,opts)=>{
    calls.push({url,opts});
    const route=new URL(url).pathname;
    const value=route==='/v1/me'?{owner:'abc',scopes:['models:read']}:
      route==='/v1/capabilities'?{api_version:'1.0',inference_ready:true,configured_profile:'nvidia',features:{asr:true,llm:true}}:
      {models:[{id:'small',type:'asr'},{id:'gemma4:e2b',type:'llm'},{id:'<script>',type:'llm'}]};
    return new Response(JSON.stringify(value),{status:200});
  };
  return {profiles:new RemoteProfiles({file,storage,fetcher}),file,calls};
}
test('only HTTPS origins or explicit loopback HTTP; reject embedded credentials and redirects by design',()=>{
  assert.equal(endpoint('https://ki.example:8443/'),'https://ki.example:8443');
  assert.equal(endpoint('http://127.0.0.1:8765'),'http://127.0.0.1:8765');
  for(const url of ['http://192.168.1.1','https://user:pass@ki.example','https://ki.example/v1','https://ki.example/?q=x','https://ki.example/#a','file:///tmp/x','http://127.0.0.1.example'])assert.throws(()=>endpoint(url));
});
test('encrypted profile roundtrip, metadata only, safe address change and deletion',async t=>{
  const {profiles,file,calls}=fixture(t);
  const p=profiles.save({name:'Office',url:'https://ki.example',token:TOKEN});
  assert(!fs.readFileSync(file,'utf8').includes(TOKEN));
  assert.deepEqual(profiles.list().profiles,[p]);
  assert(!JSON.stringify(p).includes('encryptedToken'));
  const r=await profiles.test({id:p.id});
  assert.equal(r.apiVersion,'1.0');assert.equal(r.models.length,2);
  assert(r.missingScopes.includes('jobs:submit'));
  assert(calls.every(c=>c.opts.headers.Authorization==='Bearer '+TOKEN&&c.opts.redirect==='error'));
  assert.throws(()=>profiles.save({id:p.id,name:'Office',url:'https://other.example'}),/erneut/);
  await assert.rejects(profiles.test({id:p.id,url:'https://other.example'}),/erneut/);
  assert.equal(calls.length,3);
  profiles.remove(p.id);assert.deepEqual(profiles.list().profiles,[]);
});
test('no plaintext storage fallback',t=>{
  const {profiles,file}=fixture(t,false);
  assert.throws(()=>profiles.save({name:'Office',url:'https://ki.example',token:TOKEN}),/Klartext/);
  assert(!fs.existsSync(file));assert.equal(profiles.list().secureStorage,false);
});
test('test rejects unauthorized server and incompatible API',async()=>{
  await assert.rejects(discover(async()=>new Response('{}',{status:401}),'https://ki.example',TOKEN),/ungültig/);
  await assert.rejects(discover(async()=>new Response('{}'),'https://ki.example',TOKEN),/API/);
});

test('synthetic inference uses same authenticated origin, polls and deletes result',async()=>{
  const {smokeLLM}=require('../desktop/remote-server.cjs');
  const calls=[],id='a'.repeat(32),scopes=['models:read','jobs:submit','jobs:read','jobs:cancel','jobs:delete'];
  let polls=0;
  const fetcher=async(url,o)=>{
    calls.push({url,o});const route=new URL(url).pathname;
    let data;
    if(route==='/v1/me')data={owner:'test',scopes};
    else if(route==='/v1/capabilities')data={api_version:'1.0',inference_ready:true,features:{llm:true}};
    else if(route==='/v1/models')data={models:[{id:'gemma4:e2b',type:'llm'}]};
    else if(route==='/v1/jobs'){assert.equal(JSON.parse(o.body).type,'llm');assert(o.headers['Idempotency-Key']);data={id};}
    else if(route.endsWith('/result'))data={type:'llm',model:'gemma4:e2b',text:'Hallo'};
    else if(o.method==='DELETE')data={deleted:true};
    else data={state:polls++?'succeeded':'queued'};
    return new Response(JSON.stringify(data));
  };
  assert.deepEqual(await smokeLLM(fetcher,'https://ki.example',TOKEN,undefined,{pause:async()=>{}}),{model:'gemma4:e2b',success:true});
  assert(calls.every(c=>new URL(c.url).origin==='https://ki.example'&&c.o.redirect==='error'));
  assert.equal(calls.at(-1).o.method,'DELETE');
});
test('job transport rejects path injection',()=>{
  const {RemoteJobs}=require('../desktop/remote-server.cjs');
  const j=new RemoteJobs(()=>{throw Error('must not fetch');},'https://ki.example',TOKEN);
  assert.throws(()=>j.status('../models'),/Auftrags-ID/);
});
