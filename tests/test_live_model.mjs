import test from 'node:test';
import assert from 'node:assert/strict';
import {controlsFor,sendControl,liveView,controlKeys} from '../frontend/carcharge-live-model-v1.mjs';
function fixture(){
 const registry=controlKeys.map(k=>({platform:'carcharge_observer',config_entry_id:'entryA',unique_id:'entryA_control_'+k,entity_id:(['start','stop'].includes(k)?'button':['mode','phase','vehicle'].includes(k)?'select':'number')+'.renamed_'+k}));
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
 f.hass.states['button.renamed_stop'].state='unavailable';await assert.rejects(sendControl(f.hass,f.registry,'entryA',f.attrs,'stop'));assert.equal(f.calls.length,0);
});
test('HA errors propagate; service completion never becomes a claimed charger state',async()=>{
 const f=fixture();f.hass.callService=async()=>{throw Error('Permission denied');};await assert.rejects(sendControl(f.hass,f.registry,'entryA',f.attrs,'start'),/Permission denied/);assert.equal(liveView(f.attrs).on,false);
});
