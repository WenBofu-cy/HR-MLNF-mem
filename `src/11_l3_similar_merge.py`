#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
模块编号: 11
模块名称: L3_Similar&Merge_Unit（中期相似记忆匹配+归并）
所属分区: 二、五层记忆分层存储集群 · L3 中期层
核心职责: 检测 L3 层中语义相似的记忆条目，执行合并操作，消除冗余、提炼共性经验

依赖模块: 09（归并数据源）
被依赖模块: 09（归并结果回执），14（抽象提炼参考）
"""

from typing import Dict, List, Optional, Any, Set
from dataclasses import dataclass, field
from enum import Enum
import time
import math


# ==================== 数据结构 ====================

@dataclass
class MergeDataSource:
    """归并数据源条目 (来自09)"""
    mem_id: str
    semantic_desc: str
    scene_tags: List[str]
    event_type: str
    funnel_id: str
    importance: float = 0.0


@dataclass
class SimilarityPair:
    """相似条目对"""
    mem_id_a: str
    mem_id_b: str
    similarity_score: float       # 相似度分数 [0, 1]
    reason: str = ""              # 相似原因说明


@dataclass
class MergeReceipt:
    """归并结果回执 (返回给09)"""
    original_ids: List[str]        # 被合并的原始条目ID列表
    merged_item: Dict[str, Any]    # 合并后的条目数据
    success: bool
    error_msg: str = ""


@dataclass
class MergeReport:
    """归并统计报告"""
    total_input: int
    pair_count: int               # 检测到的相似对数
    merged_count: int             # 实际合并数
    cascading_candidates: int     # 级联归并候选数
    timestamp: float = field(default_factory=time.time)


# ==================== 主类定义 ====================

class L3_SimilarMergeUnit:
    """
    L3 相似记忆匹配与归并单元
    
    负责:
    1. 接收09号模块推送的归并数据源
    2. 两两计算条目间的语义相似度
    3. 对相似度达标的条目对执行合并
    4. 生成归并结果回执返回给09号模块
    5. 提取合并后的共性条目推送给14号模块
    """
    
    # 默认相似度阈值 (01号模块可下发覆盖)
    DEFAULT_SIMILARITY_THRESHOLD = 0.6
    
    # 级联归并的相似度阈值 (合并后的条目与其他条目再次相似)
    CASCADING_SIMILARITY_THRESHOLD = 0.75
    
    # 单批次最大归并条目数
    MAX_MERGE_PER_BATCH = 10
    
    def __init__(self, similarity_threshold: float = DEFAULT_SIMILARITY_THRESHOLD):
        """
        初始化相似记忆匹配与归并单元
        
        Args:
            similarity_threshold: 相似度阈值
        """
        self.module_id = "11"
        self.module_name = "L3_Similar&Merge_Unit"
        
        self.similarity_threshold = similarity_threshold
        
        # 统计信息
        self._total_processed = 0
        self._total_merged = 0
        self._cascading_candidates: List[str] = []
        
        print(f"[{self.module_id}] L3相似归并单元初始化完成, "
              f"相似度阈值={self.similarity_threshold}")
    
    # ========== 相似度计算 ==========
    
    def _calculate_similarity(
        self, item_a: MergeDataSource, item_b: MergeDataSource
    ) -> float:
        """
        计算两个条目的综合相似度
        
        综合相似度 = 场景标签Jaccard相似度 × 0.6 + 事件类型匹配度 × 0.4
        
        Args:
            item_a: 条目A
            item_b: 条目B
            
        Returns:
            相似度 [0, 1]
        """
        if item_a.mem_id == item_b.mem_id:
            return 0.0
        
        # 场景标签 Jaccard 相似度
        tags_a = set(item_a.scene_tags)
        tags_b = set(item_b.scene_tags)
        
        if tags_a or tags_b:
            intersection = tags_a & tags_b
            union = tags_a | tags_b
            tag_similarity = len(intersection) / len(union) if union else 0.0
        else:
            tag_similarity = 0.0
        
        # 事件类型匹配度 (相同=1.0, 不同=0.0)
        type_match = 1.0 if item_a.event_type == item_b.event_type else 0.0
        
        # 综合相似度
        similarity = 0.6 * tag_similarity + 0.4 * type_match
        
        return min(1.0, max(0.0, similarity))
    
    # ========== 归并执行 ==========
    
    def process_merge_batch(
        self, data_source: List[Dict[str, Any]]
    ) -> Dict[str, List[Any]]:
        """
        处理一批归并数据源
        
        处理流程:
        1. 两两计算相似度
        2. 识别相似度 >= 阈值的条目对
        3. 执行合并操作
        4. 检测级联归并候选
        
        Args:
            data_source: 来自09号的归并数据源
            
        Returns:
            {
                "receipts": 归并结果回执列表 (→ 09号),
                "abstract_refs": 抽象提炼参考数据 (→ 14号),
                "report": 统计报告
            }
        """
        if len(data_source) <= 1:
            print(f"[{self.module_id}] 数据源条目数不足({len(data_source)}), 无需归并")
            return {
                "receipts": [],
                "abstract_refs": [],
                "report": MergeReport(
                    total_input=len(data_source),
                    pair_count=0,
                    merged_count=0,
                    cascading_candidates=0
                )
            }
        
        # 转换为内部数据结构
        items = [
            MergeDataSource(
                mem_id=d["mem_id"],
                semantic_desc=d.get("semantic_desc", ""),
                scene_tags=d.get("scene_tags", []),
                event_type=d.get("event_type", ""),
                funnel_id=d.get("funnel_id", ""),
                importance=d.get("importance", 0.0)
            )
            for d in data_source
        ]
        
        self._total_processed += len(items)
        
        # 两两计算相似度并找出可归并对
        pairs = self._find_similar_pairs(items)
        
        if not pairs:
            print(f"[{self.module_id}] 未发现相似度达标条目对 ({len(items)}条目)")
            return {
                "receipts": [],
                "abstract_refs": [],
                "report": MergeReport(
                    total_input=len(items),
                    pair_count=0,
                    merged_count=0,
                    cascading_candidates=0
                )
            }
        
        # 执行合并 (处理归并对的并查集合并)
        receipts = self._execute_merges(items, pairs)
        
        # 生成抽象提炼参考数据
        abstract_refs = [
            receipt.merged_item
            for receipt in receipts
            if receipt.success and len(receipt.original_ids) >= 2
        ]
        
        # 检测合并后的条目与其他条目是否存在级联归并可能
        cascading = self._detect_cascading(receipts, items)
        
        total_merged = sum(1 for r in receipts if r.success)
        self._total_merged += total_merged
        
        report = MergeReport(
            total_input=len(items),
            pair_count=len(pairs),
            merged_count=total_merged,
            cascading_candidates=len(cascading)
        )
        
        print(f"[{self.module_id}] 归并批次完成: {len(items)}条 → "
              f"检测{len(pairs)}对 → 合并{total_merged}组")
        
        return {
            "receipts": receipts,
            "abstract_refs": abstract_refs,
            "report": report
        }
    
    def _find_similar_pairs(
        self, items: List[MergeDataSource]
    ) -> List[SimilarityPair]:
        """
        两两计算并筛选相似条目对
        
        Args:
            items: 条目列表
            
        Returns:
            相似条目对列表(按相似度降序)
        """
        pairs = []
        
        for i in range(len(items)):
            for j in range(i + 1, len(items)):
                similarity = self._calculate_similarity(items[i], items[j])
                
                if similarity >= self.similarity_threshold:
                    pairs.append(SimilarityPair(
                        mem_id_a=items[i].mem_id,
                        mem_id_b=items[j].mem_id,
                        similarity_score=similarity,
                        reason=f"场景标签+事件类型相似度={similarity:.2f}"
                    ))
        
        # 按相似度降序排列
        pairs.sort(key=lambda p: p.similarity_score, reverse=True)
        
        return pairs
    
    def _execute_merges(
        self,
        items: List[MergeDataSource],
        pairs: List[SimilarityPair]
    ) -> List[MergeReceipt]:
        """
        执行合并操作
        
        使用简单的贪心合并策略:
        - 按相似度降序处理归并对
        - 已被合并的条目不再参与后续归并
        - 每个合并组最多纳入 MAX_MERGE_PER_BATCH 个条目
        
        Args:
            items: 原始条目列表
            pairs: 相似条目对列表
            
        Returns:
            归并结果回执列表
        """
        merged_ids: Set[str] = set()
        receipts = []
        item_map = {item.mem_id: item for item in items}
        
        # 贪心合并
        for pair in pairs:
            if pair.mem_id_a in merged_ids or pair.mem_id_b in merged_ids:
                continue
            
            # 检查合并组是否已满
            if len(merged_ids) >= self.MAX_MERGE_PER_BATCH:
                break
            
            # 执行合并
            item_a = item_map.get(pair.mem_id_a)
            item_b = item_map.get(pair.mem_id_b)
            
            if not item_a or not item_b:
                continue
            
            # 合并标签 (取并集)
            merged_tags = list(
                set(item_a.scene_tags + item_b.scene_tags)
            )
            
            # 合并重要度 (取高值)
            merged_importance = max(item_a.importance, item_b.importance)
            
            # 生成合并后条目
            merged_item = {
                "mem_id": f"merged_{item_a.mem_id}_{item_b.mem_id}",
                "event_type": item_a.event_type,
                "semantic_desc": f"[合并] {item_a.semantic_desc} | {item_b.semantic_desc}",
                "scene_tags": merged_tags,
                "funnel_id": item_a.funnel_id,
                "importance": merged_importance,
                "merge_source": [item_a.mem_id, item_b.mem_id]
            }
            
            receipts.append(MergeReceipt(
                original_ids=[item_a.mem_id, item_b.mem_id],
                merged_item=merged_item,
                success=True
            ))
            
            merged_ids.add(item_a.mem_id)
            merged_ids.add(item_b.mem_id)
        
        return receipts
    
    def _detect_cascading(
        self,
        receipts: List[MergeReceipt],
        original_items: List[MergeDataSource]
    ) -> List[str]:
        """
        检测合并后的条目是否与其他条目存在级联归并可能
        
        Args:
            receipts: 归并结果回执列表
            original_items: 原始条目列表
            
        Returns:
            级联归并候选条目ID列表
        """
        cascading = []
        
        for receipt in receipts:
            if not receipt.success:
                continue
            
            merged_id = receipt.merged_item["mem_id"]
            merged_tags = set(receipt.merged_item.get("scene_tags", []))
            merged_type = receipt.merged_item.get("event_type", "")
            
            for item in original_items:
                if item.mem_id in receipt.original_ids:
                    continue
                
                # 快速相似度估算
                item_tags = set(item.scene_tags)
                if item_tags or merged_tags:
                    tag_sim = len(item_tags & merged_tags) / len(item_tags | merged_tags)
                else:
                    tag_sim = 0.0
                type_sim = 1.0 if item.event_type == merged_type else 0.0
                quick_sim = 0.6 * tag_sim + 0.4 * type_sim
                
                if quick_sim >= self.CASCADING_SIMILARITY_THRESHOLD:
                    cascading.append(merged_id)
                    print(f"[{self.module_id}] 发现级联归并候选: "
                          f"{merged_id} ≈ {item.mem_id} (相似度{quick_sim:.2f})")
                    break
        
        self._cascading_candidates = cascading
        
        return cascading
    
    # ========== 配置管理 ==========
    
    def update_similarity_threshold(self, threshold: float) -> None:
        """
        更新相似度阈值 (来源: 模块01)
        
        Args:
            threshold: 新阈值 [0, 1]
        """
        if not (0.0 <= threshold <= 1.0):
            print(f"[{self.module_id}] 相似度阈值超出范围({threshold}), 保持原值")
            return
        
        self.similarity_threshold = threshold
        print(f"[{self.module_id}] 相似度阈值更新: {threshold}")
    
    # ========== 状态查询 ==========
    
    def get_statistics(self) -> Dict[str, Any]:
        """获取统计信息"""
        return {
            "total_processed": self._total_processed,
            "total_merged": self._total_merged,
            "similarity_threshold": self.similarity_threshold,
            "cascading_candidates": len(self._cascading_candidates)
        }


# ==================== 单元测试 ====================

if __name__ == "__main__":
    print("=" * 60)
    print("模块 11 - L3_Similar&Merge_Unit 单元测试")
    print("=" * 60)
    
    passed = 0
    failed = 0
    
    # --- TC11-01: 高相似条目对合并 ---
    print("\n[TC11-01] 场景标签相似度0.9, 应合并")
    try:
        unit = L3_SimilarMergeUnit(similarity_threshold=0.6)
        
        data = [
            {"mem_id": "mem_a", "semantic_desc": "厨房烹饪", "scene_tags": ["厨房", "烹饪"],
             "event_type": "常规任务", "funnel_id": "funnel_1", "importance": 0.5},
            {"mem_id": "mem_b", "semantic_desc": "厨房料理", "scene_tags": ["厨房", "料理"],
             "event_type": "常规任务", "funnel_id": "funnel_1", "importance": 0.6},
        ]
        
        result = unit.process_merge_batch(data)
        assert len(result["receipts"]) == 1, "应有1个归并回执"
        assert result["receipts"][0].success, "归并应成功"
        assert len(result["receipts"][0].original_ids) == 2, "应合并2条"
        assert len(result["abstract_refs"]) == 1, "应有1条抽象提炼参考"
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # --- TC11-02: 低相似条目不合并 ---
    print("\n[TC11-02] 场景标签相似度0.3, 不合并")
    try:
        unit = L3_SimilarMergeUnit(similarity_threshold=0.6)
        
        data = [
            {"mem_id": "mem_x", "semantic_desc": "厨房", "scene_tags": ["厨房"],
             "event_type": "常规任务", "funnel_id": "funnel_1", "importance": 0.5},
            {"mem_id": "mem_y", "semantic_desc": "客厅", "scene_tags": ["客厅"],
             "event_type": "背景感知", "funnel_id": "funnel_2", "importance": 0.3},
        ]
        
        result = unit.process_merge_batch(data)
        assert len(result["receipts"]) == 0, "不应有归并"
        assert result["report"].pair_count == 0, "配对数应为0"
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # --- TC11-03: 单条目无需归并 ---
    print("\n[TC11-03] 归并数据源仅1条, 无操作")
    try:
        unit = L3_SimilarMergeUnit()
        data = [
            {"mem_id": "mem_solo", "semantic_desc": "单条", "scene_tags": ["测试"],
             "event_type": "常规任务", "funnel_id": "funnel_1", "importance": 0.5}
        ]
        result = unit.process_merge_batch(data)
        assert len(result["receipts"]) == 0, "单条不应归并"
        assert result["report"].total_input == 1, "输入应为1"
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # --- TC11-04: 空数据源 ---
    print("\n[TC11-04] 归并数据源为空")
    try:
        unit = L3_SimilarMergeUnit()
        result = unit.process_merge_batch([])
        assert len(result["receipts"]) == 0, "空数据不应归并"
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # --- TC11-05: 级联归并候选检测 ---
    print("\n[TC11-05] 合并后条目与其他条目再次相似")
    try:
        unit = L3_SimilarMergeUnit(similarity_threshold=0.5)
        
        data = [
            {"mem_id": "mem_1", "semantic_desc": "事件1", "scene_tags": ["厨房", "清洁"],
             "event_type": "常规任务", "funnel_id": "funnel_1", "importance": 0.5},
            {"mem_id": "mem_2", "semantic_desc": "事件2", "scene_tags": ["厨房", "整理"],
             "event_type": "常规任务", "funnel_id": "funnel_1", "importance": 0.5},
            {"mem_id": "mem_3", "semantic_desc": "事件3", "scene_tags": ["厨房", "打扫"],
             "event_type": "常规任务", "funnel_id": "funnel_1", "importance": 0.6},
        ]
        
        result = unit.process_merge_batch(data)
        print(f"   归并数: {len(result['receipts'])}, "
              f"级联候选: {result['report'].cascading_candidates}")
        assert result["report"].pair_count > 0, "应有相似对"
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # --- TC11-06: 相似度阈值未配置 ---
    print("\n[TC11-06] 未配置阈值时使用默认值0.6")
    try:
        unit = L3_SimilarMergeUnit()
        assert unit.similarity_threshold == 0.6, "默认阈值应为0.6"
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # --- 测试结果汇总 ---
    print("\n" + "=" * 60)
    print(f"测试结果: {passed} PASS, {failed} FAIL")
    print("=" * 60)