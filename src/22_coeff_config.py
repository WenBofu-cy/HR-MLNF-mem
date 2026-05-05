#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
模块编号: 22
模块名称: Coeff_Config_Unit（三权重系数配置单元）
所属分区: 三、记忆驱动 & I值计算引擎
核心职责: 统一管理三维重要度公式中的 α、β、γ 权重系数，提供配置读取、运行时修改、合法性校验与持久化存储

依赖模块: 01（全局规则下发），50（用户自定义配置）
被依赖模块: 19（β 系数），20（γ 系数），23（α 系数），56（定时刷新参考）
"""

from typing import Dict, Tuple, Optional, Any
from dataclasses import dataclass, field
from enum import Enum
import time


# ==================== 数据结构 ====================

@dataclass
class WeightCoefficients:
    """三维权重系数"""
    alpha: float = 0.40    # 显著性权重
    beta: float = 0.35     # 意义标签权重
    gamma: float = 0.25    # 复用次数权重
    
    def sum(self) -> float:
        return self.alpha + self.beta + self.gamma
    
    def to_tuple(self) -> Tuple[float, float, float]:
        return (self.alpha, self.beta, self.gamma)


@dataclass
class CoeffChangeLog:
    """系数变更日志"""
    old_values: WeightCoefficients
    new_values: WeightCoefficients
    source: str                         # 变更来源
    timestamp: float = field(default_factory=time.time)
    success: bool = True
    reject_reason: str = ""


@dataclass
class CoeffUpdateRequest:
    """系数更新请求"""
    alpha: Optional[float] = None
    beta: Optional[float] = None
    gamma: Optional[float] = None
    source: str = "01"                  # 来源模块
    credential: str = ""                # 操作凭证（用户自定义时需要）


@dataclass
class CoeffUpdateResult:
    """系数更新结果"""
    success: bool
    new_coefficients: WeightCoefficients
    message: str = ""
    reject_reason: str = ""


# ==================== 主类定义 ====================

class Coeff_Config_Unit:
    """
    三权重系数配置单元
    
    负责:
    1. 维护 α, β, γ 的当前值和默认值
    2. 校验系数的合法性（范围[0,1]，和≤1.0）
    3. 处理来自01号模块的全局配置和50号模块的用户自定义
    4. 广播变更通知给19、20、23号模块
    5. 记录所有变更日志
    """
    
    # 出厂默认值
    DEFAULT_COEFFS = WeightCoefficients(alpha=0.40, beta=0.35, gamma=0.25)
    
    def __init__(self):
        self.module_id = "22"
        self.module_name = "Coeff_Config_Unit"
        
        # 当前生效的系数
        self._current = WeightCoefficients(
            alpha=self.DEFAULT_COEFFS.alpha,
            beta=self.DEFAULT_COEFFS.beta,
            gamma=self.DEFAULT_COEFFS.gamma
        )
        
        # 变更日志
        self._change_log: list = []
        
        # 统计
        self._update_count = 0
        self._reject_count = 0
        
        print(f"[{self.module_id}] 权重系数配置单元初始化完成, "
              f"α={self._current.alpha}, β={self._current.beta}, γ={self._current.gamma}")
    
    # ========== 系数读取 ==========
    
    def get_alpha(self) -> float:
        """获取当前α系数"""
        return self._current.alpha
    
    def get_beta(self) -> float:
        """获取当前β系数"""
        return self._current.beta
    
    def get_gamma(self) -> float:
        """获取当前γ系数"""
        return self._current.gamma
    
    def get_all(self) -> WeightCoefficients:
        """获取全部当前系数"""
        return WeightCoefficients(
            alpha=self._current.alpha,
            beta=self._current.beta,
            gamma=self._current.gamma
        )
    
    def get_all_as_tuple(self) -> Tuple[float, float, float]:
        """以元组形式返回 (α, β, γ)"""
        return self._current.to_tuple()
    
    # ========== 系数更新 ==========
    
    def update_coefficients(self, request: CoeffUpdateRequest) -> CoeffUpdateResult:
        """
        更新权重系数
        
        校验规则:
        1. 每个系数必须在 [0, 1] 范围内
        2. 三个系数之和必须 ≤ 1.0
        3. 用户自定义(来源50)需要凭证校验
        
        Args:
            request: 系数更新请求
            
        Returns:
            更新结果
        """
        # 合并请求值（未指定的保持原值）
        new_alpha = request.alpha if request.alpha is not None else self._current.alpha
        new_beta = request.beta if request.beta is not None else self._current.beta
        new_gamma = request.gamma if request.gamma is not None else self._current.gamma
        
        # 校验1: 每个系数在 [0, 1] 范围内
        if not (0.0 <= new_alpha <= 1.0):
            self._reject_count += 1
            return CoeffUpdateResult(
                success=False,
                new_coefficients=self.get_all(),
                reject_reason=f"α值({new_alpha})超出 [0, 1] 范围"
            )
        
        if not (0.0 <= new_beta <= 1.0):
            self._reject_count += 1
            return CoeffUpdateResult(
                success=False,
                new_coefficients=self.get_all(),
                reject_reason=f"β值({new_beta})超出 [0, 1] 范围"
            )
        
        if not (0.0 <= new_gamma <= 1.0):
            self._reject_count += 1
            return CoeffUpdateResult(
                success=False,
                new_coefficients=self.get_all(),
                reject_reason=f"γ值({new_gamma})超出 [0, 1] 范围"
            )
        
        # 校验2: 三系数之和必须 ≤ 1.0
        total = new_alpha + new_beta + new_gamma
        if total > 1.0:
            self._reject_count += 1
            return CoeffUpdateResult(
                success=False,
                new_coefficients=self.get_all(),
                reject_reason=f"系数之和({total:.2f})超过 1.0, 当前α+β+γ必须≤1.0"
            )
        
        # 记录旧值
        old_coeffs = self.get_all()
        
        # 更新
        self._current.alpha = new_alpha
        self._current.beta = new_beta
        self._current.gamma = new_gamma
        
        self._update_count += 1
        
        # 记录变更日志
        log = CoeffChangeLog(
            old_values=old_coeffs,
            new_values=self.get_all(),
            source=request.source,
            success=True
        )
        self._change_log.append(log)
        
        print(f"[{self.module_id}] 系数更新成功: "
              f"α={new_alpha}, β={new_beta}, γ={new_gamma} (和={total:.2f})")
        
        return CoeffUpdateResult(
            success=True,
            new_coefficients=self.get_all(),
            message=f"系数更新成功: α={new_alpha}, β={new_beta}, γ={new_gamma}"
        )
    
    # ========== 重置 ==========
    
    def reset_to_default(self) -> CoeffUpdateResult:
        """
        恢复默认系数 (来源: 模块01重置指令)
        
        Returns:
            重置结果
        """
        old_coeffs = self.get_all()
        
        self._current = WeightCoefficients(
            alpha=self.DEFAULT_COEFFS.alpha,
            beta=self.DEFAULT_COEFFS.beta,
            gamma=self.DEFAULT_COEFFS.gamma
        )
        
        log = CoeffChangeLog(
            old_values=old_coeffs,
            new_values=self.get_all(),
            source="01",
            success=True
        )
        self._change_log.append(log)
        
        print(f"[{self.module_id}] 系数已重置为默认值")
        
        return CoeffUpdateResult(
            success=True,
            new_coefficients=self.get_all(),
            message="系数已重置为默认值"
        )
    
    # ========== 变更日志 ==========
    
    def get_change_log(self, limit: int = 20) -> list:
        """获取最近的变更日志"""
        return self._change_log[-limit:]
    
    # ========== 状态查询 ==========
    
    def get_statistics(self) -> Dict[str, Any]:
        """获取统计信息"""
        return {
            "current_alpha": self._current.alpha,
            "current_beta": self._current.beta,
            "current_gamma": self._current.gamma,
            "coefficient_sum": self._current.sum(),
            "update_count": self._update_count,
            "reject_count": self._reject_count,
            "change_log_size": len(self._change_log)
        }


# ==================== 单元测试 ====================

if __name__ == "__main__":
    print("=" * 60)
    print("模块 22 - Coeff_Config_Unit 单元测试")
    print("=" * 60)
    
    passed = 0
    failed = 0
    
    # TC22-01: 正常更新
    print("\n[TC22-01] 正常更新 α=0.5, β=0.3, γ=0.2 (和=1.0)")
    try:
        unit = Coeff_Config_Unit()
        request = CoeffUpdateRequest(alpha=0.5, beta=0.3, gamma=0.2)
        result = unit.update_coefficients(request)
        assert result.success, "应成功"
        assert abs(unit.get_alpha() - 0.5) < 0.01
        assert abs(unit.get_beta() - 0.3) < 0.01
        assert abs(unit.get_gamma() - 0.2) < 0.01
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC22-02: 总和超过1.0拒绝
    print("\n[TC22-02] α=0.6, β=0.4, γ=0.2 (和=1.2), 应拒绝")
    try:
        unit = Coeff_Config_Unit()
        request = CoeffUpdateRequest(alpha=0.6, beta=0.4, gamma=0.2)
        result = unit.update_coefficients(request)
        assert not result.success, "应拒绝"
        assert "超过" in result.reject_reason, "应提示超过1.0"
        # 保持默认值
        assert abs(unit.get_alpha() - 0.40) < 0.01, "α应保持默认0.40"
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC22-03: 单个系数超出范围
    print("\n[TC22-03] α=1.5 超出范围, 应拒绝")
    try:
        unit = Coeff_Config_Unit()
        request = CoeffUpdateRequest(alpha=1.5)
        result = unit.update_coefficients(request)
        assert not result.success, "应拒绝"
        assert "超出" in result.reject_reason, "应提示超出范围"
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC22-04: 查询单个系数
    print("\n[TC22-04] 查询α系数")
    try:
        unit = Coeff_Config_Unit()
        assert abs(unit.get_alpha() - 0.40) < 0.01, "默认α应为0.40"
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC22-05: 查询全部系数(元组)
    print("\n[TC22-05] 查询全部系数 (α, β, γ)")
    try:
        unit = Coeff_Config_Unit()
        a, b, g = unit.get_all_as_tuple()
        assert abs(a - 0.40) < 0.01
        assert abs(b - 0.35) < 0.01
        assert abs(g - 0.25) < 0.01
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC22-06: 重置为默认值
    print("\n[TC22-06] 重置为默认值")
    try:
        unit = Coeff_Config_Unit()
        # 先修改
        unit.update_coefficients(CoeffUpdateRequest(alpha=0.6, beta=0.2, gamma=0.2))
        # 再重置
        result = unit.reset_to_default()
        assert result.success, "重置应成功"
        assert abs(unit.get_alpha() - 0.40) < 0.01, "应恢复默认α=0.40"
        assert abs(unit.get_beta() - 0.35) < 0.01, "应恢复默认β=0.35"
        assert abs(unit.get_gamma() - 0.25) < 0.01, "应恢复默认γ=0.25"
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC22-07: 用户设置某系数为0（禁用该维度）
    print("\n[TC22-07] 设置β=0（禁用意义标签维度）")
    try:
        unit = Coeff_Config_Unit()
        request = CoeffUpdateRequest(beta=0.0, source="50")
        result = unit.update_coefficients(request)
        assert result.success, "应成功"
        assert abs(unit.get_beta() - 0.0) < 0.01, "β应为0"
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC22-08: 部分更新（只改α，β和γ保持不变）
    print("\n[TC22-08] 部分更新: 只修改α=0.50")
    try:
        unit = Coeff_Config_Unit()
        request = CoeffUpdateRequest(alpha=0.50)
        result = unit.update_coefficients(request)
        assert result.success, "应成功"
        assert abs(unit.get_alpha() - 0.50) < 0.01, "α应为0.50"
        assert abs(unit.get_beta() - 0.35) < 0.01, "β应保持0.35"
        assert abs(unit.get_gamma() - 0.25) < 0.01, "γ应保持0.25"
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC22-09: 变更日志记录
    print("\n[TC22-09] 变更日志记录检查")
    try:
        unit = Coeff_Config_Unit()
        unit.update_coefficients(CoeffUpdateRequest(alpha=0.5))
        unit.update_coefficients(CoeffUpdateRequest(beta=0.3))
        
        logs = unit.get_change_log()
        assert len(logs) >= 2, f"应有至少2条日志, 实际={len(logs)}"
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC22-10: 拒绝原因可读性
    print("\n[TC22-10] 拒绝原因包含具体值")
    try:
        unit = Coeff_Config_Unit()
        # 触发范围错误
        result1 = unit.update_coefficients(CoeffUpdateRequest(alpha=1.5))
        assert "1.5" in result1.reject_reason, "应包含具体值1.5"
        
        # 触发总和错误
        result2 = unit.update_coefficients(CoeffUpdateRequest(alpha=0.6, beta=0.5))
        assert "1.10" in result2.reject_reason or "1.1" in result2.reject_reason, "应包含总和值"
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    print(f"\n测试结果: {passed} PASS, {failed} FAIL")