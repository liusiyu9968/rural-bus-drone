#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
T组 阈值敏感性分析 driver —— 目的: 论证本文四个关键参数取值的【合理性】。
每个参数扫描若干档,基准档标星,统一(逐参数)HV参考点,输出相对HV + 无人机服务村数 + 备用车村数。
在 Case(沭阳全量) 上跑。结果存 data_case/sensitivity_T_result.json(UTF-8)。

四参数与合理性叙事:
  P1 alpha(花木农产品无人机份额, 基准0.25): q_a 线性缩放; 峰值 q_a 超 K3(30kg)则花木源转备用车 → 0.25为可行性上界
  P2 Hbar (逐区段搭载位, 基准3):           K3占3位,H<3排斥高载机型 → 3为最小充分
  P3 K3载重(payload_max_kg, 基准30):        <30花木源装不下 → 30为拐点
  P4 备用车成本(cost_aux整体倍率, 基准1.0): 太低挤占无人机/太高仅剩不可达村 → 1.0均衡

alpha 缩放等价性: gen_case 中 qa=perturb(outb*agri_r*W_AGRI*SHARE_A),perturb(mu)=mu*clamp(gauss)对mu线性,
  改 SHARE_A 不改变 RNG 调用序列(random.seed固定),故 qa_new = qa_base*(alpha_new/0.25) 与重生成数学等价
  (仅二次round误差<=0.005kg,不影响任何binding决策)。
"""
import json, os, shutil, copy
import solve_core

HERE = os.path.dirname(os.path.abspath(__file__))
BASE = os.path.join(HERE, "data_case")
TMP  = os.path.join(HERE, "_sens_tmp")          # 临时数据目录(solve_core 按 dirname 相对 __file__ 解析)
TMP_REL = "_sens_tmp"

ALPHA_BASE = 0.25
NPTS = 9
TL   = 120

# ---------- 参数扫描定义 ----------
PARAMS = {
  "alpha": {
     "label": "Drone share of flower agri-output, alpha",
     "levels": [0.15, 0.20, 0.25, 0.30, 0.35, 0.40],
     "base": 0.25,
  },
  "Hbar": {
     "label": "Drone slots per segment, H-bar",
     "levels": [1, 2, 3, 4, 5],
     "base": 3,
  },
  "K3pay": {
     "label": "K3 payload capacity (kg)",
     "levels": [20, 25, 30, 35, 40],
     "base": 30,
  },
  "backup": {
     "label": "Backup-vehicle cost multiplier",
     "levels": [0.5, 0.75, 1.0, 1.25, 1.5],
     "base": 1.0,
  },
}

# ---------- 数据补丁 ----------
def reset_tmp():
    if os.path.exists(TMP): shutil.rmtree(TMP)
    shutil.copytree(BASE, TMP)

def _load(name):
    return json.load(open(os.path.join(TMP, "case_%s.json"%name), encoding="utf-8"))
def _dump(name, obj):
    json.dump(obj, open(os.path.join(TMP, "case_%s.json"%name), "w", encoding="utf-8"),
              ensure_ascii=False, indent=1)

def patch_alpha(a):
    dem = _load("demand")
    scale = a / ALPHA_BASE
    peak = 0.0
    for v in dem["villages"].values():
        v["q_a"] = round(v["q_a"] * scale, 2)
        v["chi_a"] = int(v["q_a"] > 0)
        peak = max(peak, v["q_a"])
    dem["metadata"]["conv"]["drone_share"]["a"] = a
    _dump("demand", dem)
    return {"peak_qa": round(peak, 2)}

def patch_Hbar(h):
    bus = _load("bus_network")
    for tr in bus["trips"]:
        for sg in tr["segments"]:
            sg["drone_slots"] = int(h)
    _dump("bus_network", bus)
    return {}

def patch_K3pay(p):
    fl = _load("drone_fleet")
    fl["types"]["K3"]["payload_max_kg"] = p
    # 高载端功率曲线右端点随载重上界平移,保持能耗模型自洽
    pc = fl["types"]["K3"]["power_curve"]
    pc[1][0] = p
    _dump("drone_fleet", fl)
    return {}

def patch_backup(mult):
    bk = _load("backup_routes")
    for g in bk["routes"]:
        g["cost_aux"] = round(g["cost_aux"] * mult, 1)
    _dump("backup_routes", bk)
    return {}

PATCHERS = {"alpha": patch_alpha, "Hbar": patch_Hbar, "K3pay": patch_K3pay, "backup": patch_backup}

# ---------- HV (2D 最小化, 与 ablation_M 同口径) ----------
def hv2d(front, rf1, rf2):
    pts = sorted([(p[0], p[1]) for p in front if p[0] <= rf1 and p[1] <= rf2])
    if not pts: return 0.0
    hv = 0.0; last_f1 = rf1
    for f1, f2 in sorted(pts, key=lambda z: z[1]):   # f2升序
        if f1 < last_f1:
            hv += (last_f1 - f1) * (rf2 - f2)
            last_f1 = f1
    return hv

# ---------- 无人机承运货量(kg): 对给定村集合汇总 q_d+q_u+q_a ----------
def drone_load(dem, vills):
    """无人机在该解实际承运的货量(kg): 下行+上行+农产品之和; 另返农产品分量"""
    V = dem["villages"]
    tot = agri = 0.0
    for v in vills:
        if v not in V: continue
        tot  += V[v]["q_d"] + V[v]["q_u"] + V[v]["q_a"]
        agri += V[v]["q_a"]
    return round(tot, 2), round(agri, 2)

# ---------- 主流程 ----------
def run_level(pname, lv):
    reset_tmp()
    extra = PATCHERS[pname](lv)
    r = solve_core.run(TMP_REL, {}, npts=NPTS, verbose=False, tl=TL)
    rec = {"level": lv, **extra}
    if not r.get("feasible"):
        rec.update(feasible=False, pareto=[], R_feasible=r.get("R_feasible", -1))
        return rec
    dem = _load("demand")   # 已打补丁(alpha 缩放后)的需求,用于算承运货量
    # 服务端(min-f2)与经济端(min-f1)各自的无人机承运货量
    load_srv, agri_srv = drone_load(dem, r.get("drone_vill_minf2", []))
    load_eco, agri_eco = drone_load(dem, r.get("drone_vill_minf1", []))
    rec.update(
        feasible=True,
        pareto=[[p[0], p[1]] for p in r["pareto"]],
        n_drone_vill=[p[4] for p in r["pareto"]],   # 每前沿点无人机服务村数
        n_backup=[p[5] for p in r["pareto"]],
        min_f1=r["min_f1"], min_f2=r["min_f2"],
        nk_minf1=r["nk_minf1"], nk_minf2=r["nk_minf2"],
        R_feasible=r["R_feasible"], uncov=r["uncov"], n_customers=r["customers"],
        # 无人机承运货量(kg): 服务端=最大覆盖端(供 a/b/c), 经济端(供 d 备用)
        n_drone_srv=len(r.get("drone_vill_minf2", [])),
        n_drone_eco=len(r.get("drone_vill_minf1", [])),
        load_srv=load_srv, agri_srv=agri_srv,
        load_eco=load_eco, agri_eco=agri_eco,
    )
    return rec

def main():
    out = {"meta": {"npts": NPTS, "tl": TL, "instance": "case_shuyang",
                    "alpha_base": ALPHA_BASE, "note": "T组阈值敏感性,论证参数取值合理性"},
           "params": {}}
    for pname, spec in PARAMS.items():
        print("=== 参数 %s (%s) ===" % (pname, spec["label"]))
        levels = []
        for lv in spec["levels"]:
            rec = run_level(pname, lv)
            levels.append(rec)
            tag = "*" if lv == spec["base"] else " "
            if rec["feasible"]:
                nd_max = max(rec["n_drone_vill"]) if rec["n_drone_vill"] else 0
                bk_min = min(rec["n_backup"]) if rec["n_backup"] else -1
                extra = (" peak_qa=%.2f" % rec["peak_qa"]) if "peak_qa" in rec else ""
                print("  %s lv=%-5s 前沿%d min_f1=%.1f min_f2=%.3f droneV_max=%d backupV_min=%d%s" % (
                    tag, lv, len(rec["pareto"]), rec["min_f1"], rec["min_f2"], nd_max, bk_min, extra))
            else:
                print("  %s lv=%-5s 不可行 R_feas=%d" % (tag, lv, rec["R_feasible"]))
        # 逐参数统一 HV 参考点 = 该参数所有档 f1_max/f2_max * 1.05
        allpts = [p for L in levels if L["feasible"] for p in L["pareto"]]
        if allpts:
            rf1 = max(p[0] for p in allpts) * 1.05
            rf2 = max(p[1] for p in allpts) * 1.05
        else:
            rf1 = rf2 = 1.0
        base_hv = None
        for L in levels:
            L["hv"] = hv2d(L["pareto"], rf1, rf2) if L["feasible"] else 0.0
            if L["level"] == spec["base"]:
                base_hv = L["hv"]
        for L in levels:
            L["hv_rel"] = (L["hv"] / base_hv) if (base_hv and base_hv > 0) else 0.0
        out["params"][pname] = {"label": spec["label"], "base": spec["base"],
                                "ref_point": [rf1, rf2], "base_hv": base_hv, "levels": levels}
        print("  参考点 rf1=%.1f rf2=%.3f base_HV=%.1f" % (rf1, rf2, base_hv or 0.0))

    dst = os.path.join(BASE, "sensitivity_T_result.json")
    json.dump(out, open(dst, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    if os.path.exists(TMP): shutil.rmtree(TMP)
    print("\n结果已存 data_case/sensitivity_T_result.json")

if __name__ == "__main__":
    main()
