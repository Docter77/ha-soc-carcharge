import {VirtualCharger} from './carcharge-simulator-v7.mjs';

const KEY='carcharge.virtual-only.session.target.v7';

const esc=x=>String(x??'—').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));

const n=(x,d=0)=>Number(x).toLocaleString('de-DE',{minimumFractionDigits:d,maximumFractionDigits:d});

const clock=t=>`${String(Math.floor(t/3600)).padStart(2,'0')}:${String(Math.floor(t/60)%60).padStart(2,'0')}:${String(t%60).padStart(2,'0')}`;

const reasons={soc_target_hold_minimum:'HOLD · sofort Mindeststrom',physical_power_limit:'Leistungsgrenze unter Mindeststrom',disabled:'Simulation gestoppt',qualifying_surplus:'Überschuss bestätigen',current_target:'Virtuellen Sollstrom anpassen',current_stabilizing:'Stromziel 40 s stabil bestätigen',ready:'Virtuelle Ladung freigeben',charging:'Ladung läuft',charging_full_battery:'Vollakku · Ladung bleibt freigegeben',cloud_grace:'Kurze Wolke abwarten',surplus_shortage:'Zu wenig Überschuss · Stopp',insufficient_surplus:'Warten auf Sonnenstrom',vehicle_soc_target_reached:'Auto-SOC-Ziel erreicht',vehicle_soc_invalid_held:'Auto-SOC fehlt · Zustand halten',vehicle_soc_invalid_held_notice:'Auto-SOC fehlt · Hinweis, Zustand halten',vehicle_soc_target_required:'Auto-SOC-Ziel erforderlich',unplugged:'Virtuelles Fahrzeug abgesteckt',battery_reserve:'Hausbatteriereserve erreicht',restart_reconciliation_required:'Neustart · frische Rückmeldung abwarten',charger_feedback_invalid:'Rückmeldung veraltet',charger_feedback_invalid_stop_unconfirmed:'Stopp angefordert · Bestätigung fehlt',manual_session_invalid:'Energiezähler prüfen',manual_session_invalid_stop_unconfirmed:'Zählerfehler · Stopp angefordert'};

export class CarChargeSimulator extends HTMLElement {

 constructor(){super();this.attachShadow({mode:'open'});this.sim=new VirtualCharger();this.draft={mode:'pv',target:80,current:16,reserve:30};this.message='Bereit. Die virtuelle Uhr steht, bis du sie weiterstellst.';}

 connectedCallback(){if(!this.shadowRoot.firstChild)this.render();}
 syncDraft(){const s=this.sim;this.draft={mode:s.mode==='off'?'pv':s.mode,target:s.target,current:s.current,reserve:s.config.reserve_pct};}

 act(e){try{this.sim.apply(e);this.message='';}catch(error){this.message=error.message;}this.render();}

 scenario(name){
  const s=new VirtualCharger(),start={type:'start',mode:'pv',target:80,current:16,reserve:30};
  const env=(key,value)=>s.apply({type:'environment',key,value}),step=seconds=>s.apply({type:'step',seconds});
  if(name==='target'){env('vehicle_soc',79.9);step(20);s.apply({...start,mode:'manual_soc'});step(300);}
  else if(name==='direct'){env('vehicle_soc_available',false);s.apply({...start,mode:'manual_direct'});step(300);}
  else if(name==='full'){env('soc',96);env('pv_w',0);step(20);s.apply(start);step(120);env('soc',95);step(600);}
  else if(name==='reserve'){env('soc',30);step(20);s.apply(start);step(100);env('soc',31.9);step(120);}
  else if(name==='phases'||name==='small'){env('soc',90);if(name==='small'){env('pv_peak_w',3500);env('pv_w',3000);}step(20);s.apply(start);step(600);}
  else {
   if(name==='ack')env('drop_commands',true);
   if(name==='current_rules')env('soc',96);
   s.apply(start);step(180);
   if(name==='soc_target'){env('target_soc_pct',85);env('target_offset_pct',10);step(300);env('target_soc_pct',50);env('target_offset_pct',0);step(180);}
   if(name==='fast_slow'){env('pv_w',800);step(20);}
   if(name==='cloud'){env('pv_w',1000);step(120);env('pv_w',8000);step(180);}
   if(name==='data'){env('surplus_telemetry',false);for(let i=0;i<4;i++)step(1800);}
   if(name==='wobble')for(let i=0;i<60;i++){env('pv_w',i%2?7900:8600);step(20);}
   if(name==='ack')step(510);
   if(name==='unplug'){s.apply({type:'plug',connected:false});step(30);}
   if(name==='restart'){s.apply({type:'restart'});step(10);}
  }
  this.sim=s;this.syncDraft();this.message='Testfall vollständig virtuell berechnet.';this.render();
 }

 download(name,data){const url=URL.createObjectURL(new Blob([JSON.stringify(data,null,2)],{type:'application/json'})),a=document.createElement('a');a.href=url;a.download=name;a.click();setTimeout(()=>URL.revokeObjectURL(url),1000);}

 render(){

  const s=this.sim,f=s.feedback,p=s.plant,phase=s.fault?'Störung':s.power>0?'Lädt':p.connected?'Bereit':'Abgesteckt';

  const pending=s.pending,confirmed=pending?.acknowledged,age=s.now-f.charger.observed_at;

  const stat=(label,value,unit='',tone='')=>`<div class="stat ${tone}"><span>${label}</span><strong>${esc(value)} <small>${unit}</small></strong></div>`;

  const field=(label,key,value,min,max,step=1)=>`<label>${label}<input data-env="${key}" type="number" min="${min}" max="${max}" step="${step}" value="${value}"></label>`;

  const trace=s.trace,first=trace[0]?.snapshot.now??0,last=s.now,span=Math.max(1,last-first);

  const path=key=>trace.map((r,i)=>`${i?'L':'M'}${(8+(r.snapshot.now-first)/span*584).toFixed(2)},${(110-Math.min(16000,Math.max(0,key(r)))/16000*96).toFixed(2)}`).join(' ');

  const open=this.shadowRoot.querySelector('details')?.open;

  this.shadowRoot.innerHTML=`<style>

   :host{display:block;color:var(--primary-text-color,#e4edf4);font-family:system-ui}*{box-sizing:border-box}[hidden]{display:none!important}

   .intro{display:flex;align-items:flex-start;justify-content:space-between;gap:14px;margin:2px 0 20px}h2{font-size:23px;margin:0 0 7px;font-weight:650}h3{font-size:15px;margin:0 0 16px}.muted,p{color:var(--secondary-text-color,#a0acb9);font-size:12px;line-height:1.55;margin:5px 0}.badge{white-space:nowrap;border:1px solid #54c7a250;background:#54c7a212;color:#45b68e;border-radius:20px;padding:7px 12px;font-size:11px}

   .stats{display:grid;grid-template-columns:repeat(4,1fr);gap:10px;margin-bottom:16px}.stat{padding:16px;border:1px solid var(--divider-color,#34444f);border-radius:12px;min-width:0;background:var(--ha-card-background,var(--card-background-color,#fff))}.stat span{font-size:11px;color:var(--secondary-text-color,#a0acb9);display:block;margin-bottom:9px}.stat strong{font-size:24px;font-variant-numeric:tabular-nums;overflow-wrap:anywhere}.stat small{font-size:12px;font-weight:400}.blue strong{color:#39aee8}.green strong{color:#42ba91}

   .layout{display:grid;grid-template-columns:minmax(0,1.3fr) minmax(0,1fr);gap:16px}.box{padding:20px;border:1px solid var(--divider-color,#34444f);border-radius:14px;margin-bottom:16px;background:var(--ha-card-background,var(--card-background-color,#fff));min-width:0}.row{display:flex;flex-wrap:wrap;gap:8px;align-items:center}.controls{margin-top:20px}.fields{display:grid;grid-template-columns:1fr 1fr;gap:15px;margin:17px 0}label{font-size:12px;color:var(--secondary-text-color,#a0acb9)}input,select{display:block;width:100%;margin-top:7px;padding:10px;border:1px solid var(--divider-color,#40515d);border-radius:7px;background:var(--card-background-color,#14232d);color:var(--primary-text-color,#e4edf4);font:inherit;font-size:16px}input[type=checkbox]{display:inline;width:auto;margin:0 7px 0 0}.check{display:flex;align-items:center;margin:15px 0}

   button{font:inherit;font-size:12px;cursor:pointer;padding:10px 12px;border:1px solid var(--divider-color,#40515d);border-radius:8px;background:var(--card-background-color,#14232d);color:var(--primary-text-color,#e4edf4)}button:hover{border-color:#39aee8}button:focus-visible,input:focus-visible,select:focus-visible{outline:2px solid #39aee8;outline-offset:2px}button.primary{background:#1283b7;color:white;border-color:#1283b7}button[aria-pressed=true]{border-color:#39aee8;background:#39aee81a}.notice{border-left:3px solid #39aee8;background:#39aee80c;border-radius:6px;padding:12px 14px;margin:16px 0;font-size:13px;line-height:1.5}.notice.error{border-color:#df9252}.notice strong{display:block;margin-bottom:5px}.notice code{font-size:10px;overflow-wrap:anywhere;color:var(--secondary-text-color,#a0acb9)}.clock{font-variant-numeric:tabular-nums;font-size:17px;letter-spacing:1px;margin-left:auto}

   dl{display:grid;grid-template-columns:1fr auto;gap:11px;font-size:12px;margin:16px 0}dt{color:var(--secondary-text-color,#a0acb9)}dd{margin:0;text-align:right;font-variant-numeric:tabular-nums}hr{border:0;border-top:1px solid var(--divider-color,#40515d);margin:19px 0}.flow{display:flex;align-items:center;justify-content:space-between;gap:6px;padding:14px 0}.node{border:1px solid #39aee84d;border-radius:11px;padding:12px;text-align:center;min-width:0;flex:1}.node b{display:block;font-size:19px;color:#39aee8}.node small{font-size:10px;color:var(--secondary-text-color,#a0acb9)}.arrow{color:#39aee8;font-size:22px}.mini-chart{width:100%;height:auto}.legend{display:flex;justify-content:space-between;font-size:10px;color:var(--secondary-text-color,#a0acb9)}.legend .pv{color:#42ba91}.legend .ev{color:#39aee8}.cases button{padding:8px 10px}.storage{margin-top:16px}.message{min-height:20px;color:var(--primary-text-color,#e4edf4);font-size:12px}summary{cursor:pointer;font-size:13px}.trace{overflow:auto;max-height:300px;margin-top:12px}table{border-collapse:collapse;font-size:11px;width:100%}td,th{text-align:left;padding:8px;border-bottom:1px solid var(--divider-color,#40515d)}td{overflow-wrap:anywhere}td:first-child{white-space:nowrap}.footer{font-size:11px;margin-top:16px}

   @media(max-width:750px){.layout{grid-template-columns:1fr;gap:0}.stats{grid-template-columns:repeat(2,1fr)}.stat{padding:13px}.stat strong{font-size:21px}.intro{flex-direction:column;gap:5px}.box{padding:15px}.clock{width:100%;margin:7px 0}.fields{gap:12px}.node{padding:10px 6px}}

  </style>

  <header class="intro"><div><h2>Virtuelles Ladelabor</h2><p>SOC-Kurven, einfacher Überschuss und MAN testen. Nur virtuelle Fahrzeuge und Messwerte.</p></div><span class="badge">100 % simuliert</span></header>

  <div class="stats">${stat('Virtuelle Wallbox',phase,'',s.fault?'':'green')}${stat('Tatsächliche virtuelle Leistung',n(s.power/1000,2),'kW','blue')}${stat('Bestätigte Sitzungsenergie',n(s.delivered,3),'kWh')}${stat('Virtuelle Laufzeit',clock(s.now))}</div>

  <div class="layout"><div><section class="box"><h3>Virtueller Ladeauftrag</h3>

   <div class="row"><button data-mode="pv" aria-pressed="${this.draft.mode==='pv'}">PV-Regelung</button><button data-mode="manual" aria-pressed="${this.draft.mode.startsWith('manual')}">MAN · Autoladen</button></div>

   <div class="fields"><label>Stromlimit · A<input data-draft="current" type="number" min="6" max="16" step="1" value="${this.draft.current}"></label><label>Auto-Ziel-SOC · %<input data-draft="target" type="number" min="1" max="100" step="1" value="${this.draft.target}" ${this.draft.mode==='pv'||!s.env.vehicle_soc_available?'disabled':''}></label></div>

   <label>Hausbatteriereserve<select data-draft="reserve">${[...new Set([20,30,35,40,50,this.draft.reserve].filter(x=>x!==null))].sort((a,b)=>a-b).map(x=>`<option value="${x}" ${this.draft.reserve===x?'selected':''}>${x} %</option>`).join('')}</select></label>

   <div class="row controls"><button class="primary" data-action="start">Simulation starten</button><button data-action="stop">Virtuell stoppen</button></div>

   <div class="notice ${s.fault||s.session?.fault?'error':''}"><strong>${esc(s.fault?'Bestätigung fehlt · Fehler gespeichert':reasons[s.decision.reason]||(s.decision.reason.endsWith('_held_notice')?'Daten fehlen länger als 2 min · Ladung unverändert':s.decision.reason.endsWith('_held')?'Letzten Wert halten · Ladung unverändert':s.decision.reason))}</strong><code>${esc(s.session?.fault||s.fault||s.decision.reason)}</code></div>

   <h3>Virtuelle Zeit weiterstellen</h3><div class="row"><button data-step="5">+5 s</button><button data-step="60">+1 min</button><button data-step="600">+10 min</button><button data-step="1800">+30 min</button></div><p>Kein Hintergrundlauf. Überschuss alle 20 s, Wallbox-Rückmeldung alle 5 s; Befehle mit Verzögerung.</p>

  </section><section class="box"><h3>Umgebung und Störungen</h3><div class="fields">${field('PV-Leistung · W','pv_w',s.env.pv_w,0,30000,100)}${field('Hausverbrauch · W','house_w',s.env.house_w,0,20000,100)}${field('Batterie-SOC · %','soc',s.env.soc,0,100)}${field('Vollakku ab · %','full_soc',s.env.full_soc,40,100)}${field('Ziel-SOC · %','target_soc_pct',s.env.target_soc_pct,0,100)}${field('Ziel-Offset · Prozentpunkte','target_offset_pct',s.env.target_offset_pct,-50,70,.5)}${field('Slow für Ein/Aus · s','surplus_slow_tau_s',s.env.surplus_slow_tau_s,0,3600)}${field('Fast für Strom · s','surplus_fast_tau_s',s.env.surplus_fast_tau_s,0,3600)}${field('Auto-SOC · %','vehicle_soc',s.env.vehicle_soc,0,100,.1)}${field('Autobatterie · kWh','vehicle_capacity_kwh',s.env.vehicle_capacity_kwh,5,200)}${field('PV-Anlagengröße · Wp','pv_peak_w',s.env.pv_peak_w,500,100000,100)}${field('Wechselrichtergrenze · W','inverter_limit_w',s.env.inverter_limit_w,500,100000,100)}${field('Befehl verzögern · s','ack_delay_s',s.env.ack_delay_s,1,60)}</div>

   <p>Vollakku, Reserve, Strom-Min/Max und HOLD-Schutz sind feste Regeln. Automatische Phasenwechsel frühestens alle 6 Minuten; manuell ohne Zeitsperre.</p><label class="check"><input type="checkbox" data-env="target_enabled" ${s.env.target_enabled?'checked':''}> SOC-Kurven (aus = einfacher Überschuss)</label><label>MAN · Phasen<select data-env="manual_phases"><option value="1" ${s.env.manual_phases===1?'selected':''}>1 Phase</option><option value="3" ${s.env.manual_phases===3?'selected':''}>3 Phasen</option></select></label><label class="check"><input type="checkbox" data-env="vehicle_soc_available" ${s.env.vehicle_soc_available?'checked':''}> Fahrzeug hat SOC-Quelle (für nächsten MAN-Start)</label><label class="check"><input type="checkbox" data-env="vehicle_soc_signal" ${s.env.vehicle_soc_signal?'checked':''}> Auto-SOC wird übertragen</label><label class="check"><input type="checkbox" data-env="surplus_telemetry" ${s.env.surplus_telemetry?'checked':''}> Überschussdaten kommen an (20 s)</label><label class="check"><input type="checkbox" data-env="telemetry" ${s.env.telemetry?'checked':''}> Wallbox-Rückmeldung kommt an (5 s)</label><label class="check"><input type="checkbox" data-env="drop_commands" ${s.env.drop_commands?'checked':''}> Virtuelle Befehle verlieren</label>

   <div class="row"><button data-action="plug">${p.connected?'Virtuell abstecken':'Virtuell anstecken'}</button><button data-action="restart">Regler-Neustart simulieren</button><button data-action="meter_reset">Zählerreset simulieren</button></div>

  </section></div><div><section class="box"><h3>Virtuelle Anlage · keine Livewerte</h3><div class="flow"><div class="node"><small>Sonnenstrom</small><b>${n(s.env.pv_w/1000,1)} <small>kW</small></b></div><span class="arrow">→</span><div class="node"><small>Ladepunkt</small><b>${n(s.power/1000,1)} <small>kW</small></b></div></div>

   <dl><dt>Schwellenstatus</dt><dd>${s.mode.startsWith('manual_')?'MAN':s.ruleMemory.power_missing_since!==null?'HOLD · Daten':s.ruleMemory.full_battery_active?'ON · Vollakku':s.ruleMemory.pv_on_w===null?'—':s.ruleMemory.surplus_slow_w>=s.ruleMemory.pv_on_w?'ON':s.ruleMemory.surplus_slow_w<s.ruleMemory.pv_off_w?'OFF':'HOLD'}</dd><dt>Aktiver Modus</dt><dd>${s.mode==='off'?'Aus':s.mode==='pv'?(s.config.target_enabled?'PV · SOC-Kurven':'Einfacher Überschuss'):s.mode==='manual_soc'?'MAN · Auto-SOC':'MAN · direkt'}</dd><dt>Physischer Sollstrom</dt><dd>${p.current_a} A · ${p.phases} Phasen</dd><dt>Letzte gemeldete Freigabe</dt><dd>${f.charger.allowed?'Ein':'Aus'}</dd><dt>Alter der Rückmeldung</dt><dd>${age} s${age>20?' · veraltet':''}</dd><dt>Befehlsbestätigung</dt><dd>${!pending?'Kein Auftrag':confirmed?'Bestätigt':`Ausstehend · Versuch ${pending.attempts}/3`}</dd><dt>Auto-SOC / Ziel</dt><dd>${n(s.env.vehicle_soc,1)} / ${s.mode==='manual_soc'?n(s.target):'—'} %</dd><dt>Phasensteuerung</dt><dd>${esc(s.phaseDecision.reason)} · Ziel ${s.phaseDecision.target??'—'}</dd><dt>Sperrzeit</dt><dd>${s.phaseState.last_switch===null?'—':Math.max(0,360-(s.now-s.phaseState.last_switch))+' s'}</dd><dt>SurPlus Fast / Slow</dt><dd>${n(s.ruleMemory.surplus_fast_w??0)} / ${n(s.ruleMemory.surplus_slow_w??0)} W</dd><dt>PV On / PV Off</dt><dd>${n(s.ruleMemory.pv_on_w??0)} / ${n(s.ruleMemory.pv_off_w??0)} W</dd><dt>Virtueller Gesamtzähler</dt><dd>${n(p.meter_kwh,3)} kWh</dd></dl>

   <svg class="mini-chart" viewBox="0 0 600 125" role="img" aria-label="Verlauf von verfügbarem Überschuss und gemeldeter Ladeleistung"><path d="M8,14 H592 M8,62 H592 M8,110 H592" fill="none" stroke="currentColor" opacity=".1"/><path d="${path(r=>r.decision.available_w??0)}" stroke="#42ba91" stroke-width="2" fill="none"/><path d="${path(r=>r.snapshot.ev_power_w?.value??0)}" stroke="#39aee8" stroke-width="2.5" fill="none"/></svg><div class="legend"><span>${clock(first)}</span><span class="pv">Überschuss</span><span class="ev">Gemeldete Leistung</span><span>${clock(last)}</span></div><p>Letzte ${trace.length} Entscheidungen · ${s.dropped} ältere verworfen. Bei Messausfall bleibt die letzte Meldung stehen.</p>

  </section><section class="box"><h3>Vorbereitete Testfälle</h3><p>Jeder Testfall beginnt eine neue virtuelle Sitzung.</p><div class="row cases">${[['current_rules','SOC-Stromregeln & Leistungslimit'],['soc_target','Ziel-SOC & Offset wechseln'],['fast_slow','Fast-Strom / Slow-Freigabe'],['pv','PV-Start'],['target','Auto-SOC erreicht'],['direct','MAN ohne SOC'],['phases','1 → 3 Phasen'],['small','Kleine PV bleibt einphasig'],['cloud','Wolke und Erholung'],['data','Leistungsdaten fehlen · 2 Stunden'],['full','Vollakku · 96 / 94 %'],['wobble','Sollstrom pendelt'],['reserve','Reserve · 35 / 37 %'],['ack','Fehlende Bestätigung'],['unplug','Abstecken'],['restart','Neustart im Laden']].map(([key,title])=>`<button data-case="${key}">${title}</button>`).join('')}</div></section>

   <section class="box"><h3>Sitzung und Replay</h3><p>Nur in diesem Browser sichern oder als JSON mitnehmen. Kein Speichern in HA.</p><div class="row storage"><button data-action="save">Sitzung sichern</button><button data-action="restore">Gesicherte laden</button><button data-action="export">Sitzung exportieren</button><button data-action="import">Sitzung importieren</button><button data-action="replay">Replay exportieren</button><button data-action="reset">Neue Simulation</button></div><input hidden type="file" accept="application/json,.json" id="file"><p class="message" role="status">${esc(this.message)}</p></section>

  </div></div>

  <section class="box"><details ${open?'open':''}><summary>Entscheidungsprotokoll · letzte 20 Einträge</summary><div class="trace"><table><thead><tr><th>Zeit</th><th>Aktion</th><th>Grund</th><th>Soll</th></tr></thead><tbody>${trace.slice(-20).reverse().map(r=>`<tr><td>${clock(r.snapshot.now)}</td><td>${esc(r.decision.action)}</td><td>${esc(r.decision.reason)}</td><td>${r.decision.current_a??'—'} A</td></tr>`).join('')}</tbody></table></div></details><p class="footer">Vereinfachtes 1-/3-Phasen-Modell: 230 V je Phase, maximal 16 A, konstante Fahrzeugkapazität ohne Ladeverluste. Hausbatterie-SOC ist eine Testvorgabe. Stop → bestätigte Stromfreiheit → Phasenwechsel → Rückmeldung; Automatisch mindestens 6 Minuten Abstand, manuell ohne Zeitsperre. Sitzungen bis 24 virtuelle Stunden / 512 Aktionen. Dein vorhandener go-e ist dauerhaft von der Steuerung ausgeschlossen.</p></section>`;

  for(const el of this.shadowRoot.querySelectorAll('[data-mode]'))el.onclick=()=>{this.draft.mode=el.dataset.mode;this.render();};

  for(const el of this.shadowRoot.querySelectorAll('[data-draft]'))el.onchange=()=>{this.draft[el.dataset.draft]=el.value===''?null:Number(el.value);};

  for(const el of this.shadowRoot.querySelectorAll('[data-env]'))el.onchange=()=>this.act({type:'environment',key:el.dataset.env,value:el.type==='checkbox'?el.checked:Number(el.value)});

  for(const el of this.shadowRoot.querySelectorAll('[data-step]'))el.onclick=()=>this.act({type:'step',seconds:Number(el.dataset.step)});

  for(const el of this.shadowRoot.querySelectorAll('[data-case]'))el.onclick=()=>this.scenario(el.dataset.case);

  for(const el of this.shadowRoot.querySelectorAll('[data-action]'))el.onclick=()=>this.action(el.dataset.action);

  this.shadowRoot.getElementById('file').onchange=async e=>{try{const file=e.target.files[0];if(!file)return;if(file.size>300000)throw Error('Datei zu groß (maximal 300 kB)');const restored=VirtualCharger.restore(await file.text());this.sim=restored;this.syncDraft();this.message='Virtuelle Sitzung vollständig rekonstruiert. Die Uhr steht.';}catch(error){this.message='Import abgelehnt: '+error.message;}this.render();};

 }

 action(kind){

  try{

   if(kind==='start')return this.act({type:'start',...this.draft,mode:this.draft.mode==='pv'?'pv':this.sim.env.vehicle_soc_available?'manual_soc':'manual_direct'});

   if(['stop','restart','meter_reset'].includes(kind))return this.act({type:kind});

   if(kind==='plug')return this.act({type:'plug',connected:!this.sim.plant.connected});

   if(kind==='reset'){this.sim=new VirtualCharger();this.syncDraft();this.message='Neue virtuelle Sitzung. Gesicherte Sitzung bleibt erhalten.';}

   if(kind==='save'){localStorage.setItem(KEY,JSON.stringify(this.sim.archive()));this.message='Virtuelle Sitzung in diesem Browser gesichert.';}

   if(kind==='restore'){const raw=localStorage.getItem(KEY);if(!raw)throw Error('Noch keine Sitzung gesichert.');this.sim=VirtualCharger.restore(raw);this.syncDraft();this.message='Virtuelle Sitzung rekonstruiert. Die Uhr steht.';}

   if(kind==='export')this.download('carcharge-virtual-session.json',this.sim.archive());

   if(kind==='replay')this.download('carcharge-virtual-replay.json',{source:'virtual-only',records:this.sim.trace,dropped:this.sim.dropped,transport:this.sim.transport,transport_dropped:this.sim.transportDropped});

   if(kind==='import'){this.shadowRoot.getElementById('file').click();return;}

  }catch(error){this.message=error.message;}

  this.render();

 }

}

if(!customElements.get('carcharge-soc-simulator'))customElements.define('carcharge-soc-simulator',CarChargeSimulator);


