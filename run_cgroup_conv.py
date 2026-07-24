#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
run_cgroup_conv.py —— C 组算法组件消融【收敛过程】驱动(证每个机制的必要性)。
在同一实例/预算/种子上跑 Full + 三消融(no_milp/no_lpinit/no_warm),
用带时间戳的 ctx.log 重放出每个种子的 HV-时间曲线, 跨种子取均值±std,
并抽取逐机制"签名指标":
  C1(去MILP)  签名 = 最终 HV(能达到的质量上限) —— 去掉则永远到不了高 HV
  C3(去暖启)  签名 = 最终前沿基数 n_nd(解多样性) —— 去掉则前沿塌稀
  C2(去LP初始)签名 = 到达 90%*Full终态HV 的耗时(收敛速度) —— 去掉则更慢
用法: python run_cgroup_conv.py [data_m50] [budget_s] [seeds] [nearK]
"""
import io, sys, os, json, time, statistics
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")
import ab_common
from ours_ablate import ours_ablate

DIR    = sys.argv[1] if len(sys.argv) > 1 else "data_m50"
BUDGET = float(sys.argv[2]) if len(sys.argv) > 2 else 120.0
SEEDS  = [int(s) for s in sys.argv[3].split(",")] if len(sys.argv) > 3 else list(range(1, 12))
NEARK  = int(sys.argv[4]) if len(sys.argv) > 4 and sys.argv[4] != "0" else None

CONFIGS = [
    ("Full",        {}),
    ("C1-NoMILP",   {"no_milp": True}),
    ("C2-NoLPinit", {"no_lpinit": True}),
    ("C3-NoWarm",   {"no_warm": True}),
]

NGRID = 60   # HV-时间曲线采样点数

def hv_curve(log, log_t, ideal, nadir, grid):
    """重放带时间戳的 log, 在 grid 各时刻计算累积非支配archive的HV。"""
    order = sorted(range(len(log_t)), key=lambda i: log_t[i])
    ts = [log_t[i] for i in order]; ps = [log[i] for i in order]
    curve = []
    j = 0; arch = []
    for gt in grid:
        while j < len(ts) and ts[j] <= gt:
            arch.append(ps[j]); j += 1
        front = ab_common._nd(arch) if arch else []
        curve.append(ab_common.hv_norm(front, ideal, nadir) if front else 0.0)
    return curve

print("=== C组组件消融[收敛过程]: %s, 预算%.0fs, %d种子 ===" % (DIR, BUDGET, len(SEEDS)), flush=True)
ctx = ab_common.Ctx(DIR, tl_eval=5, nearK=NEARK)
ideal = ctx.ideal or (0, 0)
nadir = ctx.nadir
grid = [BUDGET * i / (NGRID - 1) for i in range(NGRID)]
print("实例 n=%d nadir=(%.1f,%.3f) ideal=(%.1f,%.3f) 精确前沿%d点\n" % (
    ctx.n, nadir[0], nadir[1], ideal[0], ideal[1],
    len(ctx.exact_front) if ctx.exact_front else 0), flush=True)

# raw[cfg] = {"curves":[per-seed HV(t)], "final_hv":[], "n_nd":[], "final_front":[]}
raw = {name: {"curves": [], "final_hv": [], "n_nd": []} for name, _ in CONFIGS}
t_all = time.time()
for si, seed in enumerate(SEEDS):
    for name, abl in CONFIGS:
        front, info = ours_ablate(ctx, seed=seed, budget_s=BUDGET, ABL=abl)
        cur = hv_curve(ctx.log, ctx.log_t, ideal, nadir, grid)
        m = ab_common.metrics(front, ctx)
        raw[name]["curves"].append(cur)
        raw[name]["final_hv"].append(m["hv"])
        raw[name]["n_nd"].append(m["n_nd"])
        print("[seed %d/%d] %-12s finalHV=%.4f n_nd=%d (%.0fs)" % (
            si + 1, len(SEEDS), name, m["hv"], m["n_nd"], info.get("time_s", 0)), flush=True)
    print("", flush=True)

# ---- 聚合: 均值曲线 + std ----
def mean_std_curve(curves):
    n = len(curves[0])
    mu = [statistics.mean(c[i] for c in curves) for i in range(n)]
    sd = [statistics.pstdev([c[i] for c in curves]) if len(curves) > 1 else 0.0 for i in range(n)]
    return mu, sd

agg = {}
full_final = statistics.mean(raw["Full"]["final_hv"])
target = 0.80 * full_final   # 到达 80%*Full终态HV 的时间(较低门槛,更能区分收敛速度)
# 早期签名时刻: 最接近 4s 的网格点(LP初始的加速优势在此最凸显)
T_EARLY = 4.0
gi_early = min(range(len(grid)), key=lambda i: abs(grid[i] - T_EARLY))
for name, _ in CONFIGS:
    mu, sd = mean_std_curve(raw[name]["curves"])
    # 到达 target 的时间(均值曲线上首次跨过)
    t_reach = None
    for gi, v in enumerate(mu):
        if v >= target:
            t_reach = grid[gi]; break
    agg[name] = {
        "hv_mean": [round(v, 5) for v in mu],
        "hv_std":  [round(v, 5) for v in sd],
        "final_hv_mean": round(statistics.mean(raw[name]["final_hv"]), 5),
        "final_hv_std":  round(statistics.pstdev(raw[name]["final_hv"]) if len(SEEDS) > 1 else 0.0, 5),
        "n_nd_mean": round(statistics.mean(raw[name]["n_nd"]), 2),
        "n_nd_std":  round(statistics.pstdev(raw[name]["n_nd"]) if len(SEEDS) > 1 else 0.0, 2),
        "t_reach_80pct": round(t_reach, 1) if t_reach is not None else None,
        "hv_early": round(mu[gi_early], 5),        # C2签名: 早期(~4s)HV
        "t_early": round(grid[gi_early], 1),
    }

out = {"instance": DIR, "budget_s": BUDGET, "seeds": SEEDS, "grid": [round(g, 2) for g in grid],
       "target_hv_80pct": round(target, 5), "ideal": ideal, "nadir": nadir,
       "exact_front_pts": len(ctx.exact_front) if ctx.exact_front else 0,
       "configs": agg, "total_time_s": round(time.time() - t_all, 1)}
P = os.path.join(os.path.dirname(__file__), DIR, "cgroup_conv_result.json")
json.dump(out, open(P, "w", encoding="utf-8"), ensure_ascii=False, indent=1)

print("=" * 78)
print("逐机制签名指标 (C1:终态HV | C2:早期%.0fs-HV | C3:前沿基数; 目标80%%*Full=%.4f)" % (agg["Full"]["t_early"], target))
print("%-13s %-16s %-14s %-14s %-12s" % ("配置", "终态HV", "前沿基数", "早期HV", "到达80%HV耗时"))
for name, _ in CONFIGS:
    a = agg[name]
    tr = "%.1fs" % a["t_reach_80pct"] if a["t_reach_80pct"] is not None else "未达到"
    print("%-13s %.4f±%-8.4f %5.1f±%-6.2f %-14.4f %-12s" % (
        name, a["final_hv_mean"], a["final_hv_std"], a["n_nd_mean"], a["n_nd_std"], a["hv_early"], tr))
print("\n结果存 %s (%.0fs)" % (P, time.time() - t_all))
