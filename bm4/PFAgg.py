# %%
# %%
import json
import numpy as np
import cvxpy as cp
from pathlib import Path
from typing import Dict, List, Any, Optional
import time

# %%
# ==================== 数据读取函数 ====================

def _load_json_source(source):
    if isinstance(source, dict):
        return source
    with open(source, 'r', encoding='utf-8') as f:
        return json.load(f)


def GetLineData(filePath):
    """读取线路数据"""
    data = _load_json_source(filePath)

    valid_r = [float(line['r']) for line in data['LineData'] if line['r'] is not None]
    valid_x = [float(line['x']) for line in data['LineData'] if line['x'] is not None]

    mean_r = sum(valid_r) / len(valid_r) if valid_r else 0.08
    mean_x = sum(valid_x) / len(valid_x) if valid_x else 0.07

    lineData = []
    for line in data['LineData']:
        fbus = int(line['fbus'])
        tbus = int(line['tbus'])

        if line['r'] is None:
            if line['x'] is not None and float(line['x']) < 0.02:
                r = 0.001
            else:
                r = mean_r
        else:
            r = float(line['r'])

        if line['x'] is None:
            if line['r'] is not None:
                x = r * 0.8
            else:
                x = mean_x
        else:
            x = float(line['x'])

        b_2 = float(line['b_2'])
        ratio = float(line['ratio'])
        lineData.append([fbus, tbus, r, x, b_2, ratio])

    return np.asmatrix(lineData)


def GetNodeData(filePath):
    """读取节点数据"""
    node_data = _load_json_source(filePath)

    nodeData = []
    for moment in node_data['NodeData']:
        nodeData_t = []
        for node in moment['data']:
            bus_i = int(node['bus'])
            node_type = int(node['type'])
            pg = float(node['pg'])
            qg = float(node['qg'])
            pd = float(node['pl'])
            qd = float(node['ql'])
            vm = float(node['v'])
            va = float(node['theta'])
            gs = bs = 0
            nodeData_t.append([bus_i, node_type, pd, qd, pg, qg, gs, bs, vm, va])
        nodeData.append(np.asmatrix(nodeData_t))

    return nodeData


def getBasicInf(filePath):
    """读取基本信息"""
    file = _load_json_source(filePath)
    pwscId = file['pwscId']
    Ub = float(file['Ub'])
    Sb = float(file['Sb'])
    dim = int(file['dim'])
    deltaT = float(file['deltaT'])
    tNow = float(file['tNow'])
    return pwscId, Ub, Sb, dim, deltaT, tNow


# %%
# ==================== 聚合结果读取函数 ====================

def load_homogeneous_result_data(data: Dict[str, Any]) -> Dict[str, Any]:
    """读取同类聚合结果数据"""
    resource_type = data['resource_type']
    result = {
        'resource_type': resource_type,
        'location': data.get('location', 'unknown'),
        'global': data.get('global', {}),
        'is_mix': False
    }

    if resource_type == 'EV':
        ev_data = data['EVResults']
        result['F0'] = np.array(ev_data['F0'])
        result['H0'] = np.array(ev_data['H0'])
        result['SumBeta'] = np.array(ev_data['SumBeta'])
        result['SumT'] = np.array(ev_data['SumT'])
        result['EVNum'] = ev_data['EVNum']
        result['deleteColumnsGroups'] = [
            {
                'deleteColumns': group['deleteColumns'],
                'F0_filtered': np.array(group['F0_filtered']),
                'H0_filtered': np.array(group['H0_filtered'])
            }
            for group in ev_data['deleteColumnsGroups']
        ]
        result['variable_type'] = '2dim'
    else:
        fh_data = data['FHResults']
        result['F'] = np.array(fh_data['F'])
        result['H'] = np.array(fh_data['H'])
        if resource_type in ['TCL', 'ES']:
            result['variable_type'] = '2dim'
        else:
            result['variable_type'] = 'dim'

    return result


def load_homogeneous_result(filepath: str) -> Dict[str, Any]:
    """读取同类聚合结果文件"""
    data = _load_json_source(filepath)
    return load_homogeneous_result_data(data)


def load_heterogeneous_result_data(data: Dict[str, Any]) -> Dict[str, Any]:
    """读取异类聚合结果数据"""
    result = {
        'resource_type': 'mix',
        'location': data.get('location', 'unknown'),
        'global': data['global'],
        'is_mix': True,
        'pUp': np.array(data['mixResults']['pUp']).reshape(-1, 1),
        'pDown': np.array(data['mixResults']['pDown']).reshape(-1, 1),
        'eUp': data['mixResults']['eUp'],
        'eDown': data['mixResults']['eDown'],
        'containedResources': data['mixResults'].get('containedResources', [])
    }

    return result


def load_heterogeneous_result(filepath: str) -> Dict[str, Any]:
    """读取异类聚合结果文件"""
    data = _load_json_source(filepath)
    return load_heterogeneous_result_data(data)


def load_node_resource_data(data: Dict[str, Any]) -> Dict[str, Any]:
    """自动识别并读取节点资源数据（同类或异类）"""
    resource_type = data.get('resource_type', '')

    if resource_type == 'mix':
        return load_heterogeneous_result_data(data)
    else:
        return load_homogeneous_result_data(data)


def load_node_resource(filepath: str) -> Dict[str, Any]:
    """自动识别并读取节点资源（同类或异类）"""
    data = _load_json_source(filepath)
    return load_node_resource_data(data)


# %%
# ==================== 辅助函数 ====================

def remove_rows(var, delete_rows):
    """移除变量中的指定行"""
    keep_rows = [i for i in range(var.shape[0]) if i not in delete_rows]
    if not keep_rows:
        return None
    filtered_var = cp.vstack([var[i, :] for i in keep_rows])
    return filtered_var


def estimate_q_max_from_resource(res_data: Dict[str, Any], q_ratio: float = 0.1) -> float:
    """基于有功上界估算无功范围"""
    if res_data['is_mix']:
        pUp = res_data['pUp']
        p_upper_bound = np.max(np.abs(pUp))
    elif res_data['resource_type'] == 'EV':
        H0 = res_data['H0']
        dim = res_data['global'].get('dim', H0.shape[0] // 24)
        p_upper_bound = np.max(np.abs(H0[:dim]))
    elif res_data['variable_type'] == '2dim':
        H = res_data['H']
        dim = res_data['global'].get('dim', H.shape[0] // 24)
        p_upper_bound = np.max(np.abs(H[:dim]))
    else:
        H = res_data['H']
        p_upper_bound = np.max(np.abs(H))

    q_max = p_upper_bound * q_ratio
    return q_max


def generate_default_lcdl(dim: int, tNow: float, deltaT: float) -> np.ndarray:
    """
    生成默认的负荷准线(LCDL)

    这是一个简化的日负荷曲线，实际应用中应该从外部数据读取
    """
    # 水平线：每个时刻权重相等
    lcdl = np.ones((dim, 1)) / dim

    # 归一化确保 sum(lcdl) * deltaT = 1
    lcdl = lcdl / (np.sum(lcdl) * deltaT)

    return lcdl
    # 典型日负荷曲线（48点，半小时分辨率）
    # LCDL_48 = [
    #     0.0102, 0.0101, 0.0099, 0.0097, 0.0101, 0.0099, 0.0097, 0.0096,
    #     0.0098, 0.0096, 0.0095, 0.0093, 0.0091, 0.0092, 0.0093, 0.0093,
    #     0.0094, 0.0093, 0.0093, 0.0092, 0.0087, 0.0086, 0.0084, 0.0083,
    #     0.0071, 0.0071, 0.0070, 0.0071, 0.0061, 0.0061, 0.0061, 0.0062,
    #     0.0054, 0.0057, 0.0061, 0.0066, 0.0066, 0.0073, 0.0080, 0.0088,
    #     0.0094, 0.0103, 0.0111, 0.0117, 0.0120, 0.0125, 0.0130, 0.0134
    # ]
    #
    # # 根据deltaT调整
    # if deltaT == 0.5:
    #     lcdl_full = LCDL_48
    # elif deltaT == 1.0:
    #     lcdl_full = [(LCDL_48[i] + LCDL_48[i+1]) for i in range(0, len(LCDL_48), 2)]
    # else:
    #     # 插值或其他处理
    #     lcdl_full = LCDL_48
    #
    # # 根据tNow和dim截取
    # start_idx = int(tNow / deltaT) if deltaT <= 1 else int(tNow)
    # start_idx = start_idx % len(lcdl_full)
    #
    # lcdl = []
    # for i in range(dim):
    #     idx = (start_idx + i) % len(lcdl_full)
    #     lcdl.append(lcdl_full[idx])
    #
    # lcdl = np.array(lcdl).reshape(-1, 1)
    # # 归一化
    # lcdl = lcdl / (np.sum(lcdl) * deltaT)
    #
    # return lcdl


# %%
# ==================== 默认资源类型配置 ====================

DEFAULT_RESOURCE_TYPE_IS_GENERATOR = {
    'EV': False,
    'TCL': False,
    'ES': False,
    'TL': False,
    'RL': False,
    'PV': True,
    'MT': True,
    'WT': True,
    'mix': False,
}


# %%
# ==================== 节点资源配置类 ====================

class NodeResourceConfig:
    """节点资源配置"""

    def __init__(self):
        self.node_resources: Dict[int, Dict[str, Any]] = {}
        self.node_is_generator: Dict[int, bool] = {}

    def add_resource(self, bus: int, resource_data: Dict[str, Any], is_generator: Optional[bool] = None):
        """为节点添加资源"""
        self.node_resources[bus] = resource_data

        if is_generator is not None:
            self.node_is_generator[bus] = is_generator
        else:
            resource_type = resource_data['resource_type']
            self.node_is_generator[bus] = DEFAULT_RESOURCE_TYPE_IS_GENERATOR.get(resource_type, False)

        gen_str = "发电" if self.node_is_generator[bus] else "用电"
        print(f"节点 {bus} 添加资源: {resource_data['resource_type']} ({gen_str})")

    def get_resource(self, bus: int) -> Optional[Dict[str, Any]]:
        """获取节点资源"""
        return self.node_resources.get(bus)

    def is_generator(self, bus: int) -> bool:
        """判断节点资源是否为发电资源"""
        return self.node_is_generator.get(bus, False)

    def get_all_buses(self) -> List[int]:
        """获取所有有资源的节点"""
        return list(self.node_resources.keys())


# %%
# ==================== 考虑潮流的聚合优化器 ====================

class PowerFlowAggregationOptimizer:
    """考虑潮流约束的聚合优化器"""

    def __init__(self, network_file: str, node_config: NodeResourceConfig, q_ratio: float = 0.1):
        """
        初始化优化器

        Args:
            network_file: 网络数据文件路径
            node_config: 节点资源配置
            q_ratio: 无功与有功上界的比例
        """
        self.network_file = network_file
        self.node_config = node_config
        self.q_ratio = q_ratio

        # 读取网络参数
        self.pwscId, self.Ub, self.Sb, self.dim, self.deltaT, self.tNow = getBasicInf(network_file)
        self.Zb = self.Ub ** 2 / self.Sb
        self.Ib = self.Sb / self.Ub
        self.currentLimit = 500 / 1000  # kA

        # 读取线路和节点数据
        self._load_network_data()

        # 资源相关变量
        self.resource_variables = {}
        self.resource_power = {}
        self.resource_q_max = {}

        # SOC形状约束相关
        self.soc_constraint_enabled = False
        self.epsilon = None
        self.soc_absolute_tolerance = None
        self.A_soc = None
        self.LCDL = None

        # 计算每个资源节点的无功上界
        self._calculate_resource_q_max()

        # 通过潮流计算基准功率
        self._calculate_baseline_power()

    def _load_network_data(self):
        """加载网络数据"""
        self.lineData = GetLineData(self.network_file)
        for i in range(self.lineData.shape[0]):
            self.lineData[i, 2] = self.lineData[i, 2] / self.Zb
            self.lineData[i, 3] = self.lineData[i, 3] / self.Zb

        nodeData = GetNodeData(self.network_file)

        for i in range(len(nodeData)):
            for j in range(nodeData[i].shape[0]):
                nodeData[i][j, 2] = nodeData[i][j, 2] / self.Sb
                nodeData[i][j, 3] = nodeData[i][j, 3] / self.Sb
                nodeData[i][j, 4] = nodeData[i][j, 4] / self.Sb
                nodeData[i][j, 5] = nodeData[i][j, 5] / self.Sb

        self.nodeData = np.array(nodeData)
        self.nodeNum = nodeData[0].shape[0]
        self.lineNum = self.lineData.shape[0]

        print(f"网络信息: {self.nodeNum} 节点, {self.lineNum} 线路")
        print(f"优化参数: dim={self.dim}, deltaT={self.deltaT}, tNow={self.tNow}")

    def _calculate_resource_q_max(self):
        """计算每个资源节点的无功上界"""
        for bus in self.node_config.get_all_buses():
            res_data = self.node_config.get_resource(bus)
            q_max = estimate_q_max_from_resource(res_data, self.q_ratio)
            self.resource_q_max[bus] = q_max
            print(f"节点 {bus} 无功上界: {q_max:.4f} kW")

    def _calculate_baseline_power(self):
        """通过潮流计算得到根节点基准注入功率"""
        print("\n计算基准潮流...")
        dim = self.dim
        nodeNum = self.nodeNum
        lineNum = self.lineNum
        lineData = self.lineData
        nodeData = self.nodeData

        vi = cp.Variable((dim, nodeNum))
        lij = cp.Variable((dim, lineNum))
        Pij = cp.Variable((dim, lineNum))
        Qij = cp.Variable((dim, lineNum))
        Pi = cp.Variable((dim, nodeNum))
        Qi = cp.Variable((dim, nodeNum))

        constraints = []

        for j in range(nodeNum):
            bus = j + 1

            if bus != 1:
                Pj = -nodeData[:, j, 2].flatten() + nodeData[:, j, 4].flatten()
                Qj = -nodeData[:, j, 3].flatten() + nodeData[:, j, 5].flatten()
                constraints.append(Pi[:, j] == Pj)
                constraints.append(Qi[:, j] == Qj)

            Pf = 0
            Pt = 0
            for k in range(lineNum):
                if lineData[k, 0] == bus:
                    Pf += Pij[:, k]
            for i in range(lineNum):
                if lineData[i, 1] == bus:
                    Pt += Pij[:, i] - lineData[i, 2] * lij[:, i]
            constraints.append(Pi[:, j] == Pf - Pt)

            Qf = 0
            Qt = 0
            for k in range(lineNum):
                if lineData[k, 0] == bus:
                    Qf += Qij[:, k]
            for i in range(lineNum):
                if lineData[i, 1] == bus:
                    Qt += Qij[:, i] - lineData[i, 3] * lij[:, i]
            constraints.append(Qi[:, j] == Qf - Qt)

            constraints.append(vi[:, j] <= 1.1 ** 2)
            constraints.append(vi[:, j] >= 0.9 ** 2)

        constraints.append(vi[:, 0] == 1.05 ** 2)

        for b in range(lineNum):
            fbus = int(lineData[b, 0])
            tbus = int(lineData[b, 1])
            r = float(lineData[b, 2])
            x = float(lineData[b, 3])

            constraints.append(
                vi[:, tbus - 1] == vi[:, fbus - 1] - 2 * (r * Pij[:, b] + x * Qij[:, b]) + (r ** 2 + x ** 2) * lij[:, b]
            )

            constraints.append(lij[:, b] >= 0)

            for t in range(dim):
                constraints.append(
                    cp.SOC(lij[t, b] + vi[t, fbus - 1],
                           cp.vstack([2 * Pij[t, b], 2 * Qij[t, b], lij[t, b] - vi[t, fbus - 1]]))
                )

        obj = cp.Minimize(cp.sum(lij))
        prob = cp.Problem(obj, constraints)
        prob.solve(solver=cp.ECOS)

        if prob.status == 'optimal' or prob.status == 'optimal_inaccurate':
            self.p_baseline = Pi.value[:, 0]
            self.q_baseline = Qi.value[:, 0]
            print(f"基准潮流计算完成")
            print(f"根节点基准注入功率 (MW): {self.p_baseline * self.Sb}")
        else:
            print(f"警告: 基准潮流计算失败，状态: {prob.status}")
            self.p_baseline = np.sum(nodeData[:, :, 2] - nodeData[:, :, 4], axis=1).flatten()
            self.q_baseline = np.sum(nodeData[:, :, 3] - nodeData[:, :, 5], axis=1).flatten()

    def add_soc_constraint(
            self,
            epsilon: float,
            A: np.ndarray = None,
            LCDL: np.ndarray = None,
            absolute_tolerance: float = 1e-5,
    ):
        """
        添加SOC形状约束（功率曲线形状约束）

        约束形式: ||A @ Pout|| <= epsilon * |e| + absolute_tolerance
        其中 A = I - ones * LCDL.T * deltaT
        这确保功率曲线 Pout 接近 e * LCDL 的形状

        Args:
            epsilon: 形状偏差容许度，越小越接近准线形状
                     典型值: np.sqrt(np.log(1/0.9)) / 50 ≈ 0.0065
            A: 变换矩阵，如果为None则根据LCDL自动生成
            LCDL: 负荷准线（归一化的功率形状），如果为None则使用默认值
        """
        dim = self.dim
        deltaT = self.deltaT

        # 生成或使用提供的LCDL
        if LCDL is None:
            LCDL = generate_default_lcdl(dim, self.tNow, deltaT)
        else:
            LCDL = np.array(LCDL, dtype=float).reshape(-1, 1)
            total = float(np.sum(LCDL) * deltaT)
            if abs(total) < 1e-9:
                raise ValueError("LCDL sum must not be zero")
            LCDL = LCDL / total

        self.LCDL = LCDL.flatten()

        # 生成A矩阵
        if A is None:
            A = np.eye(dim)
            for i in range(dim):
                A[i] -= np.ones(dim) * self.LCDL[i] * deltaT

        self.epsilon = epsilon
        self.soc_absolute_tolerance = absolute_tolerance
        self.A_soc = A
        self.soc_constraint_enabled = True
        self.soc_constraint_info = {
            "enabled": True,
            "epsilon": epsilon,
            "rhs": "epsilon * abs(e) + absolute_tolerance",
            "absolute_tolerance": absolute_tolerance,
            "lcdl": self.LCDL.tolist(),
        }

        print(f"已添加SOC形状约束: epsilon = {epsilon:.6f}")
        print(f"LCDL形状: min={np.min(self.LCDL):.4f}, max={np.max(self.LCDL):.4f}")

    def _create_resource_variables_and_constraints(self, bus: int, res_data: Dict[str, Any]):
        """为节点创建资源变量和约束"""
        dim = self.dim
        I = np.eye(dim)
        PM = np.concatenate((I, -I), axis=1)

        resource_type = res_data['resource_type']
        constraints = []

        if res_data['is_mix']:
            P_node = cp.Variable((dim, 1))
            pUp = res_data['pUp']
            pDown = res_data['pDown']

            constraints.append(P_node <= pUp)
            constraints.append(P_node >= pDown)

            self.resource_variables[f'bus_{bus}_P'] = P_node
            self.resource_power[bus] = P_node

            print(f"节点 {bus}: 异类聚合资源, 包含 {res_data['containedResources']}")

        elif resource_type == 'EV':
            U0 = cp.Variable((2 * dim, 1))
            U = cp.Variable((2 * dim, 1))

            F0 = res_data['F0']
            H0 = res_data['H0']
            SumBeta = res_data['SumBeta']
            SumT = res_data['SumT']

            constraints.append(F0 @ U0 <= H0)
            constraints.append(U == SumBeta @ U0 + SumT)

            for group in res_data.get('deleteColumnsGroups', []):
                deleteColumns = group['deleteColumns']
                F0_filtered = group['F0_filtered']
                H0_filtered = group['H0_filtered']
                if deleteColumns:
                    U0_filtered = remove_rows(U0, deleteColumns)
                    if U0_filtered is not None:
                        constraints.append(F0_filtered @ U0_filtered <= H0_filtered)
                else:
                    constraints.append(F0_filtered @ U0 <= H0_filtered)

            P_node = PM @ U

            self.resource_variables[f'bus_{bus}_U0'] = U0
            self.resource_variables[f'bus_{bus}_U'] = U
            self.resource_power[bus] = P_node

            print(f"节点 {bus}: EV 资源, {res_data['EVNum']} 辆")

        elif res_data['variable_type'] == '2dim':
            U = cp.Variable((2 * dim, 1))
            F = res_data['F']
            H = res_data['H']

            constraints.append(F @ U <= H)

            P_node = PM @ U

            self.resource_variables[f'bus_{bus}_U'] = U
            self.resource_power[bus] = P_node

            print(f"节点 {bus}: {resource_type} 资源 (2dim)")

        else:
            P = cp.Variable((dim, 1))
            F = res_data['F']
            H = res_data['H']

            constraints.append(F @ P <= H)

            P_node = P

            self.resource_variables[f'bus_{bus}_P'] = P
            self.resource_power[bus] = P_node

            print(f"节点 {bus}: {resource_type} 资源 (dim)")

        return constraints

    def _build_power_flow_constraints(self, Pout, Qout=None):
        """构建潮流约束"""
        dim = self.dim
        nodeNum = self.nodeNum
        lineNum = self.lineNum
        lineData = self.lineData
        nodeData = self.nodeData

        vi = cp.Variable((dim, nodeNum))
        lij = cp.Variable((dim, lineNum))
        Pij = cp.Variable((dim, lineNum))
        Qij = cp.Variable((dim, lineNum))
        Pi = cp.Variable((dim, nodeNum))
        Qi = cp.Variable((dim, nodeNum))

        constraints = []

        # 关联输出功率
        constraints.append(Pout == Pi[:, 0])

        # 为每个有资源的节点创建无功变量
        Qres = {}
        for bus in self.node_config.get_all_buses():
            q_max = self.resource_q_max[bus]
            q_max_pu = q_max / (1000 * self.Sb)

            Qres[bus] = cp.Variable((dim, 1))
            constraints.append(Qres[bus] <= q_max_pu)
            constraints.append(Qres[bus] >= -q_max_pu)

        # 节点功率平衡
        for j in range(nodeNum):
            bus = j + 1

            if bus != 1:
                Pj = -cp.Constant(nodeData[:, j, 2].reshape(-1, 1)) + cp.Constant(nodeData[:, j, 4].reshape(-1, 1))

                if bus in self.resource_power:
                    P_resource = self.resource_power[bus]
                    is_gen = self.node_config.is_generator(bus)

                    if is_gen:
                        Pj = Pj + P_resource / (1000 * self.Sb)
                    else:
                        Pj = Pj - P_resource / (1000 * self.Sb)

                constraints.append(Pi[:, j] == Pj.flatten())

            Pf = 0
            Pt = 0
            for k in range(lineNum):
                if lineData[k, 0] == bus:
                    Pf += Pij[:, k]
            for i in range(lineNum):
                if lineData[i, 1] == bus:
                    Pt += Pij[:, i] - float(lineData[i, 2]) * lij[:, i]
            constraints.append(Pi[:, j] == Pf - Pt)

            if bus != 1:
                Qj = -cp.Constant(nodeData[:, j, 3].reshape(-1, 1)) + cp.Constant(nodeData[:, j, 5].reshape(-1, 1))

                if bus in Qres:
                    is_gen = self.node_config.is_generator(bus)
                    if is_gen:
                        Qj = Qj + Qres[bus]
                    else:
                        Qj = Qj - Qres[bus]

                constraints.append(Qi[:, j] == Qj.flatten())

            Qf = 0
            Qt = 0
            for k in range(lineNum):
                if lineData[k, 0] == bus:
                    Qf += Qij[:, k]
            for i in range(lineNum):
                if lineData[i, 1] == bus:
                    Qt += Qij[:, i] - float(lineData[i, 3]) * lij[:, i]
            constraints.append(Qi[:, j] == Qf - Qt)

            constraints.append(vi[:, j] <= np.ones(dim) * 1.1 ** 2)
            constraints.append(vi[:, j] >= np.ones(dim) * 0.9 ** 2)

        constraints.append(vi[:, 0] == np.ones(dim) * 1.05 ** 2)

        for b in range(lineNum):
            fbus = int(lineData[b, 0])
            tbus = int(lineData[b, 1])
            r = float(lineData[b, 2])
            x = float(lineData[b, 3])

            constraints.append(
                vi[:, tbus - 1] == vi[:, fbus - 1] - 2 * (r * Pij[:, b] + x * Qij[:, b]) + (r ** 2 + x ** 2) * lij[:, b]
            )

            constraints.append(lij[:, b] <= np.ones(dim) * (self.currentLimit / self.Ib) ** 2)
            constraints.append(lij[:, b] >= np.zeros(dim))

            for t in range(dim):
                constraints.append(
                    cp.SOC(
                        lij[t, b] + vi[t, fbus - 1],
                        cp.vstack([2 * Pij[t, b], 2 * Qij[t, b], lij[t, b] - vi[t, fbus - 1]])
                    )
                )

        self.vi = vi
        self.lij = lij
        self.Pij = Pij
        self.Qij = Qij
        self.Pi = Pi
        self.Qi = Qi
        self.Qres = Qres

        return constraints

    def optimize(self, direction: str = 'max', energy_sign: Optional[int] = None):
        """
        执行优化

        Args:
            direction: 'max' 最大化能量, 'min' 最小化能量

        Returns:
            p_adjustable: 调节能力（优化结果 - 基准负荷）
            e_adjustable: 调节能量
        """
        dim = self.dim
        constraints = []

        self.resource_variables = {}
        self.resource_power = {}

        # 1. 为每个节点创建资源变量和约束
        for bus in self.node_config.get_all_buses():
            res_data = self.node_config.get_resource(bus)
            resource_constraints = self._create_resource_variables_and_constraints(bus, res_data)
            constraints.extend(resource_constraints)

        # 2. 创建输出功率变量
        Pout = cp.Variable(dim)
        P_adjust_expr = Pout - cp.Constant(self.p_baseline)
        e = cp.Variable(1)
        constraints.append(e == cp.sum(P_adjust_expr) * self.deltaT)

        # 3. 构建潮流约束
        pf_constraints = self._build_power_flow_constraints(Pout)
        constraints.extend(pf_constraints)

        # 4. 添加SOC形状约束（如果启用）
        if self.soc_constraint_enabled:
            # ||A @ Pout|| <= epsilon * |e| + absolute_tolerance，支持PV等负功率场景
            # 这确保功率曲线接近 e * LCDL 的形状
            if energy_sign == 1:
                constraints.append(e >= 0)
                constraints.append(cp.SOC(self.epsilon * e + self.soc_absolute_tolerance, self.A_soc @ P_adjust_expr))
            elif energy_sign == -1:
                constraints.append(e <= 0)
                constraints.append(cp.SOC(self.epsilon * (-e) + self.soc_absolute_tolerance, self.A_soc @ P_adjust_expr))
            else:
                raise ValueError("energy_sign must be 1 or -1 when LCDL constraint is enabled")
            print(f"应用SOC形状约束")

        # 5. 定义目标函数
        if direction == 'max':
            obj = cp.Maximize(e)
        else:
            obj = cp.Minimize(e)

        # 6. 求解
        prob = cp.Problem(obj, constraints)

        tic = time.time()
        prob.solve(solver=cp.ECOS)
        toc = time.time()

        print(f"\n优化方向: {'最大化' if direction == 'max' else '最小化'}")
        print(f"求解状态: {prob.status}")
        print(f"求解时间: {toc - tic:.3f} 秒")

        # 7. 计算调节能力
        if prob.status not in (cp.OPTIMAL, cp.OPTIMAL_INACCURATE) or Pout.value is None:
            self.Pout = Pout
            self.e = e
            self.prob = prob
            self.p_optimized = None
            self.p_adjustable = None
            self.e_adjustable = None
            self.e_value = None
            return None, None

        p_optimized = Pout.value
        p_adjustable = p_optimized - self.p_baseline
        e_adjustable = np.sum(p_adjustable) * self.deltaT

        print(f"\n根节点功率分析:")
        print(f"  优化后功率 (MW): {p_optimized * self.Sb}")
        print(f"  基准负荷 (MW): {self.p_baseline * self.Sb}")
        print(f"  调节能力 (MW): {p_adjustable * self.Sb}")
        print(f"  调节能量: {e_adjustable * self.Sb * 1000:.3f} kWh")

        self.Pout = Pout
        self.e = e
        self.prob = prob
        self.p_optimized = p_optimized
        self.p_adjustable = p_adjustable
        self.e_adjustable = e_adjustable
        self.e_value = e.value

        return p_adjustable, e_adjustable

    def get_resource_power_values(self):
        """获取各节点资源功率值"""
        result = {}
        for bus, P_var in self.resource_power.items():
            if hasattr(P_var, 'value') and P_var.value is not None:
                result[bus] = P_var.value.flatten()
            elif hasattr(P_var, 'value'):
                try:
                    result[bus] = np.array(P_var.value).flatten()
                except:
                    result[bus] = None
        return result

    def get_optimization_details(self):
        """获取优化详细结果"""
        details = {
            'p_optimized': self.p_optimized,
            'p_baseline': self.p_baseline,
            'p_adjustable': self.p_adjustable,
            'e_adjustable': self.e_adjustable,
            'resource_q_max': self.resource_q_max
        }

        if self.soc_constraint_enabled:
            details['LCDL'] = self.LCDL
            details['e_times_LCDL'] = self.e_value * self.LCDL
            details['epsilon'] = self.epsilon

        return details


# %%
# ==================== 输出函数 ====================

def save_powerflow_aggregation_result(
        filepath: str,
        pUp: np.ndarray,
        pDown: np.ndarray,
        eUp: float,
        eDown: float,
        pwscId: str,
        Ub: float,
        Sb: float,
        dim: int,
        deltaT: float,
        tNow: float,
        node_resources: Dict[int, Dict[str, Any]],
        p_baseline: np.ndarray = None,
        LCDL: np.ndarray = None,
        description: str = ""
):
    """保存考虑潮流的聚合结果"""
    result = build_powerflow_aggregation_result(
        pUp=pUp,
        pDown=pDown,
        eUp=eUp,
        eDown=eDown,
        pwscId=pwscId,
        Ub=Ub,
        Sb=Sb,
        dim=dim,
        deltaT=deltaT,
        tNow=tNow,
        node_resources=node_resources,
        p_baseline=p_baseline,
        LCDL=LCDL,
        description=description,
    )

    Path(filepath).parent.mkdir(parents=True, exist_ok=True)
    with open(filepath, 'w', encoding='utf-8') as f:
        json.dump(result, f, indent=2, ensure_ascii=False)

    print(f"结果已保存到 {filepath}")


def build_powerflow_aggregation_result(
        pUp: np.ndarray,
        pDown: np.ndarray,
        eUp: float,
        eDown: float,
        pwscId: str,
        Ub: float,
        Sb: float,
        dim: int,
        deltaT: float,
        tNow: float,
        node_resources: Dict[int, Dict[str, Any]],
        p_baseline: np.ndarray = None,
        LCDL: np.ndarray = None,
        description: str = ""
):
    """构造考虑潮流的聚合结果JSON数据"""
    result = {
        "description": description,
        "resource_type": "powerflow_aggregation",
        "pwscId": pwscId,
        "Ub": Ub,
        "Sb": Sb,
        "global": {
            "dim": dim,
            "deltaT": deltaT,
            "tNow": tNow
        },
        "aggregationResults": {
            "pUp": pUp.flatten().tolist(),
            "pDown": pDown.flatten().tolist(),
            "eUp": float(eUp),
            "eDown": float(eDown)
        },
        "targetNode": 1,
        "meaning": "节点1（根节点/变电站侧）可观测调节能力",
        "businessCaliber": {
            "pUp": "功率上限，单位 kW",
            "pDown": "功率下限，单位 kW",
            "eUp": "总能量上限，单位 kWh",
            "eDown": "总能量下限，单位 kWh",
            "powerSignConvention": "正值表示资源从电网吸收有功功率；负值表示资源向电网注入有功功率"
        },
        "nodeResources": {
            str(k): {"type": v["type"], "is_generator": v["is_generator"]}
            for k, v in node_resources.items()
        }
    }

    if LCDL is not None:
        result["LCDL"] = LCDL.flatten().tolist()

    return result


# %%
# ==================== 主程序 ====================

def _load_lcdl_for_soc(soc_config):
    lcdl_data = soc_config.get('LCDL') or soc_config.get('lcdl')
    if lcdl_data is not None:
        return np.array(lcdl_data).reshape(-1, 1)

    lcdl_file = soc_config.get('lcdl_file', None)
    if lcdl_file and Path(lcdl_file).exists():
        with open(lcdl_file, 'r', encoding='utf-8') as f:
            file_data = json.load(f)
        return np.array(file_data.get('LCDL', file_data.get('lcdl'))).reshape(-1, 1)

    return None


def _optimize_powerflow_extreme(network_source, node_config, q_ratio, soc_config, direction):
    """Solve both convex energy-sign branches required by the LCDL absolute value."""
    optimizer = PowerFlowAggregationOptimizer(network_source, node_config, q_ratio=q_ratio)
    soc_enabled = bool(soc_config and soc_config.get('flag', False))
    if soc_enabled:
        epsilon = soc_config.get('epsilon', 0.1)
        optimizer.add_soc_constraint(
            epsilon,
            LCDL=_load_lcdl_for_soc(soc_config),
            absolute_tolerance=soc_config.get('absolute_tolerance', 1e-5),
        )

    if soc_enabled:
        energy_signs = (-1, 1) if direction == 'max' else (1, -1)
    else:
        energy_signs = (None,)

    solutions = []
    for energy_sign in energy_signs:
        power, energy = optimizer.optimize(direction=direction, energy_sign=energy_sign)
        if power is not None:
            solutions.append((float(energy), energy_sign, power))

    if not solutions:
        raise ValueError(f"No feasible {direction} energy branch found")

    selector = max if direction == 'max' else min
    energy, energy_sign, power = selector(solutions, key=lambda item: item[0])
    if energy_sign != energy_signs[-1]:
        power, energy = optimizer.optimize(direction=direction, energy_sign=energy_sign)

    print(f"Selected LCDL energy-sign branch: sign={energy_sign}, e={energy}")
    return optimizer, power, energy


def _resolve_node_resource_data(item, node_resource_results=None):
    if 'resource' in item:
        return load_node_resource_data(item['resource'])
    if 'resource_data' in item:
        return load_node_resource_data(item['resource_data'])
    if 'resource_file' in item:
        return load_node_resource(item['resource_file'])

    if node_resource_results is not None:
        bus = item['bus']
        if isinstance(node_resource_results, dict):
            data = node_resource_results.get(bus, node_resource_results.get(str(bus)))
        else:
            data = node_resource_results[bus]
        if data is not None:
            return load_node_resource_data(data)

    raise ValueError(f"节点 {item.get('bus')} 缺少 resource/resource_data/resource_file")


def run_powerflow_aggregation_data(config, network_data=None, node_resource_results=None):
    """执行潮流约束聚合并返回JSON数据，不读写中间文件"""
    config = _load_json_source(config)
    network_data = network_data or config.get('network') or config.get('network_data')
    if network_data is None:
        network_file = config.get('network_file')
        if not network_file:
            raise ValueError("network_data or network_file is required")
        network_data = _load_json_source(network_file)

    q_ratio = config.get('q_ratio', 0.1)
    resource_configs = config['node_resources']
    soc_config = config.get('soc_constraint', None)

    node_config = NodeResourceConfig()
    for item in resource_configs:
        bus = item['bus']
        is_generator = item.get('is_generator', None)
        res_data = _resolve_node_resource_data(item, node_resource_results=node_resource_results)
        node_config.add_resource(bus, res_data, is_generator=is_generator)

    if not node_config.get_all_buses():
        raise ValueError("No resources loaded")

    print("\n" + "=" * 50)
    print("求解功率上界（最大化）")
    print("=" * 50)
    optimizer, pUp, eUp = _optimize_powerflow_extreme(
        network_data, node_config, q_ratio, soc_config, direction='max'
    )
    p_baseline = optimizer.p_baseline

    print("\n" + "=" * 50)
    print("求解功率下界（最小化）")
    print("=" * 50)
    optimizer2, pDown, eDown = _optimize_powerflow_extreme(
        network_data, node_config, q_ratio, soc_config, direction='min'
    )

    node_resources = {
        bus: {
            "type": optimizer.node_config.get_resource(bus)['resource_type'],
            "is_generator": optimizer.node_config.is_generator(bus)
        }
        for bus in optimizer.node_config.get_all_buses()
    }

    return build_powerflow_aggregation_result(
        pUp=pUp * optimizer.Sb * 1000,
        pDown=pDown * optimizer.Sb * 1000,
        eUp=eUp * optimizer.Sb * 1000,
        eDown=eDown * optimizer.Sb * 1000,
        pwscId=optimizer.pwscId,
        Ub=optimizer.Ub,
        Sb=optimizer.Sb,
        dim=optimizer.dim,
        deltaT=optimizer.deltaT,
        tNow=optimizer.tNow,
        node_resources=node_resources,
        p_baseline=p_baseline * optimizer.Sb * 1000,
        LCDL=optimizer.LCDL if optimizer.soc_constraint_enabled else None,
        description=config.get("description", "考虑潮流约束的多节点资源聚合结果（调节能力）")
    )


def main_with_config(config_file: str = None):
    """从配置文件加载并执行优化"""

    if config_file and Path(config_file).exists():
        with open(config_file, 'r', encoding='utf-8') as f:
            config = json.load(f)

        network_file = config['network_file']
        output_file = config.get('output_file', 'PowerFlowAggResult.json')
        q_ratio = config.get('q_ratio', 0.1)
        resource_configs = config['node_resources']
        soc_config = config.get('soc_constraint', None)

    else:
        print("配置文件不存在，使用默认配置")
        network_file = 'PFinput/powerflow.json'
        output_file = 'PFoutput/PowerFlowAggResult.json'
        q_ratio = 0.1
        resource_configs = [
            {"bus": 7, "resource_file": "HomoAggOutput/homogeneous_aggregation_result_tcl.json"},
            {"bus": 8, "resource_file": "HomoAggOutput/homogeneous_aggregation_result_ev.json"},
            {"bus": 9, "resource_file": "HeterAggOutput/HeterAggResult.json"}
        ]
        soc_config = None

    # 创建节点资源配置
    node_config = NodeResourceConfig()

    # 加载各节点资源
    for item in resource_configs:
        bus = item['bus']
        filepath = item['resource_file']
        is_generator = item.get('is_generator', None)

        try:
            res_data = load_node_resource(filepath)
            node_config.add_resource(bus, res_data, is_generator=is_generator)
        except FileNotFoundError:
            print(f"警告: 文件 {filepath} 不存在，跳过节点 {bus}")
        except Exception as e:
            print(f"警告: 加载节点 {bus} 资源失败: {e}")

    if not node_config.get_all_buses():
        print("错误: 没有成功加载任何资源")
        return

    # 求解上界（最大化）
    print("\n" + "=" * 50)
    print("求解功率上界（最大化）")
    print("=" * 50)
    optimizer, pUp, eUp = _optimize_powerflow_extreme(
        network_file, node_config, q_ratio, soc_config, direction='max'
    )

    resource_powers_up = optimizer.get_resource_power_values()
    print("\n各节点资源功率 (kW):")
    for bus, power in resource_powers_up.items():
        if power is not None:
            gen_str = "(发电)" if node_config.is_generator(bus) else "(用电)"
            print(f"  节点 {bus} {gen_str}: {power * 1000}")

    p_baseline = optimizer.p_baseline
    details_up = optimizer.get_optimization_details()

    print("\n" + "=" * 50)
    print("求解功率下界（最小化）")
    print("=" * 50)
    optimizer2, pDown, eDown = _optimize_powerflow_extreme(
        network_file, node_config, q_ratio, soc_config, direction='min'
    )

    resource_powers_down = optimizer2.get_resource_power_values()
    print("\n各节点资源功率 (kW):")
    for bus, power in resource_powers_down.items():
        if power is not None:
            gen_str = "(发电)" if node_config.is_generator(bus) else "(用电)"
            print(f"  节点 {bus} {gen_str}: {power * 1000}")

    # 打印汇总结果
    print("\n" + "=" * 50)
    print("聚合结果汇总（调节能力）")
    print("=" * 50)
    print(f"基准负荷 (MW): {p_baseline * optimizer.Sb}")
    print(f"调节能力上界 (MW): {pUp * optimizer.Sb}")
    print(f"调节能力下界 (MW): {pDown * optimizer.Sb}")
    print(f"调节能量上界: {eUp * optimizer.Sb * 1000:.3f} kWh")
    print(f"调节能量下界: {eDown * optimizer.Sb * 1000:.3f} kWh")

    # 保存结果
    node_resources = {
        bus: {
            "type": optimizer.node_config.get_resource(bus)['resource_type'],
            "is_generator": optimizer.node_config.is_generator(bus)
        }
        for bus in optimizer.node_config.get_all_buses()
    }

    save_powerflow_aggregation_result(
        filepath=output_file,
        pUp=pUp * optimizer.Sb * 1000,
        pDown=pDown * optimizer.Sb * 1000,
        eUp=eUp * optimizer.Sb * 1000,
        eDown=eDown * optimizer.Sb * 1000,
        pwscId=optimizer.pwscId,
        Ub=optimizer.Ub,
        Sb=optimizer.Sb,
        dim=optimizer.dim,
        deltaT=optimizer.deltaT,
        tNow=optimizer.tNow,
        node_resources=node_resources,
        p_baseline=p_baseline * optimizer.Sb * 1000,
        LCDL=optimizer.LCDL if optimizer.soc_constraint_enabled else None,
        description="考虑潮流约束的多节点资源聚合结果（调节能力）"
    )

    return pUp, pDown, eUp, eDown


if __name__ == '__main__':
    main_with_config('PFinput/node_resource_config.json')
