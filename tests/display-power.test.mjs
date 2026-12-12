import test from 'node:test';
import assert from 'node:assert/strict';
import {DisplayPower,pvWatts} from '../frontend/carcharge-display-power-v1.mjs';

const row=(state,unit='W')=>({state,attributes:{unit_of_measurement:unit}});
const at=s=>new Date(1000000+1000*s).toISOString();
const sample=(grid,power,batteryPower)=>({
  policy:{target_enabled:true,surplus_fast_tau_s:20,surplus_slow_tau_s:90},
  control_status:{has_battery:true,telemetry:{grid,power,batteryPower,pv:null}},
});

test('independent idle and charging samples, missing PV, normalized signs and time constants',()=>{
  const display=new DisplayPower();
  const read=(s,t)=>display.update(s,{},undefined,at(t)).control_status;
  assert.equal(read(sample(4000,0,-200),0).surplus_fast_w,-4200);
  const result=read(sample(6000,6500,500),20);
  assert.equal(result.surplus_fast_w,-4200+5200*(-Math.expm1(-1)));
  assert.equal(result.surplus_slow_w,-4200+5200*(-Math.expm1(-20/90)));
  assert.equal(read(sample(0,0,0),20).surplus_fast_w,result.surplus_fast_w);
  for(const s of [sample(null,0,0),sample(0,null,0),sample(0,0,null)])
    assert.equal(read(s,30).surplus_fast_w,undefined);
  assert.equal(read(sample(0,0,0),40).surplus_slow_w,0);
});

test('aggregate is display only, including zero, without summing it with individual inputs',()=>{
  const s=sample(100,0,0);
  s.control_status.telemetry.pv=123;
  const display=new DisplayPower();
  for(const [state,pv] of [['1.2',1200],['0',0],['unavailable',123]]) {
    const r=display.update(s,{total:row(state,'kW')},'total',at(0));
    assert.equal(r.control_status.telemetry.pv,pv);
    assert.equal(r.surplus_fast_w,-100);
    assert.equal(s.control_status.telemetry.pv,123);
    assert.equal(s.control_status.surplus_fast_w,undefined);
  }
  assert.equal(pvWatts(row('200'),{pv_power_is_dc:true,pv_conversion_efficiency:0.9}),180);
  for(const invalid of [row('2','kWh'),row(' '),row('unknown'),row('-1'),{state:'3',attributes:{restored:true,unit_of_measurement:'W'}}])
    assert.equal(pvWatts(invalid),null);
});

test('backend metrics take priority, basic mode ignores battery charge and no storage needs no meter',()=>{
  const s=sample(0,500,700);
  s.policy.target_enabled=false;
  const read=()=>new DisplayPower().update(s,{},undefined,at(0));
  assert.equal(read().surplus_fast_w,500);
  s.control_status.has_battery=false;
  s.control_status.telemetry.batteryPower=null;
  assert.equal(read().surplus_slow_w,500);
  Object.assign(s.control_status,{surplus_fast_w:0,surplus_slow_w:120});
  assert.equal(read().surplus_fast_w,0);
  assert.equal(read().surplus_slow_w,120);
});
