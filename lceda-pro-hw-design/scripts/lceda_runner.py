#!/usr/bin/env python3
"""lceda_runner.py - helper CLI for EasyEDA Pro (嘉立创EDA专业版) lceda-pro sessions.

Usage (run inside the project/eda_cli working directory):
  python lceda_runner.py open <project.eprj3>
  python lceda_runner.py restart
  python lceda_runner.py invoke <script.js> [--timeout 300000]
  python lceda_runner.py snap [--out logs/board_snap.json]
  python lceda_runner.py drc [--out logs/drc.json]
  python lceda_runner.py render [--out logs/board.png]
  python lceda_runner.py check [--snap logs/board_snap.json]
  python lceda_runner.py export [out_dir]
  python lceda_runner.py find <net_or_designator>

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


def cmd_snap(a):
    out = os.path.abspath(a.out).replace("\\", "/")
    os.makedirs(os.path.dirname(out), exist_ok=True)
    val = invoke_text(template("snap.js", {"'__OUT__'": jstr(out)}), timeout=180)
    print(json.dumps({"snap": out, "result": val}, ensure_ascii=False))


def cmd_drc(a):
    out = os.path.abspath(a.out).replace("\\", "/")
    os.makedirs(os.path.dirname(out), exist_ok=True)
    val = invoke_text(template("drc.js", {"'__OUT__'": jstr(out)}), timeout=300)
    print(json.dumps({"drc": out, "count": val.get("count"), "sample": val.get("sample", [])[:8]}, ensure_ascii=False))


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
    if getattr(a, "refresh", False) or not os.path.exists(a.snap):
        cmd_snap(argparse.Namespace(out=a.snap))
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


def cmd_check(a):
    if getattr(a, "refresh", False) or not os.path.exists(a.snap):
        cmd_snap(argparse.Namespace(out=a.snap))
    snap = json.load(open(a.snap, encoding="utf-8"))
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
    a = ap.parse_args()
    a.fn(a)


if __name__ == "__main__":
    main()
