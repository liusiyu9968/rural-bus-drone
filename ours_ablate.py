#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
ours_ablate.py —— 本文算法(ε-约束 + fix-and-optimize)的【可消融】版本, 供 C 组算法组件消融。
与 ours.py 同签名/同 harness(ab_common.Ctx)/同 wall-clock 预算/同 archive 提取。

ABL 开关(默认全关 => 逐行等价 ours.py, 回归可验证):
  no_milp   : C-1 去MILP修复。邻域内不再用 solve_fixopt 联合精确选列,
              改为"贪心选列(互斥, 按成本/时效评分) + ctx.evaluate 精确排程"。
              —— 只改"选列机制"(精确→贪心), 邻域释放/排程/接受/ε结构全不变(单因子)。
  no_lpinit : C-2 去LP松弛初始。lp_init(LP松弛+round) → 贪心覆盖初始(不解LP)。
  no_warm   : C-3 去ε暖启动。每个 ε 从初始解冷启, 而非从上一 ε 的解暖启。

单因子原则: 每个开关只替换一个组件, 其余(编码/评估门/预算/ε网格/端点大邻域)完全一致,
故 HV/IGD 差异只归因于被去掉的那个组件。
"""
import time, random
import ab_common


def ours_ablate(ctx, seed, budget_s, ABL=None, NEPS=12, FSIZE=25, FSIZE_END=28):
    ABL = ABL or {}
    no_milp   = ABL.get("no_milp", False)
    no_lpinit = ABL.get("no_lpinit", False)
    no_warm   = ABL.get("no_warm", False)
    # C-F 去大邻域: 把释放邻域 F 缩到平凡值(只够单点微调,看不到"多列合并省无人机"的机会)。
    # fix-opt 的核心红利来自大邻域联合再优化(项目调参史: F=12卡12.7%gap, F=20到0.7%)。
    f_small = ABL.get("f_small", None)   # 整数则覆盖 FSIZE/FSIZE_END
    if f_small is not None:
        FSIZE = FSIZE_END = int(f_small)
    random.seed(seed)
    ctx.reset_log()
    eng = ctx.eng
    VILL = eng.VILL; COL = eng.COL; COLS = eng.COLS
    t0 = time.time()

    # ---- 列评分(C-1 贪心选列 / C-2 贪心初始 共用): 成本键 / 时效键 ----
    dpar = eng.dpar
    def col_cost(c):   # 飞行+起降操作(与 baselines col_score 同量级口径)
        p = dpar(c["k"]); return p["cost_fly_km"] * c["D"] + p["cost_op"]
    def col_loss(c):   # 迟到损失(f2 代理)
        return sum(c["xi"].values())
    def col_score(c, w_cost, w_loss):
        return w_cost * col_cost(c) * 0.01 + w_loss * col_loss(c) * 0.1

    # ---- 初始解 ----
    def lp_init(w):
        """本文默认: LP 松弛引导 + 贪心 round。"""
        xstar = eng.lp_relax(w=w, tl=20)
        X = set(); cov = set()
        for c in sorted(COLS, key=lambda c: -xstar.get(c["rid"], 0.0)):
            if c["_cset"].isdisjoint(cov):
                X.add(c["rid"]); cov |= c["_cset"]
        return X

    def greedy_init(w):
        """C-2: 不解 LP, 按成本/时效评分贪心覆盖(w=(w_cost,w_loss))。"""
        X = set(); cov = set()
        for c in sorted(COLS, key=lambda c: col_score(c, w[0], w[1])):
            if c["_cset"].isdisjoint(cov):
                X.add(c["rid"]); cov |= c["_cset"]
        return X

    def init_sol(w):
        return greedy_init(w) if no_lpinit else lp_init(w)

    def cust_to_col(X):
        d = {}
        for r in X:
            for i in COL[r]["seq"]: d[i] = r
        return d

    def log_pt(res):
        if res.get("feasible"):
            ctx.record(res["f1"], res["f2"])   # 带时间戳(收敛曲线用)

    # ---- C-1 贪心邻域修复(替代 solve_fixopt): 同邻域释放, 贪心选列 + 精确排程 ----
    def heur_fixopt(fixed_rids, Fset, w_cost, w_loss):
        """释放列(客户集⊆Fprime)中贪心选互斥列覆盖 Fprime, 未覆盖客户走备用;
        再用 ctx.evaluate(固定列∪贪心列)做精确网络流排程(排程与本文一致, 只选列变贪心)。
        返回 dict(feasible,f1,f2,newX) 与 solve_fixopt 同字段(简化)。"""
        free = [c for c in COLS if c["_cset"] <= Fset]
        free.sort(key=lambda c: col_score(c, w_cost, w_loss))
        covF = set(); sel = []
        for c in free:
            if c["_cset"].isdisjoint(covF):
                sel.append(c["rid"]); covF |= c["_cset"]
        X = set(fixed_rids) | set(sel)
        r = ctx.evaluate(X)                       # 精确排程(带缓存+记log)
        if r is None and getattr(ctx, "repair", False):
            r = ctx._repair_drop(X)               # 机队过载→贪心删列(仍纯启发式)
        if r is None:
            return dict(feasible=False)
        return dict(feasible=True, f1=r[0], f2=r[1], newX=X)

    def fixopt_improve(X0, eps, sf1=True, fsize=None, time_cap=None, w_pos=(1.0, 0.0)):
        """轮换邻域局部再优化。no_milp 时用 heur_fixopt(贪心选列), 否则 solve_fixopt(精确)。
        w_pos=(w_cost,w_loss): 仅 no_milp 贪心选列的评分权重(随 ε 位置在成本↔时效间插值)。"""
        fsz = fsize if fsize is not None else FSIZE
        best_X = set(X0); best = eng.evaluate(best_X)
        if not best.get("feasible"):
            best_X = set(); best = eng.evaluate(best_X)
            if not best.get("feasible"): return None
        log_pt(best)
        stall = 0
        while True:
            if time_cap and time.time() - time_cap[0] >= time_cap[1]: break
            if time.time() - t0 >= budget_s: break
            c2c = cust_to_col(best_X)
            F = set(random.sample(VILL, min(fsz, len(VILL))))
            Fp = set(F)
            for v in F:
                r = c2c.get(v)
                if r: Fp |= COL[r]["_cset"]
            fixed = [r for r in best_X if COL[r]["_cset"].isdisjoint(Fp)]
            if no_milp:
                res = heur_fixopt(fixed, Fp, w_pos[0], w_pos[1])
            else:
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
    X_c = init_sol((1.0, 0.0)); X_t = init_sol((0.0, 1.0))
    resC = fixopt_improve(X_c, 1e18, sf1=True,  fsize=FSIZE_END, time_cap=(time.time(), ecap), w_pos=(1.0, 0.0))
    resT = fixopt_improve(X_t, 1e18, sf1=False, fsize=FSIZE_END, time_cap=(time.time(), ecap), w_pos=(0.0, 1.0))
    algo_name = "Ours-Ablate[%s]" % (",".join(k for k in ("no_milp", "no_lpinit", "no_warm", "f_small") if ABL.get(k)) or "full")
    if resC is None or resT is None:
        return ctx.archive_front(), dict(algo=algo_name, seed=seed,
                                         time_s=round(time.time() - t0, 1), n_nd=len(ctx.archive_front()))
    f2_lo, f2_hi = resT[2], resC[2]
    if f2_lo > f2_hi: f2_lo, f2_hi = f2_hi, f2_lo

    # ---- ε-约束扫描(剩余预算) ----
    warm = set(resC[0])
    for i in range(NEPS):
        if time.time() - t0 >= budget_s: break
        eps = f2_hi - (f2_hi - f2_lo) * i / (NEPS - 1)
        rem = budget_s - (time.time() - t0)
        per = max(4.0, rem / max(1, NEPS - i))
        # C-1 贪心评分权重随 ε 位置插值: i 小(eps松)偏成本, i 大(eps紧)偏时效
        frac = i / max(1, NEPS - 1)
        w_pos = (1.0 - frac, frac)
        start = warm if not no_warm else init_sol((1.0 - frac, frac))   # C-3: 冷启
        res = fixopt_improve(start, eps, sf1=True, time_cap=(time.time(), per), w_pos=w_pos)
        if res and res[2] <= eps + 1e-6:
            warm = set(res[0])

    front = ctx.archive_front()
    info = dict(algo=algo_name, seed=seed, time_s=round(time.time() - t0, 1),
                n_eval=ctx.n_eval, n_nd=len(front))
    return front, info
