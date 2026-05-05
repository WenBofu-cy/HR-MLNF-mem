#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
模块编号: 33
模块名称: Funnel_Idle&Recycle_Unit（闲置检测+回收一体化）
所属分区: 五、核心运行规则执行单元
核心职责: 周期性检测长期未访问的闲置子漏斗，执行资源回收操作，释放不再使用的存储和计算资源

依赖模块: 02（漏斗注册表查询），30（数据归档），42（冷归档存储）
被依赖模块: 02（回收结果回执），35（收敛辅助），40（容量释放通知）
"""

from typing import Dict, List, Optional, Any
from dataclasses import dataclass, field
from enum import Enum
import time


# ==================== 枚举定义 ====================

class RecycleStrategy(Enum):
    """回收策略"""
    ARCHIVE_THEN_RECYCLE = "archive_then_recycle"   # 先归档再回收
    DIRECT_RECYCLE = "direct_recycle"               # 直接回收
    MARK_IDLE_ONLY = "mark_idle_only"               # 仅标记为闲置


class ScanTrigger(Enum):
    """扫描触发方式"""
    SCHEDULED = "scheduled"         # 定时触发
    MANUAL = "manual"               # 手动触发
    CAPACITY_PRESSURE = "capacity_pressure"  # 容量压力触发


# ==================== 数据结构 ====================

@dataclass
class FunnelAccessInfo:
    """漏斗访问信息 (来自模块02注册表)"""
    funnel_id: str
    last_access_time: float
    priority: str = "NORMAL"            # NORMAL / HIGH
    storage_estimate: int = 0           # 存储占用(字节)
    scene_tags: List[str] = field(default_factory=list)
    contains_l5: bool = False           # 是否包含L5条目
    contains_locked: bool = False       # 是否包含锁定条目
    status: str = "ACTIVE"


@dataclass
class IdleScanResult:
    """闲置扫描结果"""
    idle_funnel_ids: List[str]                      # 闲置漏斗ID列表
    idle_details: Dict[str, float]                  # funnel_id -> 闲置时长(秒)
    total_scanned: int
    timestamp: float = field(default_factory=time.time)


@dataclass
class RecycleResult:
    """单漏斗回收结果 (返回给02号)"""
    funnel_id: str
    success: bool
    strategy_used: RecycleStrategy
    space_released: int = 0             # 释放空间(字节)
    error_message: str = ""


@dataclass
class BatchRecycleReport:
    """批量回收统计报告"""
    total_scanned: int
    idle_detected: int
    recycled_count: int
    failed_count: int
    total_space_released: int
    failed_ids: List[str] = field(default_factory=list)
    timestamp: float = field(default_factory=time.time)


@dataclass
class RecycleLogEntry:
    """回收操作日志 (推送给55号)"""
    funnel_id: str
    idle_duration: float                # 闲置时长(秒)
    strategy: str
    result: str
    space_released: int
    timestamp: float = field(default_factory=time.time)


# ==================== 主类定义 ====================

class Funnel_IdleRecycleUnit:
    """
    闲置检测与回收一体化单元
    
    负责:
    1. 周期性扫描漏斗注册表，识别闲置漏斗
    2. 按回收策略执行回收操作
    3. 回收优先级排序: 低优先级 > 大占用 > 未分类
    4. 保护含L5/锁定条目的漏斗
    """
    
    # 默认闲置时间阈值 (秒)
    DEFAULT_T_IDLE = 86400              # 24小时 (家庭场景)
    
    # 场景建议的闲置阈值
    SCENE_T_IDLE = {
        "home": 86400,                  # 24小时
        "industrial": 3600,             # 1小时
        "general": 604800,              # 7天
    }
    
    # 回收策略优先级顺序
    RECYCLE_PRIORITY_ORDER = [
        ("priority", "asc"),            # 低优先级优先回收
        ("storage_estimate", "desc"),   # 大存储优先回收
        ("tags", "unclassified_first"), # 未分类优先回收
    ]
    
    def __init__(self, t_idle: int = DEFAULT_T_IDLE):
        """
        初始化闲置回收单元
        
        Args:
            t_idle: 闲置时间阈值(秒)
        """
        self.module_id = "33"
        self.module_name = "Funnel_IdleRecycle_Unit"
        
        # 闲置时间阈值
        self.t_idle = t_idle
        
        # 默认回收策略
        self.default_strategy = RecycleStrategy.ARCHIVE_THEN_RECYCLE
        
        # 统计
        self._total_scanned = 0
        self._total_idle_detected = 0
        self._total_recycled = 0
        self._total_failed = 0
        self._total_space_released = 0
        
        print(f"[{self.module_id}] 闲置检测与回收单元初始化完成, "
              f"T_idle={self.t_idle}秒 ({self.t_idle/3600:.1f}小时)")
    
    # ========== 阈值管理 ==========
    
    def update_t_idle(self, t_idle: int) -> None:
        """
        更新闲置时间阈值 (来源: 模块01)
        
        Args:
            t_idle: 新阈值(秒)
        """
        if t_idle > 0:
            self.t_idle = t_idle
            print(f"[{self.module_id}] 闲置阈值更新: {t_idle}秒 ({t_idle/3600:.1f}小时)")
        else:
            print(f"[{self.module_id}] 阈值异常({t_idle}), 保持原值")
    
    def update_strategy(self, strategy: str) -> None:
        """
        更新回收策略
        
        Args:
            strategy: 策略名称
        """
        strategy_map = {
            "archive_then_recycle": RecycleStrategy.ARCHIVE_THEN_RECYCLE,
            "direct_recycle": RecycleStrategy.DIRECT_RECYCLE,
            "mark_idle_only": RecycleStrategy.MARK_IDLE_ONLY,
        }
        
        if strategy in strategy_map:
            self.default_strategy = strategy_map[strategy]
            print(f"[{self.module_id}] 回收策略更新: {self.default_strategy.value}")
        else:
            print(f"[{self.module_id}] 未知策略: {strategy}")
    
    # ========== 闲置检测 ==========
    
    def scan_idle_funnels(
        self, registry_data: List[FunnelAccessInfo]
    ) -> IdleScanResult:
        """
        扫描并识别闲置漏斗
        
        判定条件: 当前时间 - last_access_time >= T_idle
        
        Args:
            registry_data: 来自02号模块的漏斗注册表数据
            
        Returns:
            闲置扫描结果
        """
        self._total_scanned += len(registry_data)
        
        now = time.time()
        idle_ids = []
        idle_details = {}
        
        for info in registry_data:
            if info.status != "ACTIVE":
                continue
            
            idle_duration = now - info.last_access_time
            
            if idle_duration >= self.t_idle:
                idle_ids.append(info.funnel_id)
                idle_details[info.funnel_id] = idle_duration
        
        if idle_ids:
            print(f"[{self.module_id}] 闲置检测: {len(idle_ids)}/{len(registry_data)} 个漏斗闲置")
        
        self._total_idle_detected += len(idle_ids)
        
        return IdleScanResult(
            idle_funnel_ids=idle_ids,
            idle_details=idle_details,
            total_scanned=len(registry_data)
        )
    
    # ========== 回收优先级排序 ==========
    
    def _sort_by_recycle_priority(
        self, idle_funnels: List[FunnelAccessInfo]
    ) -> List[FunnelAccessInfo]:
        """
        按回收优先级排序闲置漏斗
        
        排序规则:
        1. 低优先级漏斗优先回收
        2. 存储占用大的优先回收
        3. 标签为"未分类"的优先回收
        
        Args:
            idle_funnels: 闲置漏斗列表
            
        Returns:
            排序后的列表
        """
        def sort_key(info: FunnelAccessInfo):
            # 1. 高优先级排后面 (HIGH=1, NORMAL=0 -> 取反使NORMAL优先)
            priority_score = 0 if info.priority == "NORMAL" else 1
            
            # 2. 存储占用大的排前面 (取负数使降序变升序在整体排序中)
            storage_score = -info.storage_estimate
            
            # 3. 未分类标签优先
            unclassified_score = 0 if "未分类" in info.scene_tags else 1
            
            return (priority_score, storage_score, unclassified_score)
        
        return sorted(idle_funnels, key=sort_key)
    
    # ========== 回收执行 ==========
    
    def execute_recycle(
        self,
        funnel_info: FunnelAccessInfo,
        strategy: Optional[RecycleStrategy] = None
    ) -> RecycleResult:
        """
        执行单个闲置漏斗回收
        
        处理流程:
        1. 检查是否包含受保护条目(L5/锁定)
        2. 按策略执行回收
        3. 返回回收结果
        
        Args:
            funnel_info: 漏斗访问信息
            strategy: 回收策略, 为None时使用默认策略
            
        Returns:
            回收结果
        """
        # 受保护检查
        if funnel_info.contains_l5:
            self._total_failed += 1
            return RecycleResult(
                funnel_id=funnel_info.funnel_id,
                success=False,
                strategy_used=RecycleStrategy.MARK_IDLE_ONLY,
                error_message="含L5核心记忆, 不可回收"
            )
        
        if funnel_info.contains_locked:
            self._total_failed += 1
            return RecycleResult(
                funnel_id=funnel_info.funnel_id,
                success=False,
                strategy_used=RecycleStrategy.MARK_IDLE_ONLY,
                error_message="含锁定条目, 不可回收"
            )
        
        # 确定策略
        actual_strategy = strategy if strategy else self.default_strategy
        
        # 执行回收
        result = self._apply_recycle_strategy(funnel_info, actual_strategy)
        
        if result.success:
            self._total_recycled += 1
            self._total_space_released += result.space_released
        else:
            self._total_failed += 1
        
        print(f"[{self.module_id}] 回收漏斗: {funnel_info.funnel_id} | "
              f"策略={result.strategy_used.value} | {'成功' if result.success else '失败'}")
        
        return result
    
    def _apply_recycle_strategy(
        self, funnel_info: FunnelAccessInfo, strategy: RecycleStrategy
    ) -> RecycleResult:
        """
        按策略执行回收操作
        
        Args:
            funnel_info: 漏斗信息
            strategy: 回收策略
            
        Returns:
            回收结果
        """
        if strategy == RecycleStrategy.ARCHIVE_THEN_RECYCLE:
            return self._archive_then_recycle(funnel_info)
        
        elif strategy == RecycleStrategy.DIRECT_RECYCLE:
            return self._direct_recycle(funnel_info)
        
        elif strategy == RecycleStrategy.MARK_IDLE_ONLY:
            return self._mark_idle_only(funnel_info)
        
        else:
            return RecycleResult(
                funnel_id=funnel_info.funnel_id,
                success=False,
                strategy_used=strategy,
                error_message=f"未知回收策略: {strategy.value}"
            )
    
    def _archive_then_recycle(self, funnel_info: FunnelAccessInfo) -> RecycleResult:
        """
        先归档再回收
        
        将漏斗内所有条目压缩归档至42号, 然后删除漏斗
        
        Args:
            funnel_info: 漏斗信息
            
        Returns:
            回收结果
        """
        print(f"[{self.module_id}] 归档后回收: {funnel_info.funnel_id}")
        
        # 模拟归档操作 (生产环境: 调用30号模块归档条目, 调用42号模块存储)
        # 模拟释放存储空间
        space_released = funnel_info.storage_estimate
        
        return RecycleResult(
            funnel_id=funnel_info.funnel_id,
            success=True,
            strategy_used=RecycleStrategy.ARCHIVE_THEN_RECYCLE,
            space_released=space_released
        )
    
    def _direct_recycle(self, funnel_info: FunnelAccessInfo) -> RecycleResult:
        """
        直接回收
        
        直接删除漏斗及其所有条目, 不保留备份
        
        Args:
            funnel_info: 漏斗信息
            
        Returns:
            回收结果
        """
        print(f"[{self.module_id}] 直接回收: {funnel_info.funnel_id}")
        
        space_released = funnel_info.storage_estimate
        
        return RecycleResult(
            funnel_id=funnel_info.funnel_id,
            success=True,
            strategy_used=RecycleStrategy.DIRECT_RECYCLE,
            space_released=space_released
        )
    
    def _mark_idle_only(self, funnel_info: FunnelAccessInfo) -> RecycleResult:
        """
        仅标记为闲置
        
        保留漏斗数据, 仅修改状态为IDLE
        
        Args:
            funnel_info: 漏斗信息
            
        Returns:
            标记结果
        """
        print(f"[{self.module_id}] 标记闲置: {funnel_info.funnel_id}")
        
        return RecycleResult(
            funnel_id=funnel_info.funnel_id,
            success=True,
            strategy_used=RecycleStrategy.MARK_IDLE_ONLY,
            space_released=0  # 仅标记不释放空间
        )
    
    # ========== 批量处理 ==========
    
    def process_batch(
        self,
        registry_data: List[FunnelAccessInfo],
        strategy: Optional[RecycleStrategy] = None
    ) -> BatchRecycleReport:
        """
        批量检测并回收闲置漏斗
        
        处理流程:
        1. 扫描闲置漏斗
        2. 按优先级排序
        3. 逐漏斗执行回收
        4. 返回批量报告
        
        Args:
            registry_data: 漏斗注册表数据
            strategy: 回收策略
            
        Returns:
            批量回收报告
        """
        # 扫描闲置
        scan_result = self.scan_idle_funnels(registry_data)
        
        if not scan_result.idle_funnel_ids:
            return BatchRecycleReport(
                total_scanned=len(registry_data),
                idle_detected=0,
                recycled_count=0,
                failed_count=0,
                total_space_released=0
            )
        
        # 筛选出闲置漏斗的完整信息
        idle_funnels = [
            info for info in registry_data
            if info.funnel_id in scan_result.idle_funnel_ids
        ]
        
        # 按优先级排序
        sorted_funnels = self._sort_by_recycle_priority(idle_funnels)
        
        # 执行回收
        recycled = 0
        failed = 0
        total_space = 0
        failed_ids = []
        
        for funnel_info in sorted_funnels:
            result = self.execute_recycle(funnel_info, strategy)
            
            if result.success:
                recycled += 1
                total_space += result.space_released
            else:
                failed += 1
                failed_ids.append(funnel_info.funnel_id)
        
        report = BatchRecycleReport(
            total_scanned=len(registry_data),
            idle_detected=len(scan_result.idle_funnel_ids),
            recycled_count=recycled,
            failed_count=failed,
            total_space_released=total_space,
            failed_ids=failed_ids
        )
        
        print(f"[{self.module_id}] 批量回收完成: 扫描{report.total_scanned}, "
              f"闲置{report.idle_detected}, 回收{recycled}, 失败{failed}")
        
        return report
    
    # ========== 日志生成 ==========
    
    def generate_recycle_log(
        self, funnel_id: str, idle_duration: float, result: RecycleResult
    ) -> RecycleLogEntry:
        """
        生成回收操作日志 (推送给55号)
        
        Args:
            funnel_id: 漏斗ID
            idle_duration: 闲置时长(秒)
            result: 回收结果
            
        Returns:
            日志条目
        """
        return RecycleLogEntry(
            funnel_id=funnel_id,
            idle_duration=idle_duration,
            strategy=result.strategy_used.value,
            result="success" if result.success else "failed",
            space_released=result.space_released
        )
    
    # ========== 状态查询 ==========
    
    def get_statistics(self) -> Dict[str, Any]:
        """获取统计信息"""
        return {
            "total_scanned": self._total_scanned,
            "total_idle_detected": self._total_idle_detected,
            "total_recycled": self._total_recycled,
            "total_failed": self._total_failed,
            "total_space_released": self._total_space_released,
            "t_idle": self.t_idle,
            "default_strategy": self.default_strategy.value
        }


# ==================== 单元测试 ====================

if __name__ == "__main__":
    print("=" * 60)
    print("模块 33 - Funnel_IdleRecycle_Unit 单元测试")
    print("=" * 60)
    
    passed = 0
    failed = 0
    
    # TC33-01: 检测闲置漏斗
    print("\n[TC33-01] 漏斗闲置90000秒, T_idle=86400 → 识别为闲置")
    try:
        unit = Funnel_IdleRecycleUnit(t_idle=86400)
        
        registry = [
            FunnelAccessInfo(
                funnel_id="funnel_old",
                last_access_time=time.time() - 90000,
                priority="NORMAL",
                storage_estimate=1024
            ),
            FunnelAccessInfo(
                funnel_id="funnel_new",
                last_access_time=time.time() - 100,
                priority="NORMAL",
                storage_estimate=512
            ),
        ]
        
        result = unit.scan_idle_funnels(registry)
        assert len(result.idle_funnel_ids) == 1, f"应有1个闲置, 实际={len(result.idle_funnel_ids)}"
        assert "funnel_old" in result.idle_funnel_ids, "funnel_old应为闲置"
        assert "funnel_new" not in result.idle_funnel_ids, "funnel_new不应闲置"
        print(f"   闲置漏斗: {result.idle_funnel_ids}")
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC33-02: 回收策略 - 归档后回收
    print("\n[TC33-02] 归档后回收策略")
    try:
        unit = Funnel_IdleRecycleUnit()
        info = FunnelAccessInfo(
            funnel_id="funnel_archive",
            last_access_time=time.time() - 100000,
            storage_estimate=5000
        )
        result = unit.execute_recycle(info, RecycleStrategy.ARCHIVE_THEN_RECYCLE)
        assert result.success, "回收应成功"
        assert result.strategy_used == RecycleStrategy.ARCHIVE_THEN_RECYCLE
        assert result.space_released == 5000, "应释放5000"
        assert unit._total_recycled == 1
        print(f"   策略: {result.strategy_used.value}, 释放: {result.space_released}")
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC33-03: 回收策略 - 直接回收
    print("\n[TC33-03] 直接回收策略")
    try:
        unit = Funnel_IdleRecycleUnit()
        info = FunnelAccessInfo(
            funnel_id="funnel_direct",
            last_access_time=time.time() - 100000,
            storage_estimate=2000
        )
        result = unit.execute_recycle(info, RecycleStrategy.DIRECT_RECYCLE)
        assert result.success, "回收应成功"
        assert result.strategy_used == RecycleStrategy.DIRECT_RECYCLE
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC33-04: 回收策略 - 仅标记闲置
    print("\n[TC33-04] 仅标记闲置策略")
    try:
        unit = Funnel_IdleRecycleUnit()
        info = FunnelAccessInfo(
            funnel_id="funnel_mark",
            last_access_time=time.time() - 100000,
            storage_estimate=1000
        )
        result = unit.execute_recycle(info, RecycleStrategy.MARK_IDLE_ONLY)
        assert result.success, "标记应成功"
        assert result.space_released == 0, "仅标记不释放空间"
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC33-05: 含L5条目保护
    print("\n[TC33-05] 含L5条目漏斗拒绝回收")
    try:
        unit = Funnel_IdleRecycleUnit()
        info = FunnelAccessInfo(
            funnel_id="funnel_l5",
            last_access_time=time.time() - 100000,
            contains_l5=True
        )
        result = unit.execute_recycle(info)
        assert not result.success, "应拒绝回收"
        assert "L5" in result.error_message, f"应提示L5保护, 实际={result.error_message}"
        assert unit._total_failed == 1
        print(f"   错误: {result.error_message}")
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC33-06: 含锁定条目保护
    print("\n[TC33-06] 含锁定条目漏斗拒绝回收")
    try:
        unit = Funnel_IdleRecycleUnit()
        info = FunnelAccessInfo(
            funnel_id="funnel_locked",
            last_access_time=time.time() - 100000,
            contains_locked=True
        )
        result = unit.execute_recycle(info)
        assert not result.success, "应拒绝回收"
        assert "锁定" in result.error_message, "应提示锁定保护"
        assert unit._total_failed == 1
        print(f"   错误: {result.error_message}")
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC33-07: T_idle 未配置使用默认值
    print("\n[TC33-07] T_idle 未配置时使用默认值86400秒")
    try:
        unit = Funnel_IdleRecycleUnit()
        assert unit.t_idle == 86400, f"默认应为86400, 实际={unit.t_idle}"
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC33-08: 批量处理
    print("\n[TC33-08] 批量检测并回收")
    try:
        unit = Funnel_IdleRecycleUnit(t_idle=0)  # 立即视为闲置
        
        registry = [
            FunnelAccessInfo(funnel_id="f1", last_access_time=0, priority="NORMAL", storage_estimate=1000),
            FunnelAccessInfo(funnel_id="f2", last_access_time=0, priority="HIGH", storage_estimate=2000),
            FunnelAccessInfo(funnel_id="f3", last_access_time=time.time(), priority="NORMAL", storage_estimate=500),
        ]
        
        report = unit.process_batch(registry)
        assert report.idle_detected == 2, f"应有2个闲置, 实际={report.idle_detected}"
        assert report.recycled_count == 2, f"应回收2个, 实际={report.recycled_count}"
        print(f"   闲置: {report.idle_detected}, 回收: {report.recycled_count}")
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC33-09: 日志生成
    print("\n[TC33-09] 生成回收操作日志")
    try:
        unit = Funnel_IdleRecycleUnit()
        info = FunnelAccessInfo(funnel_id="funnel_log", last_access_time=time.time() - 100000)
        result = unit.execute_recycle(info)
        log = unit.generate_recycle_log("funnel_log", 100000, result)
        assert log.funnel_id == "funnel_log", "日志ID应一致"
        assert log.result == "success", "应记录成功"
        print(f"   日志: {log.funnel_id}, 闲置{log.idle_duration:.0f}秒")
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC33-10: 统计信息
    print("\n[TC33-10] 统计信息检查")
    try:
        unit = Funnel_IdleRecycleUnit()
        stats = unit.get_statistics()
        assert "total_recycled" in stats
        assert "default_strategy" in stats
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    print(f"\n测试结果: {passed} PASS, {failed} FAIL")