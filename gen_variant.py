#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
变体实例生成器 —— sparse(稀疏远距轻件,让K1有用) + dispersed(高分散,测适用边界)
全 WGS84 真实+插值坐标,输出与 Case 同结构(case_*.json)到 data_<variant>/,复用 solve_case.py。
种子 SEED=20260701。
"""
import json, os, math, random

SEED = 20260701

# ---- 真实锚点 (WGS84, 取自 flower xlsx + Case) ----
REAL = {
    "S0":  (118.7920, 34.1080, "汽车东站CDC", "C"),
    "F001":(118.75257,34.15947,"花木大世界", "A"),
    "V001":(118.70232,34.17541,"埝头村站",  "A"),
    "V002":(118.74552,34.16166,"分水村站",  "A"),
    "V005":(118.61157,34.27587,"潼西社区站","A"),
    "T001":(118.65458,34.18351,"新河镇",    "C"),
    "T003":(118.69877,34.20895,"庙头镇",    "C"),
    "T004":(118.62053,34.27094,"潼阳镇",    "C"),
}

def haversine(a, b):
    (lo1,la1),(lo2,la2)=a,b; R=6371.0
    p1,p2=math.radians(la1),math.radians(la2)
    dphi=math.radians(la2-la1); dl=math.radians(lo2-lo1)
    h=math.sin(dphi/2)**2+math.cos(p1)*math.cos(p2)*math.sin(dl/2)**2
    return round(2*R*math.asin(math.sqrt(h)),3)
def M(s): h,x=s.split(":");return int(h)*60+int(x)
def hm(t): t=int(round(t));return "%02d:%02d"%(t//60,t%60)

# ============ 变体配置 ============
VARIANTS = {
 "sparse": {
   "desc":"稀疏远距轻小件(潼阳/庙头片区),让K1长续航轻载有用武之地",
   "SU":["S0","F001","V005"],           # 起降站:CDC+花木大世界+潼西(310线,稀疏换电站)
   "routes":{"R310":{"name":"310路 汽车东站—花木大世界—潼西","stations":["S0","F001","V005"],
                     "headway":18,"window":["06:00","18:00"]}},
   # 客户:庙头簇(近F001) + 潼阳簇(近V005/离F001远),轻小件
   "customers":[
     ("C_s1","庙头南",  118.705, 34.200, False),
     ("C_s2","庙头北",  118.698, 34.212, False),
     ("C_s3","东柳",    118.720, 34.190, False),
     ("C_s4","罗祖庙",  118.727, 34.184, False),
     ("C_s5","潼阳东",  118.635, 34.258, False),
     ("C_s6","潼阳镇",  118.62053,34.27094,False),
     ("C_s7","叶圩",    118.640, 34.250, False),
     ("C_s8","阴平社区",118.630, 34.263, False),
   ],
   "share":(0.03,0.04,0.05),            # 全轻小件:所有客户载荷<K1(5kg),使K1成本最优被选中
   "fleet_max":{"K1":3,"K2":3,"K3":3},
 },
 "dispersed": {
   "desc":"高分散全域(新河+花木带+潼阳),站间距大,测系统适用边界",
   "SU":["S0","F001","V001","V005"],    # 起降站跨度大
   "routes":{"R102":{"name":"102路 埝头—分水—花木大世界","stations":["V001","V002","F001"],
                     "headway":20,"window":["06:00","18:32"]},
             "R310":{"name":"310路 汽车东站—花木大世界—潼西","stations":["S0","F001","V005"],
                     "headway":18,"window":["06:00","18:00"]}},
   # 客户散布三片区,站间距大
   "customers":[
     ("C_d1","新河西",  118.640, 34.190, True),
     ("C_d2","大营村",  118.660, 34.185, True),
     ("C_d3","苏北花卉",118.69501,34.17804,True),
     ("C_d4","花木带东",118.740, 34.163, True),
     ("C_d5","分水邻",  118.748, 34.162, True),
     ("C_d6","循环园",  118.75042,34.16081,True),
     ("C_d7","庙头",    118.69877,34.20895,False),
     ("C_d8","东柳",    118.720, 34.190, False),
     ("C_d9","潼阳镇",  118.62053,34.27094,False),
     ("C_d10","叶圩",   118.640, 34.250, False),
     ("C_d11","潼西邻", 118.615, 34.278, False),
     ("C_d12","阴平",   118.630, 34.263, False),
   ],
   "share":(0.06,0.10,0.25),            # 正常份额(同Case)
   "fleet_max":{"K1":3,"K2":4,"K3":4},
 },
 "cargo_tight": {
   "desc":"货运容量紧(Q̄=25,H̄=3松):花木带货物汇聚S0->F001,验M-1日总/M-2去容量的plan-then-validate",
   "SU":["S0","F001","V001","V002"],
   "routes":{"R102":{"name":"102路 埝头—分水—花木大世界","stations":["V001","V002","F001"],
                     "headway":20,"window":["06:00","18:32"]},
             "R310":{"name":"310路 汽车东站—花木大世界","stations":["S0","F001"],
                     "headway":18,"window":["06:00","18:00"]}},
   "customers":[
     ("C_h1","苏北花卉",118.69501,34.17804,True),
     ("C_h2","埝头邻",  118.705, 34.174, True),
     ("C_h3","高庄桥",  118.720, 34.168, True),
     ("C_h4","国际花木城",118.72788,34.16858,True),
     ("C_h5","盆景区",  118.73339,34.16602,True),
     ("C_h6","分水邻",  118.748, 34.162, True),
     ("C_h7","花木大世界",118.75257,34.15947,True),
     ("C_h8","循环园",  118.75042,34.16081,True),
     ("C_h9","春晓园",  118.73320,34.17469,True),
     ("C_h10","分水南", 118.746, 34.159, True),
     ("C_h11","艺森园", 118.735, 34.170, True),
     ("C_h12","金鑫嘉苑",118.742,34.164, True),
   ],
   "share":(0.10,0.10,0.12),
   "fleet_max":{"K1":3,"K2":5,"K3":5},
   "Qbar":25.0,   # 货运容量紧→bind
   "Hbar":4,      # 搭载位松→不干扰,基准非退化
 },
 "cargo_ms": {
   "desc":"多区段走廊(R310:S0->F001->V005),下行货集中S0->F001;Q̄=18逐区段紧但日总(2×18=36)松→证M-1日总掩盖区段峰值",
   "SU":["S0","F001","V005"],
   "routes":{"R310":{"name":"310路 汽车东站—花木大世界—潼西(多区段)","stations":["S0","F001","V005"],
                     "headway":18,"window":["06:00","18:00"]}},
   "customers":[
     ("C_m1","花木大世界",118.75257,34.15947,True),
     ("C_m2","循环园",  118.75042,34.16081,True),
     ("C_m3","国际花木城",118.72788,34.16858,True),
     ("C_m4","盆景区",  118.73339,34.16602,True),
     ("C_m5","春晓园",  118.73320,34.17469,True),
     ("C_m6","艺森园",  118.735, 34.170, True),
     ("C_m7","苏北花卉",118.69501,34.17804,True),
     ("C_m8","高庄桥",  118.720, 34.168, True),
     ("C_m9","潼西邻",  118.615, 34.278, False),
     ("C_m10","叶圩",   118.640, 34.250, False),
   ],
   "share":(0.10,0.10,0.12),
   "fleet_max":{"K1":3,"K2":5,"K3":5},
   "Qbar":18.0,   # 逐区段紧,日总=2×18=36松→M-1日总可把货堆S0->F001超18
   "Hbar":4,      # 搭载位松→不干扰
 },
 "slot_tight": {
   "desc":"搭载位紧(H̄=1,Q̄=200松):验M-3去搭载位的plan-then-validate",
   "SU":["S0","F001","V001","V002"],
   "routes":{"R102":{"name":"102路 埝头—分水—花木大世界","stations":["V001","V002","F001"],
                     "headway":20,"window":["06:00","18:32"]},
             "R310":{"name":"310路 汽车东站—花木大世界","stations":["S0","F001"],
                     "headway":18,"window":["06:00","18:00"]}},
   "customers":[
     ("C_h1","苏北花卉",118.69501,34.17804,True),
     ("C_h2","埝头邻",  118.705, 34.174, True),
     ("C_h3","高庄桥",  118.720, 34.168, True),
     ("C_h4","国际花木城",118.72788,34.16858,True),
     ("C_h5","盆景区",  118.73339,34.16602,True),
     ("C_h6","分水邻",  118.748, 34.162, True),
     ("C_h7","花木大世界",118.75257,34.15947,True),
     ("C_h8","循环园",  118.75042,34.16081,True),
     ("C_h9","春晓园",  118.73320,34.17469,True),
     ("C_h10","分水南", 118.746, 34.159, True),
     ("C_h11","艺森园", 118.735, 34.170, True),
     ("C_h12","金鑫嘉苑",118.742,34.164, True),
   ],
   "share":(0.10,0.10,0.12),
   "fleet_max":{"K1":3,"K2":5,"K3":5},
   "Qbar":200.0,  # 货运容量松→不干扰
   "Hbar":1,      # 搭载位紧→bind
 },
}

W_PARCEL,W_AGRI=2.0,4.0
GROUP={"v_i":1.3,"lambda_i":0.035,"win_lo":60,"win_hi":90,"xi_bar":15}
CRUISE={"urban":25.0,"rural":30.0}
RESID,PAX_KG,GC,SLOTS=0.40,25.0,0.75,3
Qbar=round(25*RESID*PAX_KG*GC,1)
C_AUX,L_AUX=45.0,3.2

def gen(variant, cfg):
    random.seed(SEED)
    D=os.path.join(os.path.dirname(__file__),"data_%s"%variant)
    os.makedirs(D,exist_ok=True)
    SU=cfg["SU"]; HUB=["S0"]; S0="S0"
    SHARE_D,SHARE_U,SHARE_A=cfg["share"]
    _Qbar=cfg.get("Qbar", Qbar); _SLOTS=cfg.get("Hbar", SLOTS)   # 可按变体覆盖逐区段资源
    def perturb(mu): return round(mu*min(1.4,max(0.6,random.gauss(1.0,0.15))),2)
    COORD={s:(REAL[s][0],REAL[s][1]) for s in SU}
    # 补:班次停靠但非起降站的站点(如R102的V002),需坐标供距离/时刻反推
    for r in cfg["routes"].values():
        for s in r["stations"]:
            if s not in COORD and s in REAL: COORD[s]=(REAL[s][0],REAL[s][1])
    cust=cfg["customers"]
    for c in cust: COORD[c[0]]=(c[2],c[3])
    VILL=[c[0] for c in cust]

    # nodes
    NODES={"meta":{"instance":variant,"coord_system":"WGS84","desc":cfg["desc"],
                   "note":"变体:真实锚点+片区插值坐标,coord_src标注"},
           "stations":[{"id":s,"name":REAL[s][2],"lon":COORD[s][0],"lat":COORD[s][1],
                        "is_drone_station":True,"is_hub":(s in HUB),"confidence":REAL[s][3]} for s in SU],
           "customers":[{"id":c[0],"name":c[1],"lon":c[2],"lat":c[3],
                         "coord_src":"real" if c[0] in REAL else "interp","is_agri_hub":c[4]} for c in cust]}
    json.dump(NODES,open(os.path.join(D,"case_customers.json"),"w",encoding="utf-8"),ensure_ascii=False,indent=1)

    # 距离
    ids=list(COORD.keys())
    dd={a:{b:haversine(COORD[a],COORD[b]) for b in ids} for a in ids}
    json.dump({"meta":{"instance":variant,"type":"haversine_WGS84_km","road_factor":1.3},"drone_distance":dd},
              open(os.path.join(D,"case_distance.json"),"w",encoding="utf-8"),ensure_ascii=False,indent=1)

    # 需求
    demand={"metadata":{"unit":"kg","seed":SEED,"coord_system":"WGS84",
            "conv":{"w_parcel":W_PARCEL,"w_agri":W_AGRI,"drone_share":{"d":SHARE_D,"u":SHARE_U,"a":SHARE_A}},
            "timeliness_group":"A_high_sensitive","d_u_hub":"18:00",**GROUP},"villages":{}}
    for c in cust:
        cid=c[0]; is_agri=c[4]
        if is_agri:
            inb=random.randint(30,55);outb=int(inb*random.uniform(0.45,0.60));ar=random.uniform(0.45,0.70)
        else:
            inb=random.randint(30,55);outb=int(inb*random.uniform(0.32,0.42));ar=random.uniform(0.10,0.25)
        qd=perturb(inb*W_PARCEL*SHARE_D)
        qu=perturb(outb*(1-ar)*W_PARCEL*SHARE_U)
        qa=perturb(outb*ar*W_AGRI*SHARE_A)
        e=random.randint(M("08:00"),M("14:00"));l=e+random.randint(GROUP["win_lo"],GROUP["win_hi"])
        rd=random.randint(M("07:00"),M("09:00"));ra=random.randint(M("06:00"),M("10:00"))
        demand["villages"][cid]={"name":c[1],"q_d":qd,"q_u":qu,"q_a":qa,
            "chi_d":int(qd>0),"chi_u":int(qu>0),"chi_a":int(qa>0),
            "e_i":hm(e),"l_i":hm(l),"xi_bar":GROUP["xi_bar"],"r_d":hm(rd),"d_d":hm(rd+random.randint(180,300)),
            "r_a":hm(ra),"v_a":round(random.uniform(8,25),1),"s_i":random.randint(2,5),
            "d_a_spoil":hm(ra+random.randint(360,600)),"is_agri_hub":is_agri,"coord_src":"real" if cid in REAL else "interp"}
    json.dump(demand,open(os.path.join(D,"case_demand.json"),"w",encoding="utf-8"),ensure_ascii=False,indent=1)

    # 班次
    DWELL={"S0":5,"F001":3,"V001":2,"V002":2,"V005":2}
    def seg_time(a,b):
        km=dd[a][b]*1.3;kmh=CRUISE["urban"] if (a=="S0" or b=="S0") else CRUISE["rural"]
        return km/kmh*60.0
    def build_trips(rid,stops,direction,tag,headway,window):
        trips=[];t0,tend=M(window[0]),M(window[1]);idx=0;dep0=t0
        while dep0<=tend:
            ev=[];t=dep0
            for i,s in enumerate(stops):
                if i==0: arr=None;dep=t
                else:
                    run=seg_time(stops[i-1],s);arr=t+run;dwell=DWELL.get(s,2)
                    dep=(arr+dwell) if i<len(stops)-1 else None;t=dep if dep is not None else arr
                ev.append({"station":s,"arr":None if arr is None else hm(arr),"dep":None if dep is None else hm(dep)})
            trips.append({"trip_id":"%s_%s_t%d"%(rid,tag,idx+1),"route":rid,"direction":direction,
                          "stops":ev,"cap_r_passenger":25});idx+=1;dep0+=headway
        return trips
    bus={"meta":{"instance":variant,"coord_system":"WGS84","cruise_kmh":CRUISE,"dwell_min":DWELL,
          "timing_note":"站序+间隔真实值;站间时刻WGS84 haversine×1.3÷巡航反推","Qbar":_Qbar,"Hbar":_SLOTS},
         "routes":{},"trips":[]}
    for rid,r in cfg["routes"].items():
        bus["routes"][rid]={"name":r["name"],"stations_fwd":r["stations"],"stations_bwd":r["stations"][::-1],
                            "headway_min":r["headway"],"service_window":r["window"]}
        bus["trips"]+=build_trips(rid,r["stations"],"+1","fwd",r["headway"],r["window"])
        bus["trips"]+=build_trips(rid,r["stations"][::-1],"-1","bwd",r["headway"],r["window"])
    for tr in bus["trips"]:
        st=tr["stops"];tr["segments"]=[{"l":"%s->%s"%(st[i]["station"],st[i+1]["station"]),
            "residual_cargo_kg":_Qbar,"drone_slots":_SLOTS} for i in range(len(st)-1)]
    json.dump(bus,open(os.path.join(D,"case_bus_network.json"),"w",encoding="utf-8"),ensure_ascii=False,indent=1)

    # 机队(全3类,fleet_max按变体)
    fm=cfg["fleet_max"]
    fleet={"meta":{"instance":variant,"types":["K1","K2","K3"]},
      "types":{
       "K1":{"name":"长续航轻载","cruise_speed_km_min":1.5,"payload_max_kg":5,"battery_wh":900,"reserve_ratio":0.20,
             "power_curve":[[0,8],[5,12]],"power_hover_wh_min":10,"slots_occupied":1,"fleet_max":fm["K1"],
             "op_times_min":{"off":0.5,"load":1,"prep":1,"land":0.5,"unload":1,"swap":1.5,"board":0.5},
             "cost_fix":80,"cost_fly_km":0.3,"cost_energy_wh":0.0008,"cost_op":2,"cost_wait_min":0.05},
       "K2":{"name":"中程综合","cruise_speed_km_min":1.0,"payload_max_kg":20,"battery_wh":1500,"reserve_ratio":0.20,
             "power_curve":[[0,15],[20,28]],"power_hover_wh_min":20,"slots_occupied":2,"fleet_max":fm["K2"],
             "op_times_min":{"off":1,"load":2,"prep":1,"land":1,"unload":2,"swap":2,"board":1},
             "cost_fix":150,"cost_fly_km":0.5,"cost_energy_wh":0.0008,"cost_op":3,"cost_wait_min":0.08},
       "K3":{"name":"短续航高载","cruise_speed_km_min":0.83,"payload_max_kg":30,"battery_wh":1200,"reserve_ratio":0.25,
             "power_curve":[[0,20],[30,40]],"power_hover_wh_min":30,"slots_occupied":3,"fleet_max":fm["K3"],
             "op_times_min":{"off":1,"load":2,"prep":1.5,"land":1,"unload":2,"swap":2.5,"board":1},
             "cost_fix":200,"cost_fly_km":0.7,"cost_energy_wh":0.0008,"cost_op":4,"cost_wait_min":0.10}},
      "global_op":{"delta_cug_min":3,"delta_tf_min":5}}
    json.dump(fleet,open(os.path.join(D,"case_drone_fleet.json"),"w",encoding="utf-8"),ensure_ascii=False,indent=1)

    # 备用车
    def chunk(l,n): return [l[i:i+n] for i in range(0,len(l),n)]
    groups=chunk(VILL,4)
    backup={"meta":{"instance":variant,"note":"G0全覆盖;低成本高服务损失","N_aux_max":len(groups)+1},
            "routes":[{"route_id":"g%d"%(i+1),"villages":g,"cost_aux":round(C_AUX*len(g)+30,1),
                       "loss_aux":round(L_AUX*len(g),1)} for i,g in enumerate(groups)]}
    backup["routes"].append({"route_id":"g_all","villages":VILL,"cost_aux":round(C_AUX*len(VILL)+60,1),"loss_aux":round(L_AUX*len(VILL),1)})
    json.dump(backup,open(os.path.join(D,"case_backup_routes.json"),"w",encoding="utf-8"),ensure_ascii=False,indent=1)

    # 成本
    cost={"meta":{"instance":variant,"view":"系统增量"},
          "cargo":{"c_unit_bl_per_kg":0.05,"c_hold_d_per_kg_min":0.002,"c_hold_u_per_kg_min":0.002,"c_hold_a_per_kg_min":0.0},
          "ride":{"c_ride_arc":0.0},"penalty":{"c_pen_per_min_kg":0.3}}
    json.dump(cost,open(os.path.join(D,"case_cost_params.json"),"w",encoding="utf-8"),ensure_ascii=False,indent=1)

    # meta
    qd=[demand["villages"][v]["q_d"] for v in VILL];qu=[demand["villages"][v]["q_u"] for v in VILL];qa=[demand["villages"][v]["q_a"] for v in VILL]
    meta={"instance":variant,"seed":SEED,"coord_system":"WGS84","desc":cfg["desc"],
          "sets":{"V":VILL,"SU":SU,"H":HUB,"K":["K1","K2","K3"],"s0":S0},
          "planning_horizon":["06:00","18:32"],
          "norm_scales":{"T_d":240,"T_u":240,"T_L":60,
            "Q_d":round(sum(qd)/len(VILL),2),"Q_u":round(sum(qu)/len(VILL),2),
            "Q_a":round(sum(qa)/len(VILL),2),"Q_tot":round((sum(qd)+sum(qu)+sum(qa))/len(VILL),2),
            "Lambda":round(sum(qa[i]*demand["villages"][VILL[i]]["v_a"] for i in range(len(VILL)))/len(VILL),2)}}
    json.dump(meta,open(os.path.join(D,"case_meta.json"),"w",encoding="utf-8"),ensure_ascii=False,indent=1)

    # 摘要
    tot=[demand["villages"][v]["q_d"]+demand["villages"][v]["q_u"]+demand["villages"][v]["q_a"] for v in VILL]
    print("[%s] 客户%d 起降站%d 班次%d | q_d均%.2f q_tot均%.2f max_tot%.2f(K1载5)"%(
        variant,len(VILL),len(SU),len(bus["trips"]),meta["norm_scales"]["Q_d"],meta["norm_scales"]["Q_tot"],max(tot)))
    print("   起降站->客户最近距离(km):")
    for s in SU:
        if s=="S0": continue
        near=sorted((dd[s][v] for v in VILL))[:1]
    for v in VILL:
        nd=min(dd[s][v] for s in SU if s!="S0")
        print("     %s 离最近起降站%.1fkm 总载荷%.2f"%(v,nd,demand["villages"][v]["q_d"]+demand["villages"][v]["q_u"]+demand["villages"][v]["q_a"]))

for name,cfg in VARIANTS.items():
    gen(name,cfg)
print("\n两变体已生成 data_sparse/ 和 data_dispersed/ (与Case同结构,复用solve_case.py)")
