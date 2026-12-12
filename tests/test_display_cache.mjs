import test from 'node:test';
import assert from 'node:assert/strict';
import {readDisplayCache,writeDisplayCache} from '../frontend/carcharge-display-cache-v1.mjs';
test('last genuine display values survive reload, stay entry scoped and never retain permissions',()=>{
 const entries=new Map(),storage={getItem:k=>entries.get(k),setItem:(k,v)=>entries.set(k,v)};
 writeDisplayCache('a',{telemetry:{pv:0,batterySoc:20,allowed:true,current:16,connected:true},panels:{east:0},target:55,fast:-4400,slow:-4300},storage);
 const result=readDisplayCache('a',storage);
 assert.deepEqual(result.telemetry,{pv:0,batterySoc:20});assert.equal(result.fast,-4400);assert.equal(result.panels.east,0);
 assert.deepEqual(readDisplayCache('b',storage),{});
});
test('broken storage and invalid numbers cannot create display values',()=>{
 assert.deepEqual(readDisplayCache('a',{getItem:()=>'{broken'}),{});
 assert.doesNotThrow(()=>writeDisplayCache('a',{}, {getItem(){throw Error();}}));
});
