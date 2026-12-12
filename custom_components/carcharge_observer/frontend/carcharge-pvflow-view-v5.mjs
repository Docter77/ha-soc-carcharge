import {mercedesImage} from './carcharge-mercedes-artwork-v2.mjs';
import {heatingArtwork} from './carcharge-heating-artwork-v1.mjs';
export const COLORS={blue:'#2d7dff',green:'#62ff55',yellow:'#ffe600',orange:'#ff8a1c',red:'#ff3030',turquoise:'#56eaec',white:'#ffffff',gray:'#aeb7c0',zero:'#5b6670'};
const limits={pv:[30,300,1000,3000,5000],panel:[15,150,500,1500,2500],home:[0,200,400,1000,2500],grid:[50,300,800,1500,3000],car:[1500,2000,3000,7000,11000],carArrow:[1500,2500,3400,7000,11000]};
export const colorByLimit=(v,l)=>!Number.isFinite(v)?COLORS.white:Math.abs(v)<l[1]?COLORS.blue:Math.abs(v)<l[2]?COLORS.green:Math.abs(v)<l[3]?COLORS.yellow:Math.abs(v)<l[4]?COLORS.orange:COLORS.red;
const level=(v,l)=>!Number.isFinite(v)?0:l.findIndex(x=>Math.abs(v)<x)<0?5:Math.max(0,l.findIndex(x=>Math.abs(v)<x));
const fmt=(n,d=0)=>Number.isFinite(n)?n.toLocaleString('de-DE',{minimumFractionDigits:d,maximumFractionDigits:d}):'—';
const power=n=>Number.isFinite(n)?Math.abs(n)>=1000?fmt(Math.abs(n)/1000,2)+' kW':fmt(Math.abs(n))+' W':'— W';
const image=(name,x,y,w,h)=>`<image href="${heatingArtwork[name]}" x="${x}" y="${y}" width="${w}" height="${h}"/>`;
    const batterySocBand = (value, minValue, maxValue) => {
      if (!Number.isFinite(value)) return "unknown";
      if (value >= 100) return "turquoise";
      if (!Number.isFinite(minValue) || !Number.isFinite(maxValue) || maxValue <= minValue) {
        if (value >= 90) return "blue";
        if (value >= 60) return "green";
        if (value >= 40) return "yellow";
        if (value >= 20) return "orange";
        return "red";
      }
      const pos = (value - minValue) / (maxValue - minValue);
      if (pos < 0) return "red";
      if (pos < 0.25) return "orange";
      if (pos < 0.5) return "yellow";
      if (pos < 0.9) return "green";
      return "blue";
    };
    const batterySocPalette = (band) => ({
      turquoise: { text: COLORS.turquoise, fills: ["#c3ffff", "#8ffcff", "#56eaec", "#30d9dc", "#18b8bb", "#0e9194"] },
      blue: { text: COLORS.blue, fills: ["#8fbdff", "#5d9dff", "#2d7dff", "#1769e5", "#1054bd", "#0b3f92"] },
      green: { text: COLORS.green, fills: ["#8dff82", "#58f861", "#1fdd45", "#00bd38", "#00962d", "#006f21"] },
      yellow: { text: COLORS.yellow, fills: ["#fff98a", "#fff05a", "#ffe600", "#dcc600", "#b99f00", "#927b00"] },
      orange: { text: COLORS.orange, fills: ["#ffc37c", "#ffa54a", "#ff8a1c", "#e17100", "#bd5b00", "#944600"] },
      red: { text: COLORS.red, fills: ["#ff9696", "#ff6868", "#ff3030", "#df2020", "#b91515", "#900b0b"] },
      unknown: { text: COLORS.white, fills: ["#838d97", "#747e88", "#68727c", "#5d6771", "#505a64", "#424c56"] }
    }[band] || { text: COLORS.white, fills: ["#838d97", "#747e88", "#68727c", "#5d6771", "#505a64", "#424c56"] });
    const batterySocStyle = (value, minValue, maxValue) =>
      batterySocPalette(batterySocBand(value, minValue, maxValue));
    const batteryDynamicSvg = (value, minValue, maxValue) => {
      const sx = 70 / 64;
      const tx = 322;
      const ty = 125;
      const bodyTop = ty + 10 * sx;
      const bodyBottom = ty + 60 * sx;
      const bodyHeight = bodyBottom - bodyTop;
      const pct = Number.isFinite(value) ? Math.max(0, Math.min(100, value)) / 100 : 0;
      const fillHeight = bodyHeight * pct;
      const fillY = bodyBottom - fillHeight;
      const colors = batterySocStyle(value, minValue, maxValue).fills;
      const fillYLocal = (fillY - ty) / sx;
      const fillHeightLocal = fillHeight / sx;
      const fill = fillHeightLocal > 0 ? `
              <g clip-path="url(#sccHeatingBatteryClip)">
                <rect x="14" y="${fillYLocal.toFixed(2)}" width="6" height="${fillHeightLocal.toFixed(2)}" fill="${colors[0]}"/>
                <rect x="20" y="${fillYLocal.toFixed(2)}" width="6" height="${fillHeightLocal.toFixed(2)}" fill="${colors[1]}"/>
                <rect x="26" y="${fillYLocal.toFixed(2)}" width="6" height="${fillHeightLocal.toFixed(2)}" fill="${colors[2]}"/>
                <rect x="32" y="${fillYLocal.toFixed(2)}" width="6" height="${fillHeightLocal.toFixed(2)}" fill="${colors[3]}"/>
                <rect x="38" y="${fillYLocal.toFixed(2)}" width="6" height="${fillHeightLocal.toFixed(2)}" fill="${colors[4]}"/>
                <rect x="44" y="${fillYLocal.toFixed(2)}" width="6" height="${fillHeightLocal.toFixed(2)}" fill="${colors[5]}"/>
              </g>
            ` : "";
      return `
            <g transform="translate(${tx} ${ty}) scale(${sx})">
              <defs>
                <clipPath id="sccHeatingBatteryClip">
                  <path d="M13,8.84166v49.89058c0,1.25245 0.89543,2.26776 2,2.26776h34c1.10457,0 2,-1.01531 2,-2.26776v-49.89058z"/>
                </clipPath>
              </defs>
              <path d="M51,11v48c0,1.10457 -0.89543,2 -2,2h-34c-1.10457,0 -2,-0.89543 -2,-2v-48c0,-1.10457 0.89543,-2 2,-2h7.31c0.98756,0.01352 1.83713,-0.69587 2,-1.67l0.44,-2.66c0.16287,-0.97413 1.01244,-1.68352 2,-1.67h10.56c0.98756,-0.01352 1.83713,0.69587 2,1.67l0.44,2.66c0.16287,0.97413 1.01244,1.68352 2,1.67h7.25c1.10457,0 2,0.89543 2,2z" fill="#cbcbcb"/>
              <path d="M24,8.05c-0.36194,0.58679 -1.00058,0.94578 -1.69,0.95h-7.31c-1.10457,0 -2,0.89543 -2,2v48c0,1.10457 0.89543,2 2,2h9z" fill="#dbdbdb"/>
              <path d="M40,8.05c0.36194,0.58679 1.00058,0.94578 1.69,0.95h7.31c1.10457,0 2,0.89543 2,2v48c0,1.10457 -0.89543,2 -2,2h-9z" fill="#c2c2c2"/>
              <path d="M13,8.84166v49.89058c0,1.25245 0.89543,2.26776 2,2.26776h34c1.10457,0 2,-1.01531 2,-2.26776v-49.89058z" fill="#c8c8c8"/>
              ${fill}
              <path d="M22.31,9c0.98756,0.01352 1.83713,-0.69587 2,-1.67l0.44,-2.66c0.16287,-0.97413 1.01244,-1.68352 2,-1.67h10.56c0.98756,-0.01352 1.83713,0.69587 2,1.67l0.44,2.66c0.16287,0.97413 1.01244,1.68352 2,1.67z" fill="#c9c9c9"/>
              <path d="M49,8h-7.31c-0.49539,0.00638 -0.92077,-0.35094 -1,-0.84l-0.44,-2.66c-0.2421,-1.46319 -1.51705,-2.52989 -3,-2.51h-10.56c-1.48295,-0.01989 -2.7579,1.04681 -3,2.51l-0.44,2.66c-0.07923,0.48906 -0.50461,0.84638 -1,0.84h-7.25c-1.65685,0 -3,1.34315 -3,3v48c0,1.65685 1.34315,3 3,3h34c1.65685,0 3,-1.34315 3,-3v-48c0,-1.65685 -1.34315,-3 -3,-3zM50,59c0,0.55228 -0.44772,1 -1,1h-34c-0.55228,0 -1,-0.44772 -1,-1l0.24332,-23.00521l-0.03229,-1.69291l-0.21103,-23.30188c-0.0061,-0.55225 0.44772,-1 1,-1h20c0.55228,0 1,-0.44772 1,-1c0,-0.55228 -0.44772,-1 -1,-1h-9.87c0.05819,-0.16586 0.10169,-0.33652 0.13,-0.51l0.44,-2.66c0.07923,-0.48906 0.50461,-0.84638 1,-0.84h10.61c0.49539,-0.00638 0.92077,0.35094 1,0.84l0.44,2.66c0.2421,1.46319 1.51705,2.52989 3,2.51h7.25c0.55228,0 1,0.44772 1,1z" fill="#8c8c8c"/>
            </g>
      `;
    };

export const wallboxIcon=`<svg width="64" height="72" viewBox="0 0 64 72" aria-hidden="true" fill="none" stroke="#83d5ff" stroke-width="2.6" stroke-linecap="round" stroke-linejoin="round">
 <rect x="5" y="5" width="38" height="51" rx="8" fill="#163a4e"/>
 <path d="M17 14h14" stroke="#64e3c2" stroke-width="3.5"/>
 <path d="M26 22 16 36h8l-2 10 11-15h-9z" fill="#83d5ff" stroke="none"/>
 <path d="M24 56v3c0 11 31 11 31-2V35m-6-12h12v6a6 6 0 0 1-12 0zm3 0v-7m6 7v-7"/>
</svg>`;
export function pvFlowView(v){
 const two=v.pvSources?.length===2,parts=two?v.pvSources:[v.pv];
 const c={pv:colorByLimit(v.pv,limits.pv),home:colorByLimit(v.house,limits.home),battery:colorByLimit(v.battery,limits.home),grid:colorByLimit(v.grid,limits.grid),car:colorByLimit(v.power,limits.car)};
 const soc=Number.isFinite(v.batterySoc)?v.batterySoc:null,target=Number.isFinite(v.batteryTarget)?v.batteryTarget:null;
 const min=Number.isFinite(v.batteryMinimum)?v.batteryMinimum:null,max=Number.isFinite(v.batteryMaximum)?v.batteryMaximum:null;
 const socColor=batterySocStyle(soc,min,max).text;
 const t=(x,y,text,color=COLORS.white,size=12)=>`<text x="${x}" y="${y}" text-anchor="middle" fill="${color}" font-size="${size}">${text}</text>`;
 let seq=0,defs='';
 const line=(x1,y1,x2,y2,n,band=limits.home,threshold=20)=>{
  const active=Number.isFinite(n)&&Math.abs(n)>threshold,color=colorByLimit(n,band),width=[1.8,2.5,3.5,4.7,5.9,7][level(n,band)];
  if(n<0)[x1,y1,x2,y2]=[x2,y2,x1,y1];
  if(!active)return `<line class="zeroFlow" x1="${x1}" y1="${y1}" x2="${x2}" y2="${y2}" stroke="${COLORS.zero}" stroke-width="1.2"/>`;
  const id='sccHeatArrow'+seq++,len=Math.hypot(x2-x1,y2-y1),px=x2-(x2-x1)/len*13,py=y2-(y2-y1)/len*13;
  defs+=`<marker id="${id}" markerWidth="3" markerHeight="3" refX="2.58" refY="1.5" orient="auto"><path d="M0,0 L0,3 L2.76,1.5 z" fill="${color}"/></marker>`;
  return `<line class="flow" x1="${x1}" y1="${y1}" x2="${px}" y2="${py}" stroke="${color}" stroke-width="${width}"/><line x1="${px}" y1="${py}" x2="${x2}" y2="${y2}" stroke="${color}" stroke-width="${width}" stroke-linecap="round" marker-end="url(#${id})"/>`;
 };
 const paths=[line(132,56,210,56,parts[0],limits.panel,15),two?line(298,56,220,56,parts[1],limits.panel,15):'',line(215,61,215,128,v.pv,limits.pv,30),line(215,206,215,261,Number.isFinite(v.house)&&Number.isFinite(v.power)&&Number.isFinite(v.grid)?v.house+v.power-v.grid:null),line(210,266,130,266,v.house),v.plugLabel?'':line(72,224,72,210,v.power,limits.carArrow),line(314,165,255,165,v.battery),line(295,266,220,266,v.grid)].join('');
 const car=v.power>50?(v.power>7000?'ECAR_CHG_HIGH.svg':'ECAR_CHG_LOW.svg'):v.vehicleSoc!==null&&v.vehicleSoc>=v.target?'ECAR_DONE.svg':'ECAR_WAIT.svg';
 const targetLine=target===null?'':`<line data-house-target-line x1="337.8" x2="376.2" y1="${192-target*.57}" y2="${192-target*.57}" stroke="${COLORS.red}" stroke-width="1.5"/>`;
 const minLine=min===null?'':`<line x1="337.8" x2="376.2" y1="${192-min*.57}" y2="${192-min*.57}" stroke="#101010" stroke-width="1.5"/>`;
 return `<svg class="pv-flow heating-pvflow" viewBox="0 0 430 334" role="img" aria-label="Energiefluss im Stil des Heizungsdashboards"><style>.heating-pvflow text{font-family:Arial,Helvetica,sans-serif;font-weight:600}.heating-pvflow .flow{stroke-linecap:round;stroke-dasharray:1 7;animation:sccHeatingFlow .8s linear infinite}.heating-pvflow .zeroFlow{stroke-linecap:round;stroke-dasharray:3 5;opacity:.45}@keyframes sccHeatingFlow{from{stroke-dashoffset:8}to{stroke-dashoffset:0}}@media(prefers-reduced-motion:reduce){.heating-pvflow .flow{animation:none}}</style><defs>${defs}</defs>
 ${paths}
 ${image('PV_0'+level(parts[0],limits.panel)+'.svg',42,34,80,54)}${two?image('PV_0'+level(parts[1],limits.panel)+'.svg',308,34,80,54):''}
 ${t(82,25,power(parts[0]),colorByLimit(parts[0],limits.panel))}${two?t(348,25,power(parts[1]),colorByLimit(parts[1],limits.panel)):''}${t(215,20,'PV · AC',COLORS.gray,9)}${t(215,41,power(v.pv),c.pv,15)}<circle cx="215" cy="56" r="5" fill="${c.pv}"/>
 ${image('WR__0'+level(v.pv,limits.home)+'.svg',175,128,80,70)}${t(215,118,'WR '+fmt(v.inverterLimit/1000)+' kW',COLORS.gray,9)}
 ${v.plugLabel?`<g transform="translate(48 131) scale(.75)">${wallboxIcon}</g>${t(72,201,v.plugLabel,COLORS.blue,12)}`:`${v.carImage?`<image href="${v.carImage.replace(/[&<>"]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]))}" x="27" y="136" width="90" height="70"/>`:`<image href="${mercedesImage}" x="27" y="136" width="90" height="70"/>`}${t(72,121,power(v.power),c.car,15)}${t(140,160,fmt(v.vehicleSoc)+' %',COLORS.blue,12)}${t(140,177,'Ziel '+fmt(v.target)+' %',COLORS.gray,9)}`}
 ${batteryDynamicSvg(soc,min,max)}${minLine}${targetLine}${t(292,153,power(v.battery),c.battery,12)}${t(292,179,!Number.isFinite(v.battery)?'—':v.battery>20?'Entladen':v.battery< -20?'Laden':'Ruht',COLORS.gray,9)}${t(357,207,fmt(soc,1)+' %',socColor,15)}${t(357,223,'Ziel '+fmt(target)+' %',COLORS.blue,11)}
 ${image('Home_0'+Math.max(1,level(v.house,limits.home))+'.svg',27,224,90,70)}${image('svg_indus_0'+level(v.grid,limits.grid)+'.svg',312,224,90,70)}<circle cx="215" cy="266" r="5" fill="${c.home}"/>
 ${t(72,309,power(v.house),c.home,14)}${t(72,325,'Haus · ohne Auto',COLORS.gray,10)}${t(357,309,power(v.grid),c.grid,14)}${t(357,325,!Number.isFinite(v.grid)?'Netz · Daten fehlen':v.grid>20?'Netzbezug':v.grid< -20?'Einspeisung':'Netz · ausgeglichen',COLORS.gray,10)}
 </svg>`;
}
