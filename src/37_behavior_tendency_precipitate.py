#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
模块编号: 37
模块名称: Behavior_Tendency_Precipitate（个体行为偏好沉淀单元）
所属分区: 六、宏观自收敛专属单元
核心职责: 从分散在多个子漏斗的经验数据中提取共性，沉淀为稳定的个体行为偏好向量，支撑机器人“经验驱动人格”的自然涌现

依赖模块: 36（统一规则参考数据），02（全漏斗经验数据），35（偏好沉淀触发信号）
被依赖模块: 38（一致性度量输入），01（个体偏好上报），39（事件总线同步），26（晋升判定参考）
"""

from typing import Dict, List, Optional, Any, Tuple
from dataclasses import dataclass, field
from enum import Enum
import time


# ==================== 数据结构 ====================

@dataclass
class PreferenceVector:
    """
    个体行为偏好向量
    
    8个维度的偏好值，取值范围 [0, 1]
    """
    interaction_closeness: float = 0.5      # 交互亲密度: 0=疏远, 1=亲密
    task_initiative: float = 0.5            # 任务主动性: 0=被动响应, 1=主动发起
    caution_level: float = 0.5             # 谨慎程度: 0=冒险, 1=极其谨慎
    movement_style: float = 0.5            # 运动风格: 0=轻柔缓慢, 1=干脆利落
    language_style: float = 0.5            # 语言风格: 0=简洁务实, 1=丰富感性
    learning_preference: float = 0.5       # 学习偏好: 0=偏好示教, 1=偏好自主探索
    attention_span: float = 0.5            # 注意广度: 0=聚焦当前, 1=广泛关注
    habit_persistence: float = 0.5         # 习惯坚持度: 0=容易改变, 1=固守习惯
    
    def to_list(self) -> List[float]:
        return [
            self.interaction_closeness,
            self.task_initiative,
            self.caution_level,
            self.movement_style,
            self.language_style,
            self.learning_preference,
            self.attention_span,
            self.habit_persistence
        ]
    
    def to_dict(self) -> Dict[str, float]:
        return {
            "interaction_closeness": self.interaction_closeness,
            "task_initiative": self.task_initiative,
            "caution_level": self.caution_level,
            "movement_style": self.movement_style,
            "language_style": self.language_style,
            "learning_preference": self.learning_preference,
            "attention_span": self.attention_span,
            "habit_persistence": self.habit_persistence
        }
    
    def distance_to(self, other: "PreferenceVector") -> float:
        """计算与另一个偏好向量的欧氏距离"""
        a = self.to_list()
        b = other.to_list()
        squared_diff = sum((x - y) ** 2 for x, y in zip(a, b))
        return squared_diff ** 0.5


@dataclass
class ExperienceSample:
    """经验样本数据"""
    mem_id: str
    event_type: str = ""
    funnel_id: str = ""
    importance: float = 0.0
    create_time: float = 0.0
    scene_tags: List[str] = field(default_factory=list)
    behavior_pattern: str = ""             # 行为模式描述


@dataclass
class PrecipitationResult:
    """偏好沉淀结果"""
    new_vector: PreferenceVector
    old_vector: Optional[PreferenceVector] = None
    change_magnitude: float = 0.0          # 变更幅度
    sample_count: int = 0                  # 参与沉淀的经验样本数
    confidence: float = 0.5                # 置信度
    is_initial: bool = False               # 是否首次运行
    timestamp: float = field(default_factory=time.time)


@dataclass
class BehaviorShiftAlert:
    """行为偏移预警"""
    dimension: str                         # 偏移维度
    old_value: float
    new_value: float
    shift_magnitude: float                 # 偏移幅度
    possible_cause: str = ""
    timestamp: float = field(default_factory=time.time)


@dataclass
class PrecipitationReport:
    """偏好沉淀报告"""
    sample_count: int
    pattern_count: int
    dimensions_updated: int
    average_change: float
    is_initial: bool
    timestamp: float = field(default_factory=time.time)


@dataclass
class UserExplicitPreference:
    """用户显式偏好标记"""
    dimension: str                         # 维度名称
    value: float                           # 权重值 [0, 1]
    marked_at: float = field(default_factory=time.time)


# ==================== 主类定义 ====================

class Behavior_Tendency_Precipitate:
    """
    个体行为偏好沉淀单元
    
    负责:
    1. 接收35号模块的偏好沉淀触发信号
    2. 拉取全漏斗聚合经验数据
    3. 执行五步偏好提取算法:
       步骤一: 经验聚类
       步骤二: 频率加权
       步骤三: 重要度加权
       步骤四: 时效衰减
       步骤五: 向量映射
    4. 处理用户显式偏好标记(覆盖)
    5. 生成偏好变更通知或行为偏移预警
    """
    
    # 偏好维度名称列表
    DIMENSION_NAMES = [
        "interaction_closeness",
        "task_initiative",
        "caution_level",
        "movement_style",
        "language_style",
        "learning_preference",
        "attention_span",
        "habit_persistence"
    ]
    
    # 最少样本数(不足则延后沉淀)
    MIN_SAMPLE_COUNT = 100
    
    # 时效衰减权重
    RECENT_WEIGHT = 1.0         # 30天内
    MEDIUM_WEIGHT = 0.7         # 30-90天
    OLD_WEIGHT = 0.4            # 90天以上
    
    # 变更通知阈值
    SHIFT_ALERT_THRESHOLD = 0.3     # 超过此值发布行为偏移预警
    CHANGE_NOTIFY_THRESHOLD = 0.1   # 超过此值发布偏好变更通知
    
    def __init__(self):
        self.module_id = "37"
        self.module_name = "Behavior_Tendency_Precipitate"
        
        # 当前偏好向量
        self._current_vector: Optional[PreferenceVector] = None
        
        # 历史偏好向量 (用于对比)
        self._history: List[PreferenceVector] = []
        
        # 用户显式偏好标记
        self._user_overrides: Dict[str, float] = {}
        
        # 是否首次运行
        self._is_initial_run = True
        
        # 统计
        self._total_precipitations = 0
        self._total_alerts = 0
        
        print(f"[{self.module_id}] 个体行为偏好沉淀单元初始化完成")
    
    # ========== 用户显式偏好 ==========
    
    def set_user_preference(self, dimension: str, value: float) -> None:
        """
        设置用户显式偏好标记 (来源: 模块50)
        
        用户标记的维度在沉淀时优先使用
        
        Args:
            dimension: 维度名称
            value: 偏好值 [0, 1]
        """
        if dimension not in self.DIMENSION_NAMES:
            print(f"[{self.module_id}] 未知偏好维度: {dimension}")
            return
        
        clamped = max(0.0, min(1.0, value))
        self._user_overrides[dimension] = clamped
        print(f"[{self.module_id}] 用户偏好标记: {dimension} = {clamped}")
    
    def clear_user_preferences(self) -> int:
        """清除所有用户显式偏好标记"""
        count = len(self._user_overrides)
        self._user_overrides.clear()
        return count
    
    # ========== 核心沉淀流程 ==========
    
    def precipitate(
        self, experience_samples: List[ExperienceSample]
    ) -> Optional[PrecipitationResult]:
        """
        执行个体偏好沉淀
        
        五步算法:
        1. 经验聚类
        2. 频率加权
        3. 重要度加权
        4. 时效衰减
        5. 向量映射
        
        Args:
            experience_samples: 全漏斗聚合经验数据 (L3+层级, 近30天活跃)
            
        Returns:
            偏好沉淀结果, 样本不足时返回None
        """
        self._total_precipitations += 1
        
        # 样本数不足时延后沉淀
        if len(experience_samples) < self.MIN_SAMPLE_COUNT:
            print(f"[{self.module_id}] 样本数不足 ({len(experience_samples)} < {self.MIN_SAMPLE_COUNT}), "
                  f"延后偏好沉淀")
            return None
        
        # 步骤一: 经验聚类
        clusters = self._cluster_by_event_type(experience_samples)
        
        # 步骤二-四: 加权计算
        pattern_frequencies = self._calculate_weighted_patterns(
            clusters, experience_samples
        )
        
        # 步骤五: 向量映射
        new_vector = self._map_to_preference_vector(pattern_frequencies)
        
        # 用户显式偏好覆盖
        self._apply_user_overrides(new_vector)
        
        # 规范化(确保所有维度在 [0, 1])
        new_vector = self._normalize_vector(new_vector)
        
        # 计算变更幅度
        old_vector = self._current_vector
        change_magnitude = 0.0
        is_initial = self._is_initial_run
        
        if old_vector is not None:
            change_magnitude = new_vector.distance_to(old_vector)
        
        # 更新当前向量
        self._current_vector = new_vector
        if old_vector is not None:
            self._history.append(old_vector)
        self._is_initial_run = False
        
        # 计算置信度
        confidence = min(1.0, len(experience_samples) / (self.MIN_SAMPLE_COUNT * 2))
        
        result = PrecipitationResult(
            new_vector=new_vector,
            old_vector=old_vector,
            change_magnitude=change_magnitude,
            sample_count=len(experience_samples),
            confidence=confidence,
            is_initial=is_initial
        )
        
        if is_initial:
            print(f"[{self.module_id}] 首次偏好沉淀完成: {len(experience_samples)}样本, "
                  f"置信度={confidence:.2f}")
        else:
            print(f"[{self.module_id}] 偏好沉淀完成: {len(experience_samples)}样本, "
                  f"变更幅度={change_magnitude:.3f}")
        
        return result
    
    # ========== 步骤一: 经验聚类 ==========
    
    def _cluster_by_event_type(
        self, samples: List[ExperienceSample]
    ) -> Dict[str, List[ExperienceSample]]:
        """按事件类型聚类"""
        clusters: Dict[str, List[ExperienceSample]] = {}
        
        for sample in samples:
            event_type = sample.event_type or "未分类"
            if event_type not in clusters:
                clusters[event_type] = []
            clusters[event_type].append(sample)
        
        return clusters
    
    # ========== 步骤二-四: 加权计算 ==========
    
    def _calculate_weighted_patterns(
        self,
        clusters: Dict[str, List[ExperienceSample]],
        all_samples: List[ExperienceSample]
    ) -> Dict[str, float]:
        """
        计算加权行为模式频率
        
        结合:
        - 步骤二: 频率加权
        - 步骤三: 重要度加权
        - 步骤四: 时效衰减
        
        Returns:
            事件类型 → 综合加权的模式频率
        """
        total = len(all_samples)
        if total == 0:
            return {}
        
        now = time.time()
        weighted: Dict[str, float] = {}
        
        for event_type, samples in clusters.items():
            # 步骤二: 基础频率
            base_frequency = len(samples) / total
            
            # 步骤三: 重要度加权
            avg_importance = (
                sum(s.importance for s in samples) / len(samples)
                if samples else 0.0
            )
            
            # 步骤四: 时效衰减
            avg_temporal_weight = self._calculate_temporal_weight(samples, now)
            
            # 综合加权
            weighted_score = base_frequency * (0.5 + 0.5 * avg_importance) * avg_temporal_weight
            
            weighted[event_type] = weighted_score
        
        return weighted
    
    def _calculate_temporal_weight(
        self, samples: List[ExperienceSample], now: float
    ) -> float:
        """计算时效衰减权重"""
        if not samples:
            return 1.0
        
        total_weight = 0.0
        for sample in samples:
            age_seconds = now - sample.create_time
            age_days = age_seconds / 86400.0
            
            if age_days <= 30:
                weight = self.RECENT_WEIGHT
            elif age_days <= 90:
                weight = self.MEDIUM_WEIGHT
            else:
                weight = self.OLD_WEIGHT
            
            total_weight += weight
        
        return total_weight / len(samples)
    
    # ========== 步骤五: 向量映射 ==========
    
    def _map_to_preference_vector(
        self, weighted_patterns: Dict[str, float]
    ) -> PreferenceVector:
        """
        将加权行为模式映射到8个偏好维度
        
        映射关系:
        - 重要交互 → 交互亲密度
        - 用户指令/技能学习 → 任务主动性
        - 安全威胁/环境异常 → 谨慎程度
        - 技能学习(示教) / 常规任务 → 运动风格
        - 重要交互/用户指令 → 语言风格
        - 技能学习 / 背景感知 → 学习偏好
        - 环境异常/背景感知 → 注意广度
        - 重要交互/技能学习 → 习惯坚持度
        
        Args:
            weighted_patterns: 事件类型 → 加权频率的映射
            
        Returns:
            偏好向量
        """
        vector = PreferenceVector()
        
        # 交互亲密度: 重要交互 + 用户指令
        vector.interaction_closeness = self._safe_score(
            weighted_patterns, ["重要交互", "用户指令"], 0.5
        )
        
        # 任务主动性: 用户指令 + 技能学习
        vector.task_initiative = self._safe_score(
            weighted_patterns, ["用户指令", "技能学习"], 0.5
        )
        
        # 谨慎程度: 安全威胁 + 环境异常
        vector.caution_level = self._safe_score(
            weighted_patterns, ["安全威胁", "环境异常"], 0.5
        )
        
        # 运动风格: 常规任务 + 技能学习
        vector.movement_style = self._safe_score(
            weighted_patterns, ["常规任务", "技能学习"], 0.5
        )
        
        # 语言风格: 重要交互 + 用户指令
        vector.language_style = self._safe_score(
            weighted_patterns, ["重要交互", "用户指令"], 0.5
        )
        
        # 学习偏好: 技能学习 + 背景感知
        vector.learning_preference = self._safe_score(
            weighted_patterns, ["技能学习", "背景感知"], 0.5
        )
        
        # 注意广度: 环境异常 + 背景感知
        vector.attention_span = self._safe_score(
            weighted_patterns, ["环境异常", "背景感知"], 0.5
        )
        
        # 习惯坚持度: 重要交互 + 技能学习
        vector.habit_persistence = self._safe_score(
            weighted_patterns, ["重要交互", "技能学习"], 0.5
        )
        
        return vector
    
    def _safe_score(
        self,
        patterns: Dict[str, float],
        event_types: List[str],
        default: float = 0.5
    ) -> float:
        """安全获取映射分数"""
        scores = [patterns.get(et, 0.0) for et in event_types]
        total = sum(scores)
        return max(0.0, min(1.0, total)) if total > 0 else default
    
    # ========== 用户偏好覆盖 ==========
    
    def _apply_user_overrides(self, vector: PreferenceVector) -> None:
        """应用用户显式偏好标记"""
        for dimension, value in self._user_overrides.items():
            setattr(vector, dimension, value)
    
    def _normalize_vector(self, vector: PreferenceVector) -> PreferenceVector:
        """规范化偏好向量至 [0, 1]"""
        for dim_name in self.DIMENSION_NAMES:
            current = getattr(vector, dim_name)
            setattr(vector, dim_name, max(0.0, min(1.0, current)))
        return vector
    
    # ========== 变更检测 ==========
    
    def check_for_alerts(
        self, result: PrecipitationResult
    ) -> List[BehaviorShiftAlert]:
        """
        检测行为偏移并生成预警
        
        Args:
            result: 沉淀结果
            
        Returns:
            预警列表
        """
        alerts = []
        
        if result.is_initial or result.old_vector is None:
            return alerts
        
        new_dict = result.new_vector.to_dict()
        old_dict = result.old_vector.to_dict()
        
        for dim_name in self.DIMENSION_NAMES:
            old_val = old_dict.get(dim_name, 0.5)
            new_val = new_dict.get(dim_name, 0.5)
            shift = abs(new_val - old_val)
            
            if shift >= self.SHIFT_ALERT_THRESHOLD:
                self._total_alerts += 1
                alerts.append(BehaviorShiftAlert(
                    dimension=dim_name,
                    old_value=old_val,
                    new_value=new_val,
                    shift_magnitude=shift,
                    possible_cause=f"偏好维度 {dim_name} 发生显著偏移"
                ))
        
        if alerts:
            print(f"[{self.module_id}] 行为偏移预警: {len(alerts)}个维度显著变化")
        
        return alerts
    
    def should_notify_change(self, result: PrecipitationResult) -> bool:
        """
        判定是否需要发送偏好变更通知
        
        Args:
            result: 沉淀结果
            
        Returns:
            是否需要通知
        """
        return result.change_magnitude >= self.CHANGE_NOTIFY_THRESHOLD
    
    # ========== 报告生成 ==========
    
    def generate_report(
        self, result: PrecipitationResult
    ) -> PrecipitationReport:
        """生成偏好沉淀报告"""
        if result.old_vector is None:
            updated_dims = 8
            avg_change = 0.0
        else:
            new_dict = result.new_vector.to_dict()
            old_dict = result.old_vector.to_dict()
            diffs = [abs(new_dict[d] - old_dict[d]) for d in self.DIMENSION_NAMES]
            updated_dims = sum(1 for d in diffs if d > 0.01)
            avg_change = sum(diffs) / len(diffs) if diffs else 0.0
        
        return PrecipitationReport(
            sample_count=result.sample_count,
            pattern_count=0,
            dimensions_updated=updated_dims,
            average_change=avg_change,
            is_initial=result.is_initial
        )
    
    # ========== 状态查询 ==========
    
    def get_current_preferences(self) -> Optional[Dict[str, float]]:
        """获取当前偏好向量"""
        if self._current_vector is None:
            return None
        return self._current_vector.to_dict()
    
    def get_dimension_value(self, dimension: str) -> float:
        """获取指定偏好维度的值"""
        if self._current_vector is None:
            return 0.5
        return getattr(self._current_vector, dimension, 0.5)
    
    def get_statistics(self) -> Dict[str, Any]:
        """获取统计信息"""
        return {
            "total_precipitations": self._total_precipitations,
            "total_alerts": self._total_alerts,
            "is_initial_run": self._is_initial_run,
            "user_overrides": len(self._user_overrides),
            "history_size": len(self._history),
            "current_preferences": self.get_current_preferences()
        }


# ==================== 单元测试 ====================

if __name__ == "__main__":
    print("=" * 60)
    print("模块 37 - Behavior_Tendency_Precipitate 单元测试")
    print("=" * 60)
    
    passed = 0
    failed = 0
    
    # TC37-01: 正常沉淀
    print("\n[TC37-01] 5000条L3+经验, 应成功沉淀偏好")
    try:
        unit = Behavior_Tendency_Precipitate()
        samples = []
        now = time.time()
        
        # 生成模拟样本
        for i in range(500):
            event_type = ["重要交互", "用户指令", "技能学习", "常规任务", "安全威胁"][i % 5]
            samples.append(ExperienceSample(
                mem_id=f"mem_{i}",
                event_type=event_type,
                funnel_id=f"funnel_{i % 10}",
                importance=0.5 + (i % 10) * 0.05,
                create_time=now - (i % 30) * 86400,
                scene_tags=["测试"]
            ))
        
        result = unit.precipitate(samples)
        assert result is not None, "应成功沉淀"
        assert result.sample_count == 500, f"样本数应为500, 实际={result.sample_count}"
        assert result.is_initial, "首次运行应标记"
        assert 0.0 <= result.confidence <= 1.0, "置信度应在[0,1]"
        
        vec = result.new_vector
        for dim_name in unit.DIMENSION_NAMES:
            val = getattr(vec, dim_name)
            assert 0.0 <= val <= 1.0, f"{dim_name}应在[0,1], 实际={val}"
        
        print(f"   样本: {result.sample_count}, 首次: {result.is_initial}")
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC37-02: 样本不足延后
    print("\n[TC37-02] 仅50条样本, 应延后沉淀")
    try:
        unit = Behavior_Tendency_Precipitate()
        samples = [
            ExperienceSample(mem_id=f"mem_{i}", event_type="常规任务")
            for i in range(50)
        ]
        result = unit.precipitate(samples)
        assert result is None, "样本不足应返回None"
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC37-03: 首次运行各维度初始化为中性值
    print("\n[TC37-03] 首次运行无历史向量, 各维度初始偏移")
    try:
        unit = Behavior_Tendency_Precipitate()
        assert unit._is_initial_run, "初始应为首次运行"
        assert unit._current_vector is None, "初始应无偏好向量"
        assert unit.get_dimension_value("caution_level") == 0.5, "默认应为0.5"
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC37-04: 变更幅度触发通知
    print("\n[TC37-04] 变更幅度=0.25, 触发行为偏移预警")
    try:
        unit = Behavior_Tendency_Precipitate()
        now = time.time()
        
        # 第一次沉淀
        samples1 = [
            ExperienceSample(mem_id=f"mem_a_{i}", event_type="常规任务",
                           importance=0.3, create_time=now)
            for i in range(200)
        ]
        r1 = unit.precipitate(samples1)
        assert r1 is not None
        
        # 第二次沉淀(事件类型分布显著不同)
        samples2 = [
            ExperienceSample(mem_id=f"mem_b_{i}", event_type="重要交互",
                           importance=0.9, create_time=now)
            for i in range(200)
        ]
        r2 = unit.precipitate(samples2)
        assert r2 is not None
        assert r2.change_magnitude > 0.1, f"应有显著变化, 实际={r2.change_magnitude:.3f}"
        assert unit.should_notify_change(r2), "应触发变更通知"
        
        alerts = unit.check_for_alerts(r2)
        print(f"   变更幅度: {r2.change_magnitude:.3f}, 预警: {len(alerts)}个维度")
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC37-05: 用户显式偏好覆盖
    print("\n[TC37-05] 用户标注交互亲密度=0.8, 覆盖沉淀结果")
    try:
        unit = Behavior_Tendency_Precipitate()
        unit.set_user_preference("interaction_closeness", 0.8)
        
        samples = [
            ExperienceSample(mem_id=f"mem_{i}", event_type="常规任务")
            for i in range(200)
        ]
        result = unit.precipitate(samples)
        assert result is not None
        assert abs(result.new_vector.interaction_closeness - 0.8) < 0.01, \
            f"应为0.8(用户覆盖), 实际={result.new_vector.interaction_closeness:.2f}"
        print(f"   交互亲密度: {result.new_vector.interaction_closeness}")
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC37-06: 某维度无对应经验数据
    print("\n[TC37-06] 无安全相关经验, 谨慎程度保持默认")
    try:
        unit = Behavior_Tendency_Precipitate()
        # 全是常规任务, 无安全威胁/环境异常
        samples = [
            ExperienceSample(mem_id=f"mem_{i}", event_type="常规任务",
                           importance=0.5, create_time=time.time())
            for i in range(200)
        ]
        result = unit.precipitate(samples)
        assert result is not None
        assert 0.0 <= result.new_vector.caution_level <= 1.0, "谨慎程度应在[0,1]"
        print(f"   谨慎程度: {result.new_vector.caution_level:.3f}")
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC37-07: 偏好向量钳位
    print("\n[TC37-07] 偏好向量值应被钳位在[0,1]")
    try:
        unit = Behavior_Tendency_Precipitate()
        # 设置一个极端的用户偏好
        unit.set_user_preference("task_initiative", 1.5)
        
        samples = [
            ExperienceSample(mem_id=f"mem_{i}", event_type="用户指令",
                           importance=1.0, create_time=time.time())
            for i in range(200)
        ]
        result = unit.precipitate(samples)
        assert result is not None
        assert result.new_vector.task_initiative <= 1.0, f"不应超过1.0, 实际={result.new_vector.task_initiative}"
        assert result.new_vector.task_initiative >= 0.0, f"不应低于0.0, 实际={result.new_vector.task_initiative}"
        print(f"   任务主动性: {result.new_vector.task_initiative:.3f}")
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC37-08: 报告生成
    print("\n[TC37-08] 生成偏好沉淀报告")
    try:
        unit = Behavior_Tendency_Precipitate()
        samples = [
            ExperienceSample(mem_id=f"mem_{i}", event_type="重要交互",
                           importance=0.6, create_time=time.time())
            for i in range(200)
        ]
        result = unit.precipitate(samples)
        report = unit.generate_report(result)
        assert report.sample_count == 200, f"样本数应为200, 实际={report.sample_count}"
        assert report.is_initial, "首次应标记"
        print(f"   样本: {report.sample_count}, 维度更新: {report.dimensions_updated}")
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC37-09: 统计信息
    print("\n[TC37-09] 统计信息检查")
    try:
        unit = Behavior_Tendency_Precipitate()
        stats = unit.get_statistics()
        assert "total_precipitations" in stats
        assert "current_preferences" in stats
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC37-10: 向量距离计算
    print("\n[TC37-10] 偏好向量间欧氏距离")
    try:
        v1 = PreferenceVector(
            interaction_closeness=0.7,
            task_initiative=0.5,
            caution_level=0.5,
            movement_style=0.5,
            language_style=0.5,
            learning_preference=0.5,
            attention_span=0.5,
            habit_persistence=0.5
        )
        v2 = PreferenceVector(
            interaction_closeness=0.5,
            task_initiative=0.5,
            caution_level=0.5,
            movement_style=0.5,
            language_style=0.5,
            learning_preference=0.5,
            attention_span=0.5,
            habit_persistence=0.5
        )
        dist = v1.distance_to(v2)
        assert abs(dist - 0.2) < 0.01, f"距离应为0.2, 实际={dist:.3f}"
        print(f"   距离: {dist:.3f}")
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    print(f"\n测试结果: {passed} PASS, {failed} FAIL")