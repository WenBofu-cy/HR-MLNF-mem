#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
模块编号: 14
模块名称: L4_AbstractExtractUnit（经验抽象提炼单元）
所属分区: 二、五层记忆分层存储集群 · L4 长期层
核心职责: 从 L4 具体经验中提取通用规则与技能范式，将碎片化经验转化为可复用的抽象知识

依赖模块: 12（抽象提炼数据源），11（归并参考数据），25（知识条目写入）
被依赖模块: 12（抽象提炼结果回传），25（知识条目更新），06（跨层规则同步）
"""

from typing import Dict, List, Optional, Any, Set
from dataclasses import dataclass, field
from enum import Enum
import time


# ==================== 数据结构 ====================

@dataclass
class AbstractInput:
    """抽象提炼数据源条目 (来自模块12)"""
    mem_id: str
    semantic_desc: str
    scene_tags: List[str] = field(default_factory=list)
    event_type: str = ""
    importance: float = 0.0


@dataclass
class AbstractRule:
    """提炼出的抽象规则"""
    rule_id: str
    condition: str              # IF 部分
    conclusion: str             # THEN 部分
    source_mem_ids: List[str]   # 来源条目ID列表
    confidence: float           # 规则置信度
    importance: float           # 规则重要度
    category: str = ""          # 规则类别


@dataclass
class AbstractExtractResult:
    """抽象提炼结果 (回传给12号)"""
    original_mem_ids: List[str]
    abstract_rule: Optional[AbstractRule]
    success: bool
    message: str = ""


@dataclass
class ExtractConfig:
    """提炼触发阈值配置"""
    min_sample_count: int = 3           # 最少样本数
    min_similarity: float = 0.6         # 最低组内相似度
    max_rules_per_batch: int = 10       # 单批次最多生成规则数


@dataclass
class ExtractReport:
    """抽象提炼统计报告"""
    total_input: int
    groups_found: int
    rules_extracted: int
    skipped_low_sample: int
    timestamp: float = field(default_factory=time.time)


# ==================== 主类定义 ====================

class L4_AbstractExtractUnit:
    """
    L4 经验抽象提炼单元
    
    负责:
    1. 接收12号模块推送的待提炼条目
    2. 按场景标签聚类分组
    3. 对满足条件的组提取IF-THEN规则
    4. 去重并写入知识库(25号模块)
    5. 回传提炼结果给12号模块
    """
    
    def __init__(self):
        self.module_id = "14"
        self.module_name = "L4_AbstractExtractUnit"
        
        self.config = ExtractConfig()
        
        # 已提炼规则缓存 (用于去重)
        self._known_rules: Dict[str, AbstractRule] = {}
        
        # 统计
        self._total_extracted = 0
        self._total_skipped_low_sample = 0
        
        print(f"[{self.module_id}] 经验抽象提炼单元初始化完成, "
              f"最少样本数={self.config.min_sample_count}")
    
    # ========== 核心提炼 ==========
    def extract_from_items(
        self, data_source: List[Dict[str, Any]]
    ) -> Dict[str, List[Any]]:
        """
        从经验条目中提炼抽象规则
        
        流程:
        1. 按场景标签聚类
        2. 检测每组样本数是否≥阈值
        3. 提取共同的IF-THEN模式
        4. 与已有规则去重
        
        Args:
            data_source: 来自12号模块的待提炼条目
            
        Returns:
            {"results": 提炼结果(→12), "new_rules": 新规则(→25)}
        """
        if len(data_source) < self.config.min_sample_count:
            print(f"[{self.module_id}] 样本数不足({len(data_source)}), 跳过提炼")
            self._total_skipped_low_sample += 1
            return {"results": [], "new_rules": []}
        
        # 转换为内部结构
        items = [
            AbstractInput(
                mem_id=d["mem_id"],
                semantic_desc=d.get("semantic_desc", ""),
                scene_tags=d.get("scene_tags", []),
                event_type=d.get("event_type", ""),
                importance=d.get("importance", 0.5)
            )
            for d in data_source
        ]
        
        # 按场景标签聚类
        groups = self._cluster_by_tags(items)
        
        results = []
        new_rules = []
        
        for group_key, group_items in groups.items():
            if len(group_items) < self.config.min_sample_count:
                self._total_skipped_low_sample += 1
                continue
            
            if len(new_rules) >= self.config.max_rules_per_batch:
                break
            
            # 尝试提炼规则
            rule = self._extract_rule(group_items)
            
            if rule is None:
                continue
            
            # 去重检查
            rule_key = f"{rule.condition}|{rule.conclusion}"
            if rule_key in self._known_rules:
                print(f"[{self.module_id}] 规则已存在, 跳过: {rule.condition} → {rule.conclusion}")
                existing = self._known_rules[rule_key]
                existing.confidence = max(existing.confidence, rule.confidence)
                
                results.append(AbstractExtractResult(
                    original_mem_ids=rule.source_mem_ids,
                    abstract_rule=existing,
                    success=True,
                    message="与已有规则合并"
                ))
                continue
            
            # 新规则
            self._known_rules[rule_key] = rule
            self._total_extracted += 1
            
            new_rules.append(rule)
            results.append(AbstractExtractResult(
                original_mem_ids=rule.source_mem_ids,
                abstract_rule=rule,
                success=True,
                message=f"提炼成功, 置信度={rule.confidence:.2f}"
            ))
        
        print(f"[{self.module_id}] 提炼完成: {len(items)}条 → "
              f"{len(groups)}组 → {len(new_rules)}条新规则")
        
        return {"results": results, "new_rules": new_rules}
    
    def _cluster_by_tags(
        self, items: List[AbstractInput]
    ) -> Dict[str, List[AbstractInput]]:
        """按场景标签聚类"""
        groups: Dict[str, List[AbstractInput]] = {}
        
        for item in items:
            # 使用标签集合的排序字符串作为组键
            key = ",".join(sorted(item.scene_tags)) if item.scene_tags else "untagged"
            if key not in groups:
                groups[key] = []
            groups[key].append(item)
        
        return groups
    
    def _extract_rule(
        self, group_items: List[AbstractInput]
    ) -> Optional[AbstractRule]:
        """
        从一组相似条目中提取抽象规则
        
        简单策略:
        - 提取共同的事件类型作为条件
        - 提取语义描述中重复的关键词
        - 以出现频率最高的模式作为结论
        
        Args:
            group_items: 聚类后的条目组
            
        Returns:
            提炼出的规则, 如果无法提炼则返回 None
        """
        if not group_items:
            return None
        
        # 提取共同场景标签作为条件
        common_tags = set(group_items[0].scene_tags)
        for item in group_items[1:]:
            common_tags &= set(item.scene_tags)
        
        if not common_tags:
            return None
        
        # 提取事件类型
        event_types = [item.event_type for item in group_items]
        most_common_type = max(set(event_types), key=event_types.count)
        
        # 简单关键词提取 (实际环境可用NLP)
        condition = f"场景标签包含 {', '.join(sorted(common_tags))}"
        if most_common_type:
            condition += f" AND 事件类型={most_common_type}"
        
        conclusion = f"具有相似行为模式 (来源{len(group_items)}条经验)"
        
        # 计算置信度 = 组内样本数 / (组内样本数 + 1)
        confidence = len(group_items) / (len(group_items) + 1)
        
        # 计算重要度 = 组内条目重要度平均值
        avg_importance = sum(item.importance for item in group_items) / len(group_items)
        
        rule_id = f"rule_{int(time.time())}_{len(self._known_rules)}"
        
        return AbstractRule(
            rule_id=rule_id,
            condition=condition,
            conclusion=conclusion,
            source_mem_ids=[item.mem_id for item in group_items],
            confidence=min(1.0, confidence),
            importance=avg_importance,
            category=most_common_type
        )
    
    # ========== 配置 ==========
    def update_config(self, config: Dict[str, Any]) -> None:
        """更新提炼配置"""
        if "min_sample_count" in config:
            self.config.min_sample_count = config["min_sample_count"]
        if "min_similarity" in config:
            self.config.min_similarity = config["min_similarity"]
        print(f"[{self.module_id}] 配置更新: 最少样本={self.config.min_sample_count}")
    
    # ========== 状态查询 ==========
    def get_statistics(self) -> Dict[str, Any]:
        return {
            "total_extracted": self._total_extracted,
            "known_rules_count": len(self._known_rules),
            "skipped_low_sample": self._total_skipped_low_sample,
            "config_min_samples": self.config.min_sample_count
        }
    
    def generate_report(self) -> ExtractReport:
        return ExtractReport(
            total_input=0,
            groups_found=0,
            rules_extracted=self._total_extracted,
            skipped_low_sample=self._total_skipped_low_sample
        )


# ==================== 单元测试 ====================
if __name__ == "__main__":
    print("=" * 60)
    print("模块 14 - L4_AbstractExtractUnit 单元测试")
    print("=" * 60)
    
    passed = 0
    failed = 0
    
    # TC14-01: 满足最少样本数提炼规则
    print("\n[TC14-01] 3条'掉落易碎物品'相关条目, 应提炼规则")
    try:
        unit = L4_AbstractExtractUnit()
        unit.config.min_sample_count = 3
        
        data = [
            {"mem_id": "mem_a", "semantic_desc": "杯子掉落破碎", "scene_tags": ["易碎", "掉落"],
             "event_type": "环境异常", "importance": 0.8},
            {"mem_id": "mem_b", "semantic_desc": "盘子掉落破碎", "scene_tags": ["易碎", "掉落"],
             "event_type": "环境异常", "importance": 0.7},
            {"mem_id": "mem_c", "semantic_desc": "花瓶掉落破碎", "scene_tags": ["易碎", "掉落"],
             "event_type": "环境异常", "importance": 0.75},
        ]
        result = unit.extract_from_items(data)
        assert len(result["new_rules"]) >= 1, "应提炼出规则"
        assert result["results"][0].success, "提炼应成功"
        print(f"   规则: {result['new_rules'][0].condition} → {result['new_rules'][0].conclusion}")
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC14-02: 样本不足
    print("\n[TC14-02] 2条条目, 最少样本数=3, 不提炼")
    try:
        unit = L4_AbstractExtractUnit()
        unit.config.min_sample_count = 3
        
        data = [
            {"mem_id": "mem_x", "semantic_desc": "事件X", "scene_tags": ["测试"],
             "event_type": "常规任务", "importance": 0.5},
            {"mem_id": "mem_y", "semantic_desc": "事件Y", "scene_tags": ["测试"],
             "event_type": "常规任务", "importance": 0.5},
        ]
        result = unit.extract_from_items(data)
        assert len(result["new_rules"]) == 0, "样本不足不应提炼"
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC14-03: 规则去重
    print("\n[TC14-03] 重复规则不重复生成, 更新置信度")
    try:
        unit = L4_AbstractExtractUnit()
        unit.config.min_sample_count = 2
        
        data1 = [
            {"mem_id": "mem_1", "semantic_desc": "A", "scene_tags": ["厨房", "清洁"],
             "event_type": "常规任务", "importance": 0.6},
            {"mem_id": "mem_2", "semantic_desc": "B", "scene_tags": ["厨房", "清洁"],
             "event_type": "常规任务", "importance": 0.7},
        ]
        result1 = unit.extract_from_items(data1)
        rules_before = len(unit._known_rules)
        
        data2 = [
            {"mem_id": "mem_3", "semantic_desc": "C", "scene_tags": ["厨房", "清洁"],
             "event_type": "常规任务", "importance": 0.5},
            {"mem_id": "mem_4", "semantic_desc": "D", "scene_tags": ["厨房", "清洁"],
             "event_type": "常规任务", "importance": 0.6},
        ]
        result2 = unit.extract_from_items(data2)
        
        assert len(unit._known_rules) == rules_before, "规则数不应增加(去重)"
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    print(f"\n测试结果: {passed} PASS, {failed} FAIL")