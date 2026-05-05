#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
模块编号: 40
模块名称: Global_Mem_Quota（全局总容量配额管控）
所属分区: 七、全局容量 & 资源约束单元
核心职责: 管控MLNF-Mem终身记忆总容量的硬上限，执行存储配额的分配、监控与回收，确保记忆系统在1GB-10GB轻量化约束内运行

依赖模块: 01（容量配额配置），02（各漏斗存储占用统计），30（容量释放通知），33（容量释放通知），34（容量变更通知），42（冷归档容量统计）
被依赖模块: 01（容量使用率上报），31（资源分配确认），32（容量参考），41（分层配额基准）
"""

from typing import Dict, Optional, Any
from dataclasses import dataclass, field
from enum import Enum
import time


# ==================== 枚举定义 ====================

class CapacityAlertLevel(Enum):
    """容量告警级别"""
    NORMAL = "normal"           # 正常 (< 80%)
    WARNING = "warning"         # 预警 (80%-90%)
    CRITICAL = "critical"       # 紧急 (90%-95%)
    MELTDOWN = "meltdown"       # 熔断 (> 95%)


# ==================== 数据结构 ====================

@dataclass
class CapacityQuotaConfig:
    """容量配额配置 (来自01号模块)"""
    total_quota: int = 10 * 1024 * 1024 * 1024  # 总配额上限，默认10GB
    warning_threshold: float = 0.80               # 容量告警阈值 80%
    critical_threshold: float = 0.90              # 容量紧急阈值 90%
    meltdown_threshold: float = 0.95              # 容量熔断阈值 95%
    min_reserved_space: int = 100 * 1024 * 1024   # 最低保留空间 100MB


@dataclass
class ResourceAllocRequest:
    """资源分配请求 (来自模块31)"""
    source: str                         # 请求来源
    funnel_id: str                      # 分配的漏斗ID
    requested_bytes: int                # 申请容量(字节)
    timestamp: float = field(default_factory=time.time)


@dataclass
class ResourceAllocResponse:
    """资源分配确认 (返回给31号)"""
    allowed: bool                       # 是否允许分配
    allocated_bytes: int = 0            # 已分配容量
    remaining_bytes: int = 0            # 剩余容量
    alert_level: CapacityAlertLevel = CapacityAlertLevel.NORMAL
    message: str = ""


@dataclass
class CapacityReleaseNotification:
    """容量释放通知 (来自30/33/34号)"""
    source_module: str                  # 来源模块
    released_bytes: int                 # 释放字节数


@dataclass
class GlobalCapacityStatus:
    """全局容量状态报告"""
    total_quota: int
    active_data: int
    archived_data: int
    fragmented_space: int
    total_used: int
    available_space: int
    usage_ratio: float
    alert_level: CapacityAlertLevel
    timestamp: float = field(default_factory=time.time)


# ==================== 主类定义 ====================

class Global_Mem_Quota:
    """
    全局总容量配额管控单元
    
    负责:
    1. 维护全局存储配额及各阈值
    2. 处理资源分配请求并校验容量
    3. 处理容量释放通知
    4. 周期性容量监控与告警
    5. 上报容量使用率至01号模块
    6. 下发分层配额基准值至41号模块
    """
    
    # 容量告警动作映射
    ALERT_ACTIONS = {
        CapacityAlertLevel.WARNING: "通知28号提升遗忘阈值20%",
        CapacityAlertLevel.CRITICAL: "通知30号批量清理低价值条目，暂停新建漏斗",
        CapacityAlertLevel.MELTDOWN: "暂停所有非L5写入，仅保留核心记忆操作",
    }
    
    def __init__(self, total_quota: int = 10 * 1024 * 1024 * 1024):
        self.module_id = "40"
        self.module_name = "Global_Mem_Quota"
        
        # 配额配置
        self.config = CapacityQuotaConfig(total_quota=total_quota)
        
        # 容量账本
        self._active_data: int = 0          # 活跃数据总量
        self._archived_data: int = 0        # 归档数据总量
        self._fragmented_space: int = 0     # 碎片空间
        self._total_used: int = 0           # 已用总计
        
        # 上次上报时间
        self._last_report_time = time.time()
        
        # 统计
        self._total_alloc_count = 0
        self._total_reject_count = 0
        
        print(f"[{self.module_id}] 全局容量配额管控初始化完成, "
              f"总配额={self._format_bytes(self.config.total_quota)}")
    
    # ==================== 配额配置更新 ====================
    
    def update_quota_config(self, total_quota: Optional[int] = None,
                            warning_threshold: Optional[float] = None,
                            critical_threshold: Optional[float] = None,
                            meltdown_threshold: Optional[float] = None) -> None:
        """更新容量配额配置 (来源: 01号)"""
        if total_quota is not None:
            # 范围1GB-10GB，钳位
            min_quota = 1 * 1024 * 1024 * 1024
            max_quota = 10 * 1024 * 1024 * 1024
            self.config.total_quota = max(min_quota, min(total_quota, max_quota))
        
        if warning_threshold is not None:
            self.config.warning_threshold = max(0.0, min(1.0, warning_threshold))
        if critical_threshold is not None:
            self.config.critical_threshold = max(0.0, min(1.0, critical_threshold))
        if meltdown_threshold is not None:
            self.config.meltdown_threshold = max(0.0, min(1.0, meltdown_threshold))
        
        print(f"[{self.module_id}] 配额配置更新: 总配额={self._format_bytes(self.config.total_quota)}")
    
    # ==================== 资源分配请求处理 ====================
    
    def process_allocation_request(self, request: ResourceAllocRequest) -> ResourceAllocResponse:
        """
        处理资源分配请求
        
        逻辑:
        - 分配后总计 <= 总配额 → 允许
        - 否则拒绝
        - 根据使用率返回告警级别
        
        Args:
            request: 分配请求
            
        Returns:
            分配确认
        """
        self._total_alloc_count += 1
        
        # 计算分配后预计使用量
        projected_total = self._calculate_total_used() + request.requested_bytes
        
        # 检查是否超出总配额
        if projected_total > self.config.total_quota:
            self._total_reject_count += 1
            return ResourceAllocResponse(
                allowed=False,
                allocated_bytes=0,
                remaining_bytes=max(0, self.config.total_quota - self._calculate_total_used()),
                alert_level=self._get_alert_level(),
                message="容量不足"
            )
        
        # 允许分配，更新活跃数据量
        self._active_data += request.requested_bytes
        
        # 计算使用率与告警级别
        usage_ratio = self._calculate_total_used() / self.config.total_quota if self.config.total_quota > 0 else 1.0
        alert_level = self._get_alert_level()
        
        # 若超过90%阈值，触发额外告警
        if usage_ratio > self.config.critical_threshold:
            print(f"[{self.module_id}] 紧急告警: 使用率 {usage_ratio:.1%}")
        
        remaining = max(0, self.config.total_quota - self._calculate_total_used())
        
        return ResourceAllocResponse(
            allowed=True,
            allocated_bytes=request.requested_bytes,
            remaining_bytes=remaining,
            alert_level=alert_level,
            message="分配成功"
        )
    
    # ==================== 容量释放处理 ====================
    
    def process_release(self, notification: CapacityReleaseNotification) -> None:
        """处理容量释放通知"""
        released = notification.released_bytes
        # 先从活跃数据中扣除，不够再从归档和碎片空间扣除（这里简化扣除活跃数据）
        self._active_data = max(0, self._active_data - released)
        print(f"[{self.module_id}] 容量释放: {self._format_bytes(released)}, "
              f"来源={notification.source_module}")
    
    # ==================== 存储占用统计更新 ====================
    
    def update_storage_stats(self, active_data: int = None, archived_data: int = None,
                             fragmented_space: int = None) -> None:
        """
        更新各漏斗存储占用统计
        
        Args:
            active_data: 活跃数据量
            archived_data: 归档数据量
            fragmented_space: 碎片空间
        """
        if active_data is not None:
            self._active_data = active_data
        if archived_data is not None:
            self._archived_data = archived_data
        if fragmented_space is not None:
            self._fragmented_space = fragmented_space
    
    # ==================== 状态上报与监控 ====================
    
    def get_usage_ratio(self) -> float:
        """获取当前容量使用率"""
        total_used = self._calculate_total_used()
        return total_used / self.config.total_quota if self.config.total_quota > 0 else 0.0
    
    def get_alert_level(self) -> CapacityAlertLevel:
        """获取当前告警级别"""
        return self._get_alert_level()
    
    def _get_alert_level(self) -> CapacityAlertLevel:
        """根据使用率计算告警级别"""
        usage = self.get_usage_ratio()
        if usage >= self.config.meltdown_threshold:
            return CapacityAlertLevel.MELTDOWN
        elif usage >= self.config.critical_threshold:
            return CapacityAlertLevel.CRITICAL
        elif usage >= self.config.warning_threshold:
            return CapacityAlertLevel.WARNING
        else:
            return CapacityAlertLevel.NORMAL
    
    def generate_status_report(self) -> GlobalCapacityStatus:
        """生成全局容量状态报告（周期性上报01号）"""
        total_used = self._calculate_total_used()
        available = max(0, self.config.total_quota - total_used - self.config.min_reserved_space)
        
        return GlobalCapacityStatus(
            total_quota=self.config.total_quota,
            active_data=self._active_data,
            archived_data=self._archived_data,
            fragmented_space=self._fragmented_space,
            total_used=total_used,
            available_space=available,
            usage_ratio=self.get_usage_ratio(),
            alert_level=self._get_alert_level()
        )
    
    def get_layered_quota_base(self) -> int:
        """获取分层配额基准值（提供给41号模块）"""
        # 总可用容量 = 总配额 - 已用总计 - 最低保留空间
        available = max(0, self.config.total_quota - self._calculate_total_used() - self.config.min_reserved_space)
        return available
    
    # ==================== 辅助方法 ====================
    
    def _calculate_total_used(self) -> int:
        """计算已用总计：活跃数据 + 归档数据 + 碎片空间"""
        return self._active_data + self._archived_data + self._fragmented_space
    
    @staticmethod
    def _format_bytes(bytes_val: int) -> str:
        """格式化字节为可读字符串"""
        if bytes_val >= 1024 * 1024 * 1024:
            return f"{bytes_val / (1024 * 1024 * 1024):.2f} GB"
        elif bytes_val >= 1024 * 1024:
            return f"{bytes_val / (1024 * 1024):.2f} MB"
        elif bytes_val >= 1024:
            return f"{bytes_val / 1024:.2f} KB"
        else:
            return f"{bytes_val} B"
    
    # ==================== 状态查询 ====================
    
    def get_statistics(self) -> Dict[str, Any]:
        """获取统计信息"""
        return {
            "total_quota": self.config.total_quota,
            "active_data": self._active_data,
            "archived_data": self._archived_data,
            "fragmented_space": self._fragmented_space,
            "total_used": self._calculate_total_used(),
            "usage_ratio": self.get_usage_ratio(),
            "alert_level": self._get_alert_level().value,
            "alloc_count": self._total_alloc_count,
            "reject_count": self._total_reject_count,
        }


# ==================== 单元测试 ====================

if __name__ == "__main__":
    print("=" * 60)
    print("模块 40 - Global_Mem_Quota 单元测试")
    print("=" * 60)
    
    passed = 0
    failed = 0
    
    # TC40-01: 允许分配（有足够空间）
    print("\n[TC40-01] 总配额10GB, 已用4GB, 申请1GB — 应允许")
    try:
        quota = Global_Mem_Quota(total_quota=10 * 1024**3)
        # 设置已用4GB
        quota.update_storage_stats(active_data=4 * 1024**3)
        request = ResourceAllocRequest(source="31", funnel_id="funnel_001", requested_bytes=1 * 1024**3)
        response = quota.process_allocation_request(request)
        assert response.allowed, "应允许分配"
        assert response.remaining_bytes > 0, "剩余空间应大于0"
        print(f"   分配: {response.allowed}, 剩余: {quota._format_bytes(response.remaining_bytes)}")
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC40-02: 拒绝分配（容量不足）
    print("\n[TC40-02] 总配额10GB, 已用9.5GB, 申请1GB — 应拒绝")
    try:
        quota = Global_Mem_Quota(total_quota=10 * 1024**3)
        quota.update_storage_stats(active_data=9.5 * 1024**3)
        request = ResourceAllocRequest(source="31", funnel_id="funnel_002", requested_bytes=1 * 1024**3)
        response = quota.process_allocation_request(request)
        assert not response.allowed, "应拒绝分配"
        assert "容量不足" in response.message
        print(f"   消息: {response.message}")
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC40-03: 使用率超过80%告警
    print("\n[TC40-03] 使用率82% -> 应预警")
    try:
        quota = Global_Mem_Quota(total_quota=10 * 1024**3)
        quota.update_storage_stats(active_data=int(8.2 * 1024**3))
        level = quota.get_alert_level()
        assert level == CapacityAlertLevel.WARNING, f"应为WARNING, 实际={level.value}"
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC40-04: 使用率超过90%紧急告警
    print("\n[TC40-04] 使用率92% -> 紧急告警")
    try:
        quota = Global_Mem_Quota(total_quota=10 * 1024**3)
        quota.update_storage_stats(active_data=int(9.2 * 1024**3))
        level = quota.get_alert_level()
        assert level == CapacityAlertLevel.CRITICAL, f"应为CRITICAL, 实际={level.value}"
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC40-05: 使用率超过95%熔断告警
    print("\n[TC40-05] 使用率96% -> 熔断告警")
    try:
        quota = Global_Mem_Quota(total_quota=10 * 1024**3)
        quota.update_storage_stats(active_data=int(9.6 * 1024**3))
        level = quota.get_alert_level()
        assert level == CapacityAlertLevel.MELTDOWN, f"应为MELTDOWN, 实际={level.value}"
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC40-06: 容量释放
    print("\n[TC40-06] 容量释放通知")
    try:
        quota = Global_Mem_Quota(total_quota=10 * 1024**3)
        quota.update_storage_stats(active_data=5 * 1024**3)
        # 释放1GB
        quota.process_release(CapacityReleaseNotification(source_module="30", released_bytes=1 * 1024**3))
        # 当前活跃数据应为4GB
        used = quota._active_data
        assert used == 4 * 1024**3, f"释放后应为4GB, 实际={quota._format_bytes(used)}"
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC40-07: 状态报告
    print("\n[TC40-07] 生成容量状态报告")
    try:
        quota = Global_Mem_Quota(total_quota=10 * 1024**3)
        quota.update_storage_stats(active_data=4 * 1024**3, archived_data=1 * 1024**3, fragmented_space=500 * 1024**2)
        report = quota.generate_status_report()
        assert report.usage_ratio > 0, "使用率应大于0"
        assert report.available_space > 0, "可用空间应大于0"
        print(f"   使用率: {report.usage_ratio:.2%}")
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC40-08: 分层配额基准值
    print("\n[TC40-08] 获取分层配额基准值")
    try:
        quota = Global_Mem_Quota(total_quota=10 * 1024**3)
        quota.update_storage_stats(active_data=2 * 1024**3)
        base = quota.get_layered_quota_base()
        assert base > 0, "基准值应大于0"
        print(f"   分层配额基准: {quota._format_bytes(base)}")
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC40-09: 配额更新钳位
    print("\n[TC40-09] 总配额设置为12GB -> 钳位到10GB")
    try:
        quota = Global_Mem_Quota()
        quota.update_quota_config(total_quota=12 * 1024**3)
        assert quota.config.total_quota == 10 * 1024**3, "应钳位至10GB"
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC40-10: 统计信息
    print("\n[TC40-10] 统计信息检查")
    try:
        quota = Global_Mem_Quota()
        stats = quota.get_statistics()
        assert "total_quota" in stats
        assert "usage_ratio" in stats
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    print(f"\n测试结果: {passed} PASS, {failed} FAIL")