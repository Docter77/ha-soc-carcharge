// Pure proposals only: no HA object, transport, or device address.
export const phaseConfig=Object.freeze({pv_peak_w:10000,inverter_limit_w:6000,min_current_a:6,headroom_w:700,up_delay_s:180,down_delay_s:120,min_interval_s:360,settle_s:5,timeout_s:60});
export const phaseMemory=()=>({stage:'steady',target:null,candidate:null,since:null,started:null,last_switch:null,zero_since:null});
export function phasePlan(c,m,input){
 const {now,phases,allowed,power_w,feedback_fresh,slow_w,soc,soc_threshold,inputs_fresh,mode='pv',requested=null}=input;
 if(c.min_interval_s<360||!Number.isFinite(c.min_interval_s))throw Error('Mindestens 6 Minuten zwischen Phasenwechseln');
 const out=(action,reason,mem=m)=>[{action,reason,target:mem.target},mem];
 if(!Number.isFinite(now)||now<0)return out('hold','clock_invalid');
 if(m.stage==='fault')return out('hold','phase_timeout');
 if(m.stage!=='steady'){
  if(now-m.started>=c.timeout_s)return out('hold','phase_timeout',{...m,stage:'fault'});
  if(!feedback_fresh)return out('hold','phase_feedback_missing');
  if(m.stage==='stopping'){
   if(allowed||typeof power_w!=='number'||!Number.isFinite(power_w)||power_w<0||power_w>50)return out('stop','phase_wait_zero',{...m,zero_since:null});
   const z=m.zero_since??now;m={...m,zero_since:z};
   if(now-z<c.settle_s)return out('hold','phase_settle',m);
   return out('set_phases','phase_change',{...m,stage:'switching',started:now});
  }
  if(phases===m.target&&allowed===false)return out('resume','phase_confirmed',{...phaseMemory(),last_switch:now});
  if(allowed||typeof power_w!=='number'||!Number.isFinite(power_w)||power_w<0||power_w>50)return out('stop','phase_wait_zero');
  return out('hold','phase_wait_ack');
 }
 if(!feedback_fresh)return out('hold','phase_feedback_missing');
 if(![1,3].includes(phases))return out('hold','phase_unknown');
 if(mode!=='manual'&&m.last_switch!==null&&now-m.last_switch<c.min_interval_s)return out('none','phase_cooldown',{...m,candidate:null,since:null});
 let wanted=mode==='manual'?requested:null;
 if(mode==='pv'){
  if(!inputs_fresh||![slow_w,soc,soc_threshold].every(v=>typeof v==='number'&&Number.isFinite(v)))return out('none','phase_inputs_held',{...m,candidate:null,since:null});
  const minimum3=3*230*c.min_current_a,capable=Math.min(c.pv_peak_w,c.inverter_limit_w)>=minimum3+c.headroom_w;
  if(phases===1&&capable&&slow_w>=minimum3+c.headroom_w&&soc>=soc_threshold)wanted=3;
  else if(phases===3&&(!capable||slow_w<minimum3+200||soc<soc_threshold-2))wanted=1;
 }
 if(![1,3].includes(wanted)||wanted===phases)return out('none','phase_stable',{...m,candidate:null,since:null});
 const since=m.candidate===wanted&&m.since!==null?m.since:now,delay=mode==='manual'?0:wanted===3?c.up_delay_s:c.down_delay_s;
 m={...m,candidate:wanted,since};
 if(now-since<delay)return out('none','phase_qualifying',m);
 return out('stop','phase_stop_first',{...m,stage:'stopping',target:wanted,started:now,zero_since:null});
}
