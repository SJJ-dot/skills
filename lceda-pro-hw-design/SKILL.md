---
name: lceda-pro-hw-design
display_name: "嘉立创EDA AI 辅助布线"
display_name_en: "LCEDA Pro AI-Assisted Routing"
description: "AI 辅助嘉立创EDA专业版高效布线：从板级快照自动识别网络/焊盘/障碍，按『先方案后落线、批量规划、一次落线、一次 DRC』的流程完成点对点与多网络布线，支持 A* 避让、45° 走线、多层换孔、关键网络优先级与布线后 DRC 收敛。涉及嘉立创EDA、lceda-pro、PCB 布线、点对点连线、A* 走线、换孔、改板走线、DRC 修复时使用。"
description_zh: "AI 辅助嘉立创高效布线方案"
agent_created: true
---

# 嘉立创EDA专业版 · AI 辅助高效布线

**这个 skill 的唯一目标：把「布线」这件事做得又快又对。** 不做选型、不做原理图设计、不导出 BOM——那些交给别的工具。这里的每条规则都服务于一个目的：让 AI 在最少次数的 EDA 会话调用里，算出可落地的走线并验证到 DRC=0。

## 核心理念：AI 是布线规划师，不是点击操作员

- **方案先于落线**：先在本地把网络拓扑、关键网络优先级、层策略、线宽/间距想清楚，写成方案，再动 EDA。禁止边看边点。
- **一次会话，一次落线**：EDA 调用很慢。所有查询靠本地快照，所有落线合并成一个 JS 脚本一次 invoke，所有修改完成后只 restart + DRC 一次。
- **可复算、可验证**：每条走线都是 A* 在几何网格上算出来的，有长度、段数、过孔数、扩展节点数等量化结果；落线后用 DRC 数字说话，不靠肉眼。

## 适用场景

- 点对点：把某网络的 A 焊盘连到 B 焊盘 / 重布某段走线 / 绕开障碍。
- 多网络批量：一次性布完一组网络（电源树、总线、同组信号），统一避让、统一落线。
- 关键网络：差分对、大电流、时钟、采样 Kelvin、栅极驱动——需要单独定层宽与回路策略。
- 改板：器件移动后的重布、DRC Safe Spacing / No Connection 修复、换层绕过拥塞。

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
| `check [--refresh]` | 本地丝印外框重叠 / 压焊盘 / 墨线间距检查 |
| `invoke <x.js>` | 执行自定义 JS 并打印返回 JSON |
| `export [dir]` | 导出网表 `rev_net.net` 与 BOM `rev_bom.csv` |
| `find <net\|des> [--refresh]` | 在快照里按网络或位号检索 |

- 布线规划脚本：
  - `scripts/route_plan.py`：单网络点对点 A* 路径计算，输出可直接落线的 JS。
  - `scripts/route_batch.py`：多网络批量布线规划，输入任务清单，逐条规划并把已规划路径作为后续障碍，输出**一个**合并的落线 JS + 方案 JSON。（见「批量布线 SOP」）
- 自定义 JS 用 `__OUT__` 占位输出路径（runner 会替换为绝对路径），示例见 `scripts/js/`。
- 坐标单位 mil，角度为度。层号：1=顶层，2=底层，3/4=顶/底丝印，11=板框，12=多层/通孔焊盘，15/16=内层（按工程层叠）。
- API 细节与踩坑见 `references/api_cookbook.md`；走线/布局核对清单见 `references/design_checklist.md`。

> **缓存铁律**：`logs/board_snap.json` 是本地事实源，所有查询都读它，不占用 EDA 会话。open/restart 后 EDA 未必就绪，先等 1–2 秒再 snap。每次用脚本改 PCB 并保存后，先 `snap` 刷新缓存，再用它判断——绝不用过期快照做结论。

## 布线 SOP（核心流程，严格按序）

### Step 0 · 读快照，建障碍地图
1. 先读 `logs/board_snap.json`；不存在才 `snap`。检查含 `comps/pads/lines/vias/pours/boardOutline/fpSilk`。
2. 用 `find <net>` 或本地脚本确认现有网络、焊盘坐标、已有走线/过孔，明确哪些是障碍。

### Step 1 · AI 出布线方案（先写下来，再动手）
在 `hardware_notes.md` 或回复中写清：

1. **网络分级与优先级**：电源/地 > 关键信号（差分、时钟、Kelvin、大电流）> 普通信号。关键网络先布、走最短路径、优先完整参考平面。
2. **每条网络的参数**：线宽（按电流/温升，`references/design_checklist.md`）、间距、允许层、是否换孔、过孔孔径/盘径。差分对按叠层算线宽/间距（如 USB 90Ω）、等长对称、参考平面完整。
3. **层策略**：信号优先表层、完整地平面不随意割裂；需要换层时确认换孔点周围无其他网络焊盘/走线，换层处补回流过孔。
4. **落线顺序**：从最难（障碍最密、最关键）到最易；批量任务按此顺序进 `route_batch.py`。

### Step 2 · 算路径（本地，不开 EDA）
- 单网络：`python scripts/route_plan.py --snap logs/board_snap.json --net <NET> --from <起点> --to <终点> --layer <L> --width <w> --clearance <c> --step 5 --out logs/route_apply.js`；换层加 `--layers 1,2,15,16 --via-cost 30`。
- 多网络：写任务清单 JSON，跑 `python scripts/route_batch.py --snap logs/board_snap.json --tasks tasks.json --out logs/route_batch_apply.js --json logs/route_batch_plan.json`。
- A* 只做几何计算器：45° 走线、自动避让其他网络焊盘/走线/过孔、满足线宽与间距、可选多层换孔。**禁止用自动布线引擎替代人工核查**，也禁止直角/线径突变。
- 算不出路径：按「拆分路径 → 换层 → 放宽栅格 → 加大 `--max-nodes`」顺序尝试，仍失败则报告卡点坐标让人决策，不要硬穿。

### Step 3 · 一次落线
- `python scripts/lceda_runner.py invoke logs/route_apply.js`（批量用 `route_batch_apply.js`）。脚本已含重建铺铜 + 保存，**不要拆成多次 invoke**。

### Step 4 · 验证收敛
1. `restart` → 等 1–2 秒 → `snap` 刷新缓存 → `drc`。
2. 读 `logs/drc.json`，按 `e`(类型)/`a,b`(对象)/`p`(坐标)/`md`(实测) 定位，逐项修复后重复 restart+drc，直到 `value` 为空（DRC=0）。
3. `check --refresh` + `check` 确认丝印不重叠、不压焊盘；`render` 看整体走线/铺铜有无视觉异常。
4. 导出前 `export` 刷新网表，确认 Netlist Error / No Connection 均为 0。

### Step 5 · 交付
- 输出：布线方案（网络/层/线宽/优先级）、落线统计（段数/过孔/总长）、DRC 结果、改板清单、渲染图路径。
- GUI 收尾提醒：泪滴（工具→泪滴，取消忽略 DRC）、铺铜重建、Gerber/钻孔/坐标文件重导出（旧导出会过期）、3D 检查。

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

1. **缓存优先**：查元件/焊盘/走线/网络一律读本地快照，禁止每步重新探测 EDA。
2. **先备份再动手**：改动前备份 `pcb/sch/eprj3/exports` 到 `backup_before_<tag>/`，记录当前 DRC=0 基线。
3. **原理图是源**：涉及网络增删，先改原理图并 `importChanges`，不要在 PCB 单边改网络（本 skill 主要做走线，非网络重构）。
4. **先本地算、再落线，一次落线**：走线几何在本地算完合并成一个脚本，避免几十次 invoke。
5. **一次重启 + 一次 DRC**：所有保存后 restart，再跑全量 DRC；只修报错点，不推倒重来。
6. **凡改必验**：DRC=0、无 No Connection、网表一致、丝印不重叠且不压焊盘；导出前再核一次。

## 常见坑（详见 references/api_cookbook.md）

- `pcb_PrimitiveComponent.modify(id,{rotation})` 常不生效但焊盘可能已转：改后重新读焊盘坐标，按实际坐标布线。
- `pcb_PrimitivePad.modify` 改 pad/net 可能在 stop/open 后丢失；改网络优先走原理图 + `importChanges`。
- DRC 必须在 `stop`+`open`（或 `restart`）后运行；未保存/未重启的结果不可信。
- 删线/移器件后旧线不自动跟随，必须删旧线重布；检查悬空线段（DRC No Connection）。
- 改线/过孔/焊盘后不重建铺铜会导致连通性判断错误；`rebuildAllCopperRegions()` 后等 1–2 秒再 save。
- `saveFileToFileSystem` 同路径覆盖有时不生效：渲染图等输出先删旧文件或换新文件名。
- 大工程/长会话拖慢响应：每次只读需要的字段，日志保持简短。

## 质量门（缺一不可）

- [ ] 布线方案已写清（网络分级/层策略/线宽优先级），关键网络逐项核对回路面积、参考平面、等长对称、远离干扰源。
- [ ] 全量 DRC = 0（含 Netlist Error、No Connection、Safe Spacing）。
- [ ] 网表一致；丝印外框无重叠、不压焊盘；极性/方向标记正确。
- [ ] A* 结果无直角、无线径突变、无跨网络间距违规；换孔点周围净空已确认。
- [ ] 泪滴/Gerber/坐标文件导出提醒已给出。
