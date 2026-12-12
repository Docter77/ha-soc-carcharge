import test from 'node:test';
import assert from 'node:assert/strict';
import {Demo} from '../frontend/scc-demo-model.mjs';
globalThis.customElements = {get:()=>true};
globalThis.HTMLElement = class {
 attachShadow(){this.shadowRoot={querySelectorAll:()=>[],querySelector:()=>null};}
};
const {SCCLiveControl}=await import('../frontend/carcharge-live-ui-v14.mjs');
test('Cable feedback overrides saved vehicle and image without changing preferences',()=>{
 const demo=new Demo(), control=new SCCLiveControl();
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