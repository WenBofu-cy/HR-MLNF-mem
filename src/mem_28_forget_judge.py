#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
模块编号: MEM-28 / MEM-29 / MEM-30
模块名称: 遗忘阈值判定 + 最低复用校验 + 冗余记忆删除
核心职责: 实现主动遗忘机制，选择性确定性修剪低价值信息
"""

from typing import Tuple


class ForgetJudge:
    """
    遗忘判定器
    
    核心规则（来自架构文档）:
    Forget(m)  iff  I < θ_forget  AND  Count(m) < c_min
    
    两个条件必须同时满足才触发遗忘:
    - 重要度低于遗忘阈值
    - 复用次数低于最小复用次数阈值
    
    优先保留高重要度、高复用次数的关键经验
    """
    
    # 默认遗忘阈值
    DEFAULT_FORGET_IMPORTANCE = 0.15      # 重要度低于此值可能被遗忘
    DEFAULT_MIN_REPEAT_COUNT = 3           # 复用次数低于此值可能被遗忘
    
    def __init__(
        self,
        forget_threshold: float = None,
        min_repeat_count: int = None
    ):
        """
        初始化遗忘判定器
        
        Args:
            forget_threshold: 遗忘重要度阈值 θ_forget
            min_repeat_count: 最小复用次数阈值 c_min
        """
        self.forget_threshold = forget_threshold or self.DEFAULT_FORGET_IMPORTANCE
        self.min_repeat_count = min_repeat_count or self.DEFAULT_MIN_REPEAT_COUNT
    
    def should_forget(
        self,
        importance_score: float,
        repeat_count: int,
        is_protected: bool = False,
        current_layer: int = 1
    ) -> Tuple[bool, str]:
        """
        判断一条记忆是否应该被遗忘
        
        Args:
            importance_score: 当前重要度
            repeat_count: 复用次数
            is_protected: 是否受保护
            current_layer: 当前层级
            
        Returns:
            (是否遗忘, 原因描述)
        """
        # 受保护记忆不可遗忘
        if is_protected:
            return False, "受保护记忆，不可遗忘"
        
        # 核心层(L5)记忆不可通过常规遗忘机制删除
        if current_layer >= 5:
            return False, "核心层(L5)记忆不参与常规遗忘"
        
        # 条件1: 重要度低于阈值
        importance_low = importance_score < self.forget_threshold
        
        # 条件2: 复用次数低于阈值
        repeat_low = repeat_count < self.min_repeat_count
        
        if importance_low and repeat_low:
            return True, (
                f"满足遗忘条件: "
                f"重要度 {importance_score:.3f} < {self.forget_threshold}, "
                f"复用次数 {repeat_count} < {self.min_repeat_count}"
            )
        elif not importance_low:
            return False, (
                f"重要度足够: {importance_score:.3f} ≥ {self.forget_threshold}"
            )
        else:
            return False, (
                f"复用次数足够: {repeat_count} ≥ {self.min_repeat_count}"
            )
    
    def get_retention_score(
        self,
        importance_score: float,
        repeat_count: int
    ) -> float:
        """
        计算记忆的留存价值评分
        
        评分越高越不容易被遗忘
        
        Args:
            importance_score: 重要度
            repeat_count: 复用次数
            
        Returns:
            留存价值 [0,1]
        """
        # 重要度和复用次数各占50%权重
        importance_factor = min(1.0, importance_score / max(0.01, self.forget_threshold * 2))
        repeat_factor = min(1.0, repeat_count / max(1, self.min_repeat_count * 2))
        return (importance_factor + repeat_factor) / 2.0