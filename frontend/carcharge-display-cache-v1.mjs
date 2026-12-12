/* Display only. Never cache permission, connection, current or actuator state. */
const finite=x=>typeof x==='number'&&Number.isFinite(x);
export function cleanDisplay(value={}){
 const telemetry={};for(const k of ['pv','house','grid','batteryPower','batterySoc'])if(finite(value.telemetry?.[k]))telemetry[k]=value.telemetry[k];
 const panels={};for(const [k,v] of Object.entries(value.panels||{}).slice(0,32))if(finite(v))panels[k]=v;
 const result={telemetry,panels};for(const k of ['target','fast','slow'])if(finite(value[k]))result[k]=value[k];
 return result;
}
export function readDisplayCache(entry,storage=globalThis.localStorage){
 if(!entry)return {};
 try{const item=JSON.parse(storage.getItem('scc.display.'+entry));return item?.version===1?cleanDisplay(item):{};}catch{return {};}
}
export function writeDisplayCache(entry,value,storage=globalThis.localStorage){
 if(!entry)return;
 try{const key='scc.display.'+entry,item=JSON.stringify({version:1,...cleanDisplay(value)});if(storage.getItem(key)!==item)storage.setItem(key,item);}catch{}
}
