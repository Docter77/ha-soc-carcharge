import test from 'node:test';
import assert from 'node:assert/strict';
import {ControlModel} from '../frontend/carcharge-control-model-v1.mjs';
import {VirtualCharger} from '../frontend/carcharge-simulator-v7.mjs';

test('summer AUTO starts and settles on three phases; energy balance matches',()=>{
 const c=new ControlModel();c.start();c.step(600);const v=c.view();
 assert(v.power>0);assert.equal(v.phases,3);assert.equal(v.pv+v.battery+v.grid,v.house+v.power);assert(v.energy>0);
});
for(const phase of ['1','3','auto'])test('winter MAN can charge with PV/battery/grid, phase '+phase,()=>{
 const c=new ControlModel();c.reset('winter');c.set('mode','man');c.set('phase',phase);c.set('current',10);c.start();c.step(60);
 const v=c.view();assert(v.power>0);assert(v.grid>=0);assert(v.battery>0);assert(Math.abs(v.pv+v.battery+v.grid-v.house-v.power)<1e-8);assert.equal(v.current,10);assert.equal(v.phases,phase==='3'?3:1);
});
test('winter AUTO waits, without inventing charging power',()=>{
 const c=new ControlModel();c.reset('winter');c.start();c.step(600);assert.equal(c.view().power,0);assert.equal(c.view().status,'Wartet');
});
for(const mode of ['man','auto'])test('vehicle target stops '+mode,()=>{
 const c=new ControlModel();c.reset('target');c.set('mode',mode);c.start();c.step(600);
 assert.equal(c.view().power,0);assert.equal(c.view().status,'Ziel erreicht');assert(c.view().vehicleSoc>=80);
});
test('changing current and target preserves the charging session',()=>{
 const c=new ControlModel();c.set('mode','man');c.start();c.step(60);const session=c.sim.session,energy=c.view().energy;
 c.set('current',8);c.set('target',90);c.step(60);assert.equal(c.sim.session,session);assert(c.view().energy>energy);assert.equal(c.view().current,8);
});
test('missing configured SOC does not silently become unlimited direct MAN',()=>{
 const c=new ControlModel();c.set('mode','man');c.start();c.step(60);c.sim.apply({type:'environment',key:'vehicle_soc_signal',value:false});
 c.step(600);c.step(600);assert.equal(c.sim.mode,'manual_soc');assert.match(c.sim.decision.reason,/vehicle_soc_invalid/);
});
test('no vehicle SOC source offers explicit direct manual charging',()=>{
 const c=new ControlModel();c.reset('no_soc');c.set('mode','man');c.start();c.step(60);assert.equal(c.sim.mode,'manual_direct');assert.equal(c.view().vehicleSoc,null);assert(c.view().power>0);
});
test('manual phase change bypasses cooldown but confirms stop and zero first',()=>{
 const c=new ControlModel();c.set('mode','man');c.start();c.step(60);c.set('phase','3');c.step(60);const first=c.sim.phaseState.last_switch;
 c.set('phase','1');c.step(60);assert(c.sim.phaseState.last_switch-first<360);assert.equal(c.view().phases,1);
 for(const item of c.sim.transport.filter(x=>x.kind==='applied'&&x.command_kind==='phases')){
  assert(c.sim.transport.some(x=>x.at<item.at&&x.kind==='applied'&&x.command_kind==='allow'&&x.value===false));
 }
});
test('stop during phase change remains stopped and can start later',()=>{
 const c=new ControlModel();c.set('mode','man');c.start();c.step(60);c.set('phase','3');c.stop();c.step(60);
 assert.equal(c.view().power,0);assert.equal(c.view().canStart,true);c.start();c.step(60);assert(c.view().power>0);
});
test('AUTO car target cannot mask wallbox fault',()=>{
 const c=new ControlModel();c.start();c.step(600);c.sim.plant.error=true;c.sim.apply({type:'environment',key:'vehicle_soc_signal',value:false});c.step(600);c.step(600);
 assert.equal(c.view().power,0);assert.equal(c.sim.decision.reason,'charger_fault');
});
test('held PV data never trigger a new loss stop',()=>{
 const c=new ControlModel();c.start();c.step(600);const power=c.view().power;c.sim.apply({type:'environment',key:'surplus_telemetry',value:false});c.step(600);
 assert.equal(c.view().power,power);assert.match(c.sim.decision.reason,/_held_notice$/);
});
test('settings remain stopped until Start; replay is deterministic',()=>{
 const c=new ControlModel();c.set('mode','man');c.set('phase','3');c.step(60);assert.equal(c.view().power,0);
 c.start();c.step(600);const restored=VirtualCharger.restore(c.sim.archive());assert.deepEqual(restored.snapshot(),c.sim.snapshot());
});
test('reject invalid settings',()=>{
 const c=new ControlModel();for(const [k,v] of [['mode','unknown'],['phase','2'],['current',5],['current',33],['target',101],['target',0],['host','test']])assert.throws(()=>c.set(k,v));
});


test('22 kW manual at 32 A and three phases; energy journal stays valid',()=>{
 const c=new ControlModel();c.reset('winter');c.set('mode','man');c.set('phase','3');c.set('current',32);c.start();c.step(600);
 assert.equal(c.view().maxCurrent,32);assert.equal(c.view().power,22080);assert(c.view().energy>3);assert.equal(c.sim.session.fault,null);
 const restored=VirtualCharger.restore(c.sim.archive());assert.deepEqual(restored.snapshot(),c.sim.snapshot());
});
test('11 kW setup caps current at 16 A, does not exceed cable/hardware feedback',()=>{
 const c=new ControlModel();c.set('current',32);c.setWallboxLimit(16);assert.equal(c.settings.current,16);assert.equal(c.view().maxCurrent,16);assert.throws(()=>c.set('current',17));
 c.reset('winter');c.set('mode','man');c.set('phase','3');c.start();c.step(60);assert.equal(c.view().power,11040);
});
test('vehicle SOC choices have ten percentage point steps, house target stays independent',()=>{
 const c=new ControlModel();for(let x=10;x<=100;x+=10){c.set('target',x);assert.equal(c.view().target,x);assert.equal(c.view().batteryTarget,70);}
 assert.throws(()=>c.set('target',85));assert.throws(()=>c.set('target',5));
});
test('house target display uses effective curve goal, including offset and clamping',()=>{
 const c=new ControlModel();c.sim.apply({type:'environment',key:'target_offset_pct',value:10});assert.equal(c.view().batteryTarget,80);
 c.sim.apply({type:'environment',key:'target_offset_pct',value:70});assert.equal(c.view().batteryTarget,90);assert.equal(c.view().target,80);
});

for(const [profile,amps,phases,power] of [['3.7',16,1,3680],['7.4',32,1,7360],['11',16,3,11040],['22',32,3,22080]])test(`wallbox profile ${profile} kW enforces phase/current limits`,()=>{
 const c=new ControlModel();c.setWallboxProfile(profile);c.reset('winter');c.set('mode','man');c.set('current',amps);c.set('phase',String(phases));c.start();c.step(600);
 assert.equal(c.view().maxCurrent,amps);assert.equal(c.view().maxPhases,phases);assert.equal(c.view().power,power);assert.throws(()=>c.set('current',amps+1));
 if(phases===1){assert.throws(()=>c.set('phase','3'));c.set('phase','auto');c.step(600);assert.equal(c.view().phases,1);}
 assert.deepEqual(VirtualCharger.restore(c.sim.archive()).snapshot(),c.sim.snapshot());
});

test('house target and reserve affect policy immediately and survive scenario reset',()=>{
 const c=new ControlModel();c.start();c.step(600);const session=c.sim.session,energy=c.view().energy,on=c.sim.ruleMemory.pv_on_w;
 c.setBattery(85,30);assert.equal(c.sim.session,session);assert.equal(c.view().energy,energy);assert.equal(c.view().batteryTarget,85);assert.notEqual(c.sim.ruleMemory.pv_on_w,on);
 c.reset('winter');assert.equal(c.view().batteryTarget,85);assert.equal(c.view().reserve,30);assert.equal(c.settings.target,80);
});
test('reserve stops charging, release uses two point hysteresis and no session reset',()=>{
 const c=new ControlModel();c.reset('winter');c.set('mode','man');c.start();c.step(60);assert(c.view().on);
 c.setBattery(70,40);c.step(10);assert.equal(c.view().power,0);assert.equal(c.view().reason,'battery_reserve');
 c.sim.apply({type:'environment',key:'soc',value:41});c.step(10);assert.equal(c.view().power,0);
 c.sim.apply({type:'environment',key:'soc',value:43});c.step(60);assert(c.view().on);
 assert.deepEqual(VirtualCharger.restore(c.sim.archive()).snapshot(),c.sim.snapshot());
});
test('invalid house settings rejected atomically; editing does not restart qualification',()=>{
 const c=new ControlModel();c.start();c.step(10);const since=c.sim.ruleMemory.qualifies_since;
 c.setBattery(75,35);assert.equal(c.sim.ruleMemory.qualifies_since,since);
 for(const pair of [[19,0],[91,30],[70,66],[NaN,30],[70,-1]]){const before=c.sim.archive();assert.throws(()=>c.setBattery(...pair));assert.deepEqual(c.sim.archive(),before);}
 assert.equal(c.view().batteryTarget,75);assert.equal(c.view().reserve,35);
});
test('stability countdown advances, then resolves with sufficient surplus',()=>{
 const c=new ControlModel();c.start();assert.match(c.view().detail,/noch 60 s/);c.step(10);assert.match(c.view().detail,/noch 50 s/);c.step(60);assert.notEqual(c.view().reason,'qualifying_surplus');assert(c.view().on);
});

test('screenshot regression: AC limit, current ceiling, storage and zero export are coherent',()=>{
 const c=new ControlModel();c.setInverter(6000);c.start();c.step(600);const v=c.view();
 assert.equal(v.pvAvailable,8500);assert.equal(v.pv,6000);assert.equal(v.curtailed,2500);assert.equal(v.power,4830);assert.equal(v.current,7);assert.equal(v.battery,-370);assert.equal(v.grid,0);assert(v.batterySoc>90&&v.batterySoc<=97);assert.equal(v.batteryMaximum,97);assert.match(v.detail,/Wechselrichtergrenze 6 kW/);
});
test('battery rises to 97, never exceeds it; only remaining unconsumable power exports',()=>{
 const c=new ControlModel();c.start();for(let i=0;i<18;i++)c.step(600);const v=c.view();
 assert.equal(v.batterySoc,97);assert.equal(v.battery,0);assert(v.grid<0);assert.equal(v.power,0);assert.equal(v.reason,'vehicle_soc_target_reached');
 const restored=VirtualCharger.restore(c.sim.archive());assert.deepEqual(restored.snapshot(),c.sim.snapshot());assert.deepEqual(restored.acBalance,c.sim.acBalance);
});
test('larger inverter profile raises charging power without faking PV power',()=>{
 const c=new ControlModel();c.setInverter(10000);c.start();c.step(600);const v=c.view();
 assert.equal(v.pv,8500);assert.equal(v.curtailed,0);assert(v.current>7);assert(Math.abs(v.pv+v.battery+v.grid-v.house-v.power)<1e-8);assert.equal(v.grid,0);
});

test('new previews default to 10 kW and preserve inverter across scenario and wallbox changes',()=>{const c=new ControlModel();assert.equal(c.view().inverterLimit,10000);c.setInverter(15000);c.reset('winter');c.setWallboxProfile('11');assert.equal(c.view().inverterLimit,15000);assert.equal(c.view().armed,false);});

test('last fraction to 100 percent is credited once to EV meter and SOC',()=>{
 const c=new ControlModel();c.sim.apply({type:'environment',key:'vehicle_soc',value:99.99});c.set('target',100);c.set('mode','man');c.set('phase','3');c.set('current',32);const before=c.sim.plant.meter_kwh;c.start();c.step(60);
 assert.equal(c.view().vehicleSoc,100);assert.equal(c.view().power,0);assert.equal(c.view().status,'Ziel erreicht');assert(Math.abs(c.sim.plant.meter_kwh-before-.006)<1e-8);assert(Math.abs(c.view().energy-.006)<1e-8);
});
