#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
run_cgroup.py —— C 组算法组件消融驱动。
在同一实例上, 用同一 wall-clock 预算跑【本文完整算法 + 3 个组件消融】× N 种子,
收集 HV/IGD/Spread/min-f1/min-f2/n_nd/time, 聚合 mean±std + Wilcoxon(完整 vs 各消融),
存 JSON + 打印汇总。全部走 ours_ablate(同一骨架, 单因子), 保证差异只归因被去掉的组件。

配置(全走 ours_ablate, ABL 开关不同):
  Full        : {}                 完整算法(= ours.py 口径, 回归基准)
  C1-NoMILP   : {no_milp:True}     去MILP修复(邻域改贪心选列)
  C2-SmallF   : {f_small:4}        去大邻域(F=4小邻域,看不到多列合并省无人机的机会)
  C3-NoWarm   : {no_warm:True}     去ε暖启动(每ε冷启)

用法: python run_cgroup.py [data_m50] [budget_s] [seeds逗号] [nearK] [repair0/1]
例:   python run_cgroup.py data_m50 120 1,2,3,4,5,6,7,8,9,10,11
      python run_cgroup.py data_l100 120 1,2,3,4,5 18 1
"""
import io, sys, os, json, time, statistics
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")
import ab_common, ours_ablate

DIR = sys.argv[1] if len(sys.argv) > 1 else "data_m50"
BUDGET = float(sys.argv[2]) if len(sys.argv) > 2 else 120.0
SEEDS = [int(s) for s in sys.argv[3].split(",")] if len(sys.argv) > 3 else list(range(1, 12))
NEARK = int(sys.argv[4]) if len(sys.argv) > 4 and sys.argv[4] != "0" else None
REPAIR = (len(sys.argv) > 5 and sys.argv[5] == "1")

CONFIGS = [
    ("Full",        {}),
    ("C1-NoMILP",   {"no_milp": True}),
    ("C2-SmallF",   {"f_small": 4}),
    ("C3-NoWarm",   {"no_warm": True}),
]
REF = "Full"   # 显著性基准


def _agg(vals):
    vals = [v for v in vals if v is not None]
    if not vals:
        return None, None
    mu = statistics.mean(vals)
    sd = statistics.pstdev(vals) if len(vals) > 1 else 0.0
    return mu, sd


def _save(path, seeds_done, ctx, raw, t_all, partial=False):
    names = [n for n, _ in CONFIGS]
    summary = {}
    for name in names:
        rows = raw[name]
        s = {}
        for key in ["hv", "hv_ratio_pct", "igd", "spread", "n_nd", "min_f1", "min_f2", "time_s"]:
            mu, sd = _agg([r[key] for r in rows])
            s[key] = {"mean": round(mu, 4) if mu is not None else None,
                      "std": round(sd, 4) if sd is not None else None}
        summary[name] = s
    stats_out = {}
    try:
        from scipy.stats import wilcoxon, friedmanchisquare
        ref_hv = [r["hv"] for r in raw[REF]]
        wil = {}
        for name in names:
            if name == REF:
                continue
            b_hv = [r["hv"] for r in raw[name]]
            try:
                w = wilcoxon(ref_hv, b_hv)
                wil[name] = {"hv_stat": round(float(w.statistic), 4), "hv_p": round(float(w.pvalue), 6)}
            except Exception as e:
                wil[name] = {"hv_p": None, "err": str(e)}
        try:
            fr = friedmanchisquare(*[[r["hv"] for r in raw[n]] for n in names])
            frd = {"stat": round(float(fr.statistic), 4), "p": round(float(fr.pvalue), 6)}
        except Exception as e:
            frd = {"p": None, "err": str(e)}
        stats_out = {"wilcoxon_full_vs": wil, "friedman_hv": frd}
    except Exception as e:
        stats_out = {"error": str(e)}
    out = {"instance": DIR, "budget_s": BUDGET, "seeds": seeds_done, "partial": partial,
           "anchors": {"nadir": ctx.nadir, "ideal": ctx.ideal,
                       "exact_front_pts": len(ctx.exact_front) if ctx.exact_front else 0},
           "summary": summary, "stats": stats_out,
           "raw": {n: [{k: v for k, v in r.items() if k != "front"} for r in raw[n]] for n in names},
           "fronts_seed1": {n: (raw[n][0]["front"] if raw[n] else []) for n in names},
           "total_time_s": round(time.time() - t_all, 1)}
    json.dump(out, open(path, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    if not partial:
        print("=" * 78, flush=True)
        print("C组消融汇总 (mean ± std, %d 种子, 预算 %.0fs)" % (len(seeds_done), BUDGET))
        print("-" * 78)
        print("%-13s %-18s %-16s %-14s %-8s" % ("配置", "HV", "HV比%", "IGD", "非支配"))
        for name in names:
            s = summary[name]
            print("%-13s %7.4f±%-8.4f %6.1f±%-7.1f %6.4f±%-6.4f %4.1f" % (
                name, s["hv"]["mean"] or 0, s["hv"]["std"] or 0,
                s["hv_ratio_pct"]["mean"] or 0, s["hv_ratio_pct"]["std"] or 0,
                s["igd"]["mean"] or 0, s["igd"]["std"] or 0, s["n_nd"]["mean"] or 0))
        print("-" * 78)
        if "wilcoxon_full_vs" in stats_out:
            print("Wilcoxon (Full vs 消融, HV, 成对):")
            for name, d in stats_out["wilcoxon_full_vs"].items():
                print("  vs %-12s p=%s" % (name, d.get("hv_p")))
            print("Friedman (四配置 HV): stat=%s p=%s" % (
                stats_out["friedman_hv"].get("stat"), stats_out["friedman_hv"].get("p")))
        print("\n总耗时 %.0fs. 结果存 %s" % (time.time() - t_all, path), flush=True)
    return out


print("=== C 组算法组件消融: %s, 预算 %.0fs, %d 种子 ===" % (DIR, BUDGET, len(SEEDS)), flush=True)
ctx = ab_common.Ctx(DIR, tl_eval=5, nearK=NEARK)
ctx.repair = REPAIR
print("基线机队修复: %s" % ("ON" if REPAIR else "OFF"), flush=True)
print("实例: n=%d, nadir=(%.1f,%.3f), 精确前沿 %d 点\n" % (
    ctx.n, ctx.nadir[0], ctx.nadir[1],
    len(ctx.exact_front) if ctx.exact_front else 0), flush=True)

P = os.path.join(os.path.dirname(__file__), DIR, "cgroup_result.json")
raw = {name: [] for name, _ in CONFIGS}
t_all = time.time()
for si, seed in enumerate(SEEDS):
    for name, abl in CONFIGS:
        t0 = time.time()
        front, info = ours_ablate.ours_ablate(ctx, seed=seed, budget_s=BUDGET, ABL=abl)
        m = ab_common.metrics(front, ctx)
        m["seed"] = seed
        m["time_s"] = info.get("time_s")
        m["front"] = front
        raw[name].append(m)
        _mf1 = "%.1f" % m["min_f1"] if m["min_f1"] is not None else "N/A"
        print("[seed %d/%d] %-13s HV=%.4f HVr=%s%% IGD=%s nd=%d minf1=%s (%.0fs)" % (
            si + 1, len(SEEDS), name, m["hv"], m["hv_ratio_pct"], m["igd"],
            m["n_nd"], _mf1, time.time() - t0), flush=True)
    _save(P, SEEDS[:si + 1], ctx, raw, t_all, partial=(si + 1 < len(SEEDS)))
    print("  [已写盘 %d/%d 种子]\n" % (si + 1, len(SEEDS)), flush=True)

_save(P, SEEDS, ctx, raw, t_all, partial=False)
