#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
模块编号: 36
模块名称: Global_Rule_Unify（全漏斗规则统一约束）
所属分区: 六、宏观自收敛专属单元
核心职责: 确保所有子漏斗遵守同一套晋升、遗忘、收敛规则，在收敛阶段强制统一各漏斗的本地规则参数，消除规则碎片化

依赖模块: 01（全局规则定义），02（漏斗列表查询），35（收敛执行指令）
被依赖模块: 02（规则同步确认），37（统一规则参考），55（规则变更日志）
"""

from typing import Dict, List, Optional, Any, Tuple
from dataclasses import dataclass, field
from enum import Enum
import time


# ==================== 枚举定义 ====================

class DeviationSeverity(Enum):
    """规则偏差严重程度"""
    NONE = "none"               # 无偏差
    MINOR = "minor"             # 轻微偏差 (≤10%)
    MODERATE = "moderate"       # 中等偏差 (10%-50%)
    SEVERE = "severe"           # 严重偏差 (>50%)


# ==================== 数据结构 ====================

@dataclass
class UnifiedRules:
    """
    全局统一规则参数
    
    这些规则应用于所有子漏斗，确保行为一致性
    """
    # 晋升重要度阈值
    promotion_l1_to_l2: float = 0.15
    promotion_l2_to_l3: float = 0.30
    promotion_l3_to_l4: float = 0.55
    promotion_l4_to_l5: float = 0.85
    
    # 遗忘阈值
    forget_l1: float = 0.05
    forget_l2: float = 0.10
    forget_l3: float = 0.20
    forget_l4: float = 0.35
    
    # 时间衰减系数
    time_decay_coefficient: float = 0.01
    
    # 最大标签数
    max_tags: int = 5
    
    # 条目最大存储时长 L1 (秒)
    l1_max_retention: float = 300.0
    
    def to_dict(self) -> Dict[str, float]:
        """转换为字典格式"""
        return {
            "promotion_l1_to_l2": self.promotion_l1_to_l2,
            "promotion_l2_to_l3": self.promotion_l2_to_l3,
            "promotion_l3_to_l4": self.promotion_l3_to_l4,
            "promotion_l4_to_l5": self.promotion_l4_to_l5,
            "forget_l1": self.forget_l1,
            "forget_l2": self.forget_l2,
            "forget_l3": self.forget_l3,
            "forget_l4": self.forget_l4,
            "time_decay_coefficient": self.time_decay_coefficient,
            "max_tags": self.max_tags,
            "l1_max_retention": self.l1_max_retention,
        }


@dataclass
class ConvergenceExecutionInstruction:
    """收敛执行指令 (来自模块35)"""
    level: int = 0                      # 0-3
    target_reduction_count: int = 0
    strategy: str = ""
    max_execution_time: int = 300
    current_funnel_count: int = 0
    target_funnel_count: int = 0


@dataclass
class FunnelRuleSnapshot:
    """漏斗本地规则快照"""
    funnel_id: str
    local_rules: Dict[str, float]       # 本地规则参数
    capture_time: float = field(default_factory=time.time)


@dataclass
class RuleDeviation:
    """规则偏差记录"""
    funnel_id: str
    param_name: str
    local_value: float
    global_value: float
    deviation_pct: float                # 偏差百分比
    severity: DeviationSeverity


@dataclass
class RuleSyncInstruction:
    """规则同步指令 (发送给02号模块)"""
    funnel_id: str
    unified_rules: Dict[str, float]
    sync_reason: str = "convergence"


@dataclass
class RuleSyncReceipt:
    """规则同步回执 (来自02号模块)"""
    funnel_id: str
    success: bool
    error_message: str = ""


@dataclass
class RuleUnifyReport:
    """规则统一完成报告 (发送给35号模块)"""
    total_funnels: int
    synced_count: int
    failed_count: int
    deviations_found: int
    severe_deviations: int
    retry_queue_size: int
    timestamp: float = field(default_factory=time.time)


@dataclass
class RuleChangeLogEntry:
    """规则变更日志 (推送给55号模块)"""
    funnel_id: str
    param_name: str
    old_value: float
    new_value: float
    sync_time: float = field(default_factory=time.time)
    success: bool = True


# ==================== 主类定义 ====================

class Global_Rule_Unify:
    """
    全漏斗规则统一约束单元
    
    负责:
    1. 维护全局统一规则参数
    2. 接收35号的收敛执行指令(仅级别≥2时触发规则统一)
    3. 采集各漏斗的本地规则快照
    4. 比对各漏斗与全局规则的偏差
    5. 下发规则同步指令
    6. 重试失败的漏斗规则同步
    7. 生成规则统一完成报告
    """
    
    # 偏差严重程度判定阈值
    SEVERE_DEVIATION_THRESHOLD = 0.50    # >50% 为严重
    MODERATE_DEVIATION_THRESHOLD = 0.10  # >10% 为中等
    
    # 最大重试次数
    MAX_RETRIES = 3
    
    def __init__(self):
        self.module_id = "36"
        self.module_name = "Global_Rule_Unify"
        
        # 全局统一规则 (硬编码默认值, 01号模块可覆盖)
        self.unified_rules = UnifiedRules()
        
        # 规则同步失败重试队列: funnel_id -> (重试次数, 规则参数)
        self._retry_queue: Dict[str, Tuple[int, Dict[str, float]]] = {}
        
        # 收敛状态
        self._is_converging = False
        self._current_convergence_level = 0
        
        # 统计
        self._total_sync_operations = 0
        self._successful_syncs = 0
        self._failed_syncs = 0
        self._total_deviations_found = 0
        
        print(f"[{self.module_id}] 全漏斗规则统一约束单元初始化完成")
    
    # ========== 全局规则管理 ==========
    
    def update_unified_rules(self, new_rules: Dict[str, float]) -> None:
        """
        更新全局统一规则参数 (来源: 模块01)
        
        Args:
            new_rules: 新的规则参数映射
        """
        rule_mapping = {
            "promotion_l1_to_l2": "promotion_l1_to_l2",
            "promotion_l2_to_l3": "promotion_l2_to_l3",
            "promotion_l3_to_l4": "promotion_l3_to_l4",
            "promotion_l4_to_l5": "promotion_l4_to_l5",
            "forget_l1": "forget_l1",
            "forget_l2": "forget_l2",
            "forget_l3": "forget_l3",
            "forget_l4": "forget_l4",
            "time_decay_coefficient": "time_decay_coefficient",
            "max_tags": "max_tags",
            "l1_max_retention": "l1_max_retention",
        }
        
        for key, value in new_rules.items():
            if key in rule_mapping:
                setattr(self.unified_rules, rule_mapping[key], value)
        
        print(f"[{self.module_id}] 全局统一规则更新: {len(new_rules)}项参数")
    
    def get_unified_rules(self) -> Dict[str, float]:
        """获取当前统一规则 (供37号模块参考)"""
        return self.unified_rules.to_dict()
    
    # ========== 收敛触发处理 ==========
    
    def evaluate_convergence_instruction(
        self, instruction: ConvergenceExecutionInstruction
    ) -> Optional[List[RuleSyncInstruction]]:
        """
        评估收敛执行指令并决定是否启动规则统一
        
        规则:
        - 收敛级别 0 或 1 → 不强制统一，仅监控偏差
        - 收敛级别 ≥ 2 → 启动强制规则统一流程
        
        Args:
            instruction: 收敛执行指令
            
        Returns:
            规则同步指令列表, 无需操作时返回None
        """
        self._current_convergence_level = instruction.level
        
        if instruction.level < 2:
            print(f"[{self.module_id}] 收敛级别={instruction.level}, "
                  f"不强制规则统一, 仅保留监控")
            self._is_converging = False
            return None
        
        self._is_converging = True
        print(f"[{self.module_id}] 收敛级别={instruction.level}, 启动强制规则统一")
        
        return []  # 实际指令在采集快照后生成
    
    def check_convergence_active(self) -> bool:
        """检查是否处于活跃收敛状态"""
        return self._is_converging
    
    # ========== 快照采集与偏差分析 ==========
    
    def collect_snapshots(
        self, funnel_snapshots: List[FunnelRuleSnapshot]
    ) -> Dict[str, List[RuleDeviation]]:
        """
        采集各漏斗的本地规则快照并比对偏差
        
        处理流程:
        1. 逐个漏斗比对本地规则与全局规则
        2. 计算偏差百分比
        3. 判定偏差严重程度
        4. 返回各漏斗的偏差列表
        
        Args:
            funnel_snapshots: 各漏斗的规则快照列表
            
        Returns:
            funnel_id -> 偏差列表 的映射
        """
        all_deviations: Dict[str, List[RuleDeviation]] = {}
        global_rules = self.unified_rules.to_dict()
        
        for snapshot in funnel_snapshots:
            deviations = self._compare_rules(
                snapshot.funnel_id, snapshot.local_rules, global_rules
            )
            if deviations:
                all_deviations[snapshot.funnel_id] = deviations
                self._total_deviations_found += len(deviations)
        
        total_dev = sum(len(d) for d in all_deviations.values())
        print(f"[{self.module_id}] 快照采集完成: {len(funnel_snapshots)}个漏斗, "
              f"发现{total_dev}处偏差, 涉及{len(all_deviations)}个漏斗")
        
        return all_deviations
    
    def _compare_rules(
        self,
        funnel_id: str,
        local_rules: Dict[str, float],
        global_rules: Dict[str, float]
    ) -> List[RuleDeviation]:
        """
        比对单个漏斗的本地规则与全局规则
        
        Args:
            funnel_id: 漏斗ID
            local_rules: 本地规则参数
            global_rules: 全局规则参数
            
        Returns:
            偏差列表
        """
        deviations = []
        
        for param_name, global_value in global_rules.items():
            local_value = local_rules.get(param_name)
            
            if local_value is None:
                continue  # 本地无此参数, 跳过
            
            if local_value == global_value:
                continue  # 完全一致
            
            # 计算偏差百分比
            if global_value != 0:
                deviation_pct = abs(local_value - global_value) / abs(global_value)
            else:
                deviation_pct = abs(local_value - global_value)
            
            # 判定严重程度
            if deviation_pct > self.SEVERE_DEVIATION_THRESHOLD:
                severity = DeviationSeverity.SEVERE
            elif deviation_pct > self.MODERATE_DEVIATION_THRESHOLD:
                severity = DeviationSeverity.MODERATE
            else:
                severity = DeviationSeverity.MINOR
            
            deviations.append(RuleDeviation(
                funnel_id=funnel_id,
                param_name=param_name,
                local_value=local_value,
                global_value=global_value,
                deviation_pct=deviation_pct,
                severity=severity
            ))
        
        return deviations
    
    # ========== 规则同步指令生成 ==========
    
    def generate_sync_instructions(
        self, deviations: Dict[str, List[RuleDeviation]]
    ) -> List[RuleSyncInstruction]:
        """
        根据偏差列表生成规则同步指令
        
        优先处理严重偏差的漏斗
        
        Args:
            deviations: 各漏斗的偏差列表
            
        Returns:
            规则同步指令列表
        """
        instructions = []
        
        # 收集有偏差的漏斗
        funnel_ids = list(deviations.keys())
        
        # 排序: 严重偏差数多的漏斗优先
        def severity_score(fid: str) -> int:
            devs = deviations.get(fid, [])
            return sum(1 for d in devs if d.severity == DeviationSeverity.SEVERE)
        
        sorted_funnels = sorted(funnel_ids, key=severity_score, reverse=True)
        
        for funnel_id in sorted_funnels:
            funnel_devs = deviations[funnel_id]
            
            # 标记严重偏差
            severe_devs = [d for d in funnel_devs if d.severity == DeviationSeverity.SEVERE]
            if severe_devs:
                print(f"[{self.module_id}] 严重规则偏离漏斗: {funnel_id}, "
                      f"{len(severe_devs)}处严重偏差")
            
            # 生成同步指令
            instruction = RuleSyncInstruction(
                funnel_id=funnel_id,
                unified_rules=self.unified_rules.to_dict(),
                sync_reason="convergence" if self._is_converging else "periodic_check"
            )
            instructions.append(instruction)
        
        print(f"[{self.module_id}] 生成同步指令: {len(instructions)}条")
        
        return instructions
    
    # ========== 同步回执处理 ==========
    
    def process_sync_receipts(
        self, receipts: List[RuleSyncReceipt]
    ) -> RuleUnifyReport:
        """
        处理规则同步回执
        
        处理逻辑:
        1. 统计成功和失败数量
        2. 失败的漏斗加入重试队列
        3. 生成规则统一完成报告
        
        Args:
            receipts: 同步回执列表
            
        Returns:
            规则统一完成报告
        """
        success_count = 0
        failed_count = 0
        
        for receipt in receipts:
            self._total_sync_operations += 1
            
            if receipt.success:
                self._successful_syncs += 1
                success_count += 1
                
                # 从重试队列中移除(如果在其中)
                if receipt.funnel_id in self._retry_queue:
                    del self._retry_queue[receipt.funnel_id]
            else:
                self._failed_syncs += 1
                failed_count += 1
                
                # 加入重试队列
                self._add_to_retry_queue(receipt.funnel_id)
        
        report = RuleUnifyReport(
            total_funnels=success_count + failed_count,
            synced_count=success_count,
            failed_count=failed_count,
            deviations_found=self._total_deviations_found,
            severe_deviations=0,  # 在完整系统中统计
            retry_queue_size=len(self._retry_queue)
        )
        
        print(f"[{self.module_id}] 同步回执处理: {success_count}成功, "
              f"{failed_count}失败, 重试队列{len(self._retry_queue)}条")
        
        return report
    
    def _add_to_retry_queue(self, funnel_id: str) -> None:
        """
        将同步失败的漏斗加入重试队列
        
        Args:
            funnel_id: 漏斗ID
        """
        if funnel_id in self._retry_queue:
            retries, rules = self._retry_queue[funnel_id]
            if retries >= self.MAX_RETRIES:
                print(f"[{self.module_id}] 漏斗 {funnel_id} 已达到最大重试次数({self.MAX_RETRIES}), "
                      f"标记为'规则失控'")
                return
            self._retry_queue[funnel_id] = (retries + 1, rules)
        else:
            self._retry_queue[funnel_id] = (1, self.unified_rules.to_dict())
    
    def get_retry_instructions(self) -> List[RuleSyncInstruction]:
        """
        获取重试队列中的同步指令
        
        Returns:
            需要重试的同步指令列表
        """
        instructions = []
        for funnel_id, (retries, rules) in self._retry_queue.items():
            if retries <= self.MAX_RETRIES:
                instructions.append(RuleSyncInstruction(
                    funnel_id=funnel_id,
                    unified_rules=rules,
                    sync_reason=f"retry_{retries}"
                ))
        
        if instructions:
            print(f"[{self.module_id}] 重试队列: {len(instructions)}条待重试")
        
        return instructions
    
    # ========== 异常处理 ==========
    
    def handle_rule_rollback(self, funnel_id: str, safe_rules: Dict[str, float]) -> None:
        """
        规则同步后漏斗行为异常时回滚规则
        
        Args:
            funnel_id: 漏斗ID
            safe_rules: 回滚目标规则(同步前的版本)
        """
        print(f"[{self.module_id}] 规则回滚: {funnel_id}, "
              f"恢复至同步前版本")
        
        # 生产环境通过总线下发回滚指令给02号模块
        # 此处仅记录日志
    
    # ========== 日志生成 ==========
    
    def generate_change_log(
        self, funnel_id: str, param_name: str, 
        old_value: float, new_value: float, success: bool = True
    ) -> RuleChangeLogEntry:
        """
        生成规则变更日志 (推送给55号模块)
        
        Args:
            funnel_id: 漏斗ID
            param_name: 参数名
            old_value: 旧值
            new_value: 新值
            success: 是否成功
            
        Returns:
            日志条目
        """
        return RuleChangeLogEntry(
            funnel_id=funnel_id,
            param_name=param_name,
            old_value=old_value,
            new_value=new_value,
            success=success
        )
    
    # ========== 收敛结束处理 ==========
    
    def convergence_ended(self) -> None:
        """收敛流程结束时的清理"""
        self._is_converging = False
        self._current_convergence_level = 0
        # 不清空重试队列，下次收敛继续重试
        print(f"[{self.module_id}] 收敛流程结束, 保留重试队列({len(self._retry_queue)}条)")
    
    # ========== 状态查询 ==========
    
    def get_statistics(self) -> Dict[str, Any]:
        """获取统计信息"""
        return {
            "total_sync_operations": self._total_sync_operations,
            "successful_syncs": self._successful_syncs,
            "failed_syncs": self._failed_syncs,
            "total_deviations_found": self._total_deviations_found,
            "retry_queue_size": len(self._retry_queue),
            "is_converging": self._is_converging,
            "current_convergence_level": self._current_convergence_level,
            "unified_rules": self.unified_rules.to_dict()
        }


# ==================== 单元测试 ====================

if __name__ == "__main__":
    print("=" * 60)
    print("模块 36 - Global_Rule_Unify 单元测试")
    print("=" * 60)
    
    passed = 0
    failed = 0
    
    # TC36-01: 收敛级别≥2启动强制规则统一
    print("\n[TC36-01] 收敛级别=2, 启动强制规则统一")
    try:
        unit = Global_Rule_Unify()
        instruction = ConvergenceExecutionInstruction(level=2, target_reduction_count=10)
        result = unit.evaluate_convergence_instruction(instruction)
        assert result is not None or isinstance(result, list), "应返回指令列表(可为空)"
        assert unit._is_converging, "应标记为收敛中"
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC36-02: 收敛级别1不强制统一
    print("\n[TC36-02] 收敛级别=1, 不强制规则统一")
    try:
        unit = Global_Rule_Unify()
        instruction = ConvergenceExecutionInstruction(level=1)
        result = unit.evaluate_convergence_instruction(instruction)
        assert result is None, "级别1不应生成指令"
        assert not unit._is_converging, "不应标记为收敛中"
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC36-03: 快照采集发现偏差
    print("\n[TC36-03] 3个漏斗存在规则偏差")
    try:
        unit = Global_Rule_Unify()
        snapshots = [
            FunnelRuleSnapshot(
                funnel_id="funnel_1",
                local_rules={"promotion_l1_to_l2": 0.25, "forget_l1": 0.08}
            ),
            FunnelRuleSnapshot(
                funnel_id="funnel_2",
                local_rules={"promotion_l1_to_l2": 0.15}  # 与全局一致
            ),
            FunnelRuleSnapshot(
                funnel_id="funnel_3",
                local_rules={"promotion_l1_to_l2": 0.50, "forget_l1": 0.01}  # 严重偏差
            ),
        ]
        deviations = unit.collect_snapshots(snapshots)
        assert len(deviations) >= 1, "应发现偏差"
        assert "funnel_1" in deviations, "funnel_1应有偏差"
        assert "funnel_2" not in deviations, "funnel_2无偏差"
        print(f"   偏差漏斗: {list(deviations.keys())}")
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC36-04: 生成同步指令(严重偏差优先)
    print("\n[TC36-04] 生成同步指令, 严重偏差漏斗优先")
    try:
        unit = Global_Rule_Unify()
        snapshots = [
            FunnelRuleSnapshot(funnel_id="f_normal", local_rules={"promotion_l1_to_l2": 0.16}),
            FunnelRuleSnapshot(funnel_id="f_severe", local_rules={"promotion_l1_to_l2": 0.90}),
        ]
        deviations = unit.collect_snapshots(snapshots)
        instructions = unit.generate_sync_instructions(deviations)
        assert len(instructions) >= 1, "应生成同步指令"
        # 严重偏差漏斗应在前面
        if len(instructions) >= 2:
            assert instructions[0].funnel_id == "f_severe", "严重偏差应优先"
        print(f"   指令顺序: {[i.funnel_id for i in instructions]}")
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC36-05: 同步回执处理
    print("\n[TC36-05] 处理同步回执, 失败加入重试队列")
    try:
        unit = Global_Rule_Unify()
        receipts = [
            RuleSyncReceipt(funnel_id="f1", success=True),
            RuleSyncReceipt(funnel_id="f2", success=False, error_message="超时"),
            RuleSyncReceipt(funnel_id="f3", success=True),
        ]
        report = unit.process_sync_receipts(receipts)
        assert report.synced_count == 2, f"应有2条成功, 实际={report.synced_count}"
        assert report.failed_count == 1, f"应有1条失败, 实际={report.failed_count}"
        assert report.retry_queue_size == 1, f"重试队列应为1, 实际={report.retry_queue_size}"
        assert "f2" in unit._retry_queue, "f2应在重试队列"
        print(f"   成功{report.synced_count}, 失败{report.failed_count}")
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC36-06: 重试队列生成指令
    print("\n[TC36-06] 重试队列生成重试指令")
    try:
        unit = Global_Rule_Unify()
        # 先制造一个失败的同步
        receipts = [RuleSyncReceipt(funnel_id="f_retry", success=False)]
        unit.process_sync_receipts(receipts)
        
        retry_instructions = unit.get_retry_instructions()
        assert len(retry_instructions) == 1, "应有1条重试指令"
        assert retry_instructions[0].funnel_id == "f_retry", "重试指令漏斗ID应一致"
        assert "retry_1" in retry_instructions[0].sync_reason, "原因应为retry_1"
        print(f"   重试指令: {retry_instructions[0].funnel_id}, 原因={retry_instructions[0].sync_reason}")
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC36-07: 超过最大重试次数标记失控
    print("\n[TC36-07] 重试3次仍失败, 标记为规则失控")
    try:
        unit = Global_Rule_Unify()
        # 模拟3次重试失败
        for _ in range(3):
            receipts = [RuleSyncReceipt(funnel_id="f_out_of_control", success=False)]
            unit.process_sync_receipts(receipts)
        
        # 第4次加入重试队列时应被拒绝
        unit._add_to_retry_queue("f_out_of_control")
        retries, _ = unit._retry_queue.get("f_out_of_control", (0, {}))
        assert retries >= 3, f"重试次数应≥3, 实际={retries}"
        print(f"   重试次数: {retries}")
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC36-08: 收敛结束后清理
    print("\n[TC36-08] 收敛结束, 保留重试队列")
    try:
        unit = Global_Rule_Unify()
        # 先激活收敛
        instruction = ConvergenceExecutionInstruction(level=2)
        unit.evaluate_convergence_instruction(instruction)
        # 加入一些失败记录
        receipts = [RuleSyncReceipt(funnel_id="f_pending", success=False)]
        unit.process_sync_receipts(receipts)
        
        unit.convergence_ended()
        assert not unit._is_converging, "应退出收敛状态"
        assert len(unit._retry_queue) >= 1, "应保留重试队列"
        print(f"   收敛结束, 保留重试队列{len(unit._retry_queue)}条")
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC36-09: 统一规则更新
    print("\n[TC36-09] 更新全局统一规则参数")
    try:
        unit = Global_Rule_Unify()
        unit.update_unified_rules({
            "promotion_l1_to_l2": 0.20,
            "forget_l1": 0.08
        })
        assert unit.unified_rules.promotion_l1_to_l2 == 0.20, "应更新L1→L2阈值"
        assert unit.unified_rules.forget_l1 == 0.08, "应更新L1遗忘阈值"
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC36-10: 统计信息
    print("\n[TC36-10] 统计信息检查")
    try:
        unit = Global_Rule_Unify()
        stats = unit.get_statistics()
        assert "total_sync_operations" in stats
        assert "unified_rules" in stats, "应包含统一规则参数"
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    print(f"\n测试结果: {passed} PASS, {failed} FAIL")