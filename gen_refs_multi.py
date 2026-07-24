#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
gen_refs_multi.py —— 为多实例逐个生成参考前沿(供 ab_common.Ctx 锚点)。

对每个实例 data_<scale>_m<i>/:
  - S30/M50: 先 moead_fixopt(启发式前沿→取f2作ε网格), 再 compare_exact(Gurobi逐ε精确)
             产出 compare_exact_result.json → ab_common 用作 exact_front(HV比/IGD参照)。
  - L100:    仅 moead_fixopt(Gurobi崩溃无精确解), 产出 moead_fixopt_result.json
             → ab_common 回退用它作 best-known 参照。
复用已测脚本(subprocess), 与单实例口径完全一致。

用法: python gen_refs_multi.py                 # s30/m50/l100 各 5 实例
      python gen_refs_multi.py s30             # 仅某规模
"""
import io, sys, os, subprocess, time
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

K = 5
PY = sys.executable
HERE = os.path.dirname(os.path.abspath(__file__))

# 每规模: (moead_fixopt 参数, 是否跑 compare_exact 精确前沿, nearK)
# NEPS ROUNDS FSIZE 沿用单实例口径; L100 用 nearK=18 剪枝
CFG = {
    "s30":  dict(neps=12, rounds=50, fsize=20, nearK=0,  exact=True),
    "m50":  dict(neps=12, rounds=50, fsize=25, nearK=0,  exact=True),
    "l100": dict(neps=12, rounds=50, fsize=25, nearK=18, exact=False),
}


def run(cmd):
    print("  $ " + " ".join(cmd[1:]), flush=True)
    t0 = time.time()
    p = subprocess.run(cmd, cwd=HERE, capture_output=True, text=True, encoding="utf-8", errors="replace")
    dt = time.time() - t0
    tail = "\n".join((p.stdout or "").strip().splitlines()[-3:])
    print("    (%.0fs) %s" % (dt, tail.replace("\n", " | ")), flush=True)
    if p.returncode != 0:
        print("    !! rc=%d STDERR: %s" % (p.returncode, (p.stderr or "")[-400:]), flush=True)
    return p.returncode == 0


def main():
    targets = sys.argv[1:] if len(sys.argv) > 1 else list(CFG.keys())
    t_all = time.time()
    for sc in targets:
        if sc not in CFG:
            print("跳过未知规模 %s" % sc); continue
        c = CFG[sc]
        for i in range(K):
            DIR = "data_%s_m%d" % (sc, i)
            print("\n[%s 实例 %d/%d] %s" % (sc, i + 1, K, DIR), flush=True)
            # 1) moead_fixopt(启发式前沿)
            mf = [PY, "moead_fixopt.py", DIR, str(c["neps"]), str(c["rounds"]),
                  str(c["fsize"]), str(c["nearK"])]
            ok = run(mf)
            # 2) compare_exact(仅 S30/M50)
            if ok and c["exact"]:
                run([PY, "compare_exact.py", DIR])
    print("\n参考前沿生成完毕, 总耗时 %.0fs。" % (time.time() - t_all), flush=True)


if __name__ == "__main__":
    main()
