import {VirtualCharger} from './carcharge-simulator-v7.mjs';
import {curve} from './carcharge-target-v2.mjs';

export const WALLBOX_PROFILES=Object.freeze({'3.7':Object.freeze({amps:16,phases:1}),'7.4':Object.freeze({amps:32,phases:1}),'11':Object.freeze({amps:16,phases:3}),'22':Object.freeze({amps:32,phases:3})});

// Isolated preview model. It receives no Home Assistant handle or device address.
export class ControlModel {
 constructor(){this.inverterLimit=10000;this.wallboxProfile='22';this.wallboxLimit=32;this.settings={mode:'auto',phase:'auto',current:16,target:80,houseTarget:70,reserve:30};this.reset('summer');}
 reset(name){
  const cases={summer:{pv_w:8500,house_w:800,soc:90},winter:{pv_w:150,house_w:900,soc:40},cloud:{pv_w:900,house_w:1600,soc:80},full:{pv_w:300,house_w:600,soc:97},no_soc:{pv_w:4500,house_w:700,soc:80,vehicle_soc_available:false},target:{pv_w:8500,house_w:800,soc:90,vehicle_soc:79.9}};
  if(!cases[name])throw Error('Unbekannter Testfall');
  this.sim=new VirtualCharger();this.sim.apply({type:'limits',current:this.wallboxLimit});this.sim.apply({type:'battery_settings',target:this.settings.houseTarget,reserve:this.settings.reserve});this.case=name;this.history=[];
  for(const [key,value] of Object.entries(cases[name]))this.sim.apply({type:'environment',key,value});
  this.sim.apply({type:'environment',key:'inverter_limit_w',value:this.inverterLimit});
  this.sim.apply({type:'storage',capacity:12,maximum:97,charge:6000,discharge:6000});
  this.sim.apply({type:'step',seconds:20});this._configure();this.record();
 }
 setWallboxProfile(key){const profile=WALLBOX_PROFILES[key];if(!profile)throw Error('Unbekannte Wallboxleistung');this.wallboxProfile=key;this.wallboxLimit=profile.amps;this.settings.current=Math.min(this.settings.current,profile.amps);if(profile.phases===1)this.settings.phase='1';this.reset(this.case);}
 setWallboxLimit(limit){if(![16,32].includes(limit))throw Error('Wallboxgrenze 16 oder 32 A');this.setWallboxProfile(limit===16?'11':'22');}
 setInverter(value){if(![6000,10000,15000,20000].includes(value))throw Error('Ungültiges Wechselrichterprofil');this.sim.apply({type:'environment',key:'inverter_limit_w',value});this.inverterLimit=value;this.record();}
 setBattery(target,reserve){this.sim.apply({type:'battery_settings',target,reserve});this.settings.houseTarget=target;this.settings.reserve=reserve;this.record();}
 get mode(){return this.settings.mode==='auto'?'pv':this.sim.env.vehicle_soc_available?'manual_soc':'manual_direct';}
 _configure(){this.sim.apply({type:'configure',mode:this.mode,target:this.settings.target,current:this.settings.current,phase:WALLBOX_PROFILES[this.wallboxProfile].phases===1?'1':this.settings.phase});}
 set(key,value){
  if(key==='phase'&&value==='3'&&WALLBOX_PROFILES[this.wallboxProfile].phases===1)throw Error('Diese Wallbox ist einphasig');
  if(key==='mode'&&!['auto','man'].includes(value)||key==='phase'&&!['auto','1','3'].includes(value)||key==='current'&&(!Number.isInteger(value)||value<6||value>this.wallboxLimit)||key==='target'&&(!Number.isInteger(value)||value<10||value>100||value%10!==0)||!['mode','phase','current','target'].includes(key))throw Error('Ungültige Vorgabe');
  this.settings={...this.settings,[key]:value};this._configure();this.record();
 }
 start(){this._configure();this.sim.apply({type:'start',mode:this.mode,target:this.settings.target,current:this.settings.current,reserve:this.sim.config.reserve_pct});this.record();}
 stop(){this.sim.apply({type:'stop'});this.record();}
 step(seconds){
  if(![10,60,300,600].includes(seconds))throw Error('Ungültiger Zeitschritt');
  const before=this.sim.now;this.sim.apply({type:'step',seconds});
  for(const item of this.sim.trace){const s=item.snapshot;if(s.now<=before||s.now%10!==0)continue;const c=s.charger;this.history.push({at:s.now,power:c.allowed?c.current_a*c.voltage_sum_v:0,pv:s.pv_power_w?.value??0,soc:s.vehicle_soc?.value??null});}
  this.record();this.history=this.history.slice(-180);
 }
 record(){const s=this.sim;this.history.push({at:s.now,power:s.power,pv:s.acBalance?.pv??s.env.pv_w,soc:s.env.vehicle_soc});if(this.history.length>180)this.history.shift();}
 view(){
  const s=this.sim,p=s.plant,mem=s.ruleMemory;
  const switching=s.phaseState.stage!=='steady',on=s.power>0,reason=s.decision.reason;
  const targetReached=reason==='vehicle_soc_target_reached';
  const stopping=s.mode==='off'&&p.allowed;
  const status=s.fault||s.phaseState.stage==='fault'?'Störung':stopping?'Stoppt':switching?'Phasenwechsel':targetReached?'Ziel erreicht':s.mode==='off'?'Gestoppt':on?(reason==='soc_target_hold_minimum'?'HOLD · Mindeststrom':'Lädt'):'Wartet';
  const messages={disabled:'Bereit, wenn du starten möchtest.',battery_reserve:'Die Hausbatterie liegt an ihrer Reservegrenze.',vehicle_soc_target_reached:'Das eingestellte Auto-Ziel ist erreicht.',qualifying_surplus:'Der Überschuss wird auf Stabilität geprüft.',insufficient_surplus:'Warten auf genügend Überschuss.',surplus_shortage:'Zu wenig Überschuss für eine weitere Ladung.',soc_target_hold_minimum:'Hausbatterie schützen: laufende Ladung mit Mindeststrom.',charging:'Ladestrom folgt dem verfügbaren Überschuss.',charging_full_battery:'Hausbatterie voll: Laden bleibt freigegeben.',full_battery_minimum:'Hausbatterie voll: Mindestladung, bei Bedarf mit Netzbezug.',manual_charging:'Manuelles Laden mit deiner Stromvorgabe.',manual_ready:'Manuelle Ladung wird freigegeben.',current_stabilizing:'Neue Stromvorgabe wird beruhigt übernommen.',current_target:'Ladestrom wird angepasst.',ready:'Ladefreigabe wird bestätigt.',physical_power_limit:'Das Leistungsbudget reicht noch nicht für die Mindestladung.',unplugged:'Bitte ein Fahrzeug verbinden.'};
  let detail=messages[reason]||(on?(this.settings.mode==='man'?'Manuelles Laden mit deiner Stromvorgabe.':'Automatische Regelung über die Hausbatterie-SOC-Kurven.'):'Ladebedingungen werden geprüft.');
  if(reason==='qualifying_surplus')detail=`Überschuss stabilisieren · noch ${Math.max(0,Math.ceil((mem.qualifies_since??s.now)+s.config.start_delay_s-s.now))} s Simulationszeit.`;
  if(on&&this.settings.mode==='man'&&reason==='charging')detail='Manuelles Laden mit deiner Stromvorgabe.';
  if(reason.includes('_held'))detail='Messwerte fehlen: letzter gültiger Zustand bleibt erhalten.';
  if(switching)detail='Stoppen → Stromfreiheit bestätigen → Phasen wechseln → Laden fortsetzen.';
  if(s.phaseState.stage==='fault')detail='Phasenwechsel nicht bestätigt. Kein automatischer Wiederanlauf.';
  if(stopping)detail='Stopp angefordert · Rückmeldung wird abgewartet.';
  const batteryCurve=curve(s.env.soc,s.config.target_soc_pct,s.config.target_offset_pct,s.config.battery_min_soc_pct,s.config.battery_max_soc_pct,s.config.curve_scale,s.config.battery_charge_limit_w);
  const pv=s.acBalance?.pv??s.env.pv_w,battery=s.env.battery_discharge_w,grid=s.env.house_w+s.power-pv-battery;
  const inverterBudget=Math.max(0,s.config.inverter_ac_limit_w-s.env.house_w-s.config.margin_w),inverterAmps=Math.floor(inverterBudget/p.voltage_sum_v);
  if(on&&this.settings.mode==='auto'&&p.current_a>=inverterAmps&&inverterAmps<this.settings.current)detail=`Wechselrichtergrenze ${s.config.inverter_ac_limit_w/1000} kW · nach Hausverbrauch und Puffer maximal ${inverterAmps} A bei ${p.phases} PH.`;
  return {wallboxProfile:this.wallboxProfile,maxPhases:WALLBOX_PROFILES[this.wallboxProfile].phases,status,detail,reason,on,switching,stopping,armed:s.mode!=='off',power:s.power,maxCurrent:Math.min(p.hardware_limit_a,p.cable_limit_a),current:p.current_a,phases:p.phases,vehicleSoc:s.env.vehicle_soc_available?s.env.vehicle_soc:null,target:this.settings.target,reserve:s.config.reserve_pct,batterySoc:s.env.soc,batteryTarget:batteryCurve.target_effective_pct,batteryTargetBase:s.config.target_soc_pct,batteryOffset:s.config.target_offset_pct,pv,pvAvailable:s.env.pv_w,curtailed:s.acBalance?.curtailed??0,batteryMaximum:s.storage?.maximum??100,inverterLimit:s.config.inverter_ac_limit_w,batteryCapacity:s.storage?.capacity??null,house:s.env.house_w,battery,grid,energy:s.delivered,elapsed:s.now,fast:mem.surplus_fast_w,slow:mem.surplus_slow_w,phaseReason:s.phaseDecision.reason,phaseSince:s.phaseState.since,canStart:s.mode==='off'&&!p.allowed&&!s.queue.length&&(!s.pending||s.pending.acknowledged),history:this.history};
 }
}
