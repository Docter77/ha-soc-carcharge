import {test} from 'node:test';
import assert from 'node:assert/strict';
import {VirtualCharger} from '../frontend/carcharge-simulator-v3.mjs';
const env=(s,key,value)=>s.apply({type:'environment',key,value});
const step=(s,seconds)=>s.apply({type:'step',seconds});
const start=(s,mode='pv',target=10)=>s.apply({type:'start',mode,target,current:16,reserve:null});

test('MAN completes 10 kWh and survives archive/virtual restart',()=>{
 let s=start(new VirtualCharger(),'manual_kwh');step(s,1800);s=VirtualCharger.restore(s.archive());s.apply({type:'restart'});
 for(let i=0;i<5;i++)step(s,600);
 assert(s.delivered>=10&&s.delivered<10.05);assert.equal(s.power,0);assert.equal(s.decision.reason,'energy_target_reached');
});
test('Target, offset, filters and current policy survive archive without a device',()=>{
 const s=new VirtualCharger();env(s,'target_enabled',true);env(s,'soc_current_enabled',true);env(s,'surplus_slow_tau_s',90);env(s,'surplus_fast_tau_s',20);env(s,'target_offset_pct',-7);env(s,'soc',96);step(s,20);start(s);step(s,600);
 const restored=VirtualCharger.restore(s.archive());assert.deepEqual(restored.config,s.config);assert.deepEqual(restored.ruleMemory,s.ruleMemory);assert(s.power>0);assert(s.power<=6000);
});
test('Two hour missing surplus holds; fresh recovery re-primes both filters',()=>{
 const s=new VirtualCharger();env(s,'target_enabled',true);env(s,'surplus_slow_tau_s',90);env(s,'surplus_fast_tau_s',20);start(s);step(s,180);const before=s.power;
 env(s,'surplus_telemetry',false);for(let i=0;i<4;i++)step(s,1800);assert.equal(s.power,before);assert.match(s.decision.reason,/_held_notice$/);
 env(s,'pv_w',800);env(s,'surplus_telemetry',true);step(s,20);assert.equal(s.ruleMemory.surplus_fast_w,0);assert.equal(s.ruleMemory.surplus_slow_w,0);
});
