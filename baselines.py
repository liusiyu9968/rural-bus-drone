#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
baselines.py —— A 组三个对比算法, 全部返回 (front, info):
  - sms_emoa(ctx, seed, budget_s)   : pymoo SMS-EMOA(HV 贡献选择)
  - nsga3(ctx, seed, budget_s)      : pymoo NSGA-III(参考方向分解)
  - pareto_alns(ctx, seed, budget_s): 多目标 ALNS(复用 moead_alns 算子, 无 MILP 修复)

三者共用 ab_common.Ctx 的解码器 + 真实 evaluate() 门(带日志)。
Pareto 档案统一从 ctx.log 提取(archive_front), 保证对比只反映搜索策略差异。
"""
import time, random
import numpy as np
import ab_common

# pymoo
from pymoo.core.problem import Problem
from pymoo.core.sampling import Sampling
from pymoo.algorithms.moo.sms import SMSEMOA
from pymoo.algorithms.moo.nsga3 import NSGA3
from pymoo.operators.sampling.rnd import FloatRandomSampling
from pymoo.operators.crossover.sbx import SBX
from pymoo.operators.mutation.pm import PM
from pymoo.util.ref_dirs import get_reference_directions
from pymoo.optimize import minimize
from pymoo.termination.max_time import TimeBasedTermination


# ------------------------------------------------------------------ #
# 贪心覆盖 warm start (公平性): 与 Pareto-ALNS(r_cover) / 本文(lp_init) 初始化对齐。
# 关键: 直接复刻 ab_common.decode 的循环(自然村序), 边贪心选列边记录选择索引 j,
# 令 sel=(j+0.5)/len(feas), 保证 decode(genes) 精确复现该贪心覆盖解。
# ------------------------------------------------------------------ #
def _greedy_warm_genes(ctx, w0, w1):
    """产出长度 2n 的基因, decode() 精确复现"按 (w0*fly + w1*loss) 最小选列"的贪心覆盖解。
    优先度键设为自然村序降序 -> decode 按 i=0,1,...,n-1 处理, 与本函数循环一致。"""
    n = ctx.n
    COL = ctx.COL
    dpar = ctx.eng.dpar
    genes = np.empty(2 * n)
    for i in range(n):
        genes[i] = (n - i) / n   # 降序 -> order = 自然村序

    def score(r):
        c = COL[r]; p = dpar(c["k"])
        fly = p["cost_fly_km"] * c["D"]
        loss = sum(c["xi"].values())
        return w0 * fly * 0.01 + w1 * loss * 0.1   # 缩放同 Pareto-ALNS col_score 量级

    covered = set()
    for i in range(n):
        v = ctx.VILL[i]
        cand = ctx._cand[v]
        feas = [r for r in cand if COL[r]["_cset"].isdisjoint(covered)] if v not in covered else []
        if not feas:
            genes[n + i] = 0.5   # 已覆盖/无可行 -> decode 会跳过, 值无关
            continue
        r = min(feas, key=score)
        genes[n + i] = (feas.index(r) + 0.5) / len(feas)
        covered |= COL[r]["_cset"]
    return genes


class WarmSampling(Sampling):
    """初始种群 = n_warm 个贪心覆盖解(权重扫描, 确定性) + 其余随机填充。
    模仿 Pareto-ALNS 对每个权重贪心播种, 但保留随机个体维持多样性。"""
    def __init__(self, ctx, n_warm=12):
        super().__init__()
        self.ctx = ctx
        self.n_warm = n_warm

    def _do(self, problem, n_samples, **kwargs):
        n = self.ctx.n
        X = np.random.random((n_samples, 2 * n))   # 随机填充(pymoo 已按 seed 播种 numpy)
        nw = min(self.n_warm, n_samples)
        for w in range(nw):
            a = w / max(1, nw - 1)                  # 0 -> 纯 fly成本端; 1 -> 纯损失端
            X[w] = _greedy_warm_genes(self.ctx, 1.0 - a, a)
        return X


# ------------------------------------------------------------------ #
class _ColSelProblem(Problem):
    """优先级键编码的双目标问题: n_var=2n, 目标 = ctx.eval_genes。"""
    def __init__(self, ctx):
        self.ctx = ctx
        super().__init__(n_var=2 * ctx.n, n_obj=2, n_ieq_constr=0,
                         xl=0.0, xu=1.0)

    def _evaluate(self, X, out, *args, **kwargs):
        F = np.empty((X.shape[0], 2))
        for i in range(X.shape[0]):
            f1, f2 = self.ctx.eval_genes(X[i])
            F[i, 0] = f1
            F[i, 1] = f2
        out["F"] = F


def _fmt(sec):
    return time.strftime("%H:%M:%S", time.gmtime(max(1, int(sec))))


def _run_pymoo(algo, ctx, seed, budget_s, name):
    ctx.reset_log()
    prob = _ColSelProblem(ctx)
    t0 = time.time()
    minimize(prob, algo,
             termination=TimeBasedTermination(max_time=_fmt(budget_s)),
             seed=seed, verbose=False)
    front = ctx.archive_front()
    info = dict(algo=name, seed=seed, time_s=round(time.time() - t0, 1),
                n_eval=ctx.n_eval, n_cached=ctx.n_cached, n_nd=len(front))
    return front, info


# ------------------------------------------------------------------ #
def sms_emoa(ctx, seed, budget_s, pop=40):
    algo = SMSEMOA(
        pop_size=pop,
        sampling=WarmSampling(ctx, n_warm=min(12, pop // 3)),
        crossover=SBX(prob=0.9, eta=15),
        mutation=PM(eta=20),
    )
    return _run_pymoo(algo, ctx, seed, budget_s, "SMS-EMOA")


def nsga3(ctx, seed, budget_s, pop=40):
    # 双目标: 用 das-dennis 参考方向(n_partitions 决定点数)
    ref_dirs = get_reference_directions("das-dennis", 2, n_partitions=pop - 1)
    algo = NSGA3(
        pop_size=pop,
        ref_dirs=ref_dirs,
        sampling=WarmSampling(ctx, n_warm=min(12, pop // 3)),
        crossover=SBX(prob=0.9, eta=15),
        mutation=PM(eta=20),
    )
    return _run_pymoo(algo, ctx, seed, budget_s, "NSGA-III")


# ================================================================== #
# Pareto-ALNS —— 多目标 ALNS, 复用 moead_alns 风格算子, 无 restricted-MILP 修复。
# 单标量化随权重轮换驱动搜索, Pareto 外部档案收集所有非支配解。
# ================================================================== #
def pareto_alns(ctx, seed, budget_s, NW=20):
    random.seed(seed)
    np.random.seed(seed)
    ctx.reset_log()
    eng = ctx.eng
    COL = ctx.COL; COLS = ctx.COLS; VILL = ctx.VILL
    cust_cols = ctx.cust_cols; dpar = eng.dpar
    succs = eng.successors
    bk_by_v = {g["villages"][0]: g for g in eng.BACKUP["routes"] if len(g["villages"]) == 1}
    t0 = time.time()

    def _eval(X):
        """评估; infeasible 时(开启修复则)走与 pymoo 基线同一的贪心删列修复。"""
        r = ctx.evaluate(X)
        if r is None and getattr(ctx, "repair", False):
            r = ctx._repair_drop(X)
        return r

    def X_cov(X):
        s = set()
        for r in X: s |= COL[r]["_cset"]
        return s

    def can_add(r, cov):
        return COL[r]["_cset"].isdisjoint(cov)

    def col_score(r, w):
        c = COL[r]; p = dpar(c["k"])
        fly = p["cost_fly_km"] * c["D"] + p["cost_op"]
        bk_save = sum(bk_by_v[i]["cost_aux"] for i in c["seq"] if i in bk_by_v)
        loss = sum(c["xi"].values())
        return bk_save - w[0] * fly * 0.01 - w[1] * loss * 0.1

    # ---- 破坏算子 ----
    def d_random(X, k, w):
        X = set(X)
        for r in random.sample(list(X), min(k, len(X))): X.discard(r)
        return X

    def d_worst(X, k, w):
        X = set(X)
        for r in sorted(X, key=lambda r: col_score(r, w))[:k]: X.discard(r)
        return X

    def d_related(X, k, w):
        X = set(X)
        if not X: return X
        sl = COL[random.choice(list(X))]["sL"]
        order = sorted(X, key=lambda r: (0 if COL[r]["sL"] == sl else 1, random.random()))
        for r in order[:k]: X.discard(r)
        return X

    # ---- 链修复(利用后继, 无 MILP) ----
    def build_chain(seed_rid, cov, max_depth=6):
        chain = [seed_rid]; c = set(COL[seed_rid]["_cset"]); cur = seed_rid
        for _ in range(max_depth - 1):
            best_r = None; best_s = -1e18
            for wait, r2 in succs.get(cur, []):
                if wait > 120: break
                if COL[r2]["_cset"].isdisjoint(cov | c):
                    s = col_score(r2, (0.5, 0.5))
                    if s > best_s: best_s = s; best_r = r2
            if best_r is None: break
            chain.append(best_r); c |= COL[best_r]["_cset"]; cur = best_r
        return chain, c

    def r_chain(X, w):
        X = set(X); cov = X_cov(X)
        uncov = [v for v in VILL if v not in cov]
        if not uncov: return X
        seeds = list({r for v in uncov for r in cust_cols[v] if can_add(r, cov)})
        cands = []
        for r in seeds:
            ch, cc = build_chain(r, cov)
            k = COL[r]["k"]; fix = dpar(k)["cost_fix"]
            bk_save = sum(bk_by_v[i]["cost_aux"] for i in cc if i in bk_by_v and i not in cov)
            fly = sum(dpar(COL[c]["k"])["cost_fly_km"] * COL[c]["D"] + dpar(COL[c]["k"])["cost_op"] for c in ch)
            cands.append((bk_save - fly - fix / max(1, len(ch)), ch, cc))
        cands.sort(key=lambda z: -z[0])
        ins = set()
        for net, ch, cc in cands:
            if net < -50: break
            if not cc.isdisjoint(cov): continue
            if any(r in ins for r in ch): continue
            for r in ch: X.add(r); cov |= COL[r]["_cset"]; ins.add(r)
        for v in VILL:
            if v in cov: continue
            opts = [r for r in cust_cols[v] if can_add(r, cov)]
            if not opts: continue
            b = max(opts, key=lambda r: col_score(r, w))
            X.add(b); cov |= COL[b]["_cset"]
        return X

    def r_greedy(X, w):
        X = set(X); cov = X_cov(X)
        for c in sorted(COLS, key=lambda c: -col_score(c["rid"], w)):
            if can_add(c["rid"], cov): X.add(c["rid"]); cov |= c["_cset"]
        return X

    def r_cover(X, w):
        X = set(X); cov = X_cov(X)
        for v in VILL:
            if v in cov: continue
            opts = [r for r in cust_cols[v] if can_add(r, cov)]
            if not opts: continue
            b = min(opts, key=lambda r: dpar(COL[r]["k"])["cost_fly_km"] * COL[r]["D"])
            X.add(b); cov |= COL[b]["_cset"]
        return X

    destroys = [d_random, d_worst, d_related]
    repairs = [r_chain, r_greedy, r_cover]
    dw = [1.0] * 3; rw = [1.0] * 3

    def pick(ws):
        x = random.random() * sum(ws); a = 0
        for i, v in enumerate(ws):
            a += v
            if x <= a: return i
        return len(ws) - 1

    # ---- 权重 + Tchebycheff ----
    weights = [(round(i / (NW - 1), 4), round(1 - i / (NW - 1), 4)) for i in range(NW)]
    z_id = [float("inf"), float("inf")]; z_na = [-float("inf"), -float("inf")]

    def upd_z(f1, f2):
        z_id[0] = min(z_id[0], f1); z_id[1] = min(z_id[1], f2)
        z_na[0] = max(z_na[0], f1); z_na[1] = max(z_na[1], f2)

    def tche(f1, f2, w):
        d0 = (z_na[0] - z_id[0]) or 1e-6; d1 = (z_na[1] - z_id[1]) or 1e-6
        return max(w[0] * abs(f1 - z_id[0]) / d0, w[1] * abs(f2 - z_id[1]) / d1)

    # ---- 初始种群: 每权重一个贪心覆盖解 ----
    pop = []; pf = []
    for w in weights:
        X = r_cover(set(), w)
        r = _eval(X)
        if r is None:
            X = r_greedy(set(), w); r = _eval(X)
        if r is None:
            X = frozenset(); r = ctx.evaluate(X)
        pop.append(set(X)); pf.append(r); upd_z(*r)

    NEIGH = 4
    nb = [sorted(range(NW), key=lambda j: abs(weights[i][0] - weights[j][0]))[:NEIGH] for i in range(NW)]

    # ---- 主循环(按 wall-clock) ----
    while time.time() - t0 < budget_s:
        for i in range(NW):
            if time.time() - t0 >= budget_s: break
            w = weights[i]; X = pop[i]
            di = pick(dw); ri = pick(rw)
            k = random.randint(1, max(1, len(X) // 3 + 1))
            Xd = destroys[di](X, k, w)
            Xr = repairs[ri](Xd, w)
            r = _eval(Xr)
            if r is None: continue
            f1, f2 = r; upd_z(f1, f2)
            rep = 0
            for j in nb[i]:
                if tche(f1, f2, weights[j]) < tche(pf[j][0], pf[j][1], weights[j]) - 1e-9:
                    pop[j] = set(Xr); pf[j] = (f1, f2); rep += 1
            if rep:
                dw[di] += 0.3; rw[ri] += 0.3
        dw[:] = [0.7 * x + 0.3 for x in dw]
        rw[:] = [0.7 * x + 0.3 for x in rw]

    front = ctx.archive_front()
    info = dict(algo="Pareto-ALNS", seed=seed, time_s=round(time.time() - t0, 1),
                n_eval=ctx.n_eval, n_cached=ctx.n_cached, n_nd=len(front))
    return front, info


ALGOS = {"SMS-EMOA": sms_emoa, "NSGA-III": nsga3, "Pareto-ALNS": pareto_alns}
