"""
@Time : 2024/4/15 下午4:01
@Author : 杨宜龙
@Email : yilyang@foxmail.com
"""
import sys

from .VB import *
from .VG import *


class TL(VirtualGenerator):
    def __init__(self, ENeed, deltaT, dim, pUp, pDown, p0=0):
        self.ENeed = ENeed
        self.deltaT = deltaT
        self.dim = dim
        super().__init__(self.dim, pUp, pDown, p0=p0)

    def calcF(self):
        I = np.eye(self.dim)
        PR = np.eye(self.dim) - np.diag([1] * (self.dim - 1), k=-1)
        EN = np.ones(self.dim) * self.deltaT
        self.F = np.concatenate((I, -I, PR, -PR, [EN], [-EN]), axis=0)

    def calcH(self):
        if isinstance(self.rampUp, (int, float)):
            self.rampUpM = np.ones((self.dim, 1)) * self.rampUp
        else:
            self.rampUpM = self.rampUp
        # self.rampUpM[0] += self.p0
        self.rampUpM[0] += self.p0 + self.pUp[0]        # pup0放宽p0限制
        if isinstance(self.rampDown, (int, float)):
            self.rampDownM = np.ones((self.dim, 1)) * self.rampDown
        else:
            self.rampDownM = self.rampDown
        # self.rampDownM[0] -= self.p0
        self.rampDownM[0] -= self.p0 + self.pDown[0]  # pdown0放宽p0限制
        self.H = np.concatenate((self.pUp, -self.pDown, self.rampUpM, self.rampDownM, [[self.ENeed]], [[-self.ENeed]]),
                                axis=0)


def getTLArray(TLNum, redundancy, sigma, ENeedMean, pUpMean, pDownMean, p0):
    redTLNum = int(TLNum * redundancy)
    ENeedArray = np.random.normal(ENeedMean, sigma * ENeedMean, redTLNum)
    pUpArray = np.random.normal(pUpMean, sigma * pUpMean, redTLNum)
    pDownArray = np.random.normal(pDownMean, sigma * pDownMean, redTLNum)
    pDownArray = np.where(pDownArray < 0, 0, pDownArray)
    return redTLNum, ENeedArray, pUpArray, pDownArray, p0


def getTLGroup(dim, deltaT, TLNum, redundancy, sigma, ENeedMean, pUpMean, pDownMean, p0):
    redTLNum, ENeedArray, pUpArray, pDownArray, p0 = getTLArray(TLNum, redundancy, sigma,
                                                                                           ENeedMean, pUpMean,
                                                                                           pDownMean, p0)
    TLGroup = []
    for i in range(redTLNum):
        tl = TL(ENeedArray[i], deltaT, dim, pUpArray[i], pDownArray[i], p0)
        feasibleState = checkIndividualVGFeasible(tl)
        if feasibleState != 'infeasible':
            TLGroup.append(tl)
        else:
            print(f'tl{i} is infeasible')
        if len(TLGroup) == TLNum:
            break
    print(f'TLNum:\n {len(TLGroup)}')
    return TLGroup


def getTLFH(TLGroup):
    F0, H0 = getF0H0(TLGroup)
    betaArray, tArray = getBetaTArray(TLGroup, F0, H0)
    F, H = getSumFH(betaArray, tArray, F0, H0)
    return F, H, betaArray, tArray


def getTLRegulatoryCapacity(NCDL, F, H, epsilon=0.05):
    e_up, e_down = getVGEupAndEdown(NCDL, F, H, epsilon)
    if e_up is None or e_down is None:
        print('e_up or e_down is None')
        print('无法跟随目标形状')
        sys.exit()
    P_up, P_down = getVGUBound(NCDL, F, H, e_up, e_down, epsilon)
    return e_up, e_down, P_up, P_down
