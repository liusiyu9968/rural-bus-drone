#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
ab_common.py —— A 组算法对比的共享基础设施。

所有对比算法(SMS-EMOA / NSGA-III / Pareto-ALNS)与本文算法共用:
  1. 同一解编码: 优先级键 decoder(每客户 2 基因: 优先级 + 列选择)→ 互斥任务列集合 X
  2. 同一 fitness 门: ctx.evaluate(X) 真实 Gurobi 网络流修复(带缓存),
     每次 feasible 评估都记进 ctx.log —— 所有算法用完全相同的方式提取 Pareto 档案。
  3. 同一指标: 归一化 HV / IGD / Spread(锚点: 理想点=M50精确前沿, nadir=全备用)。

这样对比只反映"搜索策略"差异(本文的 restricted-MILP 修复 + 任务列结构红利),
而非评估器/编码/预算的不公平。
"""
import os, json, math, time
import algo_core

# ------------------------------------------------------------------ #
class Ctx:
    """一个实例的对比上下文: 引擎 + 解码器 + 评估门(带日志) + 指标锚点。"""
    def __init__(self, dirname, nearK=None, tl_eval=20, verbose=False):
        self.dirname = dirname
        eng = algo_core.Engine(dirname, tl_eval=tl_eval, verbose=verbose, nearK=nearK)
        for c in eng.COLS:
            c["_cset"] = frozenset(c["seq"])
        eng.precompute_successors()
        self.eng = eng
        self.VILL = eng.VILL
        self.COL = eng.COL
        self.COLS = eng.COLS
        self.cust_cols = eng.cust_cols          # v -> [rid,...] 覆盖 v 的列
        self.n = len(self.VILL)
        self.vidx = {v: i for i, v in enumerate(self.VILL)}
        # 每客户的候选列按 rid 排序(确定性), 供 selection-gene 索引
        self._cand = {v: sorted(self.cust_cols.get(v, [])) for v in self.VILL}
        self._eval_cache = {}
        self.log = []                            # [(f1,f2), ...] 所有 feasible 评估
        self.n_eval = 0
        self.n_cached = 0
        self.repair = False                      # 贪心机队修复开关(默认关, 不改已跑结果)
        # ---- 指标锚点 ----
        self._load_anchors()

    # -------------------------------------------------------------- #
    def _load_anchors(self):
        """理想点 = M50 精确前沿的各目标最小; nadir = 全备用(无人机全不用)。"""
        # nadir: 全备用
        r0 = self.eng.evaluate(set())
        self.nadir = (r0["f1"], r0["f2"])
        # 精确前沿(若有 compare_exact_result.json)
        self.exact_front = None
        p = os.path.join(self.dirname, "compare_exact_result.json")
        if os.path.exists(p):
            d = json.load(open(p, encoding="utf-8"))
            ef = [(f1, f2) for _, f1, f2 in d["eps_exact"] if f1 is not None]
            self.exact_front = _nd(ef)
        if self.exact_front:
            self.ideal = (min(f for f, _ in self.exact_front),
                          min(f for _, f in self.exact_front))
        else:
            # 无精确前沿(大规模): 优先用 union 参考前沿, 否则 fallback 到 fixopt 前沿
            self.ideal = None
            pr = os.path.join(self.dirname, "reference_front.json")
            pf = os.path.join(self.dirname, "moead_fixopt_result.json")
            if os.path.exists(pr):
                d = json.load(open(pr, encoding="utf-8"))
                fr = _nd([(f1, f2) for f1, f2 in d["front"]])
                self.exact_front = fr
                self.ideal = (min(f for f, _ in fr), min(f for _, f in fr))
            elif os.path.exists(pf):
                d = json.load(open(pf, encoding="utf-8"))
                fr = _nd([(f1, f2) for f1, f2 in d["pareto"]])
                self.exact_front = fr
                self.ideal = (min(f for f, _ in fr), min(f for _, f in fr))

    # -------------------------------------------------------------- #
    def reset_log(self):
        # 播种"全备用"保底可行解(无人机全不用): 对所有算法一视同仁, 在共享
        # harness 中统一施加, 保证任何规模下每个档案至少含此平凡可行点。
        # 它是 min-f1 极端角点(最便宜的纯传统渠道方案), 本身即合法 Pareto 点;
        # 更优点会在 _nd 去支配时剔除它 => 小/中规模结果不变; 大规模基线档案
        # 从"空集(0 点)"变为"塌缩到全备用这一平凡点(1 点)", 消除公平性质疑。
        self.log = [self.nadir]
        self.log_t = [0.0]        # 与 log 同步的 wall-clock 时间戳(供收敛曲线)
        self.n_eval = 0
        self.n_cached = 0
        self._t0 = time.time()

    def record(self, f1, f2):
        """记一个可行点到档案 + 时间戳(所有算法统一入口, 保 log 与 log_t 同步)。"""
        self.log.append((f1, f2))
        self.log_t.append(time.time() - getattr(self, "_t0", time.time()))

    # -------------------------------------------------------------- #
    def decode(self, genes):
        """优先级键解码 → 互斥任务列集合 X。
        genes 长度 2n: 前 n = 优先级(降序服务), 后 n = 列选择(索引候选)。
        返回 frozenset(rid)。"""
        n = self.n
        pri = genes[:n]
        sel = genes[n:]
        order = sorted(range(n), key=lambda i: -pri[i])
        X = set()
        covered = set()
        COL = self.COL
        for i in order:
            v = self.VILL[i]
            if v in covered:
                continue
            cand = self._cand[v]
            if not cand:
                continue
            # 只保留与当前覆盖互斥的候选
            feas = [r for r in cand if COL[r]["_cset"].isdisjoint(covered)]
            if not feas:
                continue
            j = min(int(sel[i] * len(feas)), len(feas) - 1)
            r = feas[j]
            X.add(r)
            covered |= COL[r]["_cset"]
        return frozenset(X)

    # -------------------------------------------------------------- #
    def evaluate(self, X):
        """真实 evaluate(X)(带缓存)。每次 feasible 记入 log。返回 (f1,f2) 或 None。"""
        key = frozenset(X)
        if key in self._eval_cache:
            self.n_cached += 1
            return self._eval_cache[key]
        self.n_eval += 1
        r = self.eng.evaluate(set(key))
        if r.get("feasible"):
            out = (r["f1"], r["f2"])
            self.record(out[0], out[1])
        else:
            out = None
        self._eval_cache[key] = out
        return out

    def _repair_drop(self, X, max_evals=10):
        """轻量贪心机队修复(纯启发式, 无MILP联合优化): X 因选列过多而 infeasible
        时, 按列价值(服务总需求量)降序保留、指数减半丢弃低价值列, 重评估至可行。
        每次可行评估经 self.evaluate 自动记入 log(与其它算法同一档案口径)。
        max_evals 限制 MILP 调用次数控成本(减半策略 ~log|X| 次即够)。
        明显弱于本文 solve_fixopt 的"联合精确选列+排机队+备用"。返回 (f1,f2) 或 None。"""
        X = list(X)
        if not X:
            return None
        COL = self.COL
        X.sort(key=lambda r: COL[r]["q_d"] + COL[r]["q_u"] + COL[r]["q_a"], reverse=True)
        keep = len(X)
        best = None
        evals = 0
        while keep >= 1 and evals < max_evals:
            r = self.evaluate(set(X[:keep]))   # 走缓存+记log
            evals += 1
            if r is not None:
                best = r
                break
            keep //= 2
        return best

    def eval_genes(self, genes):
        """解码 + 评估。infeasible → (开启修复则先贪心删列修复;) 否则 nadir 上方坏点。"""
        X = self.decode(genes)
        r = self.evaluate(X)
        if r is None and getattr(self, "repair", False):
            r = self._repair_drop(X)
        if r is None:
            return (self.nadir[0] * 1.5, self.nadir[1] * 1.5)
        return r

    # -------------------------------------------------------------- #
    def archive_front(self):
        """从 log 提取非支配前沿(所有算法统一用此法)。"""
        return _nd(self.log)


# ================================================================== #
# 指标(归一化到理想点/nadir, 全实例可比)
# ================================================================== #
def _dom(a, b):
    """a 被 b 支配?"""
    return b[0] <= a[0] + 1e-9 and b[1] <= a[1] + 1e-9 and (b[0] < a[0] - 1e-9 or b[1] < a[1] - 1e-9)

def _nd(pts):
    """非支配前沿(去重, 按 f1 升序)。"""
    if not pts:
        return []
    uniq = list({(round(f1, 4), round(f2, 4)) for f1, f2 in pts})
    front = [p for p in uniq if not any(_dom(p, q) for q in uniq if q is not p)]
    return sorted(front)


def _norm(front, ideal, nadir):
    d0 = (nadir[0] - ideal[0]) or 1e-9
    d1 = (nadir[1] - ideal[1]) or 1e-9
    return [((f1 - ideal[0]) / d0, (f2 - ideal[1]) / d1) for f1, f2 in front]


def hv_norm(front, ideal, nadir, ref=(1.0, 1.0)):
    """归一化 2D 超体积(参考点 ref=(1,1))。front 原始 (f1,f2)。"""
    pts = _norm(front, ideal, nadir)
    pts = sorted([(a, b) for a, b in pts if a <= ref[0] and b <= ref[1]])
    if not pts:
        return 0.0
    hv = 0.0
    last = ref[0]
    for a, b in sorted(pts, key=lambda z: z[1]):
        if a < last:
            hv += (last - a) * (ref[1] - b)
            last = a
    return hv


def igd(approx, ref):
    """IGD: ref 每点到 approx 最近点的平均(归一化范围)。越小越好。"""
    if not approx or not ref:
        return None
    f1s = [p[0] for p in ref] + [p[0] for p in approx]
    f2s = [p[1] for p in ref] + [p[1] for p in approx]
    r1 = (max(f1s) - min(f1s)) or 1
    r2 = (max(f2s) - min(f2s)) or 1
    tot = 0.0
    for rf1, rf2 in ref:
        d = min(math.hypot((rf1 - a1) / r1, (rf2 - a2) / r2) for a1, a2 in approx)
        tot += d
    return tot / len(ref)


def spread(front, ideal, nadir):
    """Deb 的 Δ 分布性指标(归一化)。越小越均匀。<需 >=3 点。"""
    pts = sorted(_norm(front, ideal, nadir))
    if len(pts) < 3:
        return None
    d = [math.hypot(pts[i + 1][0] - pts[i][0], pts[i + 1][1] - pts[i][1])
         for i in range(len(pts) - 1)]
    dbar = sum(d) / len(d)
    # 极端点距离(此处首末点到理想边界近似用 0/1 角)
    df = math.hypot(pts[0][0] - 0.0, pts[0][1] - 1.0)
    dl = math.hypot(pts[-1][0] - 1.0, pts[-1][1] - 0.0)
    num = df + dl + sum(abs(di - dbar) for di in d)
    den = df + dl + (len(d)) * dbar
    return num / den if den else None


def metrics(front, ctx):
    """一站式: 返回 dict(hv, igd, spread, n_nd, min_f1, min_f2, hv_ratio)。"""
    ideal = ctx.ideal or (min(f for f, _ in front), min(f for _, f in front))
    nadir = ctx.nadir
    hv = hv_norm(front, ideal, nadir)
    ig = igd(front, ctx.exact_front) if ctx.exact_front else None
    sp = spread(front, ideal, nadir)
    hv_ref = hv_norm(ctx.exact_front, ideal, nadir) if ctx.exact_front else None
    return dict(
        hv=round(hv, 5),
        hv_ratio_pct=round(hv / hv_ref * 100, 1) if hv_ref else None,
        igd=round(ig, 4) if ig is not None else None,
        spread=round(sp, 4) if sp is not None else None,
        n_nd=len(front),
        min_f1=round(min(f for f, _ in front), 1) if front else None,
        min_f2=round(min(f for _, f in front), 3) if front else None,
    )
