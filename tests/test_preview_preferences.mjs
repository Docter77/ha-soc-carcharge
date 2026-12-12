import test from 'node:test';
import assert from 'node:assert/strict';
import {ControlModel} from '../frontend/carcharge-control-model-v1.mjs';
import {savePreviewPreferences,restorePreviewPreferences,previewPreferenceKey} from '../frontend/carcharge-preview-preferences-v1.mjs';

test('laboratory preferences survive reconstruction without resuming a session',()=>{
 const values=new Map(),storage={getItem:k=>values.get(k),setItem:(k,v)=>values.set(k,v)};
 const before=new ControlModel();before.setWallboxProfile('11');before.setInverter(15000);before.setBattery(75,35);before.set('mode','man');before.set('phase','1');before.set('current',12);before.set('target',90);before.start();
 savePreviewPreferences(before,storage);
 const after=new ControlModel();assert(restorePreviewPreferences(after,storage));
 assert.deepEqual(after.settings,before.settings);assert.equal(after.wallboxProfile,'11');assert.equal(after.inverterLimit,15000);
 assert.equal(after.view().armed,false);assert.equal(after.view().power,0);
 assert(!values.get(previewPreferenceKey).includes('session'));
});

test('corrupt and unknown preference versions leave the default model unchanged',()=>{
 for(const raw of ['{','null','{"version":99}','{"version":1,"wallboxProfile":"11","settings":{}}']){
  const model=new ControlModel(),before=JSON.stringify(model.settings);
  assert.equal(restorePreviewPreferences(model,{getItem:()=>raw}),false);assert.equal(JSON.stringify(model.settings),before);
 }
});
