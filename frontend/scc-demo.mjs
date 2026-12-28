import {SCCLiveControl} from './carcharge-live-ui-v21.mjs';
import './carcharge-simulator-ui-v6.mjs';
import {Demo} from './scc-demo-model.mjs?b16';

const q=id=>document.getElementById(id);
let demo=new Demo(),running=false;
const card=new SCCLiveControl();
q('control').append(card);
q('inputs').innerHTML=`<style>
#inputs{background:#10232f;border:1px solid #305063;padding:16px;border-radius:16px;margin:12px 0;color:#d7eef8}
#inputs form,#inputs .bar{display:flex;flex-wrap:wrap;gap:12px;align-items:end;margin:8px 0}
#inputs label{display:grid;gap:6px;flex:1;min-width:120px;font-size:13px}
#inputs input,#inputs button,#inputs select{border:1px solid #446476;border-radius:8px;background:#172e3c;color:#edfbff;font:inherit;min-height:38px;padding:6px 10px;width:100%;box-sizing:border-box}
#inputs button{width:auto;cursor:pointer}#inputs button:hover,#inputs button[aria-pressed=true],#inputs button[type=submit]{background:#135c59;border-color:#50dac1}
#inputs output{display:block;color:#78e6d3;font-size:14px;min-height:1.6em}
#inputs .bar label{max-width:225px}#inputs small{color:#aac9da}
</style><b>SIM-Messwerte</b><form id="values">
<label>PV · kW<input id="pv" required type="number" step=".1" min="0" max="100"></label>
<label>Haus · kW<input id="house" type="number" required step=".1" min="0" max="30"></label>
<label>Hausakku · %<input id="soc" type="number" required min="0" max="97"></label>
<label>Auto · %<input id="car" type="number" required min="0" max="100"></label>
<label>Wechselrichter<select id="wr"><option>6</option><option selected>10</option><option>15</option><option>20</option></select></label>
<button type="submit">Werte übernehmen</button></form>
<div class="bar"><label>Ladekabel<select id="site"><option value="local">Hier angesteckt</option><option value="away">Anderer Standort</option><option value="unplugged">Abgesteckt</option></select></label>
<label><input id="man3" type="checkbox" style="width:auto;min-height:0"> MAN immer 3 Phasen</label>
<button id="climate">Klima starten</button><label>Zeitraffer<select id="rate"><option>10×</option><option selected>60×</option><option>300×</option></select></label>
<button id="pause"></button><button id="step">+1 min</button><button id="reset">Zurücksetzen</button></div>
<output id="result" aria-live="polite"></output><small>Die Simulation bildet den Ladepunkt nach. Fahrzeugklima und Verbrauch sind vereinfacht. Keine Sonnenereignisse oder externe Speichersteuerung. Einstellungen gelten lokal für diesen Test.</small>`;
function populate(){
 const e=demo.sim.env;
 for(const [k,v] of Object.entries({pv:e.pv_w/1000,house:e.house_w/1000,soc:Math.round(e.soc),car:Math.round(e.vehicle_soc),wr:demo.model.inverterLimit/1000,site:demo.site}))q(k).value=v;
 q('soc').min=demo.sim.config.battery_min_soc_pct;
}
function render(){
 const view=demo.model.view();
 q('man3').checked=demo.prefs.manual_three_phase;
 q('man3').disabled=view.maxPhases===1||view.armed||view.on||!!demo.override;
 card.setContext(demo.context(()=>{
  if(demo.model.view().armed)running=true;
  q('car').value=Math.round(demo.sim.env.vehicle_soc);render();
 }));
 q('climate').disabled=demo.car===2;
 q('climate').textContent=demo.climate?'Klima beenden':'Klima starten';
 q('climate').setAttribute('aria-pressed',String(demo.climate));
 q('pause').textContent=running?'Pause':'Zeit starten';
 const v=demo.model.view();
 const state=demo.override?'PreCond aktiv · 6 A · noch '+Math.ceil((demo.override.until-demo.sim.now)/60)+' min':
  demo.car===2?'Kein Klimasignal':!demo.local?'Kein lokaler Anschluss':
  demo.climate?'Klima an · keine Sonderfreigabe. Für einen neuen Zyklus Klima aus- und einschalten.':
  demo.prefs.preheat_grid?'Netzbezug für PreCond erlaubt · wartet auf Klima':'PreCond aus dem Netz gesperrt';
 q('result').textContent=state+' · '+Math.floor((v.elapsed-20)/60)+' min · '+v.energy.toFixed(2)+' kWh';
}
function run(action){try{action();render();}catch(e){running=false;render();q('result').textContent=e.message;}}
q('values').onsubmit=e=>{e.preventDefault();run(()=>{
 demo.model.setEnvironment({pv_w:+q('pv').value*1000,house_w:+q('house').value*1000,soc:+q('soc').value,vehicle_soc:+q('car').value});
 demo.model.setInverter(+q('wr').value*1000);
});};
q('man3').onchange=()=>run(()=>demo.change('manual_three_phase',q('man3').checked));
q('site').onchange=()=>run(()=>demo.setSite(q('site').value));
q('climate').onclick=()=>run(()=>{demo.setClimate(!demo.climate);running=true;});
q('pause').onclick=()=>run(()=>{running=!running;});
q('step').onclick=()=>run(()=>demo.advance(60));
q('reset').onclick=()=>run(()=>{demo=new Demo();running=false;populate();});
setInterval(()=>{if(running&&!document.hidden&&!q('dashboard').hidden)run(()=>demo.advance(parseInt(q('rate').value,10)));},1000);
for(const tab of document.querySelectorAll('[data-view]'))tab.onclick=()=>{
 q('dashboard').hidden=tab.dataset.view!=='dashboard';q('laboratory').hidden=!q('dashboard').hidden;
 document.querySelectorAll('[data-view]').forEach(b=>b.setAttribute('aria-selected',String(b===tab)));
};
populate();render();
