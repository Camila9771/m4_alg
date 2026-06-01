# %%
import json
import numpy as np
import cvxpy as cp
from copy import deepcopy
from pathlib import Path
from typing import Dict, List, Any, Optional


def remove_rows(var, delete_rows):
	keep_rows = [i for i in range(var.shape[0]) if i not in delete_rows]
	if not keep_rows:
		return None
	filtered_var = cp.vstack([var[i, :] for i in keep_rows])
	return filtered_var


def load_config(config_path: str) -> Dict[str, Any]:
	"""读取配置文件"""
	if isinstance(config_path, dict):
		return config_path
	with open(config_path, 'r', encoding='utf-8') as f:
		config = json.load(f)
	return config


def generate_default_lcdl(dim: int) -> np.ndarray:
	"""
    生成默认的负荷准线(LCDL) - 水平线
    每个时刻权重相等，归一化后 sum = 1
    """
	lcdl = np.ones(dim) / dim
	return lcdl


def load_lcdl_from_file(filepath: str) -> np.ndarray:
	"""从文件加载LCDL"""
	with open(filepath, 'r', encoding='utf-8') as f:
		data = json.load(f)

	if 'LCDL_48' in data:
		return np.array(data['LCDL_48'])
	elif 'LCDL' in data:
		return np.array(data['LCDL'])
	elif 'lcdl' in data:
		return np.array(data['lcdl'])
	else:
		raise ValueError(f"LCDL file {filepath} does not contain 'LCDL_48', 'LCDL', or 'lcdl' key")


def resolve_lcdl_from_config(soc_cfg: Dict[str, Any], dim: int) -> tuple[np.ndarray, str]:
	"""从SOC配置解析准线；支持内联lcdl和文件两种方式。"""
	lcdl_data = soc_cfg.get('lcdl')
	if lcdl_data is None:
		lcdl_data = soc_cfg.get('LCDL')
	if lcdl_data is not None:
		lcdl = np.asarray(lcdl_data, dtype=float).reshape(-1)
		source = soc_cfg.get('lcdl_type', 'inline')
	elif soc_cfg.get('lcdl_file'):
		lcdl = load_lcdl_from_file(soc_cfg['lcdl_file']).reshape(-1)
		source = 'file'
	else:
		lcdl = generate_default_lcdl(dim)
		source = 'horizontal'

	if lcdl.size != dim:
		raise ValueError(f"LCDL length {lcdl.size} does not match dim={dim}")
	total = float(np.sum(lcdl))
	if abs(total) < 1e-9:
		raise ValueError("LCDL sum must not be zero")
	return lcdl / total, source


def build_soc_matrix(dim: int, deltaT: float, lcdl: np.ndarray) -> np.ndarray:
	"""
    构建SOC约束矩阵 A
    A @ P 表示功率曲线与目标曲线的偏差
    """
	# A矩阵：每行表示 P[i] - lcdl[i] * sum(P)
	# 这等价于 (I - lcdl @ ones.T) @ P
	I = np.eye(dim)
	ones = np.ones((dim, 1))
	lcdl_col = lcdl.reshape(-1, 1)

	# A = I - lcdl * ones^T，作用于P时：A @ P = P - lcdl * sum(P)
	A = I - lcdl_col @ ones.T

	# 乘以 deltaT 进行能量归一化
	A = A * np.sqrt(deltaT)

	return A


# 资源类型配置
RESOURCE_CONFIG = {
	'TCL': {
		'variable_type': '2dim',
		'coefficients': ['F', 'H'],
		'sign': 1,
		'has_binary': False
	},
	'ES': {
		'variable_type': '2dim',
		'coefficients': ['F', 'H'],
		'sign': 1,
		'has_binary': False,
	},
	'EV': {
		'variable_type': '2dim',
		'coefficients': ['F0', 'H0', 'SumBeta', 'SumT'],
		'sign': 1,
		'has_binary': False,
		'has_delete_columns': True
	},
	'TL': {
		'variable_type': 'dim',
		'coefficients': ['F', 'H'],
		'sign': 1,
		'has_binary': False
	},
	'PV': {
		'variable_type': 'dim',
		'coefficients': ['F', 'H'],
		'sign': -1,
		'has_binary': False
	},
	'MT': {
		'variable_type': 'dim',
		'coefficients': ['F', 'H'],
		'sign': -1,
		'has_binary': False
	},
	'RL': {
		'variable_type': 'dim',
		'coefficients': ['F', 'H'],
		'sign': 1,
		'has_binary': False
	}
}


def load_single_resource_data(data: Dict[str, Any]) -> Dict[str, Any]:
	"""读取单个资源聚合结果数据"""
	resource_type = data['resource_type']
	result = {
		'resource_type': resource_type,
		'location': data.get('location', 'unknown'),
		'global': data.get('global', {}),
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


def load_single_resource(filepath: str) -> Dict[str, Any]:
	"""读取单个资源聚合结果文件"""
	with open(filepath, 'r', encoding='utf-8') as f:
		data = json.load(f)
	return load_single_resource_data(data)


def load_all_resources(directory: str, pattern: str = "*.json") -> Dict[str, Dict[str, Any]]:
	"""从目录中读取所有资源聚合结果"""
	resources = {}
	dir_path = Path(directory)

	for filepath in dir_path.glob(pattern):
		try:
			data = load_single_resource(str(filepath))
			resource_type = data['resource_type']
			resources[resource_type] = data
			print(f"Loaded {resource_type} from {filepath.name}")
		except Exception as e:
			print(f"Error loading {filepath}: {e}")

	return resources


def load_all_resources_data(resource_results: Any) -> Dict[str, Dict[str, Any]]:
	"""从JSON数据读取所有资源聚合结果"""
	resources = {}
	if isinstance(resource_results, dict):
		if 'resource_type' in resource_results:
			items = [resource_results]
		else:
			items = resource_results.get('resources', resource_results)
		if isinstance(items, dict):
			iterator = items.values()
		else:
			iterator = items
	else:
		iterator = resource_results

	for data in iterator:
		parsed = load_single_resource_data(data)
		resources[parsed['resource_type']] = parsed

	return resources


class AggregatedOptimization:
	"""通用聚合优化问题构建器"""

	def __init__(self, resources: Dict[str, Dict[str, Any]], config: Optional[Dict[str, Any]] = None):
		self.resources = resources
		self.config = config or {}
		self.dim = None
		self.deltaT = None
		self.variables = {}
		self.binary_variables = {}
		self.constraints = []
		self.soc_info = {"enabled": False}
		self.soc_epsilon = None
		self.soc_matrix = None
		self.soc_absolute_tolerance = None

		# 优先从配置文件获取全局参数，否则从资源中获取
		global_cfg = self.config.get('global', {})

		for res_data in resources.values():
			self.dim = global_cfg.get('dim') or res_data['global']['dim']
			self.deltaT = global_cfg.get('deltaT') or res_data['global']['deltaT']
			self.tNow = global_cfg.get('tNow') or res_data['global'].get('tNow')
			break

		if self.dim is None:
			raise ValueError("No resources loaded")

	def _create_variable(self, resource_type: str, var_type: str) -> cp.Variable:
		"""创建对应类型的变量"""
		if var_type == '2dim':
			return cp.Variable((2 * self.dim, 1))
		else:
			return cp.Variable((self.dim, 1))

	def build(self, M: float = 1e6):
		"""构建优化问题"""
		dim = self.dim
		I = np.eye(dim)
		PM = np.concatenate((I, -I), axis=1)

		power_2dim = []
		power_dim = []

		for resource_type, res_data in self.resources.items():
			config = RESOURCE_CONFIG.get(resource_type, {})
			var_type = res_data.get('variable_type', config.get('variable_type', 'dim'))
			sign = config.get('sign', 1)

			if resource_type == 'EV':
				U0 = cp.Variable((2 * dim, 1))
				U = cp.Variable((2 * dim, 1))
				self.variables[f'{resource_type}_U0'] = U0
				self.variables[f'{resource_type}_U'] = U

				F0 = res_data['F0']
				H0 = res_data['H0']
				SumBeta = res_data['SumBeta']
				SumT = res_data['SumT']

				self.constraints.append(F0 @ U0 <= H0)
				self.constraints.append(U == SumBeta @ U0 + SumT)

				for group in res_data.get('deleteColumnsGroups', []):
					deleteColumns = group['deleteColumns']
					F0_filtered = group['F0_filtered']
					H0_filtered = group['H0_filtered']
					U0_filtered = remove_rows(U0, deleteColumns)
					self.constraints.append(F0_filtered @ U0_filtered <= H0_filtered)

				power_2dim.append((sign, U))

			else:
				var = self._create_variable(resource_type, var_type)
				self.variables[resource_type] = var

				F = res_data['F']
				H = res_data['H']
				self.constraints.append(F @ var <= H)

				if config.get('has_binary') and config.get('binary_type') == 'charge_discharge':
					Y = cp.Variable(dim, boolean=True)
					self.binary_variables[f'{resource_type}_Y'] = Y
					for i in range(dim):
						self.constraints.append(var[i] <= M * Y[i])
						self.constraints.append(var[i + dim] <= M * (1 - Y[i]))

				if var_type == '2dim':
					power_2dim.append((sign, var))
				else:
					power_dim.append((sign, var))

		self.P = cp.Variable((dim, 1))

		power_expr = 0
		for sign, var in power_2dim:
			power_expr = power_expr + sign * (PM @ var)
		for sign, var in power_dim:
			power_expr = power_expr + sign * var

		self.constraints.append(self.P == power_expr)

		self.e = cp.Variable(1)
		self.constraints.append(self.e == cp.sum(self.P) * self.deltaT)

		# 根据配置添加SOC约束
		self._apply_soc_constraint_from_config()

		return self

	def _apply_soc_constraint_from_config(self):
		"""根据配置文件应用SOC约束"""
		soc_cfg = self.config.get('soc_constraint', {})

		# 通过 flag 控制是否应用约束
		if not soc_cfg.get('flag', False):
			print("SOC constraint disabled (flag=false)")
			return

		epsilon = soc_cfg.get('epsilon', 0.0065)
		absolute_tolerance = soc_cfg.get('absolute_tolerance', 1e-5)

		lcdl, lcdl_type = resolve_lcdl_from_config(soc_cfg, self.dim)
		print(f"Using LCDL: {lcdl_type}")

		# 构建A矩阵并添加约束
		A = build_soc_matrix(self.dim, self.deltaT, lcdl)
		self.add_soc_constraint(epsilon, A, absolute_tolerance)
		self.soc_info = {
			"enabled": True,
			"epsilon": epsilon,
			"lcdl_type": lcdl_type,
			"lcdl": lcdl.tolist(),
			"rhs": "epsilon * abs(e) + absolute_tolerance",
			"absolute_tolerance": absolute_tolerance,
		}
		print(f"SOC constraint enabled: epsilon={epsilon}")

	def add_soc_constraint(self, epsilon: float, A: np.ndarray, absolute_tolerance: float = 1e-5):
		"""添加SOC约束"""
		self.soc_epsilon = epsilon
		self.soc_matrix = A
		self.soc_absolute_tolerance = absolute_tolerance
		return self

	def _soc_constraints_for_energy_sign(self, energy_sign: Optional[int]):
		if not self.soc_info["enabled"]:
			return []
		if energy_sign == 1:
			return [
				self.e >= 0,
				cp.SOC(self.soc_epsilon * self.e + self.soc_absolute_tolerance, self.soc_matrix @ self.P),
			]
		if energy_sign == -1:
			return [
				self.e <= 0,
				cp.SOC(self.soc_epsilon * (-self.e) + self.soc_absolute_tolerance, self.soc_matrix @ self.P),
			]
		raise ValueError("energy_sign must be 1 or -1 when LCDL constraint is enabled")

	def maximize_energy(self, energy_sign: Optional[int] = None):
		"""最大化能量"""
		obj = cp.Maximize(cp.sum(self.P))
		prob = cp.Problem(obj, self.constraints + self._soc_constraints_for_energy_sign(energy_sign))
		return prob

	def minimize_energy(self, energy_sign: Optional[int] = None):
		"""最小化能量"""
		obj = cp.Minimize(cp.sum(self.P))
		prob = cp.Problem(obj, self.constraints + self._soc_constraints_for_energy_sign(energy_sign))
		return prob

	def get_variable(self, name: str):
		"""获取变量"""
		return self.variables.get(name) or self.binary_variables.get(name)


def save_mix_aggregation_result(
		filepath: str,
		pUp: np.ndarray,
		pDown: np.ndarray,
		dim: int,
		deltaT: float,
		tNow: str,
		location: str = "node_1",
		description: str = "",
		resource_types: list = None,
		soc_constraint_info: dict = None
):
	"""保存异类聚合结果"""
	result = build_mix_aggregation_result(
		pUp=pUp,
		pDown=pDown,
		dim=dim,
		deltaT=deltaT,
		tNow=tNow,
		location=location,
		description=description,
		resource_types=resource_types,
		soc_constraint_info=soc_constraint_info,
	)

	# 确保输出目录存在
	output_dir = Path(filepath).parent
	output_dir.mkdir(parents=True, exist_ok=True)

	with open(filepath, 'w', encoding='utf-8') as f:
		json.dump(result, f, indent=2, ensure_ascii=False)

	print(f"Saved mix aggregation result to {filepath}")


def build_mix_aggregation_result(
		pUp: np.ndarray,
		pDown: np.ndarray,
		dim: int,
		deltaT: float,
		tNow: str,
		location: str = "node_1",
		description: str = "",
		resource_types: list = None,
		soc_constraint_info: dict = None
):
	"""构造异类聚合结果JSON数据"""
	result = {
		"description": description,
		"resource_type": "mix",
		"location": location,
		"global": {
			"dim": dim,
			"deltaT": deltaT,
			"tNow": tNow if isinstance(tNow, str) else str(tNow)
		},
		"mixResults": {
			"pUp": pUp.flatten().tolist(),
			"pDown": pDown.flatten().tolist(),
			"eUp": float(np.sum(pUp) * deltaT),
			"eDown": float(np.sum(pDown) * deltaT),
			"containedResources": resource_types or []
		},
		"businessCaliber": {
			"pUp": "功率上限，单位 kW",
			"pDown": "功率下限，单位 kW",
			"eUp": "总能量上限，单位 kWh",
			"eDown": "总能量下限，单位 kWh",
			"powerSignConvention": "正值表示资源从电网吸收有功功率；负值表示资源向电网注入有功功率"
		}
	}

	# 添加SOC约束信息
	if soc_constraint_info:
		result["soc_constraint"] = soc_constraint_info

	return result


def get_solver(solver_name: str):
	"""根据名称获取求解器"""
	solvers = {
		'ECOS': cp.ECOS,
		'ECOS_BB': cp.ECOS_BB,
		'SCS': cp.SCS,
		'OSQP': cp.OSQP,
		'MOSEK': cp.MOSEK,
		'GUROBI': cp.GUROBI,
		'CPLEX': cp.CPLEX,
	}
	return solvers.get(solver_name.upper(), cp.ECOS_BB)


def solve_energy_extreme(resources, config, direction, solver, verbose=False):
	"""Solve both convex energy-sign branches required by the LCDL absolute value."""
	soc_enabled = config.get('soc_constraint', {}).get('flag', False)
	energy_signs = (1, -1) if soc_enabled else (None,)
	solutions = []

	for energy_sign in energy_signs:
		opt = AggregatedOptimization(resources, config)
		opt.build()
		prob = opt.maximize_energy(energy_sign) if direction == 'max' else opt.minimize_energy(energy_sign)
		try:
			prob.solve(solver=solver, verbose=verbose)
		except cp.error.SolverError as exc:
			print(f"Skipping LCDL energy-sign branch sign={energy_sign}: {exc}")
			continue

		if prob.status in (cp.OPTIMAL, cp.OPTIMAL_INACCURATE) and opt.e.value is not None and opt.P.value is not None:
			e_value = float(np.asarray(opt.e.value).reshape(-1)[0])
			solutions.append((e_value, opt, prob, energy_sign))

	if not solutions:
		raise ValueError(f"No feasible {direction} energy branch found")

	selector = max if direction == 'max' else min
	e_value, opt, prob, energy_sign = selector(solutions, key=lambda item: item[0])
	print(f"Selected LCDL energy-sign branch: sign={energy_sign}, e={e_value}")
	return opt, prob


def derive_feasible_lcdl_from_file(filepath, solver_name='ECOS_BB'):
	"""Build an auto-generated LCDL from the center of unconstrained bound shapes."""
	resource = load_single_resource(filepath)
	resources = {resource['resource_type']: resource}
	config = {'soc_constraint': {'flag': False}}
	solver = get_solver(solver_name)
	opt_up, _ = solve_energy_extreme(resources, deepcopy(config), 'max', solver)
	opt_down, _ = solve_energy_extreme(resources, deepcopy(config), 'min', solver)
	powers = [opt_up.P.value.flatten(), opt_down.P.value.flatten()]
	totals = [float(np.sum(power)) for power in powers]
	significant_total = max(max(abs(total) for total in totals) * 1e-6, 1e-9)
	profiles = []

	for power, total in zip(powers, totals):
		if abs(total) > significant_total:
			profiles.append(power / total)

	if not profiles:
		return generate_default_lcdl(resource['global']['dim']).tolist()

	lcdl = np.mean(profiles, axis=0)
	return (lcdl / np.sum(lcdl)).tolist()


def run_heterogeneous_aggregation_data(config, resource_results=None):
	"""执行异类聚合并返回JSON数据，不读写中间文件"""
	config = load_config(config)
	if resource_results is None:
		input_cfg = config.get('input', {})
		resource_results = config.get('resources') or input_cfg.get('resources')
	if resource_results is None:
		raise ValueError("resource_results is required for JSON-data heterogeneous aggregation")

	resources = load_all_resources_data(resource_results)
	print(f"\nLoaded resources: {list(resources.keys())}")

	if not resources:
		raise ValueError("No resources loaded")

	for res_data in resources.values():
		dim = res_data['global']['dim']
		deltaT = res_data['global']['deltaT']
		tNow = res_data['global'].get('tNow', '')
		break

	output_cfg = config.get('output', {})
	solver_cfg = config.get('solver', {})
	solver = get_solver(solver_cfg.get('name', 'ECOS_BB'))
	verbose = solver_cfg.get('verbose', False)

	opt, prob = solve_energy_extreme(resources, config, 'max', solver, verbose)

	print(f"\nMaximize - Status: {prob.status}")
	print(f"e_up: {opt.e.value}")
	print(f"P_up: {opt.P.value.flatten()}")

	opt2, prob2 = solve_energy_extreme(resources, config, 'min', solver, verbose)

	print(f"\nMinimize - Status: {prob2.status}")
	print(f"e_down: {opt2.e.value}")
	print(f"P_down: {opt2.P.value.flatten()}")

	pUp = opt.P.value
	pDown = opt2.P.value
	soc_info = opt.soc_info

	return build_mix_aggregation_result(
		pUp=pUp,
		pDown=pDown,
		dim=dim,
		deltaT=deltaT,
		tNow=tNow,
		location=output_cfg.get('location', 'node_9'),
		description=output_cfg.get('description', 'HeterogeneousAggregationResult'),
		resource_types=list(resources.keys()),
		soc_constraint_info=soc_info
	)


def run_heterogeneous_aggregation(config_path='HeterAggInput/heter_agg_config.json'):
	# 读取配置文件
	try:
		config = load_config(config_path)
		print(f"Loaded config from {config_path}")
	except FileNotFoundError:
		print(f"Config file {config_path} not found, using defaults")
		config = {
			'input': {'directory': 'HomoAggOutput', 'pattern': '*.json'},
			'output': {
				'filepath': './HeterAggOutput/HeterAggResult.json',
				'location': 'node_1',
				'description': '节点1的异类资源聚合结果'
			},
			'soc_constraint': {'flag': False, 'epsilon': 0.0065, 'lcdl_file': None},
			'solver': {'name': 'ECOS_BB', 'verbose': False}
		}

	# 从配置读取输入输出路径
	input_cfg = config.get('input', {})
	output_cfg = config.get('output', {})
	solver_cfg = config.get('solver', {})

	# 加载所有资源
	resources = load_all_resources(
		directory=input_cfg.get('directory', 'HomoAggOutput'),
		pattern=input_cfg.get('pattern', '*.json')
	)

	print(f"\nLoaded resources: {list(resources.keys())}")

	if not resources:
		print("No resources loaded, exiting")
		exit(1)

	# 获取全局参数
	for res_data in resources.values():
		dim = res_data['global']['dim']
		deltaT = res_data['global']['deltaT']
		tNow = res_data['global'].get('tNow', '')
		break

	# 获取求解器
	solver = get_solver(solver_cfg.get('name', 'ECOS_BB'))
	verbose = solver_cfg.get('verbose', False)

	# 构建并求解最大化问题
	opt, prob = solve_energy_extreme(resources, config, 'max', solver, verbose)

	print(f"\nMaximize - Status: {prob.status}")
	print(f"e_up: {opt.e.value}")
	print(f"P_up: {opt.P.value.flatten()}")

	# 构建并求解最小化问题
	opt2, prob2 = solve_energy_extreme(resources, config, 'min', solver, verbose)

	print(f"\nMinimize - Status: {prob2.status}")
	print(f"e_down: {opt2.e.value}")
	print(f"P_down: {opt2.P.value.flatten()}")

	pUp = opt.P.value
	pDown = opt2.P.value

	# 准备SOC约束信息
	soc_info = opt.soc_info

	# 保存结果
	save_mix_aggregation_result(
		filepath=output_cfg.get('filepath', './HeterAggOutput/HeterAggResult.json'),
		pUp=pUp,
		pDown=pDown,
		dim=dim,
		deltaT=deltaT,
		tNow=tNow,
		location=output_cfg.get('location', 'node_9'),
		description=output_cfg.get('description', 'HeterogeneousAggregationResult'),
		resource_types=list(resources.keys()),
		soc_constraint_info=soc_info
	)
	return pUp, pDown, opt.e.value, opt2.e.value


if __name__ == "__main__":
	run_heterogeneous_aggregation('HeterAggInput/heter_agg_config.json')
