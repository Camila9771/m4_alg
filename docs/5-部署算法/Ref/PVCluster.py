"""
@Time : 2024/03/28 15:43
@Author : 杨宜龙
@Email : yilyang@foxmail.com
"""
import sys
import pandas as pd
from pvlib import irradiance
from pvlib import location

from .VG import *
from .VB import *


class PV(VirtualGenerator):
    pass


def get_irradiance(site_location, date, tilt, surface_azimuth):
    # 创建一天间隔10分钟的时间序列
    times = pd.date_range(date, freq='30min', periods=2 * 24, tz=site_location.tz)
    # 使用默认的内部模型生成晴天数据
    # get_ clearsky方法返回具有GHI、DNI和DHI值的数据表
    clearsky = site_location.get_clearsky(times)
    # 获取太阳方位角和天空顶点以传递到函数
    solar_position = site_location.get_solarposition(times=times)
    # 使用get_total_iradiance函数将GHI转换为POA
    POA_irradiance = irradiance.get_total_irradiance(
        surface_tilt=tilt,
        surface_azimuth=surface_azimuth,
        dni=clearsky['dni'],
        ghi=clearsky['ghi'],
        dhi=clearsky['dhi'],
        solar_zenith=solar_position['apparent_zenith'],
        solar_azimuth=solar_position['azimuth'])

    return pd.DataFrame({'GHI': clearsky['ghi'], 'POA': POA_irradiance['poa_global']})


def getPVArray(dim, PVNum, redundancy, sigma, Irradiance, areaMean, yitaMean):
    redPVNum = int(PVNum * redundancy)
    IrradianceArray = np.zeros((redPVNum, dim, 1))
    for i in range(redPVNum):
        noise = np.random.normal(0, sigma * Irradiance, Irradiance.shape)
        IrradianceNoisy = np.maximum(Irradiance + noise, 0)
        IrradianceArray[i] = IrradianceNoisy
    areaArray = np.random.normal(areaMean, sigma * areaMean, redPVNum)
    yitaArray = np.random.normal(yitaMean, sigma * yitaMean, redPVNum)
    yitaArray = np.where(yitaArray < 0, 0, yitaArray)
    return redPVNum, IrradianceArray, areaArray, yitaArray


def getPVGroup(dim, PVNum, redundancy, sigma, Irradiance, areaMean, yitaMean):
    redPVNum, IrradianceArray, areaArray, yitaArray = getPVArray(dim, PVNum, redundancy, sigma, Irradiance, areaMean,
                                                                 yitaMean)
    PVGroup = []
    for i in range(redPVNum):
        pUp = IrradianceArray[i] * areaArray[i] * yitaArray[i] / 1000
        pv = PV(dim, pUp, 0)
        feasibleState = checkIndividualVGFeasible(pv)
        if feasibleState != 'infeasible':
            PVGroup.append(pv)
        else:
            print(f'pv{i} is infeasible')
        if len(PVGroup) == PVNum:
            break
    print(f'PVNum:\n {len(PVGroup)}')
    return PVGroup


def getPVFH(PVGroup):
    F0, H0 = getF0H0(PVGroup)
    betaArray, tArray = getBetaTArray(PVGroup, F0, H0)
    F, H = getSumFH(betaArray, tArray, F0, H0)
    return F, H, betaArray, tArray


def getPVRegulatoryCapacity(NCDL, F, H, epsilon=0.05):
    e_up, e_down = getVGEupAndEdown(NCDL, F, H, epsilon)
    if e_up is None or e_down is None:
        print('e_up or e_down is None')
        print('无法跟随目标形状')
        sys.exit()
    P_up, P_down = getVGUBound(NCDL, F, H, e_up, e_down, epsilon)
    return e_up, e_down, P_up, P_down
