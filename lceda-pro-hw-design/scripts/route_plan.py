#!/usr/bin/env python3
"""route_plan.py - 2D/多铜层 A* 布线路径计算器（输出可直接交给 lceda-pro 的 JS 落线脚本）。

用法:
  python route_plan.py --snap logs/board_snap.json --net HV_RAW \
      --from 2087,960 --to 2115.8,960 --layer 1 --width 16 --clearance 8 --step 5 \
      --out logs/route_apply.js

说明:
- 输入坐标/线宽/间距均为 mil；支持 45° 走线、避让其他网络焊盘/走线/过孔、可选多层换孔。
- 不修改工程，只生成路径与 JS 脚本；确认后再用 lceda_runner.py invoke 落线，并重启跑 DRC。
- --layers 指定允许层（如 "1,2,15,16"），默认只用 --layer 单层；多层时按 --via-cost 换孔。
- --from/--to 也可以写成 位号.焊盘号（如 C42.1），自动从快照取焊盘中心。
"""
import argparse
import heapq
import json
import math
import os
import sys


def load_snap(path):
    d = json.load(open(path, encoding="utf-8"))
    for k in ("comps", "pads", "lines", "vias"):
        if k not in d:
            raise SystemExit("snap missing key: " + k)
    return d


def resolve_point(snap, s):
    if "." in s and not s.replace(".", "", 1).replace("-", "", 1).isdigit():
        des, num = s.rsplit(".", 1)
        for p in snap["pads"]:
            if p.get("des") == des and str(p.get("n")) == num:
                return float(p["x"]), float(p["y"]), p.get("lay")
        raise SystemExit("pad not found: " + s)
    x, y = s.split(",")
    return float(x), float(y), None


def board_bounds(snap):
    bo = snap.get("boardOutline")
    xs, ys = [], []
    if bo:
        poly = bo.get("polygon") if isinstance(bo, dict) else bo
        i = 0
        while isinstance(poly, list) and i < len(poly):
            t = poly[i]
            if isinstance(t, (int, float)) and i + 1 < len(poly) and isinstance(poly[i + 1], (int, float)):
                xs.append(t); ys.append(poly[i + 1]); i += 2
            else:
                i += 1
    if not xs:
        for p in snap["pads"]:
            xs.append(p["x"]); ys.append(p["y"])
    return min(xs), min(ys), max(xs), max(ys)


def pad_rects(p):
    try:
        sh, w, h = p["pad"][0], p["pad"][1], p["pad"][2]
    except Exception:
        return []
    # 粗略矩形（椭圆/圆按外接矩形处理，偏保守）
    return [(p["x"] - w / 2, p["y"] - h / 2, p["x"] + w / 2, p["y"] + h / 2)]


def raster_seg(grid, layers_mask, x1, y1, x2, y2, rad, step, nx, ny, ox, oy):
    n = max(1, int(math.hypot(x2 - x1, y2 - y1) / (step / 2)))
    r = int(math.ceil(rad / step))
    for k in range(n + 1):
        x = x1 + (x2 - x1) * k / n
        y = y1 + (y2 - y1) * k / n
        cx = int(round((x - ox) / step)); cy = int(round((y - oy) / step))
        for ly in layers_mask:
            g = grid[ly]
            for dy in range(-r, r + 1):
                yy = cy + dy
                if yy < 0 or yy >= ny:
                    continue
                for dx in range(-r, r + 1):
                    xx = cx + dx
                    if xx < 0 or xx >= nx:
                        continue
                    if (dx * dx + dy * dy) * step * step <= rad * rad + 1e-9:
                        g[yy][xx] = 1


def raster_rect(grid, layers_mask, x1, y1, x2, y2, pad, step, nx, ny, ox, oy):
    ix1 = max(0, int(math.floor((x1 - pad - ox) / step)))
    ix2 = min(nx - 1, int(math.ceil((x2 + pad - ox) / step)))
    iy1 = max(0, int(math.floor((y1 - pad - oy) / step)))
    iy2 = min(ny - 1, int(math.ceil((y2 + pad - oy) / step)))
    for ly in layers_mask:
        g = grid[ly]
        for yy in range(iy1, iy2 + 1):
            row = g[yy]
            for xx in range(ix1, ix2 + 1):
                row[xx] = 1


def simplify(pts):
    if len(pts) <= 2:
        return pts
    out = [pts[0]]
    for i in range(1, len(pts) - 1):
        ax, ay = out[-1]; bx, by = pts[i]; cx, cy = pts[i + 1]
        cross = (bx - ax) * (cy - by) - (by - ay) * (cx - bx)
        if abs(cross) > 1e-6:
            out.append(pts[i])
    out.append(pts[-1])
    return out


def chamfer(pts, m):
    """把 90° 拐角切成两段 45° 斜线（禁直角）。"""
    if len(pts) < 3:
        return pts
    out = [pts[0]]
    for i in range(1, len(pts) - 1):
        ax, ay = out[-1]; bx, by = pts[i]; cx, cy = pts[i + 1]
        u1x, u1y = bx - ax, by - ay; u2x, u2y = cx - bx, cy - by
        l1 = math.hypot(u1x, u1y); l2 = math.hypot(u2x, u2y)
        if l1 < 1e-9 or l2 < 1e-9:
            continue
        u1x /= l1; u1y /= l1; u2x /= l2; u2y /= l2
        dot = u1x * u2x + u1y * u2y
        if abs(dot) < 0.2:  # ~90° 拐角
            d = min(m, l1 * 0.45, l2 * 0.45)
            if d > 1e-6:
                out.append((bx - u1x * d, by - u1y * d))
                out.append((bx + u2x * d, by + u2y * d))
                continue
        out.append((bx, by))
    out.append(pts[-1])
    return out


def plan(snap, net, start, goal, layer, layers, width, clearance, step, via_cost, via_d, max_nodes, margin):
    x0, y0, x1, y1 = board_bounds(snap)
    ox, oy = x0 + margin, y0 + margin
    nx = int(math.floor((x1 - margin - ox) / step)) + 1
    ny = int(math.floor((y1 - margin - oy) / step)) + 1
    if nx < 2 or ny < 2:
        raise SystemExit("board too small / step too large")
    grid = {ly: [[0] * nx for _ in range(ny)] for ly in layers}
    all_layers = list(layers)
    trace_r = width / 2.0 + clearance
    # 焊盘
    for p in snap["pads"]:
        if p.get("net") == net:
            continue
        play = p.get("lay")
        if play in (12,):  # 多层/通孔焊盘：所有层都挡
            lm = all_layers
        elif play in layers:
            lm = [play]
        else:
            continue
        for (ax, ay, bx, by) in pad_rects(p):
            raster_rect(grid, lm, ax, ay, bx, by, trace_r, step, nx, ny, ox, oy)
    # 其他网络走线
    for l in snap["lines"]:
        if l.get("net") == net:
            continue
        if l.get("lay") not in layers:
            continue
        raster_seg(grid, [l["lay"]], l["x1"], l["y1"], l["x2"], l["y2"], l.get("w", 6) / 2.0 + trace_r, step, nx, ny, ox, oy)
    # 其他网络过孔（通孔，所有层挡）
    for v in snap["vias"]:
        if v.get("net") == net:
            continue
        raster_seg(grid, all_layers, v["x"], v["y"], v["x"], v["y"], v.get("d", 12) / 2.0 + trace_r, step, nx, ny, ox, oy)
    # 换孔可行点（过孔半径更大）
    via_ok = {}
    via_r = via_d / 2.0 + clearance
    for ly in all_layers:
        via_ok[ly] = [[0] * nx for _ in range(ny)]
    for p in snap["pads"]:
        if p.get("net") == net:
            continue
        play = p.get("lay")
        lm = all_layers if play == 12 else ([play] if play in layers else [])
        for (ax, ay, bx, by) in pad_rects(p):
            raster_rect(via_ok, lm, ax, ay, bx, by, via_r, step, nx, ny, ox, oy)
    for l in snap["lines"]:
        if l.get("net") == net or l.get("lay") not in layers:
            continue
        raster_seg(via_ok, [l["lay"]], l["x1"], l["y1"], l["x2"], l["y2"], l.get("w", 6) / 2.0 + via_r, step, nx, ny, ox, oy)
    for v in snap["vias"]:
        if v.get("net") == net:
            continue
        raster_seg(via_ok, all_layers, v["x"], v["y"], v["x"], v["y"], v.get("d", 12) / 2.0 + via_r, step, nx, ny, ox, oy)

    def to_cell(pt):
        return (int(round((pt[0] - ox) / step)), int(round((pt[1] - oy) / step)))

    sc = to_cell(start); gc = to_cell(goal)
    for (cx, cy), name in ((sc, "start"), (gc, "goal")):
        if cx < 0 or cy < 0 or cx >= nx or cy >= ny:
            raise SystemExit("%s outside board: %s" % (name, (start if name == "start" else goal)))
    start_layer = layer if layer in layers else layers[0]
    # 允许起终点落在自身焊盘/自身铜皮内：强制清空起点/终点附近其他网障碍（仅自身格）
    grid[start_layer][sc[1]][sc[0]] = 0
    grid[start_layer][gc[1]][gc[0]] = 0

    dirs = [(1, 0, 1.0), (-1, 0, 1.0), (0, 1, 1.0), (0, -1, 1.0),
            (1, 1, 1.4142), (1, -1, 1.4142), (-1, 1, 1.4142), (-1, -1, 1.4142)]
    INF = float("inf")
    dist = {}; prev = {}
    pq = []
    s_state = (start_layer, sc[0], sc[1])
    dist[s_state] = 0.0
    heapq.heappush(pq, (0.0, 0.0, s_state))
    goal_state = None
    expanded = 0
    while pq and expanded < max_nodes:
        f, d, st = heapq.heappop(pq)
        if d > dist.get(st, INF) + 1e-9:
            continue
        expanded += 1
        ly, cx, cy = st
        if (cx, cy) == gc and (ly == start_layer or len(layers) > 1):
            if (cx, cy) == gc:
                goal_state = st
                break
        g = grid[ly]
        for dx, dy, c in dirs:
            nx_, ny_ = cx + dx, cy + dy
            if nx_ < 0 or ny_ < 0 or nx_ >= nx or ny_ >= ny:
                continue
            if g[ny_][nx_]:
                continue
            ns = (ly, nx_, ny_)
            nd = d + c
            if nd < dist.get(ns, INF):
                dist[ns] = nd; prev[ns] = st
                h = math.hypot(gc[0] - nx_, gc[1] - ny_) * 1.0
                heapq.heappush(pq, (nd + h, nd, ns))
        if len(layers) > 1 and via_ok[ly][cy][cx] == 0:
            for ly2 in layers:
                if ly2 == ly or via_ok[ly2][cy][cx]:
                    continue
                ns = (ly2, cx, cy)
                nd = d + via_cost
                if nd < dist.get(ns, INF):
                    dist[ns] = nd; prev[ns] = st
                    heapq.heappush(pq, (nd + math.hypot(gc[0] - cx, gc[1] - cy), nd, ns))
    if goal_state is None:
        raise SystemExit("no route found (net=%s, expanded=%d)" % (net, expanded))
    # 回溯
    chain = []
    cur = goal_state
    while cur is not None:
        chain.append(cur)
        cur = prev.get(cur)
    chain.reverse()
    # 分段（同层连续点 -> 折线；换层 -> 过孔）
    segs = []  # list of {'layer':ly,'pts':[(x,y)...]}
    vias = []
    cur_ly = chain[0][0]; cur_pts = []
    for (ly, cx, cy) in chain:
        pt = (round(ox + cx * step, 2), round(oy + cy * step, 2))
        if ly != cur_ly:
            if cur_pts:
                segs.append({"layer": cur_ly, "pts": cur_pts})
            vias.append(pt)
            cur_ly = ly; cur_pts = []
        cur_pts.append(pt)
    if cur_pts:
        segs.append({"layer": cur_ly, "pts": cur_pts})
    out_segs = []
    total_len = 0.0
    for s in segs:
        pts = simplify(s["pts"])
        pts = chamfer(pts, max(step * 1.5, 5.0))
        # 端点对齐原始起终点
        if s is segs[0]:
            pts[0] = (start[0], start[1])
        if s is segs[-1]:
            pts[-1] = (goal[0], goal[1])
        pts = simplify(pts)
        for i in range(len(pts) - 1):
            total_len += math.hypot(pts[i + 1][0] - pts[i][0], pts[i + 1][1] - pts[i][1])
        out_segs.append({"layer": s["layer"], "pts": [[round(x, 2), round(y, 2)] for x, y in pts]})
    return {"net": net, "width": width, "clearance": clearance, "length": round(total_len, 1),
            "segments": out_segs, "vias": [[round(v[0], 2), round(v[1], 2)] for v in vias],
            "expanded": expanded}


def make_js(res, via_hole, via_d):
    lines = ["const info=await eda.dmt_Project.getCurrentProjectInfo();",
             "const b=info.data.find(x=>x.pcb&&x.pcb.uuid);",
             "const t=await eda.dmt_EditorControl.openDocument(b.pcb.uuid);",
             "await eda.dmt_EditorControl.waitForDocumentReady(t);",
             "await eda.dmt_EditorControl.activateDocument(t);",
             "const out={lines:0,vias:0,fail:[]};"]
    for s in res["segments"]:
        pts = s["pts"]
        for i in range(len(pts) - 1):
            x1, y1 = pts[i]; x2, y2 = pts[i + 1]
            if abs(x1 - x2) < 1e-6 and abs(y1 - y2) < 1e-6:
                continue
            lines.append("try{ await eda.pcb_PrimitiveLine.create(%s,%d,%s,%s,%s,%s,%s,false); out.lines++; }catch(e){ out.fail.push(String(e)); }" % (
                json.dumps(res["net"]), s["layer"], x1, y1, x2, y2, res["width"]))
    for vx, vy in res["vias"]:
        lines.append("try{ await eda.pcb_PrimitiveVia.create(%s,%s,%s,%s,%s); out.vias++; }catch(e){ out.fail.push(String(e)); }" % (
            json.dumps(res["net"]), vx, vy, via_hole, via_d))
    lines += ["try{ await eda.pcb_PrimitivePour.rebuildAllCopperRegions(); }catch(e){}",
              "await new Promise(r=>setTimeout(r,1200));",
              "try{ await eda.pcb_Document.save(); }catch(e){ out.fail.push('save '+e); }",
              "return out;"]
    return "\n".join(lines) + "\n"


def main():
    ap = argparse.ArgumentParser(description="A* routing planner -> lceda-pro JS apply script")
    ap.add_argument("--snap", default="logs/board_snap.json")
    ap.add_argument("--net", required=True)
    ap.add_argument("--from", dest="start", required=True, help="x,y 或 位号.焊盘号")
    ap.add_argument("--to", dest="goal", required=True)
    ap.add_argument("--layer", type=int, default=1)
    ap.add_argument("--layers", default="", help='允许层，如 "1,2,15,16"；留空=只用 --layer')
    ap.add_argument("--width", type=float, default=10)
    ap.add_argument("--clearance", type=float, default=8)
    ap.add_argument("--step", type=float, default=5)
    ap.add_argument("--via-cost", type=float, default=30)
    ap.add_argument("--via-hole", type=float, default=6)
    ap.add_argument("--via-d", type=float, default=12)
    ap.add_argument("--max-nodes", type=int, default=600000)
    ap.add_argument("--margin", type=float, default=15)
    ap.add_argument("--out", default="logs/route_apply.js")
    ap.add_argument("--json", default="")
    a = ap.parse_args()
    snap = load_snap(a.snap)
    sx, sy, sl = resolve_point(snap, a.start)
    gx, gy, gl = resolve_point(snap, a.goal)
    layer = a.layer or sl or 1
    layers = [int(x) for x in a.layers.split(",") if x.strip()] if a.layers else [layer]
    if layer not in layers:
        layers.insert(0, layer)
    res = plan(snap, a.net, (sx, sy), (gx, gy), layer, layers, a.width, a.clearance, a.step, a.via_cost, a.via_d, a.max_nodes, a.margin)
    js = make_js(res, a.via_hole, a.via_d)
    os.makedirs(os.path.dirname(os.path.abspath(a.out)), exist_ok=True)
    open(a.out, "w", encoding="utf-8").write(js)
    if a.json:
        open(a.json, "w", encoding="utf-8").write(json.dumps(res, ensure_ascii=False, indent=1))
    print(json.dumps({"out": a.out, "length": res["length"], "segments": len(res["segments"]), "vias": len(res["vias"]), "expanded": res["expanded"]}, ensure_ascii=False))


if __name__ == "__main__":
    main()
