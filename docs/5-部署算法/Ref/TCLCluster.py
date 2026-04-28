"""
@Time : 2024/4/16 上午10:36
@Author : 杨宜龙
@Email : yilyang@foxmail.com
"""

import sys

import matplotlib.pyplot as plt

from .VB import *


def _scalar(value, name):
    arr = np.asarray(value, dtype=float)
    if arr.ndim == 0:
        return float(arr)
    flat = arr.reshape(-1)
    if flat.size != 1:
        raise ValueError(
            f"{name} must be scalar or size-1 array, got shape {arr.shape}"
        )
    return float(flat[0])


def _env_series(env_temp, dim):
    arr = np.asarray(env_temp, dtype=float)
    if arr.ndim == 0:
        return np.full(dim, float(arr))
    if arr.ndim == 1:
        flat = arr
    elif arr.ndim == 2:
        if 1 in arr.shape:
            flat = arr.reshape(-1)
        else:
            flat = arr[:, -1]
    else:
        raise ValueError(
            f"EnvTemp must be scalar, 1D, or 2D numeric array. Got shape {arr.shape}"
        )

    if flat.size < dim:
        raise ValueError(f"EnvTemp length {flat.size} is smaller than dim {dim}")
    return flat[:dim]


class TCL(VirtualBattery):
    def __init__(
        self,
        dim,
        Ca,
        Cm,
        Ra,
        Rm,
        yita,
        EnvTemp,
        pUp,
        pDown,
        xUp,
        xDown,
        p0=0.0,
        Ta0=26.0,
        Tm0=26.0,
        deltaT=0.5,
        pDischargeUp=0,
        pDischargeDown=0,
        yitaCharge=1,
        yitaDischarge=1,
        x0Loc=0,
    ):
        self.Ca = Ca
        self.Cm = Cm
        self.Ra = Ra
        self.Rm = Rm
        self.yita = yita
        self.EnvTemp = _env_series(EnvTemp, dim)
        self.Ta0 = _scalar(Ta0, "Ta0")
        self.Tm0 = _scalar(Tm0, "Tm0")
        self.Bp = None
        self.available = True
        super().__init__(
            dim,
            1,
            pUp,
            pDischargeUp,
            xUp,
            xDown,
            yitaCharge,
            yitaDischarge,
            _scalar(p0, "p0"),
            self.Ta0,
            pDown,
            pDischargeDown,
            deltaT,
            x0Loc,
            rampUp=pUp,
            rampDown=pUp,
        )

    def calcABC(self):
        self.A = np.eye(self.dim)
        self.Bp = np.zeros((self.dim, self.dim))
        self.C = np.zeros((self.dim, 1))
        A2, B2 = self.getA2B2()
        for n in range(1, self.dim + 1):
            # print(f'n:{n}')
            An = np.linalg.matrix_power(A2, n)
            # print(f'An:\n{An}')
            ci = An[0, 0] * self.Ta0 + An[0, 1] * self.Tm0
            for i in range(n):
                Ai = np.linalg.matrix_power(A2, i)
                # print(f'Ai:\n{Ai}')
                ci += (Ai[0, 0] * B2[0, 0] + Ai[0, 1] * B2[1, 0]) * float(
                    self.EnvTemp[n - 1 - i]
                )
                self.Bp[n - 1, n - 1 - i] = Ai[0, 0] * B2[0, 0] + Ai[0, 1] * B2[1, 0]
            self.C[n - 1, 0] = ci
        self.Bp = -self.Bp * self.yita * self.Ra
        self.B = np.concatenate((self.Bp, np.zeros((self.dim, self.dim))), axis=1)

    def getA2B2(self):
        b = 1 / (self.Ra * self.Ca) + 1 / (self.Rm * self.Ca) + 1 / (self.Rm * self.Cm)
        c = 1 / (self.Ra * self.Rm * self.Ca * self.Cm)
        r1 = -b / 2 + np.sqrt(b**2 - 4 * c) / 2
        r2 = -b / 2 - np.sqrt(b**2 - 4 * c) / 2
        Z = (np.exp(r1 * self.deltaT) - np.exp(r2 * self.deltaT)) / np.sqrt(
            b**2 - 4 * c
        )
        M = (np.exp(r1 * self.deltaT) + np.exp(r2 * self.deltaT)) / 2
        a11 = M - (b / 2) * Z + 1 / (self.Rm * self.Cm) * Z
        a12 = 1 / (self.Rm * self.Ca) * Z
        a21 = 1 / (self.Rm * self.Cm) * Z
        a22 = M + (b / 2) * Z - 1 / (self.Rm * self.Cm) * Z
        b1 = 1 - M - (b / 2) * Z + 1 / (self.Ra * self.Ca) * Z
        b2 = 1 - M - (b / 2) * Z
        A2 = np.array([[a11, a12], [a21, a22]])
        B2 = np.array([[b1], [b2]])
        return A2, B2


def getTCLArray(
    TCLNum,
    redundancy,
    sigma,
    RaMean,
    CaMean,
    RmMean,
    CmMean,
    yitaMean,
    pUpBoundMean,
    pDownBound,
    p0,
    Ta0Mean,
    Tm0Mean,
    deltaTempMean,
):
    redTCLNum = int(TCLNum * redundancy)
    RaArray = np.random.normal(RaMean, sigma * RaMean, redTCLNum)
    CaArray = np.random.normal(CaMean, sigma * CaMean, redTCLNum)
    CaArray = np.where(CaArray < 0, 0.05, CaArray)
    RmArray = np.random.normal(RmMean, sigma * RmMean, redTCLNum)
    CmArray = np.random.normal(CmMean, sigma * CmMean, redTCLNum)
    yitaArray = np.random.normal(yitaMean, sigma * yitaMean, redTCLNum)
    pUpBoundArray = np.random.normal(pUpBoundMean, sigma * pUpBoundMean, redTCLNum)
    Ta0Array = np.random.normal(Ta0Mean, 0.01 * Ta0Mean, redTCLNum)
    Tm0Array = np.random.normal(Tm0Mean, 0.01 * Tm0Mean, redTCLNum)
    deltaTempArray = np.random.normal(deltaTempMean, sigma * deltaTempMean, redTCLNum)
    xUpArray = Ta0Array + deltaTempArray
    xDownArray = Ta0Array - deltaTempArray
    return (
        redTCLNum,
        RaArray,
        CaArray,
        RmArray,
        CmArray,
        yitaArray,
        pUpBoundArray,
        pDownBound,
        xUpArray,
        xDownArray,
        Ta0Array,
        Tm0Array,
        p0,
    )


def getTCLGroup(
    dim,
    deltaT,
    EnvTemp,
    TCLNum,
    redundancy,
    sigma,
    RaMean,
    CaMean,
    RmMean,
    CmMean,
    yitaMean,
    pUpBoundMean,
    pDownBound,
    p0,
    Ta0Mean,
    Tm0Mean,
    deltaTempMean,
):
    (
        redTCLNum,
        RaArray,
        CaArray,
        RmArray,
        CmArray,
        yitaArray,
        pUpBoundArray,
        pDownBound,
        xUpArray,
        xDownArray,
        Ta0Array,
        Tm0Array,
        p0,
    ) = getTCLArray(
        TCLNum,
        redundancy,
        sigma,
        RaMean,
        CaMean,
        RmMean,
        CmMean,
        yitaMean,
        pUpBoundMean,
        pDownBound,
        p0,
        Ta0Mean,
        Tm0Mean,
        deltaTempMean,
    )

    TCLGroup = []
    for i in range(redTCLNum):
        tcl = TCL(
            dim,
            CaArray[i],
            CmArray[i],
            RaArray[i],
            RmArray[i],
            yitaArray[i],
            EnvTemp,
            pUpBoundArray[i],
            pDownBound,
            xUpArray[i],
            xDownArray[i],
            p0,
            Ta0Array[i],
            Tm0Array[i],
            deltaT,
        )
        feasibleState = checkIndividualVBFeasible(tcl)
        # print(problem.status)
        if feasibleState != "infeasible":
            TCLGroup.append(tcl)
            # print(np.all(tcl.F @ u.value <= tcl.H + 1e-5))
        else:
            print(f"tcl{i} is infeasible")
        if len(TCLGroup) == TCLNum:
            break
    print(f"TCLNum:\n {len(TCLGroup)}")
    return TCLGroup


def getTCLFH(TCLGroup):
    F0, H0 = getF0H0(TCLGroup)
    betaArray, tArray = getBetaTArray(TCLGroup, F0, H0)
    F, H = getSumFH(betaArray, tArray, F0, H0)
    return F, H, betaArray, tArray


def getTCLRegulatoryCapacity(NCDL, F, H, epsilon=0.05):
    e_up, e_down = getEupAndEdown(NCDL, F, H, epsilon)
    if e_up is None or e_down is None:
        print("e_up or e_down is None")
        print("无法跟随目标形状")
        sys.exit()
    U_up, U_down = getUBound(NCDL, F, H, e_up, e_down, epsilon)
    return e_up, e_down, U_up, U_down


def getIndividualList(
    Group, betaArray, tArray, U_up, U_down, dim, deltaT, showNum=5, chosenI=0, tNow=8
):
    UUpList, UDownList, PUpList, PDownList, XUpList, XDownList = getPAndX(
        Group, betaArray, tArray, U_up, U_down
    )
    x_Bound = [tNow + i * deltaT for i in range(dim)]
    # print(f'x_Bound:\n {x_Bound}')
    for i in range(showNum):
        plt.plot(x_Bound, PUpList[i], marker="o", label=f"upperBoundP{i}")
        plt.plot(x_Bound, PDownList[i], marker="o", label=f"lowerBoundP{i}")
    plt.legend()
    plt.show()
    for i in range(showNum):
        plt.plot(x_Bound, XUpList[i], marker="o", label=f"upperBoundX{i}")
        plt.plot(x_Bound, XDownList[i], marker="o", label=f"lowerBoundX{i}")
    plt.plot(x_Bound, Group[chosenI].xUp, marker="o", label=f"xUp{chosenI}")
    plt.plot(x_Bound, Group[chosenI].xDown, marker="o", label=f"xDown{chosenI}")
    plt.legend()
    plt.show()
    return UUpList, UDownList, PUpList, PDownList, XUpList, XDownList
