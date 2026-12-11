/* Pure SOC curves and AC power balance. No Home Assistant/device access. */
const finite=x=>typeof x==='number'&&Number.isFinite(x);
export function pchip(xs,ys,value){
 const n=xs.length,h=xs.slice(1).map((x,i)=>x-xs[i]),m=h.map((x,i)=>(ys[i+1]-ys[i])/x),d=[];
 for(let i=0;i<n;i++){
  let v;
  if(i===0||i===n-1){const j=i===0?0:n-2,k=i===0?1:n-3;v=((2*h[j]+h[k])*m[j]-h[j]*m[k])/(h[j]+h[k]);if(v*m[j]<=0)v=0;else if(m[j]*m[k]<=0&&Math.abs(v)>3*Math.abs(m[j]))v=3*m[j];}
  else if(m[i-1]*m[i]<=0)v=0;
  else{const w1=2*h[i]+h[i-1],w2=h[i]+2*h[i-1];v=(w1+w2)/(w1/m[i-1]+w2/m[i]);}d.push(v);
 }
 let i=xs.findIndex(x=>x>value);i=Math.max(0,Math.min(n-2,i<0?n-2:i-1));const t=Math.max(0,Math.min(1,(value-xs[i])/h[i]));
 return (2*t**3-3*t**2+1)*ys[i]+(t**3-2*t**2+t)*h[i]*d[i]+(-2*t**3+3*t**2)*ys[i+1]+(t**3-t**2)*h[i]*d[i+1];
}
// Match Python round (ties to even), including exact integer anchors.
const round=x=>Math.abs(x%1)===.5?(Math.floor(x)%2===0?Math.floor(x):Math.ceil(x)):Math.round(x);
export function curve(soc,target,offset=0,minimum=10,maximum=100,scale=1,charge_limit_w=6000){
 const ceiling=Math.min(95,maximum-2);
 if(![soc,target,offset,minimum,maximum,scale,charge_limit_w].every(finite)||soc<0||soc>100||target<0||target>1000||offset< -50||offset>70||minimum<0||maximum<=0||maximum>100||minimum+11>=ceiling||scale<.1||scale>10||charge_limit_w<0||charge_limit_w>1e6)throw Error('curve_limits_invalid');
 const requested=target+offset,goal=Math.min(Math.max(minimum+6,requested),ceiling-5),knee=Math.max(.5,minimum,goal-15);
 let mid,end;if(goal<=30){mid=goal+15;end=goal+35;}else if(goal<=50){mid=goal+15;end=65+(goal-30)*.75;}else if(goal<=70){mid=65+(goal-50)*.75;end=80+(goal-50)*.5;}else if(goal<=85){mid=80+(goal-70)*2/3;end=90+(goal-70)/3;}else{mid=(goal+ceiling)/2;end=ceiling;}
 end=Math.min(end,ceiling);mid=mid<end?mid:(goal+end)/2;const left=[0,...(knee>5?[knee-5]:[]),knee],b=(goal+ceiling)/2,xs=[...left,goal,mid,end,100];
 const ons=[...left.map(p=>2400*(1+1.3*(1-p/b))),1900,1000,100,100],offs=[...left.map(p=>2000*(1+.3*(1-p/b))),1200,600,50,50];
 let on=pchip(xs,ons,soc),off=pchip(xs,offs,soc),reason='curve';
 if(charge_limit_w<on){on=charge_limit_w+300;off=charge_limit_w-150;reason='battery_charge_limit';}
 on=Math.max(100,on*scale);off=Math.max(50,off*scale);
 if(soc<=minimum+5||target>maximum){on=5000*scale;off=2500*scale;reason=target>maximum?'target_unreachable':'minimum_soc';}
 return {pv_on_w:round(on),pv_off_w:round(off),target_requested_pct:requested,target_effective_pct:goal,target_clamped:goal!==requested,target_unreachable:target>maximum,knee_pct:knee,mid_pct:mid,end_pct:end,reason};
}
export const smooth=(previous,value,elapsed,tau)=>previous===null||tau===0?value:previous+(-Math.expm1(-Math.max(0,elapsed)/tau))*(value-previous);
export const surplus=(grid,ev,battery=0,dc=false,eff=1)=>grid+ev-battery*(dc?(battery>=0?eff:1/eff):1);
// Match Python round(x, 1) using the exact IEEE-754 value, including
// decimal halves such as 67.25 and binary-near-halves such as 67.35.
export function roundOne(x){
 const sign=x<0?-1:1,view=new DataView(new ArrayBuffer(8));view.setFloat64(0,Math.abs(x));
 const bits=view.getBigUint64(0),e=Number((bits>>52n)&2047n),mant=(bits&((1n<<52n)-1n))+(e?1n<<52n:0n),exponent=e?e-1023-52:-1074;
 let n=mant*10n,d=1n;if(exponent>=0)n<<=BigInt(exponent);else d<<=BigInt(-exponent);
 let q=n/d;const twice=(n%d)*2n;if(twice>d||twice===d&&q%2n===1n)q++;
 return sign*Number(q)/10;
}
export function socStages(target,offset,minimum,maximum){
 const knee=Math.min(Math.max(minimum,target+offset),maximum-7);let end=maximum-2,start=knee+5,middle=start+Math.max(6,end-(knee+5))/2;
 if(start<=knee)start=knee+1;if(middle<=start)middle=start+1;if(end<=middle)end=middle+1;if(end>=maximum)end=maximum-1;if(middle>=end)middle=end-2;if(start>=middle)start=middle-2;
 return [knee,start,middle,end].map(v=>roundOne(v));
}
export function currentTarget(fast,soc,stages,phases,volts,minimum,limit,oneMax,threeMax,pv,house,inverter,bat,margin){
 const[,start,mid,end]=stages,power=phases===1?fast:Math.min(fast,Math.max(0,Math.min(pv,inverter)-house));
 let a=Math.min(limit,Math.max(minimum,Math.floor(Math.max(0,power)/volts))),cap;
 if(phases===1){if(soc<=start)a-=(a>minimum?1:0)+(a>=14?1:0);else a+=soc<mid?(soc-start)/Math.max(1,mid-start):soc<end?1+(soc-mid)/Math.max(1,end-mid)*3:4;if(soc>=end)a=oneMax;cap=Math.min(limit,oneMax);}
 else{const extra=soc>end?2:soc>start?1:0,boosted=Math.min(a+extra,threeMax);if(extra>0&&boosted*volts<=inverter)a=boosted;else if(extra>1&&Math.min(a+1,threeMax)*volts<=inverter)a=Math.min(a+1,threeMax);cap=Math.min(limit,threeMax);}
 const budget=Math.max(0,Math.min(inverter,Math.max(0,pv)+bat)-Math.max(0,house)-margin);cap=Math.min(cap,Math.floor(budget/volts));if(cap<minimum)return [0,budget];
 return [Math.min(cap,Math.max(minimum,Math.floor(a+.5))),budget];
}
