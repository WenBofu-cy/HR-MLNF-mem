#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
模块编号: 29
模块名称: Min_Count_Check（最低复用次数校验单元）
所属分区: 五、核心运行规则执行单元
核心职责: 检查条目的复用计数是否低于最小留存要求，为遗忘判定提供复用维度的保护机制

依赖模块: 20（复用计数查询），01（最小复用阈值配置）
被依赖模块: 28（复用计数校验结果），55（校验日志归档）
"""

from typing import Dict, List, Optional, Any
from dataclasses import dataclass, field
from enum import Enum
import time


# ==================== 数据结构 ====================

@dataclass
class MinCountCheckRequest:
    """最低复用次数校验请求 (来自模块28)"""
    mem_id: str
    current_layer: str
    repeat_count: int = 0
    lock_level: int = 0
    is_locked: bool = False
    create_time: float = 0.0           # 条目创建时间, 用于新条目保护期判定
    timestamp: float = field(default_factory=time.time)


@dataclass
class MinCountThresholds:
    """各层级最低复用次数阈值配置 (来自模块01)"""
    thresholds: Dict[str, int] = field(default_factory=lambda: {
        "L1": 0,       # 临时层, 不设最低复用要求
        "L2": 1,       # 近期层, 至少使用1次
        "L3": 3,       # 中期层, 需有一定使用频率
        "L4": 5,       # 长期层, 需较高使用频率
    })
    # L5不参与遗忘判定


@dataclass
class MinCountCheckResult:
    """最低复用次数校验结果 (返回给28号)"""
    mem_id: str
    passed: bool                        # 是否通过校验 (C >= c_min)
    current_count: int                  # 当前复用计数C
    threshold: int                      # 最低阈值c_min
    current_layer: str
    force_keep: bool = False            # 是否强制保留
    force_keep_reason: str = ""         # 强制保留原因
    is_new_item_protected: bool = False # 是否处于新条目保护期
    message: str = ""
    timestamp: float = field(default_factory=time.time)


# ==================== 主类定义 ====================

class Min_Count_Check:
    """
    最低复用次数校验单元
    
    负责:
    1. 接收28号模块的复用计数校验请求
    2. 查询对应层级的最低复用阈值c_min
    3. 比较当前复用计数C与阈值c_min
    4. 输出校验结果(达标/未达标/强制保留)
    5. 处理特殊保护逻辑(锁定条目/新条目保护期/L5条目)
    """
    
    # 新条目保护期 (秒)
    NEW_ITEM_PROTECTION_PERIOD = 3600  # 1小时
    
    # 校验结果缓存TTL (秒)
    RESULT_CACHE_TTL = 5.0
    
    def __init__(self):
        self.module_id = "29"
        self.module_name = "Min_Count_Check"
        
        # 最低复用阈值配置
        self.thresholds = MinCountThresholds()
        
        # 校验结果缓存: mem_id -> (result, timestamp)
        self._result_cache: Dict[str, Tuple[MinCountCheckResult, float]] = {}
        
        # 统计
        self._total_checks = 0
        self._passed_count = 0
        self._failed_count = 0
        self._force_keep_count = 0
        
        print(f"[{self.module_id}] 最低复用次数校验单元初始化完成")
    
    # ========== 阈值管理 ==========
    
    def update_thresholds(self, new_thresholds: Dict[str, int]) -> None:
        """
        更新最低复用次数阈值配置 (来源: 模块01)
        
        Args:
            new_thresholds: 层级 -> c_min 的映射
        """
        for layer, c_min in new_thresholds.items():
            if layer == "L5":
                continue  # L5不参与遗忘
            if c_min >= 0:
                self.thresholds.thresholds[layer] = c_min
            else:
                print(f"[{self.module_id}] c_min值异常({c_min}), 跳过 {layer}")
        
        print(f"[{self.module_id}] 最低复用阈值更新: {len(new_thresholds)}项")
    
    def get_c_min(self, layer: str) -> int:
        """
        获取指定层级的最低复用次数阈值
        
        Args:
            layer: 层级 (L1-L4)
            
        Returns:
            最低复用次数阈值, L5返回-1表示不参与
        """
        return self.thresholds.thresholds.get(layer, 1)
    
    # ========== 核心校验逻辑 ==========
    
    def check_min_count(self, request: MinCountCheckRequest) -> MinCountCheckResult:
        """
        执行最低复用次数校验
        
        处理逻辑:
        1. L5层级 → 直接返回强制保留
        2. 锁定条目 → 无论C值, 直接强制保留
        3. 新条目保护期 → 暂按达标处理
        4. 比较C值与c_min
        
        Args:
            request: 校验请求
            
        Returns:
            校验结果
        """
        self._total_checks += 1
        
        # 检查缓存
        cache_key = request.mem_id
        if cache_key in self._result_cache:
            cached_result, cached_time = self._result_cache[cache_key]
            if time.time() - cached_time < self.RESULT_CACHE_TTL:
                return cached_result
        
        # L5层级直接保护
        if request.current_layer == "L5":
            self._force_keep_count += 1
            result = MinCountCheckResult(
                mem_id=request.mem_id,
                passed=True,
                current_count=request.repeat_count,
                threshold=0,
                current_layer="L5",
                force_keep=True,
                force_keep_reason="核心层保护",
                message="L5核心层条目, 强制保留"
            )
            self._cache_result(cache_key, result)
            return result
        
        # 安全锁定条目直接保护
        if request.is_locked and request.lock_level > 0:
            self._force_keep_count += 1
            result = MinCountCheckResult(
                mem_id=request.mem_id,
                passed=True,
                current_count=request.repeat_count,
                threshold=0,
                current_layer=request.current_layer,
                force_keep=True,
                force_keep_reason=f"锁定保护(级别{request.lock_level})",
                message=f"锁定条目(级别{request.lock_level}), 强制保留"
            )
            self._cache_result(cache_key, result)
            return result
        
        # 新条目保护期
        is_new_protected = False
        if request.repeat_count == 0 and request.create_time > 0:
            age = time.time() - request.create_time
            if age < self.NEW_ITEM_PROTECTION_PERIOD:
                is_new_protected = True
                self._passed_count += 1
                result = MinCountCheckResult(
                    mem_id=request.mem_id,
                    passed=True,
                    current_count=request.repeat_count,
                    threshold=0,
                    current_layer=request.current_layer,
                    is_new_item_protected=True,
                    message=f"新条目保护期(创建{age:.0f}秒前), 暂按达标处理"
                )
                self._cache_result(cache_key, result)
                return result
        
        # 正常校验
        c_min = self.get_c_min(request.current_layer)
        passed = request.repeat_count >= c_min
        
        if passed:
            self._passed_count += 1
            force_keep = True  # C >= c_min时触发强制保留标记
            message = f"复用计数达标(C={request.repeat_count} ≥ c_min={c_min}), 建议强制保留"
        else:
            self._failed_count += 1
            force_keep = False
            message = f"复用计数未达标(C={request.repeat_count} < c_min={c_min})"
        
        result = MinCountCheckResult(
            mem_id=request.mem_id,
            passed=passed,
            current_count=request.repeat_count,
            threshold=c_min,
            current_layer=request.current_layer,
            force_keep=force_keep,
            is_new_item_protected=is_new_protected,
            message=message
        )
        
        self._cache_result(cache_key, result)
        
        print(f"[{self.module_id}] 复用计数校验: {request.mem_id} | "
              f"层={request.current_layer} C={request.repeat_count} "
              f"c_min={c_min} | {'通过' if passed else '未通过'}")
        
        return result
    
    # ========== 批量校验 ==========
    
    def check_batch(
        self, requests: List[MinCountCheckRequest]
    ) -> Dict[str, List[MinCountCheckResult]]:
        """
        批量执行最低复用次数校验
        
        Args:
            requests: 校验请求列表
            
        Returns:
            {"passed": [...], "failed": [...], "force_keep": [...]}
        """
        results = {
            "passed": [],
            "failed": [],
            "force_keep": []
        }
        
        for request in requests:
            result = self.check_min_count(request)
            
            if result.force_keep:
                results["force_keep"].append(result)
            elif result.passed:
                results["passed"].append(result)
            else:
                results["failed"].append(result)
        
        print(f"[{self.module_id}] 批量校验: {len(requests)}条 → "
              f"通过{len(results['passed'])}, "
              f"未通过{len(results['failed'])}, "
              f"强制保留{len(results['force_keep'])}")
        
        return results
    
    # ========== 缓存管理 ==========
    
    def _cache_result(self, key: str, result: MinCountCheckResult) -> None:
        """缓存校验结果"""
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
    
    # ========== 状态查询 ==========
    
    def get_statistics(self) -> Dict[str, Any]:
        """获取统计信息"""
        return {
            "total_checks": self._total_checks,
            "passed_count": self._passed_count,
            "failed_count": self._failed_count,
            "force_keep_count": self._force_keep_count,
            "current_thresholds": dict(self.thresholds.thresholds),
            "cache_size": len(self._result_cache)
        }


# ==================== 单元测试 ====================

if __name__ == "__main__":
    print("=" * 60)
    print("模块 29 - Min_Count_Check 单元测试")
    print("=" * 60)
    
    passed = 0
    failed = 0
    
    # TC29-01: 复用次数达标
    print("\n[TC29-01] L3条目 C=5, c_min=3 → 达标")
    try:
        unit = Min_Count_Check()
        request = MinCountCheckRequest(
            mem_id="mem_001",
            current_layer="L3",
            repeat_count=5
        )
        result = unit.check_min_count(request)
        assert result.passed, "应达标"
        assert result.force_keep, "应触发强制保留标记"
        assert result.threshold == 3, "L3的c_min应为3"
        print(f"   结果: {result.message}")
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC29-02: 复用次数未达标
    print("\n[TC29-02] L3条目 C=1, c_min=3 → 未达标")
    try:
        unit = Min_Count_Check()
        request = MinCountCheckRequest(
            mem_id="mem_002",
            current_layer="L3",
            repeat_count=1
        )
        result = unit.check_min_count(request)
        assert not result.passed, "应未达标"
        assert not result.force_keep, "不应触发强制保留"
        assert result.threshold == 3
        print(f"   结果: {result.message}")
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC29-03: L5核心层保护
    print("\n[TC29-03] L5条目, 直接强制保留")
    try:
        unit = Min_Count_Check()
        request = MinCountCheckRequest(
            mem_id="mem_l5",
            current_layer="L5",
            repeat_count=0
        )
        result = unit.check_min_count(request)
        assert result.force_keep, "L5应强制保留"
        assert "核心层保护" in result.force_keep_reason
        assert unit._force_keep_count == 1
        print(f"   结果: {result.message}")
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC29-04: 锁定条目保护
    print("\n[TC29-04] 锁定条目, C=0, 强制保留")
    try:
        unit = Min_Count_Check()
        request = MinCountCheckRequest(
            mem_id="mem_locked",
            current_layer="L3",
            repeat_count=0,
            is_locked=True,
            lock_level=2
        )
        result = unit.check_min_count(request)
        assert result.force_keep, "锁定条目应强制保留"
        assert "锁定保护" in result.force_keep_reason
        assert unit._force_keep_count == 1
        print(f"   结果: {result.message}")
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC29-05: 新条目保护期
    print("\n[TC29-05] C=0且创建时间<1小时, 新条目保护期")
    try:
        unit = Min_Count_Check()
        request = MinCountCheckRequest(
            mem_id="mem_new",
            current_layer="L2",
            repeat_count=0,
            create_time=time.time() - 100  # 100秒前创建
        )
        result = unit.check_min_count(request)
        assert result.passed, "保护期内应达标"
        assert result.is_new_item_protected, "应标记为新条目保护"
        print(f"   结果: {result.message}")
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC29-06: L4达标强制保留
    print("\n[TC29-06] L4条目 C=5, c_min=5 → 达标+强制保留")
    try:
        unit = Min_Count_Check()
        request = MinCountCheckRequest(
            mem_id="mem_l4",
            current_layer="L4",
            repeat_count=5
        )
        result = unit.check_min_count(request)
        assert result.passed, "应达标"
        assert result.force_keep, "应强制保留"
        assert result.threshold == 5, "L4的c_min应为5"
        print(f"   结果: {result.message}")
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC29-07: L1层无最低要求
    print("\n[TC29-07] L1条目 c_min=0, C=0 → 达标")
    try:
        unit = Min_Count_Check()
        request = MinCountCheckRequest(
            mem_id="mem_l1",
            current_layer="L1",
            repeat_count=0
        )
        result = unit.check_min_count(request)
        assert result.passed, "C=0 ≥ c_min=0, 应达标"
        assert result.threshold == 0, "L1的c_min应为0"
        print(f"   结果: {result.message}")
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC29-08: 批量校验
    print("\n[TC29-08] 批量校验多个条目")
    try:
        unit = Min_Count_Check()
        requests = [
            MinCountCheckRequest(mem_id="mem_a", current_layer="L2", repeat_count=2),
            MinCountCheckRequest(mem_id="mem_b", current_layer="L3", repeat_count=0),
            MinCountCheckRequest(mem_id="mem_c", current_layer="L5", repeat_count=0),
        ]
        results = unit.check_batch(requests)
        assert len(results["passed"]) >= 1, "应有通过的条目"
        assert len(results["force_keep"]) >= 1, "应有强制保留条目"
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC29-09: 统计信息
    print("\n[TC29-09] 统计信息检查")
    try:
        unit = Min_Count_Check()
        stats = unit.get_statistics()
        assert "total_checks" in stats
        assert "current_thresholds" in stats
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    print(f"\n测试结果: {passed} PASS, {failed} FAIL")