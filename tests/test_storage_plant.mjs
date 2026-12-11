import test from 'node:test';
import assert from 'node:assert/strict';
import {storageStep} from '../frontend/carcharge-storage-plant-v1.mjs';
const base={pvAvailable:8500,house:800,ev:4830,soc:90,inverter:6000,capacity:12,maxSoc:97,chargeLimit:6000,dischargeLimit:6000};
test('independent AC balance and storage energy including losses over 5000 varied cases',()=>{
 let seed=1;const rand=()=>((seed=(seed*1664525+1013904223)>>>0)/4294967296);
 for(let i=0;i<5000;i++){const x={...base,pvAvailable:rand()*20000,house:rand()*5000,ev:rand()*22080,soc:10+rand()*87,inverter:3000+rand()*17000,chargeLimit:rand()*6000,dischargeLimit:rand()*6000},dt=1+rand()*300,r=storageStep(x,dt);
  assert(Math.abs(r.pv+r.battery+r.grid-x.house-x.ev)<1e-8);assert(r.soc>=10&&r.soc<=97);assert(r.pv+Math.max(0,r.battery)<=x.inverter+1e-8);
  const delta=(r.soc-x.soc)/100*x.capacity;const expected=r.battery<0?-r.battery*dt*.95/3600000:-r.battery*dt/.95/3600000;assert(Math.abs(delta-expected)<1e-9);
  if(r.grid<-.001)assert(r.soc>=97-1e-8||-r.battery>=x.chargeLimit-1e-8);
 }
});
test('charge and discharge stop at hard SOC boundaries, no invented energy',()=>{
 let r=storageStep({...base,soc:97},60);assert.equal(r.battery,0);assert.equal(r.soc,97);assert.equal(r.grid,-370);
 r=storageStep({...base,pvAvailable:0,soc:10},60);assert.equal(r.battery,0);assert.equal(r.soc,10);assert.equal(r.grid,5630);
});
test('view recomputation consumes no energy and no negative physical parameters accepted',()=>{
 assert.equal(storageStep(base,0).soc,base.soc);assert.throws(()=>storageStep({...base,capacity:0}));assert.throws(()=>storageStep({...base,soc:98}));
});
