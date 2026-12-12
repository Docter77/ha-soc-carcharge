import test from 'node:test';
import assert from 'node:assert/strict';
import {QuietTakeover} from '../frontend/carcharge-quiet-takeover-v1.mjs';

const running={active:true,owned:false,armed:false,feedbackValid:true,connected:true,on:true,power:6300};
function fixture(){let view={...running},calls=0,timer;const waits=[];
 const quiet=new QuietTakeover(()=>view,async()=>{calls++;},(fn,ms)=>{timer=fn;waits.push(ms);return fn;},()=>{timer=null;});
 return {quiet,waits,get calls(){return calls;},fire:()=>timer?.(),set:v=>{view={...view,...v};},get pending(){return !!timer;}};}
test('only new interaction schedules takeover after 20 quiet seconds; further movement resets it',async()=>{
 const f=fixture();assert.equal(f.pending,false);f.quiet.activity(20);f.quiet.activity(20);
 assert.deepEqual(f.waits,[20000,20000]);await f.fire();assert.equal(f.calls,1);
});
test('idle, missing feedback, disconnected, owned and observer cannot be adopted',async()=>{
 for(const change of [{power:0},{on:false},{feedbackValid:false},{connected:false},{owned:true},{active:false}]){
  const f=fixture();f.set(change);f.quiet.activity(20);assert.equal(f.pending,false);assert.equal(f.calls,0);
 }
});
test('Stop, changed telemetry and leaving the card cancel pending intent',async()=>{
 const f=fixture();f.quiet.activity(20);f.quiet.cancel();assert.equal(f.pending,false);
 f.quiet.activity(20);f.set({feedbackValid:false});f.quiet.changed();assert.equal(f.pending,false);
});
test('rechecks fresh telemetry and waits for preference write before adoption',async()=>{
 const f=fixture();f.quiet.activity(20);f.set({busy:true});await f.fire();assert.equal(f.calls,0);assert.equal(f.waits.at(-1),500);
 f.set({busy:false,on:false});await f.fire();assert.equal(f.calls,0);
});
test('three-second quiet interval replaces the earlier site interval',async()=>{
 const f=fixture();f.quiet.activity(3);assert.equal(f.waits[0],3000);await f.fire();assert.equal(f.calls,1);
});
