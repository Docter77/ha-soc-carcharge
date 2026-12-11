import {batteryArtwork} from './carcharge-pvflow-battery-v1.mjs';
const fmt=(n,d=1)=>Number.isFinite(n)?n.toLocaleString('de-DE',{minimumFractionDigits:d,maximumFractionDigits:d}):'—';
const power=n=>Number.isFinite(n)?fmt(Math.abs(n)/1000)+' kW':'— kW';
const ramp=(n,max=6000)=>Number.isFinite(n)?`hsl(${Math.max(0,200-Math.min(Math.abs(n)/max,1)*200)} 100% 58%)`:'#84939b';

// Adapted layout from the owner's published PV Flow Lite; one PV measurement,
// no invented East/West measurements, no clock, no device access.
export function pvFlowView(v){
 const soc=Number.isFinite(v.batterySoc)?Math.max(0,Math.min(100,v.batterySoc)):null;
 const target=Number.isFinite(v.batteryTarget)?Math.max(0,Math.min(100,v.batteryTarget)):null;
 const bc=soc===null?'#84939b':soc<20?'#ff554d':soc<40?'#ffdc32':'#39ee91',pc=ramp(v.pv),hc=ramp(v.house),cc=ramp(v.power,11000),gc=v.grid>5?'#ff986e':'#53edb5';
 const t=(x,y,text,c='#c2d8e6',size=11,cls='pv-number')=>`<text x="${x}" y="${y}" text-anchor="middle" fill="${c}" font-size="${size}" class="${cls}">${text}</text>`;
 const line=(x1,y1,x2,y2,n,c)=>{const reverse=n<0,active=Math.abs(n)>5;return `<path d="M${reverse?x2:x1} ${reverse?y2:y1}L${reverse?x1:x2} ${reverse?y1:y2}" fill="none" stroke="${active?c:'#456072'}" stroke-width="${active?2:1}" ${active?'marker-end="url(#scc-flow-arrow)"':'stroke-dasharray="2 4"'}/>`;};
 const panel=x=>`<g transform="translate(${x} 23)" stroke="#94c8df" stroke-width=".7"><path d="M12 0H84L100 54H0Z" fill="#1e5374"/><path d="M27 0L22 54M46 0L46 54M65 0L70 54M8 16H89M4 34H94"/><path d="M0 54H100L95 59H3Z" fill="#b5c0c9"/></g>`;
 const artwork=batteryArtwork.replace('<svg ', '<svg x="314.5" y="125.4" width="66.5" height="69.1" preserveAspectRatio="none" ');
 return `<svg class="pv-flow" viewBox="0 0 430 363" role="img" aria-label="PVFlow: PV, Wechselrichter, Auto, Hausbatterie mit Zielmarkierung, Haus und Netz">
 <defs><marker id="scc-flow-arrow" viewBox="0 0 8 8" refX="7" refY="4" markerWidth="4" markerHeight="4" orient="auto"><path d="M0 0L8 4L0 8Z" fill="context-stroke"/></marker><linearGradient id="scc-bat-fill"><stop stop-color="#b7ffe0"/><stop offset=".45" stop-color="${bc}"/><stop offset="1" stop-color="#168654"/></linearGradient><linearGradient id="scc-bat-empty"><stop stop-color="#e7edef"/><stop offset=".5" stop-color="#a3adb4"/><stop offset="1" stop-color="#f1f4f5"/></linearGradient></defs>
 ${panel(26)}${panel(304)}${t(215,20,'PV-Erzeugung · AC','#b9cedd',10,'pv-label')}${t(215,45,power(v.pv),pc,21)}
 ${line(130,77,205,77,v.pv,pc)}${line(300,77,225,77,v.pv,pc)}${line(215,96,215,132,v.pv,pc)}
 ${t(215,124,'WR '+fmt(v.inverterLimit/1000,0)+' kW','#a9bdcb',9,'pv-label')}<g><rect x="182" y="140" width="66" height="69" rx="5" fill="#ced3d6" stroke="#829097" stroke-width="2"/><rect x="191" y="148" width="48" height="44" rx="2" fill="#192a34"/><rect x="197" y="154" width="36" height="6" rx="1" fill="#4aa2bf"/>${t(215,181,'INV','#c5e4ef',14)}<path d="M193 199H237" stroke="#69777f" stroke-width="2"/></g>
 ${t(70,118,power(v.power),cc,21)}<svg x="13" y="137" width="114" height="60" viewBox="0 0 330 110" role="img" aria-label="Elektroauto"><defs><linearGradient id="scc-mini-car-body" x2="0" y2="1"><stop stop-color="#e4f4fa"/><stop offset="1" stop-color="#7c9dae"/></linearGradient></defs><ellipse cx="166" cy="96" rx="136" ry="6" fill="#030e1c" opacity=".55"/><path d="m28 66 29-8 39-35c8-7 22-10 42-10h54c20 0 37 10 55 31l33 12q24 6 24 24v9H25V76q0-7 3-10" fill="url(#scc-mini-car-body)"/><path d="m78 54 28-28h29v28zm65-28h44q27 0 48 28h-92z" fill="#19374c"/><path d="M34 69h28m210-7 21 9M141 60v27m57-27h12" fill="none" stroke="#5d7e90" stroke-width="2"/><path d="M27 81h276" stroke="#516d81" stroke-width="4"/><g fill="#10202e" stroke="#a0b7c8" stroke-width="4"><circle cx="78" cy="84" r="18"/><circle cx="252" cy="84" r="18"/></g><g fill="#8cabbf"><circle cx="78" cy="84" r="7"/><circle cx="252" cy="84" r="7"/></g></svg>${t(70,213,fmt(v.vehicleSoc,0)+' %',v.vehicleSoc===null?'#84939b':v.vehicleSoc<20?'#ff554d':v.vehicleSoc<40?'#ffdc32':'#39ee91',16)}${t(70,230,'Auto-Ziel '+(v.vehicleSoc===null?'—':fmt(v.target,0)+' %'),'#bbd2e0',10,'pv-label')}
 ${t(358,108,'Hausbatterie','#b9cedd',10,'pv-label')}<g transform="translate(-70 -20) scale(1.2)">${artwork}<rect x="337.8" y="135" width="38.4" height="55.5" fill="url(#scc-bat-empty)"/><rect x="337.8" y="${190.5-(soc??0)*.555}" width="38.4" height="${(soc??0)*.555}" fill="url(#scc-bat-fill)"/>${target===null?'':`<path data-house-target-line d="M332 ${190.5-target*.555}H381" stroke="#061a27" stroke-width="2.4"/><path d="M332 ${190.5-target*.555}H381" stroke="#75d6ff" stroke-width="1.3" stroke-dasharray="3 2"/>`}</g>
 ${line(253,172,320,172,-v.battery,bc)}${t(281,153,power(v.battery),bc,12)}${t(281,191,v.battery>5?'Entladen':v.battery< -5?'Laden':'Ruht','#a5bdcd',9,'pv-label')}
 ${t(358,229,fmt(soc,0)+' %',bc,22)}${t(358,248,'Ziel '+fmt(target,0)+' %','#75d6ff',15)}
 <g transform="translate(30 265)" stroke="#89a7b9" stroke-width="1.3"><path d="M0 24 43-30 86 24" fill="#b68159"/><path d="M7 17 43-23 79 17V60H7Z" fill="#d4ddd9"/><path d="M7 18H79" stroke="#c9c4aa"/><path d="M36 60V31H53V60" fill="#536675"/><path d="M17 24H29V37H17ZM57 24H69V37H57ZM37 1H49V15H37Z" fill="#3487b0"/></g>
 ${t(73,341,power(v.house),hc,18)}${t(73,357,'Haus · ohne Auto','#b9cedd',10,'pv-label')}
 ${line(215,216,215,285,v.house+v.power-v.grid,hc)}${line(206,291,126,291,v.house+v.power,hc)}${line(110,254,110,210,v.power,cc)}${line(310,291,225,291,v.grid,gc)}
 <g transform="translate(331 271)" stroke="#a8bcc7" stroke-width="2" fill="none"><path d="M3 44L26 0L49 44M14 21H38M8 34H44M21 9L41 44M31 9L11 44M12 15H40M6 28H46"/></g>${t(358,341,power(v.grid),gc,18)}${t(358,357,v.grid>5?'Netzbezug':v.grid< -5?'Einspeisung':'Netz · ausgeglichen','#b9cedd',10,'pv-label')}
 </svg>`;
}
