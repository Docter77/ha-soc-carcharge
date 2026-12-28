import test from 'node:test';
import assert from 'node:assert/strict';
import {Demo} from '../frontend/scc-demo-model.mjs';

test('MAN lock keeps AUTO choice and never starts the simulated charger',()=>{
 for(const phase of ['AUTO','1 PH','3 PH']){
  const d=new Demo();
  const prefs=()=>d.context(()=>{}).attrs.control_status.prefs;
  d.change('mode','AUTO');
  d.change('phase',phase);
  d.change('manual_three_phase',true);
  assert.equal(prefs().phase,phase);
  d.change('mode','MAN');
  assert.equal(prefs().phase,'3 PH');
  assert.throws(()=>d.change('phase','1 PH'));
  d.change('mode','AUTO');
  assert.equal(prefs().phase,phase);
  d.change('mode','MAN');
  d.change('manual_three_phase',false);
  assert.equal(prefs().phase,phase);
  assert.equal(d.model.view().armed,false);
 }
});
test('single-phase demo profile clears the lock',()=>{
 const d=new Demo();
 d.change('mode','MAN');
 d.change('manual_three_phase',true);
 d.change('wallbox_profile','3.7 kW');
 assert.equal(d.model.settings.phase,'1');
 assert.throws(()=>d.change('manual_three_phase',true));
});
test('unplugging and reconnecting an idle vehicle does not start it',()=>{
 for(const mode of ['MAN','AUTO']){
  const d=new Demo();
  d.change('mode',mode);
  d.change('manual_three_phase',true);
  d.setSite('unplugged');
  assert.throws(()=>d.change('start'));
  d.setSite('local');
  assert.equal(d.model.view().armed,false);
  assert.equal(d.model.view().on,false);
 }
});
