#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
ablation_dims.py —— M 组机制消融的六维度必要性证明 (JORS §7.1, 主战场 M50)。
把"必要性"从 HV 单标量升级为多维机理: 成本分项 / 时效分项 / 同步质量 SQI /
资源利用 / 无人机运行 / 瓶颈热力图。物理量当主论据, HV 退居概览。

两类机制两条路(第一性原理):
  能力型 M-4/6/7/8/9: 缩可行域 -> 直接比 f1/f2 分项(双端点),在 M50 松版(data_m50)。
  容量型 M-1/2/3: 放松约束 -> 不能比放松后目标,走 plan-then-validate。
     M-3(去搭载位) 用松版(搭载位天然 100% binding);
     M-2/M-1(货运) 用紧版 data_m50_qtight(货运 99% binding, 高峰情景 RESID 10%)。

同步质量指数 SQI = (η_c·η_b)^(1/2) 几何平均(任一维塌则 SQI->0):
  η_c 接续成功率 = 1 - clamp(N_miss/totflow, 0, 1)  N_miss=时长≥H̄的等待弧架次(=错过班次)
  η_b 备用独立性 = 1 - D_backup/D_total             按需求量 kg 加权
  H̄=20min (M50 单走廊 R_main 发车间隔)
注: 原设计含 η_w(等待紧密度)已弃用——固定班次协同里"等待"是无人机必须等班车的
    内生必要代价而非缺陷(诊断: W 是全网总驻留时间, 随机队规模涨而非随衔接紧密度变,
    用列数 L 归一无物理意义; 双端点 avg/段稳定在~2.5min=时刻表结构常数,不区分机制)。
    真正衡量协同好坏=接得上(η_c)还是退备用(η_b),故 SQI 只留这两维。

用法: python ablation_dims.py
产物: ablation_dims_result.json
"""
import io, sys, json, os
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")
import solve_core as S

HBAR = 20.0   # M50 班次间隔(min)

# ---- 能力型机制: (标签, ABL开关) ----
CAP_ABL = [
    ("M4a_onlyK2",  "M-4a 只留K2(去异质)",   {"only_type": "K2"}),
    ("M4b_onlyK3",  "M-4b 只留K3",           {"only_type": "K3"}),
    ("M6_nobidir",  "M-6 去双向整合",         {"no_bidir": True}),
    ("M7_samest",   "M-7 去异站回收",         {"same_station": True}),
    ("M8_norev",    "M-8 去反向班次",         {"no_reverse": True}),
    ("M9_noreuse",  "M-9 去多轮复用",         {"no_reuse": True}),
]
# ---- 容量保真型机制: (标签, ABL开关, 实例) ----
FID_ABL = [
    ("M3_noslot",  "M-3 去搭载位",   {"no_slot": True},        "data_m50"),        # 松版:搭载位天然紧
    ("M2_nocap",   "M-2 去货运容量", {"cap_mode": "none"},     "data_m50_qtight"), # 紧版:货运 binding
    ("M1_daily",   "M-1 日总替逐区段",{"cap_mode": "daily"},   "data_m50_qtight"),
]


def _clamp(x, lo=0.0, hi=1.0):
    return max(lo, min(hi, x))


def sqi(end, D_total, D_backup_map):
    """SQI = (η_c·η_b)^(1/2) 几何平均。end=min_f1_end/min_f2_end 的 pack。
    η_c 接续成功率(错过班次少), η_b 备用独立性(按需求kg)。等待本身是协同内生代价,不惩罚。"""
    L = end["cols"]                          # 衔接事件数 = 被选列数
    D_backup = sum(D_backup_map.get(g, 0.0) for g in end["backup"])
    eta_b = 1.0 - (D_backup / D_total if D_total > 1e-9 else 0.0)
    if L == 0:                               # 全备用退化: 无同步可言
        return dict(eta_c=0.0, eta_b=round(eta_b, 4), SQI=0.0, N_miss=0.0, totflow=0.0, L=0)
    totflow = sum(a["flow"] for a in end["wait_arcs"])                    # 总架次·段数
    N_miss = sum(a["flow"] for a in end["wait_arcs"] if a["dt"] >= HBAR)  # 错过班次架次
    eta_c = 1.0 - _clamp(N_miss / totflow if totflow > 1e-9 else 0.0)
    val = (max(eta_c, 0) * max(eta_b, 0)) ** 0.5
    return dict(eta_c=round(eta_c, 4), eta_b=round(eta_b, 4), SQI=round(val, 4),
                N_miss=round(N_miss, 1), totflow=round(totflow, 1), L=L)


def drone_ops(end, fleet):
    """无人机运行指标: 机队构成/总架次/每架架次(复用度)/平均里程/平均载重率。"""
    nk = end["nk"]; n_drone = sum(nk.values())
    cd = end["cols_detail"]
    n_trip = len(cd)                                     # 起飞架次(=列数)
    reuse = (n_trip / n_drone) if n_drone > 1e-9 else 0.0 # 每架平均飞几列
    tot_D = sum(c["D"] for c in cd)
    # 载重率: 每列服务村数 / 该机型可服务上界(用 nseq 近似负载强度)
    avg_D = (tot_D / n_trip) if n_trip else 0.0
    avg_nseq = (sum(c["nseq"] for c in cd) / n_trip) if n_trip else 0.0
    return dict(nk={k: round(v, 1) for k, v in nk.items()}, n_drone=round(n_drone, 1),
                n_trip=n_trip, reuse_factor=round(reuse, 2),
                tot_dist=round(tot_D, 1), avg_dist=round(avg_D, 2),
                avg_nseq=round(avg_nseq, 2))


def util_and_heat(rd):
    """资源利用率 + 瓶颈热力图数据(逐区段真实负载/容量)。"""
    rc = rd["real_cargo"]; rs = rd["real_slot"]; segQ = rd["segQ"]; segH = rd["segH"]
    cargo_util = {sg: round(rc.get(sg, 0.0) / segQ[sg], 3) for sg in segQ if segQ[sg] > 0}
    slot_util = {sg: round(rs.get(sg, 0.0) / segH[sg], 3) for sg in segH if segH[sg] > 0}
    n_cargo_over = sum(1 for sg, q in rc.items() if sg in segQ and q > segQ[sg] + 1e-6)
    n_slot_over = sum(1 for sg, h in rs.items() if sg in segH and h > segH[sg] + 1e-6)
    max_cargo = max(cargo_util.values()) if cargo_util else 0.0
    max_slot = max(slot_util.values()) if slot_util else 0.0
    return dict(cargo_util=cargo_util, slot_util=slot_util,
                n_cargo_over=n_cargo_over, n_slot_over=n_slot_over,
                max_cargo_util=round(max_cargo, 3), max_slot_util=round(max_slot, 3))


def load_demand_maps(dirn):
    """返回 (总需求kg, {备用路线id: 该路线覆盖村的总需求kg})。"""
    D = os.path.join(os.path.dirname(__file__), dirn)
    dem = json.load(open(os.path.join(D, "case_demand.json"), encoding="utf-8"))["villages"]
    vkg = {v: (d["q_d"] + d["q_u"] + d["q_a"]) for v, d in dem.items()}
    D_total = sum(vkg.values())
    bk = json.load(open(os.path.join(D, "case_backup_routes.json"), encoding="utf-8"))["routes"]
    D_backup_map = {g["route_id"]: sum(vkg.get(v, 0.0) for v in g["villages"]) for g in bk}
    return D_total, D_backup_map


def run_capability():
    """能力型: M50 松版, dual_detail, 双端点算成本/时效分项/SQI/无人机运行。"""
    dirn = "data_m50"
    D_total, D_backup_map = load_demand_maps(dirn)
    # 基准(完整模型)
    print("[能力型] 完整模型基准 ...")
    base = S.run(dirn, ABL={"dual_detail": True}, verbose=False)
    rows = {}
    def pack_end(end):
        return dict(f1=round(end["f1"], 1), f2=round(end["f2"], 4),
                    f1_comp=end["f1_comp"], f2_comp=end["f2_comp"],
                    sqi=sqi(end, D_total, D_backup_map), ops=drone_ops(end, None),
                    n_backup=len(end["backup"]))
    rows["baseline"] = dict(label="完整模型(基准)",
                            minf1=pack_end(base["min_f1_end"]),
                            minf2=pack_end(base["min_f2_end"]))
    for key, lab, abl in CAP_ABL:
        print("[能力型]", key, "...")
        abl2 = dict(abl); abl2["dual_detail"] = True
        r = S.run(dirn, ABL=abl2, verbose=False)
        if not r["feasible"]:
            rows[key] = dict(label=lab, feasible=False, R_feasible=r["R_feasible"])
            continue
        rows[key] = dict(label=lab, feasible=True,
                         minf1=pack_end(r["min_f1_end"]),
                         minf2=pack_end(r["min_f2_end"]))
    return dict(instance=dirn, D_total=round(D_total, 1), rows=rows)


def run_fidelity():
    """容量型: plan-then-validate, 真实校验成本 + 利用率 + 热力图。"""
    out = {}
    for key, lab, abl, dirn in FID_ABL:
        print("[容量型]", key, "on", dirn, "...")
        # 基准(该实例完整模型 plan_detail)
        base = S.run(dirn, ABL={"plan_detail": True}, verbose=False)
        abl2 = dict(abl); abl2["plan_detail"] = True
        r = S.run(dirn, ABL=abl2, verbose=False)
        if not (base["feasible"] and r["feasible"]):
            out[key] = dict(label=lab, instance=dirn, feasible=False)
            continue
        # 成本低估%: 消融(松弛)计划的目标 vs 基准真实成本
        under = (base["min_f1"] - r["min_f1"]) / base["min_f1"] * 100.0 if base["min_f1"] else 0.0
        out[key] = dict(label=lab, instance=dirn, feasible=True,
                        base_f1=round(base["min_f1"], 1), ablated_f1=round(r["min_f1"], 1),
                        cost_underest_pct=round(under, 1),
                        ablated_util=util_and_heat(r),   # 消融计划在真实容量下的超载
                        base_util=util_and_heat(base))
    return out


def main():
    res = dict(HBAR=HBAR)
    res["capability"] = run_capability()
    res["fidelity"] = run_fidelity()
    path = os.path.join(os.path.dirname(__file__), "ablation_dims_result.json")
    json.dump(res, open(path, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print("\n已保存", path)
    # 摘要
    print("\n===== 能力型 双端点摘要 =====")
    cr = res["capability"]["rows"]
    for k, v in cr.items():
        if not v.get("feasible", True) and k != "baseline":
            print(f"  {v['label']:20s} 不可行 R_feas={v.get('R_feasible')}")
            continue
        e1, e2 = v["minf1"], v["minf2"]
        print(f"  {v['label']:20s} | min-f1: f1={e1['f1']:.0f} SQI={e1['sqi']['SQI']:.2f} 机队{e1['ops']['n_drone']:.0f}架 复用{e1['ops']['reuse_factor']:.1f}"
              f" | min-f2: f1={e2['f1']:.0f} SQI={e2['sqi']['SQI']:.2f} 机队{e2['ops']['n_drone']:.0f}架")
    print("\n===== 容量型 plan-then-validate 摘要 =====")
    for k, v in res["fidelity"].items():
        if not v.get("feasible"):
            print(f"  {v['label']:18s} 不可行"); continue
        au = v["ablated_util"]
        print(f"  {v['label']:18s}({v['instance']}) 成本低估={v['cost_underest_pct']:.1f}% "
              f"货超段={au['n_cargo_over']} 位超段={au['n_slot_over']} "
              f"峰值货util={au['max_cargo_util']:.2f} 位util={au['max_slot_util']:.2f}")


if __name__ == "__main__":
    main()
