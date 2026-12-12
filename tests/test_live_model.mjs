import test from 'node:test';
import assert from 'node:assert/strict';
import {controlsFor,sendControl,liveView,controlKeys,stableTelemetry} from '../frontend/carcharge-live-model-v1.mjs';
function fixture(){
 const registry=controlKeys.map(k=>({platform:'carcharge_observer',config_entry_id:'entryA',unique_id:'entryA_control_'+k,entity_id:(['battery_use','sun_mode_switch'].includes(k)?'switch':['start','stop'].includes(k)?'button':['mode','phase','vehicle','wallbox_profile'].includes(k)?'select':'number')+'.renamed_'+k}));
 const states=Object.fromEntries(registry.map(r=>[r.entity_id,{state:r.entity_id.startsWith('button.')?'unknown':'6',attributes:{min:6,max:32,step:1,options:['MAN','AUTO','Family car']}}]));
 const calls=[],hass={states,callService:async(...a)=>calls.push(a)},attrs={observation_only:false,control_status:{observation_only:false,owned:false,prefs:{mode:'MAN'},telemetry:{connected:true,allowed:false,feedbackValid:true}}};
 return {registry,hass,calls,attrs};
}
test('registry resolves exact SCC entry and renamed entities; source/output names cannot match',()=>{
 const f=fixture();f.registry.push({platform:'goe',config_entry_id:'entryA',unique_id:'entryA_control_start',entity_id:'button.real_wallbox'});
 assert.equal(controlsFor(f.registry,'entryA').start,'button.renamed_start');assert.deepEqual(controlsFor(f.registry,'entryB'),{});
 f.registry.push({...f.registry[0],entity_id:'button.duplicate'});assert.equal(controlsFor(f.registry,'entryA').start,undefined);
});
test('live view has no command or fictitious measurements; absent SOC is not zero',()=>{
 const f=fixture(),v=liveView(f.attrs);assert.equal(f.calls.length,0);assert.equal(v.vehicleSoc,null);assert.equal(v.energy,null);assert.equal(v.canStart,true);assert.equal(v.power,undefined);
});

test('battery display is positive discharge, matching the energy-flow artwork',()=>{
 assert.equal(liveView({control_status:{telemetry:{batteryPower:-2400}}}).battery,2400);
 assert.equal(liveView({control_status:{telemetry:{batteryPower:900}}}).battery,-900);
 assert.equal(liveView({control_status:{telemetry:{batteryPower:null}}}).battery,null);
});
test('explicit clicks target only native SCC controls; unknown never-pressed button is valid',async()=>{
 const f=fixture();await sendControl(f.hass,f.registry,'entryA',f.attrs,'start');await sendControl(f.hass,f.registry,'entryA',f.attrs,'current',16);await sendControl(f.hass,f.registry,'entryA',f.attrs,'mode','AUTO');
 assert.deepEqual(f.calls,[['button','press',{entity_id:'button.renamed_start'}],['number','set_value',{entity_id:'number.renamed_current',value:16}],['select','select_option',{entity_id:'select.renamed_mode',option:'AUTO'}]]);
});
test('observer, missing, disabled and other entry never issue services',async()=>{
 const f=fixture();for(const attrs of [{},{observation_only:true}, {...f.attrs,control_status:{observation_only:true}}])await assert.rejects(sendControl(f.hass,f.registry,'entryA',attrs,'start'));
 await assert.rejects(sendControl(f.hass,f.registry,'entryB',f.attrs,'start'));f.registry[0].disabled_by='user';await assert.rejects(sendControl(f.hass,f.registry,'entryA',f.attrs,'start'));assert.equal(f.calls.length,0);
});
test('invalid inputs, unavailable states and vehicle change while owned are rejected',async()=>{
 const f=fixture();for(const val of [NaN,Infinity,-1,33,6.5,'16'])await assert.rejects(sendControl(f.hass,f.registry,'entryA',f.attrs,'current',val));
 await assert.rejects(sendControl(f.hass,f.registry,'entryA',f.attrs,'mode','RUN'));
 f.attrs.control_status.owned=true;await assert.rejects(sendControl(f.hass,f.registry,'entryA',f.attrs,'vehicle','Family car'));
 f.hass.states['button.renamed_start'].state='unavailable';await assert.rejects(sendControl(f.hass,f.registry,'entryA',f.attrs,'start'));assert.equal(f.calls.length,0);
});
test('HA errors propagate; service completion never becomes a claimed charger state',async()=>{
 const f=fixture();f.hass.callService=async()=>{throw Error('Permission denied');};await assert.rejects(sendControl(f.hass,f.registry,'entryA',f.attrs,'start'),/Permission denied/);assert.equal(liveView(f.attrs).on,false);
});

test('observer edits only SCC preferences, with real telemetry and no start or stop capability',async()=>{
 const f=fixture();f.attrs={observation_only:true,control_status:{observation_only:true,preferences_available:true,telemetry:{pv:4500,power:1380,batterySoc:61},prefs:{vehicle_target:87}}};
 assert.equal(liveView(f.attrs).pv,4500);assert.equal(liveView(f.attrs).vehicleSoc,null);
 f.hass.states['number.renamed_vehicle_target'].attributes={min:10,max:100,step:1};
 await sendControl(f.hass,f.registry,'entryA',f.attrs,'vehicle_target',87);
 assert.deepEqual(f.calls,[['number','set_value',{entity_id:'number.renamed_vehicle_target',value:87}]]);
 for(const key of ['start','stop'])await assert.rejects(sendControl(f.hass,f.registry,'entryA',f.attrs,key));
 assert.equal(f.calls.length,1);
});

test('display holds last genuine RCT readings without changing charger feedback or raw data',()=>{
 const raw={pv:null,house:undefined,grid:NaN,batteryPower:null,batterySoc:'unavailable',allowed:false,feedbackValid:false};
 const prior={pv:400,house:800,grid:300,batteryPower:-100,batterySoc:42,allowed:true};
 const result=stableTelemetry(raw,prior);
 assert.equal(result.pv,400);assert.equal(result.batterySoc,42);assert.equal(result.allowed,false);assert.equal(result.feedbackValid,false);
 assert.equal(result.heldFields.length,5);assert.equal(raw.pv,null);
 const fresh=stableTelemetry({pv:0,batterySoc:0},result);assert.equal(fresh.pv,0);assert.equal(fresh.batterySoc,0);
 assert.equal(stableTelemetry({pv:null},{}).pv,null);
});

test('Stop always attempts the native stop entity, even without ownership or diagnostic telemetry',async()=>{
 const f=fixture();f.hass.states['button.renamed_stop'].state='unavailable';
 await sendControl(f.hass,f.registry,'entryA',{},'stop');
 assert.deepEqual(f.calls,[['button','press',{entity_id:'button.renamed_stop'}]]);
 await assert.rejects(sendControl(f.hass,[], 'entryA',{},'stop'));
});
