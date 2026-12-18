let info=null;
for(let i=0;i<40;i++){try{info=await eda.dmt_Project.getCurrentProjectInfo();}catch(e){info=null;}if(info&&info.data&&info.data.some(x=>x.pcb&&x.pcb.uuid))break;await new Promise(r=>setTimeout(r,400));}
if(!info) return {err:'no project info'};
const b=info.data.find(x=>x.pcb&&x.pcb.uuid);
const t=await eda.dmt_EditorControl.openDocument(b.pcb.uuid);
await eda.dmt_EditorControl.waitForDocumentReady(t);
await eda.dmt_EditorControl.activateDocument(t);
const out={errs:[]};
try{ out.imported=await eda.pcb_Document.importChanges(undefined,true); }catch(e){ out.errs.push('import '+e); }
await new Promise(r=>setTimeout(r,1500));
try{ await eda.pcb_PrimitivePour.rebuildAllCopperRegions(); }catch(e){ out.errs.push('pour '+e); }
await new Promise(r=>setTimeout(r,1000));
try{ await eda.pcb_Document.save(); out.saved=true; }catch(e){ out.errs.push('save '+e); }
const comps=await eda.pcb_PrimitiveComponent.getAll()||[];
out.count=comps.length;
return out;
