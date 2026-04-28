"""
@Time : 2024/03/28 11:09
@Author : 杨宜龙
@Email : yilyang@foxmail.com
"""
from .VB import *
import datetime


class EV(VirtualBattery):
    def __init__(self, tNow, tArrive, tLeave, batteryCapacity, xExp, dim, a, pChargeUpBound, pDischargeUpBound, xUp,
                 xDown=0, yitaCharge=1, yitaDischarge=1, p0=0, x0=0, deltaT=0.5, pChargeDownBound=0,
                 pDischargeDownBound=0):
        xUp = xUp * batteryCapacity
        xDown = min(xDown, x0) * batteryCapacity
        x0 = x0 * batteryCapacity
        xExp = xExp * batteryCapacity
        tEnd = tNow + datetime.timedelta(hours=dim * deltaT)

        if tEnd <= tArrive or tNow >= tLeave:
            self.available = False
            pChargeUpBound = 0
            pDischargeUpBound = 0
            x0 = 0
            x0Loc = 0
            xUp = 0
            xDown = 0
        else:
            self.available = True
            noArriveDim = int((tArrive - tNow).total_seconds() / 3600 / deltaT)
            x0Loc = max(0, noArriveDim)
            leaveDim = int((tEnd - tLeave).total_seconds() / 3600 / deltaT)
            n = int((tLeave - tEnd).total_seconds() / 3600 / deltaT)
            xExp_ = xExp
            for i in range(n):
                xExp_ = max(xDown, (xExp_ - yitaCharge * pChargeUpBound * deltaT) / a)

            if noArriveDim <= 0:  # tNow >= tArrive
                if tEnd <= tLeave:
                    xDown = np.ones((dim, 1)) * xDown
                    xDown[-1] = xExp_
                    for i in range(dim-2, -1, -1):
                        xDown[i] = max(xDown[i], (xDown[i+1]-yitaCharge*pChargeUpBound*deltaT)/a)

                else:  # tEnd > tLeave
                    xDown = np.vstack((xDown * np.ones((dim - leaveDim, 1)), np.zeros((leaveDim, 1))))
                    # print(dim-leaveDim-1)
                    xDown[dim - leaveDim - 1] = xExp
                    for i in range(dim - leaveDim - 2, -1, -1):
                        xDown[i] = max(xDown[i], (xDown[i+1]-yitaCharge*pChargeUpBound*deltaT)/a)
                    for i in range(dim - leaveDim, dim):
                        xDown[i] = max(xDown[i], xDown[i-1]*a)
                    pChargeUpBound = np.vstack((pChargeUpBound * np.ones((dim - leaveDim, 1)), np.zeros((leaveDim, 1))))
                    pDischargeUpBound = np.vstack(
                        (pDischargeUpBound * np.ones((dim - leaveDim, 1)), np.zeros((leaveDim, 1))))
            else:  # tNow < tArrive
                if tEnd <= tLeave:
                    xDown = np.vstack((np.zeros((noArriveDim, 1)), xDown * np.ones((dim - noArriveDim, 1))))
                    xDown[-1] = xExp_
                    for i in range(dim-2, noArriveDim, -1):
                        xDown[i] = max(xDown[i], (xDown[i+1]-yitaCharge*pChargeUpBound*deltaT)/a)

                    pChargeUpBound = np.vstack(
                        (np.zeros((noArriveDim, 1)), pChargeUpBound * np.ones((dim - noArriveDim, 1))))
                    pDischargeUpBound = np.vstack(
                        (np.zeros((noArriveDim, 1)), pDischargeUpBound * np.ones((dim - noArriveDim, 1))))

                else:  # tEnd > tLeave
                    xDown = np.vstack((np.zeros((noArriveDim, 1)), xDown * np.ones((dim - noArriveDim - leaveDim, 1)),
                                       np.zeros((leaveDim, 1))))
                    # xDown = np.vstack((np.zeros((noArriveDim, 1)), xDown * np.ones((dim - noArriveDim, 1))))
                    xDown[dim - leaveDim - 1] = xExp
                    for i in range(dim - leaveDim - 2, noArriveDim, -1):
                        xDown[i] = max(xDown[i], (xDown[i+1]-yitaCharge*pChargeUpBound*deltaT)/a)
                    for i in range(dim - leaveDim, dim):
                        xDown[i] = max(xDown[i], xDown[i-1]*a)
                    pChargeUpBound = np.vstack((np.zeros((noArriveDim, 1)),
                                                pChargeUpBound * np.ones((dim - noArriveDim - leaveDim, 1)),
                                                np.zeros((leaveDim, 1))))
                    pDischargeUpBound = np.vstack((np.zeros((noArriveDim, 1)),
                                                   pDischargeUpBound * np.ones((dim - noArriveDim - leaveDim, 1)),
                                                   np.zeros((leaveDim, 1))))

        super().__init__(dim, a, pChargeUpBound, pDischargeUpBound, xUp, xDown, yitaCharge, yitaDischarge, p0, x0,
                         pChargeDownBound, pDischargeDownBound, deltaT, x0Loc, rampUp=pChargeUpBound, rampDown=pChargeUpBound)


def getEVArray(deltaT, EVNum, redundancy, sigma, tArriveMean, tLeaveMean, batteryCapacityMean, xExpMean, aMean,
               pChargeUpBoundMean, pDischargeUpBoundMean, xUpMean, xDownMean, yitaChargeMean, yitaDischargeMean, p0Mean,
               x0Mean):
    redEVNum = int(EVNum * redundancy)
    tArriveOffsets = np.random.normal(0, deltaT * 60, redEVNum)  # 分钟
    tArriveAdjustedOffsets = np.round(tArriveOffsets / (deltaT * 60))
    tArriveArray = [tArriveMean + datetime.timedelta(hours=float(offset * deltaT)) for offset in tArriveAdjustedOffsets]
    tLeaveOffsets = np.random.normal(0, deltaT * 60, redEVNum)  # 分钟
    tLeaveAdjustedOffsets = np.round(tLeaveOffsets / (deltaT * 60))
    tLeaveArray = [tLeaveMean + datetime.timedelta(hours=float(offset * deltaT)) for offset in tLeaveAdjustedOffsets]
    batteryCapacityArray = np.random.normal(batteryCapacityMean, sigma * batteryCapacityMean, redEVNum)
    xExpArray = np.random.normal(xExpMean, sigma * xExpMean, redEVNum)
    xExpArray = np.where(xExpArray > 1, 1, xExpArray)
    aArray = np.random.normal(aMean, 0.1 * sigma * aMean, redEVNum)
    aArray = np.where(aArray > 1, 1, aArray)
    pChargeUpBoundArray = np.random.normal(pChargeUpBoundMean, sigma * pChargeUpBoundMean, redEVNum)
    if pDischargeUpBoundMean > 0:
        pDischargeUpBoundArray = np.random.normal(pDischargeUpBoundMean, sigma * pDischargeUpBoundMean, redEVNum)
    else:
        pDischargeUpBoundArray = np.zeros(redEVNum)
    xUpArray = np.random.normal(xUpMean, sigma * xUpMean, redEVNum)
    xUpArray = np.where(xUpArray > 1, 1, xUpArray)
    xDownArray = np.random.normal(xDownMean, sigma * xDownMean, redEVNum)
    xDownArray = np.where(xDownArray < 0, 0, xDownArray)
    yitaChargeArray = np.random.normal(yitaChargeMean, sigma * yitaChargeMean, redEVNum)
    yitaChargeArray = np.where(yitaChargeArray > 1, 1, yitaChargeArray)
    yitaDischargeArray = np.random.normal(yitaDischargeMean, sigma * yitaDischargeMean, redEVNum)
    yitaDischargeArray = np.where(yitaDischargeArray > 1, 1, yitaDischargeArray)
    if p0Mean > 0:
        p0Array = np.random.normal(p0Mean, sigma * p0Mean, redEVNum)
        p0Array = np.where(p0Array < 0, 0, p0Array)
    else:
        p0Array = np.zeros(redEVNum)
    x0Array = np.random.normal(x0Mean, sigma * x0Mean, redEVNum)
    x0Array = np.where(x0Array < 0, 0, x0Array)
    return redEVNum, tArriveArray, tLeaveArray, batteryCapacityArray, xExpArray, aArray, pChargeUpBoundArray, pDischargeUpBoundArray, xUpArray, xDownArray, yitaChargeArray, yitaDischargeArray, p0Array, x0Array


def getEVGroup(tNow, dim, deltaT, EVNum, redundancy, sigma, tArriveMean, tLeaveMean, batteryCapacityMean, xExpMean,
               aMean, pChargeUpBoundMean, pDischargeUpBoundMean, xUpMean, xDownMean, yitaChargeMean, yitaDischargeMean,
               p0Mean, x0Mean):
    redEVNum, tArriveArray, tLeaveArray, batteryCapacityArray, xExpArray, aArray, pChargeUpBoundArray, pDischargeUpBoundArray, xUpArray, xDownArray, yitaChargeArray, yitaDischargeArray, p0Array, x0Array = getEVArray(
        deltaT, EVNum, redundancy, sigma, tArriveMean, tLeaveMean, batteryCapacityMean, xExpMean, aMean,
        pChargeUpBoundMean, pDischargeUpBoundMean, xUpMean, xDownMean, yitaChargeMean, yitaDischargeMean, p0Mean,
        x0Mean)
    EVGroup = []
    for i in range(redEVNum):
        ev = EV(tNow, tArriveArray[i], tLeaveArray[i], batteryCapacityArray[i], xExpArray[i], dim, aMean,
                pChargeUpBoundArray[i], pDischargeUpBoundArray[i], xUpArray[i], xDownArray[i], yitaChargeArray[i],
                yitaDischargeArray[i], p0Array[i], x0Array[i], deltaT)
        feasibleState = checkIndividualVBFeasible(ev)
        if feasibleState != 'infeasible':
            EVGroup.append(ev)
        else:
            print(f'EV{i} is infeasible')
        if len(EVGroup) == EVNum:
            break
    print(f'EVNum:\n {len(EVGroup)}')
    return EVGroup


def getEVSumBetaT(betaArray, tArray):
    sum_beta = np.sum(betaArray, axis=0)
    sum_t = np.sum(tArray, axis=0)
    return sum_beta, sum_t


def getEVFH(EVGroup):
    F0, H0 = getF0H0(EVGroup)
    print(f'F0:\n{F0}')
    print(f'H0:\n{H0}')
    betaArray, tArray = getBetaTArray(EVGroup, F0, H0, lowDim=True)
    sum_beta, sum_t = getEVSumBetaT(betaArray, tArray)
    print(f'sum_beta:\n {sum_beta}')
    print(f'sum_t:\n {sum_t}')
    return F0, H0, sum_beta, sum_t, betaArray, tArray


def getEVCons(F0, H0, sum_beta, sum_t,U_up, U_down, U0_up, U0_down, e_up, e_down, PM, shape, epsilon=0.05):
    cons = [U_up == sum_beta @ U0_up + sum_t,
            U_down == sum_beta @ U0_down + sum_t,
            F0 @ U0_up <= H0,
            F0 @ U0_down <= H0,
            e_up * (shape - epsilon) <= PM @ U_up,
            PM @ U_up <= e_up * (shape + epsilon),
            e_down * (shape - epsilon) <= PM @ U_down,
            PM @ U_down <= e_down * (shape + epsilon)]
    return cons


def getEVEupAndEdown(shape, F0, H0, sum_beta, sum_t, epsilon=0.05):
    dim = F0.shape[1]
    I = np.eye(int(dim / 2))
    PM = np.concatenate((I, -I), axis=1)
    U_up = cp.Variable((dim, 1))
    U0_up = cp.Variable((dim, 1))
    U_down = cp.Variable((dim, 1))
    U0_down = cp.Variable((dim, 1))
    e_up = cp.Variable(1)
    e_down = cp.Variable(1)
    obj = cp.Maximize(e_up - e_down)
    cons = getEVCons(F0, H0, sum_beta, sum_t, U_up, U_down, U0_up, U0_down, e_up, e_down, PM, shape, epsilon)
    prob = cp.Problem(obj, cons)
    solve_with_fallback(prob)
    return e_up.value, e_down.value


def getEVUBound(shape, F0, H0, sum_beta, sum_t, e_up, e_down, epsilon=0.05):
    dim = F0.shape[1]
    I = np.eye(int(dim / 2))
    PM = np.concatenate((I, -I), axis=1)
    U_up = cp.Variable((dim, 1))
    U0_up = cp.Variable((dim, 1))
    U_down = cp.Variable((dim, 1))
    U0_down = cp.Variable((dim, 1))
    obj = cp.Maximize(cp.sum(PM @ U_up - e_up * shape) + cp.sum(e_down * shape - PM @ U_down))
    cons = getEVCons(F0, H0, sum_beta, sum_t, U_up, U_down, U0_up, U0_down, e_up, e_down, PM, shape, epsilon)
    prob = cp.Problem(obj, cons)
    solve_with_fallback(prob)
    return U_up.value, U_down.value


def getEVRegulatoryCapacity(NCDL, F0, H0, sum_beta, sum_t, epsilon=0.05):
    e_up, e_down = getEVEupAndEdown(NCDL, F0, H0, sum_beta, sum_t, epsilon)
    if e_up is None or e_down is None:
        print('e_up or e_down is None')
        print('无法跟随目标形状')
        sys.exit()
    U_up, U_down = getEVUBound(NCDL, F0, H0, sum_beta, sum_t, e_up, e_down, epsilon)
    return e_up, e_down, U_up, U_down


def getEVPAndX(BatteryGroup, betaArray, tArray, U_up, U_down):
    UupList = []
    UdownList = []
    PupList = []
    PdownList = []
    XupList = []
    XdownList = []
    sum_beta = np.sum(betaArray, axis=0)
    sum_t = np.sum(tArray, axis=0)
    BatteryNum = len(BatteryGroup)

    for i in range(BatteryNum):
        epsilon = 1e-10  # 一个小的数值，避免除以零
        Ui_up = betaArray[i] / (sum_beta + epsilon) @ (U_up - sum_t) + tArray[i]
        Ui_down = betaArray[i] / (sum_beta + epsilon) @ (U_down - sum_t) + tArray[i]
        UupList.append(Ui_up)
        UdownList.append(Ui_down)

        batteryi = BatteryGroup[i]
        pUp = batteryi.PM @ Ui_up
        pDown = batteryi.PM @ Ui_down
        PupList.append(pUp)
        PdownList.append(pDown)

        xUp = np.dot(np.linalg.inv(batteryi.A), batteryi.B @ Ui_up + batteryi.C)
        xDown = np.dot(np.linalg.inv(batteryi.A), batteryi.B @ Ui_down + batteryi.C)
        XupList.append(xUp)
        XdownList.append(xDown)
    return UupList, UdownList, PupList, PdownList, XupList, XdownList


def getEVIndividualList(EVGroup, EVBetaArray, EVTArray, EVUUp, EVUDown, dim, deltaT, showNum=5, chosenI=0):
    UUpList, UDownList, PUpList, PDownList, XUpList, XDownList = getEVPAndX(EVGroup, EVBetaArray, EVTArray, EVUUp, EVUDown)
    x_Bound = [i * deltaT for i in range(dim)]
    # print(f'x_Bound:\n {x_Bound}')
    for i in range(showNum):
        plt.plot(x_Bound, PUpList[i], marker='o', label=f'upperBoundP{i}')
        plt.plot(x_Bound, PDownList[i], marker='o', label=f'lowerBoundP{i}')
    plt.legend()
    plt.show()
    for i in range(showNum):
        plt.plot(x_Bound, XUpList[i], marker='o', label=f'upperBoundX{i}')
        plt.plot(x_Bound, XDownList[i], marker='o', label=f'lowerBoundX{i}')
    plt.plot(x_Bound, EVGroup[chosenI].xUp, marker='o', label=f'xUp{chosenI}')
    plt.plot(x_Bound, EVGroup[chosenI].xDown, marker='o', label=f'xDown{chosenI}')
    plt.legend()
    plt.show()
    return UUpList, UDownList, PUpList, PDownList, XUpList, XDownList
