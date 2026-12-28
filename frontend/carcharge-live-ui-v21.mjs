import {pvWatts} from './carcharge-display-power-v1.mjs';
import {readDisplayCache,writeDisplayCache} from './carcharge-display-cache-v1.mjs';
import {QuietTakeover} from './carcharge-quiet-takeover-v1.mjs';
import {mercedesArtwork} from './carcharge-mercedes-artwork-v2.mjs';
import {pvFlowView,wallboxIcon} from './carcharge-pvflow-view-v5.mjs';
import {controlStyle,fmt,esc,digital,car} from './carcharge-visuals-v1.mjs';
import {climateAction,startClimate,stopClimate,departureAction,sendDeparture,departureDays,defaultDay,liveView,controlsFor,sendControl,stableTelemetry} from './carcharge-live-model-v12.mjs';
const reasons={vehicle_identity_conflict:'Fahrzeug passt nicht zur Auswahl. Anschluss und Standort prüfen.',vehicle_identity_missing:'Fahrzeug noch nicht eindeutig erkannt.',vehicle_identity_ambiguous:'Mehrere Fahrzeuge am Anschluss gemeldet. Zuordnung prüfen.',vehicle_identity_restored:'Fahrzeug wieder erkannt. Ladung gestoppt. Zum Laden Start drücken.',phase_waiting_vehicle:'Phasenwechsel läuft. Warte auf die Bestätigung desselben Fahrzeugs.',restart_waiting_feedback:'Neustart: auf gültige Wallbox-Rückmeldung warten; Ausgänge bleiben unverändert.',restart_waiting_vehicle:'Neustart: Fahrzeugzuordnung wird bestätigt; Ausgänge bleiben unverändert.',restart_waiting_vehicle_soc:'Neustart: Fahrzeug-SOC wird bestätigt; Ausgänge bleiben unverändert.',charging_reconciled:'Laufende Ladung nach Neustart unverändert übernommen.',running_charge_not_owned:'Die Wallbox lädt extern. Übernehmen führt diese laufende Sitzung mit SCC weiter.',battery_limit_waiting:'RCT-Rückmeldung fehlt oder wird bestätigt. Letzter bestätigter Ladezustand bleibt erhalten.',charging:'Ladung läuft.',current_target:'Ladestrom wird angepasst.',current_stabilizing:'Neue Stromvorgabe wird beruhigt; laufende Ladung bleibt erhalten.',qualifying_surplus:'Überschuss wird über die eingestellte Startzeit geprüft.',insufficient_surplus:'Warten auf ausreichenden Überschuss.',soc_target_hold_minimum:'HOLD · laufende Ladung auf Mindeststrom.',battery_reserve:'Hausbatteriereserve erreicht.',vehicle_soc_target_reached:'Auto-Ziel erreicht.',vehicle_soc_invalid:'Fahrzeug-SOC fehlt oder ist veraltet.',charger_feedback_invalid:'Wallboxrückmeldung fehlt oder ist veraltet.',unplugged:'Kein Fahrzeug angeschlossen.',ready:'Bereit zur Ladung.',physical_power_limit:'Das Leistungsbudget begrenzt die Ladung.',manual_current:'Manuelle Stromvorgabe.',manual_direct:'Manuelle Ladung ohne Fahrzeug-SOC.'};

// A remembered profile is a preference, never a cable signal.
export function plugState(attrs){
 const t=attrs?.control_status?.telemetry;
 if(t?.feedbackValid!==true || typeof t.connected!=='boolean')return 'unknown';
 return t.connected?'connected':'empty';
}
export class SCCLiveControl extends HTMLElement{
 constructor(){super();this.attachShadow({mode:'open'});this.message='';this.error='';this.busy=false;this.context=null;this.drafts={};this.takeover=new QuietTakeover(()=>({...liveView(this.context?.attrs||{}),busy:this.busy}),()=>this.send('start'));}
 setContext(context){const plugChanged=plugState(this.context?.attrs)!==plugState(context.attrs);const changed=this.context?.entryId!==context.entryId;if(changed){this.takeover.cancel();const saved=readDisplayCache(context.entryId);this.telemetryCache=saved.telemetry||{};this.panelCache=saved.panels||{};this.targetCache=saved.target;this.fastCache=saved.fast;this.slowCache=saved.slow;}const d={...(context.attrs.control_status||{})},t=stableTelemetry(d.telemetry||{},this.telemetryCache||{});this.telemetryCache=t;for(const [key,cache] of [['surplus_fast_w','fastCache'],['surplus_slow_w','slowCache']]){if(Number.isFinite(d[key]))this[cache]=d[key];else if(Number.isFinite(this[cache])){d[key]=this[cache];t.heldFields.push(key);}}const target=d.display_target_pct??d.effective_target_pct??d.target_input_pct;if(Number.isFinite(target))this.targetCache=target;else if(Number.isFinite(this.targetCache))t.heldFields.push('batteryTarget');this.context={...context,attrs:{...context.attrs,control_status:{...d,display_target_pct:Number.isFinite(target)?target:this.targetCache,telemetry:t}}};if(changed){this.message='';this.error='';this.drafts={};}this.takeover.changed();if(changed||plugChanged||!this.shadowRoot.activeElement?.matches('input,select'))this.render();writeDisplayCache(context.entryId,{telemetry:this.telemetryCache,panels:this.panelCache,target:this.targetCache,fast:this.fastCache,slow:this.slowCache});}
 connectedCallback(){this.render();}
 disconnectedCallback(){this.takeover.cancel();}
 sliderActivity(){this.takeover.activity(Number(this.context?.autoTakeoverAfter)||0);}
 async send(key,value){
  if(['stop','start'].includes(key))this.takeover.cancel();
  if(this.busy&&key!=='stop')return;
  const c=this.context;this.busy=true;this.error='';this.message='Auftrag wird gesendet …';this.render();
  try{await sendControl(c.hass,c.registry,c.entryId,c.attrs,key,value);if(c.entryId===this.context?.entryId){delete this.drafts[key];this.message='Auftrag übermittelt · maßgeblich ist die Rückmeldung.';}}
  catch(e){if(c.entryId===this.context?.entryId){this.error=e.message||String(e);this.message='';}}
  finally{this.busy=false;this.render();}
 }
 pvSources(hass,attrs){
  const ids=attrs.sources?.pv_entities||[];
  this.panelCache=this.panelCache||{};
  this.panelGap=false;
  return ids.map(id=>{
   if(attrs.sleepingPv?.includes(id)){
    delete this.panelCache[id];
    return 0;
   }
   const watts=pvWatts(hass.states[id],attrs.policy);
   if(watts!==null)this.panelCache[id]=watts;
   else this.panelGap=true;
   // An aggregate cannot establish the value of an unavailable individual panel.
   return attrs.control_status?.display_total?watts:(this.panelCache[id]??null);
  });
 }
 render(){
  if(!this.context)return;
  const {hass,registry,entryId,attrs}=this.context,v=liveView(attrs),s=v.settings,ids=controlsFor(registry,entryId);
  const plug=plugState(attrs),hasCar=plug==='connected';
  v.plugLabel=hasCar?null:plug==='empty'?'NoCar':'Anschluss ?';
  v.carImage=this.context.vehicleImage;v.batteryMinimum=attrs.policy?.battery_min_soc_pct;v.pvSources=this.pvSources(hass,attrs);
  const row=key=>hass.states[ids[key]],options=key=>row(key)?.attributes?.options||[];
  const disabled=key=>(['start','stop'].includes(key)?!v.active:!v.editable)||!ids[key]||!row(key)||row(key).state==='unavailable'||this.busy;
  const checkbox=(key,label)=>`<label class="live-hint"><input type="checkbox" data-check="${key}" ${row(key)?.state==='on'?'checked':''} ${disabled(key)?'disabled':''}> ${label}</label>`;
  const select=(key,label)=>`<div class="field"><label class="label" for="${key}">${label}</label><select id="${key}" data-select="${key}" ${disabled(key)||key==='vehicle'&&v.owned?'disabled':''}>${options(key).map(x=>`<option value="${esc(x)}" ${row(key)?.state===x?'selected':''}>${esc(x)}</option>`).join('')}</select></div>`;
  const segments=(key,label)=>`<div class="field"><div class="label">${label}</div><div class="segments ${key}" role="group" aria-label="${label}">${options(key).map(x=>`<button data-select-key="${key}" data-option="${esc(x)}" aria-pressed="${row(key)?.state===x}" ${disabled(key)?'disabled':''}>${esc(x)}</button>`).join('')}</div></div>`;
  const status=attrs.control_status||{}, hasSelector=!!ids.house_target_mode;
  const autoSource=hasSelector?row('house_target_mode')?.state==='Auto':v.externalTarget;
  const sourceControls=v.hasBattery&&hasSelector?segments('house_target_mode','Hausziel · Quelle'):'';
  const houseHelp=autoSource?`Automatisches Ziel ${Number.isFinite(status.target_input_pct)?fmt(status.target_input_pct,1)+' %':'nicht verfügbar'}. ${hasSelector?'Der Festwert gilt erst bei Fix.':'Quelle im Setup ändern.'}`:'Festwert für die SOC-Kurven.';
  const slider=(key,label,unit)=>{const a=row(key)?.attributes||{},n=Number(row(key)?.state),available=!disabled(key)&&!(key==='vehicle_target'&&!v.hasVehicleSoc);return `<div class="field"><label class="label" for="${key}">${label}<strong>${digital(Number.isFinite(n)?n:null)} <small>${unit}</small></strong></label><div class="slider-row"><button class="adjust" data-adjust="${key}" data-delta="${-(a.step||1)}" aria-label="${label} verringern" ${!available||n<=a.min?'disabled':''}>−</button><input id="${key}" data-number="${key}" type="range" min="${a.min??0}" max="${a.max??100}" step="${a.step??1}" value="${Number.isFinite(n)?n:0}" ${available?'':'disabled'}><button class="adjust" data-adjust="${key}" data-delta="${a.step||1}" aria-label="${label} erhöhen" ${!available||n>=a.max?'disabled':''}>+</button></div><div class="limits"><span>${a.min??'—'} ${unit}</span><span>${a.max??'—'} ${unit}</span></div></div>`;};
  const confirmed=attrs.control_status?.telemetry?.feedbackValid===true&&v.on&&v.current===attrs.policy?.min_current_a;
  const reason=attrs.control_status?.preheat_active?(confirmed?'PreCond · Wallbox freigegeben · '+v.current+' A bestätigt.':'PreCond · Mindeststrom noch nicht bestätigt · '+(reasons[v.reason]||v.reason||'Rückmeldung ausstehend')):v.reason.includes('_held')?'Fehlende Leistungswerte: letzter Regelwert bleibt erhalten.':reasons[v.reason]||v.reason.replaceAll('_',' ');
  const vehicleName=(attrs.control_status?.vehicles||[]).find(x=>x.id===attrs.control_status?.vehicle_id)?.name||row('vehicle')?.state||'Fahrzeug';
  const climate=climateAction(this.context),climateStop=climateAction(this.context,true);
  const plan=departureAction(this.context),planKey=JSON.stringify([entryId,climate.profile,plan?.entity]);
  if(this.planKey!==planKey){this.planKey=planKey;this.planOpen=false;this.planDraft=null;this.planMinutes=null;this.planDay=null;this.dayChosen=false;this.message='';}
  const days=departureDays(plan?.now),draft=this.planDraft??plan?.value??'';
  const dayLabel=days.find(d=>d.date===plan?.date)?.title||plan?.date;
  const selectedDay=this.planDay??(days.some(d=>d.date===plan?.date)?plan.date:defaultDay(plan?.now,draft));
  const minutes=this.planMinutes??(plan?.date?plan.minutes:plan?.duration)??10;
  const startDay=days.find(d=>d.date===plan?.start?.slice(0,10))?.title||plan?.start?.slice(0,10);
  const planLabel=({off:'Keine aktive Abfahrt',scheduled:'In HA geplant',starting:'Klimastart angefordert',
    running:'Klima läuft',stopping:'Klimastopp angefordert',done:'Klimatisierung beendet',
    skipped:'Termin übersprungen',missed:'Start verpasst',failed:'Auftrag fehlgeschlagen'})[plan?.status]||'Status unbekannt';
  const timeline=plan?.start?' · Start '+startDay+' '+plan.start.slice(11)+' → Abfahrt '+dayLabel+' '+plan.value+' Uhr · '+plan.minutes+' min':'';
  const climateLabel=({ready:'Sofort',active:'Aktiv',waiting:'Warte auf Fahrzeug',unsupported:'Keine Klimafunktion'})[climate.status]||'Anschluss prüfen';
  const genericVehicle=/fiat/i.test(vehicleName);if(genericVehicle&&!this.context.vehicleImage)v.carImage='data:image/svg+xml;charset=utf-8,'+encodeURIComponent(car);
  this.shadowRoot.innerHTML=`<style>${controlStyle(v)}.segments.house_target_mode{grid-template-columns:repeat(2,minmax(0,1fr))}.scc-power-pair{display:flex;flex-wrap:wrap;column-gap:14px;row-gap:3px;font-variant-numeric:tabular-nums}.scc-power-pair span{white-space:nowrap}
   .plug-state{display:flex;align-items:center;justify-content:center;gap:16px;padding:22px 10px;color:var(--sky);font-weight:600;font-size:23px}
   .plug-state svg{width:64px;height:72px}
   .vehicles{display:grid;grid-template-columns:repeat(auto-fit,minmax(230px,1fr));gap:10px;margin-bottom:14px}.vehicle-card{display:flex;flex-direction:column;gap:7px;align-items:flex-start;padding:14px;border:1px solid #477386;border-radius:12px;background:#102d3c;color:#e4f4fa;font:inherit;cursor:pointer}.vehicle-card[aria-pressed=true]{border-color:#8ce4c5}.vehicle-card small{font-size:10px;color:#9bb2c5}.vehicle-card span{font-size:13px}select{width:100%;padding:10px;border:1px solid #477386;border-radius:9px;background:#102d3c;color:#e4f4fa}input:disabled,select:disabled{opacity:.5}.live-header{display:flex;justify-content:space-between;align-items:center;margin-bottom:12px;color:#8ce4c5;font-size:12px}.live-header a{color:#8ed8fa}.live-hint{margin:8px 0;font-size:11px;color:#9bb2c5}.house-fields{grid-template-columns:1fr 1fr}.house-fields button{width:100%;margin-top:5px}.live-command{border:1px solid #477386;border-radius:6px;padding:3px 8px;color:#8ee6cf;font-weight:650}.controls{align-self:start}.field{margin-bottom:14px}.status{max-width:60%;text-align:right}.reason{overflow-wrap:anywhere}.error{overflow-wrap:anywhere}.message{font-size:12px;color:#9bd9e9;min-height:20px;margin-top:8px}

   .car img{width:100%;height:90px;object-fit:contain;display:block}.controls{padding:14px}.controls h2{font-size:16px;margin:0 0 10px}.controls .field{margin-bottom:10px}.controls .label{font-size:11px;margin-bottom:4px}.controls .label strong{font-size:18px}.controls select{padding:7px 9px;font-size:12px;border-radius:7px}.controls .segments{padding:3px;gap:3px;border-radius:9px}.controls .segments button{min-height:32px;font-size:12px;padding:4px 7px}.controls .slider-row{gap:7px}.controls .slider-row input{height:20px}.controls .adjust{width:27px;height:27px;font-size:17px;border-radius:7px}.controls .limits{margin:2px 34px 0;font-size:9px}.controls .help{font-size:10px;line-height:1.4;margin-top:5px;min-height:0}.controls .live-hint{font-size:10px;margin:6px 0}.controls .house-settings{padding:10px;margin:10px 0;border-radius:9px}.controls .house-metrics{gap:6px}.controls .house-metrics b{font-size:15px}.controls .house-fields{gap:7px}.controls .house-fields input{padding:5px;font-size:12px}.controls .house-fields button{padding:5px;font-size:11px}.controls .buttons{gap:7px;margin-top:10px}.controls .buttons button{min-height:37px;font-size:12px;border-radius:9px}.controls .state-note,.controls .message{font-size:10px;margin-top:6px;min-height:0}.controls input[type=checkbox]{accent-color:#82e0c3;width:13px;height:13px;vertical-align:middle}@media(min-width:850px){.layout{grid-template-columns:minmax(0,1fr) minmax(285px,335px);gap:14px}}
  .climate-line{display:flex;align-items:center;gap:8px;flex-wrap:wrap;margin:8px 0}
  .climate-line button{font:inherit;font-weight:600;background:#14384c;border:1px solid #46c6fa;border-radius:9px;color:#99e1ff;padding:9px 14px;cursor:pointer}
  .climate-line button:disabled{opacity:.68;cursor:default}
  .departure-row{display:flex;flex-wrap:wrap;gap:6px;align-items:center;width:100%;margin-bottom:4px}
  .departure-row small{width:100%;color:#aac9da}
  .departure-row label{font-size:12px}
  .plan-state{width:100%;font-size:13px;font-weight:600;color:#bdd2df}
  .plan-state.running,.plan-state.scheduled{color:#70edb0}
  .plan-state.starting,.plan-state.stopping{color:#ffd27b}
  .plan-state.skipped,.plan-state.failed,.plan-state.missed{color:#ffb5a9}
  .departure-row select,.departure-row input{color-scheme:dark;font:inherit;font-size:15px;color:inherit;background:#102633;border:1px solid #477385;border-radius:7px;padding:6px}
  .climate-line button{padding:7px 10px;font-size:13px}
  .climate-line .climate-stop{color:#ffb6b0;background:#3b2027;border-color:#ff817b}
  .climate-line .climate-stop:disabled{color:#aac9da;background:transparent;border-color:#547485}
  .climate-line button.active{border-color:#59dabb;color:#78f3ce}
  </style><div class="live-header"><span>${this.context.simulation?'SCC · Simulation':v.active?'SCC · echte HA-Bedienung':'SCC · Beobachtung'} · ${esc(this.context.title||'Ladestation')}</span>${this.context.simulation?'<b>Keine Geräteverbindung</b>':'<a href="/config/integrations/integration/carcharge_observer">Einrichtung</a>'}</div>
  ${this.panelGap?'<div class="live-hint" role="status">'+(attrs.control_status?.display_total?'PV gesamt aus Summensensor · Einzelquelle fehlt.':'PV-Einzelquelle fehlt · letzte Werte, sofern vorhanden.')+'</div>':''}
  ${v.heldFields?.length?'<div class="live-hint" role="status">Datenlücke · letzte gültige Messwerte bleiben sichtbar.</div>':''}
  ${this.error?`<div class="error" role="alert">${esc(this.error)}</div>`:''}
  ${hasCar?`<div class="vehicles">${(attrs.control_status?.vehicles||[]).map(p=>`<button class="vehicle-card" data-vehicle-option="${esc(p.name)}" aria-pressed="${p.id===attrs.control_status?.vehicle_id}" ${disabled('vehicle')||v.owned?'disabled':''}><b>${esc(p.name)}</b><span>SOC ${digital(p.soc)} % · SCC-Ziel ${fmt(p.target,0)} %</span><small>${p.soc_fresh?'Messwert verfügbar':'Letzter bekannter Messwert'}${p.updated_at?' · '+esc(new Date(p.updated_at).toLocaleString('de-DE')):''}</small></button>`).join('')}</div>`:''}
  <div class="layout"><section class="panel monitor">
  ${hasCar?`<div class="top"><span class="eyebrow">${esc(vehicleName)}</span><span class="status"><i class="dot"></i>${esc(v.status)}</span></div>
  <div class="hero"><div class="car">${this.context.vehicleImage?`<img src="${esc(this.context.vehicleImage)}" alt="Mercedes-Benz">`:genericVehicle?car:mercedesArtwork}</div><div class="power"><span class="eyebrow">Ladeleistung</span><div><strong data-power>${digital(Number.isFinite(v.power)?v.power/1000:null,1)}</strong><span class="unit">kW</span></div><small>${fmt(v.current,0)} A Soll · ${fmt(v.phases,0)} PH bestätigt</small></div></div>
  <div class="batteryline"><div class="batterylabel"><span><b data-auto-soc>${digital(v.vehicleSoc)} <small>%</small></b> Auto-SOC</span><span>${v.hasVehicleSoc?'Ziel '+fmt(v.target,0)+' %':'Keine SOC-Quelle'}</span></div><div class="track"><div class="fill" style="width:${v.vehicleSoc??0}%"></div>${v.hasVehicleSoc?`<i class="marker" style="left:${v.target}%"></i>`:''}</div><div class="caption"><span>${v.hasVehicleSoc?'SOC des gewählten Fahrzeugs':'Phase, Strom und Ein/Aus'}</span><span>${v.hasVehicleSoc&&v.vehicleSoc!==null?'Noch '+fmt(Math.max(0,v.target-v.vehicleSoc),0)+' Prozentpunkte':''}</span></div></div>
`:`<div class="plug-state" role="status">${wallboxIcon}<span>${v.plugLabel}</span></div>`}
  <div class="pvflow-wrap">${pvFlowView(v)}</div><div class="stats"><div><span>PV</span><b>${digital(Number.isFinite(v.pv)?v.pv/1000:null,1)} <small>kW</small></b></div><div><span>Sollstrom</span><b>${digital(v.current)} <small>A</small></b></div><div><span>Phasen</span><b>${fmt(v.phases,0)} PH</b></div><div><span>PV-Regelung</span><b class="live-command">${esc(v.pvCommand)}</b></div></div><div class="reason">${esc(reason||'Start gibt den gewählten Lademodus frei.')}<div class="live-hint scc-power-pair">${[['Fast','surplus_fast_w'],['Slow','surplus_slow_w'],['PV On','pv_on_w'],['PV Off','pv_off_w']].map(([label,key])=>`<span>${label} <b>${Number.isFinite(status[key])?fmt(status[key],0)+' W':'—'}</b></span>`).join('')}${status.data_held||status.calculation_held?' · letzte Werte':''}</div></div></section>
  <section class="panel controls"><h2>So möchtest du laden</h2>${hasCar?select('vehicle','Fahrzeug'):''}${select('wallbox_profile','Wallboxprofil · dauerhaft gespeichert')}${segments('mode','Lademodus')}
  <p class="help">${s.mode==='MAN'?'MAN lädt mit deiner Stromvorgabe, auch mit Netzstrom. Mit SOC-Quelle endet die Ladung am Auto-Ziel.':'AUTO nutzt Überschuss und die eingerichteten Hausbatterie-SOC-Kurven.'}</p>
  ${hasCar&&v.active?`<div class="climate-line">
    <strong>PreCond</strong>
    <button type="button" class="${climate.status==='active'?'active':''}" data-climate ${this.busy||climate.status!=='ready'?'disabled':''}>${climateLabel}</button>
    ${climateStop.entity?`<button type="button" class="climate-stop" aria-label="Stop (Klimatisierung)" title="Nur Klimatisierung stoppen" data-climate-stop ${this.busy||climateStop.status!=='active'?'disabled':''}>${climateStop.status==='waiting'?'Stopp angefordert':'Stop'}</button>`:''}
    ${plan?`<button type="button" data-plan-toggle aria-expanded="${this.planOpen}" class="${this.planOpen?'active':''}">Abfahrt${plan.value?' · '+esc(plan.value):''}</button>`:''}
    <small>${esc(vehicleName)}</small>
    ${plan?`<div class="plan-state ${esc(plan.status)}" role="status">${esc(planLabel+timeline)}</div>`:''}
    ${plan&&this.planOpen?`<div class="departure-row">
     ${plan.dated?`<label>Wochentag <select data-plan-day aria-label="Wochentag der Abfahrt" ${this.busy||!plan.ready?'disabled':''}>${days.map(d=>`<option value="${d.date}" ${d.date===selectedDay?'selected':''}>${d.label}</option>`).join('')}</select></label>`:''}
     <label>Abfahrt <input type="time" aria-label="Abfahrtszeit" step="60" data-departure value="${esc(draft)}" ${this.busy||!plan.ready?'disabled':''}></label>
     <label>Vorlauf <select data-plan-duration aria-label="Vorlauf in Minuten" ${this.busy||!plan.ready?'disabled':''}>${Array.from({length:26},(_,i)=>`<option value="${i+5}" ${minutes===i+5?'selected':''}>${i+5} min</option>`).join('')}</select></label>
     <button type="button" data-plan-send ${this.busy||!plan.ready?'disabled':''}>${plan.canCancel?'Ändern':'Planen'}</button>
     ${plan.canCancel?`<button type="button" data-plan-cancel ${this.busy?'disabled':''}>Löschen</button>`:''}
     <small>${esc(plan.detail||(!['starting','running','stopping'].includes(plan.status)&&plan.blocked)||'Einmalig · HA startet vor der Abfahrt und stoppt die selbst gestartete Klimatisierung zur Abfahrt.')}</small>
    </div>`:''}
  </div>`:''}
  ${checkbox('preheat_grid','PreCond aus dem Netz erlauben')}<p class="help">Nur mit eingerichtetem Klimasignal und bestätigtem Fahrzeug an dieser Wallbox. Mindeststrom für maximal 30 Minuten, auch über dem Auto-Ziel.</p>
  ${checkbox('sun_mode_switch','Sonnenaufgang → AUTO · Sonnenuntergang → MAN')}${s.mode==='MAN'&&s.manual_three_phase?'<div class="field"><div class="label">Phasen · MAN</div><strong>3 PH</strong></div>':segments('phase','Phasen')}${slider('current',s.mode==='MAN'?'Ladestrom':'Stromobergrenze','A')}${hasCar?slider('vehicle_target','Ziel-SOC Auto','%'):''}
  <section class="house-settings">${s.mode==='MAN'?`${checkbox('battery_use','Batterie im MAN-Modus nutzen')}${slider('battery_soc_limit','MAN Batterie nutzen bis','%')}<p class="help">${attrs.control_status?.battery_control_available?'Ohne Haken oder ab SOC-Untergrenze: Entladestrom wird auf den eingerichteten Wert begrenzt.':'Entladestrom-Reading im Setup zuordnen. Ohne steuerbare Begrenzung bleibt die allgemeine Reserve maßgeblich.'}</p>`:`${sourceControls}<div class="house-title">Hausbatterie${v.hasBattery?'':' · nicht eingerichtet'}</div><div class="house-metrics"><div><span>Aktuell</span><b>${digital(v.batterySoc)} <small>%</small></b></div><div><span>Ziel + Offset</span><b>${digital(v.batteryTarget)} <small>%</small></b></div><div><span>Reserve</span><b>${digital(v.reserve)} <small>%</small></b></div></div><div class="house-fields">${[['house_target',hasSelector?'Festwert':'Ziel'],['reserve','Reserve']].map(([key,label])=>`<label>${label} (%)<input type="number" id="${key}" min="${row(key)?.attributes.min??0}" max="${row(key)?.attributes.max??100}" step="1" value="${esc(this.drafts[key]??row(key)?.state??'')}" ${disabled(key)||!v.hasBattery||key==='house_target'&&v.externalTarget&&!hasSelector?'disabled':''}><button data-set="${key}" ${disabled(key)||!v.hasBattery||key==='house_target'&&v.externalTarget&&!hasSelector?'disabled':''}>Setzen</button></label>`).join('')}</div><p class="help">${houseHelp} Reserve hat Vorrang.</p>`}</section>
  <div class="buttons"><button class="start" data-command="start" ${disabled('start')||!v.canStart?'disabled':''}>▶ ${v.armed?'Aktiv':v.on?'Übernehmen':'Start'}</button><button class="stop" data-command="stop" >■ Stop</button></div><p class="state-note">${!v.active?'Live-Beobachtung · Vorgaben gespeichert, keine Wallboxbefehle.':v.owned?'SCC führt diese Ladesitzung.':this.context.autoTakeoverAfter>0?'Laufende externe Ladung: Übernahme '+this.context.autoTakeoverAfter+' s nach der letzten Slider-Bedienung. Stromvorgabe nach '+fmt(s.current_delay??attrs.policy?.current_change_delay_s??30,0)+' s Ruhe.':'Laufende externe Ladung mit Übernehmen weiterführen.'}</p><div class="message" role="status">${esc(this.message)}</div><p class="help">Automatische Phasenwechsel frühestens nach 6 Minuten. Manuell ohne Zeitsperre; immer erst stoppen, Stromfreiheit und Phasenrückmeldung bestätigen.</p>
  </section></div>`;
  const all=x=>this.shadowRoot.querySelectorAll(x),q=x=>this.shadowRoot.querySelector(x);
  all('[data-vehicle-option]').forEach(b=>b.onclick=()=>this.send('vehicle',b.dataset.vehicleOption));
  const toggle=q('[data-plan-toggle]');
  if(toggle)toggle.onclick=()=>{this.planOpen=!this.planOpen;this.planDraft=null;this.planMinutes=null;this.planDay=null;this.dayChosen=false;this.render();};
  const clock=q('[data-departure]');
  const duration=q('[data-plan-duration]');
  if(duration)duration.onchange=()=>{this.planMinutes=Number(duration.value);};
  const day=q('[data-plan-day]');
  if(day)day.onchange=()=>{this.planDay=day.value;this.dayChosen=true;};
  if(clock)clock.oninput=()=>{
   this.planDraft=clock.value;
   if(plan?.dated&&!this.dayChosen&&!plan.date&&day){this.planDay=defaultDay(plan.now,clock.value);day.value=this.planDay;}
  };
  for(const key of ['send','cancel']){
   const b=q('[data-plan-'+key+']');
   if(b)b.onclick=async()=>{
    if(this.busy||b.disabled)return;
    const value=key==='cancel'?null:clock.value;
    const date=plan?.dated?(this.planDay||day?.value||selectedDay):null;
    this.takeover.cancel();this.busy=true;this.error='';this.message='';this.render();
    try{
     await sendDeparture(this.context,plan,value,date,this.planMinutes??minutes);
     if(this.planKey===planKey){
      this.planDraft=null;this.planMinutes=null;this.planDay=null;this.dayChosen=false;
      this.message=this.context.simulation?'Simulation aktualisiert.':'Abfahrtsstatus bei PreCond prüfen.';
     }
    }catch(e){this.error=e.message||String(e);}
    finally{this.busy=false;this.render();}
   };
  }
  const bindClimate=(selector,action,send,verb)=>{
   const button=q(selector);
   if(button)button.onclick=async()=>{
    if(this.busy||button.disabled)return;
    this.takeover.cancel();
    this.busy=true;this.error='';this.message=verb+' wird angefordert …';this.render();
    try{
     await send(this.context,action);
     if(this.context.entryId===entryId&&climateAction(this.context).profile===action.profile)
      this.message=verb+' angefordert. Der Klimastatus kommt vom Fahrzeug.';
     else this.message='';
    }catch(e){this.error=e.message||String(e);this.message='';}
    finally{this.busy=false;this.render();}
   };
  };
  bindClimate('[data-climate]',climate,startClimate,'Klimastart');
  bindClimate('[data-climate-stop]',climateStop,stopClimate,'Klimastopp');
  all('[data-check]').forEach(b=>b.onchange=()=>this.send(b.dataset.check,b.checked));
  all('[data-command]').forEach(b=>b.onclick=()=>this.send(b.dataset.command));
  all('[data-select]').forEach(b=>b.onchange=()=>this.send(b.dataset.select,b.value));
  all('[data-select-key]').forEach(b=>b.onclick=()=>this.send(b.dataset.selectKey,b.dataset.option));
  all('[data-number]').forEach(b=>{b.oninput=()=>{this.sliderActivity();const label=this.shadowRoot.querySelector('label[for="'+b.dataset.number+'"] strong');if(label)label.textContent=b.value+' '+(b.dataset.number==='current'?'A':'%');};b.onchange=()=>{this.sliderActivity();this.send(b.dataset.number,Number(b.value));};});
  all('[data-adjust]').forEach(b=>b.onclick=()=>{this.sliderActivity();this.send(b.dataset.adjust,Number(row(b.dataset.adjust).state)+Number(b.dataset.delta));});
  for(const key of ['house_target','reserve']){const input=q('#'+key);if(input)input.oninput=e=>{this.drafts[key]=e.target.value;};}
  all('[data-set]').forEach(b=>b.onclick=()=>this.send(b.dataset.set,q('#'+b.dataset.set).value.trim()===''?NaN:Number(q('#'+b.dataset.set).value)));
 }
}
if(!customElements.get('scc-live-control-v21'))customElements.define('scc-live-control-v21',SCCLiveControl);
