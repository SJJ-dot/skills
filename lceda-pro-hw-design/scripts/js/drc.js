let __info=null;
for(let i=0;i<30;i++){try{__info=await eda.dmt_Project.getCurrentProjectInfo();}catch(e){__info=null;}if(__info&&__info.data&&__info.data.some(x=>x.pcb&&x.pcb.uuid))break;await new Promise(r=>setTimeout(r,300));}
const b=__info.data.find(x=>x.pcb&&x.pcb.uuid);
const t=await eda.dmt_EditorControl.openDocument(b.pcb.uuid);
await eda.dmt_EditorControl.waitForDocumentReady(t);
await eda.dmt_EditorControl.activateDocument(t);
const d=await eda.pcb_Drc.checkDetailed(false,false,false);
const vs=d.violations||[];
const res=vs.map(v=>({e:v.errorType,r:v.ruleName,l:v.layerIds,p:v.position&&[Math.round(v.position.x*100)/100,Math.round(v.position.y*100)/100],a:v.obj1Type,b:v.obj2Type,o1:v.obj1,o2:v.obj2,cl:v.clearance,md:v.minDistance!==undefined?Math.round(v.minDistance*1000)/1000:null,ex:v.explanation}));
await eda.sys_FileSystem.saveFileToFileSystem('__OUT__', new Blob([JSON.stringify(res)],{type:'application/json'}));
return {count:res.length, sample:res.slice(0,15)};
