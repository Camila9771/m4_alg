"""
@Time : 2024/03/26 16:12
@Author : 杨宜龙
@Email : yilyang@foxmail.com
"""
import cvxpy as cp
import numpy as np


def solve_with_fallback(problem):
    try:
        return problem.solve(solver=cp.GUROBI)
    except Exception as exc:
        print(f"GUROBI unavailable, fallback to open-source solver: {exc}")
        for solver in (cp.CLARABEL, cp.ECOS, cp.SCS):
            try:
                return problem.solve(solver=solver)
            except Exception as fallback_exc:
                print(f"{solver} failed: {fallback_exc}")
        return problem.solve()


class VirtualGenerator:
    def __init__(self, dim, pUp, pDown, rampRate=1.0, p0=0):
        self.available = True
        self.dim = dim
        self.p0 = p0
        if isinstance(pUp, (int, float)):
            self.pUp = np.ones((self.dim, 1)) * pUp
        else:
            self.pUp = pUp
        if isinstance(pDown, (int, float)):
            self.pDown = np.ones((self.dim, 1)) * pDown
        else:
            self.pDown = pDown
        pRange = self.pUp - self.pDown
        self.rampUp = pRange * rampRate  # 如 rampRate=0.3 表示30%
        self.rampDown = pRange * rampRate
        self.F = None
        self.H = None
        self.rampUpM = None
        self.rampDownM = None
        self.calcF()
        self.calcH()
        self.beta_ = None
        self.t_ = None

    def calcF(self):
        I = np.eye(self.dim)
        PR = np.eye(self.dim) - np.diag([1] * (self.dim - 1), k=-1)
        self.F = np.concatenate((I, -I, PR, -PR), axis=0)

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
        self.rampDownM[0] -= self.p0 + self.pDown[0]    # pdown0放宽p0限制
        self.H = np.concatenate((self.pUp, -self.pDown, self.rampUpM, self.rampDownM), axis=0)

    def getMIA(self, F0, H0, lowDim=False, t=1):
        n = F0.shape[1]
        s = cp.Variable(1)
        r = cp.Variable((n, 1))
        G = cp.Variable((F0.shape[0], F0.shape[0]))
        cons = [G @ F0 == self.F,
                G @ H0 <= s * self.H + self.F @ r,
                s >= 0,
                G >= 0]
        problem = cp.Problem(cp.Minimize(s), cons)
        solve_with_fallback(problem)
        beta = 1 / s.value
        print(f'beta: {beta}')
        t = - r.value / s.value
        self.beta_ = beta
        self.t_ = t
        return beta, t


def checkIndividualVGFeasible(individual):
    u = cp.Variable((individual.dim, 1))
    problem = cp.Problem(cp.Minimize(0), [individual.F @ u <= individual.H])
    solve_with_fallback(problem)
    return problem.status


def getVGCons(F, H, U_up, U_down, e_up, e_down, shape, epsilon):
    cons = [F @ U_up <= H,
            F @ U_down <= H,
            e_up * (shape - epsilon) <= U_up,
            U_up <= e_up * (shape + epsilon),
            e_down * (shape - epsilon) <= U_down,
            U_down <= e_down * (shape + epsilon)]
    return cons


def getVGEupAndEdown(shape, F, H, epsilon=0.05):
    dim = F.shape[1]
    U_up = cp.Variable((dim, 1))
    U_down = cp.Variable((dim, 1))
    e_up = cp.Variable(1)
    e_down = cp.Variable(1)
    obj = cp.Maximize(e_up - e_down)
    cons = getVGCons(F, H, U_up, U_down, e_up, e_down, shape, epsilon)
    prob = cp.Problem(obj, cons)
    solve_with_fallback(prob)
    return e_up.value, e_down.value


def getVGUBound(shape, F, H, e_up, e_down, epsilon=0.05):
    dim = F.shape[1]
    U_up = cp.Variable((dim, 1))
    U_down = cp.Variable((dim, 1))
    obj = cp.Maximize(cp.sum(U_up) - cp.sum(U_down))
    cons = getVGCons(F, H, U_up, U_down, e_up, e_down, shape, epsilon)
    prob = cp.Problem(obj, cons)
    solve_with_fallback(prob)
    return U_up.value, U_down.value


def getVGUpAndDown(shape, F, H, epsilon=0.05, deltaT=0.5):
    dim = F.shape[1]
    A = np.eye(dim)
    for i in range(dim):
        A[i] -= np.ones(dim) * shape[i] * deltaT
    U_up = cp.Variable((dim, 1))
    U_down = cp.Variable((dim, 1))
    e_up = cp.Variable(1)
    e_down = cp.Variable(1)
    obj = cp.Maximize(e_up - e_down)
    cons = [F @ U_up <= H,
            F @ U_down <= H,
            e_up == cp.sum(U_up) * deltaT,
            e_down == cp.sum(U_down) * deltaT,
            cp.SOC(epsilon * e_up, A @ U_up),
            cp.SOC(epsilon * e_down, A @ U_down)]
    prob = cp.Problem(obj, cons)
    solve_with_fallback(prob)
    return e_up.value, e_down.value, U_up.value, U_down.value



def getPi(GenGroup, betaArray, tArray, P_up, P_down):
    PupList = []
    PdownList = []
    sum_beta = np.sum(betaArray, axis=0)
    sum_t = np.sum(tArray, axis=0)
    GenNum = len(GenGroup)

    for i in range(GenNum):
        Ui_up = betaArray[i] / sum_beta * (P_up - sum_t) + tArray[i]
        Ui_down = betaArray[i] / sum_beta * (P_down - sum_t) + tArray[i]
        PupList.append(Ui_up)
        PdownList.append(Ui_down)

    return PupList, PdownList
