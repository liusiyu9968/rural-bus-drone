#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
test_fast_decode.py —— 测试 fast_decode 与 MILP evaluate(X) 的误差。
随机生成 N 个可行 X，同时跑两种评估，报告相对误差统计。
"""
import io, sys, time, random
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")
import algo_core

SEED = 20260701; random.seed(SEED)
N_SAMPLES = 40      # 样本数
MAX_COLS  = 20      # 每个 X 最多列数

eng = algo_core.Engine("data_m50", tl_eval=15, verbose=False)
eng.precompute_successors()
COL = eng.COL; COLS = eng.COLS
for c in COLS: c["_cset"] = frozenset(c["seq"])

def rand_X(max_cols):
    X = set(); covered = set()
    pool = list(COLS); random.shuffle(pool)
    for c in pool:
        if len(X) >= max_cols: break
        if c["_cset"].isdisjoint(covered):
            X.add(c["rid"]); covered |= c["_cset"]
    return X

print("生成 %d 个随机可行 X，对比 fast_decode vs MILP evaluate ...\n" % N_SAMPLES)

rows = []
t_fast_total = 0.0; t_milp_total = 0.0

for i in range(N_SAMPLES):
    nc = random.randint(3, MAX_COLS)
    X  = rand_X(nc)

    t0 = time.time()
    r_fast = eng.fast_decode(set(X))
    t_fast = time.time() - t0; t_fast_total += t_fast

    t0 = time.time()
    r_milp = eng.evaluate(set(X))
    t_milp = time.time() - t0; t_milp_total += t_milp

    if not r_fast["feasible"] or not r_milp["feasible"]:
        print("样本%d 不可行(fast=%s milp=%s), 跳过" % (i, r_fast["feasible"], r_milp["feasible"]))
        continue

    f1_f, f2_f = r_fast["f1"], r_fast["f2"]
    f1_m, f2_m = r_milp["f1"], r_milp["f2"]
    e1 = abs(f1_f - f1_m) / max(abs(f1_m), 1.0) * 100
    e2 = abs(f2_f - f2_m) / max(abs(f2_m), 1.0) * 100
    nk_f = r_fast["nk"]; nk_m = r_milp["nk"]
    rows.append((len(X), f1_m, f1_f, e1, f2_m, f2_f, e2, nk_m, nk_f))

print("%-4s %-6s  %-8s %-8s %6s   %-7s %-7s %5s  nk_milp vs nk_fast"
      % ("n", "f1_m", "f1_fast", "e1%", "f2_m", "f2_f", "e2%", "ok?"))
print("-"*85)
for (n, f1m, f1f, e1, f2m, f2f, e2, nkm, nkf) in rows:
    ok = "✓" if e1 < 5 else ("△" if e1 < 15 else "✗")
    print("%-4d %-8.1f %-8.1f %5.1f%%   %-8.3f %-7.3f %5.1f%%  %s  %s vs %s"
          % (n, f1m, f1f, e1, f2m, f2f, e2, ok, nkm, nkf))

print()
e1s = [r[3] for r in rows]; e2s = [r[6] for r in rows]
print("=== f1 相对误差 ===  mean=%.1f%%  max=%.1f%%  >5%%占比=%.0f%%  >15%%占比=%.0f%%" % (
    sum(e1s)/len(e1s), max(e1s),
    sum(1 for e in e1s if e>5)/len(e1s)*100,
    sum(1 for e in e1s if e>15)/len(e1s)*100))
print("=== f2 相对误差 ===  mean=%.1f%%  max=%.1f%%  >5%%占比=%.0f%%" % (
    sum(e2s)/len(e2s), max(e2s),
    sum(1 for e in e2s if e>5)/len(e2s)*100))
print()
print("耗时: fast平均%.2fms/次  MILP平均%.0fms/次  加速%.0fx" % (
    t_fast_total/N_SAMPLES*1000,
    t_milp_total/N_SAMPLES*1000,
    t_milp_total/max(t_fast_total,1e-9)))
