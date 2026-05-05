#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
模块编号: 25
模块名称: Know_Item_Unit（通用知识规则条目结构化单元）
所属分区: 四、记忆数据实体载体
核心职责: 定义通用知识条目的标准数据结构，将抽象规则、操作流程、策略范式封装为结构化 KnowItem，支撑跨场景能力复用

依赖模块: 14（抽象提炼规则输入），49（唯一ID生成），53（冲突规则查询）
被依赖模块: 26（晋升判定参考），44（知识检索目标），53（仲裁规则源），06（跨层规则同步）
"""

from typing import Dict, List, Optional, Any
from dataclasses import dataclass, field
from enum import Enum
import time
import uuid


# ==================== 枚举定义 ====================

class RuleType(Enum):
    """规则类型"""
    PHYSICS = "物理规则"
    OPERATION = "操作流程"
    SAFETY = "安全规范"
    SOCIAL = "社交礼仪"
    STRATEGY = "策略范式"
    COMMON_SENSE = "基础常识"


class Domain(Enum):
    """所属领域"""
    HOME = "家庭"
    INDUSTRIAL = "工业"
    SOCIAL = "社交"
    TRANSPORT = "交通"
    MEDICAL = "医疗"
    GENERAL = "通用"


class RuleSource(Enum):
    """规则来源"""
    ABSTRACT_EXTRACT = "抽象提炼"
    DEMONSTRATION = "示教学习"
    USER_INPUT = "用户录入"
    SYSTEM_PRESET = "系统预置"
    EXTERNAL_IMPORT = "外部导入"


class KnowledgeStatus(Enum):
    """知识条目状态"""
    ACTIVE = "active"
    PENDING_VERIFY = "pending_verify"
    DEPRECATED = "deprecated"
    ARCHIVED = "archived"


# ==================== 标准数据结构定义 ====================

@dataclass
class KnowItem:
    """
    标准知识条目结构体
    
    这是 MLNF-Mem 系统中所有知识规则条目的统一数据格式
    """
    # 必填字段
    knowledge_id: str                          # 全局唯一知识标识
    rule_type: str                             # 规则类型
    condition: Dict[str, Any]                  # 前置条件 (IF 部分)
    conclusion: Dict[str, Any]                 # 结论或执行动作 (THEN 部分)
    confidence: float = 0.5                    # 置信度
    domain: str = "通用"                       # 所属领域
    source: str = "抽象提炼"                   # 来源
    
    # 优先级与安全
    priority: int = 3                          # 优先级 1-5
    safety_level: str = "非安全"               # 安全相关等级
    
    # 使用统计
    usage_count: int = 0                       # 使用次数
    success_rate: float = 0.0                  # 应用成功率
    
    # 关联与元数据
    related_knowledge_ids: List[str] = field(default_factory=list)
    create_time: float = field(default_factory=time.time)
    last_update_time: float = field(default_factory=time.time)
    last_used_time: float = 0.0
    edit_history: List[Dict[str, Any]] = field(default_factory=list)
    
    # 状态与版本
    status: str = "active"                     # 当前状态
    version: int = 1                           # 版本号


@dataclass
class AbstractRuleInput:
    """抽象提炼规则输入 (来自模块14)"""
    condition: str                             # IF 部分描述
    conclusion: str                            # THEN 部分描述
    source_mem_ids: List[str] = field(default_factory=list)
    confidence: float = 0.5
    importance: float = 0.5
    category: str = ""
    rule_type: str = "基础常识"


@dataclass
class ManualInput:
    """用户手动录入 (来自模块50)"""
    rule_description: str                      # 规则描述
    condition: Dict[str, Any]                  # 前置条件
    conclusion: Dict[str, Any]                 # 结论
    domain: str = "通用"
    priority: int = 3


@dataclass
class ValidationResult:
    """入库校验结果"""
    is_valid: bool
    know_item: Optional[KnowItem] = None
    error_code: Optional[str] = None
    error_detail: str = ""


@dataclass
class ConflictCheckResult:
    """冲突校验结果"""
    has_conflict: bool
    conflict_type: str = ""                    # 完全匹配 / 部分匹配 / 无冲突
    existing_knowledge_id: Optional[str] = None
    suggestion: str = ""                       # 建议处理方式


# ==================== 主类定义 ====================

class Know_Item_Unit:
    """
    通用知识规则条目结构化单元
    
    负责:
    1. 定义标准KnowItem数据结构
    2. 将抽象提炼规则、示教教学、用户录入封装为结构化KnowItem
    3. 执行入库前校验和重复规则检测
    4. 管理知识库的增删改查
    """
    
    # 知识库容量上限
    MAX_KNOWLEDGE_ITEMS = 10000
    
    # 重复规则判定相似度阈值
    DUPLICATE_SIMILARITY_THRESHOLD = 0.90
    
    def __init__(self):
        self.module_id = "25"
        self.module_name = "Know_Item_Unit"
        
        # 知识库: knowledge_id -> KnowItem
        self._knowledge_base: Dict[str, KnowItem] = {}
        
        # 规则指纹索引（用于快速去重）: fingerprint -> knowledge_id
        self._fingerprint_index: Dict[str, str] = {}
        
        # 统计
        self._total_created = 0
        self._total_updated = 0
        self._total_rejected = 0
        self._total_queries = 0
        
        print(f"[{self.module_id}] 知识规则条目结构化单元初始化完成")
    
    # ========== 抽象提炼规则入库 ==========
    
    def accept_abstract_rule(self, rule_input: AbstractRuleInput) -> ValidationResult:
        """
        接收来自14号模块的抽象提炼规则
        
        处理流程:
        1. 提取IF-THEN结构
        2. 生成唯一KnowledgeID
        3. 设置Source=抽象提炼
        4. 冲突校验后入库
        
        Args:
            rule_input: 抽象提炼规则
            
        Returns:
            校验结果
        """
        # 校验规则结构完整性
        if not rule_input.condition or not rule_input.conclusion:
            self._total_rejected += 1
            return ValidationResult(
                is_valid=False,
                error_code="RULE_STRUCTURE_INCOMPLETE",
                error_detail="规则的Condition或Conclusion为空"
            )
        
        # 检查重复
        fingerprint = self._generate_fingerprint(rule_input.condition, rule_input.conclusion)
        if fingerprint in self._fingerprint_index:
            existing_id = self._fingerprint_index[fingerprint]
            existing = self._knowledge_base.get(existing_id)
            if existing:
                # 更新已有规则的置信度
                existing.confidence = max(existing.confidence, rule_input.confidence)
                existing.last_update_time = time.time()
                self._total_updated += 1
                
                return ValidationResult(
                    is_valid=True,
                    know_item=existing,
                    error_code="DUPLICATE_UPDATED",
                    error_detail=f"规则已存在({existing_id}), 置信度已更新"
                )
        
        # 构建KnowItem
        knowledge_id = str(uuid.uuid4())
        now = time.time()
        
        # 将文本条件转换为结构化条件
        condition_dict = {
            "description": rule_input.condition,
            "source_mem_ids": rule_input.source_mem_ids,
            "category": rule_input.category
        }
        conclusion_dict = {
            "description": rule_input.conclusion,
            "action": rule_input.conclusion
        }
        
        item = KnowItem(
            knowledge_id=knowledge_id,
            rule_type=rule_input.rule_type,
            condition=condition_dict,
            conclusion=conclusion_dict,
            confidence=rule_input.confidence,
            domain=self._infer_domain(rule_input.category),
            source=RuleSource.ABSTRACT_EXTRACT.value,
            priority=self._calculate_priority(rule_input.importance),
            safety_level=self._infer_safety_level(rule_input.condition, rule_input.conclusion),
            create_time=now,
            last_update_time=now,
            status=KnowledgeStatus.ACTIVE.value
        )
        
        # 入库
        self._knowledge_base[knowledge_id] = item
        self._fingerprint_index[fingerprint] = knowledge_id
        self._total_created += 1
        
        print(f"[{self.module_id}] 抽象规则入库: {knowledge_id}, "
              f"置信度={rule_input.confidence:.2f}")
        
        return ValidationResult(is_valid=True, know_item=item)
    
    # ========== 用户手动录入 ==========
    
    def accept_manual_input(self, manual_input: ManualInput) -> ValidationResult:
        """
        接收用户手动录入的知识规则 (来源: 模块50)
        
        Args:
            manual_input: 手动录入的数据
            
        Returns:
            校验结果
        """
        # 校验
        if not manual_input.rule_description or not manual_input.condition or not manual_input.conclusion:
            self._total_rejected += 1
            return ValidationResult(
                is_valid=False,
                error_code="INCOMPLETE_INPUT",
                error_detail="规则描述、条件和结论不可为空"
            )
        
        # 校验优先级范围
        priority = max(1, min(5, manual_input.priority))
        
        # 构建
        knowledge_id = str(uuid.uuid4())
        now = time.time()
        
        item = KnowItem(
            knowledge_id=knowledge_id,
            rule_type=RuleType.OPERATION.value,
            condition=manual_input.condition,
            conclusion=manual_input.conclusion,
            confidence=0.7,
            domain=manual_input.domain,
            source=RuleSource.USER_INPUT.value,
            priority=priority,
            create_time=now,
            last_update_time=now,
            status=KnowledgeStatus.ACTIVE.value
        )
        
        self._knowledge_base[knowledge_id] = item
        self._total_created += 1
        
        fingerprint = self._generate_fingerprint_from_dict(
            manual_input.condition, manual_input.conclusion
        )
        self._fingerprint_index[fingerprint] = knowledge_id
        
        print(f"[{self.module_id}] 用户规则入库: {knowledge_id}")
        
        return ValidationResult(is_valid=True, know_item=item)
    
    # ========== 重复与冲突检测 ==========
    
    def check_conflict(self, new_item: KnowItem) -> ConflictCheckResult:
        """
        检查新规则与已有规则的冲突
        
        Args:
            new_item: 新知识条目
            
        Returns:
            冲突检查结果
        """
        fingerprint = self._generate_fingerprint_from_dict(
            new_item.condition, new_item.conclusion
        )
        
        # 完全匹配
        if fingerprint in self._fingerprint_index:
            existing_id = self._fingerprint_index[fingerprint]
            return ConflictCheckResult(
                has_conflict=True,
                conflict_type="完全匹配",
                existing_knowledge_id=existing_id,
                suggestion="更新已有规则的置信度和使用率，不创建新条目"
            )
        
        # 条件匹配但结论不同（部分冲突）
        for kid, item in self._knowledge_base.items():
            if item.knowledge_id == new_item.knowledge_id:
                continue
            
            condition_similarity = self._calculate_condition_similarity(
                new_item.condition, item.condition
            )
            
            if condition_similarity >= self.DUPLICATE_SIMILARITY_THRESHOLD:
                return ConflictCheckResult(
                    has_conflict=True,
                    conflict_type="部分匹配",
                    existing_knowledge_id=kid,
                    suggestion="条件高度相似但结论可能不同，需仲裁确认"
                )
        
        return ConflictCheckResult(has_conflict=False)
    
    def _calculate_condition_similarity(
        self, cond_a: Dict[str, Any], cond_b: Dict[str, Any]
    ) -> float:
        """
        计算两个条件的相似度（简化版）
        
        Args:
            cond_a: 条件A
            cond_b: 条件B
            
        Returns:
            相似度 [0, 1]
        """
        desc_a = cond_a.get("description", "")
        desc_b = cond_b.get("description", "")
        
        if not desc_a or not desc_b:
            return 0.0
        
        # 简化的Jaccard相似度
        words_a = set(desc_a.lower().split())
        words_b = set(desc_b.lower().split())
        
        if not words_a or not words_b:
            return 0.0
        
        intersection = words_a & words_b
        union = words_a | words_b
        
        return len(intersection) / len(union) if union else 0.0
    
    # ========== 查询 ==========
    
    def query_by_condition(
        self, conditions: Dict[str, Any], limit: int = 20
    ) -> List[KnowItem]:
        """
        条件查询知识库 (来源: 模块44)
        
        Args:
            conditions: 查询条件
            limit: 返回数量上限
            
        Returns:
            匹配的知识条目列表
        """
        self._total_queries += 1
        results = []
        
        for item in self._knowledge_base.values():
            if item.status != KnowledgeStatus.ACTIVE.value:
                continue
            
            # 简单的过滤匹配
            match = True
            if "domain" in conditions:
                if item.domain != conditions["domain"]:
                    match = False
            if "rule_type" in conditions:
                if item.rule_type != conditions["rule_type"]:
                    match = False
            if "min_confidence" in conditions:
                if item.confidence < conditions["min_confidence"]:
                    match = False
            
            if match:
                results.append(item)
                if len(results) >= limit:
                    break
        
        return results
    
    def get_by_id(self, knowledge_id: str) -> Optional[KnowItem]:
        """按ID获取知识条目"""
        return self._knowledge_base.get(knowledge_id)
    
    # ========== 使用统计更新 ==========
    
    def record_usage(self, knowledge_id: str, success: bool = True) -> None:
        """
        记录规则被使用的统计 (应用成功后调用)
        
        Args:
            knowledge_id: 知识条目ID
            success: 是否应用成功
        """
        if knowledge_id not in self._knowledge_base:
            return
        
        item = self._knowledge_base[knowledge_id]
        item.usage_count += 1
        item.last_used_time = time.time()
        
        # 更新成功率
        if item.usage_count > 0:
            prev_successes = item.success_rate * (item.usage_count - 1)
            new_successes = prev_successes + (1.0 if success else 0.0)
            item.success_rate = new_successes / item.usage_count
    
    # ========== 辅助方法 ==========
    
    def _generate_fingerprint(self, condition: str, conclusion: str) -> str:
        """基于文本生成规则指纹"""
        return f"{condition[:100]}|{conclusion[:100]}"
    
    def _generate_fingerprint_from_dict(
        self, condition: Dict[str, Any], conclusion: Dict[str, Any]
    ) -> str:
        """基于字典生成规则指纹"""
        cond_str = condition.get("description", "")
        concl_str = conclusion.get("description", "")
        return f"{cond_str[:100]}|{concl_str[:100]}"
    
    def _infer_domain(self, category: str) -> str:
        """根据类别推断所属领域"""
        domain_map = {
            "厨房": Domain.HOME.value,
            "客厅": Domain.HOME.value,
            "工业": Domain.INDUSTRIAL.value,
            "社交": Domain.SOCIAL.value,
        }
        return domain_map.get(category, Domain.GENERAL.value)
    
    def _calculate_priority(self, importance: float) -> int:
        """根据重要度计算优先级"""
        if importance >= 0.8:
            return 5
        elif importance >= 0.6:
            return 4
        elif importance >= 0.4:
            return 3
        elif importance >= 0.2:
            return 2
        else:
            return 1
    
    def _infer_safety_level(self, condition: str, conclusion: str) -> str:
        """自动推断安全相关等级"""
        combined = (condition + " " + conclusion).lower()
        safety_keywords = ["安全", "危险", "受伤", "禁止", "必须", "紧急"]
        
        if any(kw in combined for kw in safety_keywords):
            return "关键安全"
        
        return "非安全"
    
    # ========== 容量管理 ==========
    
    def is_near_capacity(self) -> bool:
        """检查是否接近容量上限"""
        return len(self._knowledge_base) >= self.MAX_KNOWLEDGE_ITEMS * 0.9
    
    def archive_low_value_rules(self, count: int) -> int:
        """
        归档低价值规则
        
        Args:
            count: 目标归档数量
            
        Returns:
            实际归档数量
        """
        # 按优先级+使用率排序
        candidates = sorted(
            [item for item in self._knowledge_base.values()
             if item.status == KnowledgeStatus.ACTIVE.value],
            key=lambda x: (x.priority, x.usage_count, x.success_rate)
        )
        
        archived = 0
        for item in candidates[:count]:
            item.status = KnowledgeStatus.ARCHIVED.value
            archived += 1
        
        if archived > 0:
            print(f"[{self.module_id}] 归档低价值规则: {archived}条")
        
        return archived
    
    # ========== 状态查询 ==========
    
    def get_knowledge_count(self) -> int:
        """获取知识库条目总数"""
        return len(self._knowledge_base)
    
    def get_statistics(self) -> Dict[str, Any]:
        """获取统计信息"""
        active_count = sum(
            1 for item in self._knowledge_base.values()
            if item.status == KnowledgeStatus.ACTIVE.value
        )
        return {
            "total_knowledge": len(self._knowledge_base),
            "active_knowledge": active_count,
            "total_created": self._total_created,
            "total_updated": self._total_updated,
            "total_rejected": self._total_rejected,
            "total_queries": self._total_queries,
            "capacity_usage": len(self._knowledge_base) / self.MAX_KNOWLEDGE_ITEMS
        }


# ==================== 单元测试 ====================

if __name__ == "__main__":
    print("=" * 60)
    print("模块 25 - Know_Item_Unit 单元测试")
    print("=" * 60)
    
    passed = 0
    failed = 0
    
    # TC25-01: 接受抽象提炼规则
    print("\n[TC25-01] 14号推送规则: IF 易碎 AND 掉落 THEN 破碎")
    try:
        unit = Know_Item_Unit()
        rule_input = AbstractRuleInput(
            condition="物体易碎 AND 掉落",
            conclusion="破碎",
            confidence=0.85,
            importance=0.8,
            category="厨房",
            rule_type="物理规则"
        )
        result = unit.accept_abstract_rule(rule_input)
        assert result.is_valid, f"应有效, 错误={result.error_detail}"
        assert result.know_item is not None, "应返回KnowItem"
        assert result.know_item.source == "抽象提炼"
        assert result.know_item.rule_type == "物理规则"
        assert result.know_item.confidence == 0.85
        print(f"   知识ID: {result.know_item.knowledge_id[:8]}...")
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC25-02: 重复规则更新置信度
    print("\n[TC25-02] 重复规则, 更新置信度不创建新条目")
    try:
        unit = Know_Item_Unit()
        rule1 = AbstractRuleInput(
            condition="物体易碎 AND 掉落",
            conclusion="破碎",
            confidence=0.7
        )
        r1 = unit.accept_abstract_rule(rule1)
        assert r1.know_item.confidence == 0.7
        
        # 重复规则
        rule2 = AbstractRuleInput(
            condition="物体易碎 AND 掉落",
            conclusion="破碎",
            confidence=0.9
        )
        r2 = unit.accept_abstract_rule(rule2)
        assert r2.is_valid, "应仍成功"
        assert r2.error_code == "DUPLICATE_UPDATED", "应为重复更新"
        assert r2.know_item.confidence == 0.9, "置信度应更新为更高值"
        assert unit.get_knowledge_count() == 1, "条目数应保持1"
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC25-03: 规则结构不完整拒绝
    print("\n[TC25-03] Condition为空, 拒绝入库")
    try:
        unit = Know_Item_Unit()
        rule_input = AbstractRuleInput(
            condition="",
            conclusion="破碎",
            confidence=0.5
        )
        result = unit.accept_abstract_rule(rule_input)
        assert not result.is_valid, "应拒绝"
        assert result.error_code == "RULE_STRUCTURE_INCOMPLETE"
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC25-04: 用户手动录入
    print("\n[TC25-04] 用户手动录入知识规则")
    try:
        unit = Know_Item_Unit()
        manual = ManualInput(
            rule_description="安全规则: 水温不超过45度",
            condition={"type": "温度", "operator": ">", "value": 45},
            conclusion={"action": "停止加热", "alert": "水温过高"},
            domain="家庭",
            priority=5
        )
        result = unit.accept_manual_input(manual)
        assert result.is_valid, f"应成功, 错误={result.error_detail}"
        assert result.know_item is not None
        assert result.know_item.source == "用户录入"
        assert result.know_item.priority == 5
        print(f"   知识ID: {result.know_item.knowledge_id[:8]}...")
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC25-05: 冲突检测 - 完全匹配
    print("\n[TC25-05] 完全匹配的规则, 检测到冲突")
    try:
        unit = Know_Item_Unit()
        rule = AbstractRuleInput(
            condition="高温物体",
            conclusion="禁止直接接触",
            confidence=0.8
        )
        result = unit.accept_abstract_rule(rule)
        assert result.is_valid
        
        # 检查同一条目与自己不会冲突, 所以需要创建另一个新条目
        new_item = KnowItem(
            knowledge_id="test_new",
            rule_type="安全规范",
            condition={"description": "高温物体"},
            conclusion={"description": "禁止直接接触"}
        )
        conflict = unit.check_conflict(new_item)
        assert conflict.has_conflict, "应检测到冲突"
        assert conflict.conflict_type == "完全匹配", "应为完全匹配"
        print(f"   冲突类型: {conflict.conflict_type}")
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC25-06: 条件查询
    print("\n[TC25-06] 按领域查询知识库")
    try:
        unit = Know_Item_Unit()
        # 入库一条
        rule = AbstractRuleInput(
            condition="厨房安全",
            conclusion="注意防火",
            confidence=0.9,
            category="厨房",
            rule_type="安全规范"
        )
        unit.accept_abstract_rule(rule)
        
        results = unit.query_by_condition({"domain": "家庭"})
        assert len(results) >= 1, "应匹配到条目"
        print(f"   查询结果: {len(results)}条")
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC25-07: 使用统计更新
    print("\n[TC25-07] 记录规则使用, 更新成功率和次数")
    try:
        unit = Know_Item_Unit()
        rule = AbstractRuleInput(
            condition="测试规则",
            conclusion="测试结论",
            confidence=0.7
        )
        result = unit.accept_abstract_rule(rule)
        kid = result.know_item.knowledge_id
        
        # 模拟使用
        unit.record_usage(kid, success=True)
        unit.record_usage(kid, success=True)
        unit.record_usage(kid, success=False)
        
        item = unit.get_by_id(kid)
        assert item.usage_count == 3, f"使用次数应为3, 实际={item.usage_count}"
        assert abs(item.success_rate - 2/3) < 0.01, f"成功率应为0.667, 实际={item.success_rate:.3f}"
        print(f"   使用{item.usage_count}次, 成功率={item.success_rate:.3f}")
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC25-08: 归档低价值规则
    print("\n[TC25-08] 归档低优先级低使用率规则")
    try:
        unit = Know_Item_Unit()
        for i in range(5):
            rule = AbstractRuleInput(
                condition=f"低价值规则{i}",
                conclusion="结论",
                confidence=0.3,
                importance=0.1
            )
            unit.accept_abstract_rule(rule)
        
        count = unit.archive_low_value_rules(2)
        assert count == 2, f"应归档2条, 实际={count}"
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC25-09: 用户录入格式错误
    print("\n[TC25-09] 用户录入缺少必填字段, 拒绝")
    try:
        unit = Know_Item_Unit()
        manual = ManualInput(
            rule_description="",
            condition={},
            conclusion={}
        )
        result = unit.accept_manual_input(manual)
        assert not result.is_valid, "应拒绝"
        assert result.error_code == "INCOMPLETE_INPUT"
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC25-10: 容量临检
    print("\n[TC25-10] 容量预警检查")
    try:
        unit = Know_Item_Unit()
        assert not unit.is_near_capacity(), "空库不应接近容量上限"
        print(f"   当前容量: {unit.get_knowledge_count()}/{unit.MAX_KNOWLEDGE_ITEMS}")
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    print(f"\n测试结果: {passed} PASS, {failed} FAIL")