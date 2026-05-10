#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
模块编号: MEM-24
模块名称: 记忆条目实体单元
核心职责: 定义记忆条目的完整数据结构，是所有记忆操作的基础载体
"""

from dataclasses import dataclass, field
from enum import Enum
import time
import uuid


class MemoryLayer(Enum):
    """五层记忆层级"""
    L1_TEMPORARY = 1    # 临时层
    L2_RECENT = 2       # 近期层
    L3_MEDIUM = 3       # 中期层
    L4_LONGTERM = 4     # 长期层
    L5_CORE = 5         # 核心层
    FORGOTTEN = 0       # 已遗忘


@dataclass
class MemoryItem:
    """
    记忆条目 - 系统中所有记忆的基本单元
    
    对应架构中的记忆条目定义，包含对象、事件、行为特征、
    时间戳、重要度等核心信息
    """
    # 唯一标识
    item_id: str = field(default_factory=lambda: str(uuid.uuid4())[:12])
    
    # 内容信息
    content: str = ""                           # 记忆内容描述
    object_name: str = ""                       # 相关对象
    event_type: str = ""                        # 事件类型
    behavior_features: dict = field(default_factory=dict)  # 行为特征
    
    # 层级信息
    current_layer: MemoryLayer = MemoryLayer.L1_TEMPORARY
    
    # 时间信息
    created_at: float = field(default_factory=time.time)
    last_accessed_at: float = field(default_factory=time.time)
    last_modified_at: float = field(default_factory=time.time)
    promoted_at: dict = field(default_factory=dict)  # 各层晋升时间 {layer: timestamp}
    
    # 重要度信息
    importance_score: float = 0.5              # 综合重要度 [0,1]
    base_importance: float = 0.5               # 基础重要度
    significance_signal: float = 0.0           # 显著性信号 (S)
    meaning_tag_value: float = 0.0             # 意义标签值 (V)
    repeat_count: int = 0                      # 复用次数 (C)
    
    # 三驱动权重
    alpha: float = 0.35                        # 显著性权重
    beta: float = 0.35                         # 意义标签权重
    gamma: float = 0.30                        # 复用次数权重
    
    # 标记信息
    tags: list = field(default_factory=list)   # 标签列表
    is_protected: bool = False                 # 是否受保护（不可遗忘）
    has_direct_l5: bool = False                # 是否触发直达L5
    
    def to_dict(self) -> dict:
        """转为字典，便于存储"""
        return {
            'item_id': self.item_id,
            'content': self.content,
            'object_name': self.object_name,
            'event_type': self.event_type,
            'current_layer': self.current_layer.value,
            'importance_score': self.importance_score,
            'repeat_count': self.repeat_count,
            'tags': self.tags,
            'created_at': self.created_at,
        }
    
    def __repr__(self):
        return (f"MemoryItem(id={self.item_id}, layer=L{self.current_layer.value}, "
                f"I={self.importance_score:.3f}, content='{self.content[:30]}...')")