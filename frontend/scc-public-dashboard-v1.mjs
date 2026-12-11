import './carcharge-control-ui-v3.mjs';
import './carcharge-simulator-ui-v6.mjs';
const dashboard=document.querySelector('scc-control-preview-v3');
for(const tab of document.querySelectorAll('[data-view]'))tab.addEventListener('click',()=>{
 const graphic=tab.dataset.view==='dashboard';
 document.querySelector('#dashboard').hidden=!graphic;
 document.querySelector('#laboratory').hidden=graphic;
 dashboard.active=graphic;
 document.querySelectorAll('[data-view]').forEach(b=>b.setAttribute('aria-selected',String(b===tab)));
});
