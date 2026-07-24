#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
Case 坐标地基提取器 —— 从 flower xlsx 提取 16 真实节点(WGS84)+置信度分级+站点角色。
产出 data_case/case_nodes.json。全部 WGS84,不使用上一篇粗坐标(偏真实4-7km)。
"""
import json, os

D = os.path.join(os.path.dirname(__file__), "data_case")
os.makedirs(D, exist_ok=True)
flower = json.load(open(os.path.join(os.path.dirname(__file__), "_flower_dump.json"), encoding="utf-8"))
rows = flower["节点坐标总表"][1:]

# 角色映射: A级精确点=起降站候选; B/B+=花木需求点/次枢纽; C=粗锚定(需求点或fallback); D=排除
# 置信度 -> 是否可作起降站 SU
def role(conf, cat, usage):
    su = conf in ("A",)                       # 仅A级精确点可作无人机起降站
    hub = "核心" in cat or "花木" in cat       # 花木枢纽=高农产品需求源
    return su, hub

nodes = []
for r in rows:
    if not r[0] or len(r) < 21:
        continue
    try:
        wlon, wlat = float(r[9]), float(r[10])
    except Exception:
        continue
    conf = r[20]
    su, hub = role(conf, r[1], r[5])
    nodes.append({
        "id": r[0], "name": r[2], "category": r[1],
        "town": r[4], "coord_status": r[6], "confidence": conf,
        "lon_wgs84": round(wlon, 6), "lat_wgs84": round(wlat, 6),
        "usage": r[5][:60], "bus_anchor": r[18][:80],
        "is_drone_station": su,          # A级 -> 可起降换电站 𝒮ᵁ
        "is_agri_source": hub,           # 花木核心 -> 高农产品上行需求源
    })

# CDC/管理节点 汽车东站 (309/310/311等始发枢纽)。不在16点内,用真实大致WGS84,标注置信度。
# 汽车东站(沭阳汽车客运东站)真实位置约 118.792,34.108 (WGS84近似,待实测精确化)
cdc = {
    "id": "S0", "name": "沭阳汽车东站(县级配送中心/管理节点)", "category": "CDC/管理节点",
    "town": "沭阳城区东", "coord_status": "C_枢纽近似_待实测", "confidence": "C",
    "lon_wgs84": 118.7920, "lat_wgs84": 34.1080,
    "usage": "县级分拨中心 s0；无人机源汇管理节点；三线始发枢纽",
    "bus_anchor": "309/310/311等线路汽车东站始发",
    "is_drone_station": True, "is_hub": True, "is_agri_source": False,
}

case_nodes = {
    "meta": {
        "instance": "case_shuyang", "coord_system": "WGS84",
        "source": "shuyang_flower_nodes_coordinates_2026-07-01.xlsx (节点坐标总表 WGS84列)",
        "note": "全部真实WGS84坐标;上一篇nodes粗坐标(偏真实4-7km)已弃用不混入",
        "confidence_grades": {"A": "精确POI/公交站,可作起降站", "B/B+": "片区/代理点,作需求点或次枢纽",
                               "C": "村庄/乡镇粗锚定,不作精确起降", "D": "排除"},
        "drone_station_rule": "仅置信度A级作无人机起降站𝒮ᵁ; CDC枢纽额外纳入(管理节点)",
    },
    "cdc_hub": [cdc],
    "flower_nodes": [n for n in nodes if n["category"].startswith("花木")],
    "village_stations": [n for n in nodes if n["category"] == "村站坐标"],
    "town_anchors": [n for n in nodes if n["category"] == "乡镇级锚点"],
    "auxiliary": [n for n in nodes if "辅助" in n["category"]],
}

json.dump(case_nodes, open(os.path.join(D, "case_nodes.json"), "w", encoding="utf-8"),
          ensure_ascii=False, indent=1)

# 摘要
alln = nodes + [cdc]
su_nodes = [n for n in alln if n.get("is_drone_station")]
agri = [n for n in nodes if n.get("is_agri_source")]
print("=== Case 坐标地基(WGS84) ===")
print("总节点 %d: 花木%d 村站%d 乡镇锚点%d 辅助%d + CDC 1" % (
    len(nodes), len(case_nodes["flower_nodes"]), len(case_nodes["village_stations"]),
    len(case_nodes["town_anchors"]), len(case_nodes["auxiliary"])))
print("\n无人机起降站 𝒮ᵁ (A级+CDC) %d个:" % len(su_nodes))
for n in su_nodes:
    print("  %s %s (%s) %.5f,%.5f 置信%s" % (n["id"], n["name"][:16], n.get("category","")[:8],
                                            n["lon_wgs84"], n["lat_wgs84"], n["confidence"]))
print("\n花木高农产品需求源 %d个:" % len(agri))
for n in agri:
    print("  %s %s 置信%s %s" % (n["id"], n["name"][:20], n["confidence"], "[起降]" if n["is_drone_station"] else "[仅需求]"))
print("\ncase_nodes.json 已存 data_case/")
