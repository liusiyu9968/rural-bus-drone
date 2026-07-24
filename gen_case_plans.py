#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
gen_case_plans.py —— 为沭阳花木真实案例 GIS 图提取【三个代表解】的完整计划 + 坐标。
跑 solve_core plan3 模式(经济端 min-f1 / 拐点 balanced / 时效端 min-f2),
把每列的村序列、起降站、备用车村、公交线几何全部解析成 WGS84 坐标,
汇总成一个 case_plans_gis.json 供 plot_case_gis.py 出三子图 GIS。
输出 UTF-8。
"""
import json, os
import solve_core

HERE = os.path.dirname(os.path.abspath(__file__))
D = os.path.join(HERE, "data_case")

def L(n): return json.load(open(os.path.join(D, "case_%s.json" % n), encoding="utf-8"))

CUS  = L("customers")
BUS  = L("bus_network")
BACK = L("backup_routes")

# ---- 坐标索引(WGS84) ----
COORD = {}
STATION = {}
for s in CUS["stations"]:
    COORD[s["id"]] = (s["lon"], s["lat"])
    STATION[s["id"]] = s
CUSTOMER = {}
for c in CUS["customers"]:
    COORD[c["id"]] = (c["lon"], c["lat"])
    CUSTOMER[c["id"]] = c

# ---- 备用车路线 村->route ----
V2BACK = {}
for g in BACK["routes"]:
    for v in g["villages"]:
        V2BACK[v] = g["route_id"]

# ---- 公交线几何(站序 -> 坐标折线) ----
bus_lines = []
for rid, r in BUS["routes"].items():
    sts = r["stations_fwd"]
    pts = [[COORD[s][0], COORD[s][1]] for s in sts if s in COORD]
    bus_lines.append({"route_id": rid, "name": r.get("name", rid),
                      "stations": sts, "polyline": pts})

# ---- balanced 取前沿 knee 点(到端点弦的最大距离),保证与经济端/时效端机队规模不同 ----
def knee_eps():
    vr = L("v4_result")
    front = sorted([(p[0], p[1]) for p in vr["pareto"]])
    if len(front) < 3: return None
    (x0, y0), (x1, y1) = front[0], front[-1]
    dx, dy = x1 - x0, y1 - y0
    L2 = (dx * dx + dy * dy) ** 0.5 or 1.0
    best = None; best_d = -1
    for x, y in front[1:-1]:
        d = abs(dy * x - dx * y + x1 * y0 - y1 * x0) / L2  # 点到弦距离
        if d > best_d: best_d = d; best = (x, y)
    return best[1] if best else None   # 返回 knee 的 f2 作 ε

BEPS = knee_eps()
print("balanced knee ε(f2) = %s" % (round(BEPS, 3) if BEPS else "中点回退"))

# ---- 跑 plan3 ----
print("求解三个代表解(plan3: 经济端/拐点/时效端)...")
res = solve_core.run("data_case", {"plan3": True, "balanced_eps": BEPS}, verbose=False, tl=120)
if not res.get("feasible"):
    raise SystemExit("plan3 求解失败")

PLAN_LABELS = {
    "economy": {"tag": "economy",  "title_en": "Economy plan (min $f_1$)"},
    "balanced":{"tag": "balanced", "title_en": "Balanced plan"},
    "service": {"tag": "service",  "title_en": "Service plan (min $f_2$)"},
}

def parse_plan(pkey, pd):
    """把一个代表解拆成: 无人机列(起降站+村序列坐标) + 备用村 + 覆盖统计。"""
    cols = []
    drone_vills = set()
    for cd in pd.get("cols_detail", []):
        seq = cd.get("seq", [])
        drone_vills.update(seq)
        cols.append({
            "k": cd["k"], "sL": cd["sL"], "sR": cd["sR"],
            "seq": seq,
            "path": [[COORD[cd["sL"]][0], COORD[cd["sL"]][1]]] +
                    [[COORD[v][0], COORD[v][1]] for v in seq] +
                    [[COORD[cd["sR"]][0], COORD[cd["sR"]][1]]],
            "D": cd.get("D"), "nseq": cd.get("nseq"),
        })
    # 备用车村 = 所有客户 - 无人机服务村
    all_v = [c["id"] for c in CUS["customers"]]
    backup_vills = [v for v in all_v if v not in drone_vills]
    return {
        "key": pkey, **PLAN_LABELS[pkey],
        "f1": pd["f1"], "f2": pd["f2"], "nk": pd["nk"],
        "n_cols": len(cols), "n_drone_vill": len(drone_vills),
        "n_backup_vill": len(backup_vills),
        "cols": cols,
        "drone_vills": sorted(drone_vills),
        "backup_vills": backup_vills,
    }

plans = []
for pkey in ["economy", "balanced", "service"]:
    pd = res[pkey]
    plans.append(parse_plan(pkey, pd))
    p = plans[-1]
    print("  %-9s f1=%.1f f2=%.3f 机队%s 列%d 无人机村%d 备用村%d" % (
        pkey, p["f1"], p["f2"], p["nk"], p["n_cols"], p["n_drone_vill"], p["n_backup_vill"]))

out = {
    "instance": "case_shuyang",
    "coord_system": "WGS84",
    "stations": [{"id": s["id"], "name": s["name"], "lon": s["lon"], "lat": s["lat"],
                  "is_hub": s.get("is_hub", False), "confidence": s.get("confidence")}
                 for s in CUS["stations"]],
    "customers": [{"id": c["id"], "name": c["name"], "lon": c["lon"], "lat": c["lat"],
                   "is_agri_hub": c.get("is_agri_hub", False)}
                  for c in CUS["customers"]],
    "bus_lines": bus_lines,
    "backup_routes": [{"route_id": g["route_id"], "villages": g["villages"]} for g in BACK["routes"]],
    "plans": plans,
}
dst = os.path.join(D, "case_plans_gis.json")
json.dump(out, open(dst, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
print("\n已存 data_case/case_plans_gis.json")
