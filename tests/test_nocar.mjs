import test from 'node:test';
import assert from 'node:assert/strict';
import {Demo} from '../frontend/scc-demo-model.mjs';
globalThis.customElements = {get:()=>true};
globalThis.HTMLElement = class {
 attachShadow(){this.shadowRoot={querySelectorAll:()=>[],querySelector:()=>null};}
};
const {SCCLiveControl}=await import('../frontend/carcharge-live-ui-v19.mjs');
test('Cable feedback overrides saved vehicle and image without changing preferences',()=>{
 const demo=new Demo(), control=new SCCLiveControl();
 demo.localNow='2026-12-15T21:15';
 const show=(site,valid=true)=>{
  demo.setSite(site);
  const c=demo.context(()=>assert.fail('display must never issue a command'));
  c.vehicleImage='/local/profile-photo.png';
  c.attrs.control_status.telemetry.feedbackValid=valid;
  control.setContext(c);
  return control.shadowRoot.innerHTML;
 };
 assert.match(show('local'),/profile-photo/);
 control.shadowRoot.activeElement={matches:()=>true};
 for(const site of ['unplugged','away']){
  control.shadowRoot.activeElement=null;
  show('local');
  control.shadowRoot.activeElement={matches:()=>true};
  const empty=show(site);
  assert.match(empty,/class="plug-state".*NoCar/s);
  assert.equal(empty.match(/NoCar/g)?.length,2);
  assert.doesNotMatch(empty,/profile-photo|Mercedes-Benz|data-auto-soc|Orion|data-vehicle-option|data-climate|id="vehicle_target"/);
  assert.match(empty,/data-command="start" disabled/);
  const gap=show(site,false);
  assert.match(gap,/Anschluss \?/);
  assert.doesNotMatch(gap,/NoCar|profile-photo/);
  const back=show('local');
  assert.match(back,/profile-photo/);
  assert.match(back,/data-auto-soc/);
  assert.match(back,/Orion/);
  assert.doesNotMatch(back,/NoCar/);
 }
});
test('departure picker sends only on explicit confirmation and clears on car switch',async()=>{
 const demo=new Demo(), control=new SCCLiveControl();
 demo.localNow='2026-12-15T21:15';
 const nodes=new Map();
 control.shadowRoot.querySelector=selector=>{
  if(!nodes.has(selector))nodes.set(selector,{});
  return nodes.get(selector);
 };
 const refresh=()=>control.setContext(demo.context(refresh));
 refresh();
 assert.match(control.shadowRoot.innerHTML,/>Sofort</);
 nodes.get('[data-plan-toggle]').onclick();
 assert.match(control.shadowRoot.innerHTML,/type="time"/);
 assert.match(control.shadowRoot.innerHTML,/data-plan-duration/);
 const input=nodes.get('[data-departure]');
 input.value='07:42';input.oninput();refresh();
 assert.equal(demo.cars[0].departure,undefined);
 assert.equal(nodes.get('[data-plan-day]').value,'2026-12-16');
 assert.match(control.shadowRoot.innerHTML,/Morgen · Mi 16.12./);
 const day=nodes.get('[data-plan-day]');day.value='2026-12-18';day.onchange();
 assert.equal(demo.cars[0].when,undefined);
 await nodes.get('[data-plan-send]').onclick();
 assert.equal(demo.cars[0].departure,'07:42:00');
 assert.match(control.shadowRoot.innerHTML,/Abfahrt · 07:42/);
 assert.equal(demo.cars[0].when,'2026-12-18T07:42');
 assert.match(control.shadowRoot.innerHTML,/In HA geplant · Start Fr 18.12. 07:32 → Abfahrt Fr 18.12. 07:42 Uhr · 10 min/);
 assert.equal(demo.climate,false);
 assert.match(control.shadowRoot.innerHTML,/data-climate-stop disabled>Stop<\/button>/);
 await nodes.get('[data-climate]').onclick();
 assert.equal(demo.climate,true);
 assert.match(control.shadowRoot.innerHTML,/data-climate-stop *>Stop<\/button>/);
 await nodes.get('[data-climate-stop]').onclick();
 assert.equal(demo.climate,false);
 assert.equal(demo.cars[0].departure,'07:42:00');
 await nodes.get('[data-plan-cancel]').onclick();
 assert.equal(demo.cars[0].departure,null);
 demo.change('vehicle',demo.cars[1].name);refresh();
 assert.equal(control.planOpen,false);
 assert.equal(control.planDraft,null);
});
