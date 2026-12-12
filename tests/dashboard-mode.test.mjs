import assert from 'node:assert/strict';
const registry=new Map();
const shadow=()=>({innerHTML:'',nodes:new Map(),activeElement:null,getElementById(id){if(!this.nodes.has(id))this.nodes.set(id,{append(child){this.firstElementChild=child;}});return this.nodes.get(id);},querySelector(s){return s.startsWith('#')?this.getElementById(s.slice(1)):null;},querySelectorAll(){return [];}});
globalThis.HTMLElement=class{constructor(){this.isConnected=false;}attachShadow(){return this.shadowRoot=shadow();}dispatchEvent(){}};
globalThis.customElements={get:n=>registry.get(n),define:(n,c)=>{if(registry.has(n))throw Error('duplicate '+n);registry.set(n,c);}};
globalThis.window={};globalThis.document={createElement:n=>new (registry.get(n)||HTMLElement)(),addEventListener(){},removeEventListener(){},hidden:false};
globalThis.localStorage={getItem(){return null;},setItem(){}};
await import('../frontend/carcharge-debug-card-v23.js');
import test from 'node:test';

test('both dashboard views follow charging mode without altering the PV model',()=>{
 const card=new (registry.get('smart-car-charge-dashboard'))();
 card.setConfig({type:'custom:smart-car-charge-dashboard'});
 card._selected='test';
 card._entities={reason:'sensor.reason'};
 for(const mode of ['AUTO','MAN','AUTO']){
  for(const command of ['HOLD','OFF','ON']){
   const status={prefs:{mode,vehicle:'auto'},pv_command:command,telemetry:{power:7200},surplus_fast_w:-900,surplus_slow_w:-850};
   const attributes={observer_version:'0.0.8b4',pv_command:command,control_status:status,data_held:command==='HOLD'};
   card.hass={states:{'sensor.reason':{state:'charging',attributes}},user:{is_admin:true}};
   card.render(true);
   const expected=mode==='MAN'?'MAN':command;
   assert.ok(card._live.shadowRoot.innerHTML.includes('class="live-command">'+expected+'</b>'));
   assert.ok(card.shadowRoot.innerHTML.includes('>'+expected+'</span></strong>'));
   if(mode==='MAN')assert.doesNotMatch(card.shadowRoot.innerHTML,/Aktuell Daten-HOLD/);
   assert.match(card._live.shadowRoot.innerHTML,/Fast -900 W · Slow -850 W/);
   assert.equal(status.pv_command,command);
   assert.equal(attributes.pv_command,command);
  }
 }
});
