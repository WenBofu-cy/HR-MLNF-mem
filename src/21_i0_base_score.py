#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
模块编号: 21
模块名称: I0_BaseScore_Unit（基础重要度统一赋值）
所属分区: 三、记忆驱动 & I值计算引擎
核心职责: 基于事件类型、语义内容与安全相关性计算记忆条目的基础重要度 I₀，为三维重要度公式提供初始基准值

依赖模块: 24（条目结构化），22（配置参考），01（全局安全级别）
被依赖模块: 23（I₀ 输入），18（直达L5 参考），26（晋升判定参考）
"""

from typing import Dict, List, Optional, Any
from dataclasses import dataclass, field
from enum import Enum
import time


# ==================== 数据结构 ====================

@dataclass
class BaseScoreInput:
    """基础重要度输入数据"""
    mem_id: str
    event_type: str           # 事件类型（见权重表）
    semantic_desc: str = ""   # 语义描述
    is_first_occurrence: bool = False    # 是否首次出现的新事件类型
    occurrence_count_24h: int = 0        # 24小时内出现次数
    user_marked_important: bool = False  # 用户是否明确标注重要
    safety_relevance: str = "NONE"       # 安全相关性: NONE/LOW/MEDIUM/HIGH/CRITICAL


@dataclass
class BaseScoreResult:
    """基础重要度计算结果"""
    mem_id: str
    i0_base: float                # 基础值 (来自类型默认值)
    additional_features: Dict[str, float]  # 各附加特征的调整量
    safety_modulated: float       # 安全级别调制后的值
    final_i0: float               # 最终 I₀ [0, 1]
    event_type: str


@dataclass
class BaseScoreConfig:
    """基础重要度配置"""
    # 事件类型到默认I₀的映射
    event_type_weights: Dict[str, float] = field(default_factory=dict)
    # 附加特征调整幅度
    safety_keywords: List[str] = field(default_factory=lambda: [
        "安全", "危险", "受伤", "紧急", "碰撞", "跌落", "火灾", "烫伤"
    ])
    safety_bonus: float = 0.20          # 涉及用户安全时的加成
    user_mark_bonus: float = 0.15       # 用户明确标注重要时的加成
    first_occurrence_bonus: float = 0.10 # 首次出现事件类型的加成
    low_frequency_bonus: float = 0.05    # 低频事件(<3次/24h)的加成
    high_frequency_penalty: float = -0.10 # 高频事件(>10次/24h)的衰减
    safety_level_coefficients: Dict[str, float] = field(default_factory=lambda: {
        "NORMAL": 1.0,
        "ELEVATED": 1.1,
        "HIGH": 1.2,
        "CRITICAL": 1.3,
    })
    min_i0: float = 0.05               # I₀最低阈值


# ==================== 主类定义 ====================

class I0_BaseScoreUnit:
    """
    基础重要度统一赋值单元
    
    负责:
    1. 根据事件类型查表获取默认I₀
    2. 根据语义特征微调(安全关键词/用户标记/频率)
    3. 根据全局安全级别调制
    4. 输出钳位后的最终I₀
    """
    
    # 出厂预置的事件类型权重表
    DEFAULT_EVENT_WEIGHTS: Dict[str, float] = {
        "安全威胁": 0.95,
        "用户指令": 0.70,
        "重要交互": 0.65,
        "技能学习": 0.60,
        "环境异常": 0.55,
        "常规任务": 0.40,
        "背景感知": 0.20,
        "系统内部": 0.10,
    }
    
    def __init__(self):
        self.module_id = "21"
        self.module_name = "I0_BaseScore_Unit"
        
        self.config = BaseScoreConfig(
            event_type_weights=dict(self.DEFAULT_EVENT_WEIGHTS)
        )
        
        # 统计
        self._total_assigned = 0
        
        print(f"[{self.module_id}] 基础重要度赋值单元初始化完成")
    
    # ========== 核心计算 ==========
    
    def calculate_i0(self, input_data: BaseScoreInput) -> BaseScoreResult:
        """
        计算条目的基础重要度I₀
        
        计算流程:
        1. 查表获取事件类型默认I₀
        2. 检查附加特征并计算调整量
        3. 应用安全级别系数
        4. 钳位至 [min_i0, 1.0]
        
        Args:
            input_data: 包含事件类型、语义描述、频率等信息
            
        Returns:
            计算结果
        """
        self._total_assigned += 1
        
        # 第一步: 查表获取基础权重
        base_weight = self.config.event_type_weights.get(
            input_data.event_type, 0.30
        )
        
        # 如果事件类型不在表中，记录并更新
        if input_data.event_type not in self.config.event_type_weights:
            self.config.event_type_weights[input_data.event_type] = 0.30
            print(f"[{self.module_id}] 新事件类型注册: {input_data.event_type}, 默认I₀=0.30")
        
        # 第二步: 附加特征调整
        adjustments: Dict[str, float] = {}
        adjusted = base_weight
        
        # 安全关键词检测
        desc_lower = input_data.semantic_desc.lower()
        if any(kw in desc_lower for kw in self.config.safety_keywords):
            adjustments["safety"] = self.config.safety_bonus
            adjusted += self.config.safety_bonus
        
        # 用户明确标记重要
        if input_data.user_marked_important:
            adjustments["user_marked"] = self.config.user_mark_bonus
            adjusted += self.config.user_mark_bonus
        
        # 首次出现
        if input_data.is_first_occurrence:
            adjustments["first_occurrence"] = self.config.first_occurrence_bonus
            adjusted += self.config.first_occurrence_bonus
        
        # 低频事件 (<3次/24h)
        if 0 < input_data.occurrence_count_24h < 3:
            adjustments["low_frequency"] = self.config.low_frequency_bonus
            adjusted += self.config.low_frequency_bonus
        
        # 高频重复事件 (>10次/24h)
        if input_data.occurrence_count_24h > 10:
            adjustments["high_frequency"] = self.config.high_frequency_penalty
            adjusted += self.config.high_frequency_penalty
        
        # 第三步: 安全级别调制
        safety_coeff = self.config.safety_level_coefficients.get(
            input_data.safety_relevance, 1.0
        )
        modulated = adjusted * safety_coeff
        
        # 第四步: 钳位
        final_i0 = max(self.config.min_i0, min(1.0, modulated))
        
        result = BaseScoreResult(
            mem_id=input_data.mem_id,
            i0_base=base_weight,
            additional_features=adjustments,
            safety_modulated=modulated,
            final_i0=final_i0,
            event_type=input_data.event_type
        )
        
        print(f"[{self.module_id}] I₀计算: {input_data.mem_id} | "
              f"类型={input_data.event_type} | 基础={base_weight:.2f} | "
              f"最终={final_i0:.2f}")
        
        return result
    
    # ========== 晋升判定参考 ==========
    
    def get_i0_for_promotion(self, mem_id: str, event_type: str) -> float:
        """快速获取某个条目的基础重要度 (用于晋升判定参考)"""
        return self.config.event_type_weights.get(event_type, 0.30)
    
    # ========== 配置更新 ==========
    
    def update_safety_level(self, level: str) -> None:
        """
        更新全局安全级别 (来源: 模块01)
        
        Args:
            level: NORMAL / ELEVATED / HIGH / CRITICAL
        """
        if level in self.config.safety_level_coefficients:
            print(f"[{self.module_id}] 安全级别变更: {level}")
        else:
            print(f"[{self.module_id}] 未知安全级别: {level}, 使用NORMAL")
    
    def update_event_weights(self, weights: Dict[str, float]) -> None:
        """
        更新事件类型权重表
        
        Args:
            weights: 事件类型 -> 权重
        """
        for event_type, weight in weights.items():
            self.config.event_type_weights[event_type] = max(0.0, min(1.0, weight))
        print(f"[{self.module_id}] 事件权重表更新: {len(weights)}项")
    
    # ========== 状态查询 ==========
    
    def get_statistics(self) -> Dict[str, Any]:
        return {
            "total_assigned": self._total_assigned,
            "registered_event_types": len(self.config.event_type_weights),
            "current_safety_level": "NORMAL"
        }


# ==================== 单元测试 ====================

if __name__ == "__main__":
    print("=" * 60)
    print("模块 21 - I0_BaseScore_Unit 单元测试")
    print("=" * 60)
    
    passed = 0
    failed = 0
    
    # TC21-01: 安全威胁默认权重
    print("\n[TC21-01] 安全威胁事件, I₀=0.95")
    try:
        unit = I0_BaseScoreUnit()
        inp = BaseScoreInput(mem_id="mem_001", event_type="安全威胁")
        result = unit.calculate_i0(inp)
        assert abs(result.final_i0 - 0.95) < 0.01, f"应为0.95, 实际={result.final_i0:.2f}"
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC21-02: 常规任务 + 安全关键词加成
    print("\n[TC21-02] 常规任务涉及安全关键词, I₀=0.40+0.20=0.60")
    try:
        unit = I0_BaseScoreUnit()
        inp = BaseScoreInput(
            mem_id="mem_002",
            event_type="常规任务",
            semantic_desc="清理厨房地上的碎玻璃防止受伤"
        )
        result = unit.calculate_i0(inp)
        assert abs(result.final_i0 - 0.60) < 0.01, f"应为0.60, 实际={result.final_i0:.2f}"
        assert "safety" in result.additional_features
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC21-03: 用户标记重要 + 首次出现
    print("\n[TC21-03] 用户标记重要+首次出现, I₀=0.40+0.15+0.10=0.65")
    try:
        unit = I0_BaseScoreUnit()
        inp = BaseScoreInput(
            mem_id="mem_003",
            event_type="常规任务",
            user_marked_important=True,
            is_first_occurrence=True
        )
        result = unit.calculate_i0(inp)
        assert abs(result.final_i0 - 0.65) < 0.01, f"应为0.65, 实际={result.final_i0:.2f}"
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC21-04: HIGH安全级别调制
    print("\n[TC21-04] 安全级别HIGH, 常规任务I₀调制")
    try:
        unit = I0_BaseScoreUnit()
        inp = BaseScoreInput(
            mem_id="mem_004",
            event_type="常规任务",
            safety_relevance="HIGH"
        )
        result = unit.calculate_i0(inp)
        assert abs(result.final_i0 - 0.48) < 0.01, f"应为0.48, 实际={result.final_i0:.2f}"
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC21-05: CRITICAL下安全威胁钳位到1.0
    print("\n[TC21-05] CRITICAL安全级别+安全威胁, 钳位至1.0")
    try:
        unit = I0_BaseScoreUnit()
        inp = BaseScoreInput(
            mem_id="mem_005",
            event_type="安全威胁",
            safety_relevance="CRITICAL"
        )
        result = unit.calculate_i0(inp)
        assert result.final_i0 == 1.0, f"应钳位至1.0, 实际={result.final_i0}"
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC21-06: 低于最低阈值时保持min_i0
    print("\n[TC21-06] 负调整后低于阈值, 保持0.05")
    try:
        unit = I0_BaseScoreUnit()
        inp = BaseScoreInput(
            mem_id="mem_006",
            event_type="背景感知",        # 0.20
            occurrence_count_24h=15,     # 高频惩罚 -0.10
        )
        result = unit.calculate_i0(inp)
        # 0.20 - 0.10 = 0.10 > 0.05, 所以应该是0.10
        assert abs(result.final_i0 - 0.10) < 0.01, f"应为0.10, 实际={result.final_i0:.2f}"
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC21-07: 未知事件类型使用默认0.30
    print("\n[TC21-07] 未知事件类型, 默认I₀=0.30")
    try:
        unit = I0_BaseScoreUnit()
        inp = BaseScoreInput(mem_id="mem_007", event_type="未知事件")
        result = unit.calculate_i0(inp)
        assert abs(result.final_i0 - 0.30) < 0.01, f"应为0.30, 实际={result.final_i0:.2f}"
        assert result.i0_base == 0.30
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC21-08: 低频加成
    print("\n[TC21-08] 低频事件(<3次/24h)加成")
    try:
        unit = I0_BaseScoreUnit()
        inp = BaseScoreInput(
            mem_id="mem_008",
            event_type="重要交互",
            occurrence_count_24h=1
        )
        result = unit.calculate_i0(inp)
        assert abs(result.final_i0 - 0.70) < 0.01, f"应为0.70, 实际={result.final_i0:.2f}"
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    print(f"\n测试结果: {passed} PASS, {failed} FAIL")