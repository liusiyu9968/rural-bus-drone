#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
run_baselines.py —— A 组算法对比驱动。
在同一实例上, 用同一 wall-clock 预算跑 4 个算法(SMS-EMOA/NSGA-III/Pareto-ALNS/本文)
× N 个种子, 收集 HV/IGD/Spread/min-f1/min-f2/n_nd/time, 聚合 mean±std,
做 Wilcoxon(本文 vs 各基线) + Friedman(四者) 显著性检验, 存 JSON + 打印汇总表。

用法: python run_baselines.py [data_m50] [budget_s] [seeds逗号分隔]
例:   python run_baselines.py data_m50 180 1,2,3,4,5,6,7,8,9,10,11
"""
import io, sys, os, json, time, statistics
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")
import ab_common, baselines, ours

DIR = sys.argv[1] if len(sys.argv) > 1 else "data_m50"
BUDGET = float(sys.argv[2]) if len(sys.argv) > 2 else 180.0
SEEDS = [int(s) for s in sys.argv[3].split(",")] if len(sys.argv) > 3 else list(range(1, 12))
# 大规模需 nearest-K 剪枝(否则列爆炸); 第4参数指定, 缺省 None(小/中规模不剪枝)
NEARK = int(sys.argv[4]) if len(sys.argv) > 4 and sys.argv[4] != "0" else None
# 第5参数: 基线贪心机队修复开关(公平性加固). 1=开(推荐). 本文走solve_fixopt不受影响.
REPAIR = (len(sys.argv) > 5 and sys.argv[5] == "1")

ALGOS = [
    ("SMS-EMOA", baselines.sms_emoa),
    ("NSGA-III", baselines.nsga3),
    ("Pareto-ALNS", baselines.pareto_alns),
    ("Ours-FixOpt", ours.ours_fixopt),
]


def _agg(vals):
    vals = [v for v in vals if v is not None]
    if not vals:
        return None, None
    mu = statistics.mean(vals)
    sd = statistics.pstdev(vals) if len(vals) > 1 else 0.0
    return mu, sd


def _save(path, DIR, BUDGET, seeds_done, ctx, raw, ALGOS, t_all, partial=False):
    """聚合 + 显著性 + 写盘 + (非 partial 时) 打印汇总。逐种子调用, 部分结果存活。"""
    names = [n for n, _ in ALGOS]
    summary = {}
    for name in names:
        rows = raw[name]
        s = {}
        for key in ["hv", "hv_ratio_pct", "igd", "spread", "n_nd", "min_f1", "min_f2", "time_s"]:
            mu, sd = _agg([r[key] for r in rows])
            s[key] = {"mean": round(mu, 4) if mu is not None else None,
                      "std": round(sd, 4) if sd is not None else None}
        summary[name] = s
    # 显著性(需 >=2 种子且成对样本有差异)
    stats_out = {}
    try:
        from scipy.stats import wilcoxon, friedmanchisquare
        ours_hv = [r["hv"] for r in raw["Ours-FixOpt"]]
        wil = {}
        for name in names:
            if name == "Ours-FixOpt":
                continue
            b_hv = [r["hv"] for r in raw[name]]
            try:
                w = wilcoxon(ours_hv, b_hv)
                wil[name] = {"hv_stat": round(float(w.statistic), 4), "hv_p": round(float(w.pvalue), 6)}
            except Exception as e:
                wil[name] = {"hv_p": None, "err": str(e)}
        try:
            fr = friedmanchisquare(*[[r["hv"] for r in raw[n]] for n in names])
            frd = {"stat": round(float(fr.statistic), 4), "p": round(float(fr.pvalue), 6)}
        except Exception as e:
            frd = {"p": None, "err": str(e)}
        stats_out = {"wilcoxon_ours_vs": wil, "friedman_hv": frd}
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
        print("汇总 (mean ± std, %d 种子, 预算 %.0fs)" % (len(seeds_done), BUDGET))
        print("-" * 78)
        print("%-13s %-18s %-16s %-14s %-8s" % ("算法", "HV", "HV比%", "IGD", "非支配"))
        for name in names:
            s = summary[name]
            print("%-13s %7.4f±%-8.4f %6.1f±%-7.1f %6.4f±%-6.4f %4.1f" % (
                name, s["hv"]["mean"] or 0, s["hv"]["std"] or 0,
                s["hv_ratio_pct"]["mean"] or 0, s["hv_ratio_pct"]["std"] or 0,
                s["igd"]["mean"] or 0, s["igd"]["std"] or 0, s["n_nd"]["mean"] or 0))
        print("-" * 78)
        if "wilcoxon_ours_vs" in stats_out:
            print("Wilcoxon (本文 vs 基线, HV, 成对):")
            for name, d in stats_out["wilcoxon_ours_vs"].items():
                print("  vs %-12s p=%s" % (name, d.get("hv_p")))
            print("Friedman (四算法 HV): stat=%s p=%s" % (
                stats_out["friedman_hv"].get("stat"), stats_out["friedman_hv"].get("p")))
        print("\n总耗时 %.0fs. 结果存 %s" % (time.time() - t_all, path), flush=True)
    return out

print("=== A 组算法对比: %s, 预算 %.0fs, %d 种子 ===" % (DIR, BUDGET, len(SEEDS)), flush=True)
# tl_eval=5: evaluate() 是固定x的网络流MILP, 找可行流<1s, 20s只在病态X浪费.
# 降到5s防单次评估长尾, 对所有基线公平; 本文 solve_fixopt(tl=15) 不受影响.
ctx = ab_common.Ctx(DIR, tl_eval=5, nearK=NEARK)
ctx.repair = REPAIR
print("基线机队修复: %s" % ("ON" if REPAIR else "OFF"), flush=True)
print("实例: n=%d, nadir=(%.1f,%.3f), ideal=(%.1f,%.3f), 精确前沿 %d 点\n" % (
    ctx.n, ctx.nadir[0], ctx.nadir[1],
    (ctx.ideal or (0, 0))[0], (ctx.ideal or (0, 0))[1],
    len(ctx.exact_front) if ctx.exact_front else 0), flush=True)

P = os.path.join(os.path.dirname(__file__), DIR, "abgroup_result.json")

# raw[algo] = list of per-seed metric dicts
raw = {name: [] for name, _ in ALGOS}
t_all = time.time()
for si, seed in enumerate(SEEDS):
    for name, fn in ALGOS:
        t0 = time.time()
        front, info = fn(ctx, seed=seed, budget_s=BUDGET)
        m = ab_common.metrics(front, ctx)
        m["seed"] = seed
        m["time_s"] = info.get("time_s")
        m["front"] = front
        raw[name].append(m)
        _mf1 = "%.1f" % m["min_f1"] if m["min_f1"] is not None else "N/A"
        print("[seed %d/%d] %-12s HV=%.4f HVr=%s%% IGD=%s Spread=%s nd=%d minf1=%s (%.0fs)" % (
            si + 1, len(SEEDS), name, m["hv"], m["hv_ratio_pct"], m["igd"], m["spread"],
            m["n_nd"], _mf1, time.time() - t0), flush=True)
    # 逐种子写盘(部分结果存活 + 进度可见)
    _save(P, DIR, BUDGET, SEEDS[:si + 1], ctx, raw, ALGOS, t_all, partial=(si + 1 < len(SEEDS)))
    print("  [已写盘 %d/%d 种子]\n" % (si + 1, len(SEEDS)), flush=True)

# ---------- 最终汇总 + 写盘 ----------
_save(P, DIR, BUDGET, SEEDS, ctx, raw, ALGOS, t_all, partial=False)

# ---------- 构建 union 参考前沿(所有方法 × 所有 seed 的可行解取非支配) ----------
all_pts = []
for name, _ in ALGOS:
    for r in raw[name]:
        all_pts.extend(r.get("front", []))
ref_front = ab_common._nd(all_pts)
ref_path = os.path.join(os.path.dirname(__file__), DIR, "reference_front.json")
json.dump({"front": ref_front, "n_pts": len(ref_front),
           "source": "union of all methods and runs"},
          open(ref_path, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
print("参考前沿已存 %s (%d 非支配点)" % (ref_path, len(ref_front)), flush=True)
