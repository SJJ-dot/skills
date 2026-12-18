let __info=null;
for(let i=0;i<40;i++){try{__info=await eda.dmt_Project.getCurrentProjectInfo();}catch(e){__info=null;}if(__info&&__info.data&&__info.data.some(x=>x.schematic&&x.schematic.uuid))break;await new Promise(r=>setTimeout(r,500));}
const p=__info;
const b=p.data.find(x=>x.schematic);
const pages=b.schematic.page;
const tabId=await eda.dmt_EditorControl.openDocument(pages[0].uuid);
await eda.dmt_EditorControl.waitForDocumentReady(tabId);
await eda.sch_Document.waitForAllDocsConsistent({timeoutMs:60000});
const net=await eda.sch_ManufactureData.getNetlistFile('__NAME__','Protel2');
const netSaved=await eda.sys_FileSystem.saveFileToFileSystem('__DIR__/rev_net.net', net);
const csv=await eda.sch_ManufactureData.getBomFile('__NAME___BOM','csv');
const csvText=await csv.text();
const bomSaved=await eda.sys_FileSystem.saveFileToFileSystem('__DIR__/rev_bom.csv', new Blob([csvText],{type:'text/csv'}));
return {netSaved,bomSaved,netSize:net.size};
