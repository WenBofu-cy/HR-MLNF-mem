#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
模块编号: 35
模块名称: Convergence_Trigger_Detect（收敛触发检测）
所属分区: 六、宏观自收敛专属单元
核心职责: 实时监测子漏斗数量变化，在达到预设阈值时分级触发宏观自收敛流程，驱动系统从“多分支分散”向“整体行为一致”演化

依赖模块: 32（收敛触发信号），02（漏斗数量查询）
被依赖模块: 36（收敛执行指令），01（收敛状态上报），34（合并进度跟踪），37（偏好沉淀触发）
"""

from typing import Dict, List, Optional, Any
from dataclasses import dataclass, field
from enum import Enum
import time


# ==================== 枚举定义 ====================

class ConvergenceStage(Enum):
    """收敛阶段"""
    NORMAL = "normal"               # 正常 (N_current < 80% Nmax)
    WARNING = "warning"             # 预警 (80% ≤ N_current < 95%)
    CONVERGING = "converging"       # 收敛 (95% ≤ N_current < 100%)
    FORCED = "forced"               # 强制 (N_current = Nmax)


class TriggerLevel(Enum):
    """触发级别"""
    LEVEL_0 = 0     # 无需操作
    LEVEL_1 = 1     # 预警
    LEVEL_2 = 2     # 收敛
    LEVEL_3 = 3     # 强制收敛


# ==================== 数据结构 ====================

@dataclass
class ConvergenceTriggerSignal:
    """收敛触发信号 (来自模块32)"""
    current_count: int
    nmax: int
    level: str                     # WARNING / URGENT / CRITICAL
    usage_ratio: float = 0.0
    timestamp: float = field(default_factory=time.time)


@dataclass
class ConvergenceConfig:
    """收敛阶段配置 (来自模块01)"""
    warning_threshold: float = 0.80
    converging_threshold: float = 0.95
    forced_threshold: float = 1.00
    # 目标削减比例
    warning_reduction_target: float = 0.0      # 预警阶段不强制削减
    converging_reduction_target: float = 0.10  # 削减10%
    forced_reduction_target: float = 0.20      # 削减20%
    # 最大执行时长(秒)
    max_execution_time: int = 300
    # 收敛完成条件: 漏斗数降至 Nmax 的此比例以下
    convergence_complete_ratio: float = 0.80


@dataclass
class ConvergenceExecutionInstruction:
    """收敛执行指令 (发送给36号模块)"""
    level: TriggerLevel
    target_reduction_count: int
    strategy: str                   # merge_priority / recycle_priority / hybrid
    max_execution_time: int
    current_funnel_count: int
    target_funnel_count: int
    timestamp: float = field(default_factory=time.time)


@dataclass
class MergeProgressReceipt:
    """合并进度回执 (来自模块34)"""
    merge_completed: bool
    funnel_count_after_merge: int
    merged_funnel_id: str = ""


@dataclass
class ConvergenceStatusReport:
    """收敛状态上报 (发送给01号)"""
    current_stage: str
    funnel_count: int
    nmax: int
    usage_ratio: float
    trigger_level: int
    target_reduction: int
    actual_reduction: int
    is_complete: bool
    timestamp: float = field(default_factory=time.time)


@dataclass
class ConvergenceLogEntry:
    """收敛日志 (推送给55号)"""
    trigger_time: float
    trigger_level: int
    current_funnel_count: int
    target_funnel_count: int
    action: str
    timestamp: float = field(default_factory=time.time)


# ==================== 主类定义 ====================

class Convergence_Trigger_Detect:
    """
    收敛触发检测单元
    
    负责:
    1. 接收32号模块的收敛触发信号
    2. 根据触发级别确定响应策略
    3. 下发收敛执行指令给36号模块
    4. 持续跟踪收敛进度
    5. 判定收敛完成条件
    6. 触发偏好沉淀(37号模块)
    """
    
    def __init__(self):
        self.module_id = "35"
        self.module_name = "Convergence_Trigger_Detect"
        
        # 收敛配置
        self.config = ConvergenceConfig()
        
        # 当前收敛状态
        self._current_stage: ConvergenceStage = ConvergenceStage.NORMAL
        self._active_convergence: bool = False
        self._original_count: int = 0           # 收敛开始时的漏斗数
        self._target_count: int = 0             # 目标漏斗数
        self._total_reduced: int = 0            # 已削减总数
        
        # 收敛日志
        self._convergence_log: list = []
        
        # 统计
        self._total_triggers = 0
        self._convergences_completed = 0
        
        print(f"[{self.module_id}] 收敛触发检测单元初始化完成")
    
    # ========== 配置管理 ==========
    
    def update_config(self, config_updates: Dict[str, Any]) -> None:
        """
        更新收敛阶段配置 (来源: 模块01)
        
        Args:
            config_updates: 需要更新的配置项
        """
        if "warning_threshold" in config_updates:
            self.config.warning_threshold = config_updates["warning_threshold"]
        if "converging_threshold" in config_updates:
            self.config.converging_threshold = config_updates["converging_threshold"]
        if "converging_reduction_target" in config_updates:
            self.config.converging_reduction_target = config_updates["converging_reduction_target"]
        if "forced_reduction_target" in config_updates:
            self.config.forced_reduction_target = config_updates["forced_reduction_target"]
        if "max_execution_time" in config_updates:
            self.config.max_execution_time = config_updates["max_execution_time"]
        
        print(f"[{self.module_id}] 收敛配置更新")
    
    # ========== 收敛触发处理 ==========
    
    def evaluate_trigger(
        self, signal: ConvergenceTriggerSignal
    ) -> Optional[ConvergenceExecutionInstruction]:
        """
        评估收敛触发信号并生成执行指令
        
        处理逻辑:
        1. 将信号级别映射为收敛阶段
        2. 确定目标削减数和执行策略
        3. 生成收敛执行指令(推送给36号)
        4. 阶段级及以上触发偏好沉淀(推送给37号)
        
        Args:
            signal: 收敛触发信号
            
        Returns:
            收敛执行指令, 无需操作时返回None
        """
        self._total_triggers += 1
        
        # 映射为收敛阶段
        stage = self._map_signal_to_stage(signal)
        
        # 记录收敛阶段变更
        if stage != self._current_stage:
            print(f"[{self.module_id}] 收敛阶段变更: "
                  f"{self._current_stage.value} → {stage.value}")
            self._current_stage = stage
        
        # 正常阶段无需操作
        if stage == ConvergenceStage.NORMAL:
            self._active_convergence = False
            return None
        
        # 预警阶段: 加速闲置回收但不强制收敛
        if stage == ConvergenceStage.WARNING:
            print(f"[{self.module_id}] 预警阶段: {signal.current_count}/{signal.nmax} "
                  f"({signal.usage_ratio:.0%}), 建议加速回收")
            return None
        
        # 收敛或强制阶段: 下发收敛执行指令
        self._active_convergence = True
        self._original_count = signal.current_count
        
        # 计算目标削减数
        if stage == ConvergenceStage.CONVERGING:
            reduction_target = self.config.converging_reduction_target
            strategy = "merge_priority"
            trigger_level = TriggerLevel.LEVEL_2
        else:  # FORCED
            reduction_target = self.config.forced_reduction_target
            strategy = "hybrid"
            trigger_level = TriggerLevel.LEVEL_3
        
        target_reduction = max(1, int(signal.current_count * reduction_target))
        target_count = signal.current_count - target_reduction
        
        self._target_count = target_count
        self._total_reduced = 0
        
        # 生成执行指令
        instruction = ConvergenceExecutionInstruction(
            level=trigger_level,
            target_reduction_count=target_reduction,
            strategy=strategy,
            max_execution_time=self.config.max_execution_time,
            current_funnel_count=signal.current_count,
            target_funnel_count=target_count
        )
        
        print(f"[{self.module_id}] 下发收敛指令: 级别={trigger_level.value}, "
              f"当前{signal.current_count} → 目标{target_count}, "
              f"削减{target_reduction}({reduction_target:.0%})")
        
        # 记录日志
        self._log_convergence_event(signal.current_count, target_count, trigger_level.value)
        
        return instruction
    
    # ========== 进度跟踪 ==========
    
    def track_progress(self, receipt: MergeProgressReceipt) -> bool:
        """
        跟踪合并进度回执
        
        Args:
            receipt: 合并进度回执
            
        Returns:
            是否达成收敛目标
        """
        if not self._active_convergence:
            return True
        
        current_count = receipt.funnel_count_after_merge
        self._total_reduced = self._original_count - current_count
        
        # 判定是否达成目标
        if current_count <= self._target_count:
            self._active_convergence = False
            self._convergences_completed += 1
            print(f"[{self.module_id}] 收敛目标达成: {current_count}/{self._original_count} "
                  f"(削减{self._total_reduced}, 目标{self._original_count - self._target_count})")
            return True
        
        print(f"[{self.module_id}] 收敛进行中: {current_count}/{self._original_count} "
              f"(已削减{self._total_reduced}, 还需{current_count - self._target_count})")
        
        return False
    
    def check_convergence_complete(self, current_count: int) -> bool:
        """
        检查是否达到收敛完成条件
        
        条件: 当前漏斗数 < Nmax × 80%
        
        Args:
            current_count: 当前漏斗数
            
        Returns:
            是否完成收敛
        """
        # 从最近一次信号中获取 nmax (暂用 target_count 推算)
        # 实际上 nmax 应该从配置中获取
        if not self._active_convergence:
            return True
        
        return current_count <= self._target_count
    
    # ========== Nmax 动态调整处理 ==========
    
    def handle_nmax_change(
        self, old_nmax: int, new_nmax: int, current_count: int
    ) -> Optional[ConvergenceExecutionInstruction]:
        """
        处理 Nmax 动态变更
        
        - Nmax 调高: 重新评估收敛阶段, 可能终止收敛
        - Nmax 调低: 重新计算目标削减数
        
        Args:
            old_nmax: 旧的 Nmax
            new_nmax: 新的 Nmax
            current_count: 当前漏斗数
            
        Returns:
            如需更新收敛指令则返回新的指令
        """
        # Nmax 调高 → 重新评估
        if new_nmax > old_nmax:
            new_ratio = current_count / new_nmax if new_nmax > 0 else 0.0
            if new_ratio < self.config.warning_threshold:
                print(f"[{self.module_id}] Nmax调高({old_nmax}→{new_nmax}), "
                      f"当前比例{new_ratio:.0%}降至正常范围, 终止收敛")
                self._active_convergence = False
                self._current_stage = ConvergenceStage.NORMAL
        
        # Nmax 调低 → 需要更强收敛
        if new_nmax < old_nmax and current_count > new_nmax:
            print(f"[{self.module_id}] Nmax调低({old_nmax}→{new_nmax}), "
                  f"当前{current_count}超过新上限{new_nmax}, 触发强制收敛")
            signal = ConvergenceTriggerSignal(
                current_count=current_count,
                nmax=new_nmax,
                level="CRITICAL",
                usage_ratio=current_count / new_nmax if new_nmax > 0 else 1.0
            )
            return self.evaluate_trigger(signal)
        
        return None
    
    # ========== 偏好沉淀触发 ==========
    
    def should_trigger_preference_precipitation(self) -> bool:
        """
        判定是否应该触发偏好沉淀 (推送给37号模块)
        
        触发条件: 收敛阶段 ≥ 2 (CONVERGING 或 FORCED)
        
        Returns:
            是否应触发
        """
        return self._current_stage in (
            ConvergenceStage.CONVERGING,
            ConvergenceStage.FORCED
        )
    
    # ========== 状态报告 ==========
    
    def generate_status_report(self, current_count: int, nmax: int) -> ConvergenceStatusReport:
        """
        生成收敛状态报告 (推送给01号模块)
        
        Args:
            current_count: 当前漏斗数
            nmax: 上限值
            
        Returns:
            收敛状态报告
        """
        usage_ratio = current_count / nmax if nmax > 0 else 0.0
        
        trigger_level = 0
        if usage_ratio >= self.config.forced_threshold:
            trigger_level = 3
        elif usage_ratio >= self.config.converging_threshold:
            trigger_level = 2
        elif usage_ratio >= self.config.warning_threshold:
            trigger_level = 1
        
        return ConvergenceStatusReport(
            current_stage=self._current_stage.value,
            funnel_count=current_count,
            nmax=nmax,
            usage_ratio=usage_ratio,
            trigger_level=trigger_level,
            target_reduction=self._original_count - self._target_count if self._active_convergence else 0,
            actual_reduction=self._total_reduced,
            is_complete=not self._active_convergence
        )
    
    # ========== 映射辅助 ==========
    
    def _map_signal_to_stage(self, signal: ConvergenceTriggerSignal) -> ConvergenceStage:
        """
        将收敛触发信号映射为收敛阶段
        
        Args:
            signal: 收敛触发信号
            
        Returns:
            收敛阶段
        """
        level_map = {
            "WARNING": ConvergenceStage.WARNING,
            "URGENT": ConvergenceStage.CONVERGING,
            "CRITICAL": ConvergenceStage.FORCED,
        }
        
        # 先尝试通过级别字符串映射
        stage = level_map.get(signal.level)
        if stage:
            return stage
        
        # 再通过使用率判定
        if signal.usage_ratio >= self.config.forced_threshold:
            return ConvergenceStage.FORCED
        elif signal.usage_ratio >= self.config.converging_threshold:
            return ConvergenceStage.CONVERGING
        elif signal.usage_ratio >= self.config.warning_threshold:
            return ConvergenceStage.WARNING
        else:
            return ConvergenceStage.NORMAL
    
    def _log_convergence_event(
        self, current_count: int, target_count: int, trigger_level: int
    ) -> None:
        """记录收敛事件日志"""
        entry = ConvergenceLogEntry(
            trigger_time=time.time(),
            trigger_level=trigger_level,
            current_funnel_count=current_count,
            target_funnel_count=target_count,
            action="convergence_triggered"
        )
        self._convergence_log.append(entry)
    
    # ========== 状态查询 ==========
    
    def is_active(self) -> bool:
        """检查是否有活跃的收敛流程"""
        return self._active_convergence
    
    def get_current_stage(self) -> ConvergenceStage:
        """获取当前收敛阶段"""
        return self._current_stage
    
    def get_statistics(self) -> Dict[str, Any]:
        """获取统计信息"""
        return {
            "total_triggers": self._total_triggers,
            "convergences_completed": self._convergences_completed,
            "current_stage": self._current_stage.value,
            "active_convergence": self._active_convergence,
            "log_size": len(self._convergence_log),
            "config_warning_threshold": self.config.warning_threshold,
            "config_converging_threshold": self.config.converging_threshold
        }


# ==================== 单元测试 ====================

if __name__ == "__main__":
    print("=" * 60)
    print("模块 35 - Convergence_Trigger_Detect 单元测试")
    print("=" * 60)
    
    passed = 0
    failed = 0
    
    # TC35-01: 预警级不触发强制收敛
    print("\n[TC35-01] N_current=85, Nmax=100 → 预警级, 无强制指令")
    try:
        unit = Convergence_Trigger_Detect()
        signal = ConvergenceTriggerSignal(
            current_count=85,
            nmax=100,
            level="WARNING",
            usage_ratio=0.85
        )
        instruction = unit.evaluate_trigger(signal)
        assert instruction is None, "预警级不应生成收敛指令"
        assert unit._current_stage == ConvergenceStage.WARNING, f"阶段应为WARNING, 实际={unit._current_stage.value}"
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC35-02: 收敛级生成指令
    print("\n[TC35-02] N_current=96, Nmax=100 → 收敛级, 目标削减10%")
    try:
        unit = Convergence_Trigger_Detect()
        signal = ConvergenceTriggerSignal(
            current_count=96,
            nmax=100,
            level="URGENT",
            usage_ratio=0.96
        )
        instruction = unit.evaluate_trigger(signal)
        assert instruction is not None, "收敛级应生成指令"
        assert instruction.level == TriggerLevel.LEVEL_2, "应为级别2"
        assert instruction.target_reduction_count == 10, f"目标削减应为10, 实际={instruction.target_reduction_count}"
        assert instruction.target_funnel_count == 86, f"目标漏斗数应为86, 实际={instruction.target_funnel_count}"
        assert unit._active_convergence, "应激活收敛流程"
        print(f"   削减{instruction.target_reduction_count}, 目标{instruction.target_funnel_count}")
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC35-03: 强制收敛级
    print("\n[TC35-03] N_current=100, Nmax=100 → 强制级, 目标削减20%")
    try:
        unit = Convergence_Trigger_Detect()
        signal = ConvergenceTriggerSignal(
            current_count=100,
            nmax=100,
            level="CRITICAL",
            usage_ratio=1.00
        )
        instruction = unit.evaluate_trigger(signal)
        assert instruction is not None, "强制级应生成指令"
        assert instruction.level == TriggerLevel.LEVEL_3, "应为级别3"
        assert instruction.target_reduction_count == 20, f"目标削减应为20, 实际={instruction.target_reduction_count}"
        assert instruction.strategy == "hybrid", "策略应为hybrid"
        print(f"   削减{instruction.target_reduction_count}, 策略{instruction.strategy}")
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC35-04: 合并进度跟踪 - 达成目标
    print("\n[TC35-04] 合并后漏斗数=78 < 目标86 → 收敛完成")
    try:
        unit = Convergence_Trigger_Detect()
        # 先触发收敛
        signal = ConvergenceTriggerSignal(
            current_count=96, nmax=100, level="URGENT", usage_ratio=0.96
        )
        unit.evaluate_trigger(signal)
        
        # 跟踪进度
        receipt = MergeProgressReceipt(
            merge_completed=True,
            funnel_count_after_merge=78,
            merged_funnel_id="merged_001"
        )
        is_complete = unit.track_progress(receipt)
        assert is_complete, "应达成收敛目标"
        assert not unit._active_convergence, "不应再有活跃收敛"
        assert unit._convergences_completed == 1
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC35-05: 合并进度跟踪 - 未达成
    print("\n[TC35-05] 合并后漏斗数=90 > 目标86 → 继续收敛")
    try:
        unit = Convergence_Trigger_Detect()
        signal = ConvergenceTriggerSignal(
            current_count=96, nmax=100, level="URGENT", usage_ratio=0.96
        )
        unit.evaluate_trigger(signal)
        
        receipt = MergeProgressReceipt(
            merge_completed=True,
            funnel_count_after_merge=90
        )
        is_complete = unit.track_progress(receipt)
        assert not is_complete, "不应达成目标"
        assert unit._active_convergence, "应仍有活跃收敛"
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC35-06: Nmax调高终止收敛
    print("\n[TC35-06] Nmax从100调高至200, 终止收敛")
    try:
        unit = Convergence_Trigger_Detect()
        # 先触发收敛
        signal = ConvergenceTriggerSignal(
            current_count=96, nmax=100, level="URGENT", usage_ratio=0.96
        )
        unit.evaluate_trigger(signal)
        assert unit._active_convergence, "应先激活收敛"
        
        # Nmax调高
        instruction = unit.handle_nmax_change(
            old_nmax=100, new_nmax=200, current_count=96
        )
        assert instruction is None, "调高后应无需指令"
        assert not unit._active_convergence, "应终止收敛"
        assert unit._current_stage == ConvergenceStage.NORMAL, "应回到正常阶段"
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC35-07: Nmax调低触发强制收敛
    print("\n[TC35-07] Nmax从100调低至70 < 当前96 → 强制收敛")
    try:
        unit = Convergence_Trigger_Detect()
        instruction = unit.handle_nmax_change(
            old_nmax=100, new_nmax=70, current_count=96
        )
        assert instruction is not None, "应触发强制收敛指令"
        assert instruction.level == TriggerLevel.LEVEL_3, "应为强制级"
        print(f"   新目标: {instruction.target_funnel_count}")
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC35-08: 偏好沉淀触发判定
    print("\n[TC35-08] 收敛阶段≥2时触发偏好沉淀")
    try:
        unit = Convergence_Trigger_Detect()
        
        # 正常阶段不触发
        assert not unit.should_trigger_preference_precipitation(), "正常阶段不应触发"
        
        # 触发收敛
        signal = ConvergenceTriggerSignal(
            current_count=96, nmax=100, level="URGENT", usage_ratio=0.96
        )
        unit.evaluate_trigger(signal)
        assert unit.should_trigger_preference_precipitation(), "收敛阶段应触发偏好沉淀"
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC35-09: 状态报告
    print("\n[TC35-09] 生成收敛状态报告")
    try:
        unit = Convergence_Trigger_Detect()
        report = unit.generate_status_report(current_count=85, nmax=100)
        assert report.current_stage == "normal", "初始应为正常"
        assert report.trigger_level == 1, "85/100应触发level 1"
        assert report.is_complete, "未激活收敛时应为完成"
        print(f"   阶段: {report.current_stage}, 触发级别: {report.trigger_level}")
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC35-10: 统计信息
    print("\n[TC35-10] 统计信息检查")
    try:
        unit = Convergence_Trigger_Detect()
        stats = unit.get_statistics()
        assert "total_triggers" in stats
        assert "config_warning_threshold" in stats
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    print(f"\n测试结果: {passed} PASS, {failed} FAIL")