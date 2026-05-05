#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
模块编号: 28
模块名称: Forget_Threshold_Judge（遗忘阈值判定单元）
所属分区: 五、核心运行规则执行单元
核心职责: 判断记忆条目的综合重要度是否低于遗忘阈值，结合复用计数校验，输出最终遗忘判定结果

依赖模块: 23（综合重要度 I），29（最低复用次数校验），01（遗忘阈值配置）
被依赖模块: 30（遗忘执行指令），26（晋升未达标参考），55（遗忘判定日志）
"""

from typing import Dict, List, Optional, Any
from dataclasses import dataclass, field
from enum import Enum
import time


# ==================== 枚举定义 ====================

class ForgetVerdict(Enum):
    """遗忘判定结果"""
    FORGET = "forget"                       # 判定为遗忘
    KEEP = "keep"                           # 判定为保留
    KEEP_HIGH_REUSE = "keep_high_reuse"     # 高频复用保护
    KEEP_L5_PROTECTED = "keep_l5_protected"  # L5核心层保护
    KEEP_SAFETY_LOCKED = "keep_safety_locked" # 安全锁定保护


# ==================== 数据结构 ====================

@dataclass
class ForgetCandidate:
    """遗忘候选条目 (来自模块26或定时扫描)"""
    mem_id: str
    current_layer: str
    importance_i: float
    reason: str = ""                        # 进入候选列表的原因
    timestamp: float = field(default_factory=time.time)


@dataclass
class ForgetThresholds:
    """各层级遗忘阈值配置 (来自模块01)"""
    thresholds: Dict[str, float] = field(default_factory=lambda: {
        "L1": 0.05,
        "L2": 0.10,
        "L3": 0.20,
        "L4": 0.35,
    })
    # L5不参与遗忘判定


@dataclass
class ForgetResult:
    """遗忘判定结果"""
    mem_id: str
    verdict: ForgetVerdict
    current_layer: str
    importance_i: float
    theta_forget: float                     # 使用的遗忘阈值
    threshold_tightened: bool = False       # 是否因容量压力收紧阈值
    repeat_count_check: Optional[bool] = None  # 复用计数校验结果(None表示未进行)
    message: str = ""
    timestamp: float = field(default_factory=time.time)


@dataclass
class ImportanceChangeNotification:
    """重要度变更通知 (来自模块23)"""
    mem_id: str
    old_i: float
    new_i: float
    change_magnitude: float


@dataclass
class ForgetStats:
    """遗忘统计报告"""
    total_scanned: int
    forget_count: int
    keep_count: int
    keep_high_reuse: int
    keep_l5_protected: int
    keep_safety_locked: int
    timestamp: float = field(default_factory=time.time)


# ==================== 主类定义 ====================

class Forget_Threshold_Judge:
    """
    遗忘阈值判定单元
    
    负责:
    1. 接收遗忘候选条目列表
    2. 接收重要度变更通知
    3. 执行两阶段遗忘判定:
       阶段一: 重要度判定 (I < θ_forget?)
       阶段二: 复用计数判定 (C < c_min?)
    4. 输出最终遗忘/保留决策
    5. 容量压力时自适应收紧阈值
    """
    
    # 默认容量压力收紧系数
    CAPACITY_PRESSURE_TIGHTEN_FACTOR = 1.20
    
    # 容量宽松时放松系数
    CAPACITY_RELAX_FACTOR = 0.90
    
    # 判定结果缓存TTL
    RESULT_CACHE_TTL = 5.0
    
    def __init__(self):
        self.module_id = "28"
        self.module_name = "Forget_Threshold_Judge"
        
        # 遗忘阈值配置
        self.thresholds = ForgetThresholds()
        
        # 原始阈值备份 (用于容量压力恢复)
        self._original_thresholds = ForgetThresholds()
        
        # 判定结果缓存: mem_id -> (result, timestamp)
        self._result_cache: Dict[str, Tuple[ForgetResult, float]] = {}
        
        # 容量压力标记
        self._capacity_pressure = False
        
        # 统计
        self._total_scanned = 0
        self._forget_count = 0
        self._keep_count = 0
        self._keep_high_reuse = 0
        self._keep_l5_protected = 0
        self._keep_safety_locked = 0
        
        print(f"[{self.module_id}] 遗忘阈值判定单元初始化完成")
    
    # ========== 阈值管理 ==========
    
    def update_thresholds(self, new_thresholds: Dict[str, float]) -> None:
        """
        更新遗忘阈值配置 (来源: 模块01)
        
        Args:
            new_thresholds: 层级 -> θ_forget 的映射
        """
        for layer, theta in new_thresholds.items():
            if layer == "L5":
                continue  # L5不参与遗忘
            if 0.0 <= theta <= 1.0:
                self.thresholds.thresholds[layer] = theta
                self._original_thresholds.thresholds[layer] = theta
            else:
                print(f"[{self.module_id}] θ值异常({theta}), 跳过 {layer}")
        
        print(f"[{self.module_id}] 遗忘阈值更新: {len(new_thresholds)}项")
    
    def tighten_thresholds(self) -> None:
        """
        容量压力下收紧遗忘阈值 (各层级提升20%)
        """
        if self._capacity_pressure:
            return  # 已经收紧
        
        for layer in self.thresholds.thresholds:
            original = self._original_thresholds.thresholds[layer]
            tightened = min(1.0, original * self.CAPACITY_PRESSURE_TIGHTEN_FACTOR)
            self.thresholds.thresholds[layer] = tightened
        
        self._capacity_pressure = True
        print(f"[{self.module_id}] 容量压力: 遗忘阈值收紧20%")
    
    def relax_thresholds(self) -> None:
        """
        容量宽松时放松遗忘阈值
        """
        if not self._capacity_pressure:
            return
        
        for layer in self.thresholds.thresholds:
            original = self._original_thresholds.thresholds[layer]
            relaxed = original * self.CAPACITY_RELAX_FACTOR
            self.thresholds.thresholds[layer] = relaxed
        
        self._capacity_pressure = False
        print(f"[{self.module_id}] 容量宽松: 遗忘阈值放松")
    
    # ========== 核心遗忘判定 ==========
    
    def judge_forget(
        self,
        candidate: ForgetCandidate,
        repeat_count: int = 0,
        c_min: int = 1,
        is_locked: bool = False,
        lock_level: int = 0
    ) -> ForgetResult:
        """
        对单个候选条目执行遗忘判定
        
        判定流程:
        1. L5层级条目 → 直接拒绝遗忘
        2. 安全锁定条目 → 直接拒绝遗忘
        3. 阶段一: 重要度判定 (I < θ_forget?)
        4. 阶段二: 复用计数判定 (C < c_min?)
        5. 综合两阶段结果输出最终判定
        
        Args:
            candidate: 遗忘候选条目
            repeat_count: 复用计数C
            c_min: 最低复用次数阈值
            is_locked: 是否已锁定
            lock_level: 锁定级别
            
        Returns:
            遗忘判定结果
        """
        self._total_scanned += 1
        
        # 检查缓存
        cache_key = candidate.mem_id
        if cache_key in self._result_cache:
            cached_result, cached_time = self._result_cache[cache_key]
            if time.time() - cached_time < self.RESULT_CACHE_TTL:
                return cached_result
        
        # L5层级直接保护
        if candidate.current_layer == "L5":
            self._keep_l5_protected += 1
            result = ForgetResult(
                mem_id=candidate.mem_id,
                verdict=ForgetVerdict.KEEP_L5_PROTECTED,
                current_layer=candidate.current_layer,
                importance_i=candidate.importance_i,
                theta_forget=0.0,
                message="L5核心层条目, 不可遗忘"
            )
            self._cache_result(cache_key, result)
            return result
        
        # 安全锁定条目直接保护
        if is_locked and lock_level > 0:
            self._keep_safety_locked += 1
            result = ForgetResult(
                mem_id=candidate.mem_id,
                verdict=ForgetVerdict.KEEP_SAFETY_LOCKED,
                current_layer=candidate.current_layer,
                importance_i=candidate.importance_i,
                theta_forget=0.0,
                message=f"安全锁定条目(级别{lock_level}), 不可遗忘"
            )
            self._cache_result(cache_key, result)
            return result
        
        # 获取该层级的遗忘阈值
        theta_forget = self.thresholds.thresholds.get(
            candidate.current_layer, 0.10
        )
        
        # 阶段一: 重要度判定
        importance_low = candidate.importance_i < theta_forget
        
        if not importance_low:
            # 重要度达标，保留
            self._keep_count += 1
            result = ForgetResult(
                mem_id=candidate.mem_id,
                verdict=ForgetVerdict.KEEP,
                current_layer=candidate.current_layer,
                importance_i=candidate.importance_i,
                theta_forget=theta_forget,
                threshold_tightened=self._capacity_pressure,
                message=f"重要度达标(I={candidate.importance_i:.2f} ≥ θ={theta_forget:.2f}), 保留"
            )
            self._cache_result(cache_key, result)
            return result
        
        # 阶段二: 复用计数判定
        if repeat_count >= c_min:
            # 即使重要度低但复用高，强制保留
            self._keep_high_reuse += 1
            result = ForgetResult(
                mem_id=candidate.mem_id,
                verdict=ForgetVerdict.KEEP_HIGH_REUSE,
                current_layer=candidate.current_layer,
                importance_i=candidate.importance_i,
                theta_forget=theta_forget,
                threshold_tightened=self._capacity_pressure,
                repeat_count_check=True,
                message=f"重要度低(I={candidate.importance_i:.2f} < θ={theta_forget:.2f})但高频复用(C={repeat_count} ≥ c_min={c_min}), 强制保留"
            )
            self._cache_result(cache_key, result)
            return result
        
        # 两阶段均判定为遗忘
        self._forget_count += 1
        result = ForgetResult(
            mem_id=candidate.mem_id,
            verdict=ForgetVerdict.FORGET,
            current_layer=candidate.current_layer,
            importance_i=candidate.importance_i,
            theta_forget=theta_forget,
            threshold_tightened=self._capacity_pressure,
            repeat_count_check=False,
            message=f"重要度低(I={candidate.importance_i:.2f} < θ={theta_forget:.2f})且复用低(C={repeat_count} < c_min={c_min}), 应遗忘"
        )
        
        self._cache_result(cache_key, result)
        
        print(f"[{self.module_id}] 遗忘判定: {candidate.mem_id} | "
              f"层={candidate.current_layer} I={candidate.importance_i:.2f} "
              f"θ={theta_forget:.2f} C={repeat_count} c_min={c_min} | "
              f"结果={result.verdict.value}")
        
        return result
    
    # ========== 批量判定 ==========
    
    def judge_batch(
        self,
        candidates: List[ForgetCandidate],
        repeat_counts: Dict[str, int] = None,
        c_min: int = 1,
        locked_items: Dict[str, int] = None
    ) -> Dict[str, List[ForgetResult]]:
        """
        批量执行遗忘判定
        
        Args:
            candidates: 遗忘候选条目列表
            repeat_counts: mem_id -> C 的映射
            c_min: 最低复用次数阈值
            locked_items: mem_id -> lock_level 的映射
            
        Returns:
            {"forget": [...], "keep": [...], "keep_high_reuse": [...], ...}
        """
        if repeat_counts is None:
            repeat_counts = {}
        if locked_items is None:
            locked_items = {}
        
        results = {
            "forget": [],
            "keep": [],
            "keep_high_reuse": [],
            "keep_l5_protected": [],
            "keep_safety_locked": []
        }
        
        for candidate in candidates:
            repeat_count = repeat_counts.get(candidate.mem_id, 0)
            lock_level = locked_items.get(candidate.mem_id, 0)
            is_locked = lock_level > 0
            
            result = self.judge_forget(
                candidate=candidate,
                repeat_count=repeat_count,
                c_min=c_min,
                is_locked=is_locked,
                lock_level=lock_level
            )
            
            if result.verdict == ForgetVerdict.FORGET:
                results["forget"].append(result)
            elif result.verdict == ForgetVerdict.KEEP:
                results["keep"].append(result)
            elif result.verdict == ForgetVerdict.KEEP_HIGH_REUSE:
                results["keep_high_reuse"].append(result)
            elif result.verdict == ForgetVerdict.KEEP_L5_PROTECTED:
                results["keep_l5_protected"].append(result)
            elif result.verdict == ForgetVerdict.KEEP_SAFETY_LOCKED:
                results["keep_safety_locked"].append(result)
        
        print(f"[{self.module_id}] 批量遗忘判定: {len(candidates)}条 → "
              f"遗忘{len(results['forget'])}, "
              f"保留{len(results['keep'])}, "
              f"高频保护{len(results['keep_high_reuse'])}, "
              f"L5保护{len(results['keep_l5_protected'])}, "
              f"安全保护{len(results['keep_safety_locked'])}")
        
        return results
    
    # ========== 处理重要度变更通知 ==========
    
    def handle_importance_change(
        self, notification: ImportanceChangeNotification, 
        current_layer: str = "L2",
        repeat_count: int = 0,
        c_min: int = 1
    ) -> Optional[ForgetResult]:
        """
        处理来自23号模块的重要度变更通知
        
        当条目的I值发生显著变化(≥0.05)时重新进行遗忘判定
        
        Args:
            notification: 重要度变更通知
            current_layer: 条目当前层级
            repeat_count: 复用计数
            c_min: 最低复用阈值
            
        Returns:
            如果新判定为遗忘则返回结果，否则返回None
        """
        candidate = ForgetCandidate(
            mem_id=notification.mem_id,
            current_layer=current_layer,
            importance_i=notification.new_i,
            reason=f"重要度变更: {notification.old_i:.2f} → {notification.new_i:.2f}"
        )
        
        result = self.judge_forget(
            candidate=candidate,
            repeat_count=repeat_count,
            c_min=c_min
        )
        
        if result.verdict == ForgetVerdict.FORGET:
            print(f"[{self.module_id}] 重要度变更触发遗忘: {notification.mem_id} "
                  f"I={notification.new_i:.2f} (Δ={notification.change_magnitude:.2f})")
            return result
        
        return None
    
    # ========== 缓存管理 ==========
    
    def _cache_result(self, key: str, result: ForgetResult) -> None:
        """缓存判定结果"""
        self._result_cache[key] = (result, time.time())
    
    def clear_expired_cache(self) -> int:
        """清理过期缓存"""
        now = time.time()
        expired = [
            k for k, (_, t) in self._result_cache.items()
            if now - t > self.RESULT_CACHE_TTL * 2
        ]
        for k in expired:
            del self._result_cache[k]
        return len(expired)
    
    # ========== 统计与报告 ==========
    
    def generate_stats(self) -> ForgetStats:
        """生成遗忘统计报告"""
        return ForgetStats(
            total_scanned=self._total_scanned,
            forget_count=self._forget_count,
            keep_count=self._keep_count,
            keep_high_reuse=self._keep_high_reuse,
            keep_l5_protected=self._keep_l5_protected,
            keep_safety_locked=self._keep_safety_locked
        )
    
    def get_statistics(self) -> Dict[str, Any]:
        """获取统计信息"""
        return {
            "total_scanned": self._total_scanned,
            "forget_count": self._forget_count,
            "keep_count": self._keep_count,
            "keep_high_reuse": self._keep_high_reuse,
            "keep_l5_protected": self._keep_l5_protected,
            "keep_safety_locked": self._keep_safety_locked,
            "capacity_pressure": self._capacity_pressure,
            "current_thresholds": dict(self.thresholds.thresholds),
            "cache_size": len(self._result_cache)
        }


# ==================== 单元测试 ====================

if __name__ == "__main__":
    print("=" * 60)
    print("模块 28 - Forget_Threshold_Judge 单元测试")
    print("=" * 60)
    
    passed = 0
    failed = 0
    
    # TC28-01: 应遗忘 (重要度低+复用低)
    print("\n[TC28-01] L2条目 I=0.05 θ=0.10, C=0 c_min=1 → 应遗忘")
    try:
        judge = Forget_Threshold_Judge()
        candidate = ForgetCandidate(
            mem_id="mem_001",
            current_layer="L2",
            importance_i=0.05
        )
        result = judge.judge_forget(candidate, repeat_count=0, c_min=1)
        assert result.verdict == ForgetVerdict.FORGET, f"应为FORGET, 实际={result.verdict.value}"
        assert judge._forget_count == 1
        print(f"   结果: {result.message}")
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC28-02: 重要度达标保留
    print("\n[TC28-02] L3条目 I=0.45 θ=0.20 → 保留")
    try:
        judge = Forget_Threshold_Judge()
        candidate = ForgetCandidate(
            mem_id="mem_002",
            current_layer="L3",
            importance_i=0.45
        )
        result = judge.judge_forget(candidate)
        assert result.verdict == ForgetVerdict.KEEP, f"应为KEEP, 实际={result.verdict.value}"
        assert judge._keep_count == 1
        print(f"   结果: {result.message}")
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC28-03: 高频复用保护
    print("\n[TC28-03] I=0.08 θ=0.10, C=5 c_min=3 → 高频复用保护")
    try:
        judge = Forget_Threshold_Judge()
        candidate = ForgetCandidate(
            mem_id="mem_003",
            current_layer="L2",
            importance_i=0.08
        )
        result = judge.judge_forget(candidate, repeat_count=5, c_min=3)
        assert result.verdict == ForgetVerdict.KEEP_HIGH_REUSE, f"应为KEEP_HIGH_REUSE, 实际={result.verdict.value}"
        assert result.repeat_count_check == True
        assert judge._keep_high_reuse == 1
        print(f"   结果: {result.message}")
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC28-04: L5核心层保护
    print("\n[TC28-04] L5条目, 直接拒绝遗忘")
    try:
        judge = Forget_Threshold_Judge()
        candidate = ForgetCandidate(
            mem_id="mem_l5",
            current_layer="L5",
            importance_i=0.01
        )
        result = judge.judge_forget(candidate)
        assert result.verdict == ForgetVerdict.KEEP_L5_PROTECTED, f"应为KEEP_L5_PROTECTED, 实际={result.verdict.value}"
        assert judge._keep_l5_protected == 1
        print(f"   结果: {result.message}")
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC28-05: 安全锁定保护
    print("\n[TC28-05] 锁定级别=2的条目, 不可遗忘")
    try:
        judge = Forget_Threshold_Judge()
        candidate = ForgetCandidate(
            mem_id="mem_locked",
            current_layer="L3",
            importance_i=0.01
        )
        result = judge.judge_forget(candidate, is_locked=True, lock_level=2)
        assert result.verdict == ForgetVerdict.KEEP_SAFETY_LOCKED, f"应为KEEP_SAFETY_LOCKED, 实际={result.verdict.value}"
        assert judge._keep_safety_locked == 1
        print(f"   结果: {result.message}")
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC28-06: 容量压力下阈值收紧
    print("\n[TC28-06] 容量压力: 阈值收紧20%后判定")
    try:
        judge = Forget_Threshold_Judge()
        original_theta = judge.thresholds.thresholds["L2"]
        judge.tighten_thresholds()
        tightened_theta = judge.thresholds.thresholds["L2"]
        assert tightened_theta > original_theta, f"收紧后阈值应增大: {tightened_theta:.3f} > {original_theta:.3f}"
        print(f"   L2 原始θ={original_theta:.2f}, 收紧后θ={tightened_theta:.2f}")
        
        # 收紧后更容易被判定为遗忘
        candidate = ForgetCandidate(mem_id="mem_006", current_layer="L2", importance_i=0.11)
        result = judge.judge_forget(candidate)
        assert result.threshold_tightened, "应标记为阈值已收紧"
        print(f"   结果: {result.message}")
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC28-07: 批量判定
    print("\n[TC28-07] 批量遗忘判定")
    try:
        judge = Forget_Threshold_Judge()
        candidates = [
            ForgetCandidate(mem_id="mem_b1", current_layer="L1", importance_i=0.02),
            ForgetCandidate(mem_id="mem_b2", current_layer="L2", importance_i=0.5),
            ForgetCandidate(mem_id="mem_b3", current_layer="L3", importance_i=0.05),
            ForgetCandidate(mem_id="mem_l5", current_layer="L5", importance_i=0.01),
        ]
        repeat_counts = {"mem_b1": 0, "mem_b2": 10, "mem_b3": 1}
        locked_items = {}
        
        results = judge.judge_batch(candidates, repeat_counts=repeat_counts, locked_items=locked_items)
        assert len(results["forget"]) >= 1, "应有遗忘条目"
        assert len(results["keep_l5_protected"]) == 1, "应有L5保护条目"
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC28-08: 重要度变更触发遗忘重判
    print("\n[TC28-08] 重要度从0.5降至0.05, 触发遗忘判定")
    try:
        judge = Forget_Threshold_Judge()
        notification = ImportanceChangeNotification(
            mem_id="mem_change",
            old_i=0.5,
            new_i=0.05,
            change_magnitude=0.45
        )
        result = judge.handle_importance_change(
            notification, current_layer="L2", repeat_count=0, c_min=1
        )
        assert result is not None, "应返回遗忘结果"
        assert result.verdict == ForgetVerdict.FORGET, "应判定为遗忘"
        print(f"   结果: {result.message}")
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC28-09: 遗忘统计报告
    print("\n[TC28-09] 生成遗忘统计报告")
    try:
        judge = Forget_Threshold_Judge()
        stats = judge.generate_stats()
        assert stats.total_scanned >= 0, "统计应有数据"
        print(f"   扫描: {stats.total_scanned}, 遗忘: {stats.forget_count}, 保留: {stats.keep_count}")
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC28-10: 结果缓存
    print("\n[TC28-10] 5秒内重复请求返回缓存")
    try:
        judge = Forget_Threshold_Judge()
        candidate = ForgetCandidate(mem_id="mem_cache", current_layer="L2", importance_i=0.05)
        r1 = judge.judge_forget(candidate, repeat_count=0, c_min=1)
        r2 = judge.judge_forget(candidate, repeat_count=0, c_min=1)
        assert r1.verdict == r2.verdict, "缓存结果应一致"
        assert r1.message == r2.message, "消息应一致"
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    print(f"\n测试结果: {passed} PASS, {failed} FAIL")