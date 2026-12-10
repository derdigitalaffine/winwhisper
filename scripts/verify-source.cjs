"use strict";
const fs=require('node:fs'),path=require('node:path'),assert=require('node:assert/strict');
const {spawnSync}=require('node:child_process');
const root=path.resolve(__dirname,'..');
const required=['package.json','README.md','desktop/main.cjs','desktop/preload.cjs','desktop/runtime.cjs','desktop/gpu-diagnostics.cjs','desktop/backend.cjs','desktop/files.cjs','desktop/wav.cjs','desktop/index.html','desktop/app.js','desktop/setup.js','desktop/native-recorder.js','desktop/pcm-worklet.js','desktop/profiles.json','container/Dockerfile','container/container_entry.py','container/native_entry.py','container/whisperx_studio/gpu_runtime.py','container/requirements-windows-py312.txt','container/whisperx-cli','container/whisperx_cli.py','container/whisperx_studio/windows_service.py','scripts/Build-Windows.ps1','scripts/Initialize-System.ps1','build/installer.nsh','scripts/Test-WindowsUpgrade.ps1','build/icon.ico'];
for(const file of required)assert(fs.statSync(path.join(root,file)).isFile(),'Missing '+file);
for(const name of fs.readdirSync(path.join(root,'desktop')).filter(x=>/\.(cjs|js)$/.test(x))){
  const result=spawnSync(process.execPath,['--check',path.join(root,'desktop',name)],{encoding:'utf8'});
  assert.equal(result.status,0,result.stderr);
}
const p=JSON.parse(fs.readFileSync(path.join(root,'package.json'),'utf8'));
assert.equal(p.build.nsis.deleteAppDataOnUninstall,false);
assert.equal(p.build.appId,'de.local.winwhisper.studio','Keep upgrade identity stable');
const installer=fs.readFileSync(path.join(root,'build/installer.nsh'),'utf8');
assert(installer.includes('UNINSTALL_REGISTRY_KEY')&&installer.includes('VersionCompare')&&installer.includes('UNINSTALL_FILENAME'),'Installer must detect registered old versions');
assert(!/\bRMDir\b|\bDeleteRegKey\b/.test(installer),'Do not manually delete registry keys or application directories');
assert.equal(p.build.win.requestedExecutionLevel,'asInvoker');
assert.equal(p.build.extraResources[0].to,'engine');
const html=fs.readFileSync(path.join(root,'desktop/index.html'),'utf8');
const ids=[...html.matchAll(/\bid="([^"]+)"/g)].map(x=>x[1]);assert.equal(new Set(ids).size,ids.length,'Duplicate HTML IDs');
for(const file of ['app.js','setup.js']){
  const source=fs.readFileSync(path.join(root,'desktop',file),'utf8');
  const dynamicIds=file==='setup.js'?[...source.matchAll(/\bid="([^"]+)"/g)].map(x=>x[1]):[];
  for(const match of source.matchAll(/\$\((['"])([^'"]+)\1\)/g))assert(ids.includes(match[2])||dynamicIds.includes(match[2])||match[2]==='playhead',file+': missing #'+match[2]);
}
const setup=fs.readFileSync(path.join(root,'desktop/setup.js'),'utf8');
assert(setup.includes('Windows nativ · empfohlen'),'Native Windows must be the recommended setup path');
const runtime=fs.readFileSync(path.join(root,'desktop/runtime.cjs'),'utf8');
assert(runtime.includes("this.platform==='win32'?'native':'docker'"),'Windows must default to native runtime');
assert(runtime.includes('Python.Python.3.12'),'Native runtime must use the scoped Python installer fallback');
assert(html.indexOf('id="runtimeDialog"')<html.indexOf('src="setup.js"'));
assert(html.indexOf('src="native-recorder.js"')<html.indexOf('src="app.js"'));
for(const match of html.matchAll(/<script src="([^"]+)"/g))assert(fs.existsSync(path.join(root,'desktop',match[1])));
const icon=fs.readFileSync(path.join(root,'build/icon.ico'));assert.equal(icon.readUInt16LE(2),1);assert.equal(icon.readUInt16LE(4),1);assert.equal(icon[6],0,'Installer requires 256px icon');
console.log('Source structure, native runtime, renderer references, JavaScript syntax and installer inputs verified.');
