/* Only SCC's own registered controls can receive commands; never source/output entities. */
export const controlKeys = ['start','stop','mode','phase','vehicle','current','vehicle_target','house_target','reserve'];
const domainFor = key => ['start','stop'].includes(key)?'button':['mode','phase','vehicle'].includes(key)?'select':'number';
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
 return {...t,battery:t.batteryPower??null,vehicleSoc:d.vehicle_soc??null,target:p.vehicle_target??80,batteryTarget:d.display_target_pct??d.effective_target_pct??d.target_input_pct??null,
  batteryOffset:policy.target_offset_pct??0,batteryMaximum:policy.battery_max_soc_pct??null,reserve:p.reserve??null,
  inverterLimit:policy.inverter_ac_limit_w??null,energy:null,armed:!!d.armed,owned:!!d.owned,on:t.allowed===true,
  maxCurrent:policy.max_current_a??16,settings:p,reason:d.reason||'',pvCommand:d.pv_command||'—',
  active:attrs.observation_only===false&&d.observation_only===false,
  hasBattery:d.has_battery===true,externalTarget:d.external_target===true,hasVehicleSoc:d.vehicle_soc_configured===true,
  canStart:t.feedbackValid===true&&t.connected===true&&t.allowed===false&&!d.owned&&!d.armed,
  status:d.owned?(t.power>50?'Lädt':d.armed?'Bereit':'Stoppt'):t.allowed?'Extern freigegeben':'Gestoppt'};
}
export async function sendControl(hass,registry,entryId,attrs,key,value){
 if(!controlKeys.includes(key))throw Error('Unbekannte SCC-Bedienung.');
 if(!liveView(attrs).active)throw Error('Diese SCC-Instanz ist nur ein Beobachter.');
 const entity=controlsFor(registry,entryId)[key], row=hass.states[entity];
 const domain=domainFor(key);
 if(!entity||!row||row.attributes?.restored||row.state==='unavailable'||domain!=='button'&&!valid(row))throw Error('SCC-Bedienung nicht verfügbar. Einstellungen prüfen.');
 if(domain==='number'){
  if(typeof value!=='number'||!Number.isFinite(value)||value<row.attributes.min||value>row.attributes.max||Math.abs((value-row.attributes.min)/(row.attributes.step||1)-Math.round((value-row.attributes.min)/(row.attributes.step||1)))>1e-6)throw Error('Wert außerhalb der eingerichteten Grenzen.');
 }else if(domain==='select'&&!row.attributes.options?.includes(value))throw Error('Auswahl nicht verfügbar.');
 if(key==='vehicle'&&attrs.control_status?.owned)throw Error('Zum Fahrzeugwechsel erst stoppen und die Rückmeldung abwarten.');
 return hass.callService(domain,domain==='button'?'press':domain==='select'?'select_option':'set_value',
  {entity_id:entity,...(domain==='button'?{}:domain==='select'?{option:value}:{value})});
}
