#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
模块编号: MEM-26 / MEM-27
模块名称: 记忆晋升双条件判定 + 层级单向搬运写入
核心职责: 判定记忆是否满足晋升条件，并执行单向搬运
"""

import time
from typing import Tuple, Optional
from dataclasses import dataclass


@dataclass
class LayerThresholds:
    """各层晋升阈值配置"""
    layer: int
    time_threshold_hours: float     # 时间阈值（小时）
    importance_threshold: float     # 重要度阈值
    
    def time_threshold_seconds(self) -> float:
        return self.time_threshold_hours * 3600


# 默认晋升阈值（与架构文档规格一致）
DEFAULT_PROMOTION_THRESHOLDS = {
    # L1 → L2: 短期记忆向近期记忆晋升
    1: LayerThresholds(layer=1, time_threshold_hours=1.0, importance_threshold=0.3),
    
    # L2 → L3: 近期记忆向中期记忆晋升
    2: LayerThresholds(layer=2, time_threshold_hours=24.0, importance_threshold=0.5),
    
    # L3 → L4: 中期记忆向长期记忆晋升
    3: LayerThresholds(layer=3, time_threshold_hours=168.0, importance_threshold=0.7),  # 7天
    
    # L4 → L5: 长期记忆向核心层晋升
    4: LayerThresholds(layer=4, time_threshold_hours=720.0, importance_threshold=0.85),  # 30天
}


class PromotionJudge:
    """
    晋升双条件判定器
    
    核心规则（来自架构文档）:
    晋升触发条件: l_{i+1} ← l_i  iff  T > τ_i  AND  I > θ_i
    
    其中:
    T = 记忆在当前层的留存时长
    τ_i = 第i层的时间衰减阈值
    I = 当前重要度
    θ_i = 第i层的重要度准入阈值
    
    两个条件必须同时满足，且只能单向晋升（不可回退）
    """
    
    def __init__(self, thresholds: dict = None):
        self.thresholds = thresholds or DEFAULT_PROMOTION_THRESHOLDS
    
    def can_promote(
        self,
        current_layer: int,
        importance_score: float,
        layer_entry_time: float
    ) -> Tuple[bool, str]:
        """
        判断记忆是否满足晋升条件
        
        Args:
            current_layer: 当前层级 (1-4)
            importance_score: 当前重要度 [0,1]
            layer_entry_time: 进入当前层的时间戳
            
        Returns:
            (是否可晋升, 原因描述)
        """
        # 已经是最高层，无需晋升
        if current_layer >= 5:
            return False, "已在核心层(L5)，无法继续晋升"
        
        # 获取目标层的阈值
        threshold = self.thresholds.get(current_layer)
        if threshold is None:
            return False, f"未找到 L{current_layer}→L{current_layer+1} 的晋升阈值配置"
        
        # 条件1: 时间阈值检查
        elapsed_seconds = time.time() - layer_entry_time
        time_ok = elapsed_seconds >= threshold.time_threshold_seconds()
        
        # 条件2: 重要度阈值检查
        importance_ok = importance_score >= threshold.importance_threshold
        
        if time_ok and importance_ok:
            return True, (
                f"满足晋升条件: "
                f"已留存 {elapsed_seconds/3600:.1f}h "
                f"(阈值 {threshold.time_threshold_hours}h), "
                f"重要度 {importance_score:.3f} "
                f"(阈值 {threshold.importance_threshold})"
            )
        elif not time_ok:
            remaining_hours = (threshold.time_threshold_seconds() - elapsed_seconds) / 3600
            return False, (
                f"时间未达标: 还需 {remaining_hours:.1f}h "
                f"(已留存 {elapsed_seconds/3600:.1f}h, "
                f"阈值 {threshold.time_threshold_hours}h)"
            )
        else:
            return False, (
                f"重要度未达标: {importance_score:.3f} "
                f"(阈值 {threshold.importance_threshold})"
            )
    
    def get_next_promotion_eta(
        self,
        current_layer: int,
        importance_score: float,
        layer_entry_time: float
    ) -> Optional[float]:
        """
        估算距离下一次晋升还需要多少秒
        
        Args:
            current_layer: 当前层级
            importance_score: 当前重要度
            layer_entry_time: 进入当前层的时间戳
            
        Returns:
            预计等待秒数，若重要度不达标则返回None
        """
        if current_layer >= 5:
            return None
        
        threshold = self.thresholds.get(current_layer)
        if threshold is None:
            return None
        
        # 重要度不达标，无法预测
        if importance_score < threshold.importance_threshold:
            return None
        
        # 计算剩余时间
        elapsed = time.time() - layer_entry_time
        remaining = threshold.time_threshold_seconds() - elapsed
        return max(0, remaining)