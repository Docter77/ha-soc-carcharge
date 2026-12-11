import {test} from 'node:test';
import assert from 'node:assert/strict';
import {VirtualCharger} from '../frontend/carcharge-simulator-v1.mjs';
const start=(s,mode='pv',target=1)=>s.apply({type:'start',mode,target,current:16,reserve:null});
const step=(s,seconds)=>s.apply({type:'step',seconds});
const env=(s,key,value)=>s.apply({type:'environment',key,value});
test('PV waits, changes current, waits for ACK, starts and meters actual energy',()=>{
 const s=start(new VirtualCharger());step(s,59);assert.equal(s.power,0);step(s,1);
 assert.equal(s.pending.kind,'current');assert.equal(s.plant.current_a,6);step(s,2);assert.equal(s.plant.current_a,10);assert.equal(s.pending.acknowledged,false);assert.equal(s.power,0);
 step(s,3);assert.equal(s.pending.kind,'allow');assert.equal(s.pending.value,true);step(s,5);assert.equal(s.power,6900);assert.equal(s.pending.acknowledged,true);step(s,60);assert(s.delivered>0.1);
});
test('cloud grace stops then requires a new stable surplus',()=>{
 const s=start(new VirtualCharger());step(s,90);env(s,'pv_w',1000);step(s,60);assert.equal(s.power,6900);step(s,20);assert.equal(s.power,0);
 env(s,'pv_w',8000);step(s,60);assert.equal(s.power,0);step(s,30);assert.equal(s.power,6900);
});
test('manual kWh target stops with bounded sampling/transport overshoot',()=>{
 const s=start(new VirtualCharger(),'manual_kwh',0.1);step(s,100);assert.equal(s.power,0);assert(s.delivered>=0.1&&s.delivered<0.125);assert.equal(s.decision.reason,'energy_target_reached');
});
test('measurement loss requests stop without inventing confirmed feedback',()=>{
 const s=start(new VirtualCharger());step(s,90);env(s,'telemetry',false);const stamp=s.feedback.charger.observed_at,energy=s.delivered;
 step(s,160);assert.equal(s.power,0);assert.equal(s.feedback.charger.allowed,true);assert.equal(s.feedback.charger.observed_at,stamp);assert.equal(s.pending.acknowledged,false);assert.equal(s.delivered,energy);
 env(s,'telemetry',true);step(s,5);assert.equal(s.pending.acknowledged,true);assert.equal(s.feedback.charger.allowed,false);assert(s.delivered>energy);
});
test('missing ACK retries are bounded, fault stays latched and STOP preempts START',()=>{
 const s=new VirtualCharger();env(s,'drop_commands',true);start(s);step(s,600);
 assert.equal(s.fault,'ack_timeout');assert.equal(s.power,0);const sends=s.transport.filter(x=>x.kind==='send');assert.equal(sends.length,4);assert(sends.every(x=>x.attempts<=3));step(s,600);assert.equal(s.transport.filter(x=>x.kind==='send').length,4);
});
test('unplug removes delayed START and replug never rearms',()=>{
 const s=new VirtualCharger();env(s,'ack_delay_s',20);start(s,'manual_kwh');step(s,25);assert.equal(s.pending.kind,'allow');s.apply({type:'plug',connected:false});step(s,100);s.apply({type:'plug',connected:true});step(s,100);assert.equal(s.power,0);assert.equal(s.mode,'off');
});
test('STOP cancels queued commands during delay',()=>{
 const s=new VirtualCharger();env(s,'ack_delay_s',20);start(s,'manual_kwh');step(s,25);s.apply({type:'stop'});step(s,60);assert.equal(s.power,0);assert(!s.transport.some(e=>e.kind==='applied'&&e.value===true));
});
test('archive replays complete virtual plant, energy journal and pending commands exactly',()=>{
 const s=start(new VirtualCharger(),'manual_kwh');step(s,200);const r=VirtualCharger.restore(JSON.stringify(s.archive()));assert.deepEqual(r,s);
 r.apply({type:'restart'});assert.equal(r.decision.reason,'restart_reconciliation_required');const before=r.delivered;step(r,10);assert(r.reconciled);assert(r.delivered>before);assert.equal(r.power,11040);
});
test('restart during data outage does not invent reconciliation',()=>{
 const s=start(new VirtualCharger());step(s,90);env(s,'telemetry',false);s.apply({type:'restart'});step(s,20);assert.equal(s.reconciled,false);env(s,'telemetry',true);step(s,5);assert.equal(s.reconciled,true);
});
test('meter reset is not credited and blocks manual charging',()=>{
 const s=start(new VirtualCharger(),'manual_kwh');step(s,100);const before=s.delivered;s.apply({type:'meter_reset'});step(s,150);assert.equal(s.session.fault,'meter_reset_reconcile_required');assert.equal(s.delivered,before);assert.equal(s.power,0);
});
test('battery reserve hysteresis survives restart/replay',()=>{
 const s=new VirtualCharger();s.apply({type:'start',mode:'pv',target:1,current:16,reserve:30});step(s,90);env(s,'soc',30);step(s,20);assert.equal(s.power,0);env(s,'soc',31);step(s,100);s.apply({type:'restart'});step(s,10);assert.equal(s.power,0);env(s,'soc',32);step(s,100);assert.equal(s.power,6900);
});
test('trace and action input budgets are bounded',()=>{
 const s=start(new VirtualCharger());step(s,1800);assert.equal(s.trace.length,256);assert(s.dropped>0);
 assert.throws(()=>s.apply({type:'step',seconds:1801}));assert.throws(()=>s.apply({type:'environment',key:'pv_w',value:Infinity}));assert.throws(()=>s.apply({type:'environment',key:'__proto__',value:0}));assert.throws(()=>s.apply({type:'start',mode:'pv',target:1,current:16,reserve:null}));assert.doesNotThrow(()=>VirtualCharger.restore(s.archive()));
 assert.throws(()=>VirtualCharger.restore({format:'carcharge-virtual-only',version:1,events:[{type:'service',domain:'switch'}]}));assert.throws(()=>VirtualCharger.restore({...s.archive(),url:'anything'}));
});
test('complete 10 kWh session resumes after browser archive and virtual restart',()=>{
 let s=start(new VirtualCharger(),'manual_kwh',10);step(s,1800);const first=s.delivered;assert(first>5&&first<6);
 s=VirtualCharger.restore(s.archive());s.apply({type:'restart'});step(s,1800);
 assert.equal(s.power,0);assert(s.delivered>=10&&s.delivered<10.025);assert.equal(s.decision.reason,'energy_target_reached');
 const final=s.delivered;step(s,1800);assert.equal(s.delivered,final);assert.deepEqual(VirtualCharger.restore(s.archive()),s);
});
test('24 hour ceiling and 512 event ceiling cannot be bypassed by import',()=>{
 const s=new VirtualCharger();for(let i=0;i<48;i++)step(s,1800);assert.equal(s.now,86400);assert.throws(()=>step(s,1));
 assert.throws(()=>VirtualCharger.restore({...s.archive(),events:[...s.events,{type:'step',seconds:1}]}));
 const many=new VirtualCharger();for(let i=0;i<512;i++)env(many,'pv_w',8000);assert.throws(()=>env(many,'pv_w',8000));assert.throws(()=>VirtualCharger.restore({...many.archive(),events:[...many.events,{type:'stop'}]}));
});

