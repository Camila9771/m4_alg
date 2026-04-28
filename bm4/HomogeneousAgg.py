# %%
from Ref.TCLCluster import *
from Ref.ESCluster import *
from Ref.EVCluster import *
from Ref.PVCluster import *
from Ref.TLCluster import *
from Ref.MTCluster import *
import matplotlib.pyplot as plt
import time
import json
from pathlib import Path


# %%
# dim, deltaT, tNow = 3, 0.5, 10
# %%
# np.random.seed(0)
# %%
def load_config(filepath):
    if isinstance(filepath, dict):
        return filepath
    with open(filepath, "r", encoding="utf-8") as f:
        config = json.load(f)
    return config


def _json_default(obj):
    if isinstance(obj, np.integer):
        return int(obj)
    if isinstance(obj, np.floating):
        return float(obj)
    if isinstance(obj, np.ndarray):
        return obj.tolist()
    raise TypeError(f"Object of type {obj.__class__.__name__} is not JSON serializable")


def _as_1d_float(values, name):
    arr = np.asarray(values, dtype=float)
    if arr.ndim == 0:
        return arr.reshape(1)
    if arr.ndim == 1:
        return arr
    if arr.ndim == 2:
        if 1 in arr.shape:
            return arr.reshape(-1)
        return arr[:, -1]
    raise ValueError(
        f"{name} must be scalar, 1D, or 2D numeric array. Got shape {arr.shape}"
    )


def _as_scalar(value, name):
    flat = np.asarray(value, dtype=float).reshape(-1)
    if flat.size != 1:
        raise ValueError(
            f"{name} must be scalar or size-1 array, got length {flat.size}"
        )
    return float(flat[0])


def _as_scalar_or_dim_column(value, dim, name):
    arr = np.asarray(value, dtype=float)
    if arr.ndim == 0:
        return float(arr)
    flat = arr.reshape(-1)
    if flat.size == 1:
        return float(flat[0])
    if flat.size == dim:
        return flat.reshape(-1, 1)
    raise ValueError(
        f"{name} must be scalar/size-1 or length {dim}, got length {flat.size}"
    )


# %%
def getTCLGroupFromJson(filepath):
    config = load_config(filepath)

    # 读取全局参数
    g = config["global"]
    dim = g["dim"]
    deltaT = g["deltaT"]
    tNow = g["tNow"]
    TCLNum = g["TCLNum"]
    pDownBound = g["pDownBound"]
    p0 = g["p0"]

    # 处理环境温度：优先使用已经按当前时间尺度生成的 dim 点预测序列；
    # 兼容旧配置中按 30 分钟粒度给出的全天温度序列。
    env_values = _as_1d_float(g["EnvTemp"], "global.EnvTemp")
    if env_values.size == dim:
        EnvTemp = env_values
    else:
        start = int(2 * float(tNow))
        end = start + dim
        if end > env_values.size:
            raise ValueError(
                f"global.EnvTemp length {env_values.size} cannot cover window [{start}, {end}) for dim={dim}"
            )
        EnvTemp = env_values[start:end]

    # 创建TCL对象
    TCLGroup = []
    for idx, tcl_data in enumerate(config["tcl_list"]):
        tcl = TCL(
            dim=dim,
            Ca=_as_scalar(tcl_data["Ca"], f"tcl_list[{idx}].Ca"),
            Cm=_as_scalar(tcl_data["Cm"], f"tcl_list[{idx}].Cm"),
            Ra=_as_scalar(tcl_data["Ra"], f"tcl_list[{idx}].Ra"),
            Rm=_as_scalar(tcl_data["Rm"], f"tcl_list[{idx}].Rm"),
            yita=_as_scalar(tcl_data["yita"], f"tcl_list[{idx}].yita"),
            EnvTemp=EnvTemp,
            pUp=_as_scalar_or_dim_column(
                tcl_data["pUpBound"], dim, f"tcl_list[{idx}].pUpBound"
            ),
            pDown=_as_scalar_or_dim_column(pDownBound, dim, "global.pDownBound"),
            xUp=_as_scalar_or_dim_column(tcl_data["xUp"], dim, f"tcl_list[{idx}].xUp"),
            xDown=_as_scalar_or_dim_column(
                tcl_data["xDown"], dim, f"tcl_list[{idx}].xDown"
            ),
            p0=_as_scalar(p0, "global.p0"),
            Ta0=_as_scalar(tcl_data["Ta0"], f"tcl_list[{idx}].Ta0"),
            Tm0=_as_scalar(tcl_data["Tm0"], f"tcl_list[{idx}].Tm0"),
            deltaT=deltaT,
        )

        feasibleState = checkIndividualVBFeasible(tcl)
        if feasibleState != "infeasible":
            TCLGroup.append(tcl)
        else:
            print(f"TCL {tcl_data['id']} is infeasible")

        if len(TCLGroup) == TCLNum:
            break

    print(f"TCLNum: {len(TCLGroup)}")
    return TCLGroup


# %%
def getESGroupFromJson(filepath: str):
    config = load_config(filepath)

    # 读取全局参数
    g = config["global"]
    dim = g["dim"]
    deltaT = g["deltaT"]
    ESNum = g["ESNum"]
    p0 = g["p0"]
    xDownTFlag = g.get("xDownTFlag", False)

    # 创建ES对象
    ESGroup = []
    for es_data in config["es_list"]:
        es = ES(
            capacity=es_data["capacity"],
            dim=dim,
            a=es_data["a"],
            pChargeUpBound=es_data["pChargeUpBound"],
            pDischargeUpBound=es_data["pDischargeUpBound"],
            xUp=es_data["xUp"],
            xDown=es_data["xDown"],
            yitaCharge=es_data["yitaCharge"],
            yitaDischarge=es_data["yitaDischarge"],
            p0=p0,
            x0=es_data["x0"],
            deltaT=deltaT,
            xDownTFlag=xDownTFlag,
            pChargeDownBound=es_data["pChargeDownBound"],
        )

        feasibleState = checkIndividualVBFeasible(es)
        if feasibleState != "infeasible":
            ESGroup.append(es)
        else:
            print(f"ES {es_data['id']} ({es_data['name']}) is infeasible")

        if len(ESGroup) == ESNum:
            break

    print(f"ESNum: {len(ESGroup)}")
    return ESGroup


# %%
def getEVGroupFromJson(filepath):
    config = load_config(filepath)

    # 解析全局参数
    global_config = config["global"]
    dim = global_config["dim"]
    deltaT = global_config["deltaT"]
    tNowDatetime = datetime.datetime.fromisoformat(global_config["tNow"])
    EVNum = global_config["EVNum"]

    print(f"tNowDatetime: {tNowDatetime}")

    # 解析EV列表
    EVGroup = []
    for ev_data in config["ev_list"]:
        tArrive = datetime.datetime.fromisoformat(ev_data["tArrive"])
        tLeave = datetime.datetime.fromisoformat(ev_data["tLeave"])

        ev = EV(
            tNow=tNowDatetime,
            tArrive=tArrive,
            tLeave=tLeave,
            batteryCapacity=ev_data["batteryCapacity"],
            xExp=ev_data["xExp"],
            dim=dim,
            a=ev_data["a"],
            pChargeUpBound=ev_data["pChargeUpBound"],
            pDischargeUpBound=ev_data["pDischargeUpBound"],
            xUp=ev_data["xUp"],
            xDown=ev_data["xDown"],
            yitaCharge=ev_data["yitaCharge"],
            yitaDischarge=ev_data["yitaDischarge"],
            p0=ev_data["p0"],
            x0=ev_data["x0"],
            deltaT=deltaT,
        )

        feasibleState = checkIndividualVBFeasible(ev)
        if feasibleState != "infeasible":
            EVGroup.append(ev)
        else:
            print(f"EV {ev_data['id']} ({ev_data['name']}) is infeasible")

        if len(EVGroup) == EVNum:
            break

    print(f"EVNum:\n {len(EVGroup)}")
    return EVGroup


# %%
def getPVGroupFromJson(filepath):
    config = load_config(filepath)

    # 解析全局参数
    global_config = config["global"]
    dim = global_config["dim"]
    PVNum = global_config["PVNum"]

    # 解析PV列表
    PVGroup = []
    for pv_data in config["pv_list"]:
        pUp = np.array(pv_data["pUp"]).reshape(-1, 1)
        pDown = np.array(pv_data["pDown"]).reshape(-1, 1)

        pv = PV(dim, pUp, pDown)

        feasibleState = checkIndividualVGFeasible(pv)
        if feasibleState != "infeasible":
            PVGroup.append(pv)
        else:
            print(f"PV {pv_data['id']} ({pv_data['name']}) is infeasible")

        if len(PVGroup) == PVNum:
            break

    print(f"PVNum:\n {len(PVGroup)}")
    return PVGroup


# %%
def getTLGroupFromJson(filepath):
    config = load_config(filepath)

    # 解析全局参数
    global_config = config["global"]
    dim = global_config["dim"]
    deltaT = global_config["deltaT"]
    TLNum = global_config["TLNum"]

    # 解析TL列表
    TLGroup = []
    for tl_data in config["tl_list"]:
        tl = TL(
            ENeed=tl_data["ENeed"],
            deltaT=deltaT,
            dim=dim,
            pUp=tl_data["pUp"],
            pDown=tl_data["pDown"],
            p0=tl_data["p0"],
        )

        feasibleState = checkIndividualVGFeasible(tl)
        if feasibleState != "infeasible":
            TLGroup.append(tl)
        else:
            print(f"TL {tl_data['id']} ({tl_data['name']}) is infeasible")

        if len(TLGroup) == TLNum:
            break

    print(f"TLNum:\n {len(TLGroup)}")
    return TLGroup


# %%
def getMTGroupFromJson(filepath):
    config = load_config(filepath)

    # 解析全局参数
    global_config = config["global"]
    dim = global_config["dim"]
    MTNum = global_config["MTNum"]

    # 解析MT列表
    MTGroup = []
    for mt_data in config["mt_list"]:
        mt = MT(dim=dim, pUp=mt_data["pUp"], pDown=mt_data["pDown"])

        feasibleState = checkIndividualVGFeasible(mt)
        if feasibleState != "infeasible":
            MTGroup.append(mt)
        else:
            print(f"MT {mt_data['id']} ({mt_data['name']}) is infeasible")

        if len(MTGroup) == MTNum:
            break

    print(f"MTNum:\n {len(MTGroup)}")
    return MTGroup


# %%
def getRLGroupFromJson(filepath):
    config = load_config(filepath)

    # 解析全局参数
    global_config = config["global"]
    dim = global_config["dim"]
    RLNum = global_config["RLNum"]

    # 解析RL列表
    RLGroup = []
    for rl_data in config["rl_list"]:
        # RL和MT使用相同的类结构
        rl = MT(dim=dim, pUp=rl_data["pUp"], pDown=rl_data["pDown"])

        feasibleState = checkIndividualVGFeasible(rl)
        if feasibleState != "infeasible":
            RLGroup.append(rl)
        else:
            print(f"RL {rl_data['id']} ({rl_data['name']}) is infeasible")

        if len(RLGroup) == RLNum:
            break

    print(f"RLNum:\n {len(RLGroup)}")
    return RLGroup


# %%
def run_homogeneous_aggregation_data(inputFilePath):
    config = load_config(inputFilePath)
    description = config["description"]
    resource_type = config["resource_type"]
    location = config.get("location", "node_1")
    print(f"Description: {description}")
    print(f"Resource Type: {resource_type}")

    g = config["global"]
    dim = g["dim"]
    deltaT = g["deltaT"]
    tNow = g["tNow"]
    print(f"Global Parameters - dim: {dim}, deltaT: {deltaT}, tNow: {tNow}")
    tNow = tNow.isoformat() if hasattr(tNow, "isoformat") else str(tNow)

    if resource_type == "EV":
        EVGroup = getEVGroupFromJson(inputFilePath)
        EVF0, EVH0, EVSumBeta, EVSumT, EVBetaArray, EVTArray = getEVFH(EVGroup)
        deleteColumnsGroups = []
        deleteColumnsList = []
        for ev in EVGroup:
            deleteColumns = ev.deleteColumns
            if deleteColumns not in deleteColumnsList:
                deleteColumnsList.append(deleteColumns)
                EVF0_, EVH0_ = ev.getF_H_(EVF0, EVH0)
                deleteColumnsGroups.append(
                    {
                        "deleteColumns": list(deleteColumns)
                        if hasattr(deleteColumns, "__iter__")
                        else deleteColumns,
                        "F0_filtered": EVF0_.tolist(),
                        "H0_filtered": EVH0_.tolist(),
                    }
                )
        result = {
            "description": "HomogeneousAggregationResult",
            "resource_type": resource_type,
            "location": location,
            "global": {"dim": dim, "deltaT": deltaT, "tNow": tNow},
            "EVResults": {
                "F0": EVF0.tolist(),
                "H0": EVH0.tolist(),
                "SumBeta": EVSumBeta.tolist(),
                "SumT": EVSumT.tolist(),
                "EVNum": len(EVGroup),
                "deleteColumnsGroups": deleteColumnsGroups,
            },
        }
    else:
        if resource_type == "TCL":
            FRGroup = getTCLGroupFromJson(inputFilePath)
            FRF, FRH, FRBetaArray, FRTArray = getTCLFH(FRGroup)
        elif resource_type == "ES":
            FRGroup = getESGroupFromJson(inputFilePath)
            FRF, FRH, FRBetaArray, FRTArray = getESFH(FRGroup, t=1)
        elif resource_type == "PV":
            FRGroup = getPVGroupFromJson(inputFilePath)
            FRF, FRH, FRBetaArray, FRTArray = getPVFH(FRGroup)
        elif resource_type == "TL":
            FRGroup = getTLGroupFromJson(inputFilePath)
            FRF, FRH, FRBetaArray, FRTArray = getTLFH(FRGroup)
        elif resource_type == "MT":
            FRGroup = getMTGroupFromJson(inputFilePath)
            FRF, FRH, FRBetaArray, FRTArray = getMTFH(FRGroup)
        elif resource_type == "RL":
            FRGroup = getRLGroupFromJson(inputFilePath)
            FRF, FRH, FRBetaArray, FRTArray = getMTFH(FRGroup)
        else:
            raise ValueError(f"Unknown resource type: {resource_type}")

        print(f"FRF:\n {FRF}")
        print(f"FRH:\n {FRH}")
        result = {
            "description": "HomogeneousAggregationResult",
            "resource_type": resource_type,
            "location": location,
            "global": {"dim": dim, "deltaT": deltaT, "tNow": tNow},
            "FHResults": {"F": FRF.tolist(), "H": FRH.tolist()},
        }

    return result


def run_homogeneous_aggregation(inputFilePath, outputFilePath=None):
    result = run_homogeneous_aggregation_data(inputFilePath)
    resource_type = result["resource_type"]

    if outputFilePath is None:
        outputFilePath = (
            f"HomoAggOutput/homogeneous_aggregation_result_{resource_type.lower()}.json"
        )

    Path(outputFilePath).parent.mkdir(parents=True, exist_ok=True)
    with open(outputFilePath, "w", encoding="utf-8") as f:
        json.dump(result, f, indent=2, ensure_ascii=False, default=_json_default)
    print(f"Aggregation result saved to {outputFilePath}")
    return result


if __name__ == "__main__":
    run_homogeneous_aggregation(
        "input/ev_config.json", "HomoAggOutput/homogeneous_aggregation_result_ev.json"
    )
# %% [markdown]
# 1.TCL
# %%
# EnvTemp = [29,29,29,29,29,29,29,29,29,29,28,28,28,29,29,30,30,31,32,32,32,32,33,33,33,33,34,34,34,34,33,33,33,33,33,32,32,31,31,30,30,30,30,29,29,29,29,29,29]
# EnvTemp = np.array(EnvTemp)[2*tNow:2*tNow+dim].reshape(-1,1)
# TCLNum = 10
# redundancy = 1.5
# sigma = 0.1
# RaMean = 5
# CaMean = 0.1
# RmMean = 3
# CmMean = 1
# yitaMean = 2
# pUpBoundMean = 1.5
# pDownBound = 0
# p0 = 0
# Ta0Mean = 26
# Tm0Mean = 26
# deltaTempMean = 2
# TCLGroup = getTCLGroup(dim,deltaT,EnvTemp,TCLNum,redundancy,sigma,RaMean,CaMean,RmMean,CmMean,yitaMean,pUpBoundMean,pDownBound,p0,Ta0Mean,Tm0Mean,deltaTempMean)
# TCLF, TCLH, TCLBetaArray, TCLTArray = getTCLFH(TCLGroup)
# print(f'TCLF:\n {TCLF}')
# print(f'TCLH:\n {TCLH}')
# %%
# # 使用示例
# TCLGroup = getTCLGroupFromJson('input/tcl_config.json')
#
# TCLF, TCLH, TCLBetaArray, TCLTArray = getTCLFH(TCLGroup)
# print(f'TCLF:\n {TCLF}')
# print(f'TCLH:\n {TCLH}')
# %% [markdown]
# 2.ES
# %%
# ESNum = 10
# redundancy = 1.5
# sigma = 0.01
# aMean = 1 ** deltaT
# capacityMean = 40
# pChargeUpBoundMean = 10
# pChargeDownBoundMean = -10
# pDischargeUpBoundMean = 0
# xUpMean = 0.8
# xDownMean = 0.15
# yitaChargeMean = 1
# yitaDischargeMean = 1
# p0 = 0
# x0Mean = 0.5
# M = pChargeUpBoundMean * ESNum * redundancy
# xDownTFlag = False
#
# ESGroup = getESGroup(dim, deltaT, ESNum, redundancy, sigma, aMean, capacityMean, pChargeUpBoundMean,pChargeDownBoundMean, pDischargeUpBoundMean, xUpMean, xDownMean, yitaChargeMean, yitaDischargeMean, p0, x0Mean, xDownTFlag)
# ESF, ESH, ESBetaArray, ESTArray = getESFH(ESGroup, t=1)
# print(f'ESF:\n{ESF}')
# print(f'ESH:\n{ESH}')
# %%
# ESGroup = getESGroupFromJson('input/es_config.json')
# ESF, ESH, ESBetaArray, ESTArray = getESFH(ESGroup, t=1)
# print(f'ESF:\n{ESF}')
# print(f'ESH:\n{ESH}')
# %% [markdown]
# 3.EV
# %%
# tNowDatetime = datetime.datetime(2024, 3, 28, tNow, 0)
# print(f'tNowDatetime: {tNowDatetime}')
# EVNum = 10
# redundancy = 1.5
# sigma = 0.01
#
# tArriveMean = datetime.datetime(2024, 3, 28, 9, 0)
# tLeaveMean = datetime.datetime(2024, 3, 28, 17, 0)
# batteryCapacityMean = 60
# xExpMean = 0.9
# aMean = 0.99 ** deltaT
# pChargeUpBoundMean = 20
# pDischargeUpBoundMean = 0
# xUpMean = 1
# xDownMean = 0.2
# yitaChargeMean = 0.95
# yitaDischargeMean = 0.9
# p0Mean = 0
# x0Mean = 0.3
#
# EVGroup = getEVGroup(tNowDatetime, dim, deltaT, EVNum, redundancy, sigma, tArriveMean, tLeaveMean, batteryCapacityMean, xExpMean, aMean, pChargeUpBoundMean, pDischargeUpBoundMean, xUpMean, xDownMean, yitaChargeMean, yitaDischargeMean, p0Mean, x0Mean)
#
# EVF0, EVH0, EVSumBeta, EVSumT, EVBetaArray, EVTArray = getEVFH(EVGroup)
# print(f'EVF0:\n{EVF0}')
# print(f'EVH0:\n{EVH0}')
# print(f'EVH0Pup:\n{EVH0[0:dim]}')
# %%
# # 使用示例
# EVGroup = getEVGroupFromJson('input/ev_config.json')
# EVF0, EVH0, EVSumBeta, EVSumT, EVBetaArray, EVTArray = getEVFH(EVGroup)
# print(f'EVF0:\n{EVF0}')
# print(f'EVH0:\n{EVH0}')
# %% [markdown]
# 4.PV
# %%
# tz='Asia/Shanghai'
# # 上海地区纬度、经度
# lat, lon = 31.251, 121.391
# # 创建本地对象，存储维度、经度、时区
# site = location.Location(lat, lon, tz=tz)
# # 获取辐照度数据，假设倾斜25度，和朝南的阵列
# irradiance = get_irradiance(site, '08-02-2023', 25, 180)
# IrradianceArray = irradiance['POA'].to_numpy()
# Irradiance = IrradianceArray[round(2*tNow):round(2*tNow+dim)].reshape(-1,1)
#
# PVNum = 10
# redundancy = 1.5
# sigma = 0.1
# areaMean = 20
# yitaMean = 0.25
# PVGroup = getPVGroup(dim, PVNum, redundancy, sigma, Irradiance, areaMean, yitaMean)
# PVF, PVH, PVBetaArray, PVTArray = getPVFH(PVGroup)
# print(f'PVF:\n{PVF}')
# print(f'PVH:\n{PVH}')
# %%
# # 使用示例
# PVGroup = getPVGroupFromJson('input/pv_config.json')
# PVF, PVH, PVBetaArray, PVTArray = getPVFH(PVGroup)
# print(f'PVF:\n{PVF}')
# print(f'PVH:\n{PVH}')
# %% [markdown]
# 5.TL
# %%
# TLNum = 10
# redundancy = 3
# sigma = 0.1
# ENeedMean = 7 * deltaT * dim
# pUpMean = 10
# pDownMean = 5
# p0 = 0
# TLGroup = getTLGroup(dim, deltaT, TLNum, redundancy, sigma, ENeedMean, pUpMean, pDownMean,p0)
# TLF, TLH, TLBetaArray, TLTArray = getTLFH(TLGroup)
# print(f'TLF:\n{TLF}')
# print(f'TLH:\n{TLH}')
# %%
# # 使用示例
# TLGroup, dim, deltaT = getTLGroupFromJson('input/tl_config.json')
# TLF, TLH, TLBetaArray, TLTArray = getTLFH(TLGroup)
# print(f'TLF:\n{TLF}')
# print(f'TLH:\n{TLH}')
# %% [markdown]
# 6.MT
# %%
# MTNum = 5
# redundancy = 1.5
# sigma = 0.1
# pUpMean = 10
# pDownMean = 5
# MTGroup = getMTGroup(dim,MTNum, redundancy, sigma, pUpMean, pDownMean)
# MTF, MTH, MTBetaArray, MTTArray = getMTFH(MTGroup)
# print(f'MTF:\n{MTF}')
# print(f'MTH:\n{MTH}')
# %%
# # 使用示例
# MTGroup = getMTGroupFromJson('input/mt_config.json')
# MTF, MTH, MTBetaArray, MTTArray = getMTFH(MTGroup)
# print(f'MTF:\n{MTF}')
# print(f'MTH:\n{MTH}')
# %% [markdown]
# 7.RL
# %%
# RLNum = 5
# redundancy = 1.5
# sigma = 0.1
# pUpMean = 10
# pDownMean = 5
# RLGroup = getMTGroup(dim,RLNum, redundancy, sigma, pUpMean, pDownMean)
# RLF, RLH, RLBetaArray, RLTArray = getMTFH(RLGroup)
# print(f'RLF:\n{RLF}')
# print(f'RLH:\n{RLH}')
# %%
# # 使用示例
# RLGroup = getRLGroupFromJson('input/rl_config.json')
# RLF, RLH, RLBetaArray, RLTArray = getMTFH(RLGroup)
# print(f'RLF:\n{RLF}')
# print(f'RLH:\n{RLH}')
