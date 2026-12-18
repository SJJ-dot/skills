let __info=null;
for(let i=0;i<40;i++){try{__info=await eda.dmt_Project.getCurrentProjectInfo();}catch(e){__info=null;}if(__info&&__info.data&&__info.data.some(x=>x.pcb&&x.pcb.uuid))break;await new Promise(r=>setTimeout(r,400));}
const b=__info.data.find(x=>x.pcb&&x.pcb.uuid);
const t=await eda.dmt_EditorControl.openDocument(b.pcb.uuid);
await eda.dmt_EditorControl.waitForDocumentReady(t);
await eda.dmt_EditorControl.activateDocument(t);
const out={ts:Date.now(),comps:[],pads:[],lines:[],vias:[],pours:[],attrs:[],boardOutline:null,fpSilk:{},errs:[]};
const comps=await eda.pcb_PrimitiveComponent.getAll()||[];
const idMap={};
for(const c of comps){
  const id=c.getState_PrimitiveId();
  let fp={}; try{ fp=c.getState_Footprint?c.getState_Footprint():{}; }catch(e){}
  const rec={id,des:c.getState_Designator(),name:c.getState_Name(),x:c.getState_X(),y:c.getState_Y(),rot:c.getState_Rotation(),layer:c.getState_Layer(),fpUuid:fp.uuid||null,fpName:fp.name||null,fpLib:fp.libraryUuid||null};
  out.comps.push(rec); idMap[id]=rec.des;
}
const pads=await eda.pcb_PrimitivePad.getAll()||[];
for(const p of pads){
  const pid=p.getState_PrimitiveId(); let cid=null;
  for(const c of out.comps){ if(pid.startsWith(c.id)){ cid=c.id; break; } }
  out.pads.push({id:pid,comp:cid,des:cid?idMap[cid]:null,n:p.getState_PadNumber(),net:p.getState_Net(),x:p.getState_X(),y:p.getState_Y(),lay:p.getState_Layer(),pad:p.getState_Pad()});
}
const lines=await eda.pcb_PrimitiveLine.getAll()||[];
for(const l of lines){ out.lines.push({id:l.getState_PrimitiveId(),net:l.getState_Net(),lay:l.getState_Layer(),x1:l.getState_StartX(),y1:l.getState_StartY(),x2:l.getState_EndX(),y2:l.getState_EndY(),w:l.getState_LineWidth()}); }
const vias=await eda.pcb_PrimitiveVia.getAll()||[];
for(const v of vias){ out.vias.push({id:v.getState_PrimitiveId(),net:v.getState_Net(),x:v.getState_X(),y:v.getState_Y(),d:v.getState_Diameter(),hd:v.getState_HoleDiameter()}); }
const pours=await eda.pcb_PrimitivePour.getAll()||[];
for(const p of pours){
  let poly=null,pr=null,nm=null;
  try{ poly=p.getState_ComplexPolygon(); }catch(e){}
  try{ pr=p.getState_PourPriority?p.getState_PourPriority():null; }catch(e){}
  try{ nm=p.getState_PourName?p.getState_PourName():null; }catch(e){}
  out.pours.push({id:p.getState_PrimitiveId(),net:p.getState_Net(),layer:p.getState_Layer(),name:nm,priority:pr,polygon:poly});
}
try{
  const ps=await eda.pcb_PrimitivePolyline.getAll()||[];
  const ol=ps.find(p=>p.getState_Layer()===11);
  if(ol) out.boardOutline=ol.getState_Polygon();
}catch(e){ out.errs.push('outline '+e); }
const fps={}; const libMap={};
for(const c of out.comps){ if(c.fpUuid){ fps[c.fpUuid]={name:c.fpName}; libMap[c.fpUuid]=c.fpLib; } }
for(const uuid of Object.keys(fps)){
  try{
    const s=String(await eda.lib_Footprint.getDocumentSource(uuid, libMap[uuid]));
    const polylines=[]; const fills=[];
    for(const line of s.split('\n')){
      if(!line.includes('||')) continue;
      const k=line.indexOf('||'); const rest=line.slice(k+2); if(!rest.endsWith('|')) continue;
      let h,bb; try{ h=JSON.parse(line.slice(0,k)); bb=JSON.parse(rest.slice(0,-1)); }catch(e){ continue; }
      if(h.type==='POLY' && (bb.layerId===3||bb.layerId===4)) polylines.push({w:bb.width,layer:bb.layerId,path:bb.path});
      if(h.type==='FILL' && (bb.layerId===3||bb.layerId===4)) fills.push({w:bb.width,layer:bb.layerId,path:bb.path});
    }
    out.fpSilk[uuid]={name:fps[uuid].name,polylines,fills};
  }catch(e){ out.errs.push('fp '+uuid+' '+String(e).slice(0,80)); }
}
try{
  const attrs=await eda.pcb_PrimitiveAttribute.getAll()||[];
  for(const a of attrs){
    const k=a.getState_Key?a.getState_Key():null;
    if(k==='Designator'||k==='Name'){
      let par=null; try{ par=a.getState_ParentPrimitiveId?a.getState_ParentPrimitiveId():null; }catch(e){}
      out.attrs.push({des:idMap[par]||null,key:k,val:a.getState_Value(),x:a.getState_X(),y:a.getState_Y(),rot:a.getState_Rotation()});
    }
  }
}catch(e){ out.errs.push('attrs '+e); }
const txt=JSON.stringify(out);
await eda.sys_FileSystem.saveFileToFileSystem('__OUT__', new Blob([txt],{type:'application/json'}));
return {comps:out.comps.length,pads:out.pads.length,lines:out.lines.length,vias:out.vias.length,pours:out.pours.length,fpSilk:Object.keys(out.fpSilk).length,len:txt.length,errs:out.errs};
