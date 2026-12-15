import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync,readdirSync} from 'node:fs';
import {Demo} from '../frontend/scc-demo-model.mjs';
import {departureDays,defaultDay,departureAction,sendDeparture,climateAction,startClimate,stopClimate,controlKeys,controlsFor,sendControl} from '../frontend/carcharge-live-model-v11.mjs';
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
test('climate stop rejects stale, ambiguous, inactive and disconnected controls',async()=>{
 const d=new Demo(),ctx=()=>d.context(()=>{});
 const inactive=climateAction(ctx(),true);
 assert.throws(()=>stopClimate(ctx(),inactive));
 d.setClimate(true);
 const stop=climateAction(ctx(),true);
 for(const key of ['profile','entity','entryId'])assert.throws(()=>stopClimate(ctx(),{...stop,[key]:'wrong'}));
 const dup=ctx();
 dup.registry.push(dup.registry.find(r=>r.entity_id===stop.entity));
 assert.throws(()=>stopClimate(dup,stop));
 const missing=ctx();missing.hass.states[stop.entity].state='unavailable';
 assert.throws(()=>stopClimate(missing,stop));
 const unplugged=ctx();unplugged.attrs.control_status.telemetry.connected=false;
 assert.throws(()=>stopClimate(unplugged,stop));
 assert.equal(d.climate,true);
 await stopClimate(ctx(),stop);
 assert.equal(d.climate,false);
 assert.throws(()=>stopClimate(ctx(),stop));
 d.change('vehicle',d.cars[1].name);d.setClimate(true);
 assert.throws(()=>stopClimate(ctx(),stop));assert.equal(d.climate,true);
 await stopClimate(ctx(),climateAction(ctx(),true));
 assert.equal(d.climate,false);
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
 d.localNow='2026-12-15T20:00';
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

test('dates come from HA local calendar, including midnight and year rollover',async()=>{
 const d=new Demo(),ctx=()=>d.context(()=>{});
 d.localNow='2026-12-31T23:45';
 const days=departureDays(d.localNow);
 assert.equal(days.length,8);
 assert.equal(days[1].label,'Morgen · Fr 01.01.');
 assert.equal(defaultDay(d.localNow,'00:00'),'2027-01-01');
 const plan=departureAction(ctx());
 assert.throws(()=>sendDeparture(ctx(),plan,'00:00','2026-12-31'));
 assert.throws(()=>sendDeparture(ctx(),plan,'09:00','2027-01-08'));
 await sendDeparture(ctx(),plan,'00:00','2027-01-01');
 assert.equal(departureAction(ctx()).date,'2027-01-01');
 assert.equal(d.cars[0].when,'2027-01-01T00:00');
 assert.equal(d.climate,false);
 const update=departureAction(ctx());
 await sendDeparture(ctx(),update,'09:12','2027-01-05');
 assert.equal(d.cars[0].when,'2027-01-05T09:12');
 assert.throws(()=>sendDeparture(ctx(),update,null));
});

test('local appointment runs once across midnight, preserving other cycles',async()=>{
 const d=new Demo(),ctx=()=>d.context(()=>{});
 d.localNow='2026-12-31T23:45';
 const plan=departureAction(ctx());
 assert.equal(plan.duration,10);
 for(const n of [4,31,5.5])assert.throws(()=>sendDeparture(ctx(),plan,'00:05',null,n));
 await sendDeparture(ctx(),plan,'00:05',null,15);
 assert.equal(departureAction(ctx()).start,'2026-12-31T23:50');
 d.advance(299);assert.equal(d.climate,false);
 d.advance(1);assert.equal(d.climate,true);
 assert.equal(departureAction(ctx()).status,'running');
 d.advance(900);assert.equal(d.climate,false);
 assert.equal(departureAction(ctx()).status,'done');
 assert.equal(departureAction(ctx()).duration,15);
 await sendDeparture(ctx(),departureAction(ctx()),'00:25');
 d.setClimate(true);d.advance(1200);
 assert.equal(d.climate,true);assert.equal(departureAction(ctx()).status,'skipped');
});
