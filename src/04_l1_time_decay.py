#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
模块编号: 04
模块名称: L1_TimeDecayUnit（短期时序衰减单元）
所属分区: 二、五层记忆分层存储集群 · L1 临时层
核心职责: 监控 L1 层条目的留存时长，触发衰减标记，驱动超时条目向后续处理流转

依赖模块: 03（时序衰减数据源）
被依赖模块: 05（衰减标记输入），28（遗忘判定前置）
"""

from typing import Dict, List, Optional, Any
from dataclasses import dataclass, field
from enum import Enum
import time


# ==================== 枚举定义 ====================

class DecayLevel(Enum):
    """衰减等级"""
    NORMAL = "normal"       # 留存 < 80% 阈值
    WARNING = "warning"     # 留存 >= 80% 阈值
    CRITICAL = "critical"   # 留存 >= 100% 阈值


class DataStaleness(Enum):
    """数据新鲜度"""
    FRESH = "fresh"
    STALE = "stale"


# ==================== 数据结构 ====================

@dataclass
class TimeDecayData:
    """时序衰减原始数据 (来自模块03)"""
    mem_id: str
    create_time: float


@dataclass
class DecayMark:
    """时序衰减标记"""
    mem_id: str
    retention_seconds: float
    decay_level: DecayLevel
    timestamp: float = field(default_factory=time.time)


@dataclass
class TimeThresholdConfig:
    """时间阈值配置 (来自模块01)"""
    l1_time_threshold: float = 60.0       # 秒
    warning_ratio: float = 0.8            # 80% 阈值即预警


# ==================== 主类定义 ====================

class L1_TimeDecayUnit:
    """
    L1 短期时序衰减单元
    
    负责:
    1. 接收L1条目的创建时间戳
    2. 计算留存时长并与阈值比较
    3. 生成衰减标记推送至05号模块
    4. 检测即将超时条目并预警至28号模块
    """
    
    # 默认阈值 (模块01未下发时使用)
    DEFAULT_TAU1 = 60.0     # 秒
    
    def __init__(self):
        """初始化时序衰减单元"""
        self.module_id = "04"
        self.module_name = "L1_TimeDecayUnit"
        
        # 阈值配置
        self.tau1: float = self.DEFAULT_TAU1
        self.warning_ratio: float = 0.8
        
        # 上一周期缓存 (用于03号超时时的降级处理)
        self._last_time_decay_data: List[TimeDecayData] = []
        self._data_staleness: DataStaleness = DataStaleness.FRESH
        
        # 统计信息
        self._cycle_count = 0
        self._total_timeouts = 0
        
        # 系统时间跳变检测
        self._last_system_time: float = time.time()
        
        print(f"[{self.module_id}] L1时序衰减单元初始化完成, τ₁={self.tau1}秒")
    
    # ========== 配置管理 ==========
    
    def update_threshold(self, tau1: float) -> None:
        """
        更新L1层时间阈值 (来源: 模块01)
        
        Args:
            tau1: 新阈值(秒)
        """
        if tau1 <= 0:
            print(f"[{self.module_id}] 警告: τ₁值异常({tau1}), 使用默认值 {self.DEFAULT_TAU1}")
            self.tau1 = self.DEFAULT_TAU1
            return
        
        self.tau1 = tau1
        print(f"[{self.module_id}] 时间阈值更新: τ₁={self.tau1}秒")
    
    # ========== 数据接收 ==========
    
    def receive_time_data(self, data_list: List[Dict[str, Any]]) -> None:
        """
        接收模块03推送的时序衰减数据 (每1秒)
        
        Args:
            data_list: 条目ID和创建时间戳列表
        """
        if not data_list:
            self._data_staleness = DataStaleness.STALE
            print(f"[{self.module_id}] 接收到空数据, 标记为 STALE")
            return
        
        self._last_time_decay_data = [
            TimeDecayData(
                mem_id=item["mem_id"],
                create_time=item["create_time"]
            )
            for item in data_list
        ]
        self._data_staleness = DataStaleness.FRESH
        self._cycle_count += 1
    
    # ========== 核心判定 ==========
    
    def process_decay(self) -> Dict[str, List[Any]]:
        """
        执行时序衰减判定 (每周期)
        
        判定逻辑:
        - 留存时长 >= τ₁ → 超时, 推送至05号
        - 留存时长 >= τ₁ × 0.8 但 < τ₁ → 预警, 推送至28号
        - 留存时长 < τ₁ × 0.8 → 正常, 仅生成衰减标记
        
        Returns:
            {
                "timeout_items": 超时条目MemID列表 (→ 05号),
                "warning_items": 预警条目MemID列表 (→ 28号),
                "decay_marks": 衰减标记列表 (→ 05号)
            }
        """
        # 检测系统时间跳变
        current_time = time.time()
        time_delta = current_time - self._last_system_time
        if time_delta < 0:
            print(f"[{self.module_id}] 检测到时间回退, 暂停判定")
            return {"timeout_items": [], "warning_items": [], "decay_marks": []}
        self._last_system_time = current_time
        
        # 使用缓存数据 (处理03号超时情况)
        data_source = self._last_time_decay_data
        
        timeout_items: List[str] = []
        warning_items: List[str] = []
        decay_marks: List[DecayMark] = []
        
        for data in data_source:
            # 时间戳校验
            if data.create_time > current_time:
                print(f"[{self.module_id}] 时间戳异常(未来时间): {data.mem_id}, 跳过")
                continue
            
            retention = current_time - data.create_time
            warning_threshold = self.tau1 * self.warning_ratio
            
            # 判定衰减等级
            if retention >= self.tau1:
                level = DecayLevel.CRITICAL
                timeout_items.append(data.mem_id)
                self._total_timeouts += 1
            elif retention >= warning_threshold:
                level = DecayLevel.WARNING
                warning_items.append(data.mem_id)
            else:
                level = DecayLevel.NORMAL
            
            decay_marks.append(DecayMark(
                mem_id=data.mem_id,
                retention_seconds=retention,
                decay_level=level
            ))
        
        if timeout_items:
            print(f"[{self.module_id}] 检测到 {len(timeout_items)} 个超时条目")
        if warning_items:
            print(f"[{self.module_id}] 检测到 {len(warning_items)} 个预警条目")
        
        return {
            "timeout_items": timeout_items,
            "warning_items": warning_items,
            "decay_marks": decay_marks
        }
    
    # ========== 状态查询 ==========
    
    def get_data_staleness(self) -> DataStaleness:
        """获取数据新鲜度"""
        return self._data_staleness
    
    def get_statistics(self) -> Dict[str, Any]:
        """获取统计信息"""
        return {
            "cycle_count": self._cycle_count,
            "total_timeouts": self._total_timeouts,
            "current_threshold": self.tau1,
            "data_staleness": self._data_staleness.value
        }


# ==================== 单元测试 ====================

if __name__ == "__main__":
    print("=" * 60)
    print("模块 04 - L1_TimeDecayUnit 单元测试")
    print("=" * 60)
    
    passed = 0
    failed = 0
    
    # --- TC04-01: 超过阈值 ---
    print("\n[TC04-01] 条目留存时长 = 65秒, τ₁ = 60秒")
    try:
        unit = L1_TimeDecayUnit()
        unit.update_threshold(60.0)
        
        old_time = time.time() - 65
        unit.receive_time_data([
            {"mem_id": "mem_001", "create_time": old_time}
        ])
        
        result = unit.process_decay()
        assert "mem_001" in result["timeout_items"], "应标记为超时"
        assert len(result["warning_items"]) == 0, "不应有预警条目"
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # --- TC04-02: 接近阈值(预警) ---
    print("\n[TC04-02] 条目留存时长 = 50秒, τ₁ = 60秒")
    try:
        unit = L1_TimeDecayUnit()
        unit.update_threshold(60.0)
        
        old_time = time.time() - 50
        unit.receive_time_data([
            {"mem_id": "mem_002", "create_time": old_time}
        ])
        
        result = unit.process_decay()
        assert "mem_002" in result["warning_items"], "应标记为预警"
        assert len(result["timeout_items"]) == 0, "不应有超时条目"
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # --- TC04-03: 正常留存 ---
    print("\n[TC04-03] 条目留存时长 = 30秒, τ₁ = 60秒")
    try:
        unit = L1_TimeDecayUnit()
        unit.update_threshold(60.0)
        
        old_time = time.time() - 30
        unit.receive_time_data([
            {"mem_id": "mem_003", "create_time": old_time}
        ])
        
        result = unit.process_decay()
        assert "mem_003" not in result["timeout_items"], "不应超时"
        assert "mem_003" not in result["warning_items"], "不应预警"
        assert len(result["decay_marks"]) == 1, "应生成衰减标记"
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # --- TC04-04: 空数据 ---
    print("\n[TC04-04] 03号推送空数据")
    try:
        unit = L1_TimeDecayUnit()
        unit.receive_time_data([])
        
        result = unit.process_decay()
        assert len(result["timeout_items"]) == 0, "超时列表应为空"
        assert len(result["warning_items"]) == 0, "预警列表应为空"
        assert unit.get_data_staleness() == DataStaleness.STALE, "数据应标记为STALE"
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # --- TC04-05: 时间戳异常 ---
    print("\n[TC04-05] 条目创建时间为未来时间戳")
    try:
        unit = L1_TimeDecayUnit()
        future_time = time.time() + 1000
        unit.receive_time_data([
            {"mem_id": "mem_future", "create_time": future_time}
        ])
        
        result = unit.process_decay()
        assert "mem_future" not in result["timeout_items"], "未来时间应跳过"
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # --- TC04-06: τ₁未配置 ---
    print("\n[TC04-06] τ₁参数未配置")
    try:
        unit = L1_TimeDecayUnit()
        assert unit.tau1 == unit.DEFAULT_TAU1, "应使用默认值"
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # --- 测试结果汇总 ---
    print("\n" + "=" * 60)
    print(f"测试结果: {passed} PASS, {failed} FAIL")
    print("=" * 60)