"use strict";
const {test}=require('node:test'),assert=require('node:assert/strict');
const fs=require('node:fs'),path=require('node:path');

test('setup exposes selectable Tiny and removable Whisper models',()=>{
  const source=fs.readFileSync(path.join(__dirname,'../desktop/setup.js'),'utf8');
  assert(source.includes('value="tiny"'));
  assert(source.includes('Tiny · kleinster Download, sehr schnell'));
  assert(source.includes('value="base"'));
  assert(source.includes('value="small"'));
  assert(source.includes('value="medium"'));
  assert(source.includes('value="large-v3"'));
  assert(source.includes('Ausgewähltes Whisper-Modell entfernen'));
  assert(source.includes("api.command('settings',{asr_model:model})"));
  assert(source.includes("api.command('warmup_asr',{model})"));
  assert(source.includes("api.command('remove_asr',{model})"));
  assert(source.includes('unvollständiger lokaler Cache'));
  assert(source.includes('Downloadfortschritt'));
});

test('guided setup keeps recommended one-click flow, optional advanced settings and download cancellation',()=>{
  const source=fs.readFileSync(path.join(__dirname,'../desktop/setup.js'),'utf8');
  assert(source.includes('id="setupQuickStart"'));
  assert(source.includes('id="setupAdvanced"'));
  assert(source.includes('id="setupCancelDownload"'));
  assert(source.includes("api.setup('system',{action:'whisperx',device:'auto'})"));
  assert(source.includes("if(!currentWhisperInfo().installed)"));
  assert(source.includes("await api.command('cancel')"));
  assert(source.includes("if(taskError)$('setupSummary').textContent=taskError"));
});

test('guided first launch survives failed runtime install and completes after model download',async()=>{
  const vm=require('node:vm'),source=fs.readFileSync(path.join(__dirname,'../desktop/setup.js'),'utf8');
  const nodes=new Map(),calls=[];let click,listener;
  let status={mode:'native',ready:false,workspace:'test'},model='small',fail=false;
  const get=id=>{
    if(!nodes.has(id))nodes.set(id,{textContent:'',innerHTML:'',value:id==='setupAsrModel'?'small':'',options:[{value:'small'},{value:'tiny'}],open:false,hidden:false,disabled:false,addEventListener(){},showModal(){this.open=true;},close(){this.open=false;},querySelectorAll(){return [];}});
    return nodes.get(id);
  };
  const emit=(extra={})=>listener({type:'state',data:{settings:{asr_model:model},whisper_models:{[model]:{installed:false}},...extra}});
  const api={
    onEvent:f=>listener=f,
    setup:async(action,data)=>{
      calls.push([action,data]);
      if(action==='system'){
        if(fail)throw Error('Download fehlgeschlagen');
        status={...status,ready:true,engine:true};emit();
      }
      return status;
    },
    command:async(action,data)=>{
      calls.push([action,data]);
      if(action==='settings'){model=data.asr_model;emit();}
      if(action==='warmup_asr')emit({busy:true,operation:'Whisper-Modell herunterladen',status:'Download läuft'});
      return true;
    }
  };
  const document={getElementById:get,querySelector:()=>({innerHTML:'',querySelector:get}),addEventListener:(name,f)=>{if(name==='click')click=f;}};
  vm.runInNewContext(source,{window:{studio:api,StudioActions:{flushEditor:async()=>true}},document});
  const settle=()=>new Promise(resolve=>setImmediate(resolve));
  await settle();
  assert(get('runtimeDialog').open);
  const button=get('setupQuickStart');button.dataset={setup:'quick'};
  const trigger=()=>click({target:{closest:s=>s==='[data-setup]'?button:null}});
  fail=true;trigger();await settle();
  assert(get('setupQuickStatus').textContent.includes('fehlgeschlagen'));
  fail=false;trigger();await settle();
  assert(calls.some(([a,d])=>a==='system'&&d.device==='auto'));
  assert(calls.some(([a])=>a==='warmup_asr'));
  assert(!get('setupCancelDownload').hidden);
  emit({whisper_models:{small:{installed:true}}});
  assert(!get('setupReadyClose').hidden);
  assert(get('setupQuickStart').hidden);
});
