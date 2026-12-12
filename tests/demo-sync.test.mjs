import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync,readdirSync} from 'node:fs';
import {Demo} from '../frontend/scc-demo-model.mjs';
import {controlKeys,controlsFor,sendControl} from '../frontend/carcharge-live-model-v6.mjs';
const read=p=>readFileSync(new URL('../'+p,import.meta.url),'utf8');

test('Pages uses the actual latest dashboard and all of its native controls',()=>{
 const cc='custom_components/carcharge_observer/';
 const latest=readdirSync(new URL('../frontend/',import.meta.url)).filter(f=>/^carcharge-debug-card-v\d+\.js$/.test(f)).sort((a,b)=>a.localeCompare(b,'en',{numeric:true})).at(-1);
 const live=read('frontend/'+latest).match(/carcharge-live-ui-v\d+\.mjs/)[0];
 const model=read('frontend/'+live).match(/carcharge-live-model-v\d+\.mjs/)[0];
 for(const file of [latest,live,model])assert.equal(read('frontend/'+file),read(cc+'frontend/'+file));
 assert.ok(read('frontend/scc-demo.mjs').includes(live));
 assert.ok(read('frontend/scc-demo-model.mjs').includes(model));
 assert.ok(read('index.html').includes('scc-demo.mjs'));
 assert.ok(read('index.html').includes('BETA '+JSON.parse(read(cc+'manifest.json')).version+' '));
 const c=new Demo().context(()=>{});
 assert.deepEqual(Object.keys(controlsFor(c.registry,c.entryId)),controlKeys);
 assert.match(read('index.html'),/connect-src 'none'/);
});
test('grid opt-in, local vehicles, no retroactive starts, minimum, stop and timeout',async()=>{
 for(const site of ['away','local','unplugged'])for(const car of [0,1,2]){
  const d=new Demo();d.change('vehicle',d.cars[car].name);d.setSite(site);
  d.model.setEnvironment({vehicle_soc:99});d.setClimate(true);
  const c=d.context(()=>{});await sendControl(c.hass,c.registry,c.entryId,c.attrs,'preheat_grid',true);
  assert.equal(d.override,null);d.setClimate(false);d.setClimate(true);d.advance(60);
  if(site!=='local'||car===2){assert.equal(d.model.view().power,0);continue;}
  assert.equal(d.model.view().current,6);assert.equal(d.model.view().power,1380);
  d.change('stop');d.advance(60);d.setClimate(true);assert.equal(d.override,null);
  d.setClimate(false);d.setClimate(true);d.advance(1810);assert.equal(d.model.view().power,0);
  d.setClimate(false);d.setClimate(true);d.advance(60);d.change('preheat_grid',false);d.advance(20);
  assert.equal(d.model.view().power,0);
 }
});
test('independent MAN session returns to its own policy after climate ends',()=>{
 const d=new Demo();d.change('preheat_grid',true);d.change('mode','MAN');d.change('current',10);
 d.change('start');d.advance(100);d.setClimate(true);d.advance(100);
 assert.equal(d.model.view().current,6);d.setClimate(false);d.advance(100);
 assert.equal(d.model.view().current,10);assert.ok(d.model.view().on);
});
