import test from 'node:test';
import assert from 'node:assert/strict';
import {Demo} from '../frontend/scc-demo-model.mjs';
import {sendControl,controlsFor} from '../frontend/carcharge-live-model-v12.mjs';

test('Target source, saved value, thresholds and registry isolation',async()=>{
 const demo=new Demo();
 const context=()=>demo.context(()=>{});
 const change=(key,value)=>{const {hass,registry,entryId,attrs}=context();return sendControl(hass,registry,entryId,attrs,key,value);};
 const state=()=>context().attrs.control_status;
 await change('house_target_mode','Auto');
 assert.equal(state().external_target,true);
 const initial=state().target_input_pct;
 await change('house_target',78);
 assert.equal(state().target_input_pct,initial);
 await change('house_target_mode','Fix');
 assert.equal(state().target_input_pct,78);
 assert.ok(Number.isFinite(state().pv_on_w)&&Number.isFinite(state().pv_off_w));
 assert.equal(state().armed,false);
 await assert.rejects(change('house_target_mode','invalid'));
 assert.deepEqual(controlsFor(context().registry,'unrelated'),{});
});
