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


class VirtualBattery:
    """
    Parameters:
        dim: int, the dimension of the battery
        a: float, the Self-discharge factor of the battery
        pChargeUpBound: float or array, the upper bound of the charging power
        pChargeDownBound: float or array, the lower bound of the charging power
        pDischargeUpBound: float or array, the upper bound of the discharging power
        pDischargeDownBound: float or array, the lower bound of the discharging power
        xUp: float or array, the upper bound of the state of charge
        xDown: float or array, the lower bound of the state of charge
        yitaCharge: float, the charging efficiency
        yitaDischarge: float, the discharging efficiency
        p0: float, the initial power
        x0: float, the initial state of charge
        deltaT: float, the time interval /hours
        rampUp: float, the ramp up rate
        rampDown: float, the ramp down rate
    """

    def __init__(
        self,
        dim,
        a,
        pChargeUpBound,
        pDischargeUpBound,
        xUp,
        xDown,
        yitaCharge=1,
        yitaDischarge=1,
        p0=0.0,
        x0=0.0,
        pChargeDownBound=0.0,
        pDischargeDownBound=0.0,
        deltaT=0.5,
        x0Loc=0,
        rampUp=100,
        rampDown=100,
    ):
        self.dim = dim
        if dim > 0:
            self.a = a
            if isinstance(pChargeUpBound, (int, float)):
                self.pChargeUpBound = np.ones((self.dim, 1)) * pChargeUpBound
            else:
                self.pChargeUpBound = pChargeUpBound
            if isinstance(pChargeDownBound, (int, float)):
                self.pChargeDownBound = np.ones((self.dim, 1)) * pChargeDownBound
            else:
                self.pChargeDownBound = pChargeDownBound
            if isinstance(pDischargeUpBound, (int, float)):
                self.pDischargeUpBound = np.ones((self.dim, 1)) * pDischargeUpBound
            else:
                self.pDischargeUpBound = pDischargeUpBound
            if isinstance(pDischargeDownBound, (int, float)):
                self.pDischargeDownBound = np.ones((self.dim, 1)) * pDischargeDownBound
            else:
                self.pDischargeDownBound = pDischargeDownBound
            if isinstance(xUp, (int, float)):
                self.xUp = np.ones((self.dim, 1)) * xUp
            else:
                self.xUp = xUp
            if isinstance(xDown, (int, float)):
                self.xDown = np.ones((self.dim, 1)) * xDown
            else:
                self.xDown = xDown
            self.yitaCharge = yitaCharge
            self.yitaDischarge = yitaDischarge
            self.rampUp = rampUp
            self.rampDown = rampDown
            self.p0 = p0
            self.x0 = x0
            self.x0Loc = x0Loc
            self.deltaT = deltaT
            self.pCharge = np.zeros((self.dim, 1))
            self.pDischarge = np.zeros((self.dim, 1))
            self.u = np.concatenate((self.pCharge, self.pDischarge), axis=0)
            self.x = np.zeros((self.dim, 1))
            self.x[x0Loc] = self.x0  # 电动汽车有问题

            self.A = None
            self.BCharge = None
            self.BDischarge = None
            self.B = None
            self.C = None
            self.calcABC()

            self.F = None
            self.H = None
            self.H0_ = None
            self.PM = None
            self.rampUpM = None
            self.rampDownM = None
            self.A_inv_C = None
            self.calcF()
            self.calcH()

            self.beta_ = np.array([1])
            self.t_ = np.zeros((self.dim * 2, 1))
            self.beta1 = np.array([1])
            self.t1 = np.zeros((self.dim * 2, 1))

            self.deleteRows = []
            self.deleteColumns = []
        else:
            # print('dim=0')
            pass

    def calcABC(self):
        self.A = np.eye(self.dim) - np.diag([self.a] * (self.dim - 1), k=-1)
        self.BCharge = self.deltaT * self.yitaCharge * np.eye(self.dim)
        self.BDischarge = -self.deltaT / self.yitaDischarge * np.eye(self.dim)
        self.B = np.concatenate((self.BCharge, self.BDischarge), axis=1)
        self.C = np.zeros((self.dim, 1))
        self.C[self.x0Loc] = self.a * self.x0

    def calcF(self):
        I = np.eye(self.dim)
        O = np.zeros((self.dim, self.dim))
        PchM = np.concatenate((I, O), axis=1)
        PdisM = np.concatenate((O, I), axis=1)
        PM = np.concatenate((I, -I), axis=1)
        self.PM = PM
        PR = np.eye(self.dim) - np.diag([1] * (self.dim - 1), k=-1)
        PRM = np.dot(PR, PM)
        A_inv = np.linalg.inv(self.A)
        A_inv_B = np.dot(A_inv, self.B)
        self.F = np.concatenate(
            (PchM, -PchM, PdisM, -PdisM, PRM, -PRM, A_inv_B, -A_inv_B), axis=0
        )

    def calcH(self):
        A_inv = np.linalg.inv(self.A)
        A_inv_C = np.dot(A_inv, self.C)
        self.A_inv_C = A_inv_C
        i = np.ones((self.dim, 1))
        self.rampUpM = i * self.rampUp
        # self.rampUpM[self.x0Loc] += self.p0
        self.rampUpM[self.x0Loc] += self.p0 + self.pChargeUpBound[self.x0Loc]  # 放宽p0
        self.rampDownM = i * self.rampDown
        # self.rampDownM[self.x0Loc] -= self.p0
        self.rampDownM[self.x0Loc] -= self.p0 + min(
            self.pChargeDownBound[self.x0Loc], -self.pDischargeUpBound[self.x0Loc]
        )  # 放宽p0
        self.H = np.concatenate(
            (
                self.pChargeUpBound,
                -self.pChargeDownBound,
                self.pDischargeUpBound,
                -self.pDischargeDownBound,
                i * self.rampUp,
                i * self.rampDown,
                self.xUp - A_inv_C,
                -self.xDown + A_inv_C,
            ),
            axis=0,
        )

    def getDeleteRowsColumns(self):
        pChargeUpBound_zero_indices = np.where(self.pChargeUpBound == 0)[0]
        deleteRows = []
        for i in pChargeUpBound_zero_indices:
            for j in range(8):
                deleteRows.append(i + self.dim * j)
        deleteColumns = []
        for i in pChargeUpBound_zero_indices:
            deleteColumns.append(i)
            deleteColumns.append(i + self.dim)
        self.deleteRows = deleteRows
        self.deleteColumns = deleteColumns
        self.keepColumns = [
            i for i in range(2 * self.dim) if i not in self.deleteColumns
        ]

        print(f"deleteRows: {deleteRows}")
        print(f"deleteColumns: {deleteColumns}")

    def getF_H_(self, F, H):
        F_ = np.delete(F, self.deleteRows, axis=0)
        F_ = np.delete(F_, self.deleteColumns, axis=1)
        H_ = np.delete(H, self.deleteRows, axis=0)
        return F_, H_

    def getMIA(self, F0, H0, lowDim=False, t=1):
        if lowDim:
            if self.available:
                self.getDeleteRowsColumns()
                F0_, H0_ = self.getF_H_(F0, H0)
                print(f"available:{self.available}")
                # print(f'F0_)
                F_, H_ = self.getF_H_(self.F, self.H)
                n = F0_.shape[1]
                s = cp.Variable(1)
                r = cp.Variable((n, 1))
                G = cp.Variable((F0_.shape[0], F0_.shape[0]))
                if t != 0:
                    cons = [G @ F0_ == F_, G @ H0_ <= s * H_ + F_ @ r, s >= 0, G >= 0]
                else:
                    cons = [G @ F0_ == F_, G @ H0_ <= s * H_, s >= 0, G >= 0]
            else:
                self.beta_ = np.zeros((2 * self.dim, 2 * self.dim))
                self.t_ = np.zeros((2 * self.dim, 1))
                return self.beta_, self.t_
        else:
            n = F0.shape[1]
            s = cp.Variable(1)
            r = cp.Variable((n, 1))
            G = cp.Variable((F0.shape[0], F0.shape[0]))
            if t != 0:
                cons = [G @ F0 == self.F, G @ H0 <= s * self.H + F0 @ r, s >= 0, G >= 0]
            else:
                cons = [G @ F0 == self.F, G @ H0 <= s * self.H, s >= 0, G >= 0]
        problem = cp.Problem(cp.Minimize(s), cons)
        solve_with_fallback(problem)
        if problem.status == "infeasible":
            raise OptimiseError("infeasible")
        beta = 1 / s.value
        if t != 0:
            t = -r.value / s.value
        else:
            t = np.zeros((2 * self.dim, 1))
        print(f"beta: {beta}")
        if lowDim:
            self.beta_ = np.eye(2 * self.dim) * beta
            self.t_ = np.zeros((2 * self.dim, 1))
            for row in self.deleteColumns:
                self.beta_[row, row] = 0  # 将整行置为0
            keepColumns = [
                i for i in range(2 * self.dim) if i not in self.deleteColumns
            ]
            for i, column in enumerate(keepColumns):
                self.t_[column] = t[i]
        else:
            self.beta_ = beta
            self.t_ = t
        return self.beta_, self.t_

    def getMOA(self, F0, H0):
        n = F0.shape[1]
        beta = cp.Variable(1)
        t = cp.Variable((n, 1))
        G = cp.Variable((F0.shape[0], F0.shape[0]))
        cons = [G @ self.H == F0, G @ self.H <= beta * H0 + F0 @ t, beta >= 0, G >= 0]
        problem = cp.Problem(cp.Minimize(beta), cons)
        solve_with_fallback(problem)
        # print(problem.status)
        # print(f'beta:\n{beta.value}')
        # print(f't:\n{t.value}')
        self.beta1 = beta.value
        self.t1 = t.value
        return beta.value, t.value


def getComMIA(F0, H0, Fi, Hi):
    n = F0.shape[1]
    s = cp.Variable(1)
    r = cp.Variable((n, 1))
    G = cp.Variable((F0.shape[0], F0.shape[0]))
    cons = [G @ F0 == Fi, G @ H0 <= s * Hi + Fi @ r, s >= 0, G >= 0]
    problem = cp.Problem(cp.Minimize(s), cons)
    solve_with_fallback(problem)
    beta = 1 / s.value
    t = -r.value / s.value
    return beta, t


def checkIndividualVBFeasible(individual):
    u = cp.Variable((2 * individual.dim, 1))
    problem = cp.Problem(cp.Minimize(0), [individual.F @ u <= individual.H])
    solve_with_fallback(problem)
    return problem.status


def getF0H0(BatteryGroup):
    BatteryNum = len(BatteryGroup)
    F0 = np.zeros((BatteryGroup[0].F.shape[0], BatteryGroup[0].F.shape[1]))
    H0 = np.zeros((BatteryGroup[0].H.shape[0], BatteryGroup[0].H.shape[1]))
    for i in range(BatteryNum):
        F0 += BatteryGroup[i].F
        H0 += BatteryGroup[i].H
    F0 /= BatteryNum
    H0 /= BatteryNum
    return F0, H0


def getBetaTArray(BatteryGroup, F0, H0, lowDim=False, t=1):
    if lowDim:
        betaArray = np.zeros(
            (len(BatteryGroup), 2 * BatteryGroup[0].dim, 2 * BatteryGroup[0].dim)
        )
    else:
        betaArray = np.zeros((len(BatteryGroup), 1))
    tArray = np.zeros((len(BatteryGroup), F0.shape[1], 1))
    BatteryNum = len(BatteryGroup)
    for i in range(BatteryNum):
        print(f"{i + 1}/{BatteryNum}")
        if BatteryGroup[i].available:
            beta_, t_ = BatteryGroup[i].getMIA(F0, H0, lowDim=lowDim, t=t)
        else:
            beta_ = 0
            t_ = np.zeros((F0.shape[1], 1))
        # print(f'beta_:\n {beta_}')
        betaArray[i] = beta_
        tArray[i] = t_
    return betaArray, tArray


def getSumFH(beta_array, t_array, F0, H0):
    sum_beta = np.sum(beta_array, axis=0)
    print(f"sum_beta:\n{sum_beta}")
    sum_t = np.sum(t_array, axis=0)
    F = F0
    # if lowDim:
    #     # 求的是违逆，合理性？
    #     H = F0 @ sum_beta @ np.linalg.pinv(F0) @ H0 + F0 @ sum_t
    # else:
    H = sum_beta * H0 + F0 @ sum_t
    return F, H


class OptimiseError(Exception):
    pass


# def getMaxDeltaE(shape, F, H, epsilon=0.05):
#     dim = F.shape[1]
#     I = np.eye(int(dim / 2))
#     PM = np.concatenate((I, -I), axis=1)
#     U_up = cp.Variable((dim, 1))
#     U_down = cp.Variable((dim, 1))
#     e_up = cp.Variable(1)
#     e_down = cp.Variable(1)
#     obj = cp.Maximize(e_up - e_down)
#     cons = getVBCons(F, H, U_up, U_down, e_up, e_down, PM, shape, epsilon)
#     prob = cp.Problem(obj, cons)
#     prob.solve(solver=cp.GUROBI)
#     if prob.status == 'infeasible':
#         raise OptimiseError('infeasible')
#     return e_up.value - e_down.value


def getFcHc(alpha, FArray, HArray):
    Fc = np.sum(alpha[:, np.newaxis, np.newaxis] * FArray, axis=0)
    Hc = np.sum(alpha[:, np.newaxis, np.newaxis] * HArray, axis=0)
    return Fc, Hc


def create_smooth_array(dim, steepness=1):
    # 生成一个0到π的等差数列
    x = np.linspace(0, np.pi, dim)
    # 应用正弦函数并根据steepness调整高度
    y = (np.sin(x) * steepness + 0.5).reshape(dim, 1)
    return y


def fitnessFunc(alpha, shape, FArray, HArray):
    betaArray = np.zeros((len(alpha), 1))
    tArray = np.zeros((len(alpha), FArray.shape[2], 1))
    Fc, Hc = getFcHc(alpha, FArray, HArray)
    for i in range(len(alpha)):
        Fi = FArray[i]
        Hi = HArray[i]
        beta_i, t_i = getComMIA(Fc, Hc, Fi, Hi)
        betaArray[i] = beta_i
        tArray[i] = t_i
    F, H = getSumFH(betaArray, tArray, Fc, Hc)
    e_up, e_down = getEupAndEdown(shape, F, H)
    maxDeltaE = e_up - e_down
    return maxDeltaE


def normalize(alpha):
    alpha[alpha < 0] = 0  # 将所有负值设置为0
    sum_alpha = np.sum(alpha)
    if sum_alpha > 0:
        alpha = alpha / sum_alpha  # 按比例缩放以使和为1
    else:
        alpha = np.ones_like(alpha) / len(alpha)  # 如果所有元素都为0，则平均分配
    return alpha


class Particle:
    def __init__(self, dim, shape, FArray, HArray, f=fitnessFunc):
        self.position = np.random.rand(dim)  # 随机初始化位置
        self.position = normalize(self.position)  # 正规化以满足约束
        self.velocity = np.random.uniform(-1, 1, dim)  # 随机初始化速度
        self.best_position = np.copy(self.position)
        self.best_value = f(self.position, shape, FArray, HArray)


def pso(
    dim,
    num_particles,
    max_iter,
    shape,
    FArray,
    HArray,
    vLimit=None,
    xLimit=None,
    w=1,
    c1=2,
    c2=2,
    f=fitnessFunc,
):
    if vLimit is None:
        vLimit = [-0.1, 0.1]
    if xLimit is None:
        xLimit = [0, 1]
    particles = [Particle(dim, shape, FArray, HArray, f) for _ in range(num_particles)]
    global_best_position = np.copy(particles[0].position)
    global_best_value = [f(global_best_position, shape, FArray, HArray)]
    iterBestValueList = [global_best_value[-1]]

    for i in range(max_iter):
        print(f"iter {i}/{max_iter}")
        for particle in particles:
            # 更新速度
            new_velocity = (
                w * particle.velocity
                + c1
                * np.random.rand(dim)
                * (particle.best_position - particle.position)
                + c2 * np.random.rand(dim) * (global_best_position - particle.position)
            )
            new_velocity = np.clip(
                new_velocity, vLimit[0], vLimit[1]
            )  # 限制速度在[-vmax, vmax]范围内
            particle.velocity = new_velocity

            # 更新位置
            particle.position += particle.velocity
            particle.position = np.clip(
                particle.position, xLimit[0], xLimit[1]
            )  # 限制位置在[xmin, xmax]范围内
            particle.position = normalize(particle.position)  # 正规化以满足约束

            # 更新个人最佳
            current_value = f(particle.position, shape, FArray, HArray)
            if current_value > particle.best_value:
                particle.best_position = np.copy(particle.position)
                particle.best_value = np.copy(current_value)

                # 更新全局最佳
                if current_value > global_best_value[-1]:
                    global_best_position = np.copy(particle.best_position)
                    global_best_value.append(np.copy(current_value))
        iterBestValueList.append(global_best_value[-1])
        print(f"global_best_value: {iterBestValueList[-1]}")
        if (
            i > 10 and abs(iterBestValueList[-1] - iterBestValueList[-10]) < 1e-6
        ):  # 适应度变化小于1e-6时，停止迭代
            print("early stop")
            break

    return global_best_position, iterBestValueList


def getVBCons(F, H, U_up, U_down, e_up, e_down, PM, shape, epsilon):
    P_up = PM @ U_up
    P_down = PM @ U_down
    cons = [
        F @ U_up <= H,
        F @ U_down <= H,
        e_up * (shape - epsilon) <= P_up,
        P_up <= e_up * (shape + epsilon),
        e_down * (shape - epsilon) <= P_down,
        P_down <= e_down * (shape + epsilon),
    ]
    return cons


def getEupAndEdown(shape, F, H, epsilon=0.05):
    dim = F.shape[1]
    I = np.eye(int(dim / 2))
    PM = np.concatenate((I, -I), axis=1)
    U_up = cp.Variable((dim, 1))
    U_down = cp.Variable((dim, 1))
    e_up = cp.Variable(1)
    e_down = cp.Variable(1)
    obj = cp.Maximize(e_up - e_down)
    cons = getVBCons(F, H, U_up, U_down, e_up, e_down, PM, shape, epsilon)
    prob = cp.Problem(obj, cons)
    solve_with_fallback(prob)
    return e_up.value, e_down.value


def getUBound(shape, F, H, e_up, e_down, epsilon=0.05):
    dim = F.shape[1]
    I = np.eye(int(dim / 2))
    PM = np.concatenate((I, -I), axis=1)
    U_up = cp.Variable((dim, 1))
    U_down = cp.Variable((dim, 1))
    obj = cp.Maximize(
        cp.sum(PM @ U_up - e_up * shape) + cp.sum(e_down * shape - PM @ U_down)
    )
    cons = getVBCons(F, H, U_up, U_down, e_up, e_down, PM, shape, epsilon)
    prob = cp.Problem(obj, cons)
    solve_with_fallback(prob)
    if prob.status == "infeasible":
        raise OptimiseError("infeasible")
    print(f"obj:{obj.value}")
    return U_up.value, U_down.value


def getUpAndDown(shape, F, H, epsilon=0.05, deltaT=0.5):
    dim = F.shape[1]
    I = np.eye(int(dim / 2))
    PM = np.concatenate((I, -I), axis=1)
    A = np.eye(int(dim / 2))
    for i in range(int(dim / 2)):
        A[i] -= np.ones(int(dim / 2)) * shape[i] * deltaT
    U_up = cp.Variable((dim, 1))
    U_down = cp.Variable((dim, 1))
    e_up = cp.Variable(1)
    e_down = cp.Variable(1)
    obj = cp.Maximize(e_up - e_down)
    P_up = PM @ U_up
    P_down = PM @ U_down
    cons = [
        F @ U_up <= H,
        F @ U_down <= H,
        e_up == cp.sum(P_up) * deltaT,
        e_down == cp.sum(P_down) * deltaT,
        cp.SOC(epsilon * e_up, A @ P_up),
        cp.SOC(epsilon * e_down, A @ P_down),
    ]
    prob = cp.Problem(obj, cons)
    solve_with_fallback(prob)
    if prob.status == "infeasible":
        raise OptimiseError("infeasible")
    return e_up.value, e_down.value, U_up.value, U_down.value


def getComFH(alpha, FArray, HArray):
    Fc, Hc = getFcHc(alpha, FArray, HArray)
    betaArray = np.zeros((len(alpha), 1))
    tArray = np.zeros((len(alpha), FArray.shape[2], 1))
    for i in range(len(alpha)):
        Fi = FArray[i]
        Hi = HArray[i]
        beta_i, t_i = getComMIA(Fc, Hc, Fi, Hi)
        print(f"beta_{i}:\n{beta_i}")
        betaArray[i] = beta_i
        tArray[i] = t_i
    F, H = getSumFH(betaArray, tArray, Fc, Hc)
    return F, H


def getPAndX(BatteryGroup, betaArray, tArray, U_up, U_down):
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
        Ui_up = betaArray[i] / sum_beta * (U_up - sum_t) + tArray[i]
        Ui_down = betaArray[i] / sum_beta * (U_down - sum_t) + tArray[i]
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
