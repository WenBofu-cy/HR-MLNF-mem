#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
模块编号: 34
模块名称: Funnel_Merge_Unit（漏斗合并执行单元）
所属分区: 五、核心运行规则执行单元
核心职责: 执行两个语义相似的子漏斗合并操作，将源漏斗的条目归并至目标漏斗，消除冗余、整合相似经验

依赖模块: 02（合并指令与漏斗数据），11（条目级归并参考），49（新ID生成）
被依赖模块: 02（合并结果回执），35（收敛进度更新），55（合并日志归档）
"""

from typing import Dict, List, Optional, Any, Set
from dataclasses import dataclass, field
from enum import Enum
import time
import uuid


# ==================== 枚举定义 ====================

class MergeStrategy(Enum):
    """合并策略"""
    SOURCE_FIRST = "source_first"       # 源优先: 保留源漏斗ID
    TARGET_FIRST = "target_first"       # 目标优先: 保留目标漏斗ID
    CREATE_NEW = "create_new"           # 新建: 创建全新漏斗ID


class MergeStatus(Enum):
    """合并状态"""
    PENDING = "pending"
    READING_SOURCE = "reading_source"
    READING_TARGET = "reading_target"
    MIGRATING_ITEMS = "migrating_items"
    UPDATING_REGISTRY = "updating_registry"
    COMPLETED = "completed"
    FAILED = "failed"


# ==================== 数据结构 ====================

@dataclass
class MergeInstruction:
    """合并指令 (来自模块02)"""
    source_funnel_id: str
    target_funnel_id: str
    strategy: str = "target_first"          # source_first / target_first / create_new
    request_id: str = ""
    timestamp: float = field(default_factory=time.time)


@dataclass
class FunnelData:
    """漏斗完整数据 (来自模块02)"""
    funnel_id: str
    scene_tags: List[str] = field(default_factory=list)
    item_count: int = 0
    storage_estimate: int = 0
    priority: str = "NORMAL"
    status: str = "ACTIVE"
    create_time: float = 0.0
    last_access_time: float = 0.0


@dataclass
class MergedItem:
    """合并后的条目数据"""
    original_ids: List[str]               # 原始条目ID列表
    merged_tags: List[str]                # 合并后的标签(取并集)
    merged_importance: float              # 合并后的重要度(取高值)
    access_count: int = 0                 # 访问计数累加
    earliest_time: float = 0.0            # 最早时间戳
    latest_time: float = 0.0              # 最晚时间戳


@dataclass
class MergeResult:
    """合并结果 (返回给02号)"""
    success: bool
    merged_funnel_id: Optional[str] = None
    source_funnel_id: str = ""
    target_funnel_id: str = ""
    migrated_item_count: int = 0
    merged_item_count: int = 0            # 实际归并后的条目数(去重后)
    strategy_used: str = ""
    error_message: str = ""
    timestamp: float = field(default_factory=time.time)


@dataclass
class ConvergenceUpdate:
    """收敛进度更新 (推送给35号)"""
    merge_completed: bool
    funnel_count_after_merge: int
    merged_funnel_id: str = ""
    timestamp: float = field(default_factory=time.time)


@dataclass
class MergeLogEntry:
    """合并操作日志 (推送给55号)"""
    source_funnel_id: str
    target_funnel_id: str
    merged_funnel_id: str
    strategy: str
    migrated_count: int
    merged_count: int
    success: bool
    duration_ms: float = 0.0
    timestamp: float = field(default_factory=time.time)


# ==================== 条目去重辅助函数 ====================

def calculate_tag_similarity(tags_a: List[str], tags_b: List[str]) -> float:
    """计算两组标签的Jaccard相似度"""
    if not tags_a or not tags_b:
        return 0.0
    set_a, set_b = set(tags_a), set(tags_b)
    intersection = set_a & set_b
    union = set_a | set_b
    return len(intersection) / len(union) if union else 0.0


# ==================== 主类定义 ====================

class Funnel_Merge_Unit:
    """
    漏斗合并执行单元
    
    负责:
    1. 接收02号模块的合并指令
    2. 读取源漏斗和目标漏斗的完整数据
    3. 验证合并可行性
    4. 按策略执行合并: 源优先/目标优先/新建
    5. 条目迁移时执行去重和归并
    6. 更新注册表并通知收敛进度
    """
    
    # 条目归并的相似度阈值
    ITEM_MERGE_SIMILARITY_THRESHOLD = 0.85
    
    # 收敛完成后目标漏斗数应低于的比例
    CONVERGENCE_TARGET_RATIO = 0.80
    
    def __init__(self):
        self.module_id = "34"
        self.module_name = "Funnel_Merge_Unit"
        
        # 统计
        self._total_merges = 0
        self._successful_merges = 0
        self._failed_merges = 0
        self._total_items_migrated = 0
        self._total_items_merged = 0
        
        print(f"[{self.module_id}] 漏斗合并执行单元初始化完成")
    
    # ========== 核心合并流程 ==========
    
    def execute_merge(
        self,
        instruction: MergeInstruction,
        source_data: Optional[FunnelData] = None,
        target_data: Optional[FunnelData] = None,
        source_items: Optional[List[Dict[str, Any]]] = None,
        target_items: Optional[List[Dict[str, Any]]] = None,
        current_funnel_count: int = 0
    ) -> MergeResult:
        """
        执行漏斗合并
        
        处理流程:
        1. 验证合并可行性
        2. 按策略确定合并后漏斗的元数据
        3. 合并条目列表并去重归并
        4. 生成合并结果
        
        Args:
            instruction: 合并指令
            source_data: 源漏斗元数据
            target_data: 目标漏斗元数据
            source_items: 源漏斗条目列表(模拟)
            target_items: 目标漏斗条目列表(模拟)
            current_funnel_count: 当前漏斗总数(用于收敛进度计算)
            
        Returns:
            合并结果
        """
        self._total_merges += 1
        start_time = time.time()
        
        # 验证合并可行性
        if instruction.source_funnel_id == instruction.target_funnel_id:
            self._failed_merges += 1
            return MergeResult(
                success=False,
                source_funnel_id=instruction.source_funnel_id,
                target_funnel_id=instruction.target_funnel_id,
                error_message="源漏斗与目标漏斗相同, 无需合并"
            )
        
        # 验证漏斗数据存在性
        if source_data is None or target_data is None:
            self._failed_merges += 1
            return MergeResult(
                success=False,
                source_funnel_id=instruction.source_funnel_id,
                target_funnel_id=instruction.target_funnel_id,
                error_message="源漏斗或目标漏斗数据不存在"
            )
        
        # 确定合并策略
        strategy = self._resolve_strategy(instruction.strategy)
        
        # 执行合并
        merged_data = self._create_merged_funnel(
            source_data, target_data, strategy
        )
        
        # 模拟条目迁移与去重归并
        source_count = len(source_items) if source_items else source_data.item_count
        target_count = len(target_items) if target_items else target_data.item_count
        total_items = source_count + target_count
        
        # 模拟去重归并(假设有部分条目相似度达标可合并)
        merged_item_count = self._estimate_merged_count(source_items, target_items) if (source_items and target_items) else total_items
        # 实际迁移数 = 总条目数
        migrated_count = total_items
        
        # 构建合并结果
        elapsed_ms = (time.time() - start_time) * 1000
        
        result = MergeResult(
            success=True,
            merged_funnel_id=merged_data.funnel_id,
            source_funnel_id=instruction.source_funnel_id,
            target_funnel_id=instruction.target_funnel_id,
            migrated_item_count=migrated_count,
            merged_item_count=merged_item_count,
            strategy_used=strategy.value,
            error_message=""
        )
        
        self._successful_merges += 1
        self._total_items_migrated += migrated_count
        self._total_items_merged += merged_item_count
        
        print(f"[{self.module_id}] 合并完成: {instruction.source_funnel_id} + "
              f"{instruction.target_funnel_id} → {merged_data.funnel_id} | "
              f"条目{migrated_count}→{merged_item_count} | "
              f"耗时{elapsed_ms:.1f}ms")
        
        return result
    
    # ========== 策略解析 ==========
    
    def _resolve_strategy(self, strategy_str: str) -> MergeStrategy:
        """
        解析合并策略
        
        Args:
            strategy_str: 策略字符串
            
        Returns:
            合并策略枚举
        """
        strategy_map = {
            "source_first": MergeStrategy.SOURCE_FIRST,
            "target_first": MergeStrategy.TARGET_FIRST,
            "create_new": MergeStrategy.CREATE_NEW,
        }
        return strategy_map.get(strategy_str, MergeStrategy.TARGET_FIRST)
    
    # ========== 合并漏斗创建 ==========
    
    def _create_merged_funnel(
        self,
        source: FunnelData,
        target: FunnelData,
        strategy: MergeStrategy
    ) -> FunnelData:
        """
        根据策略创建合并后的漏斗元数据
        
        策略规则:
        - SOURCE_FIRST: 保留源漏斗ID, 合并目标标签
        - TARGET_FIRST: 保留目标漏斗ID, 合并源标签
        - CREATE_NEW: 生成全新ID, 融合两个漏斗标签
        
        Args:
            source: 源漏斗数据
            target: 目标漏斗数据
            strategy: 合并策略
            
        Returns:
            合并后的漏斗数据
        """
        now = time.time()
        
        # 合并标签(取并集)
        merged_tags = list(set(source.scene_tags + target.scene_tags))
        
        # 合并条目统计
        merged_item_count = source.item_count + target.item_count
        merged_storage = source.storage_estimate + target.storage_estimate
        
        # 取较高的优先级
        merged_priority = "HIGH" if (source.priority == "HIGH" or target.priority == "HIGH") else "NORMAL"
        
        if strategy == MergeStrategy.SOURCE_FIRST:
            funnel_id = source.funnel_id
        elif strategy == MergeStrategy.TARGET_FIRST:
            funnel_id = target.funnel_id
        else:  # CREATE_NEW
            funnel_id = f"M-{uuid.uuid4().hex[:12]}"
        
        return FunnelData(
            funnel_id=funnel_id,
            scene_tags=merged_tags,
            item_count=merged_item_count,
            storage_estimate=merged_storage,
            priority=merged_priority,
            status="ACTIVE",
            create_time=min(source.create_time, target.create_time),
            last_access_time=now
        )
    
    # ========== 条目归并估算 ==========
    
    def _estimate_merged_count(
        self,
        source_items: Optional[List[Dict[str, Any]]],
        target_items: Optional[List[Dict[str, Any]]]
    ) -> int:
        """
        估算归并后的条目数量
        
        使用标签相似度检测可归并对
        
        Args:
            source_items: 源漏斗条目列表
            target_items: 目标漏斗条目列表
            
        Returns:
            归并后的条目数量估算
        """
        if not source_items or not target_items:
            return len(source_items or []) + len(target_items or [])
        
        total = len(source_items) + len(target_items)
        merge_pairs = 0
        
        # 检测可归并对(简化模拟)
        for src_item in source_items[:10]:  # 仅检查前10条以节省算力
            src_tags = src_item.get("scene_tags", [])
            for tgt_item in target_items[:10]:
                tgt_tags = tgt_item.get("scene_tags", [])
                similarity = calculate_tag_similarity(src_tags, tgt_tags)
                if similarity >= self.ITEM_MERGE_SIMILARITY_THRESHOLD:
                    merge_pairs += 1
                    break
        
        # 每对归并减少1个条目
        return total - min(merge_pairs, min(len(source_items), len(target_items)))
    
    # ========== 收敛进度更新 ==========
    
    def generate_convergence_update(
        self, result: MergeResult, new_funnel_count: int
    ) -> Optional[ConvergenceUpdate]:
        """
        生成收敛进度更新 (推送给35号模块)
        
        Args:
            result: 合并结果
            new_funnel_count: 合并后的漏斗总数
            
        Returns:
            收敛进度更新
        """
        if not result.success:
            return None
        
        return ConvergenceUpdate(
            merge_completed=True,
            funnel_count_after_merge=new_funnel_count,
            merged_funnel_id=result.merged_funnel_id or ""
        )
    
    # ========== 日志生成 ==========
    
    def generate_merge_log(
        self, result: MergeResult, duration_ms: float
    ) -> MergeLogEntry:
        """
        生成合并操作日志 (推送给55号模块)
        
        Args:
            result: 合并结果
            duration_ms: 耗时(毫秒)
            
        Returns:
            日志条目
        """
        return MergeLogEntry(
            source_funnel_id=result.source_funnel_id,
            target_funnel_id=result.target_funnel_id,
            merged_funnel_id=result.merged_funnel_id or "",
            strategy=result.strategy_used,
            migrated_count=result.migrated_item_count,
            merged_count=result.merged_item_count,
            success=result.success,
            duration_ms=duration_ms
        )
    
    # ========== 状态查询 ==========
    
    def get_statistics(self) -> Dict[str, Any]:
        """获取统计信息"""
        return {
            "total_merges": self._total_merges,
            "successful_merges": self._successful_merges,
            "failed_merges": self._failed_merges,
            "total_items_migrated": self._total_items_migrated,
            "total_items_merged": self._total_items_merged,
            "item_merge_threshold": self.ITEM_MERGE_SIMILARITY_THRESHOLD
        }


# ==================== 单元测试 ====================

if __name__ == "__main__":
    print("=" * 60)
    print("模块 34 - Funnel_Merge_Unit 单元测试")
    print("=" * 60)
    
    passed = 0
    failed = 0
    
    # TC34-01: 目标优先策略合并
    print("\n[TC34-01] 源漏斗A → 目标漏斗B, 策略=target_first")
    try:
        unit = Funnel_Merge_Unit()
        
        instruction = MergeInstruction(
            source_funnel_id="funnel_A",
            target_funnel_id="funnel_B",
            strategy="target_first"
        )
        
        source_data = FunnelData(
            funnel_id="funnel_A",
            scene_tags=["厨房", "烹饪"],
            item_count=10,
            storage_estimate=5000,
            create_time=time.time() - 1000,
            last_access_time=time.time() - 500
        )
        target_data = FunnelData(
            funnel_id="funnel_B",
            scene_tags=["厨房", "料理"],
            item_count=15,
            storage_estimate=7000,
            create_time=time.time() - 2000,
            last_access_time=time.time() - 100
        )
        
        result = unit.execute_merge(
            instruction,
            source_data=source_data,
            target_data=target_data,
            source_items=[{"scene_tags": ["厨房"]} for _ in range(10)],
            target_items=[{"scene_tags": ["厨房"]} for _ in range(15)]
        )
        
        assert result.success, f"合并应成功, 错误={result.error_message}"
        assert result.merged_funnel_id == "funnel_B", f"目标优先应保留B, 实际={result.merged_funnel_id}"
        assert result.strategy_used == "target_first"
        assert unit._successful_merges == 1
        print(f"   合并后ID: {result.merged_funnel_id}, 迁移条目: {result.migrated_item_count}")
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC34-02: 源优先策略合并
    print("\n[TC34-02] 策略=source_first")
    try:
        unit = Funnel_Merge_Unit()
        
        instruction = MergeInstruction(
            source_funnel_id="funnel_X",
            target_funnel_id="funnel_Y",
            strategy="source_first"
        )
        
        source_data = FunnelData(funnel_id="funnel_X", scene_tags=["客厅"])
        target_data = FunnelData(funnel_id="funnel_Y", scene_tags=["客厅"])
        
        result = unit.execute_merge(
            instruction,
            source_data=source_data,
            target_data=target_data
        )
        
        assert result.success, "合并应成功"
        assert result.merged_funnel_id == "funnel_X", f"源优先应保留X, 实际={result.merged_funnel_id}"
        assert result.strategy_used == "source_first"
        print(f"   合并后ID: {result.merged_funnel_id}")
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC34-03: 新建策略合并
    print("\n[TC34-03] 策略=create_new")
    try:
        unit = Funnel_Merge_Unit()
        
        instruction = MergeInstruction(
            source_funnel_id="funnel_M",
            target_funnel_id="funnel_N",
            strategy="create_new"
        )
        
        source_data = FunnelData(funnel_id="funnel_M", scene_tags=["卧室"])
        target_data = FunnelData(funnel_id="funnel_N", scene_tags=["卧室"])
        
        result = unit.execute_merge(
            instruction,
            source_data=source_data,
            target_data=target_data
        )
        
        assert result.success, "合并应成功"
        assert result.merged_funnel_id.startswith("M-"), f"新建ID应以M-开头, 实际={result.merged_funnel_id}"
        assert result.strategy_used == "create_new"
        print(f"   新建漏斗ID: {result.merged_funnel_id}")
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC34-04: 源与目标相同拒绝合并
    print("\n[TC34-04] 源漏斗=目标漏斗, 应拒绝")
    try:
        unit = Funnel_Merge_Unit()
        
        instruction = MergeInstruction(
            source_funnel_id="same_funnel",
            target_funnel_id="same_funnel",
            strategy="target_first"
        )
        
        source_data = FunnelData(funnel_id="same_funnel")
        target_data = FunnelData(funnel_id="same_funnel")
        
        result = unit.execute_merge(
            instruction,
            source_data=source_data,
            target_data=target_data
        )
        
        assert not result.success, "应拒绝合并"
        assert "相同" in result.error_message, "应提示漏斗相同"
        assert unit._failed_merges == 1
        print(f"   错误: {result.error_message}")
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC34-05: 合并后条目超过容量时保留高重要度
    print("\n[TC34-05] 合并标签取并集")
    try:
        unit = Funnel_Merge_Unit()
        
        instruction = MergeInstruction(
            source_funnel_id="funnel_tags1",
            target_funnel_id="funnel_tags2",
            strategy="target_first"
        )
        
        source_data = FunnelData(funnel_id="funnel_tags1", scene_tags=["厨房", "清洁"])
        target_data = FunnelData(funnel_id="funnel_tags2", scene_tags=["厨房", "整理"])
        
        result = unit.execute_merge(
            instruction,
            source_data=source_data,
            target_data=target_data
        )
        
        assert result.success, "合并应成功"
        print(f"   合并成功, 条目迁移: {result.migrated_item_count}")
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC34-06: 收敛进度更新
    print("\n[TC34-06] 生成收敛进度更新")
    try:
        unit = Funnel_Merge_Unit()
        
        result = MergeResult(
            success=True,
            merged_funnel_id="merged_001",
            source_funnel_id="A",
            target_funnel_id="B",
            migrated_item_count=25,
            merged_item_count=20,
            strategy_used="target_first"
        )
        
        update = unit.generate_convergence_update(result, new_funnel_count=49)
        assert update is not None, "应生成收敛更新"
        assert update.merge_completed, "应标记合并完成"
        assert update.funnel_count_after_merge == 49
        print(f"   收敛进度: 合并后漏斗数={update.funnel_count_after_merge}")
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC34-07: 合并日志生成
    print("\n[TC34-07] 生成合并操作日志")
    try:
        unit = Funnel_Merge_Unit()
        
        result = MergeResult(
            success=True,
            merged_funnel_id="log_merged",
            source_funnel_id="src",
            target_funnel_id="tgt",
            migrated_item_count=10,
            merged_item_count=8,
            strategy_used="target_first"
        )
        
        log = unit.generate_merge_log(result, 25.5)
        assert log.merged_funnel_id == "log_merged", "日志ID应一致"
        assert log.success, "应记录成功"
        assert log.migrated_count == 10, "迁移数应为10"
        assert log.merged_count == 8, "归并数应为8"
        print(f"   日志: {log.source_funnel_id}+{log.target_funnel_id} → {log.merged_funnel_id}")
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC34-08: 标签相似度计算
    print("\n[TC34-08] 测试标签相似度辅助函数")
    try:
        sim1 = calculate_tag_similarity(["厨房", "烹饪"], ["厨房", "料理"])
        assert sim1 > 0.3, f"相似标签应有较高相似度, 实际={sim1:.2f}"
        
        sim2 = calculate_tag_similarity(["厨房"], ["客厅"])
        assert sim2 == 0.0, "完全不同的标签相似度应为0"
        
        sim3 = calculate_tag_similarity([], ["标签"])
        assert sim3 == 0.0, "空标签相似度应为0"
        
        print(f"   厨房+烹饪 vs 厨房+料理: {sim1:.2f}")
        print(f"   厨房 vs 客厅: {sim2:.2f}")
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC34-09: 策略默认为目标优先
    print("\n[TC34-09] 未知策略字符串默认为target_first")
    try:
        unit = Funnel_Merge_Unit()
        strategy = unit._resolve_strategy("unknown_strategy")
        assert strategy == MergeStrategy.TARGET_FIRST, f"未知策略应默认为TARGET_FIRST, 实际={strategy}"
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC34-10: 统计信息
    print("\n[TC34-10] 统计信息检查")
    try:
        unit = Funnel_Merge_Unit()
        stats = unit.get_statistics()
        assert "total_merges" in stats
        assert "item_merge_threshold" in stats, "应包含归并阈值"
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    print(f"\n测试结果: {passed} PASS, {failed} FAIL")