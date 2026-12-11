// Reproducible, offline stress runner for the exact Bedienung preview engine.
// Public simulator events only; bounded archives and 24-hour limit stay enabled.
import fs from 'node:fs';
import path from 'node:path';
import assert from 'node:assert/strict';
import {ControlModel} from '../frontend/carcharge-control-model-v1.mjs';
const out=path.resolve(process.argv[2]??'control-scenario-results');fs.mkdirSync(out,{recursive:true});
const days=[
 {name:'summer_clear_empty_car',peak:10000,wr:10000,soc:60,car:8,sun:[5,21],weather:'clear'},
 {name:'summer_clouds_both_low',peak:10000,wr:10000,soc:22,car:8,sun:[5,21],weather:'clouds'},
 {name:'winter_clear_both_low',peak:8000,wr:10000,soc:22,car:10,sun:[8,16],weather:'clear'},
 {name:'winter_dark',peak:8000,wr:10000,soc:35,car:10,sun:[8.5,15.5],weather:'dark'},
 {name:'small_pv_3kw',peak:3000,wr:6000,soc:60,car:10,sun:[6,20],weather:'clouds',capacity:5},
 {name:'medium_pv_6kw',peak:6000,wr:6000,soc:50,car:20,sun:[6,20],weather:'clear'},
 {name:'large_pv_16kw',peak:16000,wr:15000,soc:40,car:8,sun:[5,21],weather:'clouds',capacity:20},
 {name:'large_pv_22kw',peak:22000,wr:20000,soc:40,car:8,sun:[5,21],weather:'clear',capacity:20,current:32},
 {name:'full_battery_empty_car',peak:10000,wr:10000,soc:97,car:5,sun:[5,21],weather:'clear'},
 {name:'nearly_full_car',peak:10000,wr:10000,soc:92,car:79.9,sun:[5,21],weather:'clear'},
 {name:'two_hour_data_gap',peak:10000,wr:10000,soc:80,car:8,sun:[5,21],weather:'clouds',gap:[11,13]},
 {name:'winter_manual_22kw',peak:8000,wr:10000,soc:60,car:10,sun:[8,16],weather:'dark',mode:'man',current:32,phase:'3'},
];
const shorts=[
 {name:'fast_clouds_92',soc:92,car:8,pattern:'clouds'},
 {name:'fast_clouds_31',soc:31,car:8,pattern:'clouds'},
 {name:'cooking_spueli_wama',soc:92,car:8,pattern:'loads'},
 {name:'phase_threshold',soc:78,car:8,pattern:'threshold'},
 {name:'target_threshold',soc:70,car:8,pattern:'threshold'},
 {name:'reserve_dark',soc:30.2,car:8,pattern:'dark'},
 {name:'vehicle_target',soc:92,car:79.9,pattern:'loads'},
 {name:'vehicle_100_manual',soc:92,car:99.99,pattern:'loads',mode:'man',target:100},
];
function rng(seed){let n=seed;return()=>{n=(Math.imul(n,1664525)+1013904223)>>>0;return n/4294967296;};}
function run(d,seed,short=false){
 const random=rng(seed),c=new ControlModel();c.setInverter(d.wr??10000);c.set('current',d.current??16);c.set('target',d.target??80);c.set('mode',d.mode??'auto');c.set('phase',d.phase??'auto');
 const s=c.sim,event=(key,value)=>s.apply({type:'environment',key,value});
 event('soc',d.soc);event('vehicle_soc',d.car);event('pv_peak_w',d.peak??10000);
 s.apply({type:'storage',capacity:d.capacity??12,maximum:97,charge:6000,discharge:6000});
 event('pv_w',short?8500:0);event('house_w',400);s.apply({type:'step',seconds:20});c.start();
 const start=s.now,initialSoc=s.env.soc,initialCar=s.env.vehicle_soc,initialMeter=s.plant.meter_kwh;
 const energy={pv:0,house:0,ev:0,import:0,export:0,charge:0,discharge:0,curtailed:0};
 let seconds=0,minSoc=initialSoc,maxSoc=initialSoc,maxAmps=0,lastPhase=null,changes=0,starts=0,stops=0,held=0,peakImport=0;
 const commands=[],samples=[],reasons={};
 const origBalance=s._balance.bind(s),origLog=s._log.bind(s);
 s._balance=dt=>{const ev=s.power,house=s.env.house_w,before=s.env.soc;origBalance(dt);if(dt!==1)return;
  const b=s.acBalance,ctx=`${d.name}/${seed} t=${s.now}`;seconds++;
  assert(Math.abs(b.pv+b.battery+b.grid-house-ev)<1e-6,'power balance '+ctx);
  assert(b.soc>=10-1e-8&&b.soc<=97+1e-8,'SOC boundaries '+ctx);
  assert(b.pv+Math.max(0,b.battery)<=s.env.inverter_limit_w+1e-6,'inverter output '+ctx);
  assert(s.plant.current_a<=s.plant.hardware_limit_a&&s.plant.current_a<=s.plant.cable_limit_a,'hardware current '+ctx);
  if(ev>0)assert(s.plant.current_a>=6&&s.plant.current_a<=c.settings.current,'requested current '+ctx);
  if(b.grid < -1e-4)assert(b.soc>96.999||-b.battery>=s.storage.charge-1e-6,'avoidable export '+ctx);
  const stored=(b.soc-before)/100*s.storage.capacity;
  assert(Math.abs(stored-b.stored_delta_kwh)<1e-10,'storage energy '+ctx);
  energy.pv+=b.pv/3600000;energy.house+=house/3600000;energy.ev+=ev/3600000;energy.import+=Math.max(0,b.grid)/3600000;energy.export+=Math.max(0,-b.grid)/3600000;energy.charge+=Math.max(0,-b.battery)/3600000;energy.discharge+=Math.max(0,b.battery)/3600000;energy.curtailed+=b.curtailed/3600000;
  minSoc=Math.min(minSoc,b.soc);maxSoc=Math.max(maxSoc,b.soc);maxAmps=Math.max(maxAmps,ev? s.plant.current_a:0);peakImport=Math.max(peakImport,b.grid);
  if(s.now%60===0){reasons[s.decision.reason]=(reasons[s.decision.reason]??0)+1;samples.push({t:s.now,pv:b.pv,house,ev,battery:b.battery,grid:b.grid,soc:b.soc,car:s.env.vehicle_soc,phases:s.plant.phases,amps:ev?s.plant.current_a:0,reason:s.decision.reason,stage:s.phaseState.stage});}
  if(s.ruleMemory.power_missing_since!==null){held++;assert(!s.decision.reason.endsWith('_stop_unconfirmed'),'data gap stop '+ctx);}
 };
 s._log=(kind,details)=>{if(kind==='applied'){
  commands.push({t:s.now,...details});
  if(details.kind==='phases'){assert.equal(s.plant.allowed,false,'phase changed under load');assert.equal(s.power,0);if(lastPhase!==null&&c.settings.phase==='auto')assert(s.now-lastPhase>=360,'automatic phase cooldown');lastPhase=s.now;changes++;}
  if(details.kind==='allow'){if(details.value)starts++;else stops++;}
 }origLog(kind,details);};
 const finish=short?start+2700:86400,step=short?20:600;
 while(s.now<finish){const h=s.now/3600,t=s.now-start;let pv,house;
  if(short){
   pv=d.pattern==='clouds'?(Math.floor(t/40)%2?700:9000):d.pattern==='threshold'?(Math.floor(t/60)%2?4700:5600):d.pattern==='dark'?100:8500;
   house=d.pattern==='loads'?400+[0,2200,4000,5800,1800,0][Math.floor(t/120)%6]:500+Math.round(random()*200);
  }else{
   const daylight=Math.max(0,Math.sin(Math.PI*(h-d.sun[0])/(d.sun[1]-d.sun[0]))),lit=h>=d.sun[0]&&h<=d.sun[1];
   const weather=d.weather==='clouds'?.15+.85*random():d.weather==='dark'?.04+.09*random():.9+.1*random();pv=lit?Math.round(d.peak*daylight*weather):0;
   house=300+Math.round(random()*150)+(h>=12&&h<12.5||h>=18&&h<18.5?2200:0)+(h>=12.1&&h<12.5||h>=13&&h<13.3?1800:0)+(h>=11.5&&h<12?2000:h>=12&&h<13?350:0)+(h>=7.5&&h<7.7||h>=16&&h<16.2?1800:0);
  }
  event('pv_w',pv);event('house_w',house);
  if(d.gap){const enabled=!(h>=d.gap[0]&&h<d.gap[1]);if(enabled!==s.env.surplus_telemetry)event('surplus_telemetry',enabled);}
  s.apply({type:'step',seconds:Math.min(step,finish-s.now)});
  assert.equal(s.fault,null,'transport fault');assert.notEqual(s.phaseState.stage,'fault','phase fault');assert.equal(s.session.fault,null,'meter fault');
 }
 assert(Math.abs(energy.ev-(s.plant.meter_kwh-initialMeter))<1e-6,'EV meter integral');
 assert(Math.abs(energy.ev-(s.env.vehicle_soc-initialCar)/100*s.env.vehicle_capacity_kwh)<1e-6,'EV SOC integral');
 assert(Math.abs(energy.charge*.95-energy.discharge/.95-(s.env.soc-initialSoc)/100*s.storage.capacity)<1e-6,'storage daily energy');
 assert(Math.abs(energy.pv+energy.import+energy.discharge-energy.house-energy.ev-energy.charge-energy.export)<1e-6,'daily energy');
 assert(s.env.vehicle_soc<=(d.target??80)+.15,'vehicle target overshoot');
 if(d.peak===3000)assert.equal(changes,0,'small PV stays one phase');
 if(d.gap)assert(held>0,'outage covered');
 assert(starts<40,'excessive starts');
 if(!short&&d.name==='summer_clear_empty_car')assert(energy.ev>15,'sunny-day charging');
 if(short&&d.name==='reserve_dark')assert(energy.ev<.03,'reserve protection');
 const result={name:d.name,seed,passed:true,hours:seconds/3600,energy:Object.fromEntries(Object.entries(energy).map(([k,v])=>[k,+v.toFixed(5)])),initialSoc,finalSoc:s.env.soc,minSoc,maxSoc,initialCar,finalCar:s.env.vehicle_soc,maxAmps,starts,stops,phaseChanges:changes,heldSeconds:held,peakImportW:peakImport,reasons,actions:s.events.length};
 const stem=`${d.name}-${seed}`;fs.writeFileSync(path.join(out,stem+'.json'),JSON.stringify({result,commands,samples},null,2));fs.writeFileSync(path.join(out,stem+'-replay.json'),JSON.stringify(s.archive()));return result;
}
const results=[];for(const d of days)for(const seed of [1,17]){try{results.push(run(d,seed));}catch(e){results.push({name:d.name,seed,passed:false,error:e.message});}console.log(JSON.stringify(results.at(-1)));}
for(const d of shorts){try{results.push(run(d,7,true));}catch(e){results.push({name:d.name,seed:7,passed:false,error:e.message});}console.log(JSON.stringify(results.at(-1)));}
const summary={passed:results.every(x=>x.passed),cases:results.length,virtualHours:results.reduce((a,x)=>a+(x.hours??0),0),limitations:['Synthetic shared-AC plant; no RCT-specific DC topology','No thermal limits, charging taper or forecast accuracy model','Historical Python runner remains a separate policy test'],results};fs.writeFileSync(path.join(out,'summary.json'),JSON.stringify(summary,null,2));console.log(JSON.stringify({passed:summary.passed,cases:summary.cases,virtualHours:summary.virtualHours}));if(!summary.passed)process.exitCode=1;
