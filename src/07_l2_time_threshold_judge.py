#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
模块编号: 07
模块名称: L2_TimeThresholdJudge（层级时间阈值判定单元）
所属分区: 二、五层记忆分层存储集群 · L2 近期层
核心职责: 判断 L2 层条目是否满足晋升至 L3 的时间条件，输出时间达标判定结果

依赖模块: 06（时间阈值判定数据）
被依赖模块: 26（晋升条件判定），08（热度统计参考）
"""

from typing import Dict, List, Optional, Any
from dataclasses import dataclass, field
from enum import Enum
import time


# ==================== 枚举定义 ====================

class TimeJudgeResult(Enum):
    """时间判定结果"""
    QUALIFIED = "qualified"         # 时间达标
    NEAR_QUALIFIED = "near_qualified"  # 即将达标 (>= 80% 阈值)
    NOT_QUALIFIED = "not_qualified"    # 未达标


class DataStaleness(Enum):
    """数据新鲜度"""
    FRESH = "fresh"
    STALE = "stale"


# ==================== 数据结构 ====================

@dataclass
class L2TimeInput:
    """L2时间阈值判定原始数据 (来自模块06)"""
    mem_id: str
    create_time: float


@dataclass
class TimeJudgeOutput:
    """时间判定输出"""
    mem_id: str
    retention_seconds: float
    result: TimeJudgeResult
    remaining_seconds: float = 0.0      # 距离达标还差的秒数


@dataclass
class TimeJudgeReport:
    """时间判定统计报告 (推送给模块55)"""
    total_items: int
    qualified_count: int
    near_qualified_count: int
    not_qualified_count: int
    data_staleness: str
    timestamp: float = field(default_factory=time.time)


# ==================== 主类定义 ====================

class L2_TimeThresholdJudge:
    """
    L2 层级时间阈值判定单元
    
    负责:
    1. 接收L2条目的创建时间戳
    2. 计算留存时长并与τ₂比较
    3. 输出时间达标/即将达标/未达标三类结果
    4. 生成时间判定统计报告
    """
    
    # 默认阈值 (模块01未下发时使用)
    DEFAULT_TAU2 = 3600.0   # 秒 (1小时)
    WARNING_RATIO = 0.8       # 80% 阈值即为即将达标
    
    def __init__(self):
        """初始化时间阈值判定单元"""
        self.module_id = "07"
        self.module_name = "L2_TimeThresholdJudge"
        
        # 阈值配置
        self.tau2: float = self.DEFAULT_TAU2
        
        # 数据缓存 (用于06号超时时的降级处理)
        self._last_input_data: List[L2TimeInput] = []
        self._data_staleness: DataStaleness = DataStaleness.FRESH
        
        # 判定结果缓存 (用于查询)
        self._last_results: Dict[str, List[TimeJudgeOutput]] = {
            "qualified": [],
            "near_qualified": [],
            "not_qualified": []
        }
        
        # 统计信息
        self._total_cycles = 0
        self._total_judged = 0
        
        # 系统时间跳变检测
        self._last_system_time: float = time.time()
        
        print(f"[{self.module_id}] L2时间阈值判定单元初始化完成, τ₂={self.tau2}秒")
    
    # ========== 配置管理 ==========
    
    def update_threshold(self, tau2: float) -> None:
        """
        更新L2层时间阈值 (来源: 模块01)
        
        Args:
            tau2: 新阈值(秒), 为0或负值时使用默认值
        """
        if tau2 <= 0:
            print(f"[{self.module_id}] 警告: τ₂值异常({tau2}), 使用默认值 {self.DEFAULT_TAU2}")
            self.tau2 = self.DEFAULT_TAU2
            return
        
        self.tau2 = tau2
        print(f"[{self.module_id}] 时间阈值更新: τ₂={self.tau2}秒 ({self.tau2/3600:.1f}小时)")
    
    # ========== 数据接收 ==========
    
    def receive_time_data(self, data_list: List[Dict[str, Any]]) -> None:
        """
        接收模块06推送的时间阈值判定数据 (每5秒)
        
        Args:
            data_list: 条目ID和创建时间列表
        """
        if not data_list:
            self._data_staleness = DataStaleness.STALE
            print(f"[{self.module_id}] 接收到空数据, 标记为 STALE")
            return
        
        self._last_input_data = [
            L2TimeInput(
                mem_id=item["mem_id"],
                create_time=item["create_time"]
            )
            for item in data_list
        ]
        self._data_staleness = DataStaleness.FRESH
        print(f"[{self.module_id}] 接收时间数据: {len(data_list)}条")
    
    # ========== 核心判定 ==========
    
    def judge(self) -> Dict[str, List[TimeJudgeOutput]]:
        """
        执行时间阈值判定 (每个判定周期)
        
        判定逻辑:
        - 留存时长 >= τ₂ → 时间达标 (qualified)
        - 留存时长 >= τ₂ × 0.8 但 < τ₂ → 即将达标 (near_qualified)
        - 留存时长 < τ₂ × 0.8 → 未达标 (not_qualified)
        
        Returns:
            {
                "qualified": 时间达标条目列表 (→ 模块26),
                "near_qualified": 即将达标预警列表 (→ 模块26),
                "not_qualified": 时间未达标条目列表 (→ 模块08)
            }
        """
        # 检测系统时间跳变
        current_time = time.time()
        time_delta = current_time - self._last_system_time
        if time_delta < 0:
            print(f"[{self.module_id}] 检测到时间回退({time_delta:.1f}秒), 暂停判定")
            return {"qualified": [], "near_qualified": [], "not_qualified": []}
        self._last_system_time = current_time
        
        # 使用缓存数据
        data_source = self._last_input_data
        self._total_cycles += 1
        
        qualified: List[TimeJudgeOutput] = []
        near_qualified: List[TimeJudgeOutput] = []
        not_qualified: List[TimeJudgeOutput] = []
        
        warning_threshold = self.tau2 * self.WARNING_RATIO
        
        for data in data_source:
            # 时间戳合理性校验
            if data.create_time > current_time:
                print(f"[{self.module_id}] 时间戳异常(未来时间): {data.mem_id}, 跳过")
                continue
            
            if data.create_time <= 0:
                print(f"[{self.module_id}] 时间戳异常(空值): {data.mem_id}, 跳过")
                continue
            
            retention = current_time - data.create_time
            self._total_judged += 1
            
            # 三级判定
            if retention >= self.tau2:
                qualified.append(TimeJudgeOutput(
                    mem_id=data.mem_id,
                    retention_seconds=retention,
                    result=TimeJudgeResult.QUALIFIED
                ))
            elif retention >= warning_threshold:
                remaining = self.tau2 - retention
                near_qualified.append(TimeJudgeOutput(
                    mem_id=data.mem_id,
                    retention_seconds=retention,
                    result=TimeJudgeResult.NEAR_QUALIFIED,
                    remaining_seconds=remaining
                ))
            else:
                not_qualified.append(TimeJudgeOutput(
                    mem_id=data.mem_id,
                    retention_seconds=retention,
                    result=TimeJudgeResult.NOT_QUALIFIED,
                    remaining_seconds=self.tau2 - retention
                ))
        
        # 缓存结果
        self._last_results = {
            "qualified": qualified,
            "near_qualified": near_qualified,
            "not_qualified": not_qualified
        }
        
        if qualified:
            print(f"[{self.module_id}] 时间达标: {len(qualified)}条")
        if near_qualified:
            print(f"[{self.module_id}] 即将达标: {len(near_qualified)}条")
        
        return self._last_results
    
    # ========== 结果查询 ==========
    
    def get_qualified_items(self) -> List[str]:
        """获取时间达标条目ID列表 (→ 模块26)"""
        return [item.mem_id for item in self._last_results["qualified"]]
    
    def get_near_qualified_items(self) -> List[str]:
        """获取即将达标预警条目ID列表 (→ 模块26)"""
        return [item.mem_id for item in self._last_results["near_qualified"]]
    
    def get_not_qualified_items(self) -> List[Dict[str, Any]]:
        """获取时间未达标条目列表 (→ 模块08)"""
        return [
            {"mem_id": item.mem_id, "remaining_seconds": item.remaining_seconds}
            for item in self._last_results["not_qualified"]
        ]
    
    # ========== 报告生成 ==========
    
    def generate_report(self) -> TimeJudgeReport:
        """生成时间判定统计报告 (推送给模块55)"""
        return TimeJudgeReport(
            total_items=self._total_judged,
            qualified_count=len(self._last_results["qualified"]),
            near_qualified_count=len(self._last_results["near_qualified"]),
            not_qualified_count=len(self._last_results["not_qualified"]),
            data_staleness=self._data_staleness.value
        )
    
    # ========== 状态查询 ==========
    
    def get_data_staleness(self) -> DataStaleness:
        """获取数据新鲜度"""
        return self._data_staleness
    
    def get_statistics(self) -> Dict[str, Any]:
        """获取统计信息"""
        return {
            "total_cycles": self._total_cycles,
            "total_judged": self._total_judged,
            "current_tau2": self.tau2,
            "warning_threshold": self.tau2 * self.WARNING_RATIO,
            "data_staleness": self._data_staleness.value
        }


# ==================== 单元测试 ====================

if __name__ == "__main__":
    print("=" * 60)
    print("模块 07 - L2_TimeThresholdJudge 单元测试")
    print("=" * 60)
    
    passed = 0
    failed = 0
    
    # --- TC07-01: 时间达标 ---
    print("\n[TC07-01] 条目留存时长=4000秒, τ₂=3600秒")
    try:
        judge = L2_TimeThresholdJudge()
        judge.update_threshold(3600.0)
        
        old_time = time.time() - 4000
        
        judge.receive_time_data([
            {"mem_id": "mem_001", "create_time": old_time}
        ])
        
        result = judge.judge()
        assert len(result["qualified"]) == 1, "应有1条达标"
        assert result["qualified"][0].mem_id == "mem_001", "达标条目ID应一致"
        assert result["qualified"][0].result == TimeJudgeResult.QUALIFIED, "判定结果应为QUALIFIED"
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # --- TC07-02: 即将达标 ---
    print("\n[TC07-02] 条目留存时长=3000秒, τ₂=3600秒")
    try:
        judge = L2_TimeThresholdJudge()
        judge.update_threshold(3600.0)
        
        old_time = time.time() - 3000
        
        judge.receive_time_data([
            {"mem_id": "mem_002", "create_time": old_time}
        ])
        
        result = judge.judge()
        assert len(result["near_qualified"]) == 1, "应有1条即将达标"
        assert result["near_qualified"][0].result == TimeJudgeResult.NEAR_QUALIFIED, "判定结果应为NEAR_QUALIFIED"
        assert result["near_qualified"][0].remaining_seconds > 0, "剩余时间应>0"
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # --- TC07-03: 未达标 ---
    print("\n[TC07-03] 条目留存时长=1000秒, τ₂=3600秒")
    try:
        judge = L2_TimeThresholdJudge()
        judge.update_threshold(3600.0)
        
        old_time = time.time() - 1000
        
        judge.receive_time_data([
            {"mem_id": "mem_003", "create_time": old_time}
        ])
        
        result = judge.judge()
        assert len(result["not_qualified"]) == 1, "应有1条未达标"
        assert result["not_qualified"][0].result == TimeJudgeResult.NOT_QUALIFIED, "判定结果应为NOT_QUALIFIED"
        assert result["not_qualified"][0].remaining_seconds > 0, "剩余时间应>0"
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # --- TC07-04: 空数据 ---
    print("\n[TC07-04] 06号推送数据为空")
    try:
        judge = L2_TimeThresholdJudge()
        judge.receive_time_data([])
        
        result = judge.judge()
        assert len(result["qualified"]) == 0, "达标列表应为空"
        assert len(result["near_qualified"]) == 0, "预警列表应为空"
        assert len(result["not_qualified"]) == 0, "未达标列表应为空"
        assert judge.get_data_staleness() == DataStaleness.STALE, "数据应标记为STALE"
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # --- TC07-05: 创建时间为空值(异常) ---
    print("\n[TC07-05] 条目创建时间为空值")
    try:
        judge = L2_TimeThresholdJudge()
        
        judge.receive_time_data([
            {"mem_id": "mem_bad", "create_time": 0}
        ])
        
        result = judge.judge()
        assert len(result["qualified"]) == 0, "空时间戳应跳过"
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # --- TC07-06: τ₂未配置使用默认值 ---
    print("\n[TC07-06] τ₂参数未配置, 使用默认值")
    try:
        judge = L2_TimeThresholdJudge()
        assert judge.tau2 == judge.DEFAULT_TAU2, "应使用默认值3600秒"
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # --- TC07-07: 统计报告 ---
    print("\n[TC07-07] 生成时间判定统计报告")
    try:
        judge = L2_TimeThresholdJudge()
        judge.update_threshold(3600.0)
        
        # 创建三种状态的条目
        now = time.time()
        judge.receive_time_data([
            {"mem_id": "mem_q",  "create_time": now - 4000},   # 达标
            {"mem_id": "mem_nq", "create_time": now - 3000},   # 即将达标
            {"mem_id": "mem_n",  "create_time": now - 1000},   # 未达标
        ])
        
        judge.judge()
        
        report = judge.generate_report()
        assert report.total_items == 3, "应判定3条"
        assert report.qualified_count == 1, "应有1条达标"
        assert report.near_qualified_count == 1, "应有1条即将达标"
        assert report.not_qualified_count == 1, "应有1条未达标"
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # --- TC07-08: 时间跳变检测 ---
    print("\n[TC07-08] 检测到系统时间回退")
    try:
        judge = L2_TimeThresholdJudge()
        
        # 模拟正常时间
        old_time = time.time() - 4000
        judge.receive_time_data([
            {"mem_id": "mem_t", "create_time": old_time}
        ])
        
        # 在判定前修改_last_system_time为一个未来时间
        judge._last_system_time = time.time() + 1000
        
        result = judge.judge()
        assert len(result["qualified"]) == 0, "时间回退时应暂停判定"
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # --- 测试结果汇总 ---
    print("\n" + "=" * 60)
    print(f"测试结果: {passed} PASS, {failed} FAIL")
    print("=" * 60)