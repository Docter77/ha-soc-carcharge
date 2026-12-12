import test from 'node:test';
import assert from 'node:assert/strict';
import {pvFlowView,colorByLimit,COLORS} from '../frontend/carcharge-pvflow-view-v4.mjs';
const view={pv:500,pvSources:[200,300],house:1500,power:6300,grid:7000,battery:200,batterySoc:25,batteryMinimum:15,batteryMaximum:97,batteryTarget:35,inverterLimit:16000,vehicleSoc:1,target:94};
test('heating palette and original bundled symbols render without site references',()=>{
 const svg=pvFlowView(view);
 assert.equal(colorByLimit(250,[0,200,400,1000,2500]),COLORS.green);
 assert.match(svg,/stroke-dasharray:1 7/);assert.match(svg,/data:image\/svg\+xml;base64/);
 assert.doesNotMatch(svg,/undefined|NaN|192\.168|file:/);
 assert.match(svg,/200 W/);assert.match(svg,/300 W/);assert.match(svg,/500 W/);
});
test('battery arrow points from battery to inverter for discharge and reverses for charge',()=>{
 assert.match(pvFlowView(view),/class="flow" x1="314" y1="165" x2="268"/);
 assert.match(pvFlowView({...view,battery:-200}),/class="flow" x1="255" y1="165" x2="301"/);
});
test('missing measurements show placeholders without invented PV split or active arrows',()=>{
 const svg=pvFlowView({pv:null,house:null,power:null,grid:null,battery:null,batterySoc:null,vehicleSoc:null,target:80,inverterLimit:16000});
 assert.doesNotMatch(svg,/class="flow"|undefined|NaN/);assert.match(svg,/Daten fehlen/);assert.match(svg,/— W/);
});
