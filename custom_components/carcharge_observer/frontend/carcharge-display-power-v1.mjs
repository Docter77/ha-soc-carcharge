/* Read-only compatibility for SCC versions that require all PV inputs for
 * display metrics. Only use the live AC telemetry, before any UI caching. */
import {smooth,surplus} from './carcharge-target-v3.mjs';

export function pvWatts(row, policy={}) {
  const unit=row?.attributes?.unit_of_measurement;
  if(row?.attributes?.restored || !['W','kW'].includes(unit) ||
     typeof row.state!=='string' || !row.state.trim()) return null;
  const watts=Number(row.state)*(unit==='kW'?1000:1);
  const factor=policy.pv_power_is_dc ? policy.pv_conversion_efficiency : 1;
  return Number.isFinite(watts)&&watts>=0&&factor>0&&factor<=1 ? watts*factor : null;
}

export class DisplayPower {
  update(attrs, states, totalId, sampleTime) {
    const d={...attrs.control_status}, t={...d.telemetry}, p=attrs.policy||{};
    const total=pvWatts(states[totalId],p);
    if(total!==null) {
      t.pv=total;
      d.display_total=true;
    }
    const at=Date.parse(sampleTime)/1000;
    const battery=d.has_battery===false ? 0 : -t.batteryPower;
    const measured=Number.isFinite(t.grid)&&Number.isFinite(t.power)&&t.power>=0&&
      (d.has_battery===false||Number.isFinite(t.batteryPower));
    const native=Number.isFinite(d.surplus_fast_w)&&Number.isFinite(d.surplus_slow_w);
    if(native) {
      this.fast=d.surplus_fast_w;
      this.slow=d.surplus_slow_w;
      this.at=at;
    } else if(measured && Number.isFinite(at)) {
      // Telemetry is already AC with import and battery charging positive.
      const raw=surplus(-t.grid,t.power,p.target_enabled?battery:Math.max(0,battery));
      const dt=at-this.at;
      const reset=this.gap||!Number.isFinite(dt)||dt>(p.power_max_age_s??60);
      if(reset||dt>0) {
        this.fast=smooth(reset?null:this.fast,raw,dt,p.surplus_fast_tau_s??20);
        this.slow=smooth(reset?null:this.slow,raw,dt,p.surplus_slow_tau_s??90);
        this.at=at;
      }
      d.surplus_fast_w=this.fast;
      d.surplus_slow_w=this.slow;
      d.display_filtered=true;
    }
    this.gap=!measured;
    d.telemetry=t;
    return {...attrs,control_status:d,surplus_fast_w:d.surplus_fast_w,surplus_slow_w:d.surplus_slow_w};
  }
}
