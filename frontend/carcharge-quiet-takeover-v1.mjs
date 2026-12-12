/* Local UI intent only. No timer is created by saved preferences or HA startup. */
export const canTakeOver = v => v.active && !v.owned && !v.armed &&
  v.feedbackValid === true && v.connected === true && v.on === true &&
  Number.isFinite(v.power) && v.power > 50;

export class QuietTakeover {
 constructor(read, run, schedule=setTimeout, clear=clearTimeout){
  this.read=read;this.run=run;this.schedule=schedule;this.clear=clear;this.timer=null;
 }
 cancel(){if(this.timer!==null)this.clear(this.timer);this.timer=null;}
 activity(seconds){
  this.cancel();
  if(!(seconds>0 && seconds<=300)||!canTakeOver(this.read()))return;
  this.timer=this.schedule(()=>this.commit(),seconds*1000);
 }
 changed(){if(!canTakeOver(this.read()))this.cancel();}
 async commit(){
  this.timer=null;
  const view=this.read();
  if(!canTakeOver(view))return;
  if(view.busy){this.timer=this.schedule(()=>this.commit(),500);return;}
  await this.run();
 }
}
