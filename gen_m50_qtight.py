#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
gen_m50_qtight.py —— 造 M50 货运紧版配对实例 data_m50_qtight (M 组容量型消融路 B)。
严格 single-factor: 复制 data_m50 全部文件, 只改逐区段货运容量 residual_cargo_kg,
其余(客户/需求/距离/机队/搭载位 drone_slots/成本)一字不动。
物理情景(路 B 叙事): 公交客运高峰期, 车厢备货比例 RESID 40%->10%
  (乘客占座多、留给货运的空间少), Qbar = 25 * 0.10 * 25 * 0.75 = 46.9 kg。
用途: M50 松版(现成 data_m50, Q̄=187.5 不 binding)供能力型/搭载位消融;
      本紧版(Q̄=46.9, 货运 binding)供 M-2 去货容量 / M-1 日总容量的 plan-then-validate。
用法: python gen_m50_qtight.py
"""
import io, sys, json, os, shutil
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

SRC = "data_m50"
DST = "data_m50_qtight"
QBAR_TIGHT = round(25 * 0.10 * 25 * 0.75, 1)   # 46.9 kg (RESID 0.40->0.10)

def main():
    here = os.path.dirname(__file__)
    src = os.path.join(here, SRC)
    dst = os.path.join(here, DST)
    if not os.path.isdir(src):
        print("找不到源实例", src); return
    # 全量复制(保证除 Q̄ 外一切一致)
    if os.path.isdir(dst): shutil.rmtree(dst)
    shutil.copytree(src, dst)
    # 删掉源实例里跑出来的结果文件, 避免混淆(只留 case_* 原始数据)
    for f in os.listdir(dst):
        if not f.startswith("case_"):
            os.remove(os.path.join(dst, f))

    # 只改 bus_network 的 residual_cargo_kg
    bn_path = os.path.join(dst, "case_bus_network.json")
    bn = json.load(open(bn_path, encoding="utf-8"))
    n_seg = 0
    for tr in bn["trips"]:
        for sg in tr["segments"]:
            sg["residual_cargo_kg"] = QBAR_TIGHT
            n_seg += 1
    bn["meta"]["Qbar"] = QBAR_TIGHT
    bn["meta"]["qtight_note"] = ("客运高峰备货比例 RESID 40%%->10%%, Q̄ 187.5->%.1f; "
                                 "drone_slots 与 data_m50 一致(single-factor)" % QBAR_TIGHT)
    json.dump(bn, open(bn_path, "w", encoding="utf-8"), ensure_ascii=False, indent=1)

    print("已生成 %s: 改了 %d 个区段的 residual_cargo_kg -> %.1f kg" % (DST, n_seg, QBAR_TIGHT))
    print("  drone_slots 与搭载位/需求/机队/成本全部沿用 data_m50 (single-factor)")

if __name__ == "__main__":
    main()
