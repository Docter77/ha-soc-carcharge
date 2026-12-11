import test from 'node:test';
import assert from 'node:assert/strict';
import {ControlModel} from '../frontend/carcharge-control-model-v2.mjs';
test('dashboard environment changes preserve session and produce balanced three-phase charging',()=>{
 const m=new ControlModel();m.start();m.step(600);const session=m.sim.session,elapsed=m.view().elapsed,energy=m.view().energy;
 m.setEnvironment({pv_w:9500,house_w:1200,soc:92,vehicle_soc:35});
 assert.equal(m.sim.session,session);assert.equal(m.view().elapsed,elapsed);assert.equal(m.view().energy,energy);
 assert.equal(m.view().batterySoc,92);assert.equal(m.view().vehicleSoc,35);assert.equal(m.view().house,1200);assert.equal(m.view().pvAvailable,9500);
 m.step(600);const v=m.view();assert.equal(v.phases,3);assert(v.vehicleSoc>35);assert(v.energy>energy);assert(Math.abs(v.pv+v.battery+v.grid-v.house-v.power)<1e-8);
});
test('invalid environment batch changes nothing',()=>{
 const m=new ControlModel(),before=JSON.stringify(m.sim.env);
 for(const values of [{pv_w:5000,soc:101},{house_w:-1},{vehicle_soc:NaN},{pv_w:Infinity},{unknown:2},{soc:0}]){
  assert.throws(()=>m.setEnvironment(values));assert.equal(JSON.stringify(m.sim.env),before);
 }
});
test('inputs can change during MAN without starting or resetting a session',()=>{
 const m=new ControlModel();m.setEnvironment({pv_w:0,house_w:2000,soc:40,vehicle_soc:20});assert(m.view().canStart);assert.equal(m.view().power,0);
 m.set('mode','man');m.start();m.step(60);const session=m.sim.session;m.setEnvironment({house_w:3500});m.step(60);assert.equal(m.sim.session,session);assert(m.view().power>0);assert.equal(m.view().house,3500);
});

