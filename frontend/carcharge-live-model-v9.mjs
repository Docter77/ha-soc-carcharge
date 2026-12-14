/* Only SCC's own registered controls can receive commands; never source/output entities. */
export const controlKeys = ['start','stop','mode','phase','vehicle','wallbox_profile','current','vehicle_target','house_target','reserve','battery_use','battery_soc_limit','sun_mode_switch','preheat_grid'];
const domainFor = key => ['battery_use','sun_mode_switch','preheat_grid'].includes(key)?'switch':['start','stop'].includes(key)?'button':['mode','phase','vehicle','wallbox_profile'].includes(key)?'select':'number';
export function supportsNativeSetup(version){const m=/^(\d+)\.(\d+)\.(\d+)(?:b\d+)?$/.exec(version||'');return !!m&&(Number(m[1])>0||Number(m[2])>0||Number(m[3])>=7);}
export function controlsFor(registry, entryId){
 const result={};
 for(const key of controlKeys){
  const rows=registry.filter(r=>r.platform==='carcharge_observer'&&r.config_entry_id===entryId&&!r.disabled_by&&r.unique_id===`${entryId}_control_${key}`&&r.entity_id?.startsWith(domainFor(key)+'.'));
  if(rows.length===1)result[key]=rows[0].entity_id;
 }
 return result;
}
const valid=row=>row&&!['unavailable','unknown',''].includes(row.state)&&!row.attributes?.restored;
export function liveView(attrs){
 const d=attrs.control_status||{}, t=d.telemetry||{}, p=d.prefs||{}, policy=attrs.policy||{};
 return {...t,battery:Number.isFinite(t.batteryPower)?-t.batteryPower:null,vehicleSoc:d.vehicle_soc??null,target:p.vehicle_target??80,batteryTarget:d.display_target_pct??d.effective_target_pct??d.target_input_pct??null,
  batteryOffset:policy.target_offset_pct??0,batteryMaximum:policy.battery_max_soc_pct??null,reserve:p.reserve??null,
  inverterLimit:policy.inverter_ac_limit_w??null,energy:null,armed:!!d.armed,owned:!!d.owned,on:t.allowed===true,
  maxCurrent:policy.max_current_a??16,settings:p,reason:d.reason||'',pvCommand:d.pv_command||'—',
  active:attrs.observation_only===false&&d.observation_only===false,
  editable:d.preferences_available===true||(attrs.observation_only===false&&d.observation_only===false),
  hasBattery:d.has_battery===true,externalTarget:d.external_target===true,hasVehicleSoc:d.vehicle_soc_configured===true,
  canStart:t.feedbackValid===true&&t.connected===true&&(t.allowed===false||t.allowed===true&&t.power>50)&&!d.owned&&!d.armed,
  status:d.owned?(t.power>50?'Lädt':d.armed?'Bereit':'Stoppt'):t.allowed?'Extern freigegeben':'Gestoppt'};
}
export async function sendControl(hass,registry,entryId,attrs,key,value){
 if(!controlKeys.includes(key))throw Error('Unbekannte SCC-Bedienung.');
 const view=liveView(attrs);
 if(key==='stop'&&(attrs.observation_only===true||attrs.control_status?.observation_only===true))throw Error('Diese SCC-Instanz ist nur ein Beobachter.');
 if(key!=='stop'&&(['start'].includes(key)?!view.active:!view.editable))throw Error('Diese SCC-Instanz ist nur ein Beobachter.');
 const entity=controlsFor(registry,entryId)[key], row=hass.states[entity];
 const domain=domainFor(key);
 if(!entity||!row||key!=='stop'&&(row.attributes?.restored||row.state==='unavailable'||domain!=='button'&&!valid(row)))throw Error('SCC-Bedienung nicht verfügbar. Einstellungen prüfen.');
 if(domain==='number'){
  if(typeof value!=='number'||!Number.isFinite(value)||value<row.attributes.min||value>row.attributes.max||Math.abs((value-row.attributes.min)/(row.attributes.step||1)-Math.round((value-row.attributes.min)/(row.attributes.step||1)))>1e-6)throw Error('Wert außerhalb der eingerichteten Grenzen.');
 }else if(domain==='select'&&!row.attributes.options?.includes(value))throw Error('Auswahl nicht verfügbar.');
 if(key==='vehicle'&&attrs.control_status?.owned)throw Error('Zum Fahrzeugwechsel erst stoppen und die Rückmeldung abwarten.');
 if(domain==='switch'&&typeof value!=='boolean')throw Error('Ungültiger Schaltwert.');
 return hass.callService(domain,domain==='switch'?(value?'turn_on':'turn_off'):domain==='button'?'press':domain==='select'?'select_option':'set_value',
  {entity_id:entity,...(['button','switch'].includes(domain)?{}:domain==='select'?{option:value}:{value})});
}

// Display cache only: retained readings are never sent back into control policy.
export function stableTelemetry(current={},previous={}){
 const result={...current},held=[];
 for(const key of ['pv','house','grid','batteryPower','batterySoc']){
  const value=current[key],valid=Number.isFinite(value)&&(key!=='batterySoc'||value>=0&&value<=100);
  if(!valid&&Number.isFinite(previous[key])){result[key]=previous[key];held.push(key);}
 }
 return {...result,heldFields:held};
}

// A stale view must never dispatch a command for the next vehicle.
export function climateAction({hass,registry,entryId,attrs},stop=false){
 const d=attrs.control_status||{},id=d.vehicle_id;
 const blocked={status:'uncertain',entity:null,profile:id};
 if(!id||!liveView(attrs).active||!d.telemetry?.feedbackValid||d.telemetry.connected!==true)return blocked;
 const rows=registry.filter(r=>r.platform==='carcharge_observer'&&r.config_entry_id===entryId&&!r.disabled_by&&
  r.unique_id===entryId+(stop?'_control_stop_climate_':'_control_climate_')+id&&r.entity_id?.startsWith('button.'));
 if(rows.length!==1)return blocked;
 const entity=rows[0].entity_id,row=hass.states[entity];
 if(!row||row.state==='unavailable'||row.attributes?.restored||row.attributes?.profile_id!==id)return blocked;
 return {status:row.attributes.climate_status,entity,profile:id,entryId};
}
export function startClimate(context,expected){
 const action=climateAction(context);
 if(action.status!=='ready'||!action.entity||expected.entity!==action.entity||expected.profile!==action.profile)
  throw Error('Fahrzeug oder Anschluss nicht bestätigt.');
 return context.hass.callService('button','press',{entity_id:action.entity});
}

export function stopClimate(context,expected){
 const action=climateAction(context,true);
 if(action.status!=='active'||expected?.status!=='active'||!action.entity||
    ['entity','profile','entryId'].some(key=>expected[key]!==action[key]))
  throw Error('Keine bestätigte aktive Klimatisierung für dieses Fahrzeug.');
 return context.hass.callService('button','press',{entity_id:action.entity});
}

// Resolve registered SCC controls only. Never accept a vehicle identifier from the DOM.
export function departureAction(context){
 const action=climateAction(context);
 const {entryId,registry,hass}=context;
 const find=(domain,key)=>{
  const rows=registry.filter(r=>r.platform==='carcharge_observer'&&r.config_entry_id===entryId&&!r.disabled_by&&
   r.unique_id===entryId+'_control_'+key+'_'+action.profile&&r.entity_id?.startsWith(domain+'.'));
  if(rows.length!==1)return null;
  const id=rows[0].entity_id,row=hass.states[id];
  return row&&row.state!=='unavailable'&&!row.attributes?.restored&&row.attributes?.profile_id===action.profile?id:null;
 };
 if(!action.entity)return null;
 const entity=find('time','departure'),cancel=find('button','cancel_departure');
 if(!entity)return null;
 const row=hass.states[entity],status=row.attributes.departure_status;
 const value=status==='planned'&&/^(?:[01]\d|2[0-3]):[0-5]\d:00$/.test(row.state)?row.state.slice(0,5):null;
 return {entryId,profile:action.profile,entity,cancel,status,value,ready:action.status==='ready'&&(status==='off'||!!value)};
}

export function sendDeparture(context,expected,value){
 const plan=departureAction(context);
 if(!plan?.ready||!expected?.ready||['entryId','entity','profile','status','value','cancel'].some(k=>plan[k]!==expected[k]))
  throw Error('Anschluss oder Abfahrt hat sich geändert. Bitte erneut prüfen.');
 if(value===null&&plan.cancel&&plan.status==='planned')
  return context.hass.callService('button','press',{entity_id:plan.cancel});
 if(typeof value!=='string'||!/^(?:[01]\d|2[0-3]):[0-5]\d$/.test(value))throw Error('Bitte eine gültige Uhrzeit wählen.');
 return context.hass.callService('time','set_value',{entity_id:plan.entity,time:value+':00'});
}
