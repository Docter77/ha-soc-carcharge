import test from 'node:test';
import assert from 'node:assert/strict';
import {currentTarget,socStages} from '../frontend/carcharge-target-v3.mjs';
import {currentTarget as oldTarget} from '../frontend/carcharge-target-v2.mjs';
import {ControlModel} from '../frontend/carcharge-control-model-v1.mjs';
const stages=socStages(70,0,10,97);
function amps(soc,phases=3,extra={}){const {base=10,limit=32,wr=30000,pv=25000,house=800,bat=6000}=extra;return currentTarget(base*230*phases,soc,stages,phases,230*phases,6,limit,32,32,pv,house,wr,bat,200)[0];}
test('same SOC amp adaptation on one and three phases',()=>{
 for(const soc of [40,75,75.01,80,85,90,92,94.99,95,97])assert.equal(amps(soc,1),amps(soc,3));
 assert.equal(amps(75),9);assert.equal(amps(85),11);assert.equal(amps(92),13);assert.equal(amps(95),32);
});
test('one phase remains exactly unchanged over 10001 SOC points',()=>{
 for(let i=0;i<=10000;i++){const args=[3500,i/100,stages,1,230,6,32,32,32,8500,800,10000,6000,200];assert.deepEqual(currentTarget(...args),oldTarget(...args));}
});
test('screenshot: 92 percent reaches 13 A within shared 10 kW ceiling',()=>{
 const args=[7700,92,stages,3,690,6,16,16,16,8500,800,10000,6000,200];
 assert.equal(oldTarget(...args)[0],12);assert.deepEqual(currentTarget(...args),[13,9000]);
 for(const soc of [92,94.99,95,97]){args[1]=soc;assert.equal(currentTarget(...args)[0],13);}
});
test('large and small PV, charger/user limits and unavailable battery budget',()=>{
 assert.equal(amps(95,3,{wr:6000,pv:6000}),7);
 assert.equal(amps(95,3,{wr:15000,pv:15000,limit:16}),16);
 assert.equal(amps(95,3,{wr:20000,pv:20000}),27);
 assert.equal(amps(95,3,{wr:30000,pv:30000}),32);
 assert.equal(amps(95,3,{wr:10000,pv:8500,bat:0}),10);
 assert.equal(amps(95,3,{wr:10000,pv:8500,limit:8}),8);
 assert.equal(amps(95,3,{wr:3000,pv:3000}),0);
});
test('exact Bedienung simulator settles at 13 A and no grid import in screenshot scenario',()=>{
 const m=new ControlModel();m.sim.apply({type:'environment',key:'soc',value:92});m.set('phase','3');m.start();m.step(300);
 const v=m.view();assert.equal(v.current,13);assert.equal(v.power,8970);assert.equal(v.grid,0);assert.ok(v.battery>1000);assert.equal(v.inverterLimit,10000);
});
test('SOC jitter cannot bypass current stabilization',()=>{
 const m=new ControlModel();m.setInverter(20000);m.sim.apply({type:'environment',key:'pv_w',value:12000});m.sim.apply({type:'environment',key:'soc',value:92});m.set('phase','3');m.start();m.step(300);
 const initial=m.view().current;
 for(let i=0;i<12;i++){m.sim.apply({type:'environment',key:'soc',value:i%2?94.99:95.01});m.step(10);}
 assert.equal(m.view().current,initial);
});
