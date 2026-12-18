# 嘉立创EDA专业版 API 速查（lceda-pro CLI 会话）

所有脚本通过 `lceda-pro invoke --session <sid> --code-file <x.js>` 执行，脚本顶层可用 `await`，`return` 的值会以 JSON 输出。坐标单位 mil，角度为度。

## 1. 会话与文档

```js
// 取当前工程（PCB）
let info=null;
for(let i=0;i<40;i++){try{info=await eda.dmt_Project.getCurrentProjectInfo();}catch(e){info=null;}if(info&&info.data&&info.data.some(x=>x.pcb&&x.pcb.uuid))break;await new Promise(r=>setTimeout(r,400));}
const b=info.data.find(x=>x.pcb&&x.pcb.uuid);
const tab=await eda.dmt_EditorControl.openDocument(b.pcb.uuid);
await eda.dmt_EditorControl.waitForDocumentReady(tab);
await eda.dmt_EditorControl.activateDocument(tab);
```

- 重启：`lceda-pro stop` 后 `lceda-pro open --path "<工程.eprj3>"`，从输出 JSON 取 `value.sessionId`。
- **DRC、连通性、修改持久化必须在 restart 后验证**。
- 保存：`await eda.pcb_Document.save()`；原理图：`await eda.sch_Document.save()`。

## 2. 原理图

```js
// 页面
const pages=await eda.dmt_Schematic.getAllSchematicPagesInfo(sch.uuid);
const pg=pages.find(p=>p.name==='输入防护与电源');
const tab=await eda.dmt_EditorControl.openDocument(pg.uuid);
await eda.dmt_EditorControl.waitForDocumentReady(tab);
await eda.dmt_EditorControl.activateDocument(tab);

// 元件（dev 来自 eda.lib_Device.search / getByLcscIds）
const c=await eda.sch_PrimitiveComponent.create(dev, x, y, undefined, 0, false, true, true);
const id=c.getState_PrimitiveId();
await eda.sch_PrimitiveComponent.modify(id,{designator:'U9'});
await eda.sch_PrimitiveComponent.delete([id]);
const pins=await eda.sch_PrimitiveComponent.getAllPinsByPrimitiveId(id); // [{pinNumber,pinName,x,y}]

// 连线 / 网络标签
await eda.sch_PrimitiveWire.create([[x1,y1,x2,y2]], 'NET_NAME');
await eda.sch_PrimitiveWire.delete([wireId]);
await eda.sch_PrimitiveAttribute.createNetLabel(x2,y2,'NET_NAME');
// 改线网络
wire.setState_Net('NEW_NET'); // 同时改其 Name 属性
// 属性
await eda.sch_PrimitiveAttribute.modify(attrId,{value:'...'});
```

- 删除元件/改网络时：先找出引脚坐标，删除/修改落在引脚上的 wire，再删除挂在这些 wire 上的 attribute（`parentPrimitiveId` 匹配），最后删元件，避免残留悬空标签。
- 原理图属性里 `Supplier Part`（LCSC 编号）、`Manufacturer Part`、`Value`、`Footprint` 影响 BOM，改型号/替代料时同步改。
- 改完原理图后到 PCB：`await eda.pcb_Document.importChanges(undefined,true)`，等待 1–2 秒再保存。

## 3. PCB 图元

```js
// 元件
const comps=await eda.pcb_PrimitiveComponent.getAll();
await eda.pcb_PrimitiveComponent.modify(id,{x:100,y:200}); // 可靠
await eda.pcb_PrimitiveComponent.delete([id]);
const fp=comp.getState_Footprint(); // {uuid,libraryUuid,name}

// 焊盘（只读字段）
const pads=await eda.pcb_PrimitivePad.getAll();
p.getState_PadNumber(); p.getState_Net(); p.getState_X(); p.getState_Y(); p.getState_Layer(); p.getState_Pad();
// 焊盘归属元件：padId.startsWith(compId)（常用）；或 getState_ComponentId()（部分版本无此函数）

// 走线
await eda.pcb_PrimitiveLine.create('NET', layer, x1, y1, x2, y2, width, false);
await eda.pcb_PrimitiveLine.modify(id,{lineWidth:newW});
await eda.pcb_PrimitiveLine.delete([ids]);
l.getState_StartX()/StartY/EndX/EndY/LineWidth/Net/Layer/PrimitiveId();

// 过孔
await eda.pcb_PrimitiveVia.create('NET', x, y, holeDia, outerDia);
await eda.pcb_PrimitiveVia.delete([ids]);

// 铺铜
await eda.pcb_PrimitivePour.rebuildAllCopperRegions(); // 改线/过孔/焊盘后调用，等 1–2s 再 save
// 新建实心铺铜
const poly=eda.pcb_MathPolygon.createPolygon([x1,y1,'L',x2,y1,x2,y2,x1,y2,x1,y1]);
await eda.pcb_PrimitivePour.create('GND', layer, poly, 'solid', false, 'POUR_NAME', 0, 10, 10, false);

// 板框（Polyline，layer 11）
const ps=await eda.pcb_PrimitivePolyline.getAll();
ps[0].getState_Polygon(); // {"polygon":[0,0,"L",0,H,W,H,W,0,0,0]}

// DRC
const d=await eda.pcb_Drc.checkDetailed(false,false,false); // {violations:[...]}
// 字段: errorType, ruleName, layerIds, position{x,y}, obj1Type, obj2Type, obj1, obj2, clearance, minDistance, explanation
```

- 层号：1=顶层，2=底层，3/4=顶层/底层丝印，11=板框，12=多层（TH 焊盘），15/16=内层（按工程层叠而定）。
- 元件焊盘尺寸 `getState_Pad()` 形如 `['RECT', w, h, angle]` 或 `['OVAL', w, h]`、`['ELLIPSE', w, h]`；旋转元件的焊盘以实际 `getState_X/Y` 为准。
- 多引脚 IC 的焊盘顺序/坐标从快照读取，不要凭封装名猜。

## 4. 封装丝印（用于重叠/压焊盘检查）

```js
const s=String(await eda.lib_Footprint.getDocumentSource(fp.uuid, fp.libraryUuid));
// 每行 `{header}||{body}|`；header.type 为 POLY/FILL 且 body.layerId 为 3(顶层) 或 4(底层) 时：
//   body.width, body.path（'L'/坐标/ARC/CIRCLE/'R' 等混合格式）
// 按元件 rot 做旋转平移：x' = cx + lx*cos - ly*sin; y' = cy + lx*sin + ly*cos
```

## 5. 导出制造文件

```js
// 网表 (Protel2)
const net=await eda.sch_ManufactureData.getNetlistFile('PROJECT_NAME','Protel2');
await eda.sys_FileSystem.saveFileToFileSystem(DIR+'/rev_net.net', net);
// BOM (csv)
const csv=await eda.sch_ManufactureData.getBomFile('PROJECT_NAME_BOM','csv');
const txt=await csv.text();
await eda.sys_FileSystem.saveFileToFileSystem(DIR+'/rev_bom.csv', new Blob([txt],{type:'text/csv'}));
```

- 保存文件用 `eda.sys_FileSystem.saveFileToFileSystem(path, blobOrString)`；同路径覆盖有时不生效，渲染图等输出先删旧文件或换新文件名。
- 渲染截图：`await eda.pcb_Document.zoomToBoardOutline(); await eda.dmt_EditorControl.getCurrentRenderedAreaImage(tab)`。

## 6. 已知坑

1. **rotation 修改**：`pcb_PrimitiveComponent.modify(id,{rotation:90})` 可能不更新 `getState_Rotation()`，但焊盘坐标可能已经转了；改后一定重新读焊盘坐标，不要假设角度。
2. **pad modify**：`pcb_PrimitivePad.modify` 改 `pad`/`net`/`padNumber` 可能在 stop/open 后丢失，且 `pad` 形状字符串解析可能异常（如 `OVAL,1,70.9` 变 `OVAL,0.025,70.9`）。需要持久修改时用 `p.setState_Pad([...]); p.done()`，并在 restart 后复查；改网络优先走原理图 + `importChanges`。
3. **DRC 必须 restart 后运行**；未重启时 DRC 结果可能为空或过期。
4. **删线/移器件后**：旧的走线不会自动跟随，必须删旧线重布；删线后检查是否有悬空线段（DRC No Connection 会报）。
5. **铺铜**：移动器件/改线后不重建铺铜会导致连通性/孤铜判断错误；`rebuildAllCopperRegions()` 后等待 1–2 秒再保存。
6. **导入变更**：`importChanges(undefined,true)` 不会自动删除 PCB 上已删元件时，先手动 `pcb_PrimitiveComponent.delete`，再 importChanges 同步网络。
7. **网络标签**：改原理图网络时，wire 的 net 与其 Name 属性要一起改；删 wire 前先删其 attribute。
8. **丝印层**：顶层丝印 layerId=3、底层=4；检查丝印重叠/压焊盘时要把线宽算进去（墨线边缘间距 = 中心距 − 线宽/2 之和）。
9. **单位**：PCB API 全部 mil；封装源文件 body 内坐标同为 mil；复杂多边形 `complexPolygon` 的填充数据单位可能为 0.1mil（×10 转 mil），仅用于离线分析。
10. **只改原理图属性不 `sync` → Netlist Error**：改 `Add into BOM`/`Manufacturer Part` 等属性后必须 `eda.pcb_Document.importChanges(undefined,true)` 再 `restart`+DRC；否则第一次 DRC 会报 `Netlist Error`，浪费一轮重启/DRC。用 `lceda_runner.py sync` 或 `bom-edit ... --sync` 避免。
11. **BOM 属性覆盖不改 Device/封装**：`Manufacturer Part`/`Supplier Part` 等只是原理图属性，改后 BOM 会变，但符号/封装/3D 仍指向旧 Device；同封装同引脚可覆盖，异封装必须换器件并改 PCB。换料前用 `part <C编号> --compare-des <位号>` 核对焊盘，且人工核对引脚/绕组/极性。
12. **旧快照会骗人**：删器件/改板后若 `logs/board_snap.json` 未刷新，元件数/坐标仍是旧的；`check`/`find` 会按工程文件 mtime 检测过期并自动 `snap`（stderr 提示 `[cache] snapshot stale`）。
13. **底层封装的 y 轴**：`lib_Footprint.getDocumentSource` 给的是顶视封装坐标；底层元件（layer=2）在板上是镜像的，`part --compare-des` 比较时要对候选焊盘做 y→-y（工具已处理）；否则会把 L3 这类底层器件误判为焊盘不重叠。
14. **EDA 重启后就绪**：`lceda-pro open` 返回 sessionId 不代表 EDA 已完成加载；`verify` 里用轻量 `return {ready:true}` 探针轮询（10s/次，最多 90s），避免刚重启就发 180s 的 snap 导致 REQUEST_TIMEOUT。
