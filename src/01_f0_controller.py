#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
模块编号: 01
模块名称: 总控漏斗 F₀ (F0_Global_Rule_Center)
所属分区: 一、顶层根级底座模块
核心职责: 统一制定并执行分层晋升、主动遗忘、重要度计算、子漏斗调度的全局规则

依赖模块: 02(子漏斗集群状态), 22(权重系数), 40(容量配额)
被依赖模块: 全部 02-57 漏斗内核模块
"""

from typing import Dict, List, Optional, Any, Tuple, Enum
from dataclasses import dataclass, field
import time
import uuid


# ==================== 枚举定义 ====================

class FunnelOperation(Enum):
    """漏斗操作类型"""
    CREATE = "create"
    MERGE = "merge"
    RECYCLE = "recycle"


class EmergencyLevel(Enum):
    """紧急指令级别"""
    NORMAL = "normal"
    PAUSE = "pause"
    RESUME = "resume"
    SHUTDOWN = "shutdown"


class SystemMode(Enum):
    """系统运行模式"""
    NORMAL = "normal"
    DEGRADED = "degraded"


class SafetyLevel(Enum):
    """系统安全级别"""
    NORMAL = "NORMAL"
    ELEVATED = "ELEVATED"
    HIGH = "HIGH"
    CRITICAL = "CRITICAL"


# ==================== 数据结构 ====================

@dataclass
class FunnelClusterSnapshot:
    """子漏斗集群状态快照"""
    active_funnels: int
    idle_funnels: int
    total_items: int
    funnel_ids: List[str]
    timestamp: float = field(default_factory=time.time)


@dataclass
class GlobalEvent:
    """全局事件信号"""
    event_type: str          # safety_event / user_command / system_error
    source: str
    data: Dict[str, Any]
    priority: int = 0        # 0最低, 3最高
    timestamp: float = field(default_factory=time.time)


@dataclass
class ImportanceConfig:
    """重要度配置参数"""
    alpha: float = 0.40
    beta: float = 0.35
    gamma: float = 0.25


@dataclass
class RuleInstruction:
    """全局规则指令"""
    rule_type: str           # promotion / forget / quota / safety
    params: Dict[str, Any]
    target_modules: List[str]
    timestamp: float = field(default_factory=time.time)


@dataclass
class LayerQuotaConstraint:
    """分层存储约束参数"""
    l1_ratio: float = 0.10
    l2_ratio: float = 0.02
    l3_ratio: float = 0.006
    l4_ratio: float = 0.0018
    l5_ratio: float = 0.001


@dataclass
class SystemRunStatus:
    """系统运行状态汇总"""
    total_memory_used: int
    total_memory_quota: int
    usage_rate: float
    active_funnels: int
    max_funnels: int
    system_mode: SystemMode
    safety_level: SafetyLevel
    uptime_seconds: float


# ==================== 主类定义 ====================

class F0_Controller:
    """
    总控漏斗 F₀ - 全局规则中枢
    
    负责:
    1. 统一调度规则管理
    2. 子漏斗创建/合并/回收管控
    3. 分层存储约束下发
    4. 安全事件紧急响应
    5. 系统运行状态监控
    """
    
    NMAX_DEFAULT = 100
    CAPACITY_WARNING_THRESHOLD = 0.90
    CONVERGENCE_TRIGGER_RATIO = 0.95
    
    def __init__(self, nmax: int = NMAX_DEFAULT):
        """
        初始化总控漏斗
        
        Args:
            nmax: 子漏斗数量上限
        """
        self.module_id = "01"
        self.module_name = "F0_Global_Rule_Center"
        
        # 核心配置
        self.nmax = nmax
        self.importance_config = ImportanceConfig()
        self.layer_quota = LayerQuotaConstraint()
        self.safety_level = SafetyLevel.NORMAL
        self.system_mode = SystemMode.NORMAL
        
        # 运行时状态
        self._start_time = time.time()
        self._last_cluster_snapshot: Optional[FunnelClusterSnapshot] = None
        self._cluster_data_stale = False
        self._emergency_active = False
        
        # 规则变更日志
        self._rule_change_log: List[Dict[str, Any]] = []
        
        # 降级模式标记
        self._degraded_mode = False
        self._freeze_promotions = False
        self._freeze_funnel_creation = False
        
        print(f"[{self.module_id}] 总控漏斗 F₀ 初始化完成, Nmax={self.nmax}")
    
    # ========== 集群状态管理 ==========
    
    def receive_cluster_snapshot(self, snapshot: FunnelClusterSnapshot) -> None:
        """
        接收子漏斗集群状态快照 (来源: 模块02, 每1秒)
        
        Args:
            snapshot: 集群状态快照
        """
        self._last_cluster_snapshot = snapshot
        self._cluster_data_stale = False
        print(f"[{self.module_id}] 接收集群快照: 活跃漏斗={snapshot.active_funnels}, "
              f"总条目={snapshot.total_items}")
    
    def _check_cluster_health(self) -> None:
        """检查集群数据是否过期"""
        if self._last_cluster_snapshot is None:
            self._cluster_data_stale = True
            print(f"[{self.module_id}] 警告: 未收到集群快照, 标记为 UNKNOWN")
            return
        
        age = time.time() - self._last_cluster_snapshot.timestamp
        if age > 3.0:
            self._cluster_data_stale = True
            print(f"[{self.module_id}] 警告: 集群快照过期 ({age:.1f}秒), 使用最后有效数据")
    
    # ========== 全局事件处理 ==========
    
    def receive_global_event(self, event: GlobalEvent) -> Optional[RuleInstruction]:
        """
        接收全局事件 (来源: MemoryBus)
        
        Args:
            event: 全局事件
            
        Returns:
            如需下发紧急指令则返回 RuleInstruction, 否则返回 None
        """
        print(f"[{self.module_id}] 接收全局事件: {event.event_type}, "
              f"来源={event.source}, 优先级={event.priority}")
        
        if event.event_type == "safety_event":
            return self._handle_safety_event(event)
        elif event.event_type == "user_command":
            return self._handle_user_command(event)
        elif event.event_type == "system_error":
            return self._handle_system_error(event)
        
        return None
    
    def _handle_safety_event(self, event: GlobalEvent) -> RuleInstruction:
        """处理安全事件"""
        if event.priority >= 3:
            self._emergency_active = True
            return RuleInstruction(
                rule_type="safety",
                params={"action": "shutdown_all_non_critical"},
                target_modules=["02", "03", "06", "09", "12", "15"]
            )
        elif event.priority >= 2:
            return RuleInstruction(
                rule_type="safety",
                params={"action": "pause_writes"},
                target_modules=["03"]
            )
        return RuleInstruction(
            rule_type="safety",
            params={"action": "log_only"},
            target_modules=["55"]
        )
    
    def _handle_user_command(self, event: GlobalEvent) -> Optional[RuleInstruction]:
        """处理用户指令"""
        command = event.data.get("command", "")
        
        if command == "set_importance_weights":
            alpha = event.data.get("alpha", self.importance_config.alpha)
            beta = event.data.get("beta", self.importance_config.beta)
            gamma = event.data.get("gamma", self.importance_config.gamma)
            
            if not (0 <= alpha <= 1 and 0 <= beta <= 1 and 0 <= gamma <= 1):
                print(f"[{self.module_id}] 错误: 权重系数超出 [0,1] 范围")
                return None
            
            if alpha + beta + gamma > 1.0:
                print(f"[{self.module_id}] 错误: 权重系数之和超过 1.0")
                return None
            
            self.importance_config = ImportanceConfig(alpha=alpha, beta=beta, gamma=gamma)
            return RuleInstruction(
                rule_type="importance_update",
                params={"alpha": alpha, "beta": beta, "gamma": gamma},
                target_modules=["22", "23"]
            )
        
        return None
    
    def _handle_system_error(self, event: GlobalEvent) -> RuleInstruction:
        """处理系统错误"""
        error_module = event.data.get("module_id", "unknown")
        print(f"[{self.module_id}] 系统错误: 模块 {error_module} 上报异常")
        
        if error_module == "01":
            return self._enter_degraded_mode("自身故障")
        
        return RuleInstruction(
            rule_type="error_log",
            params={"error_module": error_module, "data": event.data},
            target_modules=["55"]
        )
    
    # ========== 重要度配置 ==========
    
    def receive_importance_config(self, config: ImportanceConfig) -> None:
        """
        接收重要度配置参数 (来源: 模块22)
        
        Args:
            config: 重要度配置
        """
        self.importance_config = config
        print(f"[{self.module_id}] 重要度配置更新: α={config.alpha}, "
              f"β={config.beta}, γ={config.gamma}")
    
    # ========== 容量监控 ==========
    
    def receive_capacity_usage(self, usage_rate: float) -> Optional[RuleInstruction]:
        """
        接收容量配额使用率 (来源: 模块40, 每10秒)
        
        Args:
            usage_rate: 使用率 [0.0, 1.0]
            
        Returns:
            如需下发约束调整则返回 RuleInstruction, 否则返回 None
        """
        print(f"[{self.module_id}] 容量使用率: {usage_rate:.1%}")
        
        if usage_rate > self.CAPACITY_WARNING_THRESHOLD:
            return RuleInstruction(
                rule_type="quota_tighten",
                params={
                    "usage_rate": usage_rate,
                    "forget_threshold_boost": 0.20
                },
                target_modules=["28", "30", "41"]
            )
        
        return None
    
    # ========== 异常处理 ==========
    
    def receive_module_exception(self, exception_list: List[Dict[str, Any]]) -> Optional[RuleInstruction]:
        """
        接收模块异常上报 (来源: 任意子模块)
        
        Args:
            exception_list: 异常列表
            
        Returns:
            如需降级则返回 RuleInstruction
        """
        for exc in exception_list:
            module_id = exc.get("module_id", "unknown")
            error_type = exc.get("error_type", "unknown")
            print(f"[{self.module_id}] 模块 {module_id} 异常: {error_type}")
        
        return None
    
    # ========== 漏斗调度 ==========
    
    def evaluate_funnel_operations(self) -> List[Dict[str, Any]]:
        """
        评估是否需要执行漏斗操作
        
        Returns:
            漏斗操作指令列表
        """
        self._check_cluster_health()
        
        if self._last_cluster_snapshot is None:
            return []
        
        operations = []
        active_count = self._last_cluster_snapshot.active_funnels
        
        if active_count >= self.nmax * self.CONVERGENCE_TRIGGER_RATIO:
            operations.append({
                "operation": FunnelOperation.MERGE,
                "reason": f"漏斗数接近上限 ({active_count}/{self.nmax})",
                "priority": "HIGH"
            })
        
        return operations
    
    # ========== 降级模式 ==========
    
    def _enter_degraded_mode(self, reason: str) -> RuleInstruction:
        """进入降级模式"""
        self._degraded_mode = True
        self._freeze_funnel_creation = True
        self._freeze_promotions = True
        self.system_mode = SystemMode.DEGRADED
        
        print(f"[{self.module_id}] 进入降级模式: {reason}")
        
        return RuleInstruction(
            rule_type="degrade",
            params={
                "reason": reason,
                "freeze_funnel_creation": True,
                "freeze_promotions": True,
                "core_read_write_only": True
            },
            target_modules=["02", "03", "27", "31"]
        )
    
    # ========== 配置查询 ==========
    
    def get_layer_thresholds(self) -> Dict[str, Tuple[float, float]]:
        """获取各层级的晋升阈值 (τ, θ)"""
        return {
            "L1_to_L2": (60, 0.15),
            "L2_to_L3": (3600, 0.30),
            "L3_to_L4": (86400, 0.55),
            "L4_to_L5": (604800, 0.85),
        }
    
    def get_forget_thresholds(self) -> Dict[str, float]:
        """获取各层级的遗忘阈值"""
        return {
            "L1": 0.05,
            "L2": 0.10,
            "L3": 0.20,
            "L4": 0.35,
        }
    
    # ========== 状态上报 ==========
    
    def generate_status_report(self) -> SystemRunStatus:
        """生成运行状态汇总 (每5秒上报至 MemoryBus)"""
        if self._last_cluster_snapshot:
            usage_rate = (
                self._last_cluster_snapshot.total_items / 100000.0
                if self._last_cluster_snapshot.total_items > 0 else 0.0
            )
        else:
            usage_rate = 0.0
        
        return SystemRunStatus(
            total_memory_used=self._last_cluster_snapshot.total_items if self._last_cluster_snapshot else 0,
            total_memory_quota=10 * 1024 * 1024 * 1024,
            usage_rate=usage_rate,
            active_funnels=self._last_cluster_snapshot.active_funnels if self._last_cluster_snapshot else 0,
            max_funnels=self.nmax,
            system_mode=self.system_mode,
            safety_level=self.safety_level,
            uptime_seconds=time.time() - self._start_time
        )


# ==================== 单元测试 ====================

if __name__ == "__main__":
    print("=" * 60)
    print("模块 01 - 总控漏斗 F₀ 单元测试")
    print("=" * 60)
    
    passed = 0
    failed = 0
    
    # --- TC01-01: 漏斗数达上限，不创建新漏斗 ---
    print("\n[TC01-01] 漏斗数 = Nmax, 收到新场景事件")
    try:
        controller = F0_Controller(nmax=50)
        snapshot = FunnelClusterSnapshot(
            active_funnels=50,
            idle_funnels=0,
            total_items=5000,
            funnel_ids=[f"funnel_{i}" for i in range(50)]
        )
        controller.receive_cluster_snapshot(snapshot)
        
        operations = controller.evaluate_funnel_operations()
        assert len(operations) >= 1, "应触发合并操作"
        assert operations[0]["operation"] == FunnelOperation.MERGE, "应为合并操作"
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # --- TC01-02: 容量使用率超阈值 ---
    print("\n[TC01-02] 容量使用率 = 92%")
    try:
        controller = F0_Controller()
        instruction = controller.receive_capacity_usage(0.92)
        assert instruction is not None, "应下发约束指令"
        assert instruction.rule_type == "quota_tighten", "应为配额收紧指令"
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # --- TC01-03: 安全急停事件 ---
    print("\n[TC01-03] MemoryBus 收到 ECC 安全急停信号")
    try:
        controller = F0_Controller()
        event = GlobalEvent(
            event_type="safety_event",
            source="ECC-05",
            data={"action": "emergency_stop"},
            priority=3
        )
        instruction = controller.receive_global_event(event)
        assert instruction is not None, "应下发紧急指令"
        assert instruction.rule_type == "safety", "应为安全指令"
        assert instruction.params["action"] == "shutdown_all_non_critical", "应关闭非核心操作"
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # --- TC01-04: 正常周期性状态上报 ---
    print("\n[TC01-04] 正常周期性运行 5 秒后上报状态")
    try:
        controller = F0_Controller()
        snapshot = FunnelClusterSnapshot(
            active_funnels=20,
            idle_funnels=3,
            total_items=2000,
            funnel_ids=[],
            timestamp=time.time()
        )
        controller.receive_cluster_snapshot(snapshot)
        status = controller.generate_status_report()
        assert status.system_mode == SystemMode.NORMAL, "系统应为正常模式"
        assert status.active_funnels == 20, "活跃漏斗数应为20"
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # --- TC01-05: 收到格式错误的指令包 ---
    print("\n[TC01-05] 收到格式错误的指令包")
    try:
        controller = F0_Controller()
        event = GlobalEvent(
            event_type="user_command",
            source="ECC",
            data={"command": "set_importance_weights", "alpha": 1.5, "beta": 0.5}
        )
        instruction = controller._handle_user_command(event)
        assert instruction is None, "非法权重应返回 None (拒绝执行)"
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # --- TC01-06: 自身故障进入降级模式 ---
    print("\n[TC01-06] 自身故障触发降级模式")
    try:
        controller = F0_Controller()
        event = GlobalEvent(
            event_type="system_error",
            source="01",
            data={"module_id": "01", "error_type": "internal_failure"},
            priority=2
        )
        instruction = controller._handle_system_error(event)
        assert instruction is not None, "应下发降级指令"
        assert instruction.rule_type == "degrade", "应为降级指令"
        assert instruction.params["freeze_funnel_creation"] == True, "应冻结漏斗创建"
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # --- 测试结果汇总 ---
    print("\n" + "=" * 60)
    print(f"测试结果: {passed} PASS, {failed} FAIL")
    print("=" * 60)