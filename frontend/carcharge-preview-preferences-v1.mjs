// Only isolated laboratory preferences. Never restore a running session or live HA state.
export const previewPreferenceKey='scc.preview.preferences.v1';
export function savePreviewPreferences(model,storage){
 storage.setItem(previewPreferenceKey,JSON.stringify({version:1,wallboxProfile:model.wallboxProfile,inverterLimit:model.inverterLimit,settings:{...model.settings}}));
}
export function restorePreviewPreferences(model,storage){
 let saved;
 try{saved=JSON.parse(storage.getItem(previewPreferenceKey)||'null');}catch{return false;}
 if(!saved||saved.version!==1||!['3.7','7.4','11','22'].includes(saved.wallboxProfile))return false;
 const s=saved.settings;
 if(!s||!['auto','man'].includes(s.mode)||!['auto','1','3'].includes(s.phase)||!Number.isInteger(s.current)||s.current<6||s.current>32||!Number.isInteger(s.target)||s.target<10||s.target>100||s.target%10||!Number.isFinite(s.houseTarget)||s.houseTarget<20||s.houseTarget>90||!Number.isFinite(s.reserve)||s.reserve<0||s.reserve>s.houseTarget-5||![6000,10000,15000,20000].includes(saved.inverterLimit))return false;
 model.setWallboxProfile(saved.wallboxProfile);
 model.setInverter(saved.inverterLimit);
 model.setBattery(s.houseTarget,s.reserve);
 model.set('mode',s.mode);
 model.set('phase',model.wallboxProfile==='3.7'||model.wallboxProfile==='7.4'?'1':s.phase);
 model.set('current',Math.min(s.current,model.wallboxLimit));
 model.set('target',s.target);
 return true;
}
