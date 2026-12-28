import {ControlModel} from './carcharge-control-model-v2.mjs';
import {curve} from './carcharge-target-v2.mjs';
import {controlKeys} from './carcharge-live-model-v12.mjs';

// Adapter for the actual dashboard. No Home Assistant instance or network transport.
export class Demo {
 constructor(){
  this.model=new ControlModel();
  this.localNow=new Date(Date.now()-new Date().getTimezoneOffset()*60000).toISOString().slice(0,16);
  this.elapsed=0;
  this.cars=[{name:'Orion',soc:40,target:80},{name:'Vega',soc:66,target:90},{name:'City · ohne Klima',soc:55,target:70}];
  this.car=0; this.site='local'; this.climate=false; this.override=null;
  this.fixedHouse=this.model.settings.houseTarget;this.autoHouse=60;
  this.prefs={manual_three_phase:false,house_target_mode:'Fix',preheat_grid:false,sun_mode_switch:false,battery_use:false,battery_soc_limit:30};
  this.model.setEnvironment({vehicle_soc:this.cars[0].soc});
 }
 gridPolicy(){
  const s=this.sim,manual=this.model.settings.mode==='man'&&s.mode!=='off';
  const cap=!!this.override||manual&&(!this.prefs.battery_use||s.env.soc<=this.prefs.battery_soc_limit);
  if(s.storage){
   if(this.storage!==s.storage){this.storage=s.storage;this.normalLimit=s.storage.discharge;}
   s.storage.discharge=cap?0:this.normalLimit;
  }
  s.config.reserve_pct=this.override||manual?null:this.model.settings.reserve;
 }
 get sim(){return this.model.sim;}
 get local(){return this.site==='local';}
 setSite(site){
  if(site===this.site)return;
  if(!['local','away','unplugged'].includes(site))throw Error('Standort ungültig');
  this.finish();
  this.site=site;
  this.sim.apply({type:'plug',connected:this.local});
  this.override=null; this.model._configure();this.gridPolicy();
  this.advance(10);
 }
 setClimate(on){
  if(on===this.climate)return;
  this.climate=on;
  if(!on){
   const car=this.cars[this.car];
   if(car.stage==='running')this.completePlan(car,'done');
   this.finish();return;
  }
  if(!this.prefs.preheat_grid||!this.local||this.car===2||this.sim.phaseState.stage!=='steady')return;
  const s=this.sim, created=s.mode==='off';
  if(created&&!this.model.view().canStart)return;
  const command={mode:'manual_direct',target:100,current:6};
  s.config.reserve_pct=null;
  s.apply({type:'configure',...command,phase:String(s.plant.phases)});
  if(created)s.apply({type:'start',...command,reserve:0});
  s.config.reserve_pct=null;
  this.override={until:s.now+1800,created};
 }
 finish(){
  if(!this.override)return;
  this.sim.config.reserve_pct=this.model.settings.reserve;
  if(this.override.created)this.model.stop();
  this.override=null; this.model._configure();this.gridPolicy();
 }
 completePlan(car,stage){
  Object.assign(car,{stage,when:null,departure:null,climateStart:null});
 }
 updateTimers(){
  for(const car of this.cars){
   if(!car.when)continue;
   const here=this.local&&car===this.cars[this.car];
   if(car.stage==='scheduled'&&this.localNow>=car.climateStart){
    if(!here||this.climate){this.completePlan(car,'skipped');continue;}
    car.stage='running';this.setClimate(true);
   }
   if(car.stage==='running'&&this.localNow>=car.when){
    if(here)this.setClimate(false);
    this.completePlan(car,here?'done':'skipped');
   }
  }
 }
 advance(seconds){
  const s=this.sim;
  while(seconds>0){
   const dt=Math.min(seconds,this.override?this.override.until-s.now:1800,60-this.elapsed);
   // No archive export in this tab. The laboratory has a separate replay journal.
   if(s.events.length>400)s.events.length=0;
   this.gridPolicy();
   const before=s.env.vehicle_soc;
   s.apply({type:'step',seconds:dt});
   if(this.override)s.env.vehicle_soc=before; // simulated HVAC consumes incoming energy
   seconds-=dt;
   this.elapsed+=dt;
   if(this.elapsed>=60){
    this.elapsed=0;
    this.localNow=new Date(Date.parse(this.localNow+':00Z')+60000).toISOString().slice(0,16);
    this.updateTimers();
   }
   if(this.override&&s.now>=this.override.until)this.finish();
  }
 }
 syncManualPhase(){
  const m=this.model;
  if(this.prefs.manual_three_phase&&m.settings.mode==='man'){
   this.savedPhase??=m.settings.phase;
   m.set('phase','3');
  }else if(this.savedPhase!=null){
   m.set('phase',this.savedPhase);
   this.savedPhase=null;
  }
 }
 change(key,value){
  const m=this.model,s=m.settings;
  if(key==='stop'){this.finish();this.override=null;m.stop();m._configure();this.gridPolicy();return;}
  if(key==='preheat_grid'){this.prefs[key]=value;if(!value)this.finish();return;}
  if(this.override)throw Error('Während PreCond zuerst stoppen.');
  if(key==='manual_three_phase'){
   const v=m.view();
   if(v.armed||v.on)throw Error('Bitte zuerst stoppen.');
   if(value&&v.maxPhases===1)throw Error('Diese Wallbox ist einphasig');
   this.prefs.manual_three_phase=value;
   this.syncManualPhase();
   return;
  }
  if(key==='phase'&&this.savedPhase!=null)throw Error('MAN ist auf 3 PH festgelegt');
  if(key==='start'){if(!this.local)throw Error('Kein Auto vor Ort');this.sim.config.reserve_pct=s.mode==='man'?0:s.reserve;m.start();this.gridPolicy();}
  else if(key==='vehicle'){
   if(m.view().armed||m.view().on)throw Error('Bitte zuerst stoppen.');
   const next=this.cars.findIndex(c=>c.name===value);
   if(next<0)throw Error('Profil unbekannt');
   this.cars[this.car].soc=this.sim.env.vehicle_soc;this.car=next;
   this.climate=false;m.setEnvironment({vehicle_soc:this.cars[next].soc});m.set('target',this.cars[next].target);
  }else if(key==='wallbox_profile'){
   if(m.view().armed||m.view().on)throw Error('Bitte zuerst stoppen.');
   const {pv_w,house_w,soc,vehicle_soc}=this.sim.env;
   if(['3.7','7.4'].includes(value.split(' ')[0])){
    this.prefs.manual_three_phase=false;
    this.syncManualPhase();
   }
   m.setWallboxProfile(value.split(' ')[0]);m.setEnvironment({pv_w,house_w,soc,vehicle_soc});
   if(!this.local)this.sim.apply({type:'plug',connected:false});
  }else if(key==='mode'){m.set('mode',value.toLowerCase());this.syncManualPhase();}
  else if(key==='phase')m.set('phase',value.split(' ')[0].toLowerCase());
  else if(key==='current')m.set('current',value);
  else if(key==='vehicle_target'){m.set('target',value);this.cars[this.car].target=value;}
  else if(key==='house_target_mode'){
   m.setBattery(value==='Auto'?this.autoHouse:this.fixedHouse,s.reserve);
   this.prefs.house_target_mode=value;
  }else if(key==='house_target'){
   if(value<s.reserve+5)throw Error('Festwert mindestens 5 Punkte über Reserve wählen.');
   if(this.prefs.house_target_mode==='Fix')m.setBattery(value,s.reserve);
   this.fixedHouse=value;
  }
  else if(key==='reserve')m.setBattery(s.houseTarget,value);
  else if(key in this.prefs)this.prefs[key]=value;
  else throw Error('Bedienung unbekannt');
 }
 context(onChange){
  const v=this.model.view(), s=this.model.settings, car=this.cars[this.car];
  const entryId='synthetic',registry=[], states={};
  const prefs={...this.prefs,vehicle:car.name,wallbox_profile:v.wallboxProfile+' kW',mode:s.mode.toUpperCase(),
   phase:s.phase==='auto'?'AUTO':s.phase+' PH',current:s.current,vehicle_target:s.target,house_target:this.fixedHouse,reserve:s.reserve};
  const options={house_target_mode:['Auto','Fix'],vehicle:this.cars.map(c=>c.name),wallbox_profile:['3.7','7.4','11','22'].map(x=>x+' kW'),
   mode:['MAN','AUTO'],phase:v.maxPhases===1?['1 PH','AUTO']:['1 PH','3 PH','AUTO']};
  const limits={current:[6,v.maxCurrent,1],vehicle_target:[10,100,10],house_target:[20,90,1],reserve:[0,85,1],battery_soc_limit:[0,95,1]};
  for(const key of controlKeys){
   const domain=options[key]?'select':limits[key]?'number':typeof prefs[key]==='boolean'?'switch':'button';
   const id=domain+'.'+key,[min,max,step]=limits[key]||[];
   registry.push({entity_id:id,unique_id:entryId+'_control_'+key,config_entry_id:entryId,platform:'carcharge_observer'});
   states[id]={state:domain==='switch'?(prefs[key]?'on':'off'):String(prefs[key]??'idle'),attributes:{options:options[key],min,max,step}};
  }
  const climate='button.climate_'+this.car;
  registry.push({entity_id:climate,unique_id:entryId+'_control_climate_'+this.car,config_entry_id:entryId,platform:'carcharge_observer'});
  states[climate]={state:'unknown',attributes:{profile_id:String(this.car),
   climate_status:this.car===2?'unsupported':this.climate?'active':'ready'}};
  if(this.car!==2){
   const stop='button.stop_climate_'+this.car;
   registry.push({entity_id:stop,unique_id:entryId+'_control_stop_climate_'+this.car,config_entry_id:entryId,platform:'carcharge_observer'});
   states[stop]={state:'unknown',attributes:{profile_id:String(this.car),climate_status:this.climate?'active':'idle'}};
   const dateId='datetime.dated_departure_'+this.car;
   registry.push({entity_id:dateId,unique_id:entryId+'_control_dated_departure_'+this.car,config_entry_id:entryId,platform:'carcharge_observer'});
   const numberId='number.climate_minutes_'+this.car;
   registry.push({entity_id:numberId,unique_id:entryId+'_control_climate_minutes_'+this.car,config_entry_id:entryId,platform:'carcharge_observer'});
   states[numberId]={state:String(car.minutes??10),attributes:{profile_id:String(this.car)}};
   states[dateId]={state:car.when||'unknown',attributes:{profile_id:String(this.car),local_now:this.localNow,local_target:car.when||null,
    scheduler:'home_assistant',local_start:car.climateStart,duration_min:car.when?car.duration:car.minutes??10,
    departure_status:car.stage||'off',blocked_reason:this.climate?'Klimatisierung läuft bereits.':null}};
   for(const [domain,key] of [['time','departure'],['button','cancel_departure']]){
    const id=domain+'.'+key+'_'+this.car;
    registry.push({entity_id:id,unique_id:entryId+'_control_'+key+'_'+this.car,config_entry_id:entryId,platform:'carcharge_observer'});
    states[id]={state:domain==='time'&&car.departure?car.departure:'unknown',attributes:{profile_id:String(this.car),departure_status:car.departure?'planned':'off'}};
   }
  }
  const hass={states,callService:async(domain,action,data)=>{
   if(data.entity_id==='number.climate_minutes_'+this.car){
    if(!Number.isInteger(data.value)||data.value<5||data.value>30)throw Error('Ungültiger Vorlauf');
    car.minutes=data.value;onChange();return;
   }
   if(data.entity_id==='button.cancel_departure_'+this.car&&car.stage==='scheduled'){
    this.completePlan(car,'off');onChange();return;
   }
   if(data.entity_id==='datetime.dated_departure_'+this.car){
    if(!this.local||this.climate||this.car===2)throw Error('Kein eindeutiges Fahrzeug');
    const duration=car.minutes??10,when=data.datetime.slice(0,16);
    const climateStart=new Date(Date.parse(when+':00Z')-duration*60000).toISOString().slice(0,16);
    if(climateStart<=this.localNow)throw Error('Startzeit liegt bereits zurück.');
    Object.assign(car,{when,departure:data.datetime.slice(11),stage:'scheduled',duration,climateStart});
    onChange();return;
   }
   if(data.entity_id.startsWith('button.stop_climate_')){
    if(domain!=='button'||action!=='press'||data.entity_id!=='button.stop_climate_'+this.car||!this.local||this.car===2||!this.climate)throw Error('Keine aktive Klimatisierung');
    this.setClimate(false);onChange();return;
   }
   if(data.entity_id.startsWith('button.climate_')){
    if(domain!=='button'||action!=='press'||data.entity_id!=='button.climate_'+this.car||!this.local||this.car===2||this.climate)throw Error('Kein eindeutiges Fahrzeug');
    this.setClimate(true);onChange();return;
   }
   this.change(data.entity_id.split('.')[1],domain==='switch'?action==='turn_on':data.value??data.option);
   onChange();
  }};
  states.panel={state:String(v.pv),attributes:{unit_of_measurement:'W'}};
  const vehicles=this.cars.map((c,id)=>({...c,id:String(id),soc:id===this.car?v.vehicleSoc:c.soc,soc_fresh:true}));
  const telemetry={...v,allowed:v.on,feedbackValid:true,connected:this.local,batteryPower:-v.battery};
  const c=this.sim.config, bounds=curve(v.batterySoc,c.target_soc_pct,c.target_offset_pct,c.battery_min_soc_pct,c.battery_max_soc_pct,c.curve_scale,c.battery_charge_limit_w);
  const status={external_target:prefs.house_target_mode==='Auto',target_input_pct:c.target_soc_pct,pv_on_w:bounds.pv_on_w,pv_off_w:bounds.pv_off_w,telemetry,prefs,vehicles,vehicle_id:String(this.car),vehicle_soc:v.vehicleSoc,vehicle_soc_configured:true,
   display_target_pct:v.batteryTarget,has_battery:true,observation_only:false,armed:v.armed,owned:v.armed||v.on,
   preheat_active:!!this.override,reason:this.local?v.detail:'Kein Fahrzeug an diesem Ladepunkt.',
   pv_command:this.override?'PreCond':v.armed?(v.on?'ON':'HOLD'):'OFF',surplus_fast_w:v.fast,surplus_slow_w:v.slow};
  return {entryId,registry,hass,simulation:true,attrs:{observation_only:false,control_status:status,sources:{pv_entities:['panel']},
   policy:{min_current_a:6,max_current_a:v.maxCurrent,inverter_ac_limit_w:v.inverterLimit,battery_max_soc_pct:v.batteryMaximum,battery_min_soc_pct:this.sim.config.battery_min_soc_pct}}};
 }
}
