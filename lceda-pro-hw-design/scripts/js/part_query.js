const sys=await eda.lib_LibrariesList.getSystemLibraryUuid();
const codes=__CODES__;
const out={parts:[],errs:[]};
function parseRecords(src,type){
  const arr=[];
  for(const line of String(src).split('\n')){
    if(!line.includes('"type":"'+type+'"')) continue;
    const k=line.indexOf('||'); if(k<0) continue;
    let body=line.slice(k+2); if(body.endsWith('|')) body=body.slice(0,-1);
    try{ arr.push(JSON.parse(body)); }catch(e){}
  }
  return arr;
}
for(const code of codes){
  try{
    const r=await eda.lib_Device.getByLcscIds([code],sys,false);
    const dev=(r||[])[0];
    if(!dev){ out.errs.push(code+': not found'); continue; }
    const rec={code,name:dev.name,description:dev.description||null,symbolUuid:dev.symbol?dev.symbol.uuid:null,footprintUuid:dev.footprint?dev.footprint.uuid:null,footprintName:dev.footprintName||null,other:{},pads:[],pins:[]};
    for(const [k,v] of Object.entries(dev.otherProperty||{})){
      if(/3D Model|Symbol|Footprint|Unique ID|Reuse|Group|Channel/i.test(k)) continue;
      rec.other[k]=v;
    }
    if(dev.footprint&&dev.footprint.uuid){
      const fs=String(await eda.lib_Footprint.getDocumentSource(dev.footprint.uuid,dev.libraryUuid||sys));
      rec.pads=parseRecords(fs,'PAD').map(b=>({n:String(b.num),x:b.centerX,y:b.centerY,w:b.defaultPad?b.defaultPad.width:null,h:b.defaultPad?b.defaultPad.height:null,type:b.defaultPad?b.defaultPad.padType:null,angle:b.padAngle||0}));
      if(!rec.footprintName){
        const fa=parseRecords(fs,'ATTR').find(a=>a.key==='Footprint'||a.key==='Name');
        if(fa&&fa.value) rec.footprintName=fa.value;
      }
    }
    if(dev.symbol&&dev.symbol.uuid){
      const ss=String(await eda.lib_Symbol.getDocumentSource(dev.symbol.uuid,dev.libraryUuid||sys));
      rec.pins=parseRecords(ss,'PIN').map(b=>({id:b.partId||null,x:b.x,y:b.y,rot:b.rotation||0}));
    }
    out.parts.push(rec);
  }catch(e){ out.errs.push(code+': '+e); }
}
return out;
