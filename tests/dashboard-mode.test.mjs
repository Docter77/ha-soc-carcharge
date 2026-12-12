import assert from 'node:assert/strict';
const registry=new Map();
const shadow=()=>({innerHTML:'',nodes:new Map(),activeElement:null,getElementById(id){if(!this.nodes.has(id))this.nodes.set(id,{append(child){this.firstElementChild=child;}});return this.nodes.get(id);},querySelector(s){return s.startsWith('#')?this.getElementById(s.slice(1)):null;},querySelectorAll(){return [];}});
globalThis.HTMLElement=class{constructor(){this.isConnected=false;}attachShadow(){return this.shadowRoot=shadow();}dispatchEvent(){}};
globalThis.customElements={get:n=>registry.get(n),define:(n,c)=>{if(registry.has(n))throw Error('duplicate '+n);registry.set(n,c);}};
globalThis.window={};globalThis.document={createElement:n=>new (registry.get(n)||HTMLElement)(),addEventListener(){},removeEventListener(){},hidden:false};
globalThis.localStorage={getItem(){return null;},setItem(){}};
await import('../frontend/carcharge-debug-card-v25.js');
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

test('night shutdown shows zero only for the selected sleeping panel',()=>{
 const card=new (registry.get('smart-car-charge-dashboard'))();
 card.setConfig({type:'custom:smart-car-charge-dashboard'});
 card._selected='test';
 card._entities={reason:'sensor.reason'};
 const attributes={pv_night_zero_entities:['sensor.east'],sources:{pv_entities:['sensor.west','sensor.east']},
  control_status:{prefs:{mode:'MAN'},telemetry:{pv:10}}};
 const states={'sensor.reason':{state:'charging',attributes},'sensor.west':{state:'10',attributes:{unit_of_measurement:'W'}},
  'sensor.east':{state:'unavailable',attributes:{restored:true}},'sun.sun':{state:'below_horizon'}};
 for(const night of [true,false,true]){
  states['sun.sun'].state=night?'below_horizon':'above_horizon';
  card.hass={states,user:{is_admin:true}};
  card.render(true);
  assert.deepEqual(card._live.pvSources(card.hass||card._hass,card._live.context.attrs),[10,night?0:null]);
  assert.equal(card.shadowRoot.innerHTML.includes('Nachtabschaltung'),night);
  assert.equal(card._live.panelGap,!night);
  assert.equal(states['sensor.east'].state,'unavailable');
 }
});
