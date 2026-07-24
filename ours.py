#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
ours.py —— 本文算法(ε-约束 + fix-and-optimize matheuristic)包装成
  ours_fixopt(ctx, seed, budget_s) -> (front, info)
与 baselines 同签名, 同 wall-clock 预算, 前沿用 ab_common.metrics 同法评估。

核心 = restricted-MILP 修复(solve_fixopt): 释放客户邻域 F, 固定其余列,
让 Gurobi 在 F 内联合精确选列 + 排无人机 + 备用, 轮换邻域收敛。
这是相对 Pareto-ALNS 的唯一增量(杀手锏)。
"""
import time, random
import ab_common


def ours_fixopt(ctx, seed, budget_s, NEPS=12, FSIZE=25, FSIZE_END=28):
    random.seed(seed)
    ctx.reset_log()
    eng = ctx.eng
    VILL = eng.VILL; COL = eng.COL
    t0 = time.time()

    def lp_init(w):
        xstar = eng.lp_relax(w=w, tl=20)
        X = set(); cov = set()
        for c in sorted(eng.COLS, key=lambda c: -xstar.get(c["rid"], 0.0)):
            if c["_cset"].isdisjoint(cov):
                X.add(c["rid"]); cov |= c["_cset"]
        return X

    def cust_to_col(X):
        d = {}
        for r in X:
            for i in COL[r]["seq"]: d[i] = r
        return d

    def log_pt(res):
        if res.get("feasible"):
            ctx.log.append((res["f1"], res["f2"]))

    def fixopt_improve(X0, eps, sf1=True, fsize=None, time_cap=None):
        fsz = fsize if fsize is not None else FSIZE
        best_X = set(X0); best = eng.evaluate(best_X)
        if not best.get("feasible"):
            best_X = set(); best = eng.evaluate(best_X)
            if not best.get("feasible"): return None
        log_pt(best)
        stall = 0
        rd = 0
        while True:
            if time_cap and time.time() - time_cap[0] >= time_cap[1]: break
            if time.time() - t0 >= budget_s: break
            rd += 1
            c2c = cust_to_col(best_X)
            F = set(random.sample(VILL, min(fsz, len(VILL))))
            Fp = set(F)
            for v in F:
                r = c2c.get(v)
                if r: Fp |= COL[r]["_cset"]
            fixed = [r for r in best_X if COL[r]["_cset"].isdisjoint(Fp)]
            res = eng.solve_fixopt(fixed, Fp, eps=eps, sf1=sf1, tl=15)
            if not res.get("feasible"):
                stall += 1
                if stall >= 15: break
                continue
            log_pt(res)
            accepted = False
            if sf1:
                cur_ok = best["f2"] <= eps + 1e-6
                new_ok = res["f2"] <= eps + 1e-6
                if new_ok and (not cur_ok or res["f1"] < best["f1"] - 1e-6):
                    best_X = res["newX"]; best = res; accepted = True
                elif (not cur_ok) and (not new_ok) and res["f2"] < best["f2"] - 1e-6:
                    best_X = res["newX"]; best = res; accepted = True
            else:
                if res["f2"] < best["f2"] - 1e-6:
                    best_X = res["newX"]; best = res; accepted = True
            stall = 0 if accepted else stall + 1
            if stall >= 20: break
        return best_X, best["f1"], best["f2"]

    # ---- 端点(各分 ~20% 预算) ----
    ecap = budget_s * 0.2
    X_c = lp_init((1.0, 0.0)); X_t = lp_init((0.0, 1.0))
    resC = fixopt_improve(X_c, 1e18, sf1=True, fsize=FSIZE_END, time_cap=(time.time(), ecap))
    resT = fixopt_improve(X_t, 1e18, sf1=False, fsize=FSIZE_END, time_cap=(time.time(), ecap))
    if resC is None or resT is None:
        return ctx.archive_front(), dict(algo="Ours-FixOpt", seed=seed,
                                         time_s=round(time.time() - t0, 1), n_nd=len(ctx.archive_front()))
    f2_lo, f2_hi = resT[2], resC[2]
    if f2_lo > f2_hi: f2_lo, f2_hi = f2_hi, f2_lo

    # ---- ε-约束扫描(剩余预算, 暖启动) ----
    warm = set(resC[0])
    for i in range(NEPS):
        if time.time() - t0 >= budget_s: break
        eps = f2_hi - (f2_hi - f2_lo) * i / (NEPS - 1)
        rem = budget_s - (time.time() - t0)
        per = max(4.0, rem / max(1, NEPS - i))
        res = fixopt_improve(warm, eps, sf1=True, time_cap=(time.time(), per))
        if res and res[2] <= eps + 1e-6:
            warm = set(res[0])

    front = ctx.archive_front()
    info = dict(algo="Ours-FixOpt", seed=seed, time_s=round(time.time() - t0, 1),
                n_eval=ctx.n_eval, n_nd=len(front))
    return front, info
