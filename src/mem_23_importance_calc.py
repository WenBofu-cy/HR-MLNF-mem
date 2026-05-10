#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
模块编号: MEM-23
模块名称: 综合重要度聚合计算单元 (I_Calc_Unit)
核心职责: 按照三驱动公式计算记忆条目的综合重要度
          I = I₀ + α·S + β·V + γ·C
          
          其中:
          I₀ = 基础重要度（由事件语义、任务相关性、安全显著性联合计算）
          S  = 情绪等价/显著性信号
          V  = 意义标签价值
          C  = 重复复用计数（归一化后）
"""

from typing import Optional
import math


class ImportanceCalculator:
    """
    综合重要度计算器
    
    实现架构文档中的三驱动重要度公式:
    I ← I₀ + α·S + β·V + γ·C
    
    约束: I ∈ [0,1], α + β + γ = 1.0
    """
    
    # 默认权重配置（与架构文档一致）
    DEFAULT_ALPHA = 0.35   # 显著性权重
    DEFAULT_BETA = 0.35    # 意义标签权重
    DEFAULT_GAMMA = 0.30   # 复用次数权重
    
    # 复用次数的归一化上限（超过此值后边际效益递减）
    MAX_REPEAT_COUNT = 100
    
    def __init__(self, alpha: float = None, beta: float = None, gamma: float = None):
        """
        初始化计算器
        
        Args:
            alpha: 显著性权重
            beta: 意义标签权重
            gamma: 复用次数权重
        """
        self.alpha = alpha if alpha is not None else self.DEFAULT_ALPHA
        self.beta = beta if beta is not None else self.DEFAULT_BETA
        self.gamma = gamma if gamma is not None else self.DEFAULT_GAMMA
        
        # 确保权重和为1.0
        total = self.alpha + self.beta + self.gamma
        if abs(total - 1.0) > 0.001:
            self.alpha /= total
            self.beta /= total
            self.gamma /= total
    
    def calculate_base_importance(
        self,
        event_semantics: float = 0.5,
        task_relevance: float = 0.5,
        safety_significance: float = 0.5
    ) -> float:
        """
        计算基础重要度 I₀
        
        I₀ 由三个因素联合决定:
        - 事件语义: 事件的复杂性和信息量 [0,1]
        - 任务相关性: 与当前任务的相关程度 [0,1]
        - 安全显著性: 涉及安全问题的程度 [0,1]
        
        Returns:
            基础重要度 [0,1]
        """
        # 三因素加权平均（等权重）
        i0 = (event_semantics + task_relevance + safety_significance) / 3.0
        return round(min(1.0, max(0.0, i0)), 4)
    
    def normalize_repeat_count(self, repeat_count: int) -> float:
        """
        将复用次数归一化到 [0,1]
        
        使用对数归一化，使得:
        - 0次 → 0.0
        - 10次 → ~0.7
        - 100次 → ~1.0
        
        Args:
            repeat_count: 复用次数
            
        Returns:
            归一化后的复用值 [0,1]
        """
        if repeat_count <= 0:
            return 0.0
        # 对数归一化: log(count+1) / log(MAX+1)
        normalized = math.log(repeat_count + 1) / math.log(self.MAX_REPEAT_COUNT + 1)
        return round(min(1.0, normalized), 4)
    
    def calculate_importance(
        self,
        base_importance: float,
        significance_signal: float,
        meaning_tag_value: float,
        repeat_count: int
    ) -> float:
        """
        计算综合重要度
        
        核心公式: I = I₀ + α·S + β·V + γ·C
        
        Args:
            base_importance: 基础重要度 I₀
            significance_signal: 显著性信号 S [0,1]
            meaning_tag_value: 意义标签值 V [0,1]
            repeat_count: 复用次数
            
        Returns:
            综合重要度 [0,1]
        """
        # 归一化复用次数
        normalized_c = self.normalize_repeat_count(repeat_count)
        
        # 三驱动加权求和
        importance = (
            base_importance +
            self.alpha * significance_signal +
            self.beta * meaning_tag_value +
            self.gamma * normalized_c
        )
        
        # 限制在 [0,1] 范围内
        return round(min(1.0, max(0.0, importance)), 4)
    
    def should_direct_l5(
        self,
        significance_signal: float,
        threshold: float = 0.85
    ) -> bool:
        """
        判断是否触发直达L5机制
        
        当显著性信号超过阈值时，记忆可直接写入核心层，
        实现"一次经历终身留存"
        
        Args:
            significance_signal: 显著性信号
            threshold: 触发阈值
            
        Returns:
            是否触发直达L5
        """
        return significance_signal >= threshold
    
    def get_weights(self) -> dict:
        """获取当前权重配置"""
        return {
            'alpha': self.alpha,
            'beta': self.beta,
            'gamma': self.gamma
        }