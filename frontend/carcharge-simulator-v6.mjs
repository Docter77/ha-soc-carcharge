import {storageStep} from './carcharge-storage-plant-v1.mjs';
import {phaseConfig,phaseMemory,phasePlan} from './carcharge-phase-v1.mjs';
import {curve,smooth,surplus,socStages,currentTarget} from './carcharge-target-v2.mjs';
/* Pure virtual plant. No HA object, transport, device address or wall clock.

 * evaluate mirrors carcharge_core/policy.py; parity is tested against Python.

 * This module can only change its own in-memory virtual wallbox. */

export const DEFAULT_CONFIG = Object.freeze({max_current_a:16,min_current_a:6,margin_w:200,start_delay_s:60,stop_delay_s:60,data_grace_s:120,power_max_age_s:60,charger_max_age_s:20,power_max_skew_s:10,reserve_pct:null,reserve_restart_gap_pct:2,full_battery_soc_pct:null,full_battery_release_gap_pct:2,current_change_delay_s:0,"soc_current_enabled": false, "one_phase_max_current_a": 16, "three_phase_max_current_a": 16, "inverter_ac_limit_w": 6000, "battery_discharge_limit_w": 0, "pv_power_is_dc": false, "pv_conversion_efficiency": 1,"target_enabled": false, "target_soc_pct": 70, "target_offset_pct": 0, "battery_min_soc_pct": 10, "battery_max_soc_pct": 100, "curve_scale": 1, "battery_charge_limit_w": 6000, "target_max_age_s": 900, "surplus_fast_tau_s": 0, "surplus_slow_tau_s": 0, "battery_power_is_dc": false, "battery_conversion_efficiency": 1});

export const memory = () => ({last_now:null,mode:null,qualifies_since:null,shortage_since:null,invalid_since:null,reserve_blocked:false,clock_fault:false,last_available_w:null,last_power_at:null,power_missing_since:null,full_battery_active:false,current_target_a:null,current_target_since:null,surplus_raw_w:null,surplus_fast_w:null,surplus_slow_w:null,surplus_sample_at:null,pv_on_w:null,pv_off_w:null,effective_target_pct:null,current_stage_start_pct:null,current_stage_mid_pct:null,current_stage_full_pct:null,physical_budget_w:null});

const finite = x => typeof x === 'number' && Number.isFinite(x);

const bool = x => typeof x === 'boolean';

const integer = (x,lo,hi) => Number.isInteger(x) && x>=lo && x<=hi;

const copy = x => structuredClone(x);

const valid = (r,now,age,lo,hi) => !!r && finite(r.value) && r.value>=lo && r.value<=hi && finite(r.observed_at) && r.observed_at>=0 && now-r.observed_at>=0 && now-r.observed_at<=age && r.restored===false;

export function evaluate(cfg,s,old=memory()) {

  if(old.clock_fault || !finite(s.now) || s.now<0 || old.last_now!==null && s.now<old.last_now)

    return [{action:'blocked',reason:'clock_invalid_reconcile_required',current_a:null,available_w:null,next_check_at:null},{...memory(),clock_fault:true}];

  const m={...old,last_now:s.now,mode:s.mode};

  if(old.mode!==s.mode){m.qualifies_since=null;m.shortage_since=null;m.last_available_w=null;m.last_power_at=null;m.power_missing_since=null;m.surplus_raw_w=null;m.surplus_fast_w=null;m.surplus_slow_w=null;m.surplus_sample_at=null;m.pv_on_w=null;m.pv_off_w=null;m.effective_target_pct=null;m.current_stage_start_pct=null;m.current_stage_mid_pct=null;m.current_stage_full_pct=null;m.physical_budget_w=null;m.full_battery_active=false;m.current_target_a=null;m.current_target_since=null;}

  const result=(action,reason,current_a=null,available_w=null,next_check_at=null)=>[{action,reason,current_a,available_w,next_check_at},m];

  const stop=reason=>{m.qualifies_since=null;m.shortage_since=null;m.current_target_a=null;m.current_target_since=null;return result(s.owner==='carcharge'?'stop':'blocked',reason);};

  const block=reason=>{m.qualifies_since=null;m.shortage_since=null;m.invalid_since=null;m.current_target_a=null;m.current_target_since=null;return result('blocked',reason);};

  const invalid=reason=>{m.invalid_since=m.invalid_since??s.now;m.qualifies_since=null;m.shortage_since=null;m.current_target_a=null;m.current_target_since=null;const due=m.invalid_since+cfg.data_grace_s;return s.owner==='carcharge'&&s.now>=due?result('stop',reason+'_stop_unconfirmed'):result('blocked',reason,null,null,s.owner==='carcharge'?due:null);};

  const hold=reason=>{

    m.power_missing_since=m.power_missing_since??s.now;m.invalid_since=null;m.qualifies_since=null;m.shortage_since=null;m.current_target_a=null;m.current_target_since=null;

    const due=(m.last_power_at??m.power_missing_since)+cfg.data_grace_s,notice=s.now>=due;

    const cap=Math.min(cfg.max_current_a,s.charger.cable_limit_a,s.charger.hardware_limit_a);

    if(s.charger.allowed&&s.charger.current_a>cap)return result('set_current','hardware_limit',cap,m.last_available_w,notice?null:due);

    return result('unchanged',reason+(notice?'_held_notice':'_held'),null,m.last_available_w,notice?null:due);

  };

  if(!['none','carcharge','external'].includes(s.owner))return block('ownership_unknown');

  if(s.owner==='external')return block('external_owner');

  if(s.reconciled!==true)return block('restart_reconciliation_required');

  if(s.restore_pending!==false)return block('restore_pending');

  if(!bool(s.has_battery))return block('battery_configuration_unknown');

  if(!['off','pv','manual_kwh','manual_soc','manual_direct'].includes(s.mode))return stop('mode_invalid');

  if(s.mode==='off')return stop('disabled');

  const c=s.charger;

  if(!c || !finite(c.observed_at) || c.observed_at<0 || s.now-c.observed_at<0 || s.now-c.observed_at>cfg.charger_max_age_s || c.restored!==false || !bool(c.connected)||!bool(c.allowed)||!bool(c.error)||![1,3].includes(c.phases)||!finite(c.voltage_sum_v)||c.voltage_sum_v<180*c.phases||c.voltage_sum_v>260*c.phases||![c.current_a,c.cable_limit_a,c.hardware_limit_a].every(v=>integer(v,6,64)))return invalid('charger_feedback_invalid');

  if(c.error)return stop('charger_fault');

  if(!c.connected){m.qualifies_since=null;m.shortage_since=null;m.invalid_since=null;m.last_available_w=null;m.last_power_at=null;m.power_missing_since=null;m.surplus_raw_w=null;m.surplus_fast_w=null;m.surplus_slow_w=null;m.surplus_sample_at=null;m.pv_on_w=null;m.pv_off_w=null;m.effective_target_pct=null;m.current_stage_start_pct=null;m.current_stage_mid_pct=null;m.current_stage_full_pct=null;m.physical_budget_w=null;m.full_battery_active=false;m.current_target_a=null;m.current_target_since=null;return result('unchanged','unplugged');}

  if(c.allowed&&s.owner!=='carcharge')return block('running_charge_not_owned');

  const limit=Math.min(cfg.max_current_a,c.cable_limit_a,c.hardware_limit_a);

  if(limit<cfg.min_current_a)return stop('current_limit_below_minimum');

  if(s.mode==='manual_kwh'){

    if(s.manual_session_valid!==true||!finite(s.target_kwh)||s.target_kwh<=0||!finite(s.delivered_kwh)||s.delivered_kwh<0)return invalid('manual_session_invalid');

    if(s.delivered_kwh>=s.target_kwh)return stop('energy_target_reached');

    if(!integer(s.manual_current_a,cfg.min_current_a,cfg.max_current_a))return stop('manual_current_invalid');

  }

  if(['manual_soc','manual_direct'].includes(s.mode)){
    if(s.mode==='manual_soc'){
      if(s.vehicle_soc_configured!==true||!finite(s.vehicle_target_soc)||s.vehicle_target_soc<1||s.vehicle_target_soc>100)return block('vehicle_soc_target_invalid');
      if(!valid(s.vehicle_soc,s.now,900,0,100))return hold('vehicle_soc_invalid');
      if(s.vehicle_soc.value>=s.vehicle_target_soc)return stop('vehicle_soc_target_reached');
    }else if(s.vehicle_soc_configured)return block('vehicle_soc_target_required');
    if(!integer(s.manual_current_a,cfg.min_current_a,cfg.max_current_a))return stop('manual_current_invalid');
  }
  if(cfg.reserve_pct!==null){

    if(!s.has_battery||!valid(s.battery_soc,s.now,cfg.power_max_age_s,0,100))return hold('battery_soc_invalid');

    m.reserve_blocked=s.battery_soc.value<=cfg.reserve_pct || m.reserve_blocked&&s.battery_soc.value<cfg.reserve_pct+cfg.reserve_restart_gap_pct;

    if(m.reserve_blocked){m.invalid_since=null;return stop('battery_reserve');}

  }

  if(s.mode==='pv'&&cfg.full_battery_soc_pct!==null){

    if(!s.has_battery||!valid(s.battery_soc,s.now,cfg.power_max_age_s,0,100))return hold('battery_soc_invalid');

    m.full_battery_active=s.battery_soc.value>=cfg.full_battery_soc_pct || m.full_battery_active&&s.battery_soc.value>cfg.full_battery_soc_pct-cfg.full_battery_release_gap_pct;

  }else m.full_battery_active=false;

  let thresholds=null;
  if(s.mode==='pv'&&cfg.target_enabled){
    if(!s.has_battery||!valid(s.battery_soc,s.now,cfg.power_max_age_s,0,100))return hold('battery_soc_invalid');
    let targetSoc=cfg.target_soc_pct;
    if(s.target_source_configured){if(!valid(s.battery_target_soc,s.now,cfg.target_max_age_s,0,1000))return hold('battery_target_invalid');targetSoc=s.battery_target_soc.value;}
    thresholds=curve(s.battery_soc.value,targetSoc,cfg.target_offset_pct,cfg.battery_min_soc_pct,cfg.battery_max_soc_pct,cfg.curve_scale,cfg.battery_charge_limit_w);
    m.pv_on_w=thresholds.pv_on_w;m.pv_off_w=thresholds.pv_off_w;m.effective_target_pct=thresholds.target_effective_pct;
  }
  let available=null,target;

  if(['manual_kwh','manual_soc','manual_direct'].includes(s.mode)){

    target=Math.min(limit,s.manual_current_a);if(s.mode!=='manual_kwh')target=Math.min(target,c.phases===1?cfg.one_phase_max_current_a:cfg.three_phase_max_current_a);

  }else{

    if(!valid(s.grid_export_w,s.now,cfg.power_max_age_s,-1e6,1e6)||!valid(s.ev_power_w,s.now,cfg.power_max_age_s,0,50000))return hold('power_data_invalid');

    let discharge=0;

    if(s.has_battery){if(!valid(s.battery_discharge_w,s.now,cfg.power_max_age_s,-1e5,1e5))return hold('battery_power_invalid');discharge=s.battery_discharge_w.value;}

    let pvAc=null,dischargeCap=null;
    if(cfg.soc_current_enabled){
      if(!valid(s.pv_power_w,s.now,cfg.power_max_age_s,0,1e6))return hold('pv_power_invalid');
      pvAc=s.pv_power_w.value*(cfg.pv_power_is_dc?cfg.pv_conversion_efficiency:1);dischargeCap=cfg.battery_discharge_limit_w;
      if(s.discharge_limit_configured){if(!valid(s.discharge_limit_w,s.now,cfg.power_max_age_s,0,1e5))return hold('battery_limit_invalid');dischargeCap=Math.min(dischargeCap,s.discharge_limit_w.value);}
      if(s.battery_soc.value<=cfg.battery_min_soc_pct)dischargeCap=0;
    }
    const stamps=[s.grid_export_w.observed_at,s.ev_power_w.observed_at,c.observed_at];if(s.has_battery)stamps.push(s.battery_discharge_w.observed_at);

    if(cfg.soc_current_enabled){stamps.push(s.pv_power_w.observed_at);if(s.discharge_limit_configured)stamps.push(s.discharge_limit_w.observed_at);}
    if(Math.max(...stamps)-Math.min(...stamps)>cfg.power_max_skew_s)return hold('power_samples_not_aligned');

    let raw=surplus(s.grid_export_w.value,s.ev_power_w.value,discharge,cfg.battery_power_is_dc,cfg.battery_conversion_efficiency);
    if(cfg.soc_current_enabled&&pvAc-raw< -100)return hold('power_balance_invalid');
    if(!cfg.target_enabled)raw=s.grid_export_w.value+s.ev_power_w.value-Math.max(0,discharge);
    const sample=Math.min(...stamps);
    if(m.surplus_sample_at===null||sample>m.surplus_sample_at){
      const elapsed=m.surplus_sample_at===null?0:sample-m.surplus_sample_at,rebase=m.power_missing_since!==null||elapsed>cfg.power_max_age_s;
      m.surplus_fast_w=smooth(rebase?null:m.surplus_fast_w,raw,elapsed,cfg.surplus_fast_tau_s);
      m.surplus_slow_w=smooth(rebase?null:m.surplus_slow_w,raw,elapsed,cfg.surplus_slow_tau_s);
      m.surplus_raw_w=raw;m.surplus_sample_at=sample;
    }
    available=Math.max(0,m.surplus_fast_w-cfg.margin_w);
    m.last_available_w=available;m.last_power_at=sample;m.power_missing_since=null;
    target=Math.min(limit,Math.floor(available/c.voltage_sum_v));
    if(thresholds){const gate=c.allowed?m.surplus_slow_w>=thresholds.pv_off_w:m.surplus_slow_w>=thresholds.pv_on_w;target=gate?Math.max(cfg.min_current_a,target):0;}
    else if(m.surplus_slow_w-cfg.margin_w<cfg.min_current_a*c.voltage_sum_v)target=0;

    if(m.full_battery_active)target=Math.max(cfg.min_current_a,target);
    if(cfg.soc_current_enabled&&target>=cfg.min_current_a){
      const targetSoc=s.target_source_configured?s.battery_target_soc.value:cfg.target_soc_pct;
      const stages=socStages(targetSoc,cfg.target_offset_pct,cfg.battery_min_soc_pct,cfg.battery_max_soc_pct),house=pvAc-raw;
      const [a,budget]=currentTarget(m.surplus_fast_w,s.battery_soc.value,stages,c.phases,c.voltage_sum_v,cfg.min_current_a,limit,cfg.one_phase_max_current_a,cfg.three_phase_max_current_a,pvAc,Math.max(0,house),cfg.inverter_ac_limit_w,dischargeCap,cfg.margin_w);
      target=a;m.current_stage_start_pct=stages[1];m.current_stage_mid_pct=stages[2];m.current_stage_full_pct=stages[3];m.physical_budget_w=budget;if(target<cfg.min_current_a)return stop('physical_power_limit');
    }

  }

  m.invalid_since=null;

  if(target<cfg.min_current_a){

    m.qualifies_since=null;m.current_target_a=null;m.current_target_since=null;if(!c.allowed){m.shortage_since=null;return result('wait','insufficient_surplus',null,available);}

    m.shortage_since=m.shortage_since??s.now;const due=m.shortage_since+cfg.stop_delay_s;

    if(s.now>=due)return result('stop','surplus_shortage',null,available);

    if(c.current_a>limit)return result('set_current','hardware_limit',limit,available,due);

    return result('wait','cloud_grace',null,available,due);

  }

  m.shortage_since=null;
  if(thresholds&&c.allowed&&!m.full_battery_active&&thresholds.pv_off_w<=m.surplus_slow_w&&m.surplus_slow_w<thresholds.pv_on_w){m.current_target_a=null;m.current_target_since=null;m.qualifies_since=null;return result(c.current_a!==cfg.min_current_a?'set_current':'unchanged','soc_target_hold_minimum',cfg.min_current_a,available);}

  if(!c.allowed&&s.mode==='pv'){m.qualifies_since=m.qualifies_since??s.now;const due=m.qualifies_since+cfg.start_delay_s;if(s.now<due)return result('wait','qualifying_surplus',null,available,due);}

  if(target!==c.current_a){

    if(c.current_a>limit){m.current_target_a=null;m.current_target_since=null;return result('set_current','hardware_limit',limit,available);}

    if(c.allowed&&cfg.current_change_delay_s>0){

      const since=(m.current_target_a===target?m.current_target_since:null)??s.now;

      m.current_target_a=target;m.current_target_since=since;

      const due=since+cfg.current_change_delay_s;

      if(s.now<due)return result('wait','current_stabilizing',null,available,due);

    }

    m.current_target_a=null;m.current_target_since=null;

    return result('set_current','current_target',target,available);

  }

  m.current_target_a=null;m.current_target_since=null;

  if(!c.allowed)return result('start','ready',target,available);

  m.qualifies_since=null;return result('unchanged',m.full_battery_active?'charging_full_battery':'charging',target,available);

}



const MAX_EVENTS=512,MAX_TIME=86400,MAX_TRACE=256;

const ranges={pv_w:[0,30000],house_w:[0,20000],battery_discharge_w:[-10000,10000],soc:[0,100],ack_delay_s:[1,60],full_soc:[40,100],vehicle_soc:[0,100],vehicle_capacity_kwh:[5,200],manual_phases:[1,3],pv_peak_w:[500,100000],inverter_limit_w:[500,100000],target_soc_pct:[0,100],target_offset_pct:[-50,70],surplus_fast_tau_s:[0,3600],surplus_slow_tau_s:[0,3600]};

const flags=['vehicle_soc_available','vehicle_soc_signal','target_enabled','telemetry','surplus_telemetry','drop_commands'];

function exactKeys(obj,keys){if(!obj||typeof obj!=='object'||Array.isArray(obj)||Object.keys(obj).sort().join()!==[...keys].sort().join())throw Error('Ungültiges Simulationsformat');}

function validateEvent(e){

  if(!e||typeof e!=='object')throw Error('Ungültiges Ereignis');

  switch(e.type){

    case 'storage':exactKeys(e,['type','capacity','maximum','charge','discharge']);if(!finite(e.capacity)||e.capacity<1||e.capacity>100||!finite(e.maximum)||e.maximum<90||e.maximum>100||!finite(e.charge)||e.charge<0||e.charge>50000||!finite(e.discharge)||e.discharge<0||e.discharge>50000)throw Error('Ungültige Batterieanlage');break;
    case 'battery_settings':exactKeys(e,['type','target','reserve']);if(!integer(e.target,20,90)||!integer(e.reserve,0,85)||e.reserve>e.target-5)throw Error('Hausziel 20–90 %, Reserve mindestens 5 Prozentpunkte darunter');break;
    case 'limits':exactKeys(e,['type','current']);if(![16,32].includes(e.current))throw Error('Wallboxgrenze 16 oder 32 A');break;
    case 'configure':exactKeys(e,['type','mode','target','current','phase']);if(!['pv','manual_soc','manual_direct'].includes(e.mode)||!finite(e.target)||e.target<1||e.target>100||!integer(e.current,6,32)||!['auto','1','3'].includes(e.phase))throw Error('Ungültige Bedienvorgabe');break;

    case 'step': exactKeys(e,['type','seconds']);if(!integer(e.seconds,1,1800))throw Error('Zeitschritt 1–1800 s');break;

    case 'start':exactKeys(e,['type','mode','target','current','reserve']);if(!['pv','manual_soc','manual_direct'].includes(e.mode)||!finite(e.target)||e.target<1||e.target>100||!integer(e.current,6,32)||!(finite(e.reserve)&&e.reserve>=0&&e.reserve<=90))throw Error('Ungültiger Ladeauftrag');break;

    case 'environment':exactKeys(e,['type','key','value']);if(e.key==='manual_phases'&&![1,3].includes(e.value))throw Error('Nur 1 oder 3 Phasen');if(flags.includes(e.key)){if(!bool(e.value))throw Error('Ungültiger Schalter');}else if(!Object.hasOwn(ranges,e.key)||!finite(e.value)||e.value<ranges[e.key][0]||e.value>ranges[e.key][1])throw Error('Wert außerhalb des Simulationsbereichs');break;

    case 'plug':exactKeys(e,['type','connected']);if(!bool(e.connected))throw Error('Ungültiger Steckerzustand');break;

    case 'stop':case 'restart':case 'meter_reset':exactKeys(e,['type']);break;

    default:throw Error('Unbekanntes Simulationsereignis');

  }

}



export class VirtualCharger {

  constructor(){

    this.now=0;this.config={...DEFAULT_CONFIG,power_max_skew_s:40,current_change_delay_s:40,reserve_pct:30,full_battery_soc_pct:96,target_enabled:true,soc_current_enabled:true,battery_discharge_limit_w:6000,surplus_fast_tau_s:20,surplus_slow_tau_s:90};this.env={pv_w:8000,house_w:800,battery_discharge_w:0,soc:60,ack_delay_s:2,telemetry:true,surplus_telemetry:true,drop_commands:false,full_soc:96,soc_current_enabled:true,target_enabled:true,target_soc_pct:70,target_offset_pct:0,surplus_fast_tau_s:20,surplus_slow_tau_s:90,vehicle_soc:60,vehicle_capacity_kwh:60,vehicle_soc_available:true,vehicle_soc_signal:true,manual_phases:1,pv_peak_w:10000,inverter_limit_w:6000};

    this.plant={connected:true,allowed:false,current_a:6,phases:1,voltage_sum_v:230,cable_limit_a:16,hardware_limit_a:16,error:false,meter_kwh:100};

    this.phaseState=phaseMemory();this.phaseDecision={action:'none',reason:'phase_stable'};this.vehicleSocConfigured=false;this.mode='off';this.target=80;this.current=16;this.session=null;this.ruleMemory=memory();this.pending=null;this.queue=[];this.fault=null;this.reconciled=true;

    this.trace=[];this.dropped=0;this.events=[];this.transport=[];this.transportDropped=0;this._sample();this._evaluate();

  }

  get power(){return this.plant.connected&&this.plant.allowed&&!this.plant.error?Math.min(this.plant.current_a*this.plant.voltage_sum_v,Math.max(0,100-this.env.vehicle_soc)/100*this.env.vehicle_capacity_kwh*3600000):0;}

  get delivered(){return this.session?.delivered_kwh??0;}

  _log(kind,details){this.transport.push({at:this.now,...copy(details),command_kind:details.kind??details.kindCommand??null,kind});if(this.transport.length>MAX_TRACE){this.transport.shift();this.transportDropped++;}}

  _balance(seconds=0){if(!this.storage)return;const e=this.env;this.acBalance=storageStep({pvAvailable:e.pv_w,house:e.house_w,ev:this.power,soc:e.soc,inverter:e.inverter_limit_w,capacity:this.storage.capacity,maxSoc:this.storage.maximum,chargeLimit:this.storage.charge,dischargeLimit:this.storage.discharge,minimum:this.config.battery_min_soc_pct},seconds);e.soc=this.acBalance.soc;e.battery_discharge_w=this.acBalance.battery;}

  _sample(){
    this._balance();

    const p=this.plant,reading=value=>({value,observed_at:this.now,restored:false});

    const old=this.feedback;

    const rct=this.env.surplus_telemetry&&this.now%20===0;

    this.feedback={charger:{observed_at:this.now,connected:p.connected,allowed:p.allowed,current_a:p.current_a,phases:p.phases,voltage_sum_v:p.voltage_sum_v,cable_limit_a:p.cable_limit_a,hardware_limit_a:p.hardware_limit_a,error:p.error,restored:false},

      grid_export_w:rct?reading((this.acBalance?.pv??this.env.pv_w)-this.env.house_w+this.env.battery_discharge_w-this.power):(old?.grid_export_w??null),

      ev_power_w:reading(this.power),battery_discharge_w:rct?reading(this.env.battery_discharge_w):(old?.battery_discharge_w??null),

      vehicle_soc:this.env.vehicle_soc_signal?reading(this.env.vehicle_soc):(old?.vehicle_soc??null),pv_power_w:rct?reading(this.acBalance?.pv??this.env.pv_w):(old?.pv_power_w??null),battery_soc:rct?reading(this.env.soc):(old?.battery_soc??null)};

    // Keep the 20-second surplus packet coherent with the EV power used in it.

    if(rct)this.powerEv=reading(this.power);



    const s=this.session;

    if(s&&!s.fault&&this.now>s.last_at){const delta=p.meter_kwh-s.last_kwh,bound=32*690*(this.now-s.last_at)/3600000+0.001;

      if(delta<0)s.fault='meter_reset_reconcile_required';else if(delta>bound)s.fault='meter_jump';else {s.delivered_kwh+=delta;s.last_kwh=p.meter_kwh;s.last_at=this.now;}

    }

    if(this.pending&&!this.pending.acknowledged&&this.now>this.pending.issued_at){

      const observed=this.pending.kind==='allow'?p.allowed:this.pending.kind==='phases'?p.phases:p.current_a;

      if(observed===this.pending.value){this.pending.acknowledged=true;this._log('ack',{kindCommand:this.pending.kind,value:observed});}

    }

    if(!this.reconciled){this.reconciled=true;this._log('reconciled',{});}

  }

  snapshot(){return {now:this.now,mode:this.mode,...copy(this.feedback),ev_power_w:copy(this.powerEv??null),has_battery:true,vehicle_soc_configured:this.vehicleSocConfigured,vehicle_soc:this.vehicleSocConfigured?copy(this.feedback.vehicle_soc):null,vehicle_target_soc:this.target,manual_current_a:this.current,target_kwh:this.target,delivered_kwh:this.delivered,manual_session_valid:!!this.session&&!this.session.fault,owner:'carcharge',restore_pending:false,reconciled:this.reconciled};}

  _evaluate(){

    const s=this.snapshot(),before=copy(this.ruleMemory);[this.decision,this.ruleMemory]=evaluate(this.config,s,this.ruleMemory);
    // The Bedienung preview applies the optional vehicle target to AUTO too.
    // Keep this wrapper distinct from the Python-mirrored PV policy above.
    if(this.mode==='pv'&&this.vehicleSocConfigured&&!['stop','blocked'].includes(this.decision.action)){
      if(!valid(s.vehicle_soc,this.now,900,0,100))this.decision={action:'unchanged',reason:'vehicle_soc_invalid_held',current_a:null,available_w:null,next_check_at:null};
      else if(s.vehicle_soc.value>=this.target)this.decision={action:'stop',reason:'vehicle_soc_target_reached',current_a:null,available_w:null,next_check_at:null};
    }

    // Keep independently replayable decisions on each fresh packet or change.

    const signature=JSON.stringify(this.decision);

    if(this._lastDecision!==signature||this._lastRecorded!==this.feedback.charger.observed_at){

      this.trace.push({schema:2,config:copy(this.config),snapshot:s,memory_before:before,decision:copy(this.decision)});

      if(this.trace.length>MAX_TRACE){this.trace.shift();this.dropped++;}this._lastDecision=signature;this._lastRecorded=this.feedback.charger.observed_at;

    }

    const policyStopped=this.decision.action==='stop';
    if(policyStopped&&this.phaseState.stage!=='steady')this.phaseState={...phaseMemory(),last_switch:this.now};
    const pf=this.feedback.charger,manual=this.mode.startsWith('manual_');
    const explicit=this.phasePolicy!==undefined,fixed=explicit&&this.phasePolicy!=='auto';
    const autoManual=explicit&&manual&&!fixed;
    const packetFresh=this.env.surplus_telemetry&&this.now-(this.feedback.pv_power_w?.observed_at??-1000)<=60;
    const autoBudget=autoManual&&packetFresh?Math.max(0,this.feedback.pv_power_w.value-this.env.house_w):this.ruleMemory.surplus_slow_w;
    [this.phaseDecision,this.phaseState]=phasePlan({...phaseConfig,pv_peak_w:this.env.pv_peak_w,inverter_limit_w:this.env.inverter_limit_w,min_current_a:this.config.min_current_a},this.phaseState,{now:this.now,phases:pf.phases,allowed:pf.allowed,power_w:this.feedback.ev_power_w?.value??null,feedback_fresh:this.env.telemetry&&this.now-pf.observed_at<=20,slow_w:autoBudget,soc:this.feedback.battery_soc?.value,soc_threshold:this.config.target_soc_pct+this.config.target_offset_pct+5,inputs_fresh:autoManual?packetFresh:this.ruleMemory.power_missing_since===null&&this.now-(this.ruleMemory.last_power_at??-1000)<=60,mode:this.mode==='off'||policyStopped?'off':explicit?(fixed?'manual':'pv'):manual?'manual':'pv',requested:fixed?Number(this.phasePolicy):manual&&!explicit?this.env.manual_phases:null});
    let command=null;

    if(this.fault)command={kind:'allow',value:false};

    else if(this.decision.action==='stop')command={kind:'allow',value:false};
    else if(this.phaseDecision.action==='stop')command={kind:'allow',value:false};
    else if(this.phaseDecision.action==='set_phases')command={kind:'phases',value:this.phaseDecision.target};
    else if(this.phaseState.stage!=='steady')command=null;

    else if(this.decision.action==='start')command={kind:'allow',value:true};

    else if(this.decision.action==='set_current')command={kind:'current',value:this.decision.current_a};

    // Continue awaiting/retrying the existing intent even when the policy waits.

    if(command)this._prepare(command);

    else if(this.phaseState.stage!=='fault'&&this.pending&&!this.pending.acknowledged)this._prepare({kind:this.pending.kind,value:this.pending.value});

  }

  _prepare(command){

    if(!this.reconciled)return;

    const p=this.pending,same=p&&p.kind===command.kind&&p.value===command.value;

    if(!p&&command.kind==='allow'&&command.value===false&&!this.plant.allowed&&!this.queue.length)return;

    if(p){

      if(p.acknowledged&&same)return;

      const stop=command.kind==='allow'&&command.value===false;

      if(!p.acknowledged&&!(stop&&!same)){

        if(this.now-p.issued_at<60)return;

        if(p.attempts>=3){if(!this.fault){this.fault='ack_timeout';this._log('fault',{reason:this.fault});if(!stop)this._prepare({kind:'allow',value:false});}return;}

        // A changed target cannot bypass the pending confirmation.

        command={kind:p.kind,value:p.value};

      }

    }

    const retry=!!p&&!p.acknowledged&&p.kind===command.kind&&p.value===command.value;

    // A safety STOP invalidates any queued START/current from this virtual owner.

    if(command.kind==='allow'&&command.value===false)this.queue=[];

    this.pending={...command,issued_at:this.now,attempts:retry?p.attempts+1:1,acknowledged:false};

    this._log('send',{...command,attempts:this.pending.attempts,dropped:this.env.drop_commands});

    if(!this.env.drop_commands)this.queue.push({...command,due:this.now+this.env.ack_delay_s});

  }

  apply(event){

    validateEvent(event);

    if(this.events.length>=MAX_EVENTS)throw Error('512 Aktionen erreicht. Exportieren und neue Simulation starten.');

    if(event.type==='step'&&this.now+event.seconds>MAX_TIME)throw Error('24 Stunden Simulationsgrenze erreicht.');

    if(event.type==='environment'&&event.key==='full_soc'&&event.value!==0&&

       (event.value<=2||this.config.reserve_pct!==null&&event.value-2<=this.config.reserve_pct+2))throw Error('Vollakku-Rückkehr muss über der Reservefreigabe liegen.');

    if(event.type==='environment'&&event.key==='soc'&&this.storage&&(event.value>this.storage.maximum||event.value<this.config.battery_min_soc_pct))throw Error('SOC außerhalb der Batteriegrenzen');
    if(event.type==='storage'&&(this.env.soc>event.maximum||this.env.soc<this.config.battery_min_soc_pct))throw Error('SOC außerhalb der Batteriegrenzen');
    if(event.type==='battery_settings'&&this.config.full_battery_soc_pct!==null&&this.config.full_battery_soc_pct-2<=event.reserve+2)throw Error('Reserve und Vollakku-Grenze überlappen.');
    if(event.type==='start'){

      if(event.reserve!==null&&this.config.full_battery_soc_pct!==null&&this.config.full_battery_soc_pct-2<=event.reserve+2)throw Error('Reserve und Vollakku-Grenze überlappen.');

      if(!this.plant.connected||this.plant.allowed||this.queue.length||this.pending&&!this.pending.acknowledged)throw Error('Erst virtuell stoppen und die Rückmeldung abwarten.');

      if(!this.env.telemetry||this.now-this.feedback.charger.observed_at>20)throw Error('Frische virtuelle Messwerte erforderlich.');

    }

    // Only validated declarative events are persisted, never arbitrary object state.

    this.events.push(copy(event));this._apply(event);return this;

  }

  _apply(e){

    if(e.type==='step'){

      for(let i=0;i<e.seconds;i++){

        const deliveredPower=this.power;this._balance(1);this.env.vehicle_soc=Math.min(100,this.env.vehicle_soc+deliveredPower/3600000/this.env.vehicle_capacity_kwh*100);this.plant.meter_kwh+=deliveredPower/3600000;this.now++;

        const due=this.queue.filter(c=>c.due<=this.now);this.queue=this.queue.filter(c=>c.due>this.now);

        for(const c of due){if(c.kind==='allow')this.plant.allowed=c.value&&this.plant.connected;else if(c.kind==='phases'){if(this.plant.allowed||this.power>50)throw Error('Phasenwechsel unter Last verhindert');this.plant.phases=c.value;this.plant.voltage_sum_v=230*c.value;}else this.plant.current_a=c.value;this._log('applied',c);}

        if(this.env.telemetry&&this.now%5===0)this._sample();this._evaluate();

      }

    }else if(e.type==='storage'){
      this.storage={capacity:e.capacity,maximum:e.maximum,charge:e.charge,discharge:e.discharge};this.config.battery_max_soc_pct=e.maximum;this.config.full_battery_soc_pct=Math.min(this.config.full_battery_soc_pct??e.maximum,e.maximum);this.env.full_soc=this.config.full_battery_soc_pct;this.config.battery_charge_limit_w=e.charge;this.config.battery_discharge_limit_w=e.discharge;this._sample();this._evaluate();
    }else if(e.type==='battery_settings'){
      this.config.target_soc_pct=e.target;this.env.target_soc_pct=e.target;this.config.reserve_pct=e.reserve;this._evaluate();
    }else if(e.type==='limits'){
      this.plant.hardware_limit_a=e.current;this.plant.cable_limit_a=e.current;this.config.one_phase_max_current_a=e.current;this.config.three_phase_max_current_a=e.current;
      this._sample();this._evaluate();
    }else if(e.type==='configure'){
      this.phasePolicy=e.phase;this.target=e.target;this.current=e.current;this.config.max_current_a=e.current;
      if(this.mode!=='off'){this.mode=e.mode;this.vehicleSocConfigured=e.mode==='manual_soc'||e.mode==='pv'&&this.env.vehicle_soc_available;}
      this._evaluate();
    }else if(e.type==='start'){

      this.mode=e.mode;this.vehicleSocConfigured=e.mode==='manual_soc'||e.mode==='pv'&&this.env.vehicle_soc_available;this.target=e.target;this.current=e.current;this.config.max_current_a=e.current;this.config.reserve_pct=e.reserve;

      this.session={last_kwh:this.plant.meter_kwh,last_at:this.now,delivered_kwh:0,fault:null};this.fault=null;this.pending=null;this.ruleMemory=memory();this._evaluate();

    }else if(e.type==='environment'){
      if(e.key==='surplus_fast_tau_s'&&e.value>this.env.surplus_slow_tau_s||e.key==='surplus_slow_tau_s'&&e.value<this.env.surplus_fast_tau_s)throw Error('Fast muss schneller als Slow sein');
      this.env[e.key]=e.value;
      if(['target_enabled','target_soc_pct','target_offset_pct','surplus_fast_tau_s','surplus_slow_tau_s'].includes(e.key))this.config[e.key]=e.value;
      if(e.key==='target_enabled'){this.config.soc_current_enabled=e.value;this.env.soc_current_enabled=e.value;}
      if(e.key==='full_soc')this.config.full_battery_soc_pct=e.value;
      if(e.key==='inverter_limit_w')this.config.inverter_ac_limit_w=e.value;
      this._evaluate();
    }

    else if(e.type==='stop'){this.mode='off';this.phaseState={...phaseMemory(),last_switch:this.phaseState.stage==='steady'?this.phaseState.last_switch:this.now};this._evaluate();}

    else if(e.type==='plug'){

      this.plant.connected=e.connected;

      if(!e.connected){this.plant.allowed=false;this.mode='off';this.queue=[];this.pending=null;this._log('unplugged',{});}

      this._evaluate();

    }else if(e.type==='restart'){

      this.reconciled=false;this._log('restart',{});

      // Transport, confirmed energy and ownership survive in this virtual plant.

      this._evaluate();

    }else if(e.type==='meter_reset'){this.plant.meter_kwh=0;this._log('meter_reset',{});this._evaluate();}
    this._balance();
  }

  archive(){return {format:'carcharge-virtual-only',version:5,events:copy(this.events)};}

  static restore(input){

    const data=typeof input==='string'?JSON.parse(input):input;

    exactKeys(data,['format','version','events']);

    if(data.format!=='carcharge-virtual-only'||data.version!==5||!Array.isArray(data.events)||data.events.length>MAX_EVENTS)throw Error('Kein unterstützter virtueller Ladeverlauf');

    let seconds=0;for(const e of data.events){validateEvent(e);if(e.type==='step')seconds+=e.seconds;}if(seconds>MAX_TIME)throw Error('Simulationsgrenze überschritten');

    const sim=new VirtualCharger();for(const e of data.events)sim.apply(e);return sim;

  }

}

