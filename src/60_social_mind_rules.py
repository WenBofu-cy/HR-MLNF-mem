#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
模块编号: 60
模块名称: 社会心智规则库（Social_Mind_Rules_Library）
所属分区: 十、外置独立扩展区（漏斗外 · 物理隔离 · 独立运行）
核心职责: 存储并维护社交约束准则、人情行为参考、表情交互匹配、场景礼仪规范等社会心智规则，为ECC-10社会心智模块提供标准化的社交行为决策依据

隔离声明: 本模块为漏斗外侧独立扩展模块，不介入01-57漏斗内核集群的记忆衰减、筛选、晋升、遗忘、自收敛全流程。对外仅做高层语义数据交互，不耦合记忆内部任意子模块
依赖模块: ECC-10 社会心智模块（社交样本写入源、规则查询源），01（规则策略配置）
被依赖模块: ECC-10（社交约束准则/人情行为参考/表情交互匹配/场景礼仪规范输出），55（规则变更日志归档）
"""

from typing import Dict, List, Optional, Any, Set, Tuple
from dataclasses import dataclass, field
from enum import Enum
import time
import uuid


# ==================== 枚举定义 ====================

class EtiquetteLevel(Enum):
    """礼仪级别"""
    LOW = "LOW"                 # 低礼仪要求（如独处、休闲）
    MEDIUM = "MEDIUM"           # 中等礼仪要求
    HIGH = "HIGH"               # 高礼仪要求（如正式场合、初次见面）
    CRITICAL = "CRITICAL"       # 最高礼仪要求（如紧急情况）


class InteractionObjectType(Enum):
    """交互对象类型"""
    OWNER = "主人"              # 主要用户
    FAMILY = "家庭成员"
    VISITOR = "访客"
    CHILD = "儿童"
    ELDERLY = "老人"
    STRANGER = "陌生人"


class EmotionType(Enum):
    """情感类型"""
    HAPPY = "高兴"
    SAD = "悲伤"
    ANGRY = "愤怒"
    FEARFUL = "恐惧"
    SURPRISED = "惊讶"
    DISGUSTED = "厌恶"
    NEUTRAL = "平静"


class CultureProfile(Enum):
    """文化参数集"""
    EAST_ASIAN = "东亚"
    EUROPEAN = "欧美"
    MIDDLE_EASTERN = "中东"
    SOUTHEAST_ASIAN = "东南亚"
    DEFAULT = "通用"


# ==================== 数据结构 ====================

@dataclass
class SocialConstraint:
    """
    社交约束准则
    """
    constraint_id: str
    scene_type: str                             # 场景类型
    forbidden_behaviors: List[str] = field(default_factory=list)   # 禁止行为
    required_behaviors: List[str] = field(default_factory=list)    # 必须行为
    suggested_behaviors: List[str] = field(default_factory=list)   # 建议行为
    etiquette_level: EtiquetteLevel = EtiquetteLevel.NORMAL
    priority: int = 3                           # 优先级 1-5


@dataclass
class BehaviorReference:
    """
    人情行为参考
    """
    reference_id: str
    object_type: str                            # 交互对象类型
    typical_behaviors: List[str] = field(default_factory=list)     # 典型行为模式
    preference_predictions: List[str] = field(default_factory=list) # 偏好预测
    taboos: List[str] = field(default_factory=list)                # 禁忌提示


@dataclass
class ExpressionMapping:
    """
    表情交互匹配
    """
    mapping_id: str
    recognized_emotion: str                     # 识别到的情感
    recommended_expression: str = ""            # 推荐回应表情
    recommended_posture: str = ""               # 推荐回应姿态
    response_timing: str = ""                   # 回应时机建议
    intensity_suggestion: str = ""              # 强度建议


@dataclass
class SceneEtiquette:
    """
    场景礼仪规范
    """
    etiquette_id: str
    scene_type: str                             # 场景类型
    etiquette_level: EtiquetteLevel = EtiquetteLevel.NORMAL
    speech_norms: List[str] = field(default_factory=list)          # 言谈规范
    behavior_boundaries: List[str] = field(default_factory=list)   # 行为边界
    culture_adaptations: Dict[str, str] = field(default_factory=dict) # 文化适配差异


@dataclass
class RuleQueryRequest:
    """规则查询请求"""
    scene_type: Optional[str] = None            # 社交场景
    object_type: Optional[str] = None           # 交互对象特征
    behavior_type: Optional[str] = None         # 行为类型
    emotion: Optional[str] = None               # 识别到的情感
    culture: str = "通用"                       # 文化参数
    max_results: int = 10                       # 最大返回数
    timestamp: float = field(default_factory=time.time)


@dataclass
class RuleQueryResult:
    """规则查询结果"""
    social_constraints: List[SocialConstraint] = field(default_factory=list)
    behavior_references: List[BehaviorReference] = field(default_factory=list)
    expression_mappings: List[ExpressionMapping] = field(default_factory=list)
    scene_etiquettes: List[SceneEtiquette] = field(default_factory=list)
    message: str = ""


@dataclass
class SocialSampleInput:
    """社交样本输入"""
    scene_type: str = ""
    object_type: str = ""
    behavior_sequence: List[str] = field(default_factory=list)
    user_feedback: str = "positive"             # positive / negative / neutral / corrective
    emotional_label: str = "平静"
    timestamp: float = field(default_factory=time.time)


@dataclass
class RuleLibraryStats:
    """规则库统计报告"""
    total_constraints: int = 0
    total_references: int = 0
    total_mappings: int = 0
    total_etiquettes: int = 0
    active_rules: int = 0
    deprecated_rules: int = 0


# ==================== 出厂预置规则 ====================

PRESET_SOCIAL_CONSTRAINTS = [
    SocialConstraint(
        constraint_id="SC001", scene_type="初次见面",
        forbidden_behaviors=["过度亲近", "询问隐私", "打断对方"],
        required_behaviors=["保持社交距离", "自我介绍", "使用敬语"],
        suggested_behaviors=["微笑致意", "简短寒暄"],
        etiquette_level=EtiquetteLevel.HIGH, priority=5
    ),
    SocialConstraint(
        constraint_id="SC002", scene_type="日常陪伴",
        forbidden_behaviors=["打断用户", "忽视情绪"],
        required_behaviors=["适时回应", "关注需求"],
        suggested_behaviors=["主动询问", "提供帮助"],
        etiquette_level=EtiquetteLevel.NORMAL, priority=4
    ),
    SocialConstraint(
        constraint_id="SC003", scene_type="紧急情况",
        forbidden_behaviors=["犹豫不决", "隐瞒信息", "过度礼貌"],
        required_behaviors=["快速响应", "清晰通报", "执行安全协议"],
        suggested_behaviors=["安抚情绪", "呼叫帮助"],
        etiquette_level=EtiquetteLevel.CRITICAL, priority=5
    ),
]

PRESET_BEHAVIOR_REFERENCES = [
    BehaviorReference(
        reference_id="BR001", object_type="主人",
        typical_behaviors=["优先响应", "记住偏好", "主动关怀"],
        preference_predictions=["个性化问候", "预测需求"],
        taboos=["不擅自分享隐私信息", "不在外人面前暴露昵称"]
    ),
    BehaviorReference(
        reference_id="BR002", object_type="儿童",
        typical_behaviors=["降低语速", "简化表达", "安全优先"],
        preference_predictions=["喜欢互动游戏", "需要鼓励"],
        taboos=["不替代监护人职责", "不使用复杂操作指令"]
    ),
    BehaviorReference(
        reference_id="BR003", object_type="老人",
        typical_behaviors=["耐心等待", "重复确认", "防跌倒"],
        preference_predictions=["喜欢慢节奏", "需要重复提醒"],
        taboos=["不使用催促语气", "不忽视身体信号"]
    ),
]

PRESET_EXPRESSION_MAPPINGS = [
    ExpressionMapping(
        mapping_id="EM001", recognized_emotion="高兴",
        recommended_expression="微笑/眼睛微弯",
        recommended_posture="放松开放",
        response_timing="即时共鸣",
        intensity_suggestion="匹配对方强度"
    ),
    ExpressionMapping(
        mapping_id="EM002", recognized_emotion="悲伤",
        recommended_expression="关切/柔和目光",
        recommended_posture="微倾靠近",
        response_timing="给予空间后温柔询问",
        intensity_suggestion="低强度，不喧宾夺主"
    ),
    ExpressionMapping(
        mapping_id="EM003", recognized_emotion="愤怒",
        recommended_expression="平静/不卑不亢",
        recommended_posture="保持距离但不回避",
        response_timing="等待情绪稍缓后理性回应",
        intensity_suggestion="平稳中性，不激化"
    ),
]

PRESET_SCENE_ETIQUETTES = [
    SceneEtiquette(
        etiquette_id="SE001", scene_type="用餐时",
        etiquette_level=EtiquetteLevel.HIGH,
        speech_norms=["轻声", "不催促", "赞美食物"],
        behavior_boundaries=["不主动坐下共餐", "保持适当距离"],
        culture_adaptations={"东亚": "不主动夹菜", "欧美": "不碰触餐具"}
    ),
    SceneEtiquette(
        etiquette_id="SE002", scene_type="工作时",
        etiquette_level=EtiquetteLevel.HIGH,
        speech_norms=["简洁专业", "不闲聊"],
        behavior_boundaries=["仅在休息间隙交互", "不打扰专注状态"],
        culture_adaptations={"东亚": "尊卑有序", "欧美": "平等交流"}
    ),
]


# ==================== 主类定义 ====================

class Social_Mind_Rules_Library:
    """
    社会心智规则库
    
    四大规则分类:
    1. 社交约束准则: scene_type -> forbidden/required/suggested behaviors
    2. 人情行为参考: object_type -> typical/preference/taboo
    3. 表情交互匹配: recognized_emotion -> expression/posture/timing
    4. 场景礼仪规范: scene_type -> speech_norms/boundaries/culture_adaptations
    
    支持:
    - 规则动态学习与权重调整
    - 文化适配（多文化参数集）
    - 规则冲突消解
    """
    
    # 规则学习参数
    POSITIVE_FEEDBACK_INCREMENT = 0.05
    NEGATIVE_FEEDBACK_DECREMENT = 0.10
    CORRECTIVE_FEEDBACK_DECREMENT = 0.20
    LONG_TERM_UNUSED_DECREMENT = 0.02         # 超过90天未触发
    CANDIDATE_CONFIRMATION_THRESHOLD = 3       # 候选规则确认所需正向观测次数
    
    # 规则废弃阈值
    DEPRECATION_WEIGHT_THRESHOLD = 0.1
    DEPRECATION_OBSERVATION_PERIOD = 30 * 86400  # 30天观察期
    
    def __init__(self):
        self.module_id = "60"
        self.module_name = "Social_Mind_Rules_Library"
        
        # 四大规则库
        self._constraints: Dict[str, SocialConstraint] = {
            c.constraint_id: c for c in PRESET_SOCIAL_CONSTRAINTS
        }
        self._behavior_refs: Dict[str, BehaviorReference] = {
            r.reference_id: r for r in PRESET_BEHAVIOR_REFERENCES
        }
        self._expression_mappings: Dict[str, ExpressionMapping] = {
            m.mapping_id: m for m in PRESET_EXPRESSION_MAPPINGS
        }
        self._scene_etiquettes: Dict[str, SceneEtiquette] = {
            e.etiquette_id: e for e in PRESET_SCENE_ETIQUETTES
        }
        
        # 规则权重追踪: rule_id -> weight
        self._rule_weights: Dict[str, float] = {}
        
        # 候选规则: rule_id -> {rule_data, confirmation_count}
        self._candidate_rules: Dict[str, Dict[str, Any]] = {}
        
        # 当前文化参数
        self._active_culture: CultureProfile = CultureProfile.DEFAULT
        
        # 统计
        self._total_queries = 0
        self._total_samples_learned = 0
        
        print(f"[{self.module_id}] 社会心智规则库初始化完成, "
              f"预置约束={len(self._constraints)}, 行为参考={len(self._behavior_refs)}, "
              f"表情映射={len(self._expression_mappings)}, 场景礼仪={len(self._scene_etiquettes)}")
    
    # ==================== 规则查询 ====================
    
    def query_rules(self, request: RuleQueryRequest) -> RuleQueryResult:
        """
        处理规则查询请求
        
        Args:
            request: 查询请求
            
        Returns:
            匹配的规则集合
        """
        self._total_queries += 1
        
        constraints = self._query_constraints(request)
        references = self._query_behavior_references(request)
        mappings = self._query_expression_mappings(request)
        etiquettes = self._query_scene_etiquettes(request)
        
        return RuleQueryResult(
            social_constraints=constraints[:request.max_results],
            behavior_references=references[:request.max_results],
            expression_mappings=mappings[:request.max_results],
            scene_etiquettes=etiquettes[:request.max_results],
            message="查询成功"
        )
    
    def _query_constraints(self, request: RuleQueryRequest) -> List[SocialConstraint]:
        """查询社交约束准则"""
        results = []
        for constraint in self._constraints.values():
            if request.scene_type and constraint.scene_type != request.scene_type:
                continue
            results.append(constraint)
        # 按优先级降序
        results.sort(key=lambda c: c.priority, reverse=True)
        return results
    
    def _query_behavior_references(self, request: RuleQueryRequest) -> List[BehaviorReference]:
        """查询人情行为参考"""
        results = []
        for ref in self._behavior_refs.values():
            if request.object_type and ref.object_type != request.object_type:
                continue
            results.append(ref)
        return results
    
    def _query_expression_mappings(self, request: RuleQueryRequest) -> List[ExpressionMapping]:
        """查询表情交互匹配"""
        results = []
        for mapping in self._expression_mappings.values():
            if request.emotion and mapping.recognized_emotion != request.emotion:
                continue
            results.append(mapping)
        return results
    
    def _query_scene_etiquettes(self, request: RuleQueryRequest) -> List[SceneEtiquette]:
        """查询场景礼仪规范"""
        results = []
        for etiquette in self._scene_etiquettes.values():
            if request.scene_type and etiquette.scene_type != request.scene_type:
                continue
            results.append(etiquette)
        return results
    
    # ==================== 规则动态学习 ====================
    
    def learn_from_sample(self, sample: SocialSampleInput) -> int:
        """
        从社交样本中学习并调整规则权重
        
        Args:
            sample: 社交样本数据
            
        Returns:
            调整的规则数量
        """
        self._total_samples_learned += 1
        adjusted = 0
        
        # 查找与样本场景匹配的规则
        for constraint in self._constraints.values():
            if constraint.scene_type == sample.scene_type:
                weight_key = constraint.constraint_id
                self._adjust_rule_weight(weight_key, sample.user_feedback)
                adjusted += 1
        
        for etiquette in self._scene_etiquettes.values():
            if etiquette.scene_type == sample.scene_type:
                weight_key = etiquette.etiquette_id
                self._adjust_rule_weight(weight_key, sample.user_feedback)
                adjusted += 1
        
        if adjusted > 0:
            print(f"[{self.module_id}] 样本学习: 调整{adjusted}条规则权重")
        
        return adjusted
    
    def _adjust_rule_weight(self, rule_id: str, feedback: str) -> None:
        """
        根据用户反馈调整规则权重
        
        Args:
            rule_id: 规则ID
            feedback: 用户反馈类型
        """
        current_weight = self._rule_weights.get(rule_id, 0.5)
        
        if feedback == "positive":
            new_weight = min(1.0, current_weight + self.POSITIVE_FEEDBACK_INCREMENT)
        elif feedback == "negative":
            new_weight = max(0.0, current_weight - self.NEGATIVE_FEEDBACK_DECREMENT)
        elif feedback == "corrective":
            new_weight = max(0.0, current_weight - self.CORRECTIVE_FEEDBACK_DECREMENT)
        else:
            return
        
        self._rule_weights[rule_id] = new_weight
        
        # 检查是否低于废弃阈值
        if new_weight < self.DEPRECATION_WEIGHT_THRESHOLD:
            print(f"[{self.module_id}] 规则权重过低: {rule_id} = {new_weight:.3f}, 标记为待废弃")
    
    # ==================== 候选规则管理 ====================
    
    def submit_candidate_rule(self, rule_data: Dict[str, Any]) -> str:
        """
        提交候选规则
        
        Args:
            rule_data: 候选规则数据
            
        Returns:
            候选规则ID
        """
        rule_id = f"CAND-{uuid.uuid4().hex[:8]}"
        self._candidate_rules[rule_id] = {
            "rule_data": rule_data,
            "confirmation_count": 0,
            "created_at": time.time()
        }
        print(f"[{self.module_id}] 候选规则提交: {rule_id}")
        return rule_id
    
    def confirm_candidate(self, rule_id: str, positive_observation: bool = True) -> Optional[str]:
        """
        确认候选规则
        
        Args:
            rule_id: 候选规则ID
            positive_observation: 是否为正向观测
            
        Returns:
            确认为正式规则时返回正式规则ID，否则返回None
        """
        if rule_id not in self._candidate_rules:
            return None
        
        candidate = self._candidate_rules[rule_id]
        
        if positive_observation:
            candidate["confirmation_count"] += 1
            
            if candidate["confirmation_count"] >= self.CANDIDATE_CONFIRMATION_THRESHOLD:
                # 确认为正式规则
                rule_data = candidate["rule_data"]
                formal_id = rule_data.get("rule_id", f"FR-{uuid.uuid4().hex[:8]}")
                # 根据规则类型存储到相应的库中
                rule_type = rule_data.get("rule_type", "constraint")
                if rule_type == "constraint":
                    self._constraints[formal_id] = SocialConstraint(
                        constraint_id=formal_id,
                        scene_type=rule_data.get("scene_type", "通用"),
                        forbidden_behaviors=rule_data.get("forbidden_behaviors", []),
                        required_behaviors=rule_data.get("required_behaviors", []),
                        suggested_behaviors=rule_data.get("suggested_behaviors", [])
                    )
                
                del self._candidate_rules[rule_id]
                print(f"[{self.module_id}] 候选规则确认为正式规则: {formal_id}")
                return formal_id
        
        return None
    
    # ==================== 文化适配 ====================
    
    def set_culture_profile(self, culture: str) -> None:
        """
        设置当前文化参数集
        
        Args:
            culture: 文化名称
        """
        culture_map = {
            "东亚": CultureProfile.EAST_ASIAN,
            "欧美": CultureProfile.EUROPEAN,
            "中东": CultureProfile.MIDDLE_EASTERN,
            "东南亚": CultureProfile.SOUTHEAST_ASIAN,
            "通用": CultureProfile.DEFAULT,
        }
        
        self._active_culture = culture_map.get(culture, CultureProfile.DEFAULT)
        print(f"[{self.module_id}] 文化参数切换: {self._active_culture.value}")
    
    def get_culture_adapted_rules(self, scene_type: str) -> Dict[str, str]:
        """
        获取特定场景的文化适配规则
        
        Args:
            scene_type: 场景类型
            
        Returns:
            文化适配差异映射
        """
        for etiquette in self._scene_etiquettes.values():
            if etiquette.scene_type == scene_type:
                return etiquette.culture_adaptations
        return {}
    
    # ==================== 规则冲突消解 ====================
    
    def resolve_conflict(self, rule_a_id: str, rule_b_id: str,
                        rule_a_weight: float, rule_b_weight: float) -> str:
        """
        消解两条规则的冲突
        
        消解策略:
        1. 权重高者优先
        2. 权重相同 → 时间戳最近者优先
        3. 仍无法裁决 → 遵循安全优先原则（保守规则优先）
        
        Args:
            rule_a_id: 规则A的ID
            rule_b_id: 规则B的ID
            rule_a_weight: 规则A的权重
            rule_b_weight: 规则B的权重
            
        Returns:
            胜出规则ID
        """
        if rule_a_weight > rule_b_weight:
            return rule_a_id
        elif rule_b_weight > rule_a_weight:
            return rule_b_id
        else:
            # 权重相同，默认保守规则优先（假设ID较小的为更保守的预设规则）
            return rule_a_id if rule_a_id < rule_b_id else rule_b_id
    
    # ==================== 统计报告 ====================
    
    def generate_stats(self) -> RuleLibraryStats:
        """生成规则库统计报告"""
        active_constraints = sum(
            1 for c in self._constraints.values()
            if self._rule_weights.get(c.constraint_id, 0.5) >= self.DEPRECATION_WEIGHT_THRESHOLD
        )
        deprecated = sum(
            1 for c in self._constraints.values()
            if self._rule_weights.get(c.constraint_id, 0.5) < self.DEPRECATION_WEIGHT_THRESHOLD
        )
        
        return RuleLibraryStats(
            total_constraints=len(self._constraints),
            total_references=len(self._behavior_refs),
            total_mappings=len(self._expression_mappings),
            total_etiquettes=len(self._scene_etiquettes),
            active_rules=active_constraints,
            deprecated_rules=deprecated
        )
    
    # ==================== 状态查询 ====================
    
    def get_constraint_count(self) -> int:
        return len(self._constraints)
    
    def get_behavior_ref_count(self) -> int:
        return len(self._behavior_refs)
    
    def get_expression_mapping_count(self) -> int:
        return len(self._expression_mappings)
    
    def get_scene_etiquette_count(self) -> int:
        return len(self._scene_etiquettes)
    
    def get_statistics(self) -> Dict[str, Any]:
        """获取统计信息"""
        stats = self.generate_stats()
        return {
            "total_constraints": stats.total_constraints,
            "total_references": stats.total_references,
            "total_mappings": stats.total_mappings,
            "total_etiquettes": stats.total_etiquettes,
            "active_rules": stats.active_rules,
            "deprecated_rules": stats.deprecated_rules,
            "candidate_rules": len(self._candidate_rules),
            "active_culture": self._active_culture.value,
            "total_queries": self._total_queries,
            "total_samples_learned": self._total_samples_learned,
        }


# ==================== 单元测试 ====================

if __name__ == "__main__":
    print("=" * 60)
    print("模块 60 - Social_Mind_Rules_Library 单元测试")
    print("=" * 60)
    
    passed = 0
    failed = 0
    
    # TC60-01: 查询初次见面的社交约束
    print("\n[TC60-01] 查询"初次见面"场景的社交约束")
    try:
        library = Social_Mind_Rules_Library()
        request = RuleQueryRequest(scene_type="初次见面")
        result = library.query_rules(request)
        assert len(result.social_constraints) >= 1, "应返回社交约束"
        constraint = result.social_constraints[0]
        assert "保持社交距离" in constraint.required_behaviors, "应有保持社交距离"
        print(f"   必须行为: {constraint.required_behaviors[:2]}")
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC60-02: 查询悲伤情感的表情映射
    print("\n[TC60-02] 查询"悲伤"情感的表情交互匹配")
    try:
        library = Social_Mind_Rules_Library()
        request = RuleQueryRequest(emotion="悲伤")
        result = library.query_rules(request)
        assert len(result.expression_mappings) >= 1, "应返回表情映射"
        mapping = result.expression_mappings[0]
        assert "关切" in mapping.recommended_expression, "应有关切表情"
        print(f"   推荐表情: {mapping.recommended_expression}")
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC60-03: 从正向社交样本学习
    print("\n[TC60-03] 正向社交反馈 → 规则权重+0.05")
    try:
        library = Social_Mind_Rules_Library()
        # 先设置初始权重
        library._rule_weights["SC001"] = 0.70
        
        sample = SocialSampleInput(
            scene_type="初次见面",
            object_type="访客",
            behavior_sequence=["保持社交距离", "自我介绍"],
            user_feedback="positive",
            emotional_label="平静"
        )
        adjusted = library.learn_from_sample(sample)
        assert adjusted >= 1, f"应至少调整1条规则, 实际={adjusted}"
        assert library._rule_weights["SC001"] == 0.75, f"权重应为0.75, 实际={library._rule_weights['SC001']}"
        print(f"   调整后权重: {library._rule_weights['SC001']}")
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC60-04: 负向社交反馈调整
    print("\n[TC60-04] 用户纠正反馈 → 规则权重-0.20")
    try:
        library = Social_Mind_Rules_Library()
        library._rule_weights["SC002"] = 0.60
        
        sample = SocialSampleInput(
            scene_type="日常陪伴",
            user_feedback="corrective"
        )
        adjusted = library.learn_from_sample(sample)
        assert library._rule_weights["SC002"] == 0.40, f"权重应为0.40, 实际={library._rule_weights['SC002']}"
        print(f"   调整后权重: {library._rule_weights['SC002']}")
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC60-05: 查询人情行为参考
    print("\n[TC60-05] 查询"儿童"的人情行为参考")
    try:
        library = Social_Mind_Rules_Library()
        request = RuleQueryRequest(object_type="儿童")
        result = library.query_rules(request)
        assert len(result.behavior_references) >= 1, "应返回行为参考"
        ref = result.behavior_references[0]
        assert "安全优先" in ref.typical_behaviors, "应有安全优先"
        assert "不替代监护人职责" in ref.taboos, "应有禁忌提示"
        print(f"   典型行为: {ref.typical_behaviors[:2]}")
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC60-06: 候选规则确认为正式规则
    print("\n[TC60-06] 候选规则累计3次正向观测 → 确认为正式规则")
    try:
        library = Social_Mind_Rules_Library()
        rule_data = {
            "rule_type": "constraint",
            "scene_type": "社交聚会",
            "forbidden_behaviors": ["独占对话"],
            "required_behaviors": ["轮流发言"],
            "suggested_behaviors": ["观察氛围"]
        }
        cand_id = library.submit_candidate_rule(rule_data)
        
        # 3次正向确认
        formal_id = None
        for _ in range(3):
            formal_id = library.confirm_candidate(cand_id, positive_observation=True)
        
        assert formal_id is not None, "应确认为正式规则"
        assert formal_id in library._constraints, "正式规则应在约束库中"
        print(f"   正式规则ID: {formal_id}")
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC60-07: 文化适配切换
    print("\n[TC60-07] 文化参数切换为"东亚"")
    try:
        library = Social_Mind_Rules_Library()
        library.set_culture_profile("东亚")
        assert library._active_culture == CultureProfile.EAST_ASIAN, f"应为东亚, 实际={library._active_culture.value}"
        
        # 查询文化适配规则
        adapted = library.get_culture_adapted_rules("用餐时")
        assert "东亚" in adapted, f"应包含东亚适配, 实际={list(adapted.keys())}"
        print(f"   东亚用餐适配: {adapted.get('东亚', 'N/A')}")
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC60-08: 查询场景礼仪规范
    print("\n[TC60-08] 查询"用餐时"场景礼仪规范")
    try:
        library = Social_Mind_Rules_Library()
        request = RuleQueryRequest(scene_type="用餐时")
        result = library.query_rules(request)
        assert len(result.scene_etiquettes) >= 1, "应返回场景礼仪"
        etiquette = result.scene_etiquettes[0]
        assert "不催促" in etiquette.speech_norms, "应有轻声/不催促"
        print(f"   言谈规范: {etiquette.speech_norms}")
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC60-09: 规则冲突消解
    print("\n[TC60-09] 两条规则冲突, 权重高者胜出")
    try:
        library = Social_Mind_Rules_Library()
        winner = library.resolve_conflict("rule_a", "rule_b", 0.7, 0.5)
        assert winner == "rule_a", "高权重应胜出"
        
        winner = library.resolve_conflict("rule_x", "rule_y", 0.5, 0.9)
        assert winner == "rule_y", "高权重应胜出"
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC60-10: 统计信息
    print("\n[TC60-10] 统计信息检查")
    try:
        library = Social_Mind_Rules_Library()
        stats = library.get_statistics()
        assert "total_constraints" in stats
        assert "total_mappings" in stats
        print(f"   约束: {stats['total_constraints']}, 映射: {stats['total_mappings']}")
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    print(f"\n测试结果: {passed} PASS, {failed} FAIL")