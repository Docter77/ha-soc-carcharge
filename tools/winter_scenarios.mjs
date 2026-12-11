// Finite offline acceptance scenarios. Only VirtualCharger; no HA client/network.
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import {VirtualCharger} from '../frontend/carcharge-simulator-v1.mjs';

const out=path.resolve(process.argv[2]??'winter-results');fs.mkdirSync(out,{recursive:true});
const results=[];
function run(name,scenario){
 const s=new VirtualCharger(),records=[],samples=[],commands=[];
 const original=s._evaluate,log=s._log;
 let seen=0;
 s._evaluate=function(){original.call(this);const count=this.dropped+this.trace.length;if(count>seen){records.push(...this.trace.slice(-(count-seen)));seen=count;}if(this.now%20===0){const sample={t:this.now,soc:this.env.soc,pv:this.env.pv_w,house:this.env.house_w,watts:this.power,amps:this.plant.current_a,allowed:this.plant.allowed,full:this.ruleMemory.full_battery_active,reason:this.decision.reason};if(samples.at(-1)?.t===this.now)samples[samples.length-1]=sample;else samples.push(sample);}};
 s._log=function(kind,details){log.call(this,kind,details);if(kind==='send')commands.push({t:this.now,...details});};
 const env=(key,value)=>s.apply({type:'environment',key,value});
 const step=seconds=>{while(seconds>0){const chunk=Math.min(1800,seconds);s.apply({type:'step',seconds:chunk});seconds-=chunk;}};
 const start=(mode='pv',target=10,reserve=null)=>s.apply({type:'start',mode,target,current:16,reserve});
 scenario({s,env,step,start,commands});
 delete s._evaluate;delete s._log;
 const restored=VirtualCharger.restore(s.archive());
 for(const key of ['now','plant','ruleMemory','decision','session','config','queue','pending','fault'])assert.deepEqual(restored[key],s[key],`${name}: restored ${key}`);
 const row={name,seconds:s.now,kwh:s.delivered,final_power_w:s.power,reason:s.decision.reason,
   starts:commands.filter(x=>x.kind==='allow'&&x.value===true).length,
   stops:commands.filter(x=>x.kind==='allow'&&x.value===false).length,
   current_changes:commands.filter(x=>x.kind==='current').length,records:records.length,archive_replay_exact:true};
 fs.writeFileSync(path.join(out,name+'.json'),JSON.stringify({summary:row,archive:s.archive(),samples,commands,records}));
 results.push(row);
}

run('pv_day_6h',({s,env,step,start})=>{
 env('pv_w',1000);step(20);start();step(1780);assert.equal(s.power,0);
 env('pv_w',8000);step(3600);assert(s.power>0);
 env('house_w',5000);step(1200);assert.equal(s.power,0);
 env('house_w',800);step(2400);assert(s.power>0);
 env('surplus_telemetry',false);step(1200);assert(s.power>0);assert(s.decision.reason.endsWith('_notice'));
 env('surplus_telemetry',true);step(2400);assert(s.power>0);
 env('pv_w',6000);step(3600);assert(s.power>0);
 env('pv_w',1000);step(1800);assert.equal(s.power,0);
 env('pv_w',0);step(3600);assert.equal(s.power,0);assert(s.delivered>15);
});

run('full_battery_96_94',({s,env,step,start,commands})=>{
 env('full_soc',96);env('pv_w',0);env('soc',96);step(20);start('pv',10,35);step(100);
 assert.equal(s.power,4140);assert(s.ruleMemory.full_battery_active);
 const initialStops=commands.filter(x=>x.kind==='allow'&&x.value===false).length;
 for(let i=0;i<60;i++){env('soc',i%2?95.99:96.01);step(20);assert.equal(s.power,4140);}
 assert.equal(commands.filter(x=>x.kind==='allow'&&x.value===false).length,initialStops);
 env('soc',94.01);step(100);assert.equal(s.power,4140);
 env('soc',94);step(120);assert.equal(s.power,0);assert(!s.ruleMemory.full_battery_active);
 for(let i=0;i<30;i++){env('soc',i%2?93.99:94.01);step(20);assert.equal(s.power,0);}
 env('soc',96);step(120);assert.equal(s.power,4140);
 s.apply({type:'stop'});step(20);assert.equal(s.power,0);
});

run('rct_outage_2h',({s,env,step,start,commands})=>{
 start('pv',10,35);step(120);const p=s.power;assert(p>0);
 const marker=commands.length;env('surplus_telemetry',false);step(7200);
 assert.equal(s.power,p);assert(s.decision.reason.endsWith('_notice'));
 assert(!commands.slice(marker).some(x=>x.kind==='allow'&&x.value===false));
 env('surplus_telemetry',true);step(60);assert.equal(s.power,p);
 s.apply({type:'stop'});step(20);assert.equal(s.power,0);
});

run('current_wobble_20s',({s,env,step,start,commands})=>{
 start();step(120);assert.equal(s.plant.current_a,10);
 const marker=commands.length;
 for(let i=0;i<90;i++){env('pv_w',i%2?7900:8600);step(20);assert.equal(s.plant.current_a,10);}
 assert(!commands.slice(marker).some(x=>x.kind==='current'));
 env('pv_w',8600);step(100);assert.equal(s.plant.current_a,11);
 s.apply({type:'stop'});step(20);
});

run('reserve_35_37',({s,env,step,start,commands})=>{
 env('soc',34);step(20);start('pv',10,35);step(120);assert.equal(s.power,0);
 for(let i=0;i<60;i++){env('soc',i%2?34.99:36.99);step(20);assert.equal(s.power,0);}
 env('soc',37);step(120);assert(s.power>0);
 const marker=commands.length;
 for(let i=0;i<60;i++){env('soc',i%2?36.99:37.01);step(20);assert(s.power>0);}
 assert(!commands.slice(marker).some(x=>x.kind==='allow'&&x.value===false));
 env('soc',35);step(40);assert.equal(s.power,0);
});

run('manual_10kwh_rct_gap',({s,env,step,start})=>{
 start('manual_kwh',10,35);step(600);assert(s.power>0);
 env('surplus_telemetry',false);step(1800);assert(s.power>0);
 s.apply({type:'restart'});step(1200);assert.equal(s.power,0);
 assert(s.delivered>=10&&s.delivered<10.025);assert.equal(s.decision.reason,'energy_target_reached');
});

fs.writeFileSync(path.join(out,'summary.json'),JSON.stringify(results,null,2));
console.log(JSON.stringify(results,null,2));
