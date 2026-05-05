#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
模块编号: 19
模块名称: Driver_V_Meaning（意义标签价值驱动单元）
所属分区: 三、记忆驱动 & I值计算引擎
核心职责: 计算意义标签对记忆重要度的贡献值 V，为三维重要度公式提供意义维度的量化输入

依赖模块: 10（意义标签集），22（权重系数 β），50（用户自定义标签）
被依赖模块: 23（V 值输入），26（晋升判定参考）
"""

from typing import Dict, List, Optional, Any
from dataclasses import dataclass, field
from enum import Enum
import time


# ==================== 数据结构 ====================

@dataclass
class MeaningTag:
    """意义标签定义"""
    tag_name: str
    weight: float            # 标签权重 [0, 1]
    category: str = ""       # 标签类别: identity/goal/safety


@dataclass
class BoundTagItem:
    """已绑定标签的条目"""
    mem_id: str
    bound_tags: List[str]
    bind_time: float = field(default_factory=time.time)


@dataclass
class VCalculationResult:
    """V值计算结果 (发送给23号)"""
    mem_id: str
    v_value: float                    # 最终V值 [0, 1]
    matched_tags: List[str]           # 匹配到的标签列表
    max_weight: float                 # 最高标签权重
    beta: float                       # 使用的β系数
    calculation_detail: str = ""      # 计算详情


@dataclass
class VCalculationLog:
    """V值计算详情日志 (推送给55号)"""
    mem_id: str
    matched_tags: List[str]
    tag_weights: Dict[str, float]
    max_weight: float
    beta: float
    final_v: float
    timestamp: float = field(default_factory=time.time)


# ==================== 主类定义 ====================

class Driver_V_Meaning:
    """
    意义标签价值驱动单元
    
    负责:
    1. 维护本地意义标签库缓存
    2. 根据条目的绑定标签计算V值
    3. 处理用户自定义标签优先
    4. 应用β系数调制
    5. 提供V值给23号模块进行重要度计算
    """
    
    # 系统预置标签及默认权重
    DEFAULT_TAGS: Dict[str, float] = {
        "安全底线": 1.0,
        "核心身份": 0.9,
        "长期目标": 0.8,
        "重要偏好": 0.7,
        "日常任务": 0.3,
        "临时信息": 0.1,
    }
    
    # 默认β系数 (模块22未下发时使用)
    DEFAULT_BETA = 0.35
    
    def __init__(self):
        self.module_id = "19"
        self.module_name = "Driver_V_Meaning"
        
        # 标签库: tag_name -> weight
        self._tag_library: Dict[str, float] = dict(self.DEFAULT_TAGS)
        
        # 用户自定义标签覆盖: mem_id -> {tag_name: weight}
        self._user_overrides: Dict[str, Dict[str, float]] = {}
        
        # 当前β系数
        self.beta: float = self.DEFAULT_BETA
        
        # 统计
        self._total_calculations = 0
        
        print(f"[{self.module_id}] 意义标签驱动单元初始化, "
              f"标签库大小={len(self._tag_library)}, β={self.beta}")
    
    # ========== 标签库管理 ==========
    
    def update_tag_library(self, tags: Dict[str, float]) -> None:
        """
        更新标签库 (来源: 模块10或模块01)
        
        Args:
            tags: 标签名 → 权重 的映射
        """
        for tag_name, weight in tags.items():
            if 0.0 <= weight <= 1.0:
                self._tag_library[tag_name] = weight
            else:
                # 钳位到[0, 1]
                self._tag_library[tag_name] = max(0.0, min(1.0, weight))
                print(f"[{self.module_id}] 标签权重钳位: {tag_name} → {self._tag_library[tag_name]}")
        
        print(f"[{self.module_id}] 标签库更新: 当前{len(self._tag_library)}个标签")
    
    def add_user_override(self, mem_id: str, custom_tags: Dict[str, float]) -> None:
        """
        添加用户自定义标签覆盖 (来源: 模块50)
        
        用户标签权重优先于系统标签
        
        Args:
            mem_id: 记忆条目ID
            custom_tags: 自定义标签及权重
        """
        # 钳位并存储
        clamped = {}
        for tag, weight in custom_tags.items():
            clamped[tag] = max(0.0, min(1.0, weight))
        
        self._user_overrides[mem_id] = clamped
        print(f"[{self.module_id}] 用户自定义标签: {mem_id} → {clamped}")
    
    # ========== β系数管理 ==========
    
    def update_beta(self, beta: float) -> None:
        """
        更新权重系数β (来源: 模块22)
        
        Args:
            beta: 新β值 [0, 1]
        """
        if 0.0 <= beta <= 1.0:
            self.beta = beta
            print(f"[{self.module_id}] β系数更新: {beta}")
        else:
            print(f"[{self.module_id}] β值超出范围: {beta}, 保持原值")
    
    # ========== V值计算 ==========
    
    def calculate_v(
        self, mem_id: str, bound_tags: List[str]
    ) -> VCalculationResult:
        """
        计算条目的意义标签贡献值V
        
        计算公式:
        - V_base = max(已绑定标签的权重)  多标签取最高权重，非累加
        - V_modulated = V_base × β
        - V_final = clamp(V_modulated, 0.0, 1.0)
        
        用户自定义标签权重优先于系统标签
        
        Args:
            mem_id: 记忆条目ID
            bound_tags: 已绑定的标签列表
            
        Returns:
            V值计算结果
        """
        self._total_calculations += 1
        
        # 检查用户自定义覆盖
        if mem_id in self._user_overrides:
            override = self._user_overrides[mem_id]
            # 用户标签直接使用，不再从系统标签库获取
            if override:
                max_weight = max(override.values())
                matched_tags = list(override.keys())
                
                v_modulated = max_weight * self.beta
                v_final = max(0.0, min(1.0, v_modulated))
                
                result = VCalculationResult(
                    mem_id=mem_id,
                    v_value=v_final,
                    matched_tags=matched_tags,
                    max_weight=max_weight,
                    beta=self.beta,
                    calculation_detail=f"用户标签优先: max({override})={max_weight:.2f} × β({self.beta}) = {v_final:.4f}"
                )
                print(f"[{self.module_id}] V值(用户覆盖): {mem_id} → {v_final:.4f}")
                return result
        
        # 无绑定标签 → V = 0
        if not bound_tags:
            result = VCalculationResult(
                mem_id=mem_id,
                v_value=0.0,
                matched_tags=[],
                max_weight=0.0,
                beta=self.beta,
                calculation_detail="无绑定标签, V=0"
            )
            print(f"[{self.module_id}] V值(无标签): {mem_id} → 0.0")
            return result
        
        # 从标签库中查询每个标签的权重
        tag_weights: Dict[str, float] = {}
        matched_tags: List[str] = []
        max_weight = 0.0
        
        for tag in bound_tags:
            if tag in self._tag_library:
                weight = self._tag_library[tag]
                tag_weights[tag] = weight
                matched_tags.append(tag)
                max_weight = max(max_weight, weight)
            else:
                # 未知标签，使用默认权重0.1并自动添加到标签库
                tag_weights[tag] = 0.1
                matched_tags.append(tag)
                self._tag_library[tag] = 0.1
                print(f"[{self.module_id}] 未知标签自动添加: {tag}, 权重=0.1")
                max_weight = max(max_weight, 0.1)
        
        # 应用β调制
        v_modulated = max_weight * self.beta
        v_final = max(0.0, min(1.0, v_modulated))
        
        result = VCalculationResult(
            mem_id=mem_id,
            v_value=v_final,
            matched_tags=matched_tags,
            max_weight=max_weight,
            beta=self.beta,
            calculation_detail=f"max({tag_weights})={max_weight:.2f} × β({self.beta}) = {v_final:.4f}"
        )
        
        print(f"[{self.module_id}] V值(自动): {mem_id} → {v_final:.4f} "
              f"(标签={matched_tags}, 最高权重={max_weight:.2f})")
        
        return result
    
    # ========== 晋升判定参考 ==========
    
    def get_v_for_promotion(self, mem_id: str, bound_tags: List[str]) -> float:
        """
        为模块26晋升判定提供V值
        
        简化接口，直接返回V值浮点数
        
        Args:
            mem_id: 记忆条目ID
            bound_tags: 已绑定的标签列表
            
        Returns:
            V值 [0, 1]
        """
        result = self.calculate_v(mem_id, bound_tags)
        return result.v_value
    
    # ========== 日志 ==========
    
    def generate_calculation_log(
        self, result: VCalculationResult
    ) -> VCalculationLog:
        """
        生成V值计算详情日志 (推送给55号模块)
        
        Args:
            result: V值计算结果
            
        Returns:
            日志条目
        """
        # 重建标签权重映射
        tag_weights = {}
        for tag in result.matched_tags:
            tag_weights[tag] = self._tag_library.get(tag, 0.1)
        
        return VCalculationLog(
            mem_id=result.mem_id,
            matched_tags=result.matched_tags,
            tag_weights=tag_weights,
            max_weight=result.max_weight,
            beta=result.beta,
            final_v=result.v_value
        )
    
    # ========== 状态查询 ==========
    
    def get_tag_library(self) -> Dict[str, float]:
        """获取当前标签库快照"""
        return dict(self._tag_library)
    
    def clear_user_overrides(self) -> int:
        """清除所有用户自定义标签覆盖"""
        count = len(self._user_overrides)
        self._user_overrides.clear()
        return count
    
    def get_statistics(self) -> Dict[str, Any]:
        """获取统计信息"""
        return {
            "total_calculations": self._total_calculations,
            "tag_library_size": len(self._tag_library),
            "user_overrides": len(self._user_overrides),
            "beta": self.beta
        }


# ==================== 单元测试 ====================

if __name__ == "__main__":
    print("=" * 60)
    print("模块 19 - Driver_V_Meaning 单元测试")
    print("=" * 60)
    
    passed = 0
    failed = 0
    
    # TC19-01: 单个标签计算V值
    print("\n[TC19-01] 条目绑定'安全底线', β=0.35")
    try:
        driver = Driver_V_Meaning()
        driver.update_beta(0.35)
        
        result = driver.calculate_v("mem_001", ["安全底线"])
        assert abs(result.v_value - 0.35) < 0.01, f"V应为0.35, 实际={result.v_value:.4f}"
        assert result.max_weight == 1.0, "最高权重应为1.0"
        assert "安全底线" in result.matched_tags
        print(f"   V值={result.v_value:.4f}")
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC19-02: 多标签取最高权重
    print("\n[TC19-02] 绑定多个标签, 取最高权重")
    try:
        driver = Driver_V_Meaning()
        driver.update_beta(0.35)
        
        result = driver.calculate_v(
            "mem_002",
            ["安全底线", "日常任务", "重要偏好"]
        )
        assert abs(result.v_value - 0.35) < 0.01, f"V应为0.35(安全底线1.0×0.35), 实际={result.v_value:.4f}"
        assert result.max_weight == 1.0
        print(f"   V值={result.v_value:.4f}, 最高权重标签={[t for t in result.matched_tags if driver._tag_library.get(t)==1.0]}")
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC19-03: 无绑定标签
    print("\n[TC19-03] 条目无绑定标签, V=0")
    try:
        driver = Driver_V_Meaning()
        result = driver.calculate_v("mem_003", [])
        assert result.v_value == 0.0, f"V应为0, 实际={result.v_value}"
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC19-04: 用户自定义标签优先
    print("\n[TC19-04] 用户自定义标签覆盖系统标签")
    try:
        driver = Driver_V_Meaning()
        driver.update_beta(1.0)  # β=1便于验证
        
        # 设置用户自定义标签
        driver.add_user_override("mem_004", {"重要回忆": 0.85})
        
        # 系统标签中有"日常任务"权重0.3, 但用户覆盖了
        result = driver.calculate_v("mem_004", ["日常任务"])
        
        # 应使用用户自定义的标签权重0.85
        assert abs(result.v_value - 0.85) < 0.01, f"V应为0.85(用户标签), 实际={result.v_value:.4f}"
        assert "用户标签优先" in result.calculation_detail
        print(f"   V值={result.v_value:.4f}")
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC19-05: β系数调制
    print("\n[TC19-05] β=0.5, '重要偏好'(0.7) → V=0.35")
    try:
        driver = Driver_V_Meaning()
        driver.update_beta(0.5)
        
        result = driver.calculate_v("mem_005", ["重要偏好"])
        assert abs(result.v_value - 0.35) < 0.01, f"V应为0.35, 实际={result.v_value:.4f}"
        assert result.beta == 0.5
        print(f"   V值={result.v_value:.4f}")
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC19-06: 未知标签自动添加并使用默认权重
    print("\n[TC19-06] 未知标签自动添加, 权重=0.1")
    try:
        driver = Driver_V_Meaning()
        driver.update_beta(1.0)
        
        result = driver.calculate_v("mem_006", ["全新的未知标签"])
        assert abs(result.v_value - 0.1) < 0.01, f"V应为0.1, 实际={result.v_value:.4f}"
        assert "全新的未知标签" in driver._tag_library, "未知标签应加入标签库"
        assert driver._tag_library["全新的未知标签"] == 0.1, "默认权重应为0.1"
        print(f"   V值={result.v_value:.4f}")
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC19-07: 晋升判定参考接口
    print("\n[TC19-07] get_v_for_promotion 简化接口")
    try:
        driver = Driver_V_Meaning()
        driver.update_beta(0.35)
        
        v = driver.get_v_for_promotion("mem_007", ["核心身份", "长期目标"])
        assert abs(v - 0.315) < 0.01, f"V应为0.315(0.9×0.35), 实际={v:.4f}"
        print(f"   V值={v:.4f}")
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC19-08: 标签权重异常钳位
    print("\n[TC19-08] 标签权重值=1.5(溢出), 钳位至1.0")
    try:
        driver = Driver_V_Meaning()
        driver.update_tag_library({"溢出标签": 1.5, "负值标签": -0.3})
        
        assert driver._tag_library["溢出标签"] == 1.0, "应钳位至1.0"
        assert driver._tag_library["负值标签"] == 0.0, "应钳位至0.0"
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC19-09: 日志生成
    print("\n[TC19-09] V值计算日志生成")
    try:
        driver = Driver_V_Meaning()
        driver.update_beta(0.35)
        result = driver.calculate_v("mem_009", ["安全底线", "日常任务"])
        
        log = driver.generate_calculation_log(result)
        assert log.mem_id == "mem_009", "日志MemID应一致"
        assert abs(log.final_v - 0.35) < 0.01, "日志V值应一致"
        assert len(log.matched_tags) == 2, "应记录2个匹配标签"
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    print(f"\n测试结果: {passed} PASS, {failed} FAIL")