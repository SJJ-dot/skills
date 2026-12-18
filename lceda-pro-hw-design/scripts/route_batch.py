#!/usr/bin/env python3
"""route_batch.py - 多网络批量 A* 布线规划器（AI 辅助高效布线的落线前一步）。

在 route_plan.py 的单网络 A* 之上做三件事：
  1. 按任务清单顺序逐条规划，已规划的路径作为后续任务的新障碍（避免新线互相穿越）；
  2. 汇总成一个可一次 invoke 的 JS 脚本（含重建铺铜 + 保存）；
  3. 输出方案 JSON（每条网络的长度/段数/过孔/状态），供 AI 核查后再落线。

本脚本只做本地几何计算，不改工程；确认方案后再用 lceda_runner.py invoke 落线，
随后 restart + snap + drc 验证。

用法:
  python route_batch.py --snap logs/board_snap.json --tasks tasks.json \
      --out logs/route_batch_apply.js --json logs/route_batch_plan.json

任务清单 JSON 为数组，每项字段见 SKILL.md「批量布线任务清单格式」。
"""
import argparse
import copy
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import route_plan as rp  # noqa: E402  复用 A* 核心


def load_tasks(path):
    d = json.load(open(path, encoding="utf-8"))
    if isinstance(d, dict):
        d = d.get("tasks", [])
    if not isinstance(d, list):
        raise SystemExit("tasks must be a list (or {'tasks': [...]})")
    return d


def add_planned_obstacles(work, res, via_d):
    """把已规划路径写回工作快照，作为后续网络的障碍。"""
    for seg in res["segments"]:
        pts = seg["pts"]
        for i in range(len(pts) - 1):
            x1, y1 = pts[i]
            x2, y2 = pts[i + 1]
            if abs(x1 - x2) < 1e-6 and abs(y1 - y2) < 1e-6:
                continue
            work["lines"].append({
                "net": res["net"], "lay": seg["layer"],
                "x1": x1, "y1": y1, "x2": x2, "y2": y2, "w": res["width"],
            })
    for vx, vy in res["vias"]:
        work["vias"].append({"net": res["net"], "x": vx, "y": vy, "d": via_d})


def emit_primitives(net, res, via_hole, via_d):
    """生成单条路径的落线 JS 行（不含开文档/保存头尾）。"""
    out = []
    for seg in res["segments"]:
        pts = seg["pts"]
        for i in range(len(pts) - 1):
            x1, y1 = pts[i]
            x2, y2 = pts[i + 1]
            if abs(x1 - x2) < 1e-6 and abs(y1 - y2) < 1e-6:
                continue
            out.append(
                "try{ await eda.pcb_PrimitiveLine.create(%s,%d,%s,%s,%s,%s,%s,false); out.lines++; }"
                "catch(e){ out.fail.push('line '+String(e)); }"
                % (json.dumps(net), seg["layer"], x1, y1, x2, y2, res["width"])
            )
    for vx, vy in res["vias"]:
        out.append(
            "try{ await eda.pcb_PrimitiveVia.create(%s,%s,%s,%s,%s); out.vias++; }"
            "catch(e){ out.fail.push('via '+String(e)); }"
            % (json.dumps(net), vx, vy, via_hole, via_d)
        )
    return out


JS_HEAD = [
    "const info=await eda.dmt_Project.getCurrentProjectInfo();",
    "const b=info.data.find(x=>x.pcb&&x.pcb.uuid);",
    "const t=await eda.dmt_EditorControl.openDocument(b.pcb.uuid);",
    "await eda.dmt_EditorControl.waitForDocumentReady(t);",
    "await eda.dmt_EditorControl.activateDocument(t);",
    "const out={lines:0,vias:0,fail:[]};",
]
JS_TAIL = [
    "try{ await eda.pcb_PrimitivePour.rebuildAllCopperRegions(); }catch(e){}",
    "await new Promise(r=>setTimeout(r,1200));",
    "try{ await eda.pcb_Document.save(); }catch(e){ out.fail.push('save '+e); }",
    "return out;",
]


def main():
    ap = argparse.ArgumentParser(description="batch A* routing planner -> single lceda-pro JS")
    ap.add_argument("--snap", default="logs/board_snap.json")
    ap.add_argument("--tasks", required=True, help="任务清单 JSON 文件路径")
    ap.add_argument("--out", default="logs/route_batch_apply.js")
    ap.add_argument("--json", dest="plan_json", default="logs/route_batch_plan.json")
    ap.add_argument("--step", type=float, default=5)
    ap.add_argument("--clearance", type=float, default=8)
    ap.add_argument("--via-cost", type=float, default=30)
    ap.add_argument("--via-hole", type=float, default=6)
    ap.add_argument("--via-d", type=float, default=12)
    ap.add_argument("--max-nodes", type=int, default=600000)
    ap.add_argument("--margin", type=float, default=15)
    a = ap.parse_args()

    snap = rp.load_snap(a.snap)
    tasks = load_tasks(a.tasks)
    work = copy.deepcopy(snap)
    js_lines = list(JS_HEAD)
    plans = []

    for i, task in enumerate(tasks, 1):
        try:
            net = task["net"]
            sx, sy, sl = rp.resolve_point(work, task["from"])
            gx, gy, gl = rp.resolve_point(work, task["to"])
            layer = int(task.get("layer") or sl or 1)
            layers = [int(x) for x in task["layers"]] if task.get("layers") else [layer]
            if layer not in layers:
                layers.insert(0, layer)
            width = float(task.get("width", 10))
            clearance = float(task.get("clearance", a.clearance))
            step = float(task.get("step", a.step))
            via_cost = float(task.get("via_cost", a.via_cost))
            via_hole = float(task.get("via_hole", a.via_hole))
            via_d = float(task.get("via_d", a.via_d))
            max_nodes = int(task.get("max_nodes", a.max_nodes))

            res = rp.plan(work, net, (sx, sy), (gx, gy), layer, layers, width,
                          clearance, step, via_cost, via_d, max_nodes, a.margin)
            js_lines.extend(emit_primitives(net, res, via_hole, via_d))
            add_planned_obstacles(work, res, via_d)
            plans.append({
                "order": i, "net": net, "from": task["from"], "to": task["to"],
                "layer": layer, "layers": layers, "width": width,
                "length": res["length"], "segments": len(res["segments"]),
                "vias": len(res["vias"]), "expanded": res["expanded"],
                "status": "ok",
            })
        except SystemExit as e:
            plans.append({"order": i, "net": task.get("net", "?"), "from": task.get("from"),
                          "to": task.get("to"), "status": "failed", "reason": str(e)})
        except Exception as e:
            plans.append({"order": i, "net": task.get("net", "?"), "from": task.get("from"),
                          "to": task.get("to"), "status": "failed",
                          "reason": "%s: %s" % (type(e).__name__, e)})

    js_all = js_lines + JS_TAIL
    for path in (a.out, a.plan_json):
        d = os.path.dirname(os.path.abspath(path))
        if d:
            os.makedirs(d, exist_ok=True)
    open(a.out, "w", encoding="utf-8").write("\n".join(js_all) + "\n")
    json.dump(plans, open(a.plan_json, "w", encoding="utf-8"), ensure_ascii=False, indent=1)

    ok = sum(1 for p in plans if p["status"] == "ok")
    print(json.dumps({
        "out": a.out, "plan": a.plan_json, "tasks": len(plans), "ok": ok,
        "failed": len(plans) - ok,
        "total_length_mil": round(sum(p.get("length", 0) for p in plans if p["status"] == "ok"), 1),
        "failed_nets": [p.get("net") for p in plans if p["status"] != "ok"],
    }, ensure_ascii=False))


if __name__ == "__main__":
    main()
