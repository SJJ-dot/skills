let info=null;
for(let i=0;i<40;i++){try{info=await eda.dmt_Project.getCurrentProjectInfo();}catch(e){info=null;}if(info&&info.data&&info.data.some(x=>x.schematic&&x.schematic.uuid))break;await new Promise(r=>setTimeout(r,400));}
if(!info) return {err:'no project info'};
const sch=info.data.find(x=>x.schematic&&x.schematic.uuid).schematic;
const pages=await eda.dmt_Schematic.getAllSchematicPagesInfo(sch.uuid);
const updates=__UPDATES__;
const out={ok:0,missing:[],err:[],notFound:[],pages:{},saved:false,errs:[]};
const remaining=new Set(Object.keys(updates));
for(const pg of pages){
  if(!remaining.size) break;
  const t=await eda.dmt_EditorControl.openDocument(pg.uuid);
  await eda.dmt_EditorControl.waitForDocumentReady(t);
  await eda.dmt_EditorControl.activateDocument(t);
  const comps=await eda.sch_PrimitiveComponent.getAll()||[];
  const attrs=await eda.sch_PrimitiveAttribute.getAll()||[];
  for(const c of comps){
    const d=c.designator||(c.getState_Designator?c.getState_Designator():'');
    if(!remaining.has(d)) continue;
    const cid=c.primitiveId||(c.getState_PrimitiveId?c.getState_PrimitiveId():null);
    const kv=updates[d];
    for(const [k,v] of Object.entries(kv)){
      const a=attrs.find(a=>(a.parentPrimitiveId||(a.getState_ParentId?a.getState_ParentId():null))===cid && (a.key||(a.getState_Key?a.getState_Key():null))===k);
      if(!a){ out.missing.push([d,k]); continue; }
      try{
        await eda.sch_PrimitiveAttribute.modify(a.primitiveId||(a.getState_PrimitiveId?a.getState_PrimitiveId():null),{value:String(v)});
        out.ok++;
      }catch(e){ out.err.push([d,k,String(e)]); }
    }
    out.pages[d]=pg.name;
    remaining.delete(d);
  }
}
for(const d of remaining) out.notFound.push(d);
try{ await eda.sch_Document.save(); out.saved=true; }catch(e){ out.errs.push('save '+e); }
return out;
