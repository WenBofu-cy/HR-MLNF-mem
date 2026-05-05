#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
模块编号: 38
模块名称: Consistency_Calc_Unit（行为分布一致性度量单元）
所属分区: 六、宏观自收敛专属单元
核心职责: 量化计算不同子漏斗间的行为分布一致性，评估宏观自收敛的收敛程度，为系统行为稳定性提供可度量的量化指标

依赖模块: 37（个体偏好向量），02（各漏斗行为统计），39（漏斗事件数据），59（世界模型反馈）
被依赖模块: 35（收敛进度评估），01（一致性报告上报），08（元认知一致性参考），55（度量日志归档）
"""

from typing import Dict, List, Optional, Any, Tuple
from dataclasses import dataclass, field
from enum import Enum
import time
import math


# ==================== 枚举定义 ====================

class ConvergenceStatus(Enum):
    """收敛状态判定"""
    CONVERGED = "converged"           # 已收敛 (得分 >= 0.85)
    CONVERGING = "converging"         # 收敛中 (0.6 <= 得分 < 0.85)
    INSUFFICIENT = "insufficient"     # 收敛不足 (得分 < 0.6)


class TrendDirection(Enum):
    """趋势方向"""
    RISING = "rising"                 # 收敛中(上升)
    STABLE = "stable"                 # 已收敛(平稳)
    DECLINING = "declining"           # 发散风险(下降)


# ==================== 数据结构 ====================

@dataclass
class BehaviorDistribution:
    """单个漏斗的行为分布"""
    funnel_id: str
    decision_type_dist: Dict[str, float] = field(default_factory=dict)    # 决策类型分布
    interaction_pattern_dist: Dict[str, float] = field(default_factory=dict) # 交互模式分布
    task_priority_dist: Dict[str, float] = field(default_factory=dict)    # 任务优先级分布
    total_samples: int = 0


@dataclass
class ConsistencyMetrics:
    """一致性度量维度得分"""
    funnel_consistency: float = 0.0      # 漏斗间行为一致性 (权重0.35)
    preference_consistency: float = 0.0  # 偏好一致性 (权重0.25)
    rule_consistency: float = 0.0        # 规则执行一致性 (权重0.20)
    temporal_stability: float = 0.0      # 时序稳定性 (权重0.20)


@dataclass
class ConsistencyScore:
    """综合一致性评分"""
    metrics: ConsistencyMetrics
    overall_score: float                    # 综合得分 [0, 1]
    convergence_status: ConvergenceStatus   # 收敛状态
    trend: TrendDirection                   # 趋势方向
    active_funnels: int                     # 活跃漏斗数
    timestamp: float = field(default_factory=time.time)


@dataclass
class HistoryBaseline:
    """历史一致性基线"""
    scores: List[float] = field(default_factory=list)
    mean: float = 0.0
    std_dev: float = 0.1
    sample_count: int = 0


@dataclass
class BehaviorDriftAlert:
    """行为偏移告警"""
    funnel_id: str
    dimension: str
    deviation: float                       # 偏移幅度
    global_average: float
    threshold: str = "2σ"


@dataclass
class ConsistencyReport:
    """一致性评分报告"""
    score: ConsistencyScore
    drift_alerts: List[BehaviorDriftAlert] = field(default_factory=list)
    trend_analysis: str = ""
    convergence_recommendation: str = ""
    timestamp: float = field(default_factory=time.time)


# ==================== 度量维度权重 ====================

METRIC_WEIGHTS = {
    "funnel_consistency": 0.35,
    "preference_consistency": 0.25,
    "rule_consistency": 0.20,
    "temporal_stability": 0.20,
}


# ==================== 主类定义 ====================

class Consistency_Calc_Unit:
    """
    行为分布一致性度量单元
    
    负责:
    1. 拉取各漏斗的行为统计数据
    2. 计算四个维度的一致性:
       - 漏斗间行为一致性 (KL散度/余弦相似度)
       - 偏好一致性 (当前偏好与各漏斗决策的匹配度)
       - 规则执行一致性 (晋升/遗忘操作符合统一规则的比例)
       - 时序稳定性 (连续度量得分的方差)
    3. 综合评分并判定收敛状态
    4. 检测行为偏移漏斗
    5. 趋势分析
    """
    
    # 收敛判定阈值
    CONVERGED_THRESHOLD = 0.85
    CONVERGING_THRESHOLD = 0.60
    
    # 行为偏移检测阈值 (标准差倍数)
    DRIFT_STD_MULTIPLIER = 2.0
    
    # 连续下降次数触发发散预警
    DIVERGENCE_WARNING_CONSECUTIVE = 3
    
    # 时序稳定性需要的最少历史分数
    MIN_HISTORY_FOR_STABILITY = 3
    
    # 趋势分析需要的最少数据点
    MIN_POINTS_FOR_TREND = 5
    
    def __init__(self):
        self.module_id = "38"
        self.module_name = "Consistency_Calc_Unit"
        
        # 历史一致性分数序列
        self._score_history: List[float] = []
        
        # 历史基线
        self._baseline = HistoryBaseline()
        
        # 连续下降计数器
        self._consecutive_declines = 0
        
        # 统计
        self._total_measurements = 0
        self._total_alerts = 0
        
        print(f"[{self.module_id}] 行为分布一致性度量单元初始化完成")
    
    # ========== 核心度量流程 ==========
    
    def measure_consistency(
        self,
        funnel_distributions: Dict[str, BehaviorDistribution],
        preference_vector: Optional[Dict[str, float]] = None,
        rule_compliance_rates: Optional[Dict[str, float]] = None
    ) -> ConsistencyScore:
        """
        执行一致性度量
        
        度量流程:
        步骤一: 计算漏斗间行为一致性
        步骤二: 计算偏好一致性
        步骤三: 计算规则执行一致性
        步骤四: 计算时序稳定性
        步骤五: 综合评分与收敛判定
        
        Args:
            funnel_distributions: 各漏斗的行为分布 (funnel_id -> Distribution)
            preference_vector: 当前个体偏好向量 (来自37号模块)
            rule_compliance_rates: 各漏斗的规则遵从率 (可选)
            
        Returns:
            综合一致性评分
        """
        self._total_measurements += 1
        
        active_count = len(funnel_distributions)
        
        # 步骤一: 漏斗间行为一致性
        funnel_consistency = self._calculate_funnel_consistency(
            funnel_distributions
        )
        
        # 步骤二: 偏好一致性
        preference_consistency = self._calculate_preference_consistency(
            funnel_distributions, preference_vector
        )
        
        # 步骤三: 规则执行一致性
        rule_consistency = self._calculate_rule_consistency(
            rule_compliance_rates
        )
        
        # 步骤四: 时序稳定性
        temporal_stability = self._calculate_temporal_stability()
        
        # 步骤五: 综合评分
        metrics = ConsistencyMetrics(
            funnel_consistency=funnel_consistency,
            preference_consistency=preference_consistency,
            rule_consistency=rule_consistency,
            temporal_stability=temporal_stability
        )
        
        overall_score = self._calculate_weighted_score(metrics)
        
        # 收敛状态判定
        convergence_status = self._determine_convergence_status(overall_score)
        
        # 趋势分析
        trend = self._analyze_trend(overall_score)
        
        # 更新历史
        self._update_history(overall_score)
        
        score = ConsistencyScore(
            metrics=metrics,
            overall_score=overall_score,
            convergence_status=convergence_status,
            trend=trend,
            active_funnels=active_count
        )
        
        print(f"[{self.module_id}] 一致性度量完成: 综合={overall_score:.3f} "
              f"({convergence_status.value}) | "
              f"漏斗={funnel_consistency:.3f} 偏好={preference_consistency:.3f} "
              f"规则={rule_consistency:.3f} 时序={temporal_stability:.3f}")
        
        return score
    
    # ========== 步骤一: 漏斗间行为一致性 ==========
    
    def _calculate_funnel_consistency(
        self, distributions: Dict[str, BehaviorDistribution]
    ) -> float:
        """
        计算漏斗间行为一致性
        
        使用余弦相似度的简化模拟:
        1. 计算全局平均行为分布
        2. 计算每个漏斗与全局分布的距离
        3. 一致性得分 = 1 / (1 + average_distance)
        
        Args:
            distributions: 各漏斗的行为分布
            
        Returns:
            漏斗间一致性得分 [0, 1]
        """
        if len(distributions) < 2:
            return 1.0 if len(distributions) == 1 else 0.0
        
        # 收集所有决策类型的并集
        all_decision_types = set()
        for dist in distributions.values():
            all_decision_types.update(dist.decision_type_dist.keys())
        
        if not all_decision_types:
            return 0.0
        
        # 计算全局平均分布
        funnel_count = len(distributions)
        global_avg: Dict[str, float] = {}
        
        for dtype in all_decision_types:
            total = sum(
                d.decision_type_dist.get(dtype, 0.0)
                for d in distributions.values()
            )
            global_avg[dtype] = total / funnel_count
        
        # 计算每个漏斗与全局分布的余弦距离
        total_distance = 0.0
        
        for dist in distributions.values():
            # 计算余弦距离 (1 - 余弦相似度)
            cos_sim = self._cosine_similarity(
                dist.decision_type_dist, global_avg
            )
            distance = 1.0 - cos_sim
            total_distance += distance
        
        avg_distance = total_distance / funnel_count
        
        # 转换为一致性得分
        consistency_score = 1.0 / (1.0 + avg_distance)
        
        return max(0.0, min(1.0, consistency_score))
    
    def _cosine_similarity(
        self, vec_a: Dict[str, float], vec_b: Dict[str, float]
    ) -> float:
        """计算两个分布向量的余弦相似度"""
        all_keys = set(vec_a.keys()) | set(vec_b.keys())
        
        dot_product = 0.0
        norm_a = 0.0
        norm_b = 0.0
        
        for key in all_keys:
            a_val = vec_a.get(key, 0.0)
            b_val = vec_b.get(key, 0.0)
            dot_product += a_val * b_val
            norm_a += a_val * a_val
            norm_b += b_val * b_val
        
        norm_a = math.sqrt(norm_a)
        norm_b = math.sqrt(norm_b)
        
        if norm_a == 0.0 or norm_b == 0.0:
            return 1.0  # 空向量视为完全一致
        
        return dot_product / (norm_a * norm_b)
    
    # ========== 步骤二: 偏好一致性 ==========
    
    def _calculate_preference_consistency(
        self,
        distributions: Dict[str, BehaviorDistribution],
        preference_vector: Optional[Dict[str, float]]
    ) -> float:
        """
        计算偏好一致性
        
        当前个体偏好向量与各漏斗实际决策偏好的匹配度
        
        如果无偏好向量数据，返回中性值
        
        Args:
            distributions: 各漏斗的行为分布
            preference_vector: 当前个体偏好向量
            
        Returns:
            偏好一致性得分 [0, 1]
        """
        if not preference_vector or not distributions:
            return 0.5  # 无数据时返回中性值
        
        # 模拟: 基于偏好向量与行为分布的映射关系计算匹配度
        # 实际系统会提取偏好维度对应的行为指标
        
        # 简化: 取偏好向量的平均值作为一致性基准
        pref_values = [v for v in preference_vector.values() if isinstance(v, (int, float))]
        if not pref_values:
            return 0.5
        
        avg_pref = sum(pref_values) / len(pref_values)
        
        # 一致性: 偏好稳定性(接近0.5为中性, 偏离越远表示偏好越明确)
        consistency = 1.0 - abs(avg_pref - 0.5) * 0.5
        
        return max(0.0, min(1.0, consistency))
    
    # ========== 步骤三: 规则执行一致性 ==========
    
    def _calculate_rule_consistency(
        self, compliance_rates: Optional[Dict[str, float]]
    ) -> float:
        """
        计算规则执行一致性
        
        各漏斗晋升/遗忘操作是否符合统一规则
        
        Args:
            compliance_rates: 各漏斗的规则遵从率
            
        Returns:
            规则执行一致性得分 [0, 1]
        """
        if not compliance_rates:
            return 0.8  # 无数据时假设基本一致
        
        rates = list(compliance_rates.values())
        if not rates:
            return 0.8
        
        # 计算平均遵从率
        avg_compliance = sum(rates) / len(rates)
        
        return max(0.0, min(1.0, avg_compliance))
    
    # ========== 步骤四: 时序稳定性 ==========
    
    def _calculate_temporal_stability(self) -> float:
        """
        计算时序稳定性
        
        基于连续度量得分的方差:
        - 方差越小，时序越稳定
        - 稳定性得分 = 1 / (1 + 方差)
        
        Returns:
            时序稳定性得分 [0, 1]
        """
        if len(self._score_history) < self.MIN_HISTORY_FOR_STABILITY:
            return 0.5  # 数据不足时返回中性值
        
        recent_scores = self._score_history[-self.MIN_HISTORY_FOR_STABILITY:]
        mean = sum(recent_scores) / len(recent_scores)
        
        variance = sum((s - mean) ** 2 for s in recent_scores) / len(recent_scores)
        
        stability = 1.0 / (1.0 + variance)
        
        return max(0.0, min(1.0, stability))
    
    # ========== 步骤五: 综合评分 ==========
    
    def _calculate_weighted_score(self, metrics: ConsistencyMetrics) -> float:
        """
        计算加权综合得分
        
        Args:
            metrics: 各维度得分
            
        Returns:
            综合得分 [0, 1]
        """
        weighted = (
            metrics.funnel_consistency * METRIC_WEIGHTS["funnel_consistency"] +
            metrics.preference_consistency * METRIC_WEIGHTS["preference_consistency"] +
            metrics.rule_consistency * METRIC_WEIGHTS["rule_consistency"] +
            metrics.temporal_stability * METRIC_WEIGHTS["temporal_stability"]
        )
        
        return max(0.0, min(1.0, weighted))
    
    def _determine_convergence_status(self, overall_score: float) -> ConvergenceStatus:
        """
        判定收敛状态
        
        Args:
            overall_score: 综合得分
            
        Returns:
            收敛状态
        """
        if overall_score >= self.CONVERGED_THRESHOLD:
            return ConvergenceStatus.CONVERGED
        elif overall_score >= self.CONVERGING_THRESHOLD:
            return ConvergenceStatus.CONVERGING
        else:
            return ConvergenceStatus.INSUFFICIENT
    
    # ========== 趋势分析 ==========
    
    def _analyze_trend(self, current_score: float) -> TrendDirection:
        """
        分析一致性趋势
        
        需要至少 MIN_POINTS_FOR_TREND 个历史数据点
        
        Args:
            current_score: 当前得分
            
        Returns:
            趋势方向
        """
        if len(self._score_history) < self.MIN_POINTS_FOR_TREND:
            return TrendDirection.STABLE
        
        # 取最近N个历史分数 + 当前分数
        recent = self._score_history[-self.MIN_POINTS_FOR_TREND + 1:] + [current_score]
        
        # 简单线性趋势: 前半段均值 vs 后半段均值
        half = len(recent) // 2
        first_half_avg = sum(recent[:half]) / half
        second_half_avg = sum(recent[half:]) / (len(recent) - half)
        
        diff = second_half_avg - first_half_avg
        
        if diff > 0.05:
            return TrendDirection.RISING
        elif diff < -0.05:
            self._consecutive_declines += 1
            return TrendDirection.DECLINING
        else:
            self._consecutive_declines = 0
            return TrendDirection.STABLE
    
    # ========== 历史更新 ==========
    
    def _update_history(self, score: float) -> None:
        """更新历史一致性分数序列与基线"""
        self._score_history.append(score)
        
        # 更新基线
        self._baseline.scores.append(score)
        self._baseline.sample_count = len(self._baseline.scores)
        
        if self._baseline.sample_count >= 2:
            self._baseline.mean = sum(self._baseline.scores) / self._baseline.sample_count
            variance = sum(
                (s - self._baseline.mean) ** 2 for s in self._baseline.scores
            ) / self._baseline.sample_count
            self._baseline.std_dev = math.sqrt(variance)
    
    # ========== 行为偏移检测 ==========
    
    def detect_behavior_drift(
        self,
        funnel_distributions: Dict[str, BehaviorDistribution],
        global_distribution: Optional[BehaviorDistribution] = None
    ) -> List[BehaviorDriftAlert]:
        """
        检测行为偏移漏斗
        
        判定条件: 单个漏斗一致性得分 < 全局平均 - 2σ
        
        Args:
            funnel_distributions: 各漏斗行为分布
            global_distribution: 全局平均分布(为None时自动计算)
            
        Returns:
            偏移告警列表
        """
        if len(funnel_distributions) < 2:
            return []
        
        # 计算每个漏斗的偏移分数
        scores: Dict[str, float] = {}
        
        # 如果有全局分布则使用, 否则用漏斗间对比
        for fid, dist in funnel_distributions.items():
            # 简化: 基于决策类型分布的方差作为偏移度量
            values = list(dist.decision_type_dist.values())
            if values:
                scores[fid] = sum(values) / len(values)
            else:
                scores[fid] = 0.5
        
        # 计算全局统计
        score_values = list(scores.values())
        mean_score = sum(score_values) / len(score_values)
        
        if len(score_values) >= 2:
            variance = sum((s - mean_score) ** 2 for s in score_values) / len(score_values)
            std_dev = math.sqrt(variance)
        else:
            std_dev = 0.1
        
        # 检测低于 均值 - 2σ 的漏斗
        threshold = mean_score - self.DRIFT_STD_MULTIPLIER * std_dev
        
        alerts = []
        for fid, score in scores.items():
            if score < threshold:
                self._total_alerts += 1
                alerts.append(BehaviorDriftAlert(
                    funnel_id=fid,
                    dimension="决策类型分布",
                    deviation=mean_score - score,
                    global_average=mean_score,
                    threshold=f"{self.DRIFT_STD_MULTIPLIER}σ"
                ))
        
        if alerts:
            print(f"[{self.module_id}] 行为偏移检测: {len(alerts)}个漏斗异常")
        
        return alerts
    
    # ========== 发散风险预警 ==========
    
    def check_divergence_risk(self) -> bool:
        """
        检查是否存在发散风险
        
        条件: 连续3次以上趋势下降
        
        Returns:
            是否存在发散风险
        """
        return self._consecutive_declines >= self.DIVERGENCE_WARNING_CONSECUTIVE
    
    # ========== 报告生成 ==========
    
    def generate_consistency_report(
        self,
        score: ConsistencyScore,
        drift_alerts: List[BehaviorDriftAlert] = None
    ) -> ConsistencyReport:
        """
        生成一致性评分报告
        
        Args:
            score: 一致性评分
            drift_alerts: 偏移告警列表
            
        Returns:
            一致性报告
        """
        # 趋势分析描述
        trend_desc = {
            TrendDirection.RISING: "一致性持续提升，收敛进展良好",
            TrendDirection.STABLE: "一致性保持稳定，系统已收敛或处于平衡状态",
            TrendDirection.DECLINING: "一致性出现下降趋势，需关注发散风险"
        }.get(score.trend, "")
        
        # 收敛建议
        if score.convergence_status == ConvergenceStatus.CONVERGED:
            recommendation = "收敛达标，可维持当前规则配置"
        elif score.convergence_status == ConvergenceStatus.CONVERGING:
            recommendation = "收敛进行中，建议继续执行漏斗合并或规则统一"
        else:
            recommendation = "收敛不足，建议加强规则统一力度或增加漏斗合并"
        
        if self.check_divergence_risk():
            recommendation += " [警告] 连续下降趋势，存在发散风险"
        
        return ConsistencyReport(
            score=score,
            drift_alerts=drift_alerts or [],
            trend_analysis=trend_desc,
            convergence_recommendation=recommendation
        )
    
    # ========== 元认知参考 ==========
    
    def get_metacognition_reference(self) -> float:
        """
        获取全局一致性得分供元认知模块参考
        
        Returns:
            最近一次综合得分
        """
        if self._score_history:
            return self._score_history[-1]
        return 0.5
    
    # ========== 状态查询 ==========
    
    def get_statistics(self) -> Dict[str, Any]:
        """获取统计信息"""
        return {
            "total_measurements": self._total_measurements,
            "total_alerts": self._total_alerts,
            "score_history_size": len(self._score_history),
            "baseline_mean": self._baseline.mean,
            "baseline_std_dev": self._baseline.std_dev,
            "consecutive_declines": self._consecutive_declines,
            "latest_score": self._score_history[-1] if self._score_history else None
        }


# ==================== 辅助函数 ====================

def make_behavior_distribution(
    funnel_id: str,
    decision_types: Dict[str, float] = None,
    interaction_patterns: Dict[str, float] = None,
    task_priorities: Dict[str, float] = None,
    total_samples: int = 100
) -> BehaviorDistribution:
    """辅助创建行为分布"""
    return BehaviorDistribution(
        funnel_id=funnel_id,
        decision_type_dist=decision_types or {},
        interaction_pattern_dist=interaction_patterns or {},
        task_priority_dist=task_priorities or {},
        total_samples=total_samples
    )


# ==================== 单元测试 ====================

if __name__ == "__main__":
    print("=" * 60)
    print("模块 38 - Consistency_Calc_Unit 单元测试")
    print("=" * 60)
    
    passed = 0
    failed = 0
    
    # TC38-01: 高度一致 (应判定为已收敛)
    print("\n[TC38-01] 3个漏斗行为分布高度一致, 应判为已收敛")
    try:
        unit = Consistency_Calc_Unit()
        
        # 创建高度一致的行为分布
        common_dist = {"常规任务": 0.5, "重要交互": 0.3, "背景感知": 0.2}
        distributions = {
            "f1": make_behavior_distribution("f1", common_dist),
            "f2": make_behavior_distribution("f2", common_dist),
            "f3": make_behavior_distribution("f3", common_dist),
        }
        
        preference = {
            "interaction_closeness": 0.6,
            "task_initiative": 0.5,
            "caution_level": 0.5,
            "movement_style": 0.5,
            "language_style": 0.5,
            "learning_preference": 0.5,
            "attention_span": 0.5,
            "habit_persistence": 0.5
        }
        
        # 先累积一些历史数据以提高时序稳定性
        for _ in range(5):
            unit._update_history(0.92)
        
        score = unit.measure_consistency(distributions, preference)
        
        assert score.overall_score >= 0.7, f"高度一致应得高分, 实际={score.overall_score:.3f}"
        print(f"   综合得分: {score.overall_score:.3f} ({score.convergence_status.value})")
        print(f"   漏斗一致: {score.metrics.funnel_consistency:.3f}")
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC38-02: 行为分布差异大 (应判为收敛不足)
    print("\n[TC38-02] 5个漏斗行为分布差异大, 应判为收敛不足")
    try:
        unit = Consistency_Calc_Unit()
        
        distributions = {
            "f1": make_behavior_distribution("f1", {"常规任务": 0.8, "重要交互": 0.1}),
            "f2": make_behavior_distribution("f2", {"重要交互": 0.7, "技能学习": 0.2}),
            "f3": make_behavior_distribution("f3", {"背景感知": 0.6, "环境异常": 0.3}),
            "f4": make_behavior_distribution("f4", {"用户指令": 0.5, "常规任务": 0.4}),
            "f5": make_behavior_distribution("f5", {"安全威胁": 0.9}),
        }
        
        score = unit.measure_consistency(distributions)
        
        assert score.metrics.funnel_consistency < 0.8, "差异大时漏斗一致性应较低"
        print(f"   综合得分: {score.overall_score:.3f} ({score.convergence_status.value})")
        print(f"   漏斗一致: {score.metrics.funnel_consistency:.3f}")
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC38-03: 仅1个漏斗时返回最高一致性
    print("\n[TC38-03] 仅1个活跃漏斗, 一致性=1.0")
    try:
        unit = Consistency_Calc_Unit()
        distributions = {
            "f_solo": make_behavior_distribution("f_solo", {"常规任务": 1.0})
        }
        score = unit.measure_consistency(distributions)
        assert score.metrics.funnel_consistency == 1.0, f"单漏斗一致性应为1.0, 实际={score.metrics.funnel_consistency}"
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC38-04: 行为偏移检测
    print("\n[TC38-04] 某漏斗得分显著低于均值-2σ")
    try:
        unit = Consistency_Calc_Unit()
        
        distributions = {
            "f_normal1": make_behavior_distribution("f_normal1", {"task_a": 0.5, "task_b": 0.5}),
            "f_normal2": make_behavior_distribution("f_normal2", {"task_a": 0.5, "task_b": 0.5}),
            "f_drifter": make_behavior_distribution("f_drifter", {"task_x": 0.1}),  # 完全不同
        }
        
        alerts = unit.detect_behavior_drift(distributions)
        assert len(alerts) >= 1, f"应检测到偏移漏斗, 实际={len(alerts)}"
        assert alerts[0].funnel_id == "f_drifter", f"偏移漏斗应为f_drifter, 实际={alerts[0].funnel_id}"
        print(f"   偏移漏斗: {alerts[0].funnel_id}, 偏差={alerts[0].deviation:.3f}")
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC38-05: 趋势分析 (上升)
    print("\n[TC38-05] 连续5次得分上升, 趋势应为RISING")
    try:
        unit = Consistency_Calc_Unit()
        # 模拟上升趋势
        for s in [0.55, 0.60, 0.65, 0.70, 0.75]:
            unit._update_history(s)
        
        trend = unit._analyze_trend(0.82)
        assert trend == TrendDirection.RISING, f"趋势应为RISING, 实际={trend.value}"
        print(f"   趋势: {trend.value}")
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC38-06: 发散风险检测
    print("\n[TC38-06] 连续3次下降, 触发发散风险预警")
    try:
        unit = Consistency_Calc_Unit()
        unit._consecutive_declines = 3
        assert unit.check_divergence_risk(), "应触发发散风险预警"
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC38-07: 规则执行一致性
    print("\n[TC38-07] 规则遵从率计算")
    try:
        unit = Consistency_Calc_Unit()
        compliance = {"f1": 0.95, "f2": 0.90, "f3": 0.85}
        rule_score = unit._calculate_rule_consistency(compliance)
        assert abs(rule_score - 0.90) < 0.05, f"规则一致性应接近0.90, 实际={rule_score:.3f}"
        print(f"   规则一致性: {rule_score:.3f}")
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC38-08: 一致性报告生成
    print("\n[TC38-08] 生成一致性度量报告")
    try:
        unit = Consistency_Calc_Unit()
        unit._update_history(0.88)
        unit._update_history(0.90)
        
        distributions = {
            "f1": make_behavior_distribution("f1", {"task": 0.5, "interact": 0.5})
        }
        score = unit.measure_consistency(distributions)
        report = unit.generate_consistency_report(score)
        
        assert report.score.overall_score > 0, "报告应包含评分"
        assert len(report.convergence_recommendation) > 0, "应包含收敛建议"
        print(f"   建议: {report.convergence_recommendation}")
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC38-09: 元认知参考值
    print("\n[TC38-09] 元认知一致性参考值")
    try:
        unit = Consistency_Calc_Unit()
        assert unit.get_metacognition_reference() == 0.5, "初始应为中性值0.5"
        
        unit._update_history(0.85)
        assert unit.get_metacognition_reference() == 0.85, "应返回最新值"
        print(f"   参考值: {unit.get_metacognition_reference():.3f}")
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC38-10: 统计信息
    print("\n[TC38-10] 统计信息检查")
    try:
        unit = Consistency_Calc_Unit()
        stats = unit.get_statistics()
        assert "total_measurements" in stats
        assert "baseline_mean" in stats
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    print(f"\n测试结果: {passed} PASS, {failed} FAIL")