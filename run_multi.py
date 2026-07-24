#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
run_multi.py —— A 组【实例级】算法对比驱动(回应"单实例+多种子=伪重复"质疑)。

设计(与单实例 run_baselines 的关键差别):
  * 统计单元 = 实例, 不是种子。
  * 每规模 K 个独立实例(data_<scale>_m0..K-1, 空间几何+需求各不同)。
  * 每实例: 4 算法 × S 个种子, 对每算法取【种子间中位数】→ 该实例上每算法一个
    HV比/IGD/n_nd 代表值(消去算法随机性)。
  * 跨 K 个实例聚合 mean±std; Wilcoxon signed-rank / Friedman 在【实例】上成对做
    (n=K), 检验"跨该规模问题类, 本文是否稳定优于基线"。
  这是比"单实例 11 种子"更正确、更强的推断: 种子中位数消随机噪声, 实例配对测泛化。

用法: python run_multi.py [scale] [budget_s] [n_seeds] [nearK]
例:   python run_multi.py s30 120 3
      python run_multi.py l100 120 3 18
"""
import io, sys, os, json, time, statistics
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")
import ab_common, baselines, ours

SCALE  = sys.argv[1] if len(sys.argv) > 1 else "s30"
BUDGET = float(sys.argv[2]) if len(sys.argv) > 2 else 120.0
NSEED  = int(sys.argv[3]) if len(sys.argv) > 3 else 3
NEARK  = int(sys.argv[4]) if len(sys.argv) > 4 and sys.argv[4] != "0" else None
K      = int(sys.argv[5]) if len(sys.argv) > 5 else 5   # 实例数(与 gen_multi 一致; 冒烟测试可调小)
SEEDS  = list(range(1, NSEED + 1))
# 三条纯元启发式基线统一开机队修复(公平性, 与单实例最终口径一致); 本文走 solve_fixopt 不受影响
REPAIR = True

ALGOS = [
    ("SMS-EMOA", baselines.sms_emoa),
    ("NSGA-III", baselines.nsga3),
    ("Pareto-ALNS", baselines.pareto_alns),
    ("Ours-FixOpt", ours.ours_fixopt),
]
NAMES = [n for n, _ in ALGOS]
REF = "Ours-FixOpt"                      # 显著性基准(本文)
# 主指标: HV比%(相对参考前沿), 缺失(某规模无参照)时回退裸 HV
PRIMARY = "hv_ratio_pct"


def _median(xs):
    xs = [x for x in xs if x is not None]
    return statistics.median(xs) if xs else None


def _agg(xs):
    xs = [x for x in xs if x is not None]
    if not xs:
        return None, None
    return statistics.mean(xs), (statistics.pstdev(xs) if len(xs) > 1 else 0.0)


def main():
    P = os.path.join(os.path.dirname(__file__), "data_%s_multi_result.json" % SCALE)
    t_all = time.time()
    # per_inst[name] = [ {metric: median_over_seeds, ...} per instance ]
    per_inst = {n: [] for n in NAMES}
    inst_meta = []

    print("=== A 组实例级对比: %s, %d 实例 × %d 种子 × 4 算法, 预算 %.0fs ===\n"
          % (SCALE, K, NSEED, BUDGET), flush=True)

    for i in range(K):
        DIR = "data_%s_m%d" % (SCALE, i)
        ctx = ab_common.Ctx(DIR, tl_eval=5, nearK=NEARK)
        ctx.repair = REPAIR
        has_exact = bool(ctx.exact_front)
        print("[实例 %d/%d] %s  n=%d nadir=(%.1f,%.3f) 参照前沿%d点"
              % (i + 1, K, DIR, ctx.n, ctx.nadir[0], ctx.nadir[1],
                 len(ctx.exact_front) if ctx.exact_front else 0), flush=True)
        inst_meta.append({"dir": DIR, "n": ctx.n,
                          "ref_pts": len(ctx.exact_front) if ctx.exact_front else 0})
        # 每算法跑 NSEED 种子, 取指标中位数
        for name, fn in ALGOS:
            rows = []
            for seed in SEEDS:
                t0 = time.time()
                front, info = fn(ctx, seed=seed, budget_s=BUDGET)
                m = ab_common.metrics(front, ctx)
                rows.append(m)
                print("    %-12s seed%d HV=%.4f HVr=%s%% IGD=%s nd=%d (%.0fs)"
                      % (name, seed, m["hv"], m["hv_ratio_pct"], m["igd"], m["n_nd"],
                         time.time() - t0), flush=True)
            med = {}
            for key in ["hv", "hv_ratio_pct", "igd", "spread", "n_nd", "min_f1", "min_f2"]:
                med[key] = _median([r[key] for r in rows])
            med["_seedvals"] = {key: [r[key] for r in rows]
                                for key in ["hv", "hv_ratio_pct", "igd", "n_nd"]}
            med["instance"] = DIR
            med["has_exact"] = has_exact
            per_inst[name].append(med)
        # 逐实例写盘(部分结果存活)
        _save(P, per_inst, inst_meta, t_all, SCALE, BUDGET, NSEED, K,
              partial=(i + 1 < K))
        print("  [已写盘 %d/%d 实例]\n" % (i + 1, K), flush=True)

    _save(P, per_inst, inst_meta, t_all, SCALE, BUDGET, NSEED, K, partial=False)


def _save(path, per_inst, inst_meta, t_all, scale, budget, nseed, K, partial=False):
    # 跨实例聚合
    summary = {}
    for name in NAMES:
        rows = per_inst[name]
        s = {}
        for key in ["hv", "hv_ratio_pct", "igd", "spread", "n_nd", "min_f1", "min_f2"]:
            mu, sd = _agg([r[key] for r in rows])
            s[key] = {"mean": round(mu, 4) if mu is not None else None,
                      "std": round(sd, 4) if sd is not None else None}
        summary[name] = s
    # 实例级显著性: 主指标在 K 个实例上成对(本文 vs 各基线)
    stats_out = {}
    try:
        from scipy.stats import wilcoxon, friedmanchisquare
        # 每个实例用哪个指标: 有精确前沿用 hv_ratio_pct, 否则用裸 hv(参照一致即可比)
        def series(name):
            out = []
            for r in per_inst[name]:
                v = r.get(PRIMARY)
                out.append(v if v is not None else r.get("hv"))
            return out
        ref_s = series(REF)
        wil = {}
        for name in NAMES:
            if name == REF:
                continue
            b_s = series(name)
            try:
                w = wilcoxon(ref_s, b_s)
                wil[name] = {"stat": round(float(w.statistic), 4),
                             "p": round(float(w.pvalue), 6)}
            except Exception as e:
                wil[name] = {"p": None, "err": str(e)}
        try:
            fr = friedmanchisquare(*[series(n) for n in NAMES])
            frd = {"stat": round(float(fr.statistic), 4), "p": round(float(fr.pvalue), 6)}
        except Exception as e:
            frd = {"p": None, "err": str(e)}
        stats_out = {"metric": PRIMARY, "n_instances": len(per_inst[REF]),
                     "wilcoxon_ours_vs": wil, "friedman": frd}
    except Exception as e:
        stats_out = {"error": str(e)}

    out = {"scale": scale, "budget_s": budget, "n_seeds": nseed, "n_instances": K,
           "partial": partial, "aggregation": "median-over-seeds, then mean/std/tests over instances",
           "instances": inst_meta, "summary": summary, "stats": stats_out,
           "per_instance": {n: [{k: v for k, v in r.items() if k != "_seedvals"}
                                for r in per_inst[n]] for n in NAMES},
           "total_time_s": round(time.time() - t_all, 1)}
    json.dump(out, open(path, "w", encoding="utf-8"), ensure_ascii=False, indent=1)

    if not partial:
        print("=" * 82, flush=True)
        print("实例级汇总 (%s, mean±std over %d 实例, 每实例 %d 种子取中位数, 预算 %.0fs)"
              % (scale, K, nseed, budget))
        print("-" * 82)
        print("%-13s %-16s %-16s %-10s" % ("算法", "HV比%(跨实例)", "IGD", "非支配点"))
        for name in NAMES:
            s = summary[name]
            print("%-13s %6.1f±%-8.1f %6.4f±%-8.4f %4.1f±%.1f" % (
                name, s["hv_ratio_pct"]["mean"] or 0, s["hv_ratio_pct"]["std"] or 0,
                s["igd"]["mean"] or 0, s["igd"]["std"] or 0,
                s["n_nd"]["mean"] or 0, s["n_nd"]["std"] or 0))
        print("-" * 82)
        if "wilcoxon_ours_vs" in stats_out:
            print("Wilcoxon (本文 vs 基线, %s, 成对 over %d 实例):"
                  % (stats_out["metric"], stats_out["n_instances"]))
            for name, d in stats_out["wilcoxon_ours_vs"].items():
                print("  vs %-12s p=%s" % (name, d.get("p")))
            print("Friedman (四算法): stat=%s p=%s"
                  % (stats_out["friedman"].get("stat"), stats_out["friedman"].get("p")))
        print("\n总耗时 %.0fs. 结果存 %s" % (time.time() - t_all, path), flush=True)
    return out


if __name__ == "__main__":
    main()
