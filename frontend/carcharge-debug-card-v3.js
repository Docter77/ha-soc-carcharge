import './carcharge-simulator-ui-v1.mjs';
/* CarCharge UI v3. Browser-only virtual simulator. Inert control preview + read-only diagnosis.
 * USER BOUNDARY: this project must NEVER control the existing go-e charger.
 * No write adapter, services, control platform, or enabling switch exists here. */
const ESC = value => String(value ?? '—').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const KEYS = ['action','reason','proposed_current','actual_current','available_power','comparison'];
const SOURCES = {
  feedback_entity:['Wallbox-Messpaket',null,20], grid_entity:['Netzleistung',['W','kW'],60],
  cable_entity:['Kabelgrenze',['A'],60], hardware_entity:['Wallboxgrenze',['A'],60],
  battery_power_entity:['Batterieleistung',['W','kW'],60], battery_soc_entity:['Hausbatterie-SOC',['%'],60],
};
const ACTIONS={blocked:'Gesperrt',wait:'Warten',stop:'Stopp vorgeschlagen',set_current:'Strom ändern',start:'Start vorgeschlagen',unchanged:'Unverändert'};
const REASONS={insufficient_surplus:'Kein ausreichender PV-Überschuss',qualifying_surplus:'Überschuss wird bestätigt',cloud_grace:'Wolken-Nachlauf',surplus_shortage:'Überschuss reicht nicht mehr',battery_reserve:'Batteriereserve erreicht',battery_soc_invalid:'Batterie-SOC ungültig',battery_power_invalid:'Batterieleistung ungültig',power_data_invalid:'Leistungsdaten fehlen oder sind veraltet',power_samples_not_aligned:'Zeitstempel passen nicht zusammen',charger_feedback_invalid:'Wallboxrückmeldung fehlt oder ist veraltet',unplugged:'Kein Fahrzeug verbunden',charging:'PV-Ladung passt zum Modell',ready:'Modell bereit',current_target:'Neue Stromvorgabe berechnet',charger_fault:'Wallbox meldet einen Fehler'};
const STATES={same_target:'Sollstrom gleich',different_policy_review:'Abweichung prüfen',not_comparable:'Nicht vergleichbar'};
const known=s=>s && !['unknown','unavailable',''].includes(s.state) && s.attributes?.restored!==true;
const num=v=>typeof v==='string' && v.trim()===''?null:(v!==null && v!==undefined && typeof v!=='boolean' && Number.isFinite(Number(v))?Number(v):null);
const fmt=(v,d=0)=>num(v)===null?'—':Number(v).toLocaleString('de-DE',{maximumFractionDigits:d});

class CarChargeDebugCard extends HTMLElement {
  constructor(){super();this.attachShadow({mode:'open'});this._groups=[];this._entities={};this._clock=null;this._loaded=false;this._loading=false;this._timer=null;this._signature='';this._panel='simulation';this._simulator=document.createElement('carcharge-simulator');this._draft={mode:'pv',current:16,target:10,reserve:30,reserveEnabled:false};}
  setConfig(config){if(!config || !config.sources)throw Error('CarCharge Debug benötigt eine Quellenzuordnung.');this._config=config;this._signature='';this._render();}
  getCardSize(){return 12;}
  set hass(value){this._hass=value;if(this.isConnected){if(!this._loaded&&!this._loading)this._load();this._queue();}}
  get hass(){return this._hass;}
  connectedCallback(){if(this._hass&&!this._loaded&&!this._loading)this._load();this._queue();}
  disconnectedCallback(){if(this._timer)clearTimeout(this._timer);this._timer=null;}
  _queue(){if(!this._timer&&this.isConnected)this._timer=setTimeout(()=>{this._timer=null;this._render();},1000);}
  async _load(){
    if(!this._hass||this._loading)return;
    this._loading=true;this._error='';this._signature='';this._render();
    try{
      // Exactly one registry lookup and one HA clock read per mount/manual lookup.
      // Never fetch device state, invoke services, or subscribe a new backend timer.
      const [registry, clock] = await Promise.all([
        this._hass.callWS({type:'config/entity_registry/list'}),
        this._hass.callApi('POST','template',{template:'{{ as_timestamp(now()) }}'}),
      ]);
      const now=num(clock);if(now===null)throw Error('HA-Zeit nicht lesbar');
      this._clock={server:now,mono:performance.now()};
      const groups=new Map();
      for(const row of registry){
        if(row.platform!=='carcharge_observer'||row.disabled_by)continue;
        const key=KEYS.find(k=>row.unique_id?.endsWith('_'+k));if(!key)continue;
        const id=row.config_entry_id;
        if(!groups.has(id))groups.set(id,{id,entities:{}});
        groups.get(id).entities[key]=row.entity_id;
      }
      this._groups=[...groups.values()];
      this._selected=this._groups.some(g=>g.id===this._selected)?this._selected:this._groups[0]?.id;
      this._entities=this._groups.find(g=>g.id===this._selected)?.entities||{};
      this._loaded=true;
    }catch(error){this._error='Diagnosequellen konnten nicht gelesen werden. Erneut suchen.';this._loaded=true;}
    finally{this._loading=false;this._signature='';if(this.isConnected)this._render();}
  }
  _now(){return this._clock?this._clock.server+(performance.now()-this._clock.mono)/1000:null;}
  _source(key){
    const id=this._config.sources[key],state=this._hass?.states?.[id],spec=SOURCES[key];
    const value=known(state)?num(state.state):null;
    const stamp=key==='feedback_entity'?value:Date.parse(state?.last_reported||state?.last_updated||'')/1000;
    const now=this._now(),age=now!==null&&Number.isFinite(stamp)&&stamp!==null?now-stamp:null;
    // HA frontend state objects can omit last_reported. Never present last_updated as confirmed reception.
    const exact=key==='feedback_entity'||!!state?.last_reported;
    const unit=state?.attributes?.unit_of_measurement;
    const unitOk=!spec[1]||spec[1].includes(unit);
    const maxAge=this._config.source_max_age?.[key]??spec[2];
    let quality=!known(state)||value===null?'Fehlt':!unitOk?'Einheit prüfen':age===null?'Zeit offen':age< -1?'Zeit prüfen':age>maxAge?(exact?'Veraltet':'Frische offen'):exact?'Frisch':'Stand aktuell';
    if(value!==null&&key==='battery_soc_entity'&&(value<0||value>100))quality='Wert prüfen';
    if(value!==null&&['cable_entity','hardware_entity'].includes(key)&&(!Number.isInteger(value)||value<6||value>64))quality='Wert prüfen';
    return {key,id,state,value,stamp,age,exact,unit,quality,maxAge};
  }
  _render(){
    if(!this._config||!this._hass)return;
    if(this._panel==='simulation'&&this._signature&&this.shadowRoot.getElementById('sim-host'))return;
    const sources=Object.keys(SOURCES).filter(k=>this._config.sources[k]).map(k=>this._source(k));
    const diagnostic=Object.fromEntries(KEYS.map(k=>[k,this._hass.states?.[this._entities[k]]]));
    const signature=JSON.stringify([this._panel,this._draft,this._loading,this._loaded,this._error,this._selected,this._entities,
      sources.map(s=>[s.state?.state,s.state?.attributes,s.quality,s.age===null?null:Math.floor(s.age/10)]),
      KEYS.map(k=>diagnostic[k])]);
    if(signature===this._signature)return;this._signature=signature;
    const focused=this.shadowRoot.activeElement?.dataset?.field;
    const open=[...this.shadowRoot.querySelectorAll('details[open]')].map(e=>e.id);
    const active=KEYS.every(k=>known(diagnostic[k])||(['proposed_current','available_power','actual_current'].includes(k)&&!!diagnostic[k]));
    const found=!!this._entities.action;
    const banner=this._loading?'Diagnosequellen werden gelesen …':this._error||(!found?'Beobachter noch nicht eingerichtet':active?'Beobachterdaten vorhanden':'Beobachterdaten unvollständig');
    const bannerSub=!found?'Die Livequellen sind sichtbar. Die vorbereitete Integration ist noch nicht produktiv installiert.':
      'PV-Modell zum Vergleichen. Die bestehende Ladesteuerung bleibt zuständig.';
    const val=k=>known(diagnostic[k])?diagnostic[k].state:null;
    const metric=(label,value,unit='',tone='')=>`<div class="metric ${tone}"><span>${ESC(label)}</span><strong>${ESC(value)}${unit?` <small>${ESC(unit)}</small>`:''}</strong></div>`;
    const action=val('action'),reason=val('reason');
    const rows=sources.map(s=>`<tr><td><button class="source" data-entity="${ESC(s.id)}" ${s.state?'':'disabled'}>${ESC(SOURCES[s.key][0])}</button><small>${ESC(s.id)}</small></td><td class="number">${s.key==='feedback_entity'?(known(s.state)?'Messpaket':'—'):fmt(s.value,s.key==='battery_soc_entity'?1:2)} <span>${ESC(s.key==='feedback_entity'?'':s.unit||'')}</span></td><td><b class="tag ${s.quality==='Frisch'?'ok':s.quality==='Stand aktuell'?'neutral':'warn'}">${ESC(s.quality)}</b><small>${s.age===null?'Keine Messzeit':`${s.exact?'Messalter':'Änderungsalter'} ${fmt(Math.max(0,s.age))} s`}</small></td></tr>`).join('');
    const fb=sources.find(s=>s.key==='feedback_entity')?.state?.attributes||{};
    const err=num(fb.err),power=Array.isArray(fb.nrg)?num(fb.nrg[11]):null;
    const wallboxKnown=known(sources.find(s=>s.key==='feedback_entity')?.state);
    const raw=Object.fromEntries(['amp','psm','fsp','car','alw','err','nrg'].filter(k=>k in fb).map(k=>[k,fb[k]]));
    const issues=diagnostic.reason?.attributes?.source_issues||[];
    const draft=this._draft;
    const control=`<section class="control-panel" ${this._panel==='control'?'':'hidden'}>
      <div class="control-grid"><section class="box editor"><div class="eyebrow">Bedienoberfläche · Entwurf</div><h2>Lademodus</h2>
        <div class="modes" role="group" aria-label="Lademodus als Vorschau">${[['pv','PV-Überschuss','Mit verfügbarem Sonnenstrom'],['manual','kWh-Ziel','Eine feste Energiemenge'],['off','Aus','Keine neue Ladung']].map(([key,title,sub])=>`<button data-mode="${key}" aria-pressed="${draft.mode===key}"><strong>${title}</strong><small>${sub}</small></button>`).join('')}</div>
        <p class="draft-note">Nur Vorschau in diesem Browser. Änderungen werden weder gespeichert noch gesendet.</p>
        <div class="form-grid" ${draft.mode==='off'?'hidden':''}>
          <label>Stromlimit <span><input data-field="current" aria-label="Stromlimit als Entwurf" type="number" min="6" max="16" step="1" value="${ESC(draft.current)}"> A</span></label>
          <label ${draft.mode==='manual'?'':'hidden'}>Ladeziel <span><input data-field="target" aria-label="Ladeziel als Entwurf" type="number" min="0.1" max="100" step="0.1" value="${ESC(draft.target)}"> kWh</span></label>
        </div>
        <div class="reserve" ${draft.mode==='pv'?'':'hidden'}><label class="check"><input data-field="reserveEnabled" type="checkbox" ${draft.reserveEnabled?'checked':''}> Feste Hausbatteriereserve vorsehen</label><label class="reserve-value">Reserve <span><input data-field="reserve" aria-label="Batteriereserve als Entwurf" type="number" min="0" max="98" step="1" value="${ESC(draft.reserve)}" ${draft.reserveEnabled?'':'disabled'}> %</span></label></div>
        <div class="summary"><span>Entwurf</span><strong>${draft.mode==='off'?'Keine Ladung':draft.mode==='pv'?`PV-Überschuss · maximal ${ESC(draft.current)} A`:`${ESC(draft.target)} kWh · maximal ${ESC(draft.current)} A`}</strong></div>
        <div class="control-actions"><button class="primary" disabled title="Keine Steuerverbindung – dein go-e bleibt ausgeschlossen">${draft.mode==='manual'?'Zielladung starten':draft.mode==='off'?'Modus übernehmen':'PV-Laden starten'}</button><button disabled title="Keine Steuerverbindung – dein go-e bleibt ausgeschlossen">Ladung stoppen</button></div>
        <p class="foot">Start, Stopp und Stromänderungen sind absichtlich ohne Funktion. Dieses Projekt darf deinen bestehenden go-e niemals steuern.</p>
      </section><aside>
        <section class="box"><div class="eyebrow">Live · bestehender Regler</div><h2>Deine Wallbox</h2><div class="live-power">${wallboxKnown?fmt(power):'—'} <small>W</small></div><dl><dt>Fahrzeug</dt><dd>${wallboxKnown?ESC(({1:'Kein Auto',2:'Lädt',3:'Wartet',4:'Ladung beendet'})[fb.car]||'Unbekannt'):'—'}</dd><dt>Ladefreigabe</dt><dd>${wallboxKnown&&typeof fb.alw==='boolean'?(fb.alw?'Ein':'Aus'):'—'}</dd><dt>Stromvorgabe</dt><dd>${wallboxKnown?fmt(fb.amp):'—'} A</dd><dt>Phasen</dt><dd>${wallboxKnown&&typeof fb.fsp==='boolean'?(fb.fsp?'1':'3'):'—'}</dd></dl><hr><p class="foot">Diese Werte werden ausschließlich gelesen. Die neue Integration hat keine Steuerzuständigkeit.</p></section>
        <section class="box"><h2>Neue Integration</h2><p class="reason">${found?'Beobachter erkannt':'Noch nicht installiert'}</p><p>Vorgesehen: PV-Überschuss, kWh-Ziel, Sitzungsfortschritt und verständliche Sperrgründe.</p><hr><p>Ein aktiver Steueradapter gehört in eine getrennte Testumgebung. Dein vorhandener go-e bleibt ausgeschlossen.</p><button class="lookup" data-panel="diagnostics">Diagnose ansehen</button></section>
      </aside></div>
    </section>`;
    this.shadowRoot.innerHTML=`<style>
      :host{display:block;color:var(--primary-text-color);font-family:var(--paper-font-body1_-_font-family,system-ui)}*{box-sizing:border-box}
      [hidden]{display:none!important}.page{max-width:1180px;margin:0 auto;padding:24px 22px 40px}.top{display:flex;align-items:center;justify-content:space-between;gap:14px;margin-bottom:18px}
      h1{font-size:26px;margin:4px 0;font-weight:650;letter-spacing:-.4px}h2{font-size:17px;margin:0 0 16px}.eyebrow{font-size:11px;letter-spacing:1.6px;color:var(--secondary-text-color);text-transform:uppercase}
      p{font-size:13px;line-height:1.55;margin:6px 0;color:var(--secondary-text-color)}button,select{font:inherit}button{cursor:pointer}button:focus-visible,select:focus-visible,summary:focus-visible{outline:2px solid #41bcf0;outline-offset:3px}
      .readonly{font-size:12px;white-space:nowrap;border:1px solid #2687a366;background:#2687a311;padding:7px 12px;border-radius:20px;color:var(--primary-text-color)}
      .banner{padding:15px 18px;border:1px solid #c5963b66;border-left:3px solid #d5a242;border-radius:12px;background:#d5a2420b;margin-bottom:18px}.banner.active{border-color:#45ae8b77;background:#45ae8b08}.banner strong{font-size:15px}
      .metrics{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:10px;margin-bottom:18px}.metric{border:1px solid var(--divider-color,#44505b);border-radius:12px;padding:15px;background:var(--ha-card-background,var(--card-background-color));min-height:91px}.metric>span{display:block;color:var(--secondary-text-color);font-size:12px;margin-bottom:9px}.metric strong{font-size:22px;display:block;overflow-wrap:anywhere;line-height:1.25}.metric small{font-size:13px;font-weight:500}.metric.blue strong{color:var(--info-color,#39a5e8)}
      .columns{display:grid;grid-template-columns:minmax(0,1.8fr) minmax(260px,1fr);gap:18px}.box{border:1px solid var(--divider-color,#44505b);border-radius:14px;background:var(--ha-card-background,var(--card-background-color));padding:20px;margin-bottom:18px;min-width:0}
      table{border-collapse:collapse;width:100%;font-size:13px}th{text-align:left;color:var(--secondary-text-color);font-size:11px;font-weight:500;padding:0 0 10px}td{padding:12px 0;border-top:1px solid var(--divider-color);vertical-align:middle}td:first-child{width:50%}td small{display:block;color:var(--secondary-text-color);font-size:10px;overflow-wrap:anywhere;margin-top:5px;padding-right:10px}td.number{font-variant-numeric:tabular-nums;white-space:nowrap;padding-right:10px;font-weight:650}td.number span{font-size:11px;font-weight:400}.source{border:0;background:none;color:var(--primary-text-color);font-weight:550;padding:0;text-align:left;font-size:13px}.source:disabled{cursor:default}
      .tag{font-size:10px;white-space:nowrap;border-radius:4px;padding:3px 6px;font-weight:550}.ok{color:#238e69;background:#238e6918}.warn{color:var(--warning-color,#b88125);background:#d5a24218}.neutral{color:var(--secondary-text-color);background:#88888813}
      dl{display:grid;grid-template-columns:1fr auto;gap:11px;font-size:13px;margin:0}dt{color:var(--secondary-text-color)}dd{margin:0;text-align:right;font-variant-numeric:tabular-nums}hr{border:0;border-top:1px solid var(--divider-color);margin:16px 0}.reason{font-size:16px;font-weight:550;line-height:1.4;margin:0 0 8px}code{font-size:11px;overflow-wrap:anywhere;color:var(--secondary-text-color)}.foot{font-size:11px;line-height:1.5;color:var(--secondary-text-color)}
      .toolbar{display:flex;align-items:center;flex-wrap:wrap;gap:12px;margin-bottom:14px}.lookup{border:1px solid var(--divider-color);color:var(--primary-text-color);background:var(--ha-card-background,var(--card-background-color));border-radius:8px;padding:9px 13px;font-size:12px}.lookup:disabled{opacity:.5;cursor:default}select{max-width:100%;padding:8px;color:var(--primary-text-color);background:var(--card-background-color);border:1px solid var(--divider-color);border-radius:6px}summary{cursor:pointer;font-size:12px}pre{white-space:pre-wrap;overflow-wrap:anywhere;font-size:11px;line-height:1.5;max-height:300px;overflow:auto}ul{padding-left:18px;font-size:12px;line-height:1.5}
      .tabs{display:flex;flex-wrap:wrap;gap:4px;margin:0 0 20px;border-bottom:1px solid var(--divider-color)}.tabs button{padding:12px 13px;background:none;border:0;border-bottom:3px solid transparent;color:var(--secondary-text-color);font-size:14px}.tabs button[aria-selected="true"]{color:var(--primary-color,#168abc);border-bottom-color:var(--primary-color,#168abc);font-weight:650}
      .control-grid{display:grid;grid-template-columns:minmax(0,1.8fr) minmax(270px,1fr);gap:18px}.editor h2{margin-top:7px}.modes{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:8px}.modes button{min-width:0;text-align:left;background:transparent;color:var(--primary-text-color);border:1px solid var(--divider-color);border-radius:10px;padding:14px 11px}.modes button[aria-pressed="true"]{border-color:var(--primary-color,#168abc);background:#239ac914}.modes strong{display:block;font-size:14px}.modes small{display:block;font-size:11px;margin-top:8px;color:var(--secondary-text-color);line-height:1.4}.draft-note{margin:14px 0 24px}.form-grid{display:grid;grid-template-columns:1fr 1fr;gap:18px}.form-grid label,.reserve-value{font-size:13px;font-weight:550}.form-grid span,.reserve-value span{display:flex;align-items:center;gap:10px;margin-top:8px}.form-grid input,.reserve-value input{width:100%;max-width:160px;padding:12px;border:1px solid var(--divider-color);border-radius:8px;background:var(--card-background-color);color:var(--primary-text-color);font-size:20px;font-variant-numeric:tabular-nums}.reserve{margin:24px 0}.check{display:flex;align-items:center;gap:9px;font-size:13px}.reserve-value{display:block;margin:14px 0 0 26px}.reserve input:disabled{opacity:.45}.summary{display:flex;flex-direction:column;gap:7px;background:#8888880c;border-radius:10px;padding:16px;margin:24px 0 18px;font-size:14px}.summary span{font-size:11px;color:var(--secondary-text-color)}.control-actions{display:flex;gap:10px;margin-bottom:12px}.control-actions button{border:1px solid var(--divider-color);border-radius:8px;padding:12px 17px;font-size:13px;color:var(--secondary-text-color);background:#88888810;cursor:not-allowed}.control-actions .primary{background:#239ac91b;border-color:#239ac944}.live-power{font-size:38px;font-weight:650;color:var(--info-color,#39a5e8);margin:18px 0 24px;font-variant-numeric:tabular-nums}.live-power small{font-size:16px;font-weight:400}.control-panel .eyebrow{font-size:10px}
      @media(max-width:750px){.control-grid{grid-template-columns:1fr;gap:0}.modes{grid-template-columns:1fr}.modes button{display:flex;align-items:center;justify-content:space-between;gap:8px;padding:13px}.modes small{margin:0}.form-grid{gap:12px}.control-actions button{padding:12px;font-size:12px}}
      @media(max-width:750px){.page{padding:18px 12px}.columns{grid-template-columns:1fr;gap:0}.metrics{grid-template-columns:repeat(2,minmax(0,1fr))}.metric{padding:12px}.metric strong{font-size:19px}.box{padding:15px}.top{align-items:flex-start}h1{font-size:23px}td small{font-size:9px}.readonly{font-size:10px;padding:6px 9px}}
    </style><main class="page">
      <header class="top"><div><div class="eyebrow">CarCharge · Entwicklung</div><h1>CarCharge</h1><p>Laden planen. Entscheidungen verstehen.</p></div><span class="readonly">Geräte nur lesend</span></header>
      <section ${this._panel==='simulation'?'hidden':''} class="banner ${found&&active&&!this._error?'active':''}" role="status"><strong>${ESC(banner)}</strong><p>${ESC(bannerSub)}</p></section>
      <nav class="tabs" role="tablist" aria-label="CarCharge Bereiche"><button data-panel="simulation" role="tab" aria-selected="${this._panel==='simulation'}">Simulation</button><button data-panel="control" role="tab" aria-selected="${this._panel==='control'}">Steuerung · Vorschau</button><button data-panel="diagnostics" role="tab" aria-selected="${this._panel==='diagnostics'}">Diagnose</button></nav>
      <div id="sim-host" ${this._panel==='simulation'?'':'hidden'}></div>
      ${control}
      <div class="diagnostics" ${this._panel==='diagnostics'?'':'hidden'}>
      <section class="metrics" aria-label="Beobachterdiagnosen">
        ${metric('PV-Modell · Aktion',ACTIONS[action]||action||'Noch keine Daten')}
        ${metric('Vorgeschlagener Strom',fmt(val('proposed_current')),'A','blue')}
        ${metric('Bestätigte Stromeinstellung',fmt(val('actual_current')),'A')}
        ${metric('Berechneter Überschuss',fmt(val('available_power')),'W','blue')}
        ${metric('Vergleich zum Sollstrom',STATES[val('comparison')]||val('comparison')||'Nicht verfügbar')}
        ${metric('Auswertung','PV-Modell')}
      </section>
      <div class="columns"><div>
        <section class="box"><h2>Livequellen</h2><table><thead><tr><th>Quelle</th><th>Wert</th><th>Datenstand</th></tr></thead><tbody>${rows}</tbody></table><hr><p class="foot">Netz: ${this._config.grid_import_positive===false?'Export':'Bezug'} positiv · Batterie: ${this._config.battery_charge_positive?'Laden':'Entladen'} positiv.<br>Frischeanzeige: Wallbox ${ESC(this._config.source_max_age?.feedback_entity??20)} s, Leistungswerte standardmäßig 60 s. „Änderungsalter“ ist kein bestätigter Empfangszeitpunkt; die Bewertung des Beobachters bleibt maßgeblich.</p></section>
        <section class="box"><h2>Entscheidungsgrund</h2><div class="reason">${ESC(REASONS[reason]||reason||(found?'Noch keine gültige Diagnose':'Wartet auf den Beobachter'))}</div><code>${ESC(reason||'Keine Modellentscheidung vorhanden')}</code>${issues.length?`<ul>${issues.map(x=>`<li>${ESC(x)}</li>`).join('')}</ul>`:''}<p>Eine Abweichung kann durch den vereinfachten PV-Modus entstehen. Dynamische Reserve, MAN und Fast/Turbo des bestehenden Reglers sind hier noch nicht nachgebildet.</p></section>
      </div><aside>
        <section class="box"><h2>Wallbox · Rückmeldung</h2><dl>
          <dt>Ladefreigabe</dt><dd>${wallboxKnown&&typeof fb.alw==='boolean'?(fb.alw?'Ein':'Aus'):'—'}</dd>
          <dt>Fahrzeugstatus</dt><dd>${wallboxKnown?ESC(({1:'Kein Auto',2:'Lädt',3:'Wartet',4:'Ladung beendet'})[fb.car]||'Unbekannt'):'—'}</dd>
          <dt>Phasen</dt><dd>${wallboxKnown&&typeof fb.fsp==='boolean'?(fb.fsp?'1':'3'):'—'}</dd>
          <dt>Stromvorgabe</dt><dd>${wallboxKnown?fmt(fb.amp):'—'} A</dd>
          <dt>Gemessene Leistung</dt><dd>${wallboxKnown?fmt(power):'—'} W</dd>
          <dt>Gerätefehler</dt><dd>${!wallboxKnown||err===null?'Unbekannt':err===0?'Keiner':ESC(err)}</dd>
        </dl><hr><p class="foot">Nur Rückmeldungen. „Stromvorgabe“ ist nicht der gemessene Phasenstrom. Datenstand siehe Messpaket.</p></section>
        <section class="box"><h2>Beobachtungsumfang</h2><p>Keine Ladebefehle und keine zusätzlichen Geräteabfragen. Der Reiter nutzt vorhandene HA-Zustände.</p><hr><p>Replay-Aufzeichnung: optional im Beobachter, maximal 256 Entscheidungen im RAM. Export über dessen HA-Diagnose.</p><p class="foot">MAN-kWh, vollständiger Ladezyklus und Langzeitvergleich sind noch offen.</p></section>
      </aside></div>
      <section class="box"><div class="toolbar"><button class="lookup" ${this._loading?'disabled':''}>Diagnosequellen neu suchen</button>${this._groups.length>1?`<label>Beobachter <select aria-label="Beobachter auswählen">${this._groups.map((g,i)=>`<option value="${ESC(g.id)}" ${g.id===this._selected?'selected':''}>Beobachter ${i+1}</option>`).join('')}</select></label>`:''}<span class="foot">${this._clock?'Zeitbasis mit HA abgeglichen':'HA-Zeitbasis noch offen'} · kein Polling</span></div><details id="raw"><summary>Technische Messwerte anzeigen</summary><pre>${ESC(JSON.stringify({feedback:raw,observer_entities:this._entities},null,2))}</pre></details></section>
    </div></main>`;
    this.shadowRoot.getElementById('sim-host').appendChild(this._simulator);
    for(const id of open){const el=this.shadowRoot.getElementById(id);if(el)el.open=true;}
    this.shadowRoot.querySelector('.diagnostics .lookup').onclick=()=>this._load();
    for(const button of this.shadowRoot.querySelectorAll('[data-panel]'))button.onclick=()=>{this._panel=button.dataset.panel;this._signature='';this._render();};
    for(const button of this.shadowRoot.querySelectorAll('[data-mode]'))button.onclick=()=>{this._draft.mode=button.dataset.mode;this._signature='';this._render();};
    for(const input of this.shadowRoot.querySelectorAll('[data-field]'))input.oninput=()=>{
      this._draft[input.dataset.field]=input.type==='checkbox'?input.checked:(input.value===''?'':Number(input.value));
      if(input.type==='checkbox'){this._signature='';this._render();}
      else {const summary=this.shadowRoot.querySelector('.summary strong');if(summary)summary.textContent=this._draft.mode==='pv'?`PV-Überschuss · maximal ${this._draft.current} A`:`${this._draft.target} kWh · maximal ${this._draft.current} A`;}
    };
    if(focused)this.shadowRoot.querySelector(`[data-field="${focused}"]`)?.focus({preventScroll:true});
    const select=this.shadowRoot.querySelector('select');if(select)select.onchange=()=>{this._selected=select.value;this._entities=this._groups.find(g=>g.id===select.value)?.entities||{};this._signature='';this._render();};
    for(const b of this.shadowRoot.querySelectorAll('[data-entity]'))b.onclick=()=>this.dispatchEvent(new CustomEvent('hass-more-info',{detail:{entityId:b.dataset.entity},bubbles:true,composed:true}));
  }
}
if(!customElements.get('carcharge-debug-card'))customElements.define('carcharge-debug-card',CarChargeDebugCard);
window.customCards=window.customCards||[];
window.customCards.push({type:'carcharge-debug-card',name:'CarCharge Vorschau',description:'Lokaler Bedienentwurf und rein lesende Diagnose. Kein Gerätezugriff.'});

