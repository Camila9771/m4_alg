"""
@Time : 2024/03/27 18:33
@Author : 杨宜龙
@Email : yilyang@foxmail.com
"""
import sys

from .VB import *


class ES(VirtualBattery):
    def __init__(self, capacity, dim, a, pChargeUpBound, pDischargeUpBound, xUp, xDown=0, yitaCharge=1, yitaDischarge=1,
                 p0=0, x0=0, deltaT=0.5, xDownTFlag=False, pChargeDownBound=0, pDischargeDownBound=0, rampUp=5, rampDown=5, x0Loc=0):
        self.available = True
        xUp = xUp * capacity
        xDown = xDown * capacity
        x0 = x0 * capacity
        if xDownTFlag:
            xDown = np.ones((dim, 1)) * xDown
            if pChargeDownBound == 0:
                xDown[-1] = max(x0 * a ** (dim+1), xDown[0])  # q其实不用加1，但是有数值误差
            else:
                xDown[-1] = max(x0, xDown[0])

        super().__init__(dim, a, pChargeUpBound, pDischargeUpBound, xUp, xDown, yitaCharge, yitaDischarge, p0, x0,
                         pChargeDownBound, pDischargeDownBound, deltaT, x0Loc, rampUp=pChargeUpBound, rampDown=pChargeUpBound)


def getESArray(ESNum, redundancy, sigma, aMean, capacityMean, pChargeUpBoundMean, pChargeDownBoundMean, pDischargeUpBoundMean, xUpMean,
               xDownMean, yitaChargeMean, yitaDischargeMean, p0, x0Mean):
    redESNum = int(ESNum * redundancy)
    aArray = np.random.normal(aMean, sigma * aMean, redESNum)
    aArray = np.where(aArray > 1, 1, aArray)
    capacityArray = np.random.normal(capacityMean, sigma * capacityMean, redESNum)
    pChargeUpArray = np.random.normal(pChargeUpBoundMean, sigma * pChargeUpBoundMean, redESNum)
    if pChargeDownBoundMean == 0:
        pChargeDownArray = np.zeros(redESNum)
    else:
        pChargeDownArray = np.random.normal(pChargeDownBoundMean, sigma * np.abs(pChargeDownBoundMean), redESNum)
    if pDischargeUpBoundMean == 0:
        pDischargeUpArray = np.zeros(redESNum)
    else:
        pDischargeUpArray = np.random.normal(pDischargeUpBoundMean, sigma * pDischargeUpBoundMean, redESNum)
    xUpArray = np.random.normal(xUpMean, sigma * xUpMean, redESNum)
    xUpArray = np.where(xUpArray > 1, 1, xUpArray)
    xDownArray = np.random.normal(xDownMean, sigma * xDownMean, redESNum)
    xDownArray = np.where(xDownArray < 0, 0, xDownArray)
    yitaChargeArray = np.random.normal(yitaChargeMean, sigma * yitaChargeMean, redESNum)
    np.where(yitaChargeArray > 1, 1, yitaChargeArray)
    yitaDischargeArray = np.random.normal(yitaDischargeMean, sigma * yitaDischargeMean, redESNum)
    yitaDischargeArray = np.where(yitaDischargeArray > 1, 1, yitaDischargeArray)
    x0Array = np.random.normal(x0Mean, sigma * x0Mean, redESNum)
    x0Array = np.where(x0Array > 1, 1, x0Array)
    x0Array = np.where(x0Array < 0, 0, x0Array)
    return redESNum, aArray, capacityArray, pChargeUpArray, pChargeDownArray, pDischargeUpArray, xUpArray, xDownArray, yitaChargeArray, yitaDischargeArray, p0, x0Array


def getESGroup(dim, deltaT, ESNum, redundancy, sigma, aMean, capacityMean, pChargeUpBoundMean, pChargeDownBoundMean, pDischargeUpBoundMean,
               xUpMean, xDownMean, yitaChargeMean, yitaDischargeMean, p0, x0Mean, xDownTFlag=False):
    redESNum, aArray, capacityArray, pChargeUpArray, pChargeDownArray, pDischargeUpArray, xUpArray, xDownArray, yitaChargeArray, yitaDischargeArray, p0, x0Array = getESArray(
        ESNum, redundancy, sigma, aMean, capacityMean, pChargeUpBoundMean, pChargeDownBoundMean, pDischargeUpBoundMean, xUpMean, xDownMean,
        yitaChargeMean, yitaDischargeMean, p0, x0Mean)
    # print(f'aArray:\n{aArray}')
    # print(f'capacityArray:\n{capacityArray}')
    # print(f'pChargeUpArray:\n{pChargeUpArray}')
    # print(f'pDischargeUpArray:\n{pDischargeUpArray}')
    # print(f'xUpArray:\n{xUpArray}')
    # print(f'xDownArray:\n{xDownArray}')
    # print(f'yitaChargeArray:\n{yitaChargeArray}')
    # print(f'yitaDischarge:\n{yitaDischargeArray}')
    # print(f'x0Array:\n{x0Array}')
    ESGroup = []
    for i in range(redESNum):
        es = ES(capacityArray[i], dim, aMean, pChargeUpArray[i], pDischargeUpArray[i], xUpArray[i], xDownArray[i],
                yitaChargeArray[i], yitaDischargeArray[i], p0, x0Array[i], deltaT, xDownTFlag, pChargeDownArray[i])
        feasibleState = checkIndividualVBFeasible(es)
        if feasibleState != 'infeasible':
            ESGroup.append(es)
        else:
            print(f'es{i} is infeasible')
        if len(ESGroup) == ESNum:
            break
    print(f'ESNum:\n {len(ESGroup)}')
    return ESGroup


def getESFH(ESGroup, t=0):
    F0, H0 = getF0H0(ESGroup)
    print(f'F0:\n{F0}')
    print(f'H0:\n{H0}')
    betaArray, tArray = getBetaTArray(ESGroup, F0, H0, t=t)
    F, H = getSumFH(betaArray, tArray, F0, H0)
    return F, H, betaArray, tArray


def getPchPdisCons(cons, U_up, U_down, dim, y_up, y_down, M):
    cons += [U_up[i] <= M * y_up[i] for i in range(int(dim / 2))]
    cons += [U_up[i + int(dim / 2)] <= M * (1 - y_up[i]) for i in range(int(dim / 2))]
    cons += [U_down[i] <= M * y_down[i] for i in range(int(dim / 2))]
    cons += [U_down[i + int(dim / 2)] <= M * (1 - y_down[i]) for i in range(int(dim / 2))]
    return cons


def getESNegCons(F, H, U_up, U_down, e_up, e_down, y_up, y_down, PM, shape, dim, epsilon, M):
    P_up = PM @ U_up
    P_down = PM @ U_down
    cons = [F @ U_up <= H,
            F @ U_down <= H,
            e_up * (shape - epsilon) <= P_up,
            P_up <= e_up * (shape + epsilon),
            e_down * (shape + epsilon) <= P_down,
            P_down <= e_down * (shape - epsilon)]
    cons = getPchPdisCons(cons, U_up, U_down, dim, y_up, y_down, M)
    return cons


def getESCons(F, H, U_up, U_down, e_up, e_down, y_up, y_down, PM, shape, dim, epsilon, M):
    cons = getVBCons(F, H, U_up, U_down, e_up, e_down, PM, shape, epsilon)
    cons = getPchPdisCons(cons, U_up, U_down, dim, y_up, y_down, M)
    return cons


def getESEupAndEdown(shape, F, H, epsilon=0.05, M=100):
    dim = F.shape[1]
    I = np.eye(int(dim / 2))
    PM = np.concatenate((I, -I), axis=1)
    y_up = cp.Variable(int(dim / 2), boolean=True)  # 二进制变量数组，表示是否充电
    U_up = cp.Variable((dim, 1))
    e_up = cp.Variable(1)
    U_down = cp.Variable((dim, 1))
    e_down = cp.Variable(1)
    y_down = cp.Variable(int(dim / 2), boolean=True)
    obj = cp.Maximize(e_up - e_down)
    cons = getESCons(F, H, U_up, U_down, e_up, e_down, y_up, y_down, PM, shape, dim, epsilon, M)
    prob = cp.Problem(obj, cons)
    solve_with_fallback(prob)
    return e_up.value, e_down.value


def getESNegEupAndEdown(shape, F, H, epsilon=0.05, M=100):
    dim = F.shape[1]
    I = np.eye(int(dim / 2))
    PM = np.concatenate((I, -I), axis=1)
    y_up = cp.Variable(int(dim / 2), boolean=True)  # 二进制变量数组，表示是否充电
    U_up = cp.Variable((dim, 1))
    e_up = cp.Variable(1)
    U_down = cp.Variable((dim, 1))
    e_down = cp.Variable(1)
    y_down = cp.Variable(int(dim / 2), boolean=True)
    obj = cp.Maximize(e_up - e_down)
    cons = getESNegCons(F, H, U_up, U_down, e_up, e_down, y_up, y_down, PM, shape, dim, epsilon, M)
    prob = cp.Problem(obj, cons)
    solve_with_fallback(prob)
    return e_up.value, e_down.value


def getESUBound(shape, F, H, e_up, e_down, epsilon=0.05, M=100):
    dim = F.shape[1]
    I = np.eye(int(dim / 2))
    PM = np.concatenate((I, -I), axis=1)
    y_up = cp.Variable(int(dim / 2), boolean=True)  # 二进制变量数组，表示是否充电
    U_up = cp.Variable((dim, 1))
    U_down = cp.Variable((dim, 1))
    y_down = cp.Variable(int(dim / 2), boolean=True)
    obj = cp.Maximize(e_up - e_down)
    cons = getESCons(F, H, U_up, U_down, e_up, e_down, y_up, y_down, PM, shape, dim, epsilon, M)
    prob = cp.Problem(obj, cons)
    solve_with_fallback(prob)
    return U_up.value, U_down.value


def getESNegUBound(shape, F, H, e_up, e_down, epsilon=0.05, M=100):
    dim = F.shape[1]
    I = np.eye(int(dim / 2))
    PM = np.concatenate((I, -I), axis=1)
    y_up = cp.Variable(int(dim / 2), boolean=True)  # 二进制变量数组，表示是否充电
    U_up = cp.Variable((dim, 1))
    U_down = cp.Variable((dim, 1))
    y_down = cp.Variable(int(dim / 2), boolean=True)
    obj = cp.Maximize(e_up - e_down)
    cons = getESNegCons(F, H, U_up, U_down, e_up, e_down, y_up, y_down, PM, shape, dim, epsilon, M)
    prob = cp.Problem(obj, cons)
    solve_with_fallback(prob)
    return U_up.value, U_down.value


# def getESUpAndDown(shape, F, H, epsilon=0.05, deltaT=0.5, M=100):
#     dim = F.shape[1]
#     I = np.eye(int(dim / 2))
#     PM = np.concatenate((I, -I), axis=1)
#     A = np.eye(int(dim / 2))
#     for i in range(int(dim / 2)):
#         A[i] -= np.ones(int(dim / 2)) * shape[i] * deltaT
#     y_up = cp.Variable(int(dim / 2), boolean=True)  # 二进制变量数组，表示是否充电
#     U_up = cp.Variable((dim, 1))
#     e_up = cp.Variable(1)
#     U_down = cp.Variable((dim, 1))
#     e_down = cp.Variable(1)
#     y_down = cp.Variable(int(dim / 2), boolean=True)
#     e_down_abs = cp.Variable(1, nonneg=True)  # 辅助变量
#     obj = cp.Maximize(e_up - e_down - 0.1 * e_down_abs)
#     P_up = PM @ U_up
#     P_down = PM @ U_down
#     cons = [F @ U_up <= H,
#             F @ U_down <= H,
#             e_up == cp.sum(P_up) * deltaT,
#             e_down == cp.sum(P_down) * deltaT]     # 如果e是负的，就要加负号
#     cons += [e_down_abs >= e_down,  # e_down_abs >= e_down
#              e_down_abs >= -e_down,  # e_down_abs >= -e_down，即 e_down_abs >= |e_down|
#              cp.SOC(epsilon * e_up, A @ P_up),
#              cp.SOC(epsilon * e_down_abs, A @ P_down)]
#     cons += [U_up[i] <= M * y_up[i] for i in range(int(dim / 2))]
#     cons += [U_up[i + int(dim / 2)] <= M * (1 - y_up[i]) for i in range(int(dim / 2))]
#     cons += [U_down[i] <= M * y_down[i] for i in range(int(dim / 2))]
#     cons += [U_down[i + int(dim / 2)] <= M * (1 - y_down[i]) for i in range(int(dim / 2))]
#     prob = cp.Problem(obj, cons)
#     prob.solve(solver=cp.GUROBI)
#     print(f'e_down_abs: {e_down_abs.value}')
#     if prob.status == 'infeasible':
#         raise OptimiseError('infeasible')
#     return e_up.value, e_down.value, U_up.value, U_down.value


def getESUpAndDown(shape, F, H, epsilon=0.05, deltaT=0.5, M=100):
    dim = F.shape[1]
    I = np.eye(int(dim / 2))
    PM = np.concatenate((I, -I), axis=1)
    A = np.eye(int(dim / 2))
    for i in range(int(dim / 2)):
        A[i] -= np.ones(int(dim / 2)) * shape[i] * deltaT
    
    def solve_subproblem(e_down_sign):
        """
        e_down_sign: 1 表示假设e_down>=0, -1 表示假设e_down<=0
        """
        y_up = cp.Variable(int(dim / 2), boolean=True)
        U_up = cp.Variable((dim, 1))
        e_up = cp.Variable(1)
        U_down = cp.Variable((dim, 1))
        e_down = cp.Variable(1)
        y_down = cp.Variable(int(dim / 2), boolean=True)
        
        # 目标函数：最大化 e_up - |e_down|
        obj = cp.Maximize(e_up - e_down)
        
        P_up = PM @ U_up
        P_down = PM @ U_down
        
        cons = [F @ U_up <= H,
                F @ U_down <= H,
                e_up == cp.sum(P_up) * deltaT,
                e_down == cp.sum(P_down) * deltaT]
        
        # 添加e_down的符号约束
        if e_down_sign == 1:
            cons += [e_down >= 0]  # 假设e_down非负
            cons += [cp.SOC(epsilon * e_down, A @ P_down)]
        else:
            cons += [e_down <= 0]  # 假设e_down非正
            cons += [cp.SOC(epsilon * (-e_down), A @ P_down)]
        
        cons += [cp.SOC(epsilon * e_up, A @ P_up)]
        
        # 二进制约束
        cons += [U_up[i] <= M * y_up[i] for i in range(int(dim / 2))]
        cons += [U_up[i + int(dim / 2)] <= M * (1 - y_up[i]) for i in range(int(dim / 2))]
        cons += [U_down[i] <= M * y_down[i] for i in range(int(dim / 2))]
        cons += [U_down[i + int(dim / 2)] <= M * (1 - y_down[i]) for i in range(int(dim / 2))]
        
        prob = cp.Problem(obj, cons)
        prob.solve(solver=cp.ECOS_BB)
        
        if prob.status == 'infeasible':
            return None, None, None, None, -np.inf
        
        return e_up.value, e_down.value, U_up.value, U_down.value, prob.value
    
    # 求解两个子问题
    print("求解子问题1: 假设 e_down >= 0")
    e_up_1, e_down_1, U_up_1, U_down_1, obj_1 = solve_subproblem(1)
    
    print("求解子问题2: 假设 e_down <= 0")
    e_up_2, e_down_2, U_up_2, U_down_2, obj_2 = solve_subproblem(-1)
    
    # 选择目标函数值更优的解
    if obj_1 is None and obj_2 is None:
        raise OptimiseError('Both subproblems infeasible')
    elif obj_1 is None:
        print("选择子问题2的解")
        return e_up_2, e_down_2, U_up_2, U_down_2
    elif obj_2 is None:
        print("选择子问题1的解")
        return e_up_1, e_down_1, U_up_1, U_down_1
    else:
        if obj_1 >= obj_2:
            print(f"选择子问题1的解 (目标值: {obj_1:.4f} vs {obj_2:.4f})")
            print(f"e_down = {e_down_1[0]:.4f} (>= 0), |e_down| = {abs(e_down_1[0]):.4f}")
            return e_up_1, e_down_1, U_up_1, U_down_1
        else:
            print(f"选择子问题2的解 (目标值: {obj_2:.4f} vs {obj_1:.4f})")
            print(f"e_down = {e_down_2[0]:.4f} (<= 0), |e_down| = {abs(e_down_2[0]):.4f}")
            return e_up_2, e_down_2, U_up_2, U_down_2


def getESRegulatoryCapacity(NCDL, F, H, epsilon=0.05, M=100):  # M不能太大，影响数值稳定
    e_up, e_down = getESEupAndEdown(NCDL, F, H, epsilon, M)
    e_up2, e_down2 = getESNegEupAndEdown(NCDL, F, H, epsilon, M)
    if e_down2 < e_down:
        NegFlag = True
        e_down = e_down2
    if e_up is None or e_down is None:
        print('e_up or e_down is None')
        print('无法跟随目标形状')
        sys.exit()
    if NegFlag:
        U_up, U_down = getESNegUBound(NCDL, F, H, e_up, e_down, epsilon, M)
    else:
        U_up, U_down = getESUBound(NCDL, F, H, e_up, e_down, epsilon, M)
    return e_up, e_down, U_up, U_down


# def drawESPupAndPdown(dim, deltaT, NCDL, F, H, epsilon=0.05):
#     e_up, e_down, U_up, U_down = getESRegulatoryCapacity(NCDL, F, H, epsilon)
#     I = np.eye(dim)
#     PM = np.concatenate((I, -I), axis=1)
#     P_up = PM @ U_up
#     P_down = PM @ U_down
#     x_Bound = [i * deltaT for i in range(len(P_up))]
#     plt.plot(x_Bound, P_up, marker='o', label='upperBound')
#     plt.plot(x_Bound, e_up * NCDL, label='e_up*shape', linestyle='--', color='b')
#     plt.plot(x_Bound, e_up * (NCDL - epsilon), label='e_up*(shape-epsilon)', linestyle='--', color='y')
#     plt.plot(x_Bound, e_up * (NCDL + epsilon), label='e_up*(shape+epsilon)', linestyle='--', color='r')
#     plt.plot(x_Bound, P_down, marker='o', label='lowerBound')
#     plt.plot(x_Bound, e_down * NCDL, label='e_down*shape', linestyle='--', color='b')
#     plt.plot(x_Bound, e_down * (NCDL - epsilon), label='e_down*(shape-epsilon)', linestyle='--', color='y')
#     plt.plot(x_Bound, e_down * (NCDL + epsilon), label='e_down*(shape+epsilon)', linestyle='--', color='r')
#     plt.legend()
#     plt.show()
#     return e_up, e_down, U_up, U_down


def checkChargeDischarge(dim, UList):
    ChDisFlag = False
    for i in range(len(UList)):
        u = UList[i]
        for j in range(dim):
            if u[j][0] * u[j + dim][0] > 1e-4:
                ChDisFlag = True
                print(f'es{i}: {j}时刻同充同放')
                print(f'u{j}: {u[j]}, u{j + dim}: {u[j + dim]}')
    return ChDisFlag
