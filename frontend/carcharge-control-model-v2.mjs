import {ControlModel as BaseModel} from './carcharge-control-model-v1.mjs';
// Public dashboard inputs use the same isolated simulator and charging rules.
export class ControlModel extends BaseModel {
 setEnvironment(values){
  const ranges={pv_w:[0,100000],house_w:[0,30000],soc:[this.sim.config.battery_min_soc_pct,this.sim.storage.maximum],vehicle_soc:[0,100]};
  for(const [key,value] of Object.entries(values)){
   if(!ranges[key]||typeof value!=='number'||!Number.isFinite(value)||value<ranges[key][0]||value>ranges[key][1])throw Error('Ungültiger Simulationswert: '+key);
  }
  for(const [key,value] of Object.entries(values))this.sim.apply({type:'environment',key,value});
  this.record();
 }
}
