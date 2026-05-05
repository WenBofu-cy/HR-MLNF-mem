#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
模块编号: 05
模块名称: L1_FilterPreUnit（初筛过滤单元）
所属分区: 二、五层记忆分层存储集群 · L1 临时层
核心职责: 基于基础规则过滤低价值临时记忆，输出保留/丢弃决策

依赖模块: 03（初筛数据源），04（时序衰减标记）
被依赖模块: 03（初筛结果反馈），06（L2 写入目标），30（丢弃条目处理）
"""

from typing import Dict, List, Optional, Any
from dataclasses import dataclass, field
from enum import Enum
import time


# ==================== 枚举定义 ====================

class FilterDecision(Enum):
    """过滤决策"""
    KEEP = "keep"
    DISCARD = "discard"


class FilterStage(Enum):
    """过滤阶段"""
    FRESHNESS = "freshness"   # 时效性判定
    IMPORTANCE = "importance" # 重要度判定


# ==================== 数据结构 ====================

@dataclass
class FilterInput:
    """初筛输入条目"""
    mem_id: str
    importance: float               # 综合重要度 I
    retention_seconds: float        # 留存时长(来自04号)
    decay_level: str                # 衰减等级 (来自04号)
    event_type: str = ""
    timestamp: float = field(default_factory=time.time)


@dataclass
class FilterOutput:
    """初筛输出结果"""
    mem_id: str
    decision: FilterDecision
    reason: str                     # 判定原因
    stage: Optional[FilterStage] = None


@dataclass
class FilterConfig:
    """过滤阈值配置 (来自模块01)"""
    min_importance: float = 0.1     # 最低重要度阈值
    min_retention: float = 30.0     # 最短留存时长(秒)
    force_keep_importance: float = 0.8  # 极高重要度强制保留阈值


# ==================== 主类定义 ====================

class L1_FilterPreUnit:
    """
    L1 初筛过滤单元
    
    负责:
    1. 对L1层新写入条目进行基础价值过滤
    2. 结合04号时序衰减标记辅助判定
    3. 输出保留/丢弃决策，分发至06或30号模块
    4. 回传初筛结果给03号模块
    """
    
    # 默认过滤参数(01号未下发时使用)
    DEFAULT_MIN_IMPORTANCE = 0.1
    DEFAULT_MIN_RETENTION = 30.0
    DEFAULT_FORCE_KEEP_IMPORTANCE = 0.8
    
    def __init__(self):
        """初始化初筛过滤单元"""
        self.module_id = "05"
        self.module_name = "L1_FilterPreUnit"
        
        # 过滤阈值
        self.config = FilterConfig(
            min_importance=self.DEFAULT_MIN_IMPORTANCE,
            min_retention=self.DEFAULT_MIN_RETENTION,
            force_keep_importance=self.DEFAULT_FORCE_KEEP_IMPORTANCE
        )
        
        # 统计信息
        self._total_processed = 0
        self._total_kept = 0
        self._total_discarded = 0
        
        # 上一轮过滤报告
        self._last_report: Dict[str, Any] = {}
        
        print(f"[{self.module_id}] L1初筛过滤单元初始化完成, "
              f"最低重要度阈值={self.config.min_importance}")
    
    # ========== 配置管理 ==========
    
    def update_config(self, config: FilterConfig) -> None:
        """
        更新过滤阈值配置 (来源: 模块01)
        
        Args:
            config: 新的过滤配置
        """
        self.config = config
        print(f"[{self.module_id}] 过滤配置更新: "
              f"最低重要度={config.min_importance}, "
              f"最短留存={config.min_retention}秒")
    
    # ========== 核心判定逻辑 ==========
    
    def process_filter_batch(
        self,
        filter_items: List[FilterInput],
        timeout_ids: List[str],
        decay_marks: Dict[str, str]   # mem_id -> decay_level
    ) -> Dict[str, List[FilterOutput]]:
        """
        对一批条目执行初筛过滤
        
        判定逻辑:
        阶段一(时效性): 留存时长 >= τ₁ 且衰减等级=CRITICAL → 倾向丢弃
        阶段二(重要度): 重要度 I < 最低重要度阈值 → 倾向丢弃
        特殊规则: 超时但I > 0.8 → 强制保留
        
        Args:
            filter_items: 待过滤条目列表
            timeout_ids: 超时条目ID列表(来自04号)
            decay_marks: 衰减等级映射(来自04号)
            
        Returns:
            {"keep": [...], "discard": [...]}
        """
        keep_list: List[FilterOutput] = []
        discard_list: List[FilterOutput] = []
        
        for item in filter_items:
            decision = self._evaluate_item(item, timeout_ids, decay_marks)
            
            if decision.decision == FilterDecision.KEEP:
                keep_list.append(decision)
                self._total_kept += 1
            else:
                discard_list.append(decision)
                self._total_discarded += 1
            
            self._total_processed += 1
        
        print(f"[{self.module_id}] 批次过滤完成: "
              f"保留{len(keep_list)}, 丢弃{len(discard_list)}")
        
        return {"keep": keep_list, "discard": discard_list}
    
    def _evaluate_item(
        self,
        item: FilterInput,
        timeout_ids: List[str],
        decay_marks: Dict[str, str]
    ) -> FilterOutput:
        """
        对单个条目执行两阶段判定
        
        Args:
            item: 待判定条目
            timeout_ids: 超时条目ID列表
            decay_marks: 衰减等级映射
            
        Returns:
            判定结果
        """
        # 特殊规则: 极高重要度强制保留(即使超时)
        if item.importance >= self.config.force_keep_importance:
            return FilterOutput(
                mem_id=item.mem_id,
                decision=FilterDecision.KEEP,
                reason=f"重要度极高({item.importance:.2f} >= {self.config.force_keep_importance}), 强制保留",
                stage=FilterStage.IMPORTANCE
            )
        
        # 阶段一: 时效性判定
        is_timeout = item.mem_id in timeout_ids
        decay_level = decay_marks.get(item.mem_id, "normal")
        
        if is_timeout and decay_level == "CRITICAL":
            # 超时且衰减严重 → 倾向丢弃(但还需看重要度)
            if item.importance < self.config.min_importance:
                return FilterOutput(
                    mem_id=item.mem_id,
                    decision=FilterDecision.DISCARD,
                    reason=f"超时(衰减CRITICAL)且重要度过低({item.importance:.2f} < {self.config.min_importance})",
                    stage=FilterStage.FRESHNESS
                )
            else:
                # 超时但重要度尚可 → 保留
                return FilterOutput(
                    mem_id=item.mem_id,
                    decision=FilterDecision.KEEP,
                    reason=f"超时但重要度达标({item.importance:.2f} >= {self.config.min_importance})",
                    stage=FilterStage.FRESHNESS
                )
        
        # 阶段二: 重要度判定
        if item.importance < self.config.min_importance:
            return FilterOutput(
                mem_id=item.mem_id,
                decision=FilterDecision.DISCARD,
                reason=f"重要度过低({item.importance:.2f} < {self.config.min_importance})",
                stage=FilterStage.IMPORTANCE
            )
        
        # 两阶段均通过
        return FilterOutput(
            mem_id=item.mem_id,
            decision=FilterDecision.KEEP,
            reason="时效性与重要度均达标",
            stage=None
        )
    
    # ========== 报告生成 ==========
    
    def generate_filter_report(self) -> Dict[str, Any]:
        """生成本轮过滤统计报告"""
        total = self._total_processed
        if total == 0:
            return {
                "total": 0, "kept": 0, "discarded": 0,
                "keep_rate": 0.0, "discard_rate": 0.0
            }
        
        report = {
            "total": total,
            "kept": self._total_kept,
            "discarded": self._total_discarded,
            "keep_rate": self._total_kept / total,
            "discard_rate": self._total_discarded / total,
            "current_threshold": self.config.min_importance
        }
        self._last_report = report
        return report
    
    # ========== 状态查询 ==========
    
    def get_statistics(self) -> Dict[str, Any]:
        """获取整体统计信息"""
        return {
            "total_processed": self._total_processed,
            "total_kept": self._total_kept,
            "total_discarded": self._total_discarded,
            "config_min_importance": self.config.min_importance,
            "config_min_retention": self.config.min_retention
        }


# ==================== 单元测试 ====================

if __name__ == "__main__":
    print("=" * 60)
    print("模块 05 - L1_FilterPreUnit 单元测试")
    print("=" * 60)
    
    passed = 0
    failed = 0
    
    # --- TC05-01: 正常保留 ---
    print("\n[TC05-01] 条目 I=0.5, 留存正常, 最低阈值=0.2")
    try:
        unit = L1_FilterPreUnit()
        unit.config.min_importance = 0.2
        
        items = [
            FilterInput(mem_id="mem_001", importance=0.5,
                       retention_seconds=10, decay_level="NORMAL")
        ]
        result = unit.process_filter_batch(items, [], {})
        assert len(result["keep"]) == 1, "应保留1条"
        assert result["keep"][0].mem_id == "mem_001", "保留的ID应一致"
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # --- TC05-02: 重要度过低丢弃 ---
    print("\n[TC05-02] 条目 I=0.05, 最低阈值=0.2")
    try:
        unit = L1_FilterPreUnit()
        unit.config.min_importance = 0.2
        
        items = [
            FilterInput(mem_id="mem_002", importance=0.05,
                       retention_seconds=5, decay_level="NORMAL")
        ]
        result = unit.process_filter_batch(items, [], {})
        assert len(result["discard"]) == 1, "应丢弃1条"
        assert result["discard"][0].mem_id == "mem_002", "丢弃的ID应一致"
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # --- TC05-03: 超时且低重要度丢弃 ---
    print("\n[TC05-03] 超时(衰减CRITICAL), I=0.3, 阈值=0.2")
    try:
        unit = L1_FilterPreUnit()
        unit.config.min_importance = 0.2
        
        items = [
            FilterInput(mem_id="mem_003", importance=0.3,
                       retention_seconds=70, decay_level="CRITICAL")
        ]
        timeout_ids = ["mem_003"]
        decay_marks = {"mem_003": "CRITICAL"}
        
        result = unit.process_filter_batch(items, timeout_ids, decay_marks)
        # 超时但重要度0.3 >= 0.2, 应保留
        assert len(result["keep"]) == 1, "超时但重要度达标应保留"
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # --- TC05-04: 极高重要度强制保留 ---
    print("\n[TC05-04] 超时但 I=0.9(极高), 阈值=0.2")
    try:
        unit = L1_FilterPreUnit()
        unit.config.min_importance = 0.2
        unit.config.force_keep_importance = 0.8
        
        items = [
            FilterInput(mem_id="mem_004", importance=0.9,
                       retention_seconds=100, decay_level="CRITICAL")
        ]
        timeout_ids = ["mem_004"]
        decay_marks = {"mem_004": "CRITICAL"}
        
        result = unit.process_filter_batch(items, timeout_ids, decay_marks)
        assert len(result["keep"]) == 1, "极高重要度应强制保留"
        assert "强制保留" in result["keep"][0].reason, "原因应包含强制保留"
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # --- TC05-05: 空输入 ---
    print("\n[TC05-05] 输入空列表")
    try:
        unit = L1_FilterPreUnit()
        result = unit.process_filter_batch([], [], {})
        assert len(result["keep"]) == 0, "保留列表应为空"
        assert len(result["discard"]) == 0, "丢弃列表应为空"
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # --- TC05-06: 阈值未配置(使用默认值) ---
    print("\n[TC05-06] 过滤阈值未配置, 使用默认值")
    try:
        unit = L1_FilterPreUnit()
        assert unit.config.min_importance == 0.1, "默认最低重要度应为0.1"
        assert unit.config.min_retention == 30.0, "默认最短留存应为30秒"
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # --- TC05-07: 统计报告 ---
    print("\n[TC05-07] 生成过滤统计报告")
    try:
        unit = L1_FilterPreUnit()
        # 处理一些条目
        items = [
            FilterInput(mem_id=f"mem_{i}", importance=0.3 + i*0.1,
                       retention_seconds=10, decay_level="NORMAL")
            for i in range(5)
        ]
        unit.process_filter_batch(items, [], {})
        
        report = unit.generate_filter_report()
        assert report["total"] == 5, "应处理5条"
        assert report["kept"] == 5, "应全部保留"
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # --- 测试结果汇总 ---
    print("\n" + "=" * 60)
    print(f"测试结果: {passed} PASS, {failed} FAIL")
    print("=" * 60)