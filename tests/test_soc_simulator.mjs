import {test} from 'node:test';
import assert from 'node:assert/strict';
import {VirtualCharger} from '../frontend/carcharge-simulator-v5.mjs';
import {phaseConfig,phaseMemory,phasePlan} from '../frontend/carcharge-phase-v1.mjs';
const env=(s,key,value)=>s.apply({type:'environment',key,value});
const step=(s,seconds)=>s.apply({type:'step',seconds});
const start=(s,mode='pv',target=80)=>s.apply({type:'start',mode,target,current:16,reserve:30});
test('rules cannot be disabled separately; archive keeps the public mode',()=>{
 const s=new VirtualCharger();assert(s.config.soc_current_enabled);assert.equal(s.config.full_battery_soc_pct,96);
 assert.throws(()=>env(s,'soc_current_enabled',false));assert.throws(()=>env(s,'full_soc',0));
 start(s);step(s,500);const restored=VirtualCharger.restore(s.archive());assert.deepEqual(restored.phaseState,s.phaseState);assert.deepEqual(restored.ruleMemory,s.ruleMemory);
});
test('MAN stops on car SOC, energy is only measurement',()=>{
 const s=new VirtualCharger();env(s,'vehicle_soc',79.9);step(s,20);start(s,'manual_soc');step(s,300);
 assert(s.env.vehicle_soc>=80&&s.env.vehicle_soc<80.02);assert.equal(s.power,0);assert.equal(s.decision.reason,'vehicle_soc_target_reached');
});
test('MAN direct, no SOC source, selected phase and current',()=>{
 const s=new VirtualCharger();env(s,'vehicle_soc_available',false);env(s,'manual_phases',3);start(s,'manual_direct');step(s,180);
 assert.equal(s.plant.phases,3);assert.equal(s.plant.current_a,16);assert.equal(s.power,11040);s.apply({type:'stop'});step(s,10);assert.equal(s.power,0);
});
test('missing configured car SOC holds, never falls back to unlimited mode',()=>{
 const s=new VirtualCharger();start(s,'manual_soc',100);step(s,120);const power=s.power;env(s,'vehicle_soc_signal',false);step(s,1500);
 assert.equal(s.power,power);assert.equal(s.mode,'manual_soc');assert.match(s.decision.reason,/vehicle_soc_invalid_held_notice/);
});
test('sustained surplus and high battery changes 1 to 3 only while current is zero',()=>{
 const s=new VirtualCharger();env(s,'soc',90);step(s,20);start(s);step(s,600);
 assert.equal(s.plant.phases,3);assert(s.transport.some(x=>x.kind==='applied'&&x.command_kind==='phases'));
 assert(s.phaseState.last_switch!==null);assert(s.power>0);
});
test('small PV stays single phase even when simulated surplus is large',()=>{
 const s=new VirtualCharger();env(s,'pv_peak_w',3500);env(s,'soc',96);step(s,20);start(s);step(s,900);assert.equal(s.plant.phases,1);
});
test('two hours missing surplus does not cause phase switch or charge stop',()=>{
 const s=new VirtualCharger();start(s);step(s,180);const before=s.power,phases=s.plant.phases;env(s,'surplus_telemetry',false);for(let i=0;i<4;i++)step(s,1800);
 assert.equal(s.power,before);assert.equal(s.plant.phases,phases);assert.match(s.decision.reason,/_held_notice$/);
});
test('6 minute automatic cooldown; manual bypass still stops and settles',()=>{
 let m={...phaseMemory(),last_switch:100};const x={now:200,phases:1,allowed:true,power_w:1380,feedback_fresh:true,slow_w:8000,soc:96,soc_threshold:75,inputs_fresh:true};
 assert.equal(phasePlan(phaseConfig,m,x)[0].reason,'phase_cooldown');
 let d;[d,m]=phasePlan(phaseConfig,m,{...x,mode:'manual',requested:3});assert.equal(d.action,'stop');
 [d,m]=phasePlan(phaseConfig,m,{...x,now:201,allowed:false,power_w:0});assert.equal(d.reason,'phase_settle');
 [d,m]=phasePlan(phaseConfig,m,{...x,now:206,allowed:false,power_w:0});assert.equal(d.action,'set_phases');
 [d,m]=phasePlan(phaseConfig,m,{...x,now:207,phases:3,allowed:false,power_w:0});assert.equal(d.action,'resume');assert.equal(m.last_switch,207);
});
test('phase timeout and missing feedback never resume',()=>{
 let m={...phaseMemory(),stage:'switching',target:3,started:0};const x={now:60,phases:1,allowed:false,power_w:0,feedback_fresh:true};let d;[d,m]=phasePlan(phaseConfig,m,x);assert.equal(m.stage,'fault');assert.equal(d.action,'hold');assert.equal(phasePlan(phaseConfig,m,{...x,now:100,phases:3})[0].action,'hold');
});

test('virtual full vehicle stops accepting energy',()=>{
 const s=new VirtualCharger();env(s,'vehicle_soc',99.99);start(s,'manual_direct');step(s,120);assert.equal(s.env.vehicle_soc,100);assert.equal(s.power,0);assert(s.delivered<=.00601);
});
