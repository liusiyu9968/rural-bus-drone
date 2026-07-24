#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
规模递增实例生成器 —— S30/M50/M75/L100/L150,供Gurobi崩溃边界测试+算法对比。
真实坐标骨架:起降站取自真实乡镇/花木节点,客户从上一篇300村真实经纬度按距离分配。
起降站按经度串成公交走廊(双向),客户围绕最近起降站(保证RANGE内可达)。输出 data_<scale>/case_*.json。
"""
import json, os, math, random

SEED=20260701
PREV=r"C:\Users\67594\.cursor\muyang_new\data_xlarge\instance_xlarge_nodes.json"
ND=json.load(open(PREV,encoding="utf-8"))
VS=ND["village_nodes"]; TS=ND["town_nodes"]

# S0=汽车东站(真实城区东,WGS84近似); 起降站池=花木/乡镇真实点(按经度分布选)
S0_LL=(118.7920,34.1080)
# 起降站候选(真实乡镇坐标,覆盖花木带到潼阳,经度118.58~118.79)
ST_POOL=[("D_yanji",118.5873,34.1627,"颜集"),("D_xinhe",118.6546,34.1835,"新河"),
         ("D_zhaxia",118.7433,34.1675,"扎下花木"),("D_miaotou",118.6988,34.2090,"庙头"),
         ("D_tongyang",118.6205,34.2709,"潼阳"),("D_huamu",118.7526,34.1595,"花木大世界"),
         ("D_fenshui",118.7455,34.1617,"分水"),("D_nietou",118.7023,34.1754,"埝头"),
         ("D_gaoxu",118.55,34.05,"高墟"),("D_longmiao",118.62,34.30,"龙庙"),
         ("D_wanpi",118.80,34.20,"万匹")]

SCALES={"s30":(30,4),"m50":(50,6),"m75":(75,7),"l100":(100,9),"l150":(150,11)}

W_PARCEL,W_AGRI=2.0,4.0
SHARE=(0.06,0.10,0.25)   # 同Case正常份额
GROUP={"win_lo":60,"win_hi":90,"xi_bar":15}
CRUISE={"urban":25.0,"rural":30.0}
RESID,PAX_KG,GC,SLOTS=0.40,25.0,0.75,3
Qbar=round(25*RESID*PAX_KG*GC,1)
C_AUX,L_AUX=45.0,3.2
RANGE_KM=9.0

def hav(a,b):
    (lo1,la1),(lo2,la2)=a,b;R=6371.0
    p1,p2=math.radians(la1),math.radians(la2)
    dphi=math.radians(la2-la1);dl=math.radians(lo2-lo1)
    h=math.sin(dphi/2)**2+math.cos(p1)*math.cos(p2)*math.sin(dl/2)**2
    return round(2*R*math.asin(math.sqrt(h)),3)
def M(s):h,x=s.split(":");return int(h)*60+int(x)
def hm(t):t=int(round(t));return "%02d:%02d"%(t//60,t%60)

def gen(scale,ncust,nst):
    random.seed(SEED)
    D=os.path.join(os.path.dirname(__file__),"data_%s"%scale)
    os.makedirs(D,exist_ok=True)
    # 起降站: S0 + 前nst个池站(按经度排序,均匀覆盖)
    pool=sorted(ST_POOL,key=lambda z:z[1])[:nst]
    SU=["S0"]+[p[0] for p in pool]
    COORD={"S0":S0_LL}
    for pid,lo,la,nm in pool: COORD[pid]=(lo,la)
    stname={"S0":"汽车东站CDC"}; stname.update({p[0]:p[3] for p in pool})
    # 客户: 从300村选离任一起降站<=RANGE的,取最近的ncust个
    launch=[p[0] for p in pool]
    cand=[]
    for v in VS:
        vll=(v["lon"],v["lat"])
        nd=min(hav(vll,COORD[s]) for s in launch)
        if nd<=RANGE_KM: cand.append((nd,v))
    cand.sort(key=lambda z:z[0])
    chosen=[v for _,v in cand[:ncust]]
    if len(chosen)<ncust:
        print("[%s] 警告:RANGE内村点仅%d<%d,放宽RANGE"%(scale,len(chosen),ncust))
    VILL=[]; custrec=[]
    for idx,v in enumerate(chosen):
        cid="c%d"%(idx+1); VILL.append(cid)
        COORD[cid]=(v["lon"],v["lat"])
        custrec.append((cid,v["name"],v["lon"],v["lat"]))
    # 需求(轻件末端口径,drone_share)
    demand={"metadata":{"unit":"kg","seed":SEED,"coord_system":"WGS84",
            "conv":{"w_parcel":W_PARCEL,"w_agri":W_AGRI,"drone_share":{"d":SHARE[0],"u":SHARE[1],"a":SHARE[2]}},
            "timeliness_group":"A_high_sensitive","d_u_hub":"18:00","v_i":1.3,"lambda_i":0.035,**GROUP},"villages":{}}
    for cid,nm,lo,la in custrec:
        is_agri=random.random()<0.4
        if is_agri: inb=random.randint(30,55);outb=int(inb*random.uniform(0.45,0.60));ar=random.uniform(0.45,0.70)
        else: inb=random.randint(40,70);outb=int(inb*random.uniform(0.32,0.42));ar=random.uniform(0.10,0.25)
        pf=lambda mu:round(mu*min(1.4,max(0.6,random.gauss(1.0,0.15))),2)
        qd=pf(inb*W_PARCEL*SHARE[0]);qu=pf(outb*(1-ar)*W_PARCEL*SHARE[1]);qa=pf(outb*ar*W_AGRI*SHARE[2])
        e=random.randint(M("08:00"),M("14:00"));l=e+random.randint(GROUP["win_lo"],GROUP["win_hi"])
        rd=random.randint(M("07:00"),M("09:00"));ra=random.randint(M("06:00"),M("10:00"))
        demand["villages"][cid]={"name":nm,"q_d":qd,"q_u":qu,"q_a":qa,
            "chi_d":int(qd>0),"chi_u":int(qu>0),"chi_a":int(qa>0),
            "e_i":hm(e),"l_i":hm(l),"xi_bar":GROUP["xi_bar"],"r_d":hm(rd),"d_d":hm(rd+random.randint(180,300)),
            "r_a":hm(ra),"v_a":round(random.uniform(8,25),1),"s_i":random.randint(2,5),
            "d_a_spoil":hm(ra+random.randint(360,600)),"is_agri_hub":is_agri,"coord_src":"real"}
    # 节点
    NODES={"meta":{"instance":scale,"coord_system":"WGS84","desc":"%d客户%d起降站,真实坐标骨架"%(ncust,nst)},
           "stations":[{"id":s,"name":stname[s],"lon":COORD[s][0],"lat":COORD[s][1],
                        "is_drone_station":True,"is_hub":(s=="S0")} for s in SU],
           "customers":[{"id":c[0],"name":c[1],"lon":c[2],"lat":c[3],"coord_src":"real"} for c in custrec]}
    # 距离
    ids=list(COORD.keys())
    dd={a:{b:hav(COORD[a],COORD[b]) for b in ids} for a in ids}
    # 班次: 起降站按经度串成主干走廊(S0在东端),双向; 走廊=S0->各起降站(经度降序)
    corridor=["S0"]+[p[0] for p in sorted(pool,key=lambda z:-z[1])]  # 经度降序=从城区向西
    DWELL={s:(5 if s=="S0" else 3) for s in SU}
    def seg_time(a,b):
        km=dd[a][b]*1.3;kmh=CRUISE["urban"] if (a=="S0" or b=="S0") else CRUISE["rural"]
        return km/kmh*60.0
    def build(route,stops,direction,tag,hw,win):
        trips=[];t0,te=M(win[0]),M(win[1]);idx=0;dep=t0
        while dep<=te:
            ev=[];t=dep
            for i,s in enumerate(stops):
                if i==0:arr=None;dp=t
                else:
                    run=seg_time(stops[i-1],s);arr=t+run;dw=DWELL.get(s,2)
                    dp=(arr+dw) if i<len(stops)-1 else None;t=dp if dp is not None else arr
                ev.append({"station":s,"arr":None if arr is None else hm(arr),"dep":None if dp is None else hm(dp)})
            trips.append({"trip_id":"%s_%s_t%d"%(route,tag,idx+1),"route":route,"direction":direction,"stops":ev,"cap_r_passenger":25})
            idx+=1;dep+=hw
        return trips
    HW=20
    bus={"meta":{"instance":scale,"coord_system":"WGS84","cruise_kmh":CRUISE,"dwell_min":DWELL,
          "timing_note":"起降站串成走廊,站间时刻haversine×1.3÷巡航反推","Qbar":Qbar,"Hbar":SLOTS},
         "routes":{"R_main":{"name":"主干走廊","stations_fwd":corridor,"stations_bwd":corridor[::-1],
                             "headway_min":HW,"service_window":["06:00","18:30"]}},"trips":[]}
    bus["trips"]+=build("R_main",corridor,"+1","fwd",HW,["06:00","18:30"])
    bus["trips"]+=build("R_main",corridor[::-1],"-1","bwd",HW,["06:00","18:30"])
    for tr in bus["trips"]:
        st=tr["stops"];tr["segments"]=[{"l":"%s->%s"%(st[i]["station"],st[i+1]["station"]),
            "residual_cargo_kg":Qbar,"drone_slots":SLOTS} for i in range(len(st)-1)]
    # 机队(随规模放大上限)
    fm={"K1":max(3,nst),"K2":max(4,nst+1),"K3":max(4,nst+1)}
    fleet={"meta":{"instance":scale,"types":["K1","K2","K3"]},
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
    # 备用车
    def chunk(l,n):return [l[i:i+n] for i in range(0,len(l),n)]
    # 备用车: 单客户兜底路线(每客户一条),使任意未覆盖客户集可无冲突精确兜底→启发式解编码干净
    backup={"meta":{"instance":scale,"note":"单客户兜底,每客户一条备用路线;C-COV可精确覆盖任意子集","N_aux_max":len(VILL)},
            "routes":[{"route_id":"g_%s"%v,"villages":[v],"cost_aux":round(C_AUX+30,1),"loss_aux":round(L_AUX,1)} for v in VILL]}
    cost={"meta":{"instance":scale,"view":"系统增量"},"cargo":{"c_unit_bl_per_kg":0.05,"c_hold_d_per_kg_min":0.002,"c_hold_u_per_kg_min":0.002,"c_hold_a_per_kg_min":0.0},"ride":{"c_ride_arc":0.0},"penalty":{"c_pen_per_min_kg":0.3}}
    qd=[demand["villages"][v]["q_d"] for v in VILL];qu=[demand["villages"][v]["q_u"] for v in VILL];qa=[demand["villages"][v]["q_a"] for v in VILL]
    meta={"instance":scale,"seed":SEED,"coord_system":"WGS84","sets":{"V":VILL,"SU":SU,"H":["S0"],"K":["K1","K2","K3"],"s0":"S0"},
          "planning_horizon":["06:00","18:30"],
          "norm_scales":{"T_d":240,"T_u":240,"T_L":60,"Q_d":round(sum(qd)/len(VILL),2),"Q_u":round(sum(qu)/len(VILL),2),
            "Q_a":round(sum(qa)/len(VILL),2),"Q_tot":round((sum(qd)+sum(qu)+sum(qa))/len(VILL),2),
            "Lambda":round(sum(qa[i]*demand["villages"][VILL[i]]["v_a"] for i in range(len(VILL)))/len(VILL),2)}}
    for nm,obj in [("customers",NODES),("demand",demand),
                   ("distance",{"meta":{"instance":scale,"type":"haversine_WGS84_km","road_factor":1.3},"drone_distance":dd}),
                   ("bus_network",bus),("drone_fleet",fleet),("backup_routes",backup),("cost_params",cost),("meta",meta)]:
        json.dump(obj,open(os.path.join(D,"case_%s.json"%nm),"w",encoding="utf-8"),ensure_ascii=False,indent=1)
    print("[%s] 客户%d 起降站%d 走廊%d站 班次%d | q_tot均%.2f"%(scale,len(VILL),len(SU),len(corridor),len(bus["trips"]),meta["norm_scales"]["Q_tot"]))

for sc,(n,k) in SCALES.items():
    gen(sc,n,k)
print("\n规模实例已生成 data_s30/m50/m75/l100/l150 (真实坐标骨架,复用solve_core.run)")
