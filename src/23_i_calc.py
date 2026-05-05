#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
模块编号: 23
模块名称: I_Calc_Unit（综合重要度聚合计算单元）
所属分区: 三、记忆驱动 & I值计算引擎
核心职责: 聚合基础重要度 I₀ 与三大驱动维度的贡献值，计算最终综合重要度 I，作为记忆全生命周期管理的唯一量化依据

依赖模块: 18（S 值输入），19（V 值输入），20（C 值输入），21（I₀ 输入），22（权重系数）
被依赖模块: 26（晋升条件判定），28（遗忘阈值判定），56（定时刷新触发），所有层级存储模块（重要度查询）
"""

from typing import Dict, List, Optional, Any, Tuple
from dataclasses import dataclass, field
from enum import Enum
import time


# ==================== 数据结构 ====================

@dataclass
class ImportanceCalcRequest:
    """重要度计算请求"""
    mem_id: str
    trigger_reason: str = ""       # 触发原因: promotion_check / forget_check / scheduled_refresh
    source_module: str = ""
    timestamp: float = field(default_factory=time.time)


@dataclass
class ImportanceCalcResult:
    """重要度计算结果"""
    mem_id: str
    i0: float                      # 基础重要度
    s: float                       # 显著性评分
    v: float                       # 意义标签贡献值
    c: float                       # 复用计数贡献值
    alpha: float                   # 使用的α系数
    beta: float                    # 使用的β系数
    gamma: float                   # 使用的γ系数
    i_raw: float                   # 原始聚合值 I_raw = I₀ + α·S + β·V + γ·C
    i_final: float                 # 最终钳位后的I值 [0, 1]
    old_i: Optional[float] = None  # 旧I值（用于变更通知判定）
    change_magnitude: float = 0.0  # 变化幅度 |new - old|
    calc_time: float = field(default_factory=time.time)


@dataclass
class ImportanceChangeNotification:
    """重要度变更通知（推送给28号）"""
    mem_id: str
    old_i: float
    new_i: float
    change_magnitude: float
    timestamp: float = field(default_factory=time.time)


@dataclass
class BatchRefreshResult:
    """批量刷新结果"""
    refreshed_count: int
    changed_count: int             # 变化幅度 ≥ 0.05 的条目数
    avg_i: float
    min_i: float
    max_i: float
    timestamp: float = field(default_factory=time.time)


# ==================== 主类定义 ====================

class I_Calc_Unit:
    """
    综合重要度聚合计算单元
    
    负责:
    1. 接收来自各模块的重要度计算请求
    2. 查询I₀, S, V, C各维度的当前值
    3. 执行三维重要度聚合: I = I₀ + α·S + β·V + γ·C
    4. 钳位到 [0, 1] 并比较变化幅度
    5. 触发重要度变更通知（变化≥0.05时）
    6. 支持批量刷新
    """
    
    # 重要度变更通知的最小变化阈值
    CHANGE_NOTIFICATION_THRESHOLD = 0.05
    
    # 批量刷新的默认批次大小
    DEFAULT_BATCH_SIZE = 1000
    MAX_BATCH_SIZE = 10000
    
    def __init__(self):
        self.module_id = "23"
        self.module_name = "I_Calc_Unit"
        
        # 当前重要度缓存: mem_id -> ImportanceCalcResult
        self._importance_cache: Dict[str, ImportanceCalcResult] = {}
        
        # 统计
        self._total_calculations = 0
        self._total_batch_refreshes = 0
        self._notifications_sent = 0
        
        # 最近一次计算的就绪状态（标记各维度数据是否可用）
        self._data_availability = {
            "i0_available": True,
            "s_available": True,
            "v_available": True,
            "c_available": True
        }
        
        print(f"[{self.module_id}] 综合重要度聚合计算单元初始化完成")
    
    # ========== 核心聚合计算 ==========
    
    def calculate_importance(
        self,
        i0: float,
        s: float,
        v: float,
        c: float,
        alpha: float = 0.40,
        beta: float = 0.35,
        gamma: float = 0.25,
        old_i: Optional[float] = None
    ) -> float:
        """
        执行三维重要度聚合计算
        
        公式: I_raw = I₀ + α × S + β × V + γ × C
        约束: I_final = clamp(I_raw, 0.0, 1.0)
        
        Args:
            i0: 基础重要度 [0, 1]
            s: 显著性评分 [0, 1]
            v: 意义标签贡献值 [0, 1]
            c: 复用计数贡献值 [0, 1]
            alpha: α权重系数
            beta: β权重系数
            gamma: γ权重系数
            old_i: 旧I值（用于计算变化幅度）
            
        Returns:
            最终综合重要度 I_final [0, 1]
        """
        # 验证输入合法性并钳位
        i0 = max(0.0, min(1.0, i0))
        s = max(0.0, min(1.0, s)) if s is not None else 0.0
        v = max(0.0, min(1.0, v)) if v is not None else 0.0
        c = max(0.0, min(1.0, c)) if c is not None else 0.0
        
        # 系数异常时的归一化处理
        coeff_sum = alpha + beta + gamma
        if coeff_sum > 1.0:
            alpha = alpha / coeff_sum
            beta = beta / coeff_sum
            gamma = gamma / coeff_sum
        
        # 三维聚合
        i_raw = i0 + alpha * s + beta * v + gamma * c
        
        # 钳位
        i_final = max(0.0, min(1.0, i_raw))
        
        return i_final
    
    def calculate_with_request(
        self,
        request: ImportanceCalcRequest,
        i0: float,
        s: float = 0.0,
        v: float = 0.0,
        c: float = 0.0,
        alpha: float = 0.40,
        beta: float = 0.35,
        gamma: float = 0.25
    ) -> ImportanceCalcResult:
        """
        处理完整的单条目重要度计算请求
        
        Args:
            request: 计算请求
            i0: 基础重要度
            s: 显著性评分
            v: 意义标签贡献值
            c: 复用计数贡献值
            alpha, beta, gamma: 权重系数
            
        Returns:
            完整的计算结果
        """
        self._total_calculations += 1
        
        # 查询旧I值
        old_i = None
        if request.mem_id in self._importance_cache:
            old_i = self._importance_cache[request.mem_id].i_final
        
        # 执行聚合计算
        i_final = self.calculate_importance(
            i0=i0, s=s, v=v, c=c,
            alpha=alpha, beta=beta, gamma=gamma,
            old_i=old_i
        )
        
        # 计算变化幅度
        change_magnitude = abs(i_final - old_i) if old_i is not None else 1.0
        
        # 构建结果
        result = ImportanceCalcResult(
            mem_id=request.mem_id,
            i0=i0, s=s, v=v, c=c,
            alpha=alpha, beta=beta, gamma=gamma,
            i_raw=i0 + alpha * s + beta * v + gamma * c,
            i_final=i_final,
            old_i=old_i,
            change_magnitude=change_magnitude
        )
        
        # 更新缓存
        self._importance_cache[request.mem_id] = result
        
        print(f"[{self.module_id}] I值计算: {request.mem_id} | "
              f"I₀={i0:.2f} S={s:.2f} V={v:.2f} C={c:.2f} → I={i_final:.3f}")
        
        return result
    
    # ========== 变更通知判定 ==========
    
    def should_notify_change(self, result: ImportanceCalcResult) -> bool:
        """
        判定是否需要发送重要度变更通知
        
        条件: change_magnitude ≥ 0.05
        
        Args:
            result: 计算结果
            
        Returns:
            是否需要通知
        """
        return result.change_magnitude >= self.CHANGE_NOTIFICATION_THRESHOLD
    
    def generate_change_notification(
        self, result: ImportanceCalcResult
    ) -> Optional[ImportanceChangeNotification]:
        """
        生成重要度变更通知（推送给28号模块）
        
        Args:
            result: 计算结果
            
        Returns:
            变更通知, 变化幅度不足则返回None
        """
        if not self.should_notify_change(result):
            return None
        
        self._notifications_sent += 1
        
        notification = ImportanceChangeNotification(
            mem_id=result.mem_id,
            old_i=result.old_i if result.old_i is not None else 0.0,
            new_i=result.i_final,
            change_magnitude=result.change_magnitude
        )
        
        print(f"[{self.module_id}] 重要度变更通知: {result.mem_id} | "
              f"{notification.old_i:.3f} → {notification.new_i:.3f} "
              f"(Δ={result.change_magnitude:.3f})")
        
        return notification
    
    # ========== 批量刷新 ==========
    
    def batch_refresh(
        self,
        entries: List[Dict[str, Any]],
        alpha: float = 0.40,
        beta: float = 0.35,
        gamma: float = 0.25
    ) -> BatchRefreshResult:
        """
        批量刷新多个条目（来源: 模块56定时触发）
        
        Args:
            entries: 条目列表，每项包含 mem_id, i0, s, v, c
            alpha, beta, gamma: 权重系数
            
        Returns:
            批量刷新结果
        """
        self._total_batch_refreshes += 1
        
        total = len(entries)
        changed = 0
        values = []
        
        # 分批处理，避免单次处理量过大
        if total > self.MAX_BATCH_SIZE:
            print(f"[{self.module_id}] 条目数({total})超过上限({self.MAX_BATCH_SIZE}), "
                  f"仅处理前{self.MAX_BATCH_SIZE}条")
            entries = entries[:self.MAX_BATCH_SIZE]
        
        for entry in entries:
            mem_id = entry["mem_id"]
            i0 = entry.get("i0", 0.3)
            s = entry.get("s", 0.0)
            v = entry.get("v", 0.0)
            c = entry.get("c", 0.0)
            
            request = ImportanceCalcRequest(
                mem_id=mem_id,
                trigger_reason="scheduled_refresh"
            )
            
            result = self.calculate_with_request(
                request=request,
                i0=i0, s=s, v=v, c=c,
                alpha=alpha, beta=beta, gamma=gamma
            )
            
            values.append(result.i_final)
            
            if self.should_notify_change(result):
                changed += 1
        
        avg_i = sum(values) / len(values) if values else 0.0
        min_i = min(values) if values else 0.0
        max_i = max(values) if values else 0.0
        
        print(f"[{self.module_id}] 批量刷新完成: {total}条 → "
              f"均值={avg_i:.3f}, 变更通知={changed}条")
        
        return BatchRefreshResult(
            refreshed_count=total,
            changed_count=changed,
            avg_i=avg_i,
            min_i=min_i,
            max_i=max_i
        )
    
    # ========== 缓存查询 ==========
    
    def get_cached_importance(self, mem_id: str) -> Optional[float]:
        """
        从缓存中查询条目当前重要度
        
        Args:
            mem_id: 条目ID
            
        Returns:
            当前I值, 不存在则返回None
        """
        cached = self._importance_cache.get(mem_id)
        return cached.i_final if cached else None
    
    # ========== 异常处理辅助 ==========
    
    def calculate_with_missing_dimension(
        self,
        i0: float,
        missing_dimension: str,
        alpha: float = 0.40,
        beta: float = 0.35,
        gamma: float = 0.25
    ) -> float:
        """
        在某个维度数据缺失时的降级计算
        
        Args:
            i0: 基础重要度
            missing_dimension: 缺失的维度 ("S"/"V"/"C")
            alpha, beta, gamma: 权重系数
            
        Returns:
            降级计算结果
        """
        s = 0.0
        v = 0.0
        c = 0.0
        
        if missing_dimension == "S":
            self._data_availability["s_available"] = False
        elif missing_dimension == "V":
            self._data_availability["v_available"] = False
        elif missing_dimension == "C":
            self._data_availability["c_available"] = False
        
        print(f"[{self.module_id}] 维度 {missing_dimension} 缺失, 降级计算(I₀={i0:.2f})")
        
        return self.calculate_importance(
            i0=i0, s=s, v=v, c=c,
            alpha=alpha, beta=beta, gamma=gamma
        )
    
    # ========== 状态查询 ==========
    
    def get_statistics(self) -> Dict[str, Any]:
        """获取统计信息"""
        return {
            "total_calculations": self._total_calculations,
            "total_batch_refreshes": self._total_batch_refreshes,
            "notifications_sent": self._notifications_sent,
            "cache_size": len(self._importance_cache),
            "data_availability": dict(self._data_availability),
            "change_threshold": self.CHANGE_NOTIFICATION_THRESHOLD
        }


# ==================== 单元测试 ====================

if __name__ == "__main__":
    print("=" * 60)
    print("模块 23 - I_Calc_Unit 单元测试")
    print("=" * 60)
    
    passed = 0
    failed = 0
    
    # TC23-01: 正常三维聚合
    print("\n[TC23-01] I₀=0.5, S=0.8, V=0.6, C=0.3, α=0.4,β=0.35,γ=0.25")
    try:
        unit = I_Calc_Unit()
        i_final = unit.calculate_importance(
            i0=0.5, s=0.8, v=0.6, c=0.3,
            alpha=0.4, beta=0.35, gamma=0.25
        )
        expected_raw = 0.5 + 0.32 + 0.21 + 0.075  # = 1.105
        expected = 1.0  # 钳位
        assert abs(i_final - expected) < 0.01, f"应为1.0(钳位), 实际={i_final:.3f}"
        print(f"   I_raw={expected_raw:.3f}, I_final={i_final:.3f}")
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC23-02: 中等重要度
    print("\n[TC23-02] I₀=0.3, S=0, V=0.2, C=0.1")
    try:
        unit = I_Calc_Unit()
        i_final = unit.calculate_importance(
            i0=0.3, s=0.0, v=0.2, c=0.1,
            alpha=0.4, beta=0.35, gamma=0.25
        )
        expected = 0.3 + 0 + 0.07 + 0.025  # = 0.395
        assert abs(i_final - expected) < 0.01, f"应为{expected:.3f}, 实际={i_final:.3f}"
        print(f"   I_final={i_final:.3f}")
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC23-03: 极低重要度
    print("\n[TC23-03] I₀=0.1, S=0, V=0, C=0")
    try:
        unit = I_Calc_Unit()
        i_final = unit.calculate_importance(
            i0=0.1, s=0.0, v=0.0, c=0.0
        )
        assert abs(i_final - 0.1) < 0.01, f"应为0.1, 实际={i_final:.3f}"
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC23-04: 极高重要度钳位
    print("\n[TC23-04] I₀=0.9, S=0.95, V=1.0, C=0.8")
    try:
        unit = I_Calc_Unit()
        i_final = unit.calculate_importance(
            i0=0.9, s=0.95, v=1.0, c=0.8,
            alpha=0.4, beta=0.35, gamma=0.25
        )
        assert abs(i_final - 1.0) < 0.01, f"应钳位至1.0, 实际={i_final:.3f}"
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC23-05: 变更通知触发
    print("\n[TC23-05] 变化幅度=0.08, 应触发变更通知")
    try:
        unit = I_Calc_Unit()
        
        # 先计算一次，缓存旧值
        request1 = ImportanceCalcRequest(mem_id="mem_005", trigger_reason="promotion_check")
        result1 = unit.calculate_with_request(
            request=request1,
            i0=0.3, s=0.0, v=0.0, c=0.0
        )
        # 旧I=0.3
        
        # 再次计算，新值更高
        request2 = ImportanceCalcRequest(mem_id="mem_005", trigger_reason="scheduled_refresh")
        result2 = unit.calculate_with_request(
            request=request2,
            i0=0.3, s=0.8, v=0.6, c=0.3
        )
        # 新I=1.0
        
        assert result2.change_magnitude == 0.7, f"变化幅度应为0.7, 实际={result2.change_magnitude:.2f}"
        assert unit.should_notify_change(result2), "应触发变更通知"
        
        notification = unit.generate_change_notification(result2)
        assert notification is not None, "应生成通知"
        assert notification.old_i == 0.3 and notification.new_i == 1.0
        
        print(f"   旧I={result2.old_i:.2f}, 新I={result2.i_final:.2f}, Δ={result2.change_magnitude:.2f}")
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC23-06: 变化幅度不触发通知
    print("\n[TC23-06] 变化幅度=0.02, 不触发变更通知")
    try:
        unit = I_Calc_Unit()
        
        # 先缓存旧值0.5
        request1 = ImportanceCalcRequest(mem_id="mem_006")
        unit.calculate_with_request(request1, i0=0.5, s=0.0, v=0.0, c=0.0)
        
        # 新值0.52, 变化0.02
        request2 = ImportanceCalcRequest(mem_id="mem_006")
        result2 = unit.calculate_with_request(request2, i0=0.5, s=0.05, v=0.05, c=0.0)
        
        assert not unit.should_notify_change(result2), "不应触发通知"
        notification = unit.generate_change_notification(result2)
        assert notification is None, "通知应为None"
        print(f"   Δ={result2.change_magnitude:.3f} < 0.05, 不通知")
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC23-07: 维度缺失降级计算
    print("\n[TC23-07] V值缺失, 降级计算(V=0)")
    try:
        unit = I_Calc_Unit()
        i_final = unit.calculate_with_missing_dimension(
            i0=0.5, missing_dimension="V",
            alpha=0.4, beta=0.35, gamma=0.25
        )
        expected = 0.5 + 0 + 0 + 0  # S=0, V=0, C=0
        assert abs(i_final - expected) < 0.01, f"应为{expected:.2f}, 实际={i_final:.3f}"
        assert not unit._data_availability["v_available"]
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC23-08: 系数异常归一化
    print("\n[TC23-08] α+β+γ=1.5异常, 自动归一化")
    try:
        unit = I_Calc_Unit()
        i_final = unit.calculate_importance(
            i0=0.5, s=1.0, v=1.0, c=1.0,
            alpha=0.6, beta=0.5, gamma=0.4  # 和=1.5
        )
        # 归一化后: α'=0.4, β'=0.333, γ'=0.267
        # I = 0.5 + 0.4*1 + 0.333*1 + 0.267*1 = 1.5 → 钳位至1.0
        assert abs(i_final - 1.0) < 0.01, f"应钳位至1.0, 实际={i_final:.3f}"
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC23-09: 批量刷新
    print("\n[TC23-09] 批量刷新5000条目, 每批1000")
    try:
        unit = I_Calc_Unit()
        entries = [
            {"mem_id": f"mem_batch_{i}", "i0": 0.3 + (i % 7) * 0.1, "s": 0.0, "v": 0.0, "c": 0.0}
            for i in range(5000)
        ]
        result = unit.batch_refresh(entries)
        assert result.refreshed_count == 5000
        assert 0.0 <= result.avg_i <= 1.0
        print(f"   刷新{result.refreshed_count}条, 均值={result.avg_i:.3f}, 变更={result.changed_count}条")
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC23-10: 缓存查询
    print("\n[TC23-10] 缓存查询最近计算结果")
    try:
        unit = I_Calc_Unit()
        request = ImportanceCalcRequest(mem_id="mem_cache")
        unit.calculate_with_request(request, i0=0.6, s=0.0, v=0.0, c=0.0)
        
        cached_i = unit.get_cached_importance("mem_cache")
        assert abs(cached_i - 0.6) < 0.01, f"缓存值应为0.6, 实际={cached_i}"
        
        # 未计算过的条目
        assert unit.get_cached_importance("nonexistent") is None
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    print(f"\n测试结果: {passed} PASS, {failed} FAIL")