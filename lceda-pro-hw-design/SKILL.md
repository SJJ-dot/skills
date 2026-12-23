---
name: lceda-pro-hw-design
display_name: "嘉立创EDA布线加速"
display_name_zh: "嘉立创EDA布线加速"
display_name_en: "LCEDA Pro Routing Accelerator"
description: "嘉立创EDA专业版布线加速与改板：A* 自动布线、一次落线、BOM/器件属性变更、同步与 DRC 收敛；涉及嘉立创EDA、lceda-pro、PCB 改板、布线、BOM、DRC 时使用。"
description_zh: "嘉立创EDA专业版布线加速与改板：A* 自动布线、一次落线、BOM/器件属性变更、同步与 DRC 收敛；涉及嘉立创EDA、lceda-pro、PCB 改板、布线、BOM、DRC 时使用。"
description_en: "Accelerate PCB routing and board edits in LCEDA Pro: A* routing, one-shot application, BOM/property edits, sync and DRC convergence. Use for LCEDA Pro, PCB routing, BOM edits or DRC."
agent_created: true
---
# 嘉立创EDA专业版 · 布线加速与改板

**核心目标：把改板和布线做快做对。** 本地快照缓存 + 本地几何规划/属性批量修改 + 最少 EDA 会话调用（一次落线/一次同步、一次重启、一次 DRC）。覆盖走线，也覆盖同封装换料、BOM 属性变更等改板操作。

## 适用场景

- 点对点：把某网络 A 焊盘连到 B 焊盘 / 重布某段走线 / 绕开障碍。
- 多网络批量：一次性布完一组网络（电源树、总线、同组信号），统一避让、统一落线。
- 关键网络：差分对、大电流、时钟、采样 Kelvin、栅极驱动——单独定层宽与回路策略。
- 改板：器件移动后的重布、DRC Safe Spacing / No Connection 修复、换层绕过拥塞。
- 换料/BOM：同封装同引脚替换（如 L3/Q1）、ESD 等支持器件进 BOM、DNP 切换、更新 Manufacturer Part / Supplier Part / 电气参数。

## 工具与环境

- CLI：`lceda-pro`（`stop` / `open --path <工程.eprj3>` / `invoke --session <sid> --code-file <x.js> --timeout 300000`）。
- 封装脚本 `scripts/lceda_runner.py`（优先用，别每次手写探测代码）：

| 命令 | 作用 |
|---|---|
| `open <xxx.eprj3>` | 重启并打开工程，session 写入 `.lceda_state.json` |
| `restart` | 用上次工程重开（新 session，**DRC 必须在此之后**） |
| `snap [--out logs/board_snap.json]` | 导出元件/焊盘/走线/过孔/覆铜/板框/封装丝印快照（本地缓存） |
| `drc [--out logs/drc.json]` | 全量 DRC（必须在 restart 后跑） |
| `render [--out logs/board.png]` | 整板渲染图 |
| `check [--refresh]` | 本地丝印外框重叠 / 压焊盘 / 墨线间距检查；快照过期自动刷新 |
| `invoke <x.js>` | 执行自定义 JS 并打印返回 JSON |
| `export [dir]` | 导出网表 `rev_net.net` 与 BOM `rev_bom.csv` |
| `find <net\|des> [--refresh]` | 在快照里按网络或位号检索；快照过期自动刷新 |
| `sync` | 原理图 → PCB `importChanges` + 重建铺铜 + 保存；**原理图改完先 sync** |
| `bom-edit --set "D11:Add into BOM=yes" --set "L3:Manufacturer Part=..." [--sync]` | 按位号批量改原理图属性（也可 `--json updates.json`）；`--sync` 改完立即同步 PCB |
| `part C20624725 [C33484 ...] [--compare-des L3] [--out logs/part.json]` | 按立创编号查封装焊盘/引脚/参数，并与当前器件焊盘比较是否可直替 |
| `verify [--sync]` | 一键完成（可选 sync）→ restart → 就绪等待 → snap → DRC → 丝印检查 |

- 布线规划脚本：
  - `scripts/route_plan.py`：单网络点对点 A* 路径计算，输出可直接落线的 JS。
  - `scripts/route_batch.py`：多网络批量布线规划，输入任务清单，逐条规划并把已规划路径作为后续障碍，输出**一个**合并的落线 JS + 方案 JSON。（见「批量布线 SOP」）
- 自定义 JS 用 `__OUT__` 占位输出路径（runner 会替换为绝对路径），示例见 `scripts/js/`。
- 坐标单位 mil，角度为度。层号：1=顶层，2=底层，3/4=顶/底丝印，11=板框，12=多层/通孔焊盘，15/16=内层（按工程层叠）。
- API 细节与踩坑见 `references/api_cookbook.md`；走线/布局核对清单见 `references/design_checklist.md`。

> **缓存铁律**：`logs/board_snap.json` 是本地事实源，所有查询都读它，不占用 EDA 会话。`check`/`find` 会检查快照是否比工程文件旧（`pcb/`、`sch/`、`.eprj3` 的 mtime），过期自动 `snap` 并在 stderr 打 `[cache] snapshot stale ...`。每次改完 PCB 保存后先 `snap`（或 `verify` 自带 snap），绝不用过期快照做结论。open/restart 后 EDA 未必就绪，先等 1–2 秒再 snap。

## 点对点/批量布线 SOP（核心流程）

### Step 0 · 读快照，建障碍地图
1. 先读 `logs/board_snap.json`；不存在才 `snap`。检查含 `comps/pads/lines/vias/pours/boardOutline/fpSilk`。
2. 用 `find <net>` 或本地脚本确认现有网络、焊盘坐标、已有走线/过孔，明确哪些是障碍。

### Step 1 · AI 出布线方案（先写下来，再动手）
在 `hardware_notes.md` 或回复中写清：
1. **网络分级与优先级**：电源/地 > 关键信号（差分、时钟、Kelvin、大电流）> 普通信号。关键网络先布、走最短路径、优先完整参考平面。
2. **每条网络参数**：线宽（按电流/温升，见 `references/design_checklist.md`）、间距、允许层、是否换孔、过孔孔径/盘径。差分对按叠层算线宽/间距（如 USB 90Ω）、等长对称、参考平面完整。
3. **层策略**：信号优先表层、完整地平面不随意割裂；换层处确认周围无其他网络焊盘/走线，必要时补回流过孔。
4. **落线顺序**：从最难（障碍最密、最关键）到最易；批量任务按此顺序进 `route_batch.py`。

### Step 2 · 算路径（本地，不开 EDA）
- 单网络：`python scripts/route_plan.py --snap logs/board_snap.json --net <NET> --from <起点> --to <终点> --layer <L> --width <w> --clearance <c> --step 5 --out logs/route_apply.js`；换层加 `--layers 1,2,15,16 --via-cost 30`。
- 多网络：写任务清单 JSON，跑 `python scripts/route_batch.py --snap logs/board_snap.json --tasks tasks.json --out logs/route_batch_apply.js --json logs/route_batch_plan.json`。
- A* 只做几何计算器：45° 走线、自动避让其他网络焊盘/走线/过孔、满足线宽与间距、可选多层换孔。**禁止用自动布线引擎替代人工核查**，也禁止直角/线径突变。
- 算不出路径：按「拆分路径 → 换层 → 放宽栅格 → 加大 `--max-nodes`」顺序尝试，仍失败则报告卡点坐标让人决策，不要硬穿。

### Step 3 · 一次落线
- `python scripts/lceda_runner.py invoke logs/route_apply.js`（批量用 `route_batch_apply.js`）。脚本已含重建铺铜 + 保存，**不要拆成多次 invoke**。

### Step 4 · 验证收敛
1. 优先用 `python scripts/lceda_runner.py verify`：自动 restart → 等 EDA 就绪 → snap → DRC → 丝印检查，一次返回 DRC 数量和丝印结果（约 40s）。
2. 手工等价流程：`restart` → 等 1–2 秒 → `snap` → `drc`；读 `logs/drc.json`，按 `e`(类型)/`a,b`(对象)/`p`(坐标)/`md`(实测) 定位，逐项修复直到 `value` 为空（DRC=0）。
3. `check --refresh` + `check` 确认丝印不重叠、不压焊盘；`render` 看整体走线/铺铜有无视觉异常。
4. 导出前 `export` 刷新网表，确认 Netlist Error / No Connection 均为 0。

### Step 5 · 交付
- 输出：布线方案（网络/层/线宽/优先级）、落线统计（段数/过孔/总长）、DRC 结果、改板清单、渲染图路径。
- GUI 收尾提醒：泪滴（工具→泪滴，取消忽略 DRC）、铺铜重建、Gerber/钻孔/坐标文件重导出（旧导出会过期）、3D 检查。

## 换料/BOM 属性变更 SOP（改板加速）

当任务是“换某器件型号 / 把 DNP 器件改为进 BOM / 更新料号属性 / 改器件参数”时，按以下顺序：

1. **备份 + 读缓存**：备份 `pcb/sch/eprj3/exports` 到 `backup_before_<tag>/`；读 `logs/board_snap.json` 确认当前位号、封装、焊盘。
2. **先核对是否可直替**：`python scripts/lceda_runner.py part <C编号> --compare-des <位号> --out logs/part.json`
   - 看 `pad_numbers_match`、`all_pads_overlap`、每个焊盘的 `dx/dy/cur_wh/cand_wh`；
   - 还要人工核对：引脚定义/绕组/极性、耐压/电流/温度/阻抗/DCR、3D 与周边限高、供货与库存。
   - **不同封装/引脚/绕组：不能只改 BOM 属性**，必须换器件并改 PCB 走线；`all_pads_overlap=true` 只说明焊盘可覆盖，不代表电气引脚兼容。
3. **一次批量改属性**：写 `updates.json` 或 `--set`，用 `bom-edit` 一次改完：
   ```bash
   python scripts/lceda_runner.py bom-edit --json logs/bom_edits.json --sync
   # 或
   python scripts/lceda_runner.py bom-edit \
     --set "D11:Add into BOM=yes" \
     --set "L3:Manufacturer Part=FACM7060F-701T" \
     --set "L3:Supplier Part=C20624725" --sync
   ```
   - 常见字段：`Add into BOM`（DNP 开关）、`Manufacturer Part`、`Manufacturer`、`Supplier Part`、`Supplier Footprint`、`LCSC Part Name`、`Description`、以及电气参数（`Current Rating`、`Drain to Source Voltage` 等）。
   - 属性覆盖**不会改** Device/符号/封装/3D 链接；同封装同引脚可覆盖，异封装必须换器件并改 PCB。
   - DNP 认证电路时，别把 ESD/上拉等支持器件一起 DNP（如 EP_I2C 的 D11/D12 应保留）。
4. **强制同步**：任何原理图属性/网络变更后，先 `sync`（或 `bom-edit ... --sync`）再重启；**禁止先 restart/DRC 后补 sync**，否则 DRC 报 `Netlist Error`（已实测）。
5. **验证**：`verify`（已 sync 时）或 `verify --sync`；确认 DRC=0、丝印 0 重叠/0 压焊盘。
6. **导出核对**：`export` 后检查 `rev_bom.csv` 位号/料号/数量、`rev_net.net` 网络；更新 `hardware_notes.md` 改板记录。

## 批量布线任务清单格式（route_batch.py）

`tasks.json` 为数组，每项：

```json
[
  {"net": "VBUS", "from": "C42.1", "to": "U3.5", "layer": 1, "width": 20, "clearance": 10},
  {"net": "USB_D+", "from": "U3.6", "to": "J1.3", "layer": 1, "width": 8, "clearance": 8,
   "layers": [1,2,15,16], "via_cost": 30, "via_hole": 6, "via_d": 12}
]
```

- `from`/`to`：坐标 `x,y` 或 `位号.焊盘号`（自动从快照取焊盘中心）。
- 必填：`net`/`from`/`to`/`layer`；可选：`width`/`clearance`/`step`/`layers`/`via_cost`/`via_hole`/`via_d`/`max_nodes`。
- 脚本按数组顺序规划，先完成的路径作为后续网络的障碍，因此**把关键/难布网络排在前面**。
- 输出 `route_batch_plan.json` 含每条网络的长度、段数、过孔、状态；`failed` 非空时先解决失败项再落线。

## 核心纪律

1. **缓存优先 + 新鲜度检查**：查元件/焊盘/走线/网络一律读本地快照；`check`/`find` 发现快照比工程旧会自动刷新，看到 `[cache] snapshot stale` 等刷新完成再用。
2. **先备份再动手**：改动前备份 `pcb/sch/eprj3/exports` 到 `backup_before_<tag>/`，记录当前 DRC=0 基线。
3. **原理图是源，改完必须 sync**：任何原理图属性/网络变更 → `sync`（`importChanges`）→ 再 `restart` → `drc`；禁止先 restart 后补 sync。
4. **批量脚本化**：走线用 `route_batch.py`，属性用 `bom-edit`，一轮修改合并成一个脚本/一次 invoke，避免几十次调用。
5. **一次 sync + 一次重启 + 一次 DRC**：优先 `verify --sync` 一条命令完成；DRC 失败只修报错点，不推倒重来。
6. **先本地算、再落线**：走线用 A* 几何计算，禁直角、禁线径突变；本工具只做计算器，禁止用自动布线引擎替代人工核查。
7. **换料必核对**：封装/焊盘/引脚/绕组/极性/耐压/电流/温度/库存逐项核对；不编造参数，不确定就标注“需查 Datasheet”。
8. **凡改必验**：DRC=0、无 No Connection、网表一致、丝印不重叠且不压焊盘；导出前再核一次 BOM/网表。

## 常见坑（详见 references/api_cookbook.md）

- **只改原理图属性不 `sync` 就 restart/DRC → 报 `Netlist Error`（本轮实测）**；`bom-edit --sync` 或 `sync` 后再 `verify`。
- **快照过期**：删了器件/改了板但 `board_snap.json` 还是旧元件数（如 130 vs 127）→ `check`/`find` 现在会自动检测并刷新；不要读旧缓存下结论。
- `pcb_PrimitiveComponent.modify(id,{rotation})` 常不生效但焊盘可能已转：改后重新读焊盘坐标，按实际坐标布线。
- `pcb_PrimitivePad.modify` 改 pad/net 可能在 stop/open 后丢失；改网络优先走原理图 + `importChanges`。
- DRC 必须在 `stop`+`open`（或 `restart`）后运行；未保存/未重启的结果不可信。
- 删线/移器件后旧线不自动跟随，必须删旧线重布；检查悬空线段（DRC No Connection）。
- 改线/过孔/焊盘后不重建铺铜会导致连通性判断错误；`rebuildAllCopperRegions()` 后等 1–2 秒再 save。
- `Add into BOM=no` 是 DNP；认证芯片 DNP 时别把 ESD/上拉一起 DNP。
- 属性覆盖只改 BOM 字段，不改 Device/符号/封装/3D 链接；换封装/引脚必须换器件并改 PCB。
- `part --compare-des` 的 `all_pads_overlap` 只说明焊盘可覆盖；绕组/极性/引脚定义/限高仍要人工核对。
- `saveFileToFileSystem` 同路径覆盖有时不生效：渲染图等输出先删旧文件或换新文件名。
- 大工程/长会话拖慢响应：每次只读需要的字段，日志保持简短。

## 质量门（缺一不可）

- [ ] 全量 DRC = 0（含 Netlist Error、No Connection、Safe Spacing）。
- [ ] 原理图网表 = PCB 网表；BOM 无多余/缺失位号，LCSC 料号/封装正确。
- [ ] 丝印外框无重叠、不压焊盘；连接器方向/极性标记正确。
- [ ] 电源/地回路、去耦、ESD/TVS、保险丝、差分/阻抗、大电流线宽、隔离间距已核对。
- [ ] 换料已核对封装/引脚/绕组/极性/耐压/电流/温度/库存。
- [ ] 泪滴/Gerber/坐标文件导出提醒已给出。
