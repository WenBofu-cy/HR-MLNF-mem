#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
模块编号: 32
模块名称: Funnel_Nmax_Limit（全局漏斗数量上限管控）
所属分区: 五、核心运行规则执行单元
核心职责: 维护全局子漏斗数量上限 Nmax，校验每次创建请求是否在限额内，从源头防止资源无限扩张

依赖模块: 01（Nmax 配置下发），02（当前漏斗数量查询）
被依赖模块: 31（创建前校验），35（收敛触发检测），02（数量状态同步）
"""

from typing import Dict, Optional, Any
from dataclasses import dataclass, field
from enum import Enum
import time


# ==================== 枚举定义 ====================

class ConvergenceLevel(Enum):
    """收敛触发级别"""
    NONE = "none"               # 无需收敛
    WARNING = "warning"         # 预警级 (>= 80%)
    URGENT = "urgent"           # 紧急级 (>= 95%)
    CRITICAL = "critical"       # 上限级 (= 100%)


# ==================== 数据结构 ====================

@dataclass
class NmaxConfig:
    """Nmax 配置"""
    value: int = 100                        # Nmax 值
    absolute_max: int = 1000                # 硬编码绝对上限
    min_value: int = 1                      # 最小值
    default_value: int = 100                # 出厂默认值
    changed_at: float = field(default_factory=time.time)
    change_reason: str = ""


@dataclass
class CapacityCheckRequest:
    """创建前校验请求 (来自模块31)"""
    source: str = "31"                      # 请求来源
    request_id: str = ""
    timestamp: float = field(default_factory=time.time)


@dataclass
class CapacityCheckResult:
    """校验结果 (返回给31号)"""
    allowed: bool                           # 是否允许创建
    current_count: int                      # 当前漏斗数
    nmax: int                               # 上限值
    remaining_quota: int                    # 剩余配额
    convergence_level: ConvergenceLevel     # 收敛触发级别
    warning: Optional[str] = None           # 预警信息
    timestamp: float = field(default_factory=time.time)


@dataclass
class ConvergenceSignal:
    """收敛触发信号 (推送给35号)"""
    current_count: int
    nmax: int
    level: ConvergenceLevel
    usage_ratio: float
    timestamp: float = field(default_factory=time.time)


@dataclass
class NmaxChangeNotification:
    """Nmax变更通知"""
    old_nmax: int
    new_nmax: int
    change_reason: str
    timestamp: float = field(default_factory=time.time)


# ==================== 主类定义 ====================

class Funnel_Nmax_Limit:
    """
    全局漏斗数量上限管控单元
    
    负责:
    1. 维护全局 Nmax 配置
    2. 校验创建请求是否在限额内
    3. 生成收敛触发信号
    4. 处理动态 Nmax 调整
    5. 周期性上报使用统计
    """
    
    # 收敛触发阈值
    WARNING_THRESHOLD = 0.80     # 80% 预警
    URGENT_THRESHOLD = 0.95      # 95% 紧急
    CRITICAL_THRESHOLD = 1.00    # 100% 上限
    
    # 应用场景默认 Nmax 建议值
    SCENE_DEFAULT_NMAX = {
        "home": 50,
        "industrial": 10,
        "general": 100,
    }
    
    # 校验结果缓存 TTL (秒)
    RESULT_CACHE_TTL = 5.0
    
    def __init__(self, initial_nmax: int = 100):
        """
        初始化全局漏斗数量上限管控
        
        Args:
            initial_nmax: 初始 Nmax 值
        """
        self.module_id = "32"
        self.module_name = "Funnel_Nmax_Limit"
        
        # 配置
        self.config = NmaxConfig(value=initial_nmax)
        
        # 当前漏斗数量缓存 (由02号模块周期性更新)
        self._current_funnel_count: int = 0
        self._last_count_update: float = 0.0
        
        # 校验结果缓存
        self._result_cache: Dict[str, CapacityCheckResult] = {}
        
        # 统计
        self._total_checks = 0
        self._allowed_count = 0
        self._rejected_count = 0
        self._nmax_changes: list = []
        
        print(f"[{self.module_id}] 全局漏斗数量上限管控初始化完成, Nmax={self.config.value}")
    
    # ========== Nmax 配置管理 ==========
    
    def update_nmax(self, new_nmax: int, reason: str = "") -> bool:
        """
        更新 Nmax 配置 (来源: 模块01)
        
        约束:
        - Nmax 必须在 [1, 1000] 范围内
        - 新值小于当前漏斗数时触发强制收敛信号
        
        Args:
            new_nmax: 新的 Nmax 值
            reason: 变更原因
            
        Returns:
            是否更新成功
        """
        # 范围校验
        if new_nmax < self.config.min_value:
            print(f"[{self.module_id}] Nmax 值过低({new_nmax}), 钳位至 {self.config.min_value}")
            new_nmax = self.config.min_value
        
        if new_nmax > self.config.absolute_max:
            print(f"[{self.module_id}] Nmax 值超出绝对上限({new_nmax}), 钳位至 {self.config.absolute_max}")
            new_nmax = self.config.absolute_max
        
        old_value = self.config.value
        
        if new_nmax == old_value:
            return True
        
        # 记录变更
        notification = NmaxChangeNotification(
            old_nmax=old_value,
            new_nmax=new_nmax,
            change_reason=reason
        )
        self._nmax_changes.append(notification)
        
        self.config.value = new_nmax
        self.config.changed_at = time.time()
        self.config.change_reason = reason
        
        print(f"[{self.module_id}] Nmax 更新: {old_value} → {new_nmax}, 原因={reason}")
        
        return True
    
    def get_nmax(self) -> int:
        """获取当前 Nmax 值"""
        return self.config.value
    
    def reset_to_default(self) -> None:
        """重置为出厂默认值"""
        self.update_nmax(self.config.default_value, "重置为默认值")
    
    # ========== 当前数量同步 ==========
    
    def update_current_count(self, count: int) -> None:
        """
        更新当前漏斗数量 (来源: 模块02)
        
        Args:
            count: 当前活跃漏斗数量
        """
        if count < 0:
            print(f"[{self.module_id}] 当前漏斗数异常({count}), 忽略")
            return
        
        self._current_funnel_count = count
        self._last_count_update = time.time()
    
    def get_current_count(self) -> int:
        """获取当前漏斗数量"""
        return self._current_funnel_count
    
    # ========== 创建校验 ==========
    
    def check_create_allowed(self, request: CapacityCheckRequest) -> CapacityCheckResult:
        """
        校验是否允许创建新漏斗 (来源: 模块31)
        
        判定逻辑:
        - 当前数量 < Nmax → 允许
        - 当前数量 >= Nmax → 拒绝
        - 当前数量 >= Nmax * 0.8 → 允许但附带预警
        
        Args:
            request: 校验请求
            
        Returns:
            校验结果
        """
        self._total_checks += 1
        
        # 检查缓存
        cache_key = f"check_{request.request_id}" if request.request_id else ""
        if cache_key and cache_key in self._result_cache:
            cached = self._result_cache[cache_key]
            if time.time() - cached.timestamp < self.RESULT_CACHE_TTL:
                return cached
        
        current = self._current_funnel_count
        nmax = self.config.value
        usage_ratio = current / nmax if nmax > 0 else 0.0
        remaining = nmax - current
        
        # 判定收敛级别
        convergence_level = self._determine_convergence_level(current, nmax)
        
        # 是否允许创建
        allowed = current < nmax
        
        # 预警信息
        warning = None
        if allowed and convergence_level == ConvergenceLevel.WARNING:
            warning = f"漏斗数量接近上限 ({current}/{nmax}, {usage_ratio:.0%})"
        elif convergence_level == ConvergenceLevel.URGENT:
            warning = f"漏斗数量紧急 ({current}/{nmax}, {usage_ratio:.0%}), 建议合并"
        
        if allowed:
            self._allowed_count += 1
        else:
            self._rejected_count += 1
        
        result = CapacityCheckResult(
            allowed=allowed,
            current_count=current,
            nmax=nmax,
            remaining_quota=max(0, remaining),
            convergence_level=convergence_level,
            warning=warning
        )
        
        if cache_key:
            self._result_cache[cache_key] = result
        
        print(f"[{self.module_id}] 创建校验: {'允许' if allowed else '拒绝'} | "
              f"{current}/{nmax} ({usage_ratio:.0%}) | 剩余配额={max(0, remaining)}")
        
        return result
    
    # ========== 收敛触发信号 ==========
    
    def generate_convergence_signal(self) -> Optional[ConvergenceSignal]:
        """
        生成收敛触发信号 (推送给35号模块)
        
        Returns:
            收敛信号, 级别为NONE时返回None
        """
        current = self._current_funnel_count
        nmax = self.config.value
        level = self._determine_convergence_level(current, nmax)
        
        if level == ConvergenceLevel.NONE:
            return None
        
        usage_ratio = current / nmax if nmax > 0 else 0.0
        
        signal = ConvergenceSignal(
            current_count=current,
            nmax=nmax,
            level=level,
            usage_ratio=usage_ratio
        )
        
        print(f"[{self.module_id}] 收敛触发信号: 级别={level.value}, "
              f"{current}/{nmax} ({usage_ratio:.0%})")
        
        return signal
    
    def _determine_convergence_level(
        self, current: int, nmax: int
    ) -> ConvergenceLevel:
        """
        判定当前收敛级别
        
        Args:
            current: 当前漏斗数量
            nmax: 上限值
            
        Returns:
            收敛级别
        """
        if nmax <= 0:
            return ConvergenceLevel.NONE
        
        ratio = current / nmax
        
        if ratio >= self.CRITICAL_THRESHOLD:
            return ConvergenceLevel.CRITICAL
        elif ratio >= self.URGENT_THRESHOLD:
            return ConvergenceLevel.URGENT
        elif ratio >= self.WARNING_THRESHOLD:
            return ConvergenceLevel.WARNING
        else:
            return ConvergenceLevel.NONE
    
    def check_force_convergence_needed(self) -> bool:
        """
        检查是否需要强制收敛 (新Nmax < 当前漏斗数时)
        
        Returns:
            是否需要强制收敛
        """
        return self._current_funnel_count > self.config.value
    
    # ========== 缓存管理 ==========
    
    def clear_expired_cache(self) -> int:
        """清理过期校验缓存"""
        now = time.time()
        expired = [
            k for k, v in self._result_cache.items()
            if now - v.timestamp > self.RESULT_CACHE_TTL * 2
        ]
        for k in expired:
            del self._result_cache[k]
        return len(expired)
    
    # ========== 状态查询 ==========
    
    def get_usage_statistics(self) -> Dict[str, Any]:
        """获取限额使用统计"""
        current = self._current_funnel_count
        nmax = self.config.value
        usage_ratio = current / nmax if nmax > 0 else 0.0
        
        return {
            "current_count": current,
            "nmax": nmax,
            "usage_ratio": usage_ratio,
            "remaining_quota": max(0, nmax - current),
            "convergence_level": self._determine_convergence_level(current, nmax).value
        }
    
    def get_statistics(self) -> Dict[str, Any]:
        """获取统计信息"""
        return {
            "total_checks": self._total_checks,
            "allowed_count": self._allowed_count,
            "rejected_count": self._rejected_count,
            "nmax": self.config.value,
            "current_funnel_count": self._current_funnel_count,
            "nmax_changes": len(self._nmax_changes),
            "cache_size": len(self._result_cache)
        }


# ==================== 单元测试 ====================

if __name__ == "__main__":
    print("=" * 60)
    print("模块 32 - Funnel_Nmax_Limit 单元测试")
    print("=" * 60)
    
    passed = 0
    failed = 0
    
    # TC32-01: 允许创建 (有剩余配额)
    print("\n[TC32-01] N_current=20, Nmax=100 → 允许创建, 剩余=79")
    try:
        unit = Funnel_Nmax_Limit(initial_nmax=100)
        unit.update_current_count(20)
        
        request = CapacityCheckRequest(request_id="req_001")
        result = unit.check_create_allowed(request)
        
        assert result.allowed, "应允许创建"
        assert result.remaining_quota == 80, f"剩余配额应为80, 实际={result.remaining_quota}"
        assert result.convergence_level == ConvergenceLevel.NONE, "无需收敛"
        assert unit._allowed_count == 1
        print(f"   剩余配额: {result.remaining_quota}")
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC32-02: 拒绝创建 (已达上限)
    print("\n[TC32-02] N_current=100, Nmax=100 → 拒绝创建")
    try:
        unit = Funnel_Nmax_Limit(initial_nmax=100)
        unit.update_current_count(100)
        
        request = CapacityCheckRequest(request_id="req_002")
        result = unit.check_create_allowed(request)
        
        assert not result.allowed, "应拒绝创建"
        assert result.remaining_quota == 0, "剩余配额应为0"
        assert result.convergence_level == ConvergenceLevel.CRITICAL, "应为上限级"
        assert unit._rejected_count == 1
        print(f"   配额: {result.current_count}/{result.nmax}")
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC32-03: 预警级收敛 (>= 80%)
    print("\n[TC32-03] N_current=85, Nmax=100 → 允许但预警")
    try:
        unit = Funnel_Nmax_Limit(initial_nmax=100)
        unit.update_current_count(85)
        
        request = CapacityCheckRequest(request_id="req_003")
        result = unit.check_create_allowed(request)
        
        assert result.allowed, "应允许创建"
        assert result.convergence_level == ConvergenceLevel.WARNING, f"应为WARNING, 实际={result.convergence_level.value}"
        assert result.warning is not None, "应附带预警信息"
        print(f"   预警: {result.warning}")
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC32-04: 紧急级收敛 (>= 95%)
    print("\n[TC32-04] N_current=96, Nmax=100 → 紧急收敛")
    try:
        unit = Funnel_Nmax_Limit(initial_nmax=100)
        unit.update_current_count(96)
        
        request = CapacityCheckRequest(request_id="req_004")
        result = unit.check_create_allowed(request)
        
        assert result.allowed, "应仍允许创建"
        assert result.convergence_level == ConvergenceLevel.URGENT, f"应为URGENT, 实际={result.convergence_level.value}"
        print(f"   级别: {result.convergence_level.value}")
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC32-05: 收敛触发信号
    print("\n[TC32-05] 收敛信号生成")
    try:
        unit = Funnel_Nmax_Limit(initial_nmax=100)
        unit.update_current_count(80)
        
        signal = unit.generate_convergence_signal()
        assert signal is not None, "应生成收敛信号"
        assert signal.level == ConvergenceLevel.WARNING, "应为预警级"
        
        unit.update_current_count(96)
        signal = unit.generate_convergence_signal()
        assert signal.level == ConvergenceLevel.URGENT, "应为紧急级"
        
        print(f"   预警: {signal.current_count}/{signal.nmax} ({signal.usage_ratio:.0%})")
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC32-06: Nmax动态调整 (新值 > 上限钳位)
    print("\n[TC32-06] 设置 Nmax=1500 → 钳位至1000")
    try:
        unit = Funnel_Nmax_Limit()
        unit.update_nmax(1500, "测试超限")
        assert unit.get_nmax() == 1000, f"应钳位至1000, 实际={unit.get_nmax()}"
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC32-07: Nmax动态调整触发强制收敛
    print("\n[TC32-07] 新Nmax=50 < 当前=60 → 需强制收敛")
    try:
        unit = Funnel_Nmax_Limit(initial_nmax=100)
        unit.update_current_count(60)
        unit.update_nmax(50, "资源缩减")
        
        assert unit.get_nmax() == 50, "应更新为50"
        assert unit.check_force_convergence_needed(), "应触发强制收敛"
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC32-08: 重置为默认值
    print("\n[TC32-08] 重置Nmax为默认值100")
    try:
        unit = Funnel_Nmax_Limit(initial_nmax=50)
        unit.reset_to_default()
        assert unit.get_nmax() == 100, f"应恢复为100, 实际={unit.get_nmax()}"
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC32-09: 统计信息
    print("\n[TC32-09] 统计信息检查")
    try:
        unit = Funnel_Nmax_Limit()
        stats = unit.get_statistics()
        assert "total_checks" in stats
        assert "nmax" in stats
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    print(f"\n测试结果: {passed} PASS, {failed} FAIL")