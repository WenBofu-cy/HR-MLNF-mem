#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
模块编号: 26
模块名称: Promotion_Condition_Judge（记忆晋升双条件判定）
所属分区: 五、核心运行规则执行单元
核心职责: 判断记忆条目是否同时满足时间达标与重要度达标两个晋升条件，输出晋升允许/拒绝的最终判定结果

依赖模块: 07（时间达标判定），23（综合重要度查询），01（晋升阈值配置）
被依赖模块: 27（晋升执行指令），28（未达标参考），55（判定日志归档）
"""

from typing import Dict, List, Optional, Any, Tuple
from dataclasses import dataclass, field
from enum import Enum
import time


# ==================== 枚举定义 ====================

class PromotionVerdict(Enum):
    """晋升判定结果"""
    APPROVED = "approved"                     # 双条件达标，允许晋升
    REJECTED_TIME = "rejected_time"           # 时间未达标
    REJECTED_IMPORTANCE = "rejected_importance"  # 重要度未达标
    REJECTED_BOTH = "rejected_both"           # 双条件均未达标
    REJECTED_INVALID = "rejected_invalid"     # 目标层级非法


class DataStaleness(Enum):
    """数据新鲜度"""
    FRESH = "fresh"
    STALE = "stale"


# ==================== 数据结构 ====================

@dataclass
class PromotionRequest:
    """晋升判定请求 (来自各层存储模块)"""
    mem_id: str
    current_layer: str
    target_layer: str
    retention_seconds: float = 0.0           # 当前留存时长
    importance_i: float = 0.0                # 综合重要度
    timestamp: float = field(default_factory=time.time)


@dataclass
class PromotionThresholds:
    """各层级晋升阈值配置 (来自模块01)"""
    thresholds: Dict[str, Tuple[float, float]] = field(default_factory=lambda: {
        "L1_to_L2": (60.0, 0.15),            # (时间阈值τ, 重要度阈值θ)
        "L2_to_L3": (3600.0, 0.30),
        "L3_to_L4": (86400.0, 0.55),
        "L4_to_L5": (604800.0, 0.85),
    })
    
    def get(self, current_layer: str) -> Tuple[float, float]:
        """获取指定层级的晋升阈值"""
        key = f"{current_layer}_to_{self._next_layer(current_layer)}"
        return self.thresholds.get(key, (3600.0, 0.30))
    
    @staticmethod
    def _next_layer(layer: str) -> str:
        """获取下一层级"""
        layer_map = {"L1": "L2", "L2": "L3", "L3": "L4", "L4": "L5"}
        return layer_map.get(layer, "L2")


@dataclass
class PromotionResult:
    """晋升判定结果"""
    mem_id: str
    verdict: PromotionVerdict
    current_layer: str
    target_layer: str
    time_condition_met: bool
    importance_condition_met: bool
    retention_seconds: float
    importance_i: float
    tau: float                               # 使用的时间阈值
    theta: float                             # 使用的重要度阈值
    message: str = ""
    timestamp: float = field(default_factory=time.time)


@dataclass
class PromotionStats:
    """晋升统计报告"""
    total_judged: int
    approved: int
    rejected_time: int
    rejected_importance: int
    rejected_both: int
    rejected_invalid: int
    timestamp: float = field(default_factory=time.time)


# ==================== 主类定义 ====================

class Promotion_Condition_Judge:
    """
    记忆晋升双条件判定单元
    
    负责:
    1. 接收来自各层存储模块的晋升判定请求
    2. 根据层级查询对应的时间阈值和重要度阈值
    3. 执行双条件判定: 时间达标 AND 重要度达标
    4. 输出判定结果，允许的推送给27号，未达标的推送给28号
    """
    
    # 判定结果缓存TTL（秒）
    RESULT_CACHE_TTL = 5.0
    
    def __init__(self):
        self.module_id = "26"
        self.module_name = "Promotion_Condition_Judge"
        
        # 晋升阈值配置
        self.thresholds = PromotionThresholds()
        
        # 判定结果缓存: mem_id -> (result, timestamp)
        self._result_cache: Dict[str, Tuple[PromotionResult, float]] = {}
        
        # 统计
        self._total_judged = 0
        self._approved_count = 0
        self._rejected_time = 0
        self._rejected_importance = 0
        self._rejected_both = 0
        self._rejected_invalid = 0
        
        print(f"[{self.module_id}] 晋升双条件判定单元初始化完成")
    
    # ========== 阈值管理 ==========
    
    def update_thresholds(self, new_thresholds: Dict[str, Tuple[float, float]]) -> None:
        """
        更新晋升阈值配置 (来源: 模块01)
        
        Args:
            new_thresholds: 层级 -> (τ, θ) 的映射
        """
        for key, (tau, theta) in new_thresholds.items():
            if tau <= 0:
                print(f"[{self.module_id}] τ值异常({tau}), 跳过 {key}")
                continue
            if theta < 0 or theta > 1.0:
                print(f"[{self.module_id}] θ值异常({theta}), 跳过 {key}")
                continue
            self.thresholds.thresholds[key] = (tau, theta)
        
        print(f"[{self.module_id}] 晋升阈值更新: {len(new_thresholds)}项")
    
    def get_threshold_for_promotion(
        self, current_layer: str
    ) -> Tuple[float, float]:
        """
        获取指定层级的晋升阈值
        
        Args:
            current_layer: 当前层级 (L1-L4)
            
        Returns:
            (τ, θ) 时间阈值和重要度阈值
        """
        return self.thresholds.get(current_layer)
    
    # ========== 核心判定逻辑 ==========
    
    def judge_promotion(self, request: PromotionRequest) -> PromotionResult:
        """
        执行晋升双条件判定
        
        判定逻辑:
        - 条件一(时间条件): 留存时长 ≥ τ
        - 条件二(重要度条件): 综合重要度 I ≥ θ
        - 双条件均达标 → APPROVED
        - 时间未达标 → REJECTED_TIME
        - 重要度未达标 → REJECTED_IMPORTANCE
        - 双条件均未达标 → REJECTED_BOTH
        
        Args:
            request: 晋升判定请求
            
        Returns:
            判定结果
        """
        self._total_judged += 1
        
        # 检查缓存
        cache_key = request.mem_id
        if cache_key in self._result_cache:
            cached_result, cached_time = self._result_cache[cache_key]
            if time.time() - cached_time < self.RESULT_CACHE_TTL:
                return cached_result
        
        # 验证晋升路径合法性
        valid_transitions = {
            "L1": "L2", "L2": "L3", "L3": "L4", "L4": "L5"
        }
        expected_target = valid_transitions.get(request.current_layer)
        if expected_target is None or request.target_layer != expected_target:
            self._rejected_invalid += 1
            result = PromotionResult(
                mem_id=request.mem_id,
                verdict=PromotionVerdict.REJECTED_INVALID,
                current_layer=request.current_layer,
                target_layer=request.target_layer,
                time_condition_met=False,
                importance_condition_met=False,
                retention_seconds=request.retention_seconds,
                importance_i=request.importance_i,
                tau=0.0,
                theta=0.0,
                message=f"晋升路径非法: {request.current_layer} → {request.target_layer}"
            )
            self._cache_result(cache_key, result)
            return result
        
        # 获取阈值
        tau, theta = self.thresholds.get(request.current_layer)
        
        # 条件一: 时间条件判定
        time_met = request.retention_seconds >= tau
        
        # 条件二: 重要度条件判定
        importance_met = request.importance_i >= theta
        
        # 综合判定
        if time_met and importance_met:
            verdict = PromotionVerdict.APPROVED
            self._approved_count += 1
            message = f"双条件达标: 时间({request.retention_seconds:.0f}s ≥ {tau:.0f}s) AND 重要度({request.importance_i:.2f} ≥ {theta:.2f})"
        elif not time_met and importance_met:
            verdict = PromotionVerdict.REJECTED_TIME
            self._rejected_time += 1
            message = f"时间未达标: {request.retention_seconds:.0f}s < {tau:.0f}s"
        elif time_met and not importance_met:
            verdict = PromotionVerdict.REJECTED_IMPORTANCE
            self._rejected_importance += 1
            message = f"重要度未达标: {request.importance_i:.2f} < {theta:.2f}"
        else:
            verdict = PromotionVerdict.REJECTED_BOTH
            self._rejected_both += 1
            message = f"双条件均未达标"
        
        result = PromotionResult(
            mem_id=request.mem_id,
            verdict=verdict,
            current_layer=request.current_layer,
            target_layer=request.target_layer,
            time_condition_met=time_met,
            importance_condition_met=importance_met,
            retention_seconds=request.retention_seconds,
            importance_i=request.importance_i,
            tau=tau,
            theta=theta,
            message=message
        )
        
        # 缓存结果
        self._cache_result(cache_key, result)
        
        print(f"[{self.module_id}] 晋升判定: {request.mem_id} | "
              f"{request.current_layer}→{request.target_layer} | "
              f"时间={'✓' if time_met else '✗'} 重要度={'✓' if importance_met else '✗'} | "
              f"结果={verdict.value}")
        
        return result
    
    # ========== 批量判定 ==========
    
    def judge_batch(
        self, requests: List[PromotionRequest]
    ) -> Dict[str, List[PromotionResult]]:
        """
        批量执行晋升判定
        
        Args:
            requests: 晋升判定请求列表
            
        Returns:
            {"approved": [...], "rejected_time": [...], "rejected_importance": [...], "rejected_both": [...]}
        """
        results = {
            "approved": [],
            "rejected_time": [],
            "rejected_importance": [],
            "rejected_both": [],
            "rejected_invalid": []
        }
        
        for request in requests:
            result = self.judge_promotion(request)
            
            if result.verdict == PromotionVerdict.APPROVED:
                results["approved"].append(result)
            elif result.verdict == PromotionVerdict.REJECTED_TIME:
                results["rejected_time"].append(result)
            elif result.verdict == PromotionVerdict.REJECTED_IMPORTANCE:
                results["rejected_importance"].append(result)
            elif result.verdict == PromotionVerdict.REJECTED_BOTH:
                results["rejected_both"].append(result)
            else:
                results["rejected_invalid"].append(result)
        
        print(f"[{self.module_id}] 批量判定: {len(requests)}条 → "
              f"通过{len(results['approved'])}, "
              f"时间未达{len(results['rejected_time'])}, "
              f"重要度未达{len(results['rejected_importance'])}, "
              f"双未达{len(results['rejected_both'])}")
        
        return results
    
    # ========== 未达标条目推送 ==========
    
    def get_forget_candidates(
        self, results: Dict[str, List[PromotionResult]]
    ) -> List[Dict[str, Any]]:
        """
        提取需要推送给28号遗忘判定的条目
        (重要度未达标或双条件未达标的条目)
        
        Args:
            results: 批量判定结果
            
        Returns:
            遗忘候选条目列表
        """
        candidates = []
        
        for result in results.get("rejected_importance", []):
            candidates.append({
                "mem_id": result.mem_id,
                "current_layer": result.current_layer,
                "importance_i": result.importance_i,
                "reason": "重要度未达晋升阈值"
            })
        
        for result in results.get("rejected_both", []):
            candidates.append({
                "mem_id": result.mem_id,
                "current_layer": result.current_layer,
                "importance_i": result.importance_i,
                "reason": "双条件未达晋升阈值"
            })
        
        return candidates
    
    # ========== 提前通知 ==========
    
    def get_near_promotion_items(
        self, requests: List[PromotionRequest]
    ) -> List[Dict[str, Any]]:
        """
        识别即将达标的条目 (留存时长 ≥ τ × 0.8)
        
        Args:
            requests: 晋升判定请求列表
            
        Returns:
            即将达标条目列表
        """
        near_items = []
        
        for request in requests:
            tau, theta = self.thresholds.get(request.current_layer)
            
            # 时间接近阈值 (≥ 80%) 但重要度已达标
            if (request.retention_seconds >= tau * 0.8 and 
                request.retention_seconds < tau and
                request.importance_i >= theta):
                near_items.append({
                    "mem_id": request.mem_id,
                    "current_layer": request.current_layer,
                    "target_layer": request.target_layer,
                    "retention_seconds": request.retention_seconds,
                    "tau": tau,
                    "progress": request.retention_seconds / tau
                })
        
        return near_items
    
    # ========== 缓存管理 ==========
    
    def _cache_result(self, key: str, result: PromotionResult) -> None:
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
    
    def generate_stats(self) -> PromotionStats:
        """生成晋升统计报告"""
        return PromotionStats(
            total_judged=self._total_judged,
            approved=self._approved_count,
            rejected_time=self._rejected_time,
            rejected_importance=self._rejected_importance,
            rejected_both=self._rejected_both,
            rejected_invalid=self._rejected_invalid
        )
    
    def get_statistics(self) -> Dict[str, Any]:
        """获取统计信息"""
        return {
            "total_judged": self._total_judged,
            "approved": self._approved_count,
            "rejected_time": self._rejected_time,
            "rejected_importance": self._rejected_importance,
            "rejected_both": self._rejected_both,
            "rejected_invalid": self._rejected_invalid,
            "cache_size": len(self._result_cache)
        }


# ==================== 单元测试 ====================

if __name__ == "__main__":
    print("=" * 60)
    print("模块 26 - Promotion_Condition_Judge 单元测试")
    print("=" * 60)
    
    passed = 0
    failed = 0
    
    # TC26-01: 双条件达标，允许晋升
    print("\n[TC26-01] L1条目, 留存65s(τ=60), I=0.25(θ=0.15)")
    try:
        judge = Promotion_Condition_Judge()
        request = PromotionRequest(
            mem_id="mem_001",
            current_layer="L1",
            target_layer="L2",
            retention_seconds=65.0,
            importance_i=0.25
        )
        result = judge.judge_promotion(request)
        assert result.verdict == PromotionVerdict.APPROVED, f"应为APPROVED, 实际={result.verdict.value}"
        assert result.time_condition_met and result.importance_condition_met
        print(f"   结果: {result.message}")
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC26-02: 时间未达标
    print("\n[TC26-02] L2条目, 留存2000s(τ=3600), I=0.5(θ=0.30)")
    try:
        judge = Promotion_Condition_Judge()
        request = PromotionRequest(
            mem_id="mem_002",
            current_layer="L2",
            target_layer="L3",
            retention_seconds=2000.0,
            importance_i=0.5
        )
        result = judge.judge_promotion(request)
        assert result.verdict == PromotionVerdict.REJECTED_TIME, f"应为REJECTED_TIME, 实际={result.verdict.value}"
        assert not result.time_condition_met
        assert result.importance_condition_met  # 重要度是达标的
        print(f"   结果: {result.message}")
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC26-03: 重要度未达标
    print("\n[TC26-03] L3条目, 留存100000s(τ=86400), I=0.4(θ=0.55)")
    try:
        judge = Promotion_Condition_Judge()
        request = PromotionRequest(
            mem_id="mem_003",
            current_layer="L3",
            target_layer="L4",
            retention_seconds=100000.0,
            importance_i=0.4
        )
        result = judge.judge_promotion(request)
        assert result.verdict == PromotionVerdict.REJECTED_IMPORTANCE, f"应为REJECTED_IMPORTANCE, 实际={result.verdict.value}"
        assert result.time_condition_met
        assert not result.importance_condition_met
        print(f"   结果: {result.message}")
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC26-04: 双条件均未达标
    print("\n[TC26-04] L4条目, 留存500000s(τ=604800), I=0.7(θ=0.85)")
    try:
        judge = Promotion_Condition_Judge()
        request = PromotionRequest(
            mem_id="mem_004",
            current_layer="L4",
            target_layer="L5",
            retention_seconds=500000.0,
            importance_i=0.7
        )
        result = judge.judge_promotion(request)
        assert result.verdict == PromotionVerdict.REJECTED_BOTH, f"应为REJECTED_BOTH, 实际={result.verdict.value}"
        assert not result.time_condition_met and not result.importance_condition_met
        print(f"   结果: {result.message}")
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC26-05: 非法晋升路径
    print("\n[TC26-05] 跳跃晋升 L1→L3, 应拒绝")
    try:
        judge = Promotion_Condition_Judge()
        request = PromotionRequest(
            mem_id="mem_005",
            current_layer="L1",
            target_layer="L3",
            retention_seconds=100.0,
            importance_i=0.9
        )
        result = judge.judge_promotion(request)
        assert result.verdict == PromotionVerdict.REJECTED_INVALID, f"应为REJECTED_INVALID, 实际={result.verdict.value}"
        print(f"   结果: {result.message}")
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC26-06: 批量判定
    print("\n[TC26-06] 批量判定5条请求")
    try:
        judge = Promotion_Condition_Judge()
        requests = [
            PromotionRequest(mem_id="mem_b1", current_layer="L1", target_layer="L2",
                           retention_seconds=65.0, importance_i=0.25),
            PromotionRequest(mem_id="mem_b2", current_layer="L2", target_layer="L3",
                           retention_seconds=2000.0, importance_i=0.5),
            PromotionRequest(mem_id="mem_b3", current_layer="L3", target_layer="L4",
                           retention_seconds=100000.0, importance_i=0.4),
            PromotionRequest(mem_id="mem_b4", current_layer="L4", target_layer="L5",
                           retention_seconds=500000.0, importance_i=0.7),
            PromotionRequest(mem_id="mem_b5", current_layer="L1", target_layer="L2",
                           retention_seconds=30.0, importance_i=0.1),
        ]
        results = judge.judge_batch(requests)
        assert len(results["approved"]) == 1, f"应有1条通过, 实际={len(results['approved'])}"
        assert len(results["rejected_time"]) == 1, f"应有1条时间未达"
        assert len(results["rejected_importance"]) == 1, f"应有1条重要度未达"
        assert len(results["rejected_both"]) == 2, f"应有2条双未达"
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC26-07: 遗忘候选推送
    print("\n[TC26-07] 提取遗忘候选条目")
    try:
        judge = Promotion_Condition_Judge()
        requests = [
            PromotionRequest(mem_id="mem_f1", current_layer="L2", target_layer="L3",
                           retention_seconds=5000.0, importance_i=0.1),
            PromotionRequest(mem_id="mem_f2", current_layer="L2", target_layer="L3",
                           retention_seconds=1000.0, importance_i=0.1),
        ]
        results = judge.judge_batch(requests)
        candidates = judge.get_forget_candidates(results)
        assert len(candidates) == 2, f"应有2条遗忘候选, 实际={len(candidates)}"
        print(f"   遗忘候选: {len(candidates)}条")
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC26-08: 即将达标预警
    print("\n[TC26-08] 识别即将达标条目 (≥80% τ)")
    try:
        judge = Promotion_Condition_Judge()
        requests = [
            PromotionRequest(mem_id="mem_near", current_layer="L1", target_layer="L2",
                           retention_seconds=50.0, importance_i=0.3),  # 50/60 = 83%
        ]
        near = judge.get_near_promotion_items(requests)
        assert len(near) == 1, f"应有1条即将达标, 实际={len(near)}"
        assert abs(near[0]["progress"] - 0.833) < 0.1, f"进度应为~0.83"
        print(f"   即将达标: {near[0]['mem_id']}, 进度={near[0]['progress']:.1%}")
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC26-09: 统计报告
    print("\n[TC26-09] 晋升统计报告")
    try:
        judge = Promotion_Condition_Judge()
        stats = judge.generate_stats()
        assert stats.total_judged == 0, "初始统计应为0"
        print(f"   总计: {stats.total_judged}, 通过: {stats.approved}")
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC26-10: 结果缓存
    print("\n[TC26-10] 5秒内重复请求返回缓存")
    try:
        judge = Promotion_Condition_Judge()
        request = PromotionRequest(
            mem_id="mem_cache",
            current_layer="L1",
            target_layer="L2",
            retention_seconds=65.0,
            importance_i=0.25
        )
        r1 = judge.judge_promotion(request)
        r2 = judge.judge_promotion(request)  # 应命中缓存
        
        assert r1.verdict == r2.verdict, "缓存结果应一致"
        assert r1.message == r2.message, "消息应一致"
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    print(f"\n测试结果: {passed} PASS, {failed} FAIL")