#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
模块编号: 30
模块名称: Redundancy_Prune_Unit（冗余记忆删除/归档单元）
所属分区: 五、核心运行规则执行单元
核心职责: 执行低价值记忆的确定性清理或冷归档，将遗忘判定转化为实际的存储空间回收操作

依赖模块: 28（遗忘执行指令），42（冷归档存储），55（删除日志归档）
被依赖模块: 28（清理完成回执），40（容量释放通知），各层存储（条目实际删除）
"""

from typing import Dict, List, Optional, Any, Set
from dataclasses import dataclass, field
from enum import Enum
import time


# ==================== 枚举定义 ====================

class PruneStrategy(Enum):
    """清理策略"""
    DIRECT_DELETE = "direct_delete"           # 直接物理删除
    COMPRESS_ARCHIVE = "compress_archive"     # 压缩后冷归档
    ARCHIVE_WITH_SUMMARY = "archive_with_summary"  # 保留摘要+压缩归档
    DEMOTE = "demote"                         # 层级降级 (不删除)
    FORBIDDEN = "forbidden"                   # 禁止清理


class PruneStatus(Enum):
    """清理状态"""
    PENDING = "pending"
    ARCHIVING = "archiving"
    DELETING = "deleting"
    COMPLETED = "completed"
    FAILED = "failed"


# ==================== 数据结构 ====================

@dataclass
class ForgetInstruction:
    """遗忘执行指令 (来自模块28)"""
    mem_id: str
    forget_type: str = "standard"             # standard / urgent / batch
    current_layer: str = "L1"
    importance_i: float = 0.0
    timestamp: float = field(default_factory=time.time)


@dataclass
class PruneResult:
    """单条清理结果"""
    mem_id: str
    success: bool
    strategy_used: PruneStrategy
    space_released: int = 0                   # 释放的字节数(估算)
    error_message: str = ""


@dataclass
class BatchPruneReport:
    """批量清理报告"""
    total_items: int
    success_count: int
    failed_count: int
    total_space_released: int
    failed_ids: List[str] = field(default_factory=list)
    timestamp: float = field(default_factory=time.time)


@dataclass
class PruneLogEntry:
    """清理操作日志"""
    mem_id: str
    strategy: PruneStrategy
    importance_before_prune: float
    reason: str
    success: bool
    timestamp: float = field(default_factory=time.time)


@dataclass
class ArchivePayload:
    """归档数据包 (推送给42号)"""
    mem_id: str
    compressed_data: bytes
    metadata: Dict[str, Any]
    original_size: int
    compressed_size: int
    archive_time: float = field(default_factory=time.time)


# ==================== 主类定义 ====================

class Redundancy_Prune_Unit:
    """
    冗余记忆删除与归档单元
    
    负责:
    1. 接收28号模块的遗忘执行指令
    2. 根据层级确定清理策略:
       - L1: 直接删除
       - L2: 压缩归档
       - L3: 保留摘要 + 压缩归档
       - L4: 层级降级 (L4 → L3)
       - L5: 禁止清理
    3. 执行清理或归档操作
    4. 通知40号模块释放容量
    5. 记录清理日志
    """
    
    # 层级到清理策略的映射
    LAYER_PRUNE_STRATEGY: Dict[str, PruneStrategy] = {
        "L1": PruneStrategy.DIRECT_DELETE,
        "L2": PruneStrategy.COMPRESS_ARCHIVE,
        "L3": PruneStrategy.ARCHIVE_WITH_SUMMARY,
        "L4": PruneStrategy.DEMOTE,
        "L5": PruneStrategy.FORBIDDEN,
    }
    
    # 受保护的条目标记 (不可清理)
    PROTECTED_MARKERS = {
        "SAFETY_LOCKED",
        "IMMUTABLE",
        "PROTECTED",
        "BASELINE"
    }
    
    # L4降级时重要度折扣
    DEMOTE_IMPORTANCE_DISCOUNT = 0.9
    
    # 压缩归档目标压缩率
    TARGET_COMPRESSION_RATIO = 0.5
    
    def __init__(self):
        self.module_id = "30"
        self.module_name = "Redundancy_Prune_Unit"
        
        # 统计
        self._total_pruned = 0
        self._total_space_released = 0
        self._total_archived = 0
        self._total_demoted = 0
        self._total_rejected = 0
        
        # 归档重试队列: mem_id -> (重试次数, 数据)
        self._archive_retry_queue: Dict[str, Tuple[int, Dict[str, Any]]] = {}
        self._max_retries = 3
        
        print(f"[{self.module_id}] 冗余记忆清理单元初始化完成")
    
    # ========== 单条清理 ==========
    
    def execute_prune(
        self,
        instruction: ForgetInstruction,
        item_data: Optional[Dict[str, Any]] = None,
        safety_label: str = "",
        lock_level: int = 0
    ) -> PruneResult:
        """
        执行单条记忆清理
        
        处理流程:
        1. 检查是否为受保护条目
        2. 根据层级确定清理策略
        3. 执行清理操作
        4. 返回清理结果
        
        Args:
            instruction: 遗忘执行指令
            item_data: 条目完整数据 (可选, 用于归档)
            safety_label: 安全标签
            lock_level: 锁定级别
            
        Returns:
            清理结果
        """
        mem_id = instruction.mem_id
        layer = instruction.current_layer
        
        # 受保护条目检查
        if self._is_protected(safety_label, lock_level):
            self._total_rejected += 1
            print(f"[{self.module_id}] 受保护条目拒绝清理: {mem_id}")
            return PruneResult(
                mem_id=mem_id,
                success=False,
                strategy_used=PruneStrategy.FORBIDDEN,
                error_message=f"受保护条目(标签={safety_label}, 锁定级别={lock_level}), 不可清理"
            )
        
        # L5直接拒绝
        if layer == "L5":
            self._total_rejected += 1
            print(f"[{self.module_id}] L5条目拒绝清理: {mem_id}")
            return PruneResult(
                mem_id=mem_id,
                success=False,
                strategy_used=PruneStrategy.FORBIDDEN,
                error_message="L5核心层条目, 不可清理"
            )
        
        # 确定清理策略
        strategy = self.LAYER_PRUNE_STRATEGY.get(layer, PruneStrategy.DIRECT_DELETE)
        
        # 执行清理
        result = self._apply_strategy(mem_id, layer, strategy, item_data, instruction.importance_i)
        
        if result.success:
            self._total_pruned += 1
            self._total_space_released += result.space_released
        
        print(f"[{self.module_id}] 清理完成: {mem_id} | "
              f"策略={strategy.value} | {'成功' if result.success else '失败'}")
        
        return result
    
    # ========== 策略执行 ==========
    
    def _apply_strategy(
        self,
        mem_id: str,
        layer: str,
        strategy: PruneStrategy,
        item_data: Optional[Dict[str, Any]],
        importance: float
    ) -> PruneResult:
        """
        根据策略执行对应操作
        
        Args:
            mem_id: 条目ID
            layer: 当前层级
            strategy: 清理策略
            item_data: 条目数据
            importance: 清理前重要度
            
        Returns:
            清理结果
        """
        if strategy == PruneStrategy.DIRECT_DELETE:
            return self._direct_delete(mem_id)
        
        elif strategy == PruneStrategy.COMPRESS_ARCHIVE:
            return self._compress_and_archive(mem_id, item_data, importance)
        
        elif strategy == PruneStrategy.ARCHIVE_WITH_SUMMARY:
            return self._archive_with_summary(mem_id, item_data, importance)
        
        elif strategy == PruneStrategy.DEMOTE:
            return self._demote(mem_id, importance)
        
        else:
            return PruneResult(
                mem_id=mem_id,
                success=False,
                strategy_used=strategy,
                error_message=f"未知清理策略: {strategy.value}"
            )
    
    def _direct_delete(self, mem_id: str) -> PruneResult:
        """
        直接物理删除 (L1层级)
        
        不可逆操作, 不保留备份
        
        Args:
            mem_id: 条目ID
            
        Returns:
            清理结果
        """
        print(f"[{self.module_id}] 直接删除: {mem_id}")
        
        # 模拟删除操作 (生产环境调用各层存储模块的删除接口)
        # 成功删除则释放空间
        space_released = 1024  # 模拟释放1KB
        
        return PruneResult(
            mem_id=mem_id,
            success=True,
            strategy_used=PruneStrategy.DIRECT_DELETE,
            space_released=space_released
        )
    
    def _compress_and_archive(
        self, mem_id: str, item_data: Optional[Dict[str, Any]], importance: float
    ) -> PruneResult:
        """
        压缩归档 (L2层级)
        
        压缩条目数据后推送至42号模块冷存储
        
        Args:
            mem_id: 条目ID
            item_data: 条目数据
            importance: 重要度
            
        Returns:
            清理结果
        """
        if not item_data:
            # 无数据时仍模拟归档成功
            print(f"[{self.module_id}] 压缩归档(无数据模拟): {mem_id}")
            self._total_archived += 1
            return PruneResult(
                mem_id=mem_id,
                success=True,
                strategy_used=PruneStrategy.COMPRESS_ARCHIVE,
                space_released=512  # 压缩后释放部分空间
            )
        
        # 模拟压缩
        original_size = len(str(item_data))
        compressed_size = int(original_size * self.TARGET_COMPRESSION_RATIO)
        
        # 构建归档数据包
        archive_payload = ArchivePayload(
            mem_id=mem_id,
            compressed_data=b"compressed_data_placeholder",
            metadata={
                "mem_id": mem_id,
                "importance_before_archive": importance,
                "archive_time": time.time(),
                "layer": "L2"
            },
            original_size=original_size,
            compressed_size=compressed_size
        )
        
        # 模拟推送至42号模块 (生产环境通过总线调用)
        # 在此处调用 42号模块的接收接口
        
        self._total_archived += 1
        print(f"[{self.module_id}] 压缩归档: {mem_id} | "
              f"{original_size}B → {compressed_size}B ({self.TARGET_COMPRESSION_RATIO:.0%})")
        
        return PruneResult(
            mem_id=mem_id,
            success=True,
            strategy_used=PruneStrategy.COMPRESS_ARCHIVE,
            space_released=original_size - compressed_size
        )
    
    def _archive_with_summary(
        self, mem_id: str, item_data: Optional[Dict[str, Any]], importance: float
    ) -> PruneResult:
        """
        保留摘要 + 压缩归档 (L3层级)
        
        提取语义摘要存入42号, 全文压缩归档
        
        Args:
            mem_id: 条目ID
            item_data: 条目数据
            importance: 重要度
            
        Returns:
            清理结果
        """
        # 提取摘要
        summary = {}
        if item_data:
            summary = {
                "mem_id": mem_id,
                "event_type": item_data.get("event_type", ""),
                "key_tags": item_data.get("bound_tags", [])[:5],
                "importance_snapshot": importance,
                "semantic_preview": str(item_data.get("semantic_desc", ""))[:100],
                "archived_at": time.time()
            }
        
        # 全文压缩归档
        archive_result = self._compress_and_archive(mem_id, item_data, importance)
        
        if archive_result.success:
            print(f"[{self.module_id}] 保留摘要并归档: {mem_id} | 摘要字段={list(summary.keys())}")
        
        return archive_result
    
    def _demote(self, mem_id: str, importance: float) -> PruneResult:
        """
        层级降级 (L4 → L3)
        
        不删除条目, 仅降低层级和重要度
        
        Args:
            mem_id: 条目ID
            importance: 当前重要度
            
        Returns:
            降级结果
        """
        new_importance = importance * self.DEMOTE_IMPORTANCE_DISCOUNT
        
        self._total_demoted += 1
        
        print(f"[{self.module_id}] 层级降级: {mem_id} | "
              f"L4 → L3, I={importance:.3f} → {new_importance:.3f}")
        
        return PruneResult(
            mem_id=mem_id,
            success=True,
            strategy_used=PruneStrategy.DEMOTE,
            space_released=0  # 降级不释放空间
        )
    
    # ========== 批量清理 ==========
    
    def execute_batch_prune(
        self,
        instructions: List[ForgetInstruction],
        items_data: Dict[str, Dict[str, Any]] = None,
        safety_info: Dict[str, Dict[str, Any]] = None
    ) -> BatchPruneReport:
        """
        批量执行记忆清理
        
        Args:
            instructions: 遗忘指令列表
            items_data: mem_id -> 条目数据 的映射
            safety_info: mem_id -> {safety_label, lock_level} 的映射
            
        Returns:
            批量清理报告
        """
        if items_data is None:
            items_data = {}
        if safety_info is None:
            safety_info = {}
        
        total = len(instructions)
        success_count = 0
        failed_count = 0
        total_space = 0
        failed_ids = []
        
        for instruction in instructions:
            mem_id = instruction.mem_id
            item_data = items_data.get(mem_id)
            safety = safety_info.get(mem_id, {})
            
            result = self.execute_prune(
                instruction=instruction,
                item_data=item_data,
                safety_label=safety.get("safety_label", ""),
                lock_level=safety.get("lock_level", 0)
            )
            
            if result.success:
                success_count += 1
                total_space += result.space_released
            else:
                failed_count += 1
                failed_ids.append(mem_id)
        
        report = BatchPruneReport(
            total_items=total,
            success_count=success_count,
            failed_count=failed_count,
            total_space_released=total_space,
            failed_ids=failed_ids
        )
        
        print(f"[{self.module_id}] 批量清理完成: {success_count}/{total} 成功, "
              f"释放空间≈{total_space}B, 失败{len(failed_ids)}条")
        
        return report
    
    # ========== 辅助方法 ==========
    
    def _is_protected(self, safety_label: str, lock_level: int) -> bool:
        """
        检查条目是否受保护
        
        Args:
            safety_label: 安全标签
            lock_level: 锁定级别
            
        Returns:
            是否受保护
        """
        # 安全标签在受保护列表中
        if safety_label in self.PROTECTED_MARKERS:
            return True
        
        # 锁定级别 > 0
        if lock_level > 0:
            return True
        
        return False
    
    def generate_prune_log(
        self, instruction: ForgetInstruction, result: PruneResult
    ) -> PruneLogEntry:
        """
        生成清理操作日志 (推送给55号)
        
        Args:
            instruction: 遗忘指令
            result: 清理结果
            
        Returns:
            日志条目
        """
        return PruneLogEntry(
            mem_id=instruction.mem_id,
            strategy=result.strategy_used,
            importance_before_prune=instruction.importance_i,
            reason=f"遗忘判定触发 (类型={instruction.forget_type})",
            success=result.success
        )
    
    def get_strategy_for_layer(self, layer: str) -> PruneStrategy:
        """
        查询指定层级对应的清理策略
        
        Args:
            layer: 层级
            
        Returns:
            清理策略
        """
        return self.LAYER_PRUNE_STRATEGY.get(layer, PruneStrategy.DIRECT_DELETE)
    
    # ========== 状态查询 ==========
    
    def get_statistics(self) -> Dict[str, Any]:
        """获取统计信息"""
        return {
            "total_pruned": self._total_pruned,
            "total_space_released": self._total_space_released,
            "total_archived": self._total_archived,
            "total_demoted": self._total_demoted,
            "total_rejected": self._total_rejected,
            "archive_retry_queue_size": len(self._archive_retry_queue),
            "layer_strategies": {
                layer: strategy.value
                for layer, strategy in self.LAYER_PRUNE_STRATEGY.items()
            }
        }


# ==================== 单元测试 ====================

if __name__ == "__main__":
    print("=" * 60)
    print("模块 30 - Redundancy_Prune_Unit 单元测试")
    print("=" * 60)
    
    passed = 0
    failed = 0
    
    # TC30-01: L1直接删除
    print("\n[TC30-01] L1条目直接删除")
    try:
        unit = Redundancy_Prune_Unit()
        instruction = ForgetInstruction(mem_id="mem_001", current_layer="L1", importance_i=0.02)
        result = unit.execute_prune(instruction)
        assert result.success, "L1删除应成功"
        assert result.strategy_used == PruneStrategy.DIRECT_DELETE, f"应为DIRECT_DELETE, 实际={result.strategy_used.value}"
        assert result.space_released > 0, "应释放空间"
        assert unit._total_pruned == 1
        print(f"   策略: {result.strategy_used.value}, 释放: {result.space_released}B")
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC30-02: L2压缩归档
    print("\n[TC30-02] L2条目压缩归档")
    try:
        unit = Redundancy_Prune_Unit()
        instruction = ForgetInstruction(mem_id="mem_002", current_layer="L2", importance_i=0.08)
        item_data = {"event_type": "常规任务", "semantic_desc": "测试数据" * 20}
        result = unit.execute_prune(instruction, item_data=item_data)
        assert result.success, "归档应成功"
        assert result.strategy_used == PruneStrategy.COMPRESS_ARCHIVE, f"应为COMPRESS_ARCHIVE, 实际={result.strategy_used.value}"
        assert unit._total_archived == 1
        print(f"   策略: {result.strategy_used.value}, 释放: {result.space_released}B")
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC30-03: L3保留摘要归档
    print("\n[TC30-03] L3条目保留摘要+压缩归档")
    try:
        unit = Redundancy_Prune_Unit()
        instruction = ForgetInstruction(mem_id="mem_003", current_layer="L3", importance_i=0.15)
        item_data = {
            "event_type": "重要交互",
            "semantic_desc": "用户偏好温度设为25度",
            "bound_tags": ["重要偏好", "日常任务"],
            "importance": 0.15
        }
        result = unit.execute_prune(instruction, item_data=item_data)
        assert result.success, "归档应成功"
        assert result.strategy_used == PruneStrategy.ARCHIVE_WITH_SUMMARY, f"应为ARCHIVE_WITH_SUMMARY, 实际={result.strategy_used.value}"
        print(f"   策略: {result.strategy_used.value}")
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC30-04: L4层级降级
    print("\n[TC30-04] L4条目降级至L3")
    try:
        unit = Redundancy_Prune_Unit()
        instruction = ForgetInstruction(mem_id="mem_004", current_layer="L4", importance_i=0.30)
        result = unit.execute_prune(instruction)
        assert result.success, "降级应成功"
        assert result.strategy_used == PruneStrategy.DEMOTE, f"应为DEMOTE, 实际={result.strategy_used.value}"
        assert result.space_released == 0, "降级不释放空间"
        assert unit._total_demoted == 1
        print(f"   策略: {result.strategy_used.value}")
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC30-05: L5禁止清理
    print("\n[TC30-05] L5条目禁止清理")
    try:
        unit = Redundancy_Prune_Unit()
        instruction = ForgetInstruction(mem_id="mem_l5", current_layer="L5", importance_i=0.01)
        result = unit.execute_prune(instruction)
        assert not result.success, "L5应拒绝清理"
        assert result.strategy_used == PruneStrategy.FORBIDDEN, f"应为FORBIDDEN, 实际={result.strategy_used.value}"
        assert "L5" in result.error_message or "不可清理" in result.error_message
        assert unit._total_rejected == 1
        print(f"   错误: {result.error_message}")
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC30-06: 安全锁定条目拒绝
    print("\n[TC30-06] 安全锁定条目拒绝清理")
    try:
        unit = Redundancy_Prune_Unit()
        instruction = ForgetInstruction(mem_id="mem_locked", current_layer="L3", importance_i=0.01)
        result = unit.execute_prune(instruction, safety_label="SAFETY_LOCKED", lock_level=1)
        assert not result.success, "锁定条目应拒绝"
        assert result.strategy_used == PruneStrategy.FORBIDDEN
        assert unit._total_rejected == 1
        print(f"   错误: {result.error_message}")
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC30-07: 策略查询
    print("\n[TC30-07] 查询各层级默认策略")
    try:
        unit = Redundancy_Prune_Unit()
        assert unit.get_strategy_for_layer("L1") == PruneStrategy.DIRECT_DELETE
        assert unit.get_strategy_for_layer("L2") == PruneStrategy.COMPRESS_ARCHIVE
        assert unit.get_strategy_for_layer("L3") == PruneStrategy.ARCHIVE_WITH_SUMMARY
        assert unit.get_strategy_for_layer("L4") == PruneStrategy.DEMOTE
        assert unit.get_strategy_for_layer("L5") == PruneStrategy.FORBIDDEN
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC30-08: 批量清理
    print("\n[TC30-08] 批量清理10条中的部分失败")
    try:
        unit = Redundancy_Prune_Unit()
        instructions = [
            ForgetInstruction(mem_id=f"mem_batch_{i}", current_layer="L1", importance_i=0.02)
            for i in range(10)
        ]
        # 第3条和第7条模拟为锁定条目
        safety_info = {
            "mem_batch_3": {"safety_label": "SAFETY_LOCKED", "lock_level": 1},
            "mem_batch_7": {"safety_label": "PROTECTED", "lock_level": 2},
        }
        report = unit.execute_batch_prune(instructions, safety_info=safety_info)
        assert report.total_items == 10, f"总数应为10, 实际={report.total_items}"
        assert report.success_count == 8, f"应有8条成功, 实际={report.success_count}"
        assert report.failed_count == 2, f"应有2条失败, 实际={report.failed_count}"
        assert len(report.failed_ids) == 2
        print(f"   成功{report.success_count}, 失败{report.failed_count}, 释放{report.total_space_released}B")
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC30-09: 生成清理日志
    print("\n[TC30-09] 生成清理操作日志")
    try:
        unit = Redundancy_Prune_Unit()
        instruction = ForgetInstruction(mem_id="mem_log", current_layer="L1", importance_i=0.02)
        result = unit.execute_prune(instruction)
        log = unit.generate_prune_log(instruction, result)
        assert log.mem_id == "mem_log", "日志MemID应一致"
        assert log.success, "日志应记录成功"
        print(f"   日志: {log.mem_id} | 策略={log.strategy.value} | 成功={log.success}")
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC30-10: 统计信息
    print("\n[TC30-10] 统计信息检查")
    try:
        unit = Redundancy_Prune_Unit()
        stats = unit.get_statistics()
        assert "total_pruned" in stats
        assert "layer_strategies" in stats, "应包含层级策略映射"
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    print(f"\n测试结果: {passed} PASS, {failed} FAIL")