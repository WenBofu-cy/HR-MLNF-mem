#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
模块编号: 20
模块名称: Driver_C_Repeat&Count（复用计数统计+习惯强化）
所属分区: 三、记忆驱动 & I值计算引擎
核心职责: 统计每条记忆的复用次数，计算复用维度的重要度贡献值 C，实现“越用越强”的习惯固化驱动

依赖模块: 21（I₀ 基准参考），22（权重系数 γ），48（批处理调度）
被依赖模块: 23（C 值输入），13（复用计数查询），26（晋升判定参考）
"""

from typing import Dict, List, Optional, Any
from dataclasses import dataclass, field
from enum import Enum
import time
import math


# ==================== 数据结构 ====================

@dataclass
class RepeatEvent:
    """复用事件通知"""
    mem_id: str
    call_type: str = "retrieval"     # retrieval / execution / reference
    timestamp: float = field(default_factory=time.time)


@dataclass
class RepeatRecord:
    """复用计数记录"""
    mem_id: str
    count: int = 0                   # 当前复用计数 C
    first_call_time: float = field(default_factory=time.time)
    last_call_time: float = field(default_factory=time.time)
    call_type_history: List[str] = field(default_factory=list)  # 最近10次调用类型


@dataclass
class CCalculationResult:
    """C值贡献计算结果 (发送给23号)"""
    mem_id: str
    c_raw: int                       # 原始复用计数
    c_normalized: float              # 归一化后的值 [0, 1]
    c_final: float                   # 最终C值 (乘以γ后)
    gamma: float                     # 使用的γ系数


@dataclass
class RepeatStats:
    """复用统计报告"""
    mem_id: str
    count: int
    last_call_time: float
    call_type: str


@dataclass
class BatchRefreshResult:
    """批量刷新结果"""
    refreshed_count: int
    avg_c: float
    max_c: int
    timestamp: float = field(default_factory=time.time)


# ==================== 主类定义 ====================

class Driver_C_RepeatCount:
    """
    复用计数统计与习惯强化驱动
    
    负责:
    1. 维护全局复用计数表
    2. 接收复用事件通知并更新计数
    3. 计算C值对重要度的归一化贡献
    4. 支持批量刷新与衰减
    """
    
    # 自然衰减系数 k
    DECAY_COEFFICIENT = 0.1
    
    # 默认γ系数 (模块22未下发时使用)
    DEFAULT_GAMMA = 0.25
    
    # 去重窗口(秒)
    DEDUP_WINDOW = 1.0
    
    # 调用历史保留数
    MAX_HISTORY_LENGTH = 10
    
    def __init__(self, gamma: float = DEFAULT_GAMMA):
        """
        初始化复用计数驱动
        
        Args:
            gamma: γ权重系数
        """
        self.module_id = "20"
        self.module_name = "Driver_C_RepeatCount"
        
        self.gamma = gamma
        
        # 全局复用计数表: mem_id -> RepeatRecord
        self._count_table: Dict[str, RepeatRecord] = {}
        
        # 去重缓存: mem_id -> 上次事件时间
        self._dedup_cache: Dict[str, float] = {}
        
        # 统计
        self._total_events = 0
        self._total_unique_items = 0
        
        print(f"[{self.module_id}] 复用计数驱动初始化, γ={self.gamma}")
    
    # ========== γ系数管理 ==========
    
    def update_gamma(self, gamma: float) -> None:
        """
        更新权重系数γ (来源: 模块22)
        
        Args:
            gamma: 新γ值 [0, 1]
        """
        if 0.0 <= gamma <= 1.0:
            self.gamma = gamma
            print(f"[{self.module_id}] γ系数更新: {gamma}")
        else:
            print(f"[{self.module_id}] γ值超出范围: {gamma}, 保持原值")
    
    # ========== 复用事件处理 ==========
    
    def process_repeat_event(self, event: RepeatEvent) -> int:
        """
        处理复用事件通知 (来源: 各调用模块)
        
        处理逻辑:
        1. 检查去重
        2. 更新或初始化计数记录
        3. 更新调用历史
        
        Args:
            event: 复用事件
            
        Returns:
            更新后的复用计数 C
        """
        self._total_events += 1
        
        # 去重检查(1秒内同一MemID视为重复)
        if event.mem_id in self._dedup_cache:
            last_time = self._dedup_cache[event.mem_id]
            if event.timestamp - last_time < self.DEDUP_WINDOW:
                return self._count_table.get(event.mem_id, RepeatRecord(event.mem_id)).count
        
        # 更新时间戳去重缓存
        self._dedup_cache[event.mem_id] = event.timestamp
        
        # 获取或创建计数记录
        if event.mem_id not in self._count_table:
            record = RepeatRecord(
                mem_id=event.mem_id,
                count=0,
                first_call_time=event.timestamp,
                last_call_time=event.timestamp
            )
            self._count_table[event.mem_id] = record
            self._total_unique_items += 1
        else:
            record = self._count_table[event.mem_id]
        
        # 更新计数和时间
        record.count += 1
        record.last_call_time = event.timestamp
        
        # 更新调用类型历史(保留最近10次)
        record.call_type_history.append(event.call_type)
        if len(record.call_type_history) > self.MAX_HISTORY_LENGTH:
            record.call_type_history = record.call_type_history[-self.MAX_HISTORY_LENGTH:]
        
        return record.count
    
    def get_repeat_count(self, mem_id: str) -> int:
        """
        查询条目的当前复用计数 (来源: 模块23或模块13)
        
        Args:
            mem_id: 记忆条目ID
            
        Returns:
            复用计数 C, 不存在则返回0
        """
        record = self._count_table.get(mem_id)
        return record.count if record else 0
    
    # ========== C值计算 ==========
    
    def calculate_c_value(self, mem_id: str) -> CCalculationResult:
        """
        计算C值对重要度的贡献
        
        计算公式:
        - C_normalized = 1 - e^(-k × C)   其中 k = 0.1
        - C_final = C_normalized × γ
        - C_final钳位至 [0, 1]
        
        Args:
            mem_id: 记忆条目ID
            
        Returns:
            C值计算结果
        """
        record = self._count_table.get(mem_id)
        c_raw = record.count if record else 0
        
        # C_normalized = 1 - exp(-k * C)
        c_normalized = 1.0 - math.exp(-self.DECAY_COEFFICIENT * c_raw)
        
        # C_final = C_normalized * γ
        c_final = min(1.0, max(0.0, c_normalized * self.gamma))
        
        result = CCalculationResult(
            mem_id=mem_id,
            c_raw=c_raw,
            c_normalized=c_normalized,
            c_final=c_final,
            gamma=self.gamma
        )
        
        return result
    
    # ========== 批量刷新与衰减 ==========
    
    def batch_refresh(self, mem_ids: List[str]) -> BatchRefreshResult:
        """
        批量刷新计数 (来源: 模块48定时任务)
        
        对长时间未调用的条目执行计数衰减(可选, 此版本不主动衰减)
        
        Args:
            mem_ids: 需要刷新的条目ID列表
            
        Returns:
            刷新结果
        """
        counts = []
        for mem_id in mem_ids:
            c = self.get_repeat_count(mem_id)
            if c > 0:
                counts.append(c)
        
        avg_c = sum(counts) / len(counts) if counts else 0.0
        max_c = max(counts) if counts else 0
        
        print(f"[{self.module_id}] 批量刷新: {len(counts)}条, 平均C={avg_c:.1f}, 最大C={max_c}")
        
        return BatchRefreshResult(
            refreshed_count=len(counts),
            avg_c=avg_c,
            max_c=max_c
        )
    
    # ========== 晋升判定参考 ==========
    
    def get_c_for_promotion(self, mem_id: str) -> float:
        """
        为模块26晋升判定提供C值
        
        Args:
            mem_id: 记忆条目ID
            
        Returns:
            C值 [0, 1]
        """
        result = self.calculate_c_value(mem_id)
        return result.c_final
    
    # ========== 统计生成 ==========
    
    def generate_repeat_stats(self, mem_id: str) -> Optional[RepeatStats]:
        """
        生成单条目复用统计报告 (推送给55号模块)
        
        Args:
            mem_id: 记忆条目ID
            
        Returns:
            统计报告, 不存在则返回None
        """
        record = self._count_table.get(mem_id)
        if not record:
            return None
        
        return RepeatStats(
            mem_id=mem_id,
            count=record.count,
            last_call_time=record.last_call_time,
            call_type=record.call_type_history[-1] if record.call_type_history else ""
        )
    
    def get_statistics(self) -> Dict[str, Any]:
        """获取整体统计信息"""
        return {
            "total_events": self._total_events,
            "total_unique_items": self._total_unique_items,
            "current_table_size": len(self._count_table),
            "gamma": self.gamma
        }
    
    # ========== 降级恢复 ==========
    
    def rebuild_from_external(self, data: Dict[str, int]) -> int:
        """
        从外部数据源重建计数表 (例如从13号模块反向恢复)
        
        Args:
            data: mem_id -> count 的映射
            
        Returns:
            重建的记录数
        """
        self._count_table.clear()
        rebuilt = 0
        
        now = time.time()
        for mem_id, count in data.items():
            record = RepeatRecord(
                mem_id=mem_id,
                count=count,
                first_call_time=now,
                last_call_time=now
            )
            self._count_table[mem_id] = record
            rebuilt += 1
        
        print(f"[{self.module_id}] 计数表重建: {rebuilt}条")
        return rebuilt


# ==================== 单元测试 ====================

if __name__ == "__main__":
    print("=" * 60)
    print("模块 20 - Driver_C_RepeatCount 单元测试")
    print("=" * 60)
    
    passed = 0
    failed = 0
    
    # TC20-01: 首次复用事件
    print("\n[TC20-01] 新MemID首次复用, C=1")
    try:
        driver = Driver_C_RepeatCount()
        event = RepeatEvent(mem_id="mem_001", call_type="retrieval")
        c = driver.process_repeat_event(event)
        assert c == 1, f"C应为1, 实际={c}"
        assert driver.get_repeat_count("mem_001") == 1
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC20-02: 多次复用
    print("\n[TC20-02] 已有条目再复用, C递增")
    try:
        driver = Driver_C_RepeatCount()
        # 前5次
        for i in range(5):
            c = driver.process_repeat_event(RepeatEvent(mem_id="mem_002", call_type="retrieval"))
            assert c == i + 1
        assert driver.get_repeat_count("mem_002") == 5
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC20-03: C值计算
    print("\n[TC20-03] C=10, γ=0.25, 计算C_final")
    try:
        driver = Driver_C_RepeatCount(gamma=0.25)
        # 模拟10次复用
        for _ in range(10):
            driver.process_repeat_event(RepeatEvent(mem_id="mem_003", call_type="retrieval"))
        
        result = driver.calculate_c_value("mem_003")
        expected_normalized = 1.0 - math.exp(-0.1 * 10)  # ≈ 0.632
        expected_final = expected_normalized * 0.25       # ≈ 0.158
        assert abs(result.c_normalized - expected_normalized) < 0.01
        assert abs(result.c_final - expected_final) < 0.01
        print(f"   C_normalized={result.c_normalized:.3f}, C_final={result.c_final:.3f}")
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC20-04: C=50大值
    print("\n[TC20-04] C=50, γ=0.25, 趋近但不超过gamma")
    try:
        driver = Driver_C_RepeatCount(gamma=0.25)
        for _ in range(50):
            driver.process_repeat_event(RepeatEvent(mem_id="mem_004", call_type="retrieval"))
        
        result = driver.calculate_c_value("mem_004")
        assert result.c_final <= 0.25, f"C_final不应超过γ(0.25), 实际={result.c_final:.3f}"
        print(f"   C_normalized={result.c_normalized:.3f}, C_final={result.c_final:.3f}")
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC20-05: 去重检查
    print("\n[TC20-05] 1秒内重复事件仅计1次")
    try:
        driver = Driver_C_RepeatCount()
        # 同一时间戳的事件应该去重（通过process_repeat_event中的去重逻辑）
        event1 = RepeatEvent(mem_id="mem_005", call_type="retrieval", timestamp=100.0)
        event2 = RepeatEvent(mem_id="mem_005", call_type="retrieval", timestamp=100.5)  # 间隔0.5秒
        
        c1 = driver.process_repeat_event(event1)
        c2 = driver.process_repeat_event(event2)
        assert c1 == 1 and c2 == 1, f"0.5秒内应去重, c1={c1}, c2={c2}"
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC20-06: 晋升判定参考
    print("\n[TC20-06] get_c_for_promotion 接口")
    try:
        driver = Driver_C_RepeatCount(gamma=0.25)
        for _ in range(10):
            driver.process_repeat_event(RepeatEvent(mem_id="mem_006", call_type="retrieval"))
        
        c_val = driver.get_c_for_promotion("mem_006")
        assert 0.0 < c_val <= 0.25, f"C值应在(0, 0.25]区间, 实际={c_val:.3f}"
        print(f"   C_promo={c_val:.3f}")
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC20-07: 批量刷新
    print("\n[TC20-07] 批量刷新统计")
    try:
        driver = Driver_C_RepeatCount()
        for i in range(5):
            for _ in range(i + 1):
                driver.process_repeat_event(RepeatEvent(mem_id=f"mem_batch_{i}", call_type="retrieval"))
        
        result = driver.batch_refresh(["mem_batch_0", "mem_batch_1", "mem_batch_4"])
        assert result.refreshed_count == 3
        assert result.max_c == 5  # mem_batch_4有5次调用
        print(f"   刷新{result.refreshed_count}条, 最大C={result.max_c}")
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC20-08: 调用历史保留最近10次
    print("\n[TC20-08] 调用历史最多保留10条")
    try:
        driver = Driver_C_RepeatCount()
        for i in range(15):
            driver.process_repeat_event(RepeatEvent(
                mem_id="mem_hist",
                call_type=f"type_{i % 3}"
            ))
        
        record = driver._count_table["mem_hist"]
        assert len(record.call_type_history) == 10, f"应保留10条, 实际={len(record.call_type_history)}"
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC20-09: 重建计数表
    print("\n[TC20-09] 从外部数据重建计数表")
    try:
        driver = Driver_C_RepeatCount()
        external_data = {"mem_x": 5, "mem_y": 10}
        count = driver.rebuild_from_external(external_data)
        assert count == 2
        assert driver.get_repeat_count("mem_x") == 5
        assert driver.get_repeat_count("mem_y") == 10
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC20-10: 统计信息
    print("\n[TC20-10] 统计信息检查")
    try:
        driver = Driver_C_RepeatCount()
        stats = driver.get_statistics()
        assert "total_events" in stats
        assert "gamma" in stats
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    print(f"\n测试结果: {passed} PASS, {failed} FAIL")