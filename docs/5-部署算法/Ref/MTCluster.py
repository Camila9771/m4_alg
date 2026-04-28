"""
@Time : 2024/4/15 下午7:44
@Author : 杨宜龙
@Email : yilyang@foxmail.com
"""
import sys

from .VG import *
from .VB import *


class MT(VirtualGenerator):
    pass


def getMTArray(MTNum, redundancy, sigma, pUpMean, pDownMean):
    redMTNum = int(MTNum * redundancy)
    pUpArray = np.random.normal(pUpMean, sigma * pUpMean, redMTNum)
    pDownArray = np.random.normal(pDownMean, sigma * pDownMean, redMTNum)
    pDownArray = np.where(pDownArray < 0, 0, pDownArray)
    return redMTNum, pUpArray, pDownArray


def getMTGroup(dim, MTNum, redundancy, sigma, pUpMean, pDownMean):
    redMTNum, pUpArray, pDownArray = getMTArray(MTNum, redundancy, sigma, pUpMean,
                                                                            pDownMean)
    MTGroup = []
    for i in range(redMTNum):
        mt = MT(dim, pUpArray[i], pDownArray[i])
        feasibleState = checkIndividualVGFeasible(mt)
        if feasibleState != 'infeasible':
            MTGroup.append(mt)
        else:
            print(f'mt{i} is infeasible')
        if len(MTGroup) == MTNum:
            break
    print(f'MTNum:\n{len(MTGroup)}')
    return MTGroup


def getMTFH(MTGroup):
    F0, H0 = getF0H0(MTGroup)
    betaArray, tArray = getBetaTArray(MTGroup, F0, H0)
    F, H = getSumFH(betaArray, tArray, F0, H0)
    return F, H, betaArray, tArray


def getMTRegulatoryCapacity(NCDL, F, H, epsilon=0.05):
    e_up, e_down = getVGEupAndEdown(NCDL, F, H, epsilon)
    if e_up is None or e_down is None:
        print('e_up or e_down is None')
        print('无法跟随目标形状')
        sys.exit()
    P_up, P_down = getVGUBound(NCDL, F, H, e_up, e_down, epsilon)
    return e_up, e_down, P_up, P_down
