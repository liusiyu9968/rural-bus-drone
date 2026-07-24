#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
沭阳花木 Case 生成器 —— 真实 WGS84 坐标 + 置信度分级起降站。
网络: 102花木带 + 310花木枢纽连接; 花木大世界F001为双线换乘枢纽。
起降站𝒮ᵁ(全A级真坐标): S0汽车东站 / F001花木大世界 / V001埝头 / V002分水 / V005潼西。
客户: 6花木真实需求源(F002-F007) + 沿线插值村点。产出 data_case/ 8类JSON。
坐标系WGS84。不使用上一篇粗坐标。种子SEED=20260701。
"""
import json, os, math, random

SEED = 20260701; random.seed(SEED)
D = os.path.join(os.path.dirname(__file__), "data_case")
CN = json.load(open(os.path.join(D, "case_nodes.json"), encoding="utf-8"))

# --- 真实坐标索引 ---
REAL = {}
for grp in ("cdc_hub","flower_nodes","village_stations","town_anchors","auxiliary"):
    for n in CN[grp]:
        REAL[n["id"]] = n
def C(nid): return (REAL[nid]["lon_wgs84"], REAL[nid]["lat_wgs84"])

# --- 起降站 𝒮ᵁ (全真实A级 + CDC) ---
SU = ["S0","F001","V001","V002","V005"]
HUB = ["S0"]; S0="S0"

# --- 线路站序(起降站子集) 与 F001 换乘枢纽 ---
# 310: S0 -> F001 -> V005 (进城/出城)
# 102: V001 -> V002 -> F001 (F001与310共享=换乘)
ROUTES = {
  "R310": {"name":"310路 汽车东站—花木大世界—潼西","stations":["S0","F001","V005"],
           "headway":17,"window":["06:00","18:00"],"src":"icauto bl_(310)"},
  "R102": {"name":"102路 埝头—分水—花木大世界(花木带)","stations":["V001","V002","F001"],
           "headway":20,"window":["06:00","18:32"],"src":"icauto bl_13923"},
}

# --- 客户村点 ---
# (a) 6个花木真实需求源(高农产品) F002-F007 真坐标
# (b) 沿线插值村点: 在起降站锚点间按需插值,标注 interpolated
def haversine(a, b):
    (lo1,la1),(lo2,la2)=a,b; R=6371.0
    p1,p2=math.radians(la1),math.radians(la2)
    dphi=math.radians(la2-la1); dl=math.radians(lo2-lo1)
    h=math.sin(dphi/2)**2+math.cos(p1)*math.cos(p2)*math.sin(dl/2)**2
    return round(2*R*math.asin(math.sqrt(h)),3)
def lerp(a,b,t): return (round(a[0]+(b[0]-a[0])*t,6), round(a[1]+(b[1]-a[1])*t,6))

customers=[]  # (id,name,lon,lat,coord_src,is_agri_hub)
# (a) 花木真实需求源
flower_cust=["F002","F003","F004","F005","F006","F007"]
for fid in flower_cust:
    n=REAL[fid]
    customers.append((fid,n["name"][:16],n["lon_wgs84"],n["lat_wgs84"],"real_%s"%n["confidence"],True))
# (b) 102花木带插值村点(V001-V002-F001之间真实花木站序)
#   102真实站序: 大营村,沙河村,[F006],[V001],高庄桥,[F007],艺森园,[F002],花香名门,金鑫嘉苑,[V002],[F001],[F005]
belt_interp = [
  ("C_dying","大营村", C("V001"), C("F006"), 0.35),   # 大营村~新河花木带西
  ("C_shahe","沙河村", C("V001"), C("F006"), 0.65),
  ("C_gaozh","高庄桥", C("V001"), C("V002"), 0.30),
  ("C_yisen","艺森园", C("F002"), C("V002"), 0.35),
  ("C_huaxi","花香名门", C("F002"), C("V002"), 0.55),
  ("C_jinxin","金鑫嘉苑", C("V002"), C("F001"), 0.40),
]
for cid,nm,a,b,t in belt_interp:
    lo,la=lerp(a,b,t); customers.append((cid,nm,lo,la,"interp_102belt",True))
# (c) 310花木枢纽-潼阳段插值(F001-V005之间: 扎下,庙头,东柳,潼阳村点)
tail_interp = [
  ("C_zhaxia","扎下中学片区", C("F001"), C("V005"), 0.12),
  ("C_miaotou","庙头镇", C("F001"), C("T003"), 0.85),   # 用庙头锚点T003
  ("C_dongliu","东柳村", C("T003"), C("A004"), 0.50),   # 罗祖庙A004作东柳下游代理
  ("C_tongyang","潼阳镇", C("F001"), C("V005"), 0.82),
  ("C_yeyu","叶圩", C("T004"), C("V005"), 0.55),
]
for cid,nm,a,b,t in tail_interp:
    lo,la=lerp(a,b,t); customers.append((cid,nm,lo,la,"interp_310tail",False))
# (d) 309尾段少量(山荡真实+插值),丰富规模
sd_interp=[
  ("V003","山荡村", REAL["V003"]["lon_wgs84"], REAL["V003"]["lat_wgs84"],"real_C",False),
]
for cid,nm,lo,la,src,ag in sd_interp:
    customers.append((cid,nm,lo,la,src,ag))

VILL=[c[0] for c in customers]
COORD={S0:C("S0")}
for s in SU: COORD[s]=C(s)
for c in customers: COORD[c[0]]=(c[2],c[3])
print("Case客户 %d (真实花木%d + 102带插值%d + 310尾插值%d + 309真实%d)"%(
    len(VILL),len(flower_cust),len(belt_interp),len(tail_interp),len(sd_interp)))

# ---------------- nodes.json (Case已在case_nodes,这里补客户) ----------------
NODES={"meta":{"instance":"case_shuyang","coord_system":"WGS84",
        "note":"起降站/花木源见case_nodes.json;客户含真实+沿线插值,插值口径见coord_src"},
       "stations":[{"id":s,"name":REAL[s]["name"][:20],"lon":COORD[s][0],"lat":COORD[s][1],
                    "is_drone_station":True,"is_hub":(s in HUB),"confidence":REAL[s]["confidence"]} for s in SU],
       "customers":[{"id":c[0],"name":c[1],"lon":c[2],"lat":c[3],"coord_src":c[4],"is_agri_hub":c[5]} for c in customers]}
os.makedirs(D,exist_ok=True)
json.dump(NODES,open(os.path.join(D,"case_customers.json"),"w",encoding="utf-8"),ensure_ascii=False,indent=1)

# ---------------- 需求(kg, WGS84复用XS8口径) ----------------
W_PARCEL,W_AGRI=2.0,4.0
SHARE_D,SHARE_U,SHARE_A=0.06,0.10,0.25  # 农产品份额0.25:使高产花木源峰值载荷<K3(30kg),让无人机可服务花木上行
def perturb(mu): return round(mu*min(1.4,max(0.6,random.gauss(1.0,0.15))),2)
def hm(t): t=int(round(t));return "%02d:%02d"%(t//60,t%60)
def M(s): h,x=s.split(":");return int(h)*60+int(x)
GROUP={"v_i":1.3,"lambda_i":0.035,"win_lo":60,"win_hi":90,"xi_bar":15}
demand={"metadata":{"unit":"kg","seed":SEED,"coord_system":"WGS84",
        "conv":{"w_parcel":W_PARCEL,"w_agri":W_AGRI,"drone_share":{"d":SHARE_D,"u":SHARE_U,"a":SHARE_A}},
        "timeliness_group":"A_high_sensitive","d_u_hub":"18:00",**GROUP},"villages":{}}
for c in customers:
    cid=c[0]; is_agri=c[5]
    # 花木源: 高农产品; 普通村: 均衡
    if is_agri:
        inb=random.randint(30,55); outb=int(inb*random.uniform(0.45,0.60)); agri_r=random.uniform(0.45,0.70)
    else:
        inb=random.randint(40,70); outb=int(inb*random.uniform(0.32,0.42)); agri_r=random.uniform(0.15,0.30)
    qd=perturb(inb*W_PARCEL*SHARE_D)
    qu=perturb(outb*(1-agri_r)*W_PARCEL*SHARE_U)
    qa=perturb(outb*agri_r*W_AGRI*SHARE_A)
    e=random.randint(M("08:00"),M("14:00")); l=e+random.randint(GROUP["win_lo"],GROUP["win_hi"])
    rd=random.randint(M("07:00"),M("09:00")); ra=random.randint(M("06:00"),M("10:00"))
    demand["villages"][cid]={"name":c[1],"q_d":qd,"q_u":qu,"q_a":qa,
        "chi_d":int(qd>0),"chi_u":int(qu>0),"chi_a":int(qa>0),
        "e_i":hm(e),"l_i":hm(l),"xi_bar":GROUP["xi_bar"],"r_d":hm(rd),"d_d":hm(rd+random.randint(180,300)),
        "r_a":hm(ra),"v_a":round(random.uniform(8,25),1),"s_i":random.randint(2,5),
        "d_a_spoil":hm(ra+random.randint(360,600)),"is_agri_hub":is_agri,"coord_src":c[4]}
json.dump(demand,open(os.path.join(D,"case_demand.json"),"w",encoding="utf-8"),ensure_ascii=False,indent=1)

# ---------------- 距离矩阵 (WGS84 haversine) ----------------
ids=list(COORD.keys())
dd={a:{b:haversine(COORD[a],COORD[b]) for b in ids} for a in ids}
json.dump({"meta":{"instance":"case_shuyang","type":"haversine_WGS84_km","road_factor":1.3},
           "drone_distance":dd},open(os.path.join(D,"case_distance.json"),"w",encoding="utf-8"),ensure_ascii=False,indent=1)

# ---------------- 班次网络 (双线, F001换乘) ----------------
CRUISE={"urban":25.0,"rural":30.0}; DWELL={"S0":5,"F001":3,"V001":2,"V002":2,"V005":2}
RESID=0.40; PAX_KG=25.0; GC=0.75; SLOTS=3
Qbar=round(25*RESID*PAX_KG*GC,1)
def seg_time(a,b):
    km=dd[a][b]*1.3; kmh=CRUISE["urban"] if (a=="S0" or b=="S0") else CRUISE["rural"]
    return km/kmh*60.0
def build_trips(route_id,stops,direction,tag,headway,window):
    trips=[];t0,tend=M(window[0]),M(window[1]);idx=0;dep0=t0
    while dep0<=tend:
        ev=[];t=dep0
        for i,s in enumerate(stops):
            if i==0: arr=None;dep=t
            else:
                run=seg_time(stops[i-1],s);arr=t+run;dwell=DWELL.get(s,2)
                dep=(arr+dwell) if i<len(stops)-1 else None;t=dep if dep is not None else arr
            ev.append({"station":s,"arr":None if arr is None else hm(arr),"dep":None if dep is None else hm(dep)})
        trips.append({"trip_id":"%s_%s_t%d"%(route_id,tag,idx+1),"route":route_id,"direction":direction,
                      "stops":ev,"cap_r_passenger":25});idx+=1;dep0+=headway
    return trips
bus={"meta":{"instance":"case_shuyang","coord_system":"WGS84","cruise_kmh":CRUISE,"dwell_min":DWELL,
      "timing_note":"站序+间隔=2026真实值(icauto);站间时刻由WGS84 haversine×1.3÷巡航反推",
      "transfer_hub":"F001花木大世界(102/310双线换乘)","Qbar":Qbar,"Hbar":SLOTS},
     "routes":{},"trips":[]}
for rid,r in ROUTES.items():
    bus["routes"][rid]={"name":r["name"],"stations_fwd":r["stations"],"stations_bwd":r["stations"][::-1],
                        "headway_min":r["headway"],"service_window":r["window"],"source":r["src"]}
    bus["trips"]+=build_trips(rid,r["stations"],"+1","fwd",r["headway"],r["window"])
    bus["trips"]+=build_trips(rid,r["stations"][::-1],"-1","bwd",r["headway"],r["window"])
for tr in bus["trips"]:
    st=tr["stops"];tr["segments"]=[{"l":"%s->%s"%(st[i]["station"],st[i+1]["station"]),
        "residual_cargo_kg":Qbar,"drone_slots":SLOTS} for i in range(len(st)-1)]
json.dump(bus,open(os.path.join(D,"case_bus_network.json"),"w",encoding="utf-8"),ensure_ascii=False,indent=1)

# ---------------- 机队(全3类) / 备用车 / 成本 / meta (复用XS8口径) ----------------
fleet={"meta":{"instance":"case_shuyang","types":["K1","K2","K3"]},
  "types":{
   "K1":{"name":"长续航轻载(复合翼)","cruise_speed_km_min":1.5,"payload_max_kg":5,"battery_wh":900,"reserve_ratio":0.20,
         "power_curve":[[0,8],[5,12]],"power_hover_wh_min":10,"slots_occupied":1,"fleet_max":3,
         "op_times_min":{"off":0.5,"load":1,"prep":1,"land":0.5,"unload":1,"swap":1.5,"board":0.5},
         "cost_fix":80,"cost_fly_km":0.3,"cost_energy_wh":0.0008,"cost_op":2,"cost_wait_min":0.05},
   "K2":{"name":"中程综合(丰翼方舟类)","cruise_speed_km_min":1.0,"payload_max_kg":20,"battery_wh":1500,"reserve_ratio":0.20,
         "power_curve":[[0,15],[20,28]],"power_hover_wh_min":20,"slots_occupied":2,"fleet_max":4,
         "op_times_min":{"off":1,"load":2,"prep":1,"land":1,"unload":2,"swap":2,"board":1},
         "cost_fix":150,"cost_fly_km":0.5,"cost_energy_wh":0.0008,"cost_op":3,"cost_wait_min":0.08},
   "K3":{"name":"短续航高载(FC30类)","cruise_speed_km_min":0.83,"payload_max_kg":30,"battery_wh":1200,"reserve_ratio":0.25,
         "power_curve":[[0,20],[30,40]],"power_hover_wh_min":30,"slots_occupied":3,"fleet_max":4,
         "op_times_min":{"off":1,"load":2,"prep":1.5,"land":1,"unload":2,"swap":2.5,"board":1},
         "cost_fix":200,"cost_fly_km":0.7,"cost_energy_wh":0.0008,"cost_op":4,"cost_wait_min":0.10}},
  "global_op":{"delta_cug_min":3,"delta_tf_min":5}}
json.dump(fleet,open(os.path.join(D,"case_drone_fleet.json"),"w",encoding="utf-8"),ensure_ascii=False,indent=1)

# 备用车: 按客户分片,低成本高服务损失(校准同XS8)
C_AUX,L_AUX=45.0,3.2
def chunk(lst,n): return [lst[i:i+n] for i in range(0,len(lst),n)]
groups=chunk(VILL,4)
backup={"meta":{"instance":"case_shuyang","note":"G0全覆盖;低成本高服务损失(校准)","N_aux_max":len(groups)+1},
        "routes":[{"route_id":"g%d"%(i+1),"villages":g,"cost_aux":round(C_AUX*len(g)+30,1),
                   "loss_aux":round(L_AUX*len(g),1)} for i,g in enumerate(groups)]}
backup["routes"].append({"route_id":"g_all","villages":VILL,"cost_aux":round(C_AUX*len(VILL)+60,1),"loss_aux":round(L_AUX*len(VILL),1)})
json.dump(backup,open(os.path.join(D,"case_backup_routes.json"),"w",encoding="utf-8"),ensure_ascii=False,indent=1)

cost={"meta":{"instance":"case_shuyang","view":"系统增量"},
      "cargo":{"c_unit_bl_per_kg":0.05,"c_hold_d_per_kg_min":0.002,"c_hold_u_per_kg_min":0.002,"c_hold_a_per_kg_min":0.0},
      "ride":{"c_ride_arc":0.0},"penalty":{"c_pen_per_min_kg":0.3}}
json.dump(cost,open(os.path.join(D,"case_cost_params.json"),"w",encoding="utf-8"),ensure_ascii=False,indent=1)

qd_all=[demand["villages"][v]["q_d"] for v in VILL];qu_all=[demand["villages"][v]["q_u"] for v in VILL];qa_all=[demand["villages"][v]["q_a"] for v in VILL]
meta={"instance":"case_shuyang","seed":SEED,"coord_system":"WGS84",
      "sets":{"V":VILL,"SU":SU,"H":HUB,"K":["K1","K2","K3"],"s0":S0},
      "planning_horizon":["06:00","18:32"],
      "norm_scales":{"T_d":240,"T_u":240,"T_L":60,
        "Q_d":round(sum(qd_all)/len(VILL),2),"Q_u":round(sum(qu_all)/len(VILL),2),
        "Q_a":round(sum(qa_all)/len(VILL),2),"Q_tot":round((sum(qd_all)+sum(qu_all)+sum(qa_all))/len(VILL),2),
        "Lambda":round(sum(qa_all[i]*demand["villages"][VILL[i]]["v_a"] for i in range(len(VILL)))/len(VILL),2)},
      "transfer_hub":"F001"}
json.dump(meta,open(os.path.join(D,"case_meta.json"),"w",encoding="utf-8"),ensure_ascii=False,indent=1)

print("班次总数 %d (2线双向) | 起降站%d | 客户%d | Qbar=%.1f Hbar=%d"%(len(bus["trips"]),len(SU),len(VILL),Qbar,SLOTS))
print("需求(kg): q_d均%.2f q_u均%.2f q_a均%.2f | 花木源占%d/%d"%(
    meta["norm_scales"]["Q_d"],meta["norm_scales"]["Q_u"],meta["norm_scales"]["Q_a"],
    sum(1 for c in customers if c[5]),len(VILL)))
print("起降站->近客户距离样本(km):")
for s in ["F001","V002","V005"]:
    near=sorted(((dd[s][v],v) for v in VILL),key=lambda x:x[0])[:4]
    print("  %s: %s"%(s," ".join("%s:%.1f"%(v,d) for d,v in near)))
print("Case已生成 data_case/ (8类JSON, 全WGS84真坐标)")
