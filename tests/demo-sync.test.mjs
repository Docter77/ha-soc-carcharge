import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync,readdirSync} from 'node:fs';
import {Demo} from '../frontend/scc-demo-model.mjs';
import {departureAction,sendDeparture,climateAction,startClimate,controlKeys,controlsFor,sendControl} from '../frontend/carcharge-live-model-v8.mjs';
test('climate button binds to the displayed car independently of grid support',async()=>{
 for(const site of ['away','local','unplugged'])for(const car of [0,1,2])for(const grid of [true,false]){
  const d=new Demo();d.change('vehicle',d.cars[car].name);d.setSite(site);d.change('preheat_grid',grid);
  const ctx=()=>d.context(()=>{}), action=climateAction(ctx());
  if(site!=='local'||car===2){assert.throws(()=>startClimate(ctx(),action));assert.ok(!d.climate);continue;}
  assert.throws(()=>startClimate(ctx(),{...action,profile:'wrong'}));
  await startClimate(ctx(),action);assert.ok(d.climate);assert.equal(Boolean(d.override),grid);
  assert.throws(()=>startClimate(ctx(),action));assert.equal(climateAction(ctx()).status,'active');
 }
});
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
test('isolated climate uses simulated grid below house reserve and restores it',()=>{
 const d=new Demo();d.model.setEnvironment({soc:14.7,vehicle_soc:100});
 d.change('preheat_grid',true);d.setClimate(true);d.advance(90);
 assert.equal(d.model.view().current,6);d.setClimate(false);d.advance(60);
 assert.equal(d.sim.config.reserve_pct,30);assert.equal(d.model.view().power,0);
});
test('MAN grid start at 97% with low home SOC keeps vehicle target',()=>{
 const d=new Demo();d.model.setEnvironment({pv_w:0,soc:14.6,vehicle_soc:97});
 d.change('mode','MAN');d.change('vehicle_target',100);d.change('start');d.advance(90);
 assert.ok(d.model.view().power>0);assert.equal(d.sim.storage.discharge,0);
 d.model.setEnvironment({vehicle_soc:100});d.advance(90);assert.equal(d.model.view().power,0);
 d.change('stop');d.change('mode','AUTO');assert.equal(d.sim.config.reserve_pct,30);
});
test('independent MAN session returns to its own policy after climate ends',()=>{
 const d=new Demo();d.change('preheat_grid',true);d.change('mode','MAN');d.change('current',10);
 d.change('start');d.advance(100);d.setClimate(true);d.advance(100);
 assert.equal(d.model.view().current,6);d.setClimate(false);d.advance(100);
 assert.equal(d.model.view().current,10);assert.ok(d.model.view().on);
});

test('departures are bound to one vehicle and never start climate or charging on save',async()=>{
 const d=new Demo(),ctx=()=>d.context(()=>{});
 const plan=departureAction(ctx());
 for(const value of ['','24:00','13:60',null])assert.throws(()=>sendDeparture(ctx(),plan,value));
 await sendDeparture(ctx(),plan,'00:00');
 assert.equal(departureAction(ctx()).value,'00:00');
 assert.throws(()=>sendDeparture(ctx(),plan,'07:31'));
 assert.equal(d.climate,false);assert.equal(d.override,null);
 const cancel=departureAction(ctx());
 d.change('vehicle',d.cars[1].name);
 assert.throws(()=>sendDeparture(ctx(),cancel,null));
 assert.equal(departureAction(ctx()).value,null);
 await sendDeparture(ctx(),departureAction(ctx()),'23:59');
 assert.equal(departureAction(ctx()).value,'23:59');
 await sendDeparture(ctx(),departureAction(ctx()),null);
 assert.equal(departureAction(ctx()).value,null);
 d.change('vehicle',d.cars[0].name);
 assert.equal(departureAction(ctx()).value,'00:00');
 d.setSite('away');assert.equal(departureAction(ctx()),null);
});
