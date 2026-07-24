#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
预处理 + 无人机任务列枚举（资源约束标号 + 支配剪枝）—— model.md §7/§13
先独立验证 |R| 规模，再接时空网络与 Gurobi 主问题。
"""
import json, os, math, itertools
from collections import defaultdict

D = os.path.join(os.path.dirname(__file__), "data_xs8")
def load(n): return json.load(open(os.path.join(D, "instance_xs8_%s.json" % n), encoding="utf-8"))
NODES, DEM, DIST = load("nodes"), load("demand"), load("distance_matrix")
BUS, FLEET, META = load("bus_network"), load("drone_fleet"), load("meta")

def m(s):  # hh:mm -> min
    h, mm = s.split(":"); return int(h)*60+int(mm)
def hm(t): t=int(round(t)); return "%02d:%02d" % (t//60, t%60)

VILL = META["sets"]["V"]; SU = META["sets"]["SU"]; KS = META["sets"]["K"]
dd = DIST["drone_distance"]
dem = DEM["villages"]

# ---- 无人机参数 ----
def power(k, L):
    pc = FLEET["types"][k]["power_curve"]  # [[L0,P0],[L1,P1]] 分段线性
    (L0,P0),(L1,P1) = pc
    if L <= L0: return P0
    if L >= L1: return P1
    return P0 + (P1-P0)*(L-L0)/(L1-L0)
def dpar(k): return FLEET["types"][k]

MAXLEN = 3  # 单任务列最多客户数(XS8剪枝)

# ---- 起飞时刻候选集 T^L_s (model.md §13(1)) ----
# 无人机搭正向班车到起飞站 s 下车,完成 off+cug+load+prep 后起飞
# 枚举所有正向trip在 s 的到达时刻 + 各机型操作时间
def launch_times():
    res = defaultdict(set)  # (s,k) -> set of t^L
    cug = FLEET["global_op"]["delta_cug_min"]
    for tr in BUS["trips"]:
        for st in tr["stops"]:
            s = st["station"]
            if s not in SU: continue
            if st["arr"] is None: continue  # 首站无到达
            arr = m(st["arr"])
            for k in KS:
                op = dpar(k)["op_times_min"]
                tL = arr + op["off"] + cug + op["load"] + op["prep"]
                res[(s,k)].add(round(tL,1))
    return res
TL = launch_times()

# ---- 任务列可行性检查(序列) model.md §13(2)-(5) ----
def build_column(k, sL, tL, seq, sR):
    p = dpar(k); v = p["cruise_speed_km_min"]; op = p["op_times_min"]
    # 动态载荷 (§13(3))
    L0 = sum(dem[i]["q_d"] for i in seq)
    if L0 > p["payload_max_kg"]: return None
    L = L0; loads=[L0]
    # 服务时刻递推 (§13(2))
    tsrv={}; prev=sL; t=tL; late_ok=True; hover_wait=[]
    for idx,i in enumerate(seq):
        run = dd[prev][i]/v
        arr_i = t + run
        e_i = m(dem[i]["e_i"]); l_i=m(dem[i]["l_i"]); xibar=dem[i]["xi_bar"]
        r_d = m(dem[i]["r_d"])
        srv = max(e_i, r_d, arr_i)
        hover_wait.append(max(0.0, e_i-arr_i))
        if srv > l_i + xibar: return None      # 软时窗不可行
        tsrv[i]=srv
        # 载荷更新: 先配送后揽收
        L = L - dem[i]["q_d"] + dem[i]["q_u"] + dem[i]["q_a"]
        if L < -1e-6 or L > p["payload_max_kg"]+1e-6: return None
        loads.append(L)
        t = srv + dem[i]["s_i"]
        prev=i
    # 回收 (§13(5))
    tR = t + dd[prev][sR]/v + op["land"]
    # 能耗 (§13(4))
    dseq=[dd[sL][seq[0]]]
    for a,b in zip(seq[:-1],seq[1:]): dseq.append(dd[a][b])
    dseq.append(dd[seq[-1]][sR])
    Efly=sum(power(k,loads[h])*dseq[h]/v for h in range(len(dseq)))
    Ehover=sum(p["power_hover_wh_min"]*hover_wait[h] for h in range(len(seq)))
    E=Efly+Ehover
    if E > (1-p["reserve_ratio"])*p["battery_wh"]: return None
    Dr=sum(dseq)
    # 迟到量 & 损失系数
    xi={i:max(0.0,tsrv[i]-m(dem[i]["l_i"])) for i in seq}
    return dict(k=k,sL=sL,tL=round(tL,1),seq=list(seq),sR=sR,tR=round(tR,1),
                D=round(Dr,3),E=round(E,1),loads=[round(x,2) for x in loads],
                tsrv={i:round(tsrv[i],1) for i in seq},xi={i:round(xi[i],2) for i in seq},
                q_d=round(sum(dem[i]["q_d"] for i in seq),2),
                q_u=round(sum(dem[i]["q_u"] for i in seq),2),
                q_a=round(sum(dem[i]["q_a"] for i in seq),2))

# ---- 枚举 (§7) ----
launch_stations = [s for s in SU if s!="S0"]  # D1,D2 起飞(S0是管理节点,离村太远)
recovery_stations = [s for s in SU if s!="S0"]  # 原站/异站回收
cols=[]
for k in KS:
    for sL in launch_stations:
        tLset=sorted(TL[(sL,k)])
        for r_len in range(1,MAXLEN+1):
            for seq in itertools.permutations(VILL, r_len):
                for sR in recovery_stations:
                    for tL in tLset:
                        c=build_column(k,sL,tL,seq,sR)
                        if c: cols.append(c)

print("枚举原始任务列(未剪枝): %d" % len(cols))

# ---- 支配剪枝 (§13(6)) ----
# 同客户集合(frozenset)+同类型+同起飞/回收站: 若成本&损失均不优则删
def cost_fly_energy(c):
    p=dpar(c["k"]); return p["cost_fly_km"]*c["D"] + p["cost_energy_wh"]*c["E"]
def loss_key(c):  # f2相关: 迟到总量(近似)
    return sum(c["xi"].values())
groups=defaultdict(list)
for c in cols:
    key=(c["k"],c["sL"],c["sR"],frozenset(c["seq"]))
    groups[key].append(c)
pruned=[]
for key,g in groups.items():
    keep=[]
    g2=sorted(g,key=lambda c:(cost_fly_energy(c),loss_key(c)))
    for c in g2:
        dominated=False
        for kp in keep:
            if cost_fly_energy(kp)<=cost_fly_energy(c)+1e-9 and loss_key(kp)<=loss_key(c)+1e-9:
                dominated=True; break
        if not dominated: keep.append(c)
    pruned.extend(keep)

# 给每列编号
for idx,c in enumerate(pruned): c["rid"]="r%d"%idx
print("支配剪枝后 |R| = %d" % len(pruned))

# 覆盖检查: 每个村至少被一列覆盖(否则只能备用车)
cov=defaultdict(int)
for c in pruned:
    for i in c["seq"]: cov[i]+=1
print("客户覆盖(可被无人机服务的列数):")
for v in VILL: print("  %s(%s): %d 列" % (v,dem[v]["name"],cov[v]))
uncov=[v for v in VILL if cov[v]==0]
print("无任何无人机列覆盖的村: %s" % (uncov if uncov else "无(全部可无人机服务)"))

# 规模分布
by_k=defaultdict(int); by_len=defaultdict(int)
for c in pruned: by_k[c["k"]]+=1; by_len[len(c["seq"])]+=1
print("按机型: %s | 按序列长: %s" % (dict(by_k),dict(by_len)))

# 落盘任务列池
json.dump(pruned, open(os.path.join(D,"instance_xs8_columns.json"),"w",encoding="utf-8"),
          ensure_ascii=False,indent=1)
print("任务列池已存 instance_xs8_columns.json")
