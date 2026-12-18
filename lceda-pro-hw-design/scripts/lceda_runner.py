#!/usr/bin/env python3
"""lceda_runner.py - helper CLI for EasyEDA Pro (嘉立创EDA专业版) lceda-pro sessions.

Usage (run inside the project/eda_cli working directory):
  python lceda_runner.py open <project.eprj3>
  python lceda_runner.py restart
  python lceda_runner.py invoke <script.js> [--timeout 300000]
  python lceda_runner.py snap [--out logs/board_snap.json]
  python lceda_runner.py drc [--out logs/drc.json]
  python lceda_runner.py render [--out logs/board.png]
  python lceda_runner.py check [--snap logs/board_snap.json] [--refresh]
  python lceda_runner.py export [out_dir]
  python lceda_runner.py find <net_or_designator> [--refresh]
  python lceda_runner.py sync                 # schematic -> PCB importChanges + rebuild pours + save
  python lceda_runner.py bom-edit --set "D11:Add into BOM=yes" --set "L3:Manufacturer Part=FACM7060F-701T" [--sync]
  python lceda_runner.py bom-edit --json logs/bom_edits.json [--sync]
  python lceda_runner.py part C20624725 [C33484 ...] [--compare-des Q1] [--out logs/part_query.json]
  python lceda_runner.py verify [--sync]      # sync (optional) -> restart -> snap -> DRC -> silk check

State is stored in ./.lceda_state.json (eprj3 path + session id).
"""
import argparse
import json
import math
import os
import re
import subprocess
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
JS_DIR = os.path.join(HERE, "js")
STATE_FILE = os.environ.get("LCEDA_STATE", ".lceda_state.json")


def run_cmd(args, timeout=300):
    try:
        p = subprocess.run(args, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout)
        return p.returncode, (p.stdout or "") + (p.stderr or "")
    except FileNotFoundError:
        return 127, "lceda-pro not found in PATH"
    except subprocess.TimeoutExpired:
        return 124, "timeout"


def parse_last_json(text):
    for line in reversed([l.strip() for l in text.splitlines() if l.strip()]):
        if line.startswith("{") and line.endswith("}"):
            try:
                return json.loads(line)
            except Exception:
                pass
    m = re.search(r'\{.*"ok".*\}', text, re.S)
    if m:
        try:
            return json.loads(m.group(0))
        except Exception:
            pass
    return None


def load_state():
    if not os.path.exists(STATE_FILE):
        raise SystemExit("No session state (%s). Run: python %s open <project.eprj3>" % (STATE_FILE, os.path.basename(__file__)))
    return json.load(open(STATE_FILE, encoding="utf-8"))


def save_state(st):
    json.dump(st, open(STATE_FILE, "w", encoding="utf-8"), ensure_ascii=False, indent=1)


def open_project(path, quiet=False):
    path = os.path.abspath(path).replace("\\", "/")
    run_cmd(["lceda-pro", "stop"], timeout=60)
    rc, out = run_cmd(["lceda-pro", "open", "--path", path], timeout=180)
    d = parse_last_json(out)
    if not d or not d.get("ok"):
        raise SystemExit("open failed: " + out[-800:])
    sid = d["value"]["sessionId"]
    save_state({"eprj3": path, "session": sid})
    if not quiet:
        print(json.dumps({"opened": path, "session": sid}, ensure_ascii=False))
    return sid


def invoke_text(js_text, timeout=300, keep=False):
    st = load_state()
    fd, tmp = tempfile.mkstemp(suffix=".js", dir=os.getcwd(), text=True)
    os.close(fd)
    try:
        open(tmp, "w", encoding="utf-8").write(js_text)
        rc, out = run_cmd(["lceda-pro", "invoke", "--session", st["session"], "--code-file", os.path.basename(tmp), "--timeout", str(int(timeout * 1000))], timeout=timeout + 30)
    finally:
        if not keep:
            try:
                os.remove(tmp)
            except OSError:
                pass
    d = parse_last_json(out)
    if d is None:
        raise SystemExit("invoke failed (rc=%s): %s" % (rc, out[-800:]))
    if not d.get("ok"):
        raise SystemExit("EDA error: " + json.dumps(d.get("error", d), ensure_ascii=False)[:800])
    return d.get("value")


def template(name, repl):
    txt = open(os.path.join(JS_DIR, name), encoding="utf-8").read()
    for k, v in repl.items():
        txt = txt.replace(k, v)
    return txt


def jstr(path):
    return json.dumps(os.path.abspath(path).replace("\\", "/"))


# ---------------- cache freshness ----------------

def _project_mtime():
    """Newest mtime of the project file / pcb / sch directories, or 0 if unknown."""
    try:
        st = load_state()
    except SystemExit:
        return 0.0
    eprj = st.get("eprj3")
    if not eprj:
        return 0.0
    root = os.path.dirname(eprj)
    newest = 0.0
    candidates = [eprj]
    for sub in ("pcb", "sch"):
        d = os.path.join(root, sub)
        if os.path.isdir(d):
            for dirpath, _dirs, files in os.walk(d):
                for fn in files:
                    candidates.append(os.path.join(dirpath, fn))
    for p in candidates:
        try:
            newest = max(newest, os.path.getmtime(p))
        except OSError:
            pass
    return newest


def snap_stale(snap_path):
    """Return (stale, delta_seconds). stale=True if snapshot is older than project files."""
    if not os.path.exists(snap_path):
        return True, None
    pm = _project_mtime()
    if not pm:
        return False, None
    try:
        sm = os.path.getmtime(snap_path)
    except OSError:
        return True, None
    delta = pm - sm
    return (delta > 1.0), round(delta, 1)


def ensure_snap(snap_path, refresh=False, auto=True):
    """Make sure snapshot exists and is not older than project files; auto snap if needed."""
    stale, delta = snap_stale(snap_path)
    if not os.path.exists(snap_path):
        cmd_snap(argparse.Namespace(out=snap_path))
        return
    if refresh or (stale and auto):
        if stale and os.path.exists(snap_path):
            print("[cache] snapshot stale by %ss -> refreshing" % delta, file=sys.stderr)
        cmd_snap(argparse.Namespace(out=snap_path))
    elif stale:
        print("[cache] WARNING: snapshot may be stale by %ss; run snap" % delta, file=sys.stderr)


def cmd_open(a):
    open_project(a.eprj3)


def cmd_restart(a):
    st = load_state()
    open_project(st["eprj3"])


def cmd_invoke(a):
    if not os.path.exists(a.js):
        raise SystemExit("js file not found: " + a.js)
    val = invoke_text(open(a.js, encoding="utf-8").read(), timeout=a.timeout)
    print(json.dumps(val, ensure_ascii=False)[:6000])


def snap_run(out):
    out = os.path.abspath(out).replace("\\", "/")
    os.makedirs(os.path.dirname(out), exist_ok=True)
    return invoke_text(template("snap.js", {"'__OUT__'": jstr(out)}), timeout=180)


def cmd_snap(a):
    out = os.path.abspath(a.out).replace("\\", "/")
    val = snap_run(out)
    print(json.dumps({"snap": out, "result": val}, ensure_ascii=False))


def drc_run(out):
    out = os.path.abspath(out).replace("\\", "/")
    os.makedirs(os.path.dirname(out), exist_ok=True)
    val = invoke_text(template("drc.js", {"'__OUT__'": jstr(out)}), timeout=300)
    return {"out": out, "count": val.get("count"), "sample": val.get("sample", [])[:8]}


def cmd_drc(a):
    r = drc_run(a.out)
    print(json.dumps({"drc": r["out"], "count": r["count"], "sample": r["sample"]}, ensure_ascii=False))


def cmd_sync(a):
    val = invoke_text(template("sync.js", {}), timeout=180)
    print(json.dumps({"sync": val}, ensure_ascii=False))


def parse_bom_updates(a):
    updates = {}
    jf = getattr(a, "json_file", None)
    if jf:
        d = json.load(open(jf, encoding="utf-8"))
        if not isinstance(d, dict):
            raise SystemExit("--json must be {DES: {attr: value}}")
        for des, kv in d.items():
            if not isinstance(kv, dict):
                raise SystemExit("--json must be {DES: {attr: value}} (bad entry %r)" % des)
            updates.setdefault(str(des), {}).update({str(k): str(v) for k, v in kv.items()})
    for item in getattr(a, "sets", []) or []:
        if ":" not in item:
            raise SystemExit("--set format: DES:KEY=VALUE (got %r)" % item)
        des, rest = item.split(":", 1)
        if "=" not in rest:
            raise SystemExit("--set format: DES:KEY=VALUE (got %r)" % item)
        key, val = rest.split("=", 1)
        updates.setdefault(des.strip(), {})[key.strip()] = val.strip()
    return updates


def cmd_bom_edit(a):
    updates = parse_bom_updates(a)
    if not updates:
        raise SystemExit("no updates; use --set DES:KEY=VALUE or --json file")
    val = invoke_text(template("bom_edit.js", {"__UPDATES__": json.dumps(updates, ensure_ascii=False)}), timeout=a.timeout)
    print(json.dumps({"bom_edit": val}, ensure_ascii=False))
    if getattr(a, "sync", False):
        cmd_sync(argparse.Namespace())


def compare_part_with_board(snap, des, part):
    comp = next((c for c in snap.get("comps", []) if c.get("des") == des), None)
    if not comp:
        return {"error": "designator not in snapshot: %s" % des}
    cur = {}
    rot = comp.get("rot") or 0
    th = math.radians(-rot)
    cs, sn = math.cos(th), math.sin(th)
    for p in snap.get("pads", []):
        if p.get("comp") != comp["id"]:
            continue
        try:
            w, h = p["pad"][1], p["pad"][2]
        except Exception:
            continue
        dx, dy = p["x"] - comp["x"], p["y"] - comp["y"]
        rx = dx * cs - dy * sn
        ry = dx * sn + dy * cs
        cur[str(p["n"])] = {"x": rx, "y": ry, "w": w, "h": h}
    cand = {str(p["n"]): p for p in part.get("pads", [])}
    common = sorted(set(cur) & set(cand))
    missing_in_board = sorted(set(cand) - set(cur))
    missing_in_candidate = sorted(set(cur) - set(cand))
    all_overlap = bool(common) and not missing_in_board and not missing_in_candidate
    max_delta = 0.0
    details = []
    bottom = comp.get("layer") == 2
    for n in common:
        c, q = cur[n], cand[n]
        qx = q.get("x") or 0
        qy = q.get("y") or 0
        if bottom:
            qy = -qy
        dx = abs(qx - c["x"])
        dy = abs(qy - c["y"])
        max_delta = max(max_delta, dx, dy)
        qw, qh = q.get("w") or 0, q.get("h") or 0
        if abs(((q.get("angle") or 0) % 180) - 90) < 10:
            qw, qh = qh, qw
        overlap_x = dx < (c["w"] + qw) / 2.0
        overlap_y = dy < (c["h"] + qh) / 2.0
        if not (overlap_x and overlap_y):
            all_overlap = False
        details.append({
            "n": n, "dx": round(dx, 1), "dy": round(dy, 1),
            "cur_wh": [round(c["w"], 1), round(c["h"], 1)],
            "cand_wh": [round(qw, 1), round(qh, 1)],
            "overlap": bool(overlap_x and overlap_y),
        })
    return {
        "des": des,
        "cur_fp": comp.get("fpName"),
        "cand_fp": part.get("footprintName"),
        "pad_numbers_match": not missing_in_board and not missing_in_candidate,
        "all_pads_overlap": bool(all_overlap),
        "max_center_delta_mil": round(max_delta, 1),
        "missing_in_board": missing_in_board,
        "missing_in_candidate": missing_in_candidate,
        "pads": details,
        "note": "all_pads_overlap=true 只说明焊盘可覆盖；还需确认引脚定义/绕组/极性/3D 与周边限高",
    }


def cmd_part(a):
    codes = [c.strip() for c in a.codes if c.strip()]
    if not codes:
        raise SystemExit("no LCSC code given")
    res = invoke_text(template("part_query.js", {"__CODES__": json.dumps(codes)}), timeout=180)
    if getattr(a, "compare_des", None):
        try:
            snap = json.load(open(a.snap, encoding="utf-8"))
        except Exception as e:
            res["compare_error"] = str(e)
            snap = None
        if snap:
            for rec in res.get("parts", []):
                rec["compare"] = compare_part_with_board(snap, a.compare_des, rec)
    if getattr(a, "out", None):
        out = os.path.abspath(a.out)
        os.makedirs(os.path.dirname(out), exist_ok=True)
        json.dump(res, open(out, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
        print(json.dumps({
            "out": out,
            "parts": [{"code": p.get("code"), "name": p.get("name"), "pads": len(p.get("pads", [])), "compare": p.get("compare")} for p in res.get("parts", [])],
            "errs": res.get("errs"),
        }, ensure_ascii=False))
    else:
        print(json.dumps(res, ensure_ascii=False, separators=(",", ":"))[:6000])


def cmd_verify(a):
    if getattr(a, "sync", False):
        val = invoke_text(template("sync.js", {}), timeout=180)
        print(json.dumps({"sync": val}, ensure_ascii=False))
    st = load_state()
    open_project(st["eprj3"], quiet=True)
    ok = False
    t0 = time.time()
    while time.time() - t0 < 90:
        try:
            probe = invoke_text("return {ready:true};", timeout=10)
            if probe and probe.get("ready"):
                ok = True
                break
        except SystemExit:
            pass
        time.sleep(1.0)
    if not ok:
        raise SystemExit("EDA not ready after restart (90s)")
    snap_path = os.path.abspath(a.snap).replace("\\", "/")
    snap_run(snap_path)
    dr = drc_run(a.drc_out)
    chk = check_result(snap_path)
    print(json.dumps({
        "drc": {"out": dr["out"], "count": dr["count"], "sample": dr["sample"]},
        "silk": {"overlaps": chk["silk_overlaps"], "over_pad": chk["silk_over_other_pad"], "tight_lt2": len(chk["silk_tight_lt2mil"])},
        "stats": chk["stats"],
    }, ensure_ascii=False, indent=1))


def cmd_render(a):
    out = os.path.abspath(a.out)
    os.makedirs(os.path.dirname(out), exist_ok=True)
    if os.path.exists(out):
        try:
            os.remove(out)
        except OSError:
            pass
    val = invoke_text(template("render.js", {"'__OUT__'": jstr(out)}), timeout=120)
    print(json.dumps({"render": out, "exists": os.path.exists(out), "result": val}, ensure_ascii=False))


def cmd_export(a):
    st = load_state()
    outdir = os.path.abspath(a.out_dir or ".").replace("\\", "/")
    os.makedirs(outdir, exist_ok=True)
    name = os.path.splitext(os.path.basename(st["eprj3"]))[0]
    val = invoke_text(template("export.js", {"__DIR__": outdir, "__NAME__": name}), timeout=180)
    print(json.dumps({"export_dir": outdir, "result": val}, ensure_ascii=False))


def cmd_find(a):
    ensure_snap(a.snap, refresh=getattr(a, "refresh", False))
    snap = json.load(open(a.snap, encoding="utf-8"))
    q = a.query
    comps = [c for c in snap["comps"] if c["des"] == q or c["des"] == q.upper()]
    if comps:
        c = comps[0]
        pads = [p for p in snap["pads"] if p["comp"] == c["id"]]
        print(json.dumps({"comp": c, "pads": [{"n": p["n"], "net": p["net"], "x": p["x"], "y": p["y"], "lay": p["lay"]} for p in pads]}, ensure_ascii=False, indent=1))
        return
    nets = [q] if any(x["net"] == q for x in snap["lines"] + snap["vias"] + snap["pads"] + snap["pours"]) else []
    if not nets:
        print(json.dumps({"error": "not found", "query": q}, ensure_ascii=False))
        return
    net = q
    res = {
        "net": net,
        "pads": [{"des": p["des"], "n": p["n"], "x": p["x"], "y": p["y"], "lay": p["lay"]} for p in snap["pads"] if p["net"] == net],
        "lines": len([l for l in snap["lines"] if l["net"] == net]),
        "vias": len([v for v in snap["vias"] if v["net"] == net]),
        "pours": [{"id": p["id"], "layer": p["layer"], "name": p["name"]} for p in snap["pours"] if p["net"] == net],
    }
    print(json.dumps(res, ensure_ascii=False, indent=1))


# ---------------- local silk / pad checks ----------------

def parse_path(path):
    polys, circles, rects = [], [], []
    if not isinstance(path, list) or not path:
        return polys, circles, rects
    if path[0] == "CIRCLE":
        return polys, [(path[1], path[2], path[3])], rects
    if path[0] == "R":
        rects.append((path[1], path[2], path[3], path[4], path[5] if len(path) > 5 else 0))
        return polys, circles, rects
    pts, i, n = [], 0, len(path)
    while i < n:
        t = path[i]
        if isinstance(t, (int, float)):
            if i + 1 < n and isinstance(path[i + 1], (int, float)):
                pts.append((t, path[i + 1]))
                i += 2
            else:
                i += 1
        elif t == "L":
            i += 1
        elif t == "ARC":
            if i + 3 < n and all(isinstance(path[i + k], (int, float)) for k in (1, 2, 3)):
                pts.append((path[i + 2], path[i + 3]))
                i += 4
            else:
                i += 1
        else:
            i += 1
    if pts:
        polys.append(pts)
    return polys, circles, rects


def transform(lx, ly, c):
    th = math.radians(c.get("rot") or 0)
    cs, sn = math.cos(th), math.sin(th)
    return c["x"] + lx * cs - ly * sn, c["y"] + lx * sn + ly * cs


def silk_geom(c, fps):
    f = fps.get(c.get("fpUuid"))
    if not f:
        return [], []
    target = 3 if c.get("layer") == 1 else 4
    polys, circles = [], []
    for item in f.get("polylines", []) + f.get("fills", []):
        if item.get("layer") != target:
            continue
        pl, ci, re = parse_path(item.get("path"))
        for p in pl:
            polys.append((item.get("w", 6), [transform(lx, ly, c) for lx, ly in p]))
        for cx, cy, r in ci:
            x, y = transform(cx, cy, c)
            circles.append((x, y, r, item.get("w", 6)))
        for rx, ry, rw, rh, rr in re:
            corners = [(rx, ry), (rx + rw, ry), (rx + rw, ry + rh), (rx, ry + rh)]
            polys.append((item.get("w", 6), [transform(lx, ly, c) for lx, ly in corners + [corners[0]]]))
    return polys, circles


def pt_seg(p, q1, q2):
    px, py = p
    x1, y1 = q1
    x2, y2 = q2
    dx, dy = x2 - x1, y2 - y1
    L = dx * dx + dy * dy
    t = max(0, min(1, ((px - x1) * dx + (py - y1) * dy) / L)) if L > 0 else 0
    return math.hypot(x1 + t * dx - px, y1 + t * dy - py)


def seg_seg(a, b, c, d):
    return min(pt_seg(a, c, d), pt_seg(b, c, d), pt_seg(c, a, b), pt_seg(d, a, b))


def segs_of(polys, circles):
    out = []
    for w, p in polys:
        for i in range(len(p) - 1):
            if p[i] != p[i + 1]:
                out.append((p[i], p[i + 1], w))
    for x, y, r, w in circles:
        n = 16
        pts = [(x + (r + w / 2) * math.cos(2 * math.pi * k / n), y + (r + w / 2) * math.sin(2 * math.pi * k / n)) for k in range(n)]
        for i in range(n):
            out.append((pts[i], pts[(i + 1) % n], 0))
    return out


def geom_bbox(polys, circles, pad=0):
    xs, ys = [], []
    for w, p in polys:
        hw = w / 2 + pad
        for x, y in p:
            xs += [x - hw, x + hw]
            ys += [y - hw, y + hw]
    for x, y, r, w in circles:
        rr = r + w / 2 + pad
        xs += [x - rr, x + rr]
        ys += [y - rr, y + rr]
    if not xs:
        return None
    return (min(xs), min(ys), max(xs), max(ys))


def check_result(snap_path):
    snap = json.load(open(snap_path, encoding="utf-8"))
    comps, fps = snap["comps"], snap["fpSilk"]
    geoms = {}
    for c in comps:
        polys, circles = silk_geom(c, fps)
        bb = geom_bbox(polys, circles)
        geoms[c["id"]] = {"c": c, "segs": segs_of(polys, circles), "polys": polys, "bb": bb}
    overlaps, tight = [], []
    for i in range(len(comps)):
        A = geoms[comps[i]["id"]]
        if not A["bb"]:
            continue
        for j in range(i + 1, len(comps)):
            B = geoms[comps[j]["id"]]
            if not B["bb"]:
                continue
            ba, bb = A["bb"], B["bb"]
            if ba[2] + 2 <= bb[0] or bb[2] + 2 <= ba[0] or ba[3] + 2 <= bb[1] or bb[3] + 2 <= ba[1]:
                continue
            best = 1e9
            for s1 in A["segs"]:
                for s2 in B["segs"]:
                    d = seg_seg(s1[0], s1[1], s2[0], s2[1]) - (s1[2] + s2[2]) / 2
                    if d < best:
                        best = d
            if best < 0:
                overlaps.append((round(best, 2), comps[i]["des"], comps[j]["des"]))
            elif best < 2.0:
                tight.append((round(best, 2), comps[i]["des"], comps[j]["des"]))
    # silk over other component pads (bbox-level)
    pad_rects = {}
    for p in snap["pads"]:
        if p.get("lay") not in (1, 2) or not p.get("des"):
            continue
        try:
            w, h = p["pad"][1], p["pad"][2]
        except Exception:
            continue
        pad_rects.setdefault((p["des"], p["lay"]), []).append((p["x"] - w / 2, p["y"] - h / 2, p["x"] + w / 2, p["y"] + h / 2))
    hits = {}
    for c in comps:
        lay = 1 if c.get("layer") == 1 else 2
        segs = geoms[c["id"]]["segs"]
        if not segs:
            continue
        for (des, play), rects in pad_rects.items():
            if des == c["des"] or play != lay:
                continue
            for (x1, y1, x2, y2) in rects:
                if any(not (max(s[0][0], s[1][0]) < x1 or min(s[0][0], s[1][0]) > x2 or max(s[0][1], s[1][1]) < y1 or min(s[0][1], s[1][1]) > y2) for s in segs):
                    hits[(c["des"], des)] = hits.get((c["des"], des), 0) + 1
    res = {
        "stats": {"comps": len(comps), "pads": len(snap["pads"]), "lines": len(snap["lines"]), "vias": len(snap["vias"]), "pours": len(snap["pours"]), "fpSilk": len(fps)},
        "silk_overlaps": sorted(overlaps),
        "silk_tight_lt2mil": sorted(tight)[:20],
        "silk_over_other_pad": sorted([list(k) + [v] for k, v in hits.items()]),
    }
    return res


def cmd_check(a):
    ensure_snap(a.snap, refresh=getattr(a, "refresh", False))
    res = check_result(a.snap)
    print(json.dumps(res, ensure_ascii=False, indent=1))


def main():
    ap = argparse.ArgumentParser(description="EasyEDA Pro lceda-pro helper")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("open"); p.add_argument("eprj3"); p.set_defaults(fn=cmd_open)
    p = sub.add_parser("restart"); p.set_defaults(fn=cmd_restart)
    p = sub.add_parser("invoke"); p.add_argument("js"); p.add_argument("--timeout", type=int, default=300); p.set_defaults(fn=cmd_invoke)
    p = sub.add_parser("snap"); p.add_argument("--out", default="logs/board_snap.json"); p.set_defaults(fn=cmd_snap)
    p = sub.add_parser("drc"); p.add_argument("--out", default="logs/drc.json"); p.set_defaults(fn=cmd_drc)
    p = sub.add_parser("render"); p.add_argument("--out", default="logs/board.png"); p.set_defaults(fn=cmd_render)
    p = sub.add_parser("check"); p.add_argument("--snap", default="logs/board_snap.json"); p.add_argument("--refresh", action="store_true"); p.set_defaults(fn=cmd_check)
    p = sub.add_parser("export"); p.add_argument("out_dir", nargs="?", default="."); p.set_defaults(fn=cmd_export)
    p = sub.add_parser("find"); p.add_argument("query"); p.add_argument("--snap", default="logs/board_snap.json"); p.add_argument("--refresh", action="store_true"); p.set_defaults(fn=cmd_find)
    p = sub.add_parser("sync"); p.set_defaults(fn=cmd_sync)
    p = sub.add_parser("bom-edit"); p.add_argument("--set", dest="sets", action="append", default=[], metavar="DES:KEY=VALUE"); p.add_argument("--json", dest="json_file", default=None); p.add_argument("--sync", action="store_true"); p.add_argument("--timeout", type=int, default=180); p.set_defaults(fn=cmd_bom_edit)
    p = sub.add_parser("part"); p.add_argument("codes", nargs="+"); p.add_argument("--compare-des", default=None); p.add_argument("--snap", default="logs/board_snap.json"); p.add_argument("--out", default=None); p.set_defaults(fn=cmd_part)
    p = sub.add_parser("verify"); p.add_argument("--sync", action="store_true"); p.add_argument("--snap", default="logs/board_snap.json"); p.add_argument("--drc-out", default="logs/drc.json"); p.set_defaults(fn=cmd_verify)
    a = ap.parse_args()
    a.fn(a)


if __name__ == "__main__":
    main()
