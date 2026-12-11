// Synthetic AC plant only. No HA/device access; positive battery power = discharge.
export function storageStep({pvAvailable,house,ev,soc,inverter,capacity,maxSoc,chargeLimit,dischargeLimit,minimum=10,efficiency=.95},seconds=1){
 if(![pvAvailable,house,ev,soc,inverter,capacity,maxSoc,chargeLimit,dischargeLimit,minimum,efficiency,seconds].every(Number.isFinite)||pvAvailable<0||house<0||ev<0||soc<minimum||soc>maxSoc||inverter<=0||capacity<=0||maxSoc>100||minimum<0||minimum>=maxSoc||efficiency<=0||efficiency>1||seconds<0||chargeLimit<0||dischargeLimit<0)throw Error('Ungültige simulierte Anlage');
 const pv=Math.min(pvAvailable,inverter),surplus=pv-house-ev,dt=Math.max(1,seconds),joules=capacity*3600000;
 let battery=surplus>=0?-Math.min(surplus,chargeLimit,Math.max(0,maxSoc-soc)/100*joules/dt/efficiency):Math.min(-surplus,dischargeLimit,Math.max(0,inverter-pv),Math.max(0,soc-minimum)/100*joules/dt*efficiency);
 if(battery===0)battery=0;
 const delta=battery<=0?-battery*seconds*efficiency:battery*seconds/efficiency*-1;
 return {pv,battery,grid:house+ev-pv-battery,soc:Math.max(minimum,Math.min(maxSoc,soc+delta/joules*100)),curtailed:Math.max(0,pvAvailable-pv),stored_delta_kwh:delta/3600000};
}
