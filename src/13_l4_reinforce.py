#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
模块编号: 13
模块名称: L4_ReinforceUnit（复用权重强化单元）
所属分区: 二、五层记忆分层存储集群 · L4 长期层
核心职责: 根据复用次数持续强化 L4 条目权重，实现"越用越强"的类人习惯固化机制

依赖模块: 12（强化数据源），20（复用计数数据）
被依赖模块: 12（强化结果回执），23（重要度更新触发）
"""

from typing import Dict, List, Optional, Any
from dataclasses import dataclass, field
from enum import Enum
import time
import math


# ==================== 数据结构 ====================

@dataclass
class ReinforceInput:
    """强化数据源 (来自模块12)"""
    mem_id: str
    current_weight: float
    access_count: int = 0


@dataclass
class ReinforceResult:
    """强化结果回执 (返回给12)"""
    mem_id: str
    old_weight: float
    new_weight: float
    weight_change: float       # 权重变化幅度
    success: bool
    skip_reason: str = ""      # 跳过的原因(如有)


@dataclass
class ReinforceConfig:
    """强化参数配置"""
    gamma: float = 0.1          # 强化系数
    max_weight: float = 0.95    # 最大权重上限
    min_change_threshold: float = 0.001  # 最小变化阈值(低于此值跳过)


@dataclass
class ImportanceUpdateTrigger:
    """重要度更新触发 (发送给23号)"""
    mem_id: str
    old_i: float
    new_i: float
    trigger_time: float = field(default_factory=time.time)


@dataclass
class ReinforceReport:
    """强化操作统计报告"""
    total_input: int
    reinforced: int
    skipped: int
    skipped_min_change: int
    timestamp: float = field(default_factory=time.time)


# ==================== 主类定义 ====================

class L4_ReinforceUnit:
    """
    L4 复用权重强化单元
    
    负责:
    1. 接收来自12号模块的强化数据源
    2. 基于复用计数计算新权重
    3. 应用权重上限约束
    4. 回传强化结果给12号, 触发23号重算重要度
    """
    
    def __init__(self, gamma: float = 0.1, max_weight: float = 0.95):
        self.module_id = "13"
        self.module_name = "L4_ReinforceUnit"
        
        self.config = ReinforceConfig(
            gamma=gamma,
            max_weight=max_weight
        )
        
        # 5秒内去重缓存
        self._recent_reinforce: Dict[str, float] = {}
        self._dedup_window = 5.0  # 秒
        
        # 统计
        self._total_reinforced = 0
        self._total_skipped = 0
        self._total_skipped_min_change = 0
        
        print(f"[{self.module_id}] 复用权重强化单元初始化完成, "
              f"γ={gamma}, 最大权重={max_weight}")
    
    # ========== 配置 ==========
    def update_config(self, gamma: float = None, max_weight: float = None):
        if gamma is not None:
            self.config.gamma = max(0.0, min(1.0, gamma))
        if max_weight is not None:
            self.config.max_weight = max(0.0, min(1.0, max_weight))
        print(f"[{self.module_id}] 配置更新: γ={self.config.gamma}, 上限={self.config.max_weight}")
    
    # ========== 核心强化 ==========
    def process_reinforce(self, inputs: List[Dict[str, Any]]) -> List[ReinforceResult]:
        """
        处理一批强化请求
        
        强化公式: 新权重 = 当前权重 + γ × log(1 + C)
        约束: 新权重 ∈ [0, max_weight]
        跳过: 变化幅度 < min_change_threshold
        
        Args:
            inputs: 来自12号的强化数据源列表
            
        Returns:
            强化结果回执列表
        """
        results = []
        now = time.time()
        
        for inp in inputs:
            mem_id = inp["mem_id"]
            current_weight = inp.get("current_weight", 0.5)
            access_count = inp.get("access_count", 0)
            
            # 去重检测
            if mem_id in self._recent_reinforce:
                last_time = self._recent_reinforce[mem_id]
                if now - last_time < self._dedup_window:
                    results.append(ReinforceResult(
                        mem_id=mem_id, old_weight=current_weight,
                        new_weight=current_weight, weight_change=0.0,
                        success=False, skip_reason="dedup"
                    ))
                    self._total_skipped += 1
                    continue
            
            # 计算新权重
            if access_count >= 0:
                new_weight = current_weight + self.config.gamma * math.log(1 + access_count)
            else:
                new_weight = current_weight + self.config.gamma * math.log(2)  # 首次
            
            # 钳位
            new_weight = max(0.0, min(new_weight, self.config.max_weight))
            
            # 变化幅度
            change = abs(new_weight - current_weight)
            
            if change < self.config.min_change_threshold:
                results.append(ReinforceResult(
                    mem_id=mem_id, old_weight=current_weight,
                    new_weight=current_weight, weight_change=0.0,
                    success=False, skip_reason="min_change"
                ))
                self._total_skipped += 1
                self._total_skipped_min_change += 1
                continue
            
            # 记录去重时间
            self._recent_reinforce[mem_id] = now
            
            results.append(ReinforceResult(
                mem_id=mem_id, old_weight=current_weight,
                new_weight=new_weight, weight_change=change,
                success=True
            ))
            self._total_reinforced += 1
        
        reinforced = sum(1 for r in results if r.success)
        print(f"[{self.module_id}] 批量强化: {reinforced}/{len(inputs)} 成功")
        
        return results
    
    # ========== 触发23号 ==========
    def generate_importance_triggers(
        self, results: List[ReinforceResult]
    ) -> List[ImportanceUpdateTrigger]:
        """
        生成重要度更新触发信号 → 23号模块
        
        Args:
            results: 强化结果列表
            
        Returns:
            需要触发重要度重算的条目列表
        """
        triggers = []
        for r in results:
            if r.success:
                triggers.append(ImportanceUpdateTrigger(
                    mem_id=r.mem_id,
                    old_i=r.old_weight,
                    new_i=r.new_weight
                ))
        return triggers
    
    # ========== 状态查询 ==========
    def get_statistics(self) -> Dict[str, Any]:
        return {
            "total_reinforced": self._total_reinforced,
            "total_skipped": self._total_skipped,
            "skipped_min_change": self._total_skipped_min_change,
            "gamma": self.config.gamma,
            "max_weight": self.config.max_weight
        }


# ==================== 单元测试 ====================
if __name__ == "__main__":
    print("=" * 60)
    print("模块 13 - L4_ReinforceUnit 单元测试")
    print("=" * 60)
    
    passed = 0
    failed = 0
    
    # TC13-01: 正常强化
    print("\n[TC13-01] 当前权重=0.5, C=10, γ=0.1")
    try:
        unit = L4_ReinforceUnit(gamma=0.1, max_weight=0.95)
        results = unit.process_reinforce([
            {"mem_id": "mem_a", "current_weight": 0.5, "access_count": 10}
        ])
        assert results[0].success, "应成功"
        expected = 0.5 + 0.1 * math.log(11)  # ≈0.74
        assert abs(results[0].new_weight - expected) < 0.01, f"权重应为~{expected:.2f}"
        print(f"   新权重={results[0].new_weight:.3f}")
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC13-02: 达到上限
    print("\n[TC13-02] 当前权重=0.9, C=5, 上限=0.95")
    try:
        unit = L4_ReinforceUnit(gamma=0.1, max_weight=0.95)
        results = unit.process_reinforce([
            {"mem_id": "mem_b", "current_weight": 0.9, "access_count": 5}
        ])
        assert results[0].new_weight <= 0.95, f"不应超过0.95, 实际={results[0].new_weight:.3f}"
        print(f"   新权重={results[0].new_weight:.3f}")
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC13-03: 变化太小跳过
    print("\n[TC13-03] 变化幅度<0.001, 跳过强化")
    try:
        unit = L4_ReinforceUnit(gamma=0.00001)  # 极小γ
        results = unit.process_reinforce([
            {"mem_id": "mem_c", "current_weight": 0.5, "access_count": 1}
        ])
        assert not results[0].success, "应跳过"
        assert results[0].skip_reason == "min_change"
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC13-04: 去重
    print("\n[TC13-04] 5秒内同MemID去重")
    try:
        unit = L4_ReinforceUnit()
        unit.process_reinforce([{"mem_id": "mem_d", "current_weight": 0.5, "access_count": 1}])
        results = unit.process_reinforce([{"mem_id": "mem_d", "current_weight": 0.5, "access_count": 1}])
        assert not results[0].success and results[0].skip_reason == "dedup", "应去重"
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    print(f"\n测试结果: {passed} PASS, {failed} FAIL")