#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
XS8 最小实例生成器 —— 固定班次农村公交支持下异质无人机双向取送协同优化
对应 DATA_SPEC.md / model.md V4。骨架：309路单线双向；花木核心村点(颜集端)。
输出 8 类 JSON 到 data_xs8/。所有随机走 SEED=20260701，可复现。
"""
import json, os, math, random

SEED = 20260701
random.seed(SEED)
OUT = os.path.join(os.path.dirname(__file__), "data_xs8")
os.makedirs(OUT, exist_ok=True)

# 件→kg 换算 + 扰动
W_PARCEL, W_AGRI = 2.0, 4.0
# 无人机份额：本模型只优化"适合无人机末端"的那部分双向需求
#   下行加急轻小件 share_d / 上行普通快递适配件 share_u / 高值花木农产品保鲜快运 share_a
#   其余整村大件仍由班车捎带传统渠道,不进本模型(修复整村日件数与无人机20-30kg载荷的尺度失配)
SHARE_D, SHARE_U, SHARE_A = 0.06, 0.10, 0.35
def perturb(mu):
    return round(mu * min(1.4, max(0.6, random.gauss(1.0, 0.15))), 2)

# ---------------- 1. 节点 ----------------
# 管理节点/CDC：汽车东站；两个无人机起降站：颜集客运站、颜集镇政府
# 坐标：CDC2(中部118.75,34.10)偏东作汽车东站；颜集镇 j1=(118.5873,34.1627)
NODES = {
    "meta": {"instance": "xs8", "desc": "309路尾段·颜集花木核心村点·8客户最小实例",
             "seed": SEED, "coord_note": "乡镇/村点经纬度取自上一篇真实数据；汽车东站按城区东侧定位"},
    "cdc": [
        {"id": "S0", "name": "汽车东站(县级配送中心/管理节点)", "type": "cdc_hub",
         "lon": 118.7980, "lat": 34.1080, "is_drone_station": True, "is_hub": True}
    ],
    # 无人机起降站（乡镇端），is_drone_station=True
    "town_nodes": [
        {"id": "D1", "name": "颜集客运站", "lon": 118.5910, "lat": 34.1600,
         "is_drone_station": True, "is_hub": False, "route_stop": "颜集客运站"},
        {"id": "D2", "name": "颜集镇政府", "lon": 118.5873, "lat": 34.1627,
         "is_drone_station": True, "is_hub": False, "route_stop": "颜集镇政府"},
    ],
    # 8 客户村点（前5真实坐标+真实需求，后3按颜集镇锚定+合成需求）
    "village_nodes": [
        {"id": "V1", "name": "周庙村",  "lon": 118.6321, "lat": 34.2045, "coord_src": "real"},
        {"id": "V2", "name": "堰下村",  "lon": 118.6823, "lat": 34.1245, "coord_src": "real"},
        {"id": "V3", "name": "沙湾村",  "lon": 118.6589, "lat": 34.1345, "coord_src": "real"},
        {"id": "V4", "name": "司程圩村","lon": 118.6745, "lat": 34.1456, "coord_src": "real"},
        {"id": "V5", "name": "贯勤村",  "lon": 118.6312, "lat": 34.1567, "coord_src": "real"},
        {"id": "V6", "name": "山荡村",  "lon": 118.6100, "lat": 34.1520, "coord_src": "anchored"},
        {"id": "V7", "name": "朱湾",    "lon": 118.6250, "lat": 34.1700, "coord_src": "anchored"},
        {"id": "V8", "name": "虞姬路",  "lon": 118.6000, "lat": 34.1450, "coord_src": "anchored"},
    ],
}
ALL = NODES["cdc"] + NODES["town_nodes"] + NODES["village_nodes"]
COORD = {n["id"]: (n["lon"], n["lat"]) for n in ALL}
SU = ["S0", "D1", "D2"]                    # 可起降换电站 𝒮ᵁ
HUB = ["S0"]                               # 管理节点 ℋ (s0)
VILL = [v["id"] for v in NODES["village_nodes"]]

# ---------------- 2. 需求 (kg) ----------------
# 真实村需求(件) 来自上一篇；合成村按分布抽样
REAL = {
    "V1": dict(inb=38, outb=11, agri_r=0.29),
    "V2": dict(inb=56, outb=20, agri_r=0.15),
    "V3": dict(inb=55, outb=20, agri_r=0.21),
    "V4": dict(inb=50, outb=17, agri_r=0.23),
    "V5": dict(inb=48, outb=16, agri_r=0.24),
}
def synth():
    inb = random.randint(40, 70); outb = int(inb * random.uniform(0.32, 0.42))
    return dict(inb=inb, outb=outb, agri_r=round(random.uniform(0.15, 0.30), 2))
for v in ("V6", "V7", "V8"):
    REAL[v] = synth()

# 时效敏感度分组 A/B/C（XS8 全高敏感 A，最小实例聚焦时窗紧场景）
GROUP = {"v_i": 1.3, "lambda_i": 0.035, "win_lo": 60, "win_hi": 90, "xi_bar": 15}

def hhmm_to_min(s): h, m = s.split(":"); return int(h) * 60 + int(m)
def min_to_hhmm(t): t = int(round(t)); return "%02d:%02d" % (t // 60, t % 60)

demand = {"metadata": {"unit": "kg", "seed": SEED,
          "conv": {"w_parcel": W_PARCEL, "w_agri": W_AGRI, "perturb": "N(1,0.15) trunc[0.6,1.4]",
                   "drone_share": {"d": SHARE_D, "u": SHARE_U, "a": SHARE_A},
                   "share_note": "本模型只优化适合无人机末端的双向需求份额;整村大件由班车捎带传统渠道,不进模型"},
          "timeliness_group": "A_high_sensitive", **GROUP},
          "villages": {}}
for v in VILL:
    r = REAL[v]
    qd = perturb(r["inb"] * W_PARCEL * SHARE_D)
    q_out_parcel = r["outb"] * (1 - r["agri_r"])
    q_out_agri   = r["outb"] * r["agri_r"]
    qu = perturb(q_out_parcel * W_PARCEL * SHARE_U)
    qa = perturb(q_out_agri   * W_AGRI   * SHARE_A)
    e_i = random.randint(hhmm_to_min("08:00"), hhmm_to_min("14:00"))
    l_i = e_i + random.randint(GROUP["win_lo"], GROUP["win_hi"])
    r_d = random.randint(hhmm_to_min("07:00"), hhmm_to_min("09:00"))
    d_d = r_d + random.randint(180, 300)
    r_a = random.randint(hhmm_to_min("06:00"), hhmm_to_min("10:00"))
    v_a = round(random.uniform(8, 25), 1)
    s_i = random.randint(2, 5)
    d_a_spoil = r_a + random.randint(360, 600)
    demand["villages"][v] = {
        "name": next(n["name"] for n in NODES["village_nodes"] if n["id"] == v),
        "q_d": qd, "q_u": qu, "q_a": qa,
        "chi_d": int(qd > 0), "chi_u": int(qu > 0), "chi_a": int(qa > 0),
        "e_i": min_to_hhmm(e_i), "l_i": min_to_hhmm(l_i), "xi_bar": GROUP["xi_bar"],
        "r_d": min_to_hhmm(r_d), "d_d": min_to_hhmm(d_d),
        "r_a": min_to_hhmm(r_a), "v_a": v_a, "s_i": s_i,
        "d_a_spoil": min_to_hhmm(d_a_spoil),
        "coord_src": next(n["coord_src"] for n in NODES["village_nodes"] if n["id"] == v),
    }
demand["metadata"]["d_u_hub"] = "18:00"   # 上行快递到县截止

# ---------------- 3. 距离矩阵 (haversine, km) ----------------
def haversine(a, b):
    (lo1, la1), (lo2, la2) = COORD[a], COORD[b]
    R = 6371.0
    p1, p2 = math.radians(la1), math.radians(la2)
    dphi = math.radians(la2 - la1); dl = math.radians(lo2 - lo1)
    h = math.sin(dphi/2)**2 + math.cos(p1)*math.cos(p2)*math.sin(dl/2)**2
    return round(2 * R * math.asin(math.sqrt(h)), 3)
ids = [n["id"] for n in ALL]
drone_dist = {a: {b: haversine(a, b) for b in ids} for a in ids}
dist = {"meta": {"instance": "xs8", "type": "haversine_straight_line_km",
        "note": "无人机飞行段用直线距离；公路距离(备用车)另按×1.3绕行系数"},
        "drone_distance": drone_dist,
        "road_factor": 1.3}

# ---------------- 4. 班次区段化时间扩展网络 ----------------
# 真实站序(309尾段,归并城区为S0)：S0 →(城区段等效)→ D1 → D2 → 村点不停(村点由无人机服务)
# 实际班车只停 S0/D1/D2；无人机从 D1/D2 起飞服务村点。
# 停靠站序（归并后）：正向 S0->D1->D2 ; 反向 D2->D1->S0
# 真实：309 汽车东站-颜集，间隔~45min(0.5-1h取中位)，运营 05:20-18:30
CRUISE_KMH = {"urban": 25.0, "rural": 30.0}   # 城乡段
DWELL = {"S0": 5, "D1": 5, "D2": 2}           # 客运站/枢纽停站长
HEADWAY = 45
SVC = ("05:20", "18:30")
ROUTE_STOPS_FWD = ["S0", "D1", "D2"]
ROUTE_STOPS_BWD = ["D2", "D1", "S0"]

def seg_time(a, b):
    # 站间行驶时间(min) = 直线距离×绕行1.3 / 巡航速度
    km = drone_dist[a][b] * 1.3
    kmh = CRUISE_KMH["urban"] if (a == "S0" or b == "S0") else CRUISE_KMH["rural"]
    return km / kmh * 60.0

def build_trips(stops, direction, tag):
    trips = []
    t0 = hhmm_to_min(SVC[0]); tend = hhmm_to_min(SVC[1])
    idx = 0
    dep0 = t0
    while dep0 <= tend:
        stop_events = []
        t = dep0
        for i, s in enumerate(stops):
            if i == 0:
                arr = None; dep = t
            else:
                run = seg_time(stops[i-1], s)
                arr = t + run
                dwell = DWELL.get(s, 2)
                dep = (arr + dwell) if i < len(stops)-1 else None
                t = dep if dep is not None else arr
            stop_events.append({"station": s,
                                "arr": None if arr is None else min_to_hhmm(arr),
                                "dep": None if dep is None else min_to_hhmm(dep)})
        trips.append({"trip_id": "R309_%s_t%d" % (tag, idx+1),
                      "route": "R309", "direction": direction,
                      "stops": stop_events, "cap_r_passenger": 25})
        idx += 1; dep0 += HEADWAY
    return trips

trips = build_trips(ROUTE_STOPS_FWD, "+1", "fwd") + build_trips(ROUTE_STOPS_BWD, "-1", "bwd")

# 逐区段双资源 Q̄_{b,l}, H̄_{b,l}
RESIDUAL_RATIO = 0.40      # 整车残余货运比例(基线)
PASSENGER_EQ_KG = 25.0     # 人均等效载重
GOODS_COMPAT = 0.75
DRONE_SLOTS = 3            # 每班每区段搭载位(基线)
bus_net = {"meta": {"instance": "xs8", "route": "R309", "headway_min": HEADWAY,
           "service_window": SVC, "cruise_kmh": CRUISE_KMH, "dwell_min": DWELL,
           "timing_note": "站序+发车间隔=2026-07-01实采真实值(来源icauto);站间时刻由haversine×1.3÷巡航速度反推",
           "merge_log": "309正向28站中城区22站(沭阳医院..凯旋驾校)归并为S0-D1通道;仅保留S0/D1/D2三个班车实停站,村点由无人机服务",
           "Qbar_rule": "cap_r×%.2f×%.1fkg×%.2f" % (RESIDUAL_RATIO, PASSENGER_EQ_KG, GOODS_COMPAT),
           "Hbar_base": DRONE_SLOTS},
           "routes": {"R309": {"name": "309路 汽车东站—颜集客运站",
                      "source_url": "https://www.icauto.com.cn/chuxing/bl_",
                      "stations_ordered_fwd": ROUTE_STOPS_FWD,
                      "stations_ordered_bwd": ROUTE_STOPS_BWD,
                      "direction_labels": {"+1": "进城/上行", "-1": "出城/下行"}}},
           "trips": []}
Qbar = round(25 * RESIDUAL_RATIO * PASSENGER_EQ_KG * GOODS_COMPAT, 1)  # =187.5kg
for tr in trips:
    segs = []
    st = tr["stops"]
    for i in range(len(st)-1):
        segs.append({"l": "%s->%s" % (st[i]["station"], st[i+1]["station"]),
                     "residual_cargo_kg": Qbar, "drone_slots": DRONE_SLOTS})
    tr["segments"] = segs
    bus_net["trips"].append(tr)

# ---------------- 5. 异质无人机机型 ----------------
# XS8 用 K2 中程综合 + K3 短续航高载（DATA_SPEC §7）
drone_fleet = {"meta": {"instance": "xs8", "types": ["K2", "K3"],
               "energy_check": "K2:43km@20kg K3:19km@30kg (满载续航,严格Pareto)"},
    "types": {
      "K2": {"name": "中程综合(丰翼方舟类)", "cruise_speed_km_min": 1.0, "payload_max_kg": 20,
             "battery_wh": 1500, "reserve_ratio": 0.20,
             "power_curve": [[0, 15], [20, 28]], "power_hover_wh_min": 20, "slots_occupied": 2,
             "fleet_max": 2,
             "op_times_min": {"off": 1, "load": 2, "prep": 1, "land": 1, "unload": 2, "swap": 2, "board": 1},
             "cost_fix": 150, "cost_fly_km": 0.5, "cost_energy_wh": 0.0008, "cost_op": 3, "cost_wait_min": 0.08},
      "K3": {"name": "短续航高载(大疆FC30类)", "cruise_speed_km_min": 0.83, "payload_max_kg": 30,
             "battery_wh": 1200, "reserve_ratio": 0.25,
             "power_curve": [[0, 20], [30, 40]], "power_hover_wh_min": 30, "slots_occupied": 3,
             "fleet_max": 2,
             "op_times_min": {"off": 1, "load": 2, "prep": 1.5, "land": 1, "unload": 2, "swap": 2.5, "board": 1},
             "cost_fix": 200, "cost_fly_km": 0.7, "cost_energy_wh": 0.0008, "cost_op": 4, "cost_wait_min": 0.10},
    },
    "global_op": {"delta_cug_min": 3, "delta_tf_min": 5}}

# ---------------- 6. 备用车路线（全覆盖子集 G0） ----------------
# G0: 划分覆盖 8 村保证 §11 可行性。
# 校准物理: 备用车=慢速货车,低成本但【高服务损失】(无保鲜/慢),使无人机在 f2 端胜出;
#           无人机=高成本但低服务损失。避免备用车双重支配导致 Pareto 退化。
C_AUX_PER_V = 45.0   # 备用车每村成本(元)——偏低,使 min-f1 端可能用备用车
L_AUX_PER_V = 3.2    # 备用车每村服务损失(无量纲)——高于无人机单村~1.8,使 min-f2 端用无人机
def bk(rid, vs):
    return {"route_id": rid, "villages": vs,
            "cost_aux": round(C_AUX_PER_V*len(vs)+30, 1),   # +30 出车固定
            "loss_aux": round(L_AUX_PER_V*len(vs), 1)}
backup = {"meta": {"instance": "xs8",
          "note": "G0全覆盖保证可行;备用车低成本高服务损失(校准使Pareto非退化);cost=45/村+30,loss=3.2/村",
          "N_aux_max": 3},
    "routes": [
      bk("g1", ["V1", "V7", "V5"]),
      bk("g2", ["V2", "V3", "V4"]),
      bk("g3", ["V6", "V8"]),
      bk("g_all", VILL),          # 单车兜底(高成本高损失)保证任意组合可行
    ]}

# ---------------- 7. 成本参数 ----------------
cost = {"meta": {"instance": "xs8", "view": "系统增量(不含公交既有客运运营成本)"},
    "cargo": {"c_unit_bl_per_kg": 0.05, "c_hold_d_per_kg_min": 0.002,
              "c_hold_u_per_kg_min": 0.002, "c_hold_a_per_kg_min": 0.0},
    "ride": {"c_ride_arc": 0.0},
    "penalty": {"c_pen_per_min_kg": 0.3},   # 合同迟到罚款(f1)
    }

# ---------------- 8. meta（集合/种子/归一化尺度） ----------------
meta = {"instance": "xs8", "seed": SEED,
    "sets": {"V": VILL, "SU": SU, "H": HUB, "K": ["K2", "K3"], "s0": "S0"},
    "planning_horizon": SVC,
    "norm_scales": {"T_d": 240, "T_u": 240, "T_L": 60,
                    "Q_d": None, "Q_u": None, "Q_a": None, "Q_tot": None, "Lambda": None},
    "note": "归一化尺度Q_*取实例需求均值,生成后回填"}
# 回填 Q 归一化尺度 = 各品类需求均值
qd_all = [demand["villages"][v]["q_d"] for v in VILL]
qu_all = [demand["villages"][v]["q_u"] for v in VILL]
qa_all = [demand["villages"][v]["q_a"] for v in VILL]
meta["norm_scales"]["Q_d"] = round(sum(qd_all)/len(qd_all), 2)
meta["norm_scales"]["Q_u"] = round(sum(qu_all)/len(qu_all), 2)
meta["norm_scales"]["Q_a"] = round(sum(qa_all)/len(qa_all), 2)
meta["norm_scales"]["Q_tot"] = round((sum(qd_all)+sum(qu_all)+sum(qa_all))/len(VILL), 2)
meta["norm_scales"]["Lambda"] = round(sum(qa_all[i]*demand["villages"][VILL[i]]["v_a"] for i in range(len(VILL)))/len(VILL), 2)

# ---------------- 落盘 ----------------
def dump(name, obj):
    p = os.path.join(OUT, "instance_xs8_%s.json" % name)
    json.dump(obj, open(p, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    return p
for nm, obj in [("nodes", NODES), ("demand", demand), ("distance_matrix", dist),
                ("bus_network", bus_net), ("drone_fleet", drone_fleet),
                ("backup_routes", backup), ("cost_params", cost), ("meta", meta)]:
    dump(nm, obj)

# 摘要
print("=== XS8 生成完成 ===")
print("客户 %d 村 | 起降站 %d | 机型 %s" % (len(VILL), len(SU), meta["sets"]["K"]))
print("班次总数 %d (正向%d 反向%d) | 每班区段数 %d | Qbar=%.1fkg Hbar=%d" % (
    len(bus_net["trips"]), sum(1 for t in bus_net["trips"] if t["direction"]=="+1"),
    sum(1 for t in bus_net["trips"] if t["direction"]=="-1"),
    len(bus_net["trips"][0]["segments"]), Qbar, DRONE_SLOTS))
print("需求(kg): q_d均值%.1f q_u均值%.1f q_a均值%.1f" % (
    meta["norm_scales"]["Q_d"], meta["norm_scales"]["Q_u"], meta["norm_scales"]["Q_a"]))
tot_d = sum(qd_all); tot_ua = sum(qu_all)+sum(qa_all)
print("总下行%.1fkg 总上行%.1fkg" % (tot_d, tot_ua))
# 关键几何：D1/D2 到各村距离
print("起降站->村 直线距离(km):")
for d in ["D1", "D2"]:
    ds = ["%s:%.1f" % (v, drone_dist[d][v]) for v in VILL]
    print("  %s -> %s" % (d, " ".join(ds)))
print("S0->D1 直线%.1fkm (班车走)" % drone_dist["S0"]["D1"])
