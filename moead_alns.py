#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
MOEA/D-ALNS (LP松弛初始解 + 列链意识修复) —— ALGORITHM_DESIGN.md。
解编码: X={选中任务列rid}(客户互不相交); y/f/z 由 Engine.evaluate(X) 修复(restricted MILP)。
初始化: LP松弛引导(每权重λ解集合划分LP→分布式优质初始种群)。
修复算子: 链意识修复(利用预计算后继显式建多轮复用链)。
用法: python moead_alns.py [data_m50] [代数] [权重数]
"""
import sys, io, time, random, json, os
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")
import algo_core
from collections import defaultdict

DIR    = sys.argv[1] if len(sys.argv) > 1 else "data_m50"
NGEN   = int(sys.argv[2]) if len(sys.argv) > 2 else 150
NW     = int(sys.argv[3]) if len(sys.argv) > 3 else 20
NEIGH  = 4
SEED   = 20260701
random.seed(SEED)

# ======================== 初始化引擎 ========================
eng = algo_core.Engine(DIR, tl_eval=15, verbose=True)
COL = eng.COL; COLS = eng.COLS; VILL = eng.VILL
cust_cols = eng.cust_cols; dpar = eng.dpar
for c in COLS:
    c["_cset"] = frozenset(c["seq"])

# 预计算链后继(fast_decode 需要)
eng.precompute_successors()
succs = eng.successors   # rid -> [(wait_min, rid')]

bk_by_v = {g["villages"][0]: g for g in eng.BACKUP["routes"] if len(g["villages"]) == 1}

# ======================== 工具函数 ========================
def X_covered(X):
    s = set()
    for r in X: s |= COL[r]["_cset"]
    return s

def can_add(X, r, covered):
    return COL[r]["_cset"].isdisjoint(covered)

_cache_milp={}
def ev(X):
    """MILP 精确评估(主引导评估器,有缓存)。fast_decode引导版已验证会排名倒置,不使用。"""
    key=frozenset(X)
    if key in _cache_milp: return _cache_milp[key]
    r=eng.evaluate(set(X))
    _cache_milp[key]=r
    return r

# ======================== 机队投资先行初始化 ========================
# 机队配置模板: {k: n_k} —— 基于成本分析 (K3固定200, K2固定150, 备用车单客户75)
# 保本门槛: K3需>2.7客户/日, K2需>2.0客户/日 → 需要充分链接才合算
KS_ORDER = sorted(eng.KS, key=lambda k: -dpar(k)["cost_fix"])  # 贵的先处理

def _chain_potential_proxy(c, covered):
    """快速估算列c的链潜力(不实际建链): 覆盖新客户数 + 可衔接后继数折扣。"""
    n_new = len(c["_cset"] - covered)
    n_succ = sum(1 for r2 in eng.succ_set.get(c["rid"], frozenset())
                 if COL[r2]["_cset"].isdisjoint(covered | c["_cset"]))
    return n_new * (1.0 + 0.25 * min(n_succ, 8))

def invest_build_X(fleet_config):
    """
    机队投资先行: 给定机队配置 {k: n_k}, 为每架无人机贪心建最长链,
    再补齐剩余客户. 返回 X(选中列集合).
    不同于普通贪心 — 先承诺机队,再填满, 确保固定成本被充分摊销.
    """
    X = set(); covered = set()
    for k in KS_ORDER:
        n_k = fleet_config.get(k, 0)
        for _ in range(n_k):
            # 找最高链潜力种子(只扫该机型的列)
            best_r = None; best_pot = -1.0
            for c in COLS:
                if c["k"] != k or not can_add(X, c["rid"], covered): continue
                pot = _chain_potential_proxy(c, covered)
                if pot > best_pot: best_pot = pot; best_r = c["rid"]
            if best_r is None: continue
            chain, chain_cov = _build_chain(best_r, covered, max_depth=8)
            for r in chain: X.add(r); covered |= COL[r]["_cset"]
    # 补齐剩余客户(单列贪心)
    for v in VILL:
        if v in covered: continue
        opts = [r for r in cust_cols[v] if can_add(X, r, covered)]
        if not opts: continue
        best = max(opts, key=lambda r: col_score(r, (0.5, 0.5)))
        X.add(best); covered |= COL[best]["_cset"]
    return X

# 机队模板列表: 覆盖 fix_total 从低到高的范围
# 每模板 {K1:n1, K2:n2, K3:n3}
FLEET_TEMPLATES = [
    {"K1":0,"K2":0,"K3":1},  # fix=200
    {"K1":0,"K2":0,"K3":2},  # fix=400
    {"K1":0,"K2":1,"K3":1},  # fix=350
    {"K1":0,"K2":1,"K3":2},  # fix=550 ← Gurobi选择
    {"K1":0,"K2":2,"K3":1},  # fix=500
    {"K1":0,"K2":0,"K3":3},  # fix=600
    {"K1":0,"K2":2,"K3":2},  # fix=700
    {"K1":0,"K2":1,"K3":3},  # fix=750
    {"K1":0,"K2":3,"K3":1},  # fix=650
]

# ======================== 权重向量 + 邻域 ========================
weights = [(round(i / (NW - 1), 4), round(1 - i / (NW - 1), 4)) for i in range(NW)]
def wdist(a, b): return abs(a[0] - b[0])
neigh_idx = [sorted(range(NW), key=lambda j: wdist(weights[i], weights[j]))[:NEIGH] for i in range(NW)]

# ======================== 归一化 + Tchebycheff ========================
z_ideal = [float("inf"), float("inf")]
z_nadir = [-float("inf"), -float("inf")]

def upd_z(f1, f2):
    z_ideal[0] = min(z_ideal[0], f1); z_ideal[1] = min(z_ideal[1], f2)
    z_nadir[0] = max(z_nadir[0], f1); z_nadir[1] = max(z_nadir[1], f2)

def tche(f1, f2, w):
    d0 = (z_nadir[0] - z_ideal[0]) or 1e-6
    d1 = (z_nadir[1] - z_ideal[1]) or 1e-6
    return max(w[0] * abs(f1 - z_ideal[0]) / d0, w[1] * abs(f2 - z_ideal[1]) / d1)

# ======================== Pareto 档案 ========================
archive = []

def dominated(a, b):
    return b[0] <= a[0] + 1e-9 and b[1] <= a[1] + 1e-9 and (b[0] < a[0] - 1e-9 or b[1] < a[1] - 1e-9)

def add_archive(f1, f2, X):
    global archive
    cand = (f1, f2, frozenset(X))
    if any(dominated(cand, e) for e in archive): return False
    archive = [e for e in archive if not dominated(e, cand)]
    if not any(abs(e[0] - f1) < 1e-6 and abs(e[1] - f2) < 1e-6 for e in archive):
        archive.append(cand); return True
    return False

# ======================== LP 松弛引导初始解 ========================
def lp_guided_X(w):
    """LP松弛→按x*降序贪心选列(互不相交)+补齐未覆盖→优质初始解。"""
    xstar = eng.lp_relax(w, tl=20)
    if xstar is None:
        xstar = {}    # 降级:空dict→按下面均匀分数贪心

    # LP值高的列优先(捕获摊销合算的列)
    sorted_cols = sorted(COLS, key=lambda c: -xstar.get(c["rid"], 0.0))
    X = set(); covered = set()
    for c in sorted_cols:
        if can_add(X, c["rid"], covered):
            X.add(c["rid"]); covered |= c["_cset"]
    return X

# ======================== 列单列性价比(ALNS通用) ========================
def col_score(r, w):
    c = COL[r]; p = dpar(c["k"])
    fly = p["cost_fly_km"] * c["D"] + p["cost_op"]
    # 节省备用车成本 - 飞行成本(不算固定,让链意识算子统一处理)
    bk_save = sum(bk_by_v[i]["cost_aux"] for i in c["seq"] if i in bk_by_v)
    loss = sum(c["xi"].values())
    return bk_save - w[0] * fly * 0.01 - w[1] * loss * 0.1

# ======================== 破坏算子 ========================
def destroy_random(X, k):
    X = set(X)
    rm = random.sample(list(X), min(k, len(X)))
    for r in rm: X.discard(r)
    return X

def destroy_worst(X, k, w):
    """移除对当前权重性价比最差的列"""
    X = set(X)
    rm = sorted(X, key=lambda r: col_score(r, w))[:k]  # 最低分
    for r in rm: X.discard(r)
    return X

def destroy_related(X, k):
    """Shaw风格: 移除与随机种子起飞站相同的相关列"""
    X = set(X)
    if not X: return X
    seed = random.choice(list(X))
    sl = COL[seed]["sL"]
    ordered = sorted(X, key=lambda r: (0 if COL[r]["sL"] == sl else 1, random.random()))
    for r in ordered[:k]: X.discard(r)
    return X

# ======================== 修复算子 ========================

def _build_chain(seed_rid, covered, max_depth=6):
    """从seed_rid出发沿后继链贪心延伸，返回(链rid列表, 新覆盖客户集)。
    等待上限 120 min：ALNS 算子用，避免跨站后继集过大导致性能崩溃。"""
    chain = [seed_rid]
    cov = set(COL[seed_rid]["_cset"])
    cur = seed_rid
    for _ in range(max_depth - 1):
        best_r = None; best_score = -1e18
        for wait, r2 in succs.get(cur, []):
            if wait > 120: break   # 等待上限 120 min
            if COL[r2]["_cset"].isdisjoint(covered | cov):
                s = col_score(r2, (0.5, 0.5))
                if s > best_score:
                    best_score = s; best_r = r2
        if best_r is None: break
        chain.append(best_r)
        cov |= COL[best_r]["_cset"]
        cur = best_r
    return chain, cov

def repair_chain(X, w):
    """链意识修复: 优先插入可串成多轮复用链的列组合,再补单列。"""
    X = set(X); covered = X_covered(X)
    uncov = [v for v in VILL if v not in covered]
    if not uncov: return X

    # 找所有可行种子列(能覆盖uncov中至少一个客户,且不与covered冲突)
    seeds = []
    for v in uncov:
        for r in cust_cols[v]:
            if can_add(X, r, covered): seeds.append(r)
    seeds = list(set(seeds))

    # 为每个种子评估链价值(链节省 vs 固定成本)
    chain_candidates = []
    for r in seeds:
        chain, chain_cov = _build_chain(r, covered)
        k = COL[r]["k"]
        fix = dpar(k)["cost_fix"]
        bk_save = sum(bk_by_v[i]["cost_aux"] for i in chain_cov if i in bk_by_v and i not in covered)
        fly_cost = sum(dpar(COL[c]["k"])["cost_fly_km"]*COL[c]["D"] + dpar(COL[c]["k"])["cost_op"] for c in chain)
        net = bk_save - fly_cost - fix / max(1, len(chain))   # 估算净收益
        chain_candidates.append((net, chain, chain_cov))

    # 按净收益降序插入链(互不相交)
    chain_candidates.sort(reverse=True)
    inserted_rids = set()
    for net, chain, chain_cov in chain_candidates:
        if net < -50: break   # 净亏损超阈值则停
        if not chain_cov.isdisjoint(covered): continue  # 与已覆盖冲突
        if any(r in inserted_rids for r in chain): continue
        for r in chain:
            X.add(r); covered |= COL[r]["_cset"]; inserted_rids.add(r)

    # 补齐仍未覆盖的客户(单列贪心)
    for v in VILL:
        if v in covered: continue
        opts = [r for r in cust_cols[v] if can_add(X, r, covered)]
        if not opts: continue
        best = max(opts, key=lambda r: col_score(r, w))
        X.add(best); covered |= COL[best]["_cset"]
    return X

def repair_greedy(X, w):
    """单列贪心修复(原有,作兜底)"""
    X = set(X); covered = X_covered(X)
    cands = sorted(COLS, key=lambda c: -col_score(c["rid"], w))
    for c in cands:
        if can_add(X, c["rid"], covered):
            X.add(c["rid"]); covered |= c["_cset"]
    return X

def repair_coverage(X, w):
    """优先覆盖未覆盖客户,选最便宜可行列"""
    X = set(X); covered = X_covered(X)
    for v in VILL:
        if v in covered: continue
        opts = [r for r in cust_cols[v] if can_add(X, r, covered)]
        if not opts: continue
        best = min(opts, key=lambda r: dpar(COL[r]["k"])["cost_fly_km"] * COL[r]["D"])
        X.add(best); covered |= COL[best]["_cset"]
    return X

destroys = [destroy_random, destroy_worst, destroy_related]
repairs  = [repair_chain, repair_greedy, repair_coverage]
dw = [1.0] * len(destroys)
rw = [1.0] * len(repairs)

def pick(ws):
    tot = sum(ws); x = random.random() * tot; a = 0
    for i, wv in enumerate(ws):
        a += wv
        if x <= a: return i
    return len(ws) - 1

# ======================== 初始化种群(LP引导 + 机队模板 取最优) ========================
t0 = time.time()
pop = []; pf = []
print("正在初始化 %d 个子问题(LP引导 + %d个机队模板)..." % (NW, len(FLEET_TEMPLATES)))

# 预先评估所有机队模板(共用缓存)
print("  预评估机队模板...")
fleet_best = {}   # fleet_idx -> (f1,f2,X)
for fi, ft in enumerate(FLEET_TEMPLATES):
    X_ft = invest_build_X(ft)
    r_ft = ev(X_ft)
    if r_ft.get("feasible"):
        fleet_best[fi] = (r_ft["f1"], r_ft["f2"], X_ft)
        upd_z(r_ft["f1"], r_ft["f2"]); add_archive(r_ft["f1"], r_ft["f2"], X_ft)
print("  模板评估完 %.1fs 档案%d" % (time.time()-t0, len(archive)))

for i, w in enumerate(weights):
    # 方案1: LP 松弛引导
    X_lp = lp_guided_X(w)
    r_lp = ev(X_lp)
    if not r_lp.get("feasible"):
        X_lp = repair_coverage(set(), w); r_lp = ev(X_lp)
    # 方案2: 最优机队模板(按当前权重λ标量化选最优模板)
    best_X_ft = X_lp; best_r_ft = r_lp
    for fi, (f1_ft, f2_ft, X_ft) in fleet_best.items():
        # 注意: 此时z_ideal/z_nadir已由模板评估初步建立
        if tche(f1_ft, f2_ft, w) < tche(best_r_ft["f1"], best_r_ft["f2"], w):
            best_X_ft = X_ft; best_r_ft = {"f1":f1_ft,"f2":f2_ft,"feasible":True}
    # 取两方案中标量化更好的
    if r_lp.get("feasible") and tche(r_lp["f1"],r_lp["f2"],w) <= tche(best_r_ft["f1"],best_r_ft["f2"],w):
        X_init = X_lp; r_init = r_lp
    else:
        X_init = best_X_ft; r_init = best_r_ft
    pop.append(X_init); pf.append((r_init["f1"], r_init["f2"]))
    upd_z(r_init["f1"], r_init["f2"]); add_archive(r_init["f1"], r_init["f2"], X_init)

t_init = time.time() - t0
print("初始化完成 %.1fs 档案%d 理想点(%.1f,%.2f) nadir(%.1f,%.2f)" % (
    t_init, len(archive), z_ideal[0], z_ideal[1], z_nadir[0], z_nadir[1]))
print("初始 min_f1=%.1f min_f2=%.3f" % (min(e[0] for e in archive), min(e[1] for e in archive)))

# ======================== MOEA/D 主循环 ========================
for gen in range(NGEN):
    improved = 0
    for i in range(NW):
        w = weights[i]; X = pop[i]
        di = pick(dw); ri = pick(rw)
        k = random.randint(1, max(1, len(X) // 3 + 1))
        Xd = destroys[di](X, k, w) if di == 1 else destroys[di](X, k)
        Xr = repairs[ri](Xd, w)
        r = ev(Xr)
        if not r["feasible"]: continue
        f1, f2 = r["f1"], r["f2"]; upd_z(f1, f2)
        got = add_archive(f1, f2, Xr)
        rep = 0
        for j in neigh_idx[i]:
            fj = pf[j]
            if tche(f1, f2, weights[j]) < tche(fj[0], fj[1], weights[j]) - 1e-9:
                pop[j] = Xr; pf[j] = (f1, f2); rep += 1
        if rep > 0 or got:
            improved += 1; dw[di] += 0.3; rw[ri] += 0.3
    dw[:] = [0.7 * x + 0.3 for x in dw]
    rw[:] = [0.7 * x + 0.3 for x in rw]
    if gen % 5 == 0 or gen == NGEN - 1:
        print("gen%2d 档案%d 改善%d min_f1=%.1f min_f2=%.2f 耗时%.1fs" % (
            gen, len(archive), improved, min(e[0] for e in archive), min(e[1] for e in archive), time.time() - t0))

# ======================== 最终: 整理 Pareto 档案 ========================
nd_ex=[p for p in archive if not any(
    (q[0]<=p[0]+1e-9 and q[1]<=p[1]-1e-9) or (q[0]<=p[0]-1e-9 and q[1]<=p[1]+1e-6)
    for q in archive if q is not p)]
front=sorted([(round(e[0],1),round(e[1],3)) for e in nd_ex])
print("\n=== MOEA/D-ALNS(MILP引导+LP+链修复+机队模板) Pareto 档案 (%d点) ===" % len(front))
for f1,f2 in front: print("  f1=%.1f f2=%.3f"%(f1,f2))
print("\n[Gurobi M50 参考] min_f1=1698.3 min_f2=94.521 (36.4s)")
print("[本算法]          min_f1=%.1f  min_f2=%.3f  gap=%.1f%%  (%.1fs, MILP评估%d次)"%(
    min(e[0] for e in nd_ex) if nd_ex else -1,
    min(e[1] for e in nd_ex) if nd_ex else -1,
    (min(e[0] for e in nd_ex)/1698.3-1)*100 if nd_ex else -1,
    time.time()-t0,len(_cache_milp)))
res={"instance":DIR,"n_pareto":len(front),"pareto":front,
     "time_s":round(time.time()-t0,1),"n_milp_eval":len(_cache_milp)}
out = os.path.join(os.path.dirname(__file__), DIR, "moead_alns_result.json")
json.dump(res, open(out, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
print("结果存 %s" % out)
