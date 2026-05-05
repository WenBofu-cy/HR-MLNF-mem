#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
模块编号: 41
模块名称: Layer_Size_Limit（五层分层配额比例限制）
所属分区: 七、全局容量 & 资源约束单元
核心职责: 按预设比例将全局总容量配额分配至L1-L5五个层级，监控各层容量使用情况，执行分层存储的硬约束与动态调整

依赖模块: 40（分层配额基准值），01（分层比例配置），03/06/09/12/15（各层存储占用上报）
被依赖模块: 03/06/09/12/15（分层容量约束），28（容量压力下的遗忘阈值调整），40（分层容量使用率上报）
"""

from typing import Dict, List, Optional, Any
from dataclasses import dataclass, field
from enum import Enum
import time


# ==================== 数据结构 ====================

@dataclass
class LayerQuotaConfig:
    """五层分层容量配置"""
    l1_ratio: float = 0.10
    l2_ratio: float = 0.02
    l3_ratio: float = 0.006
    l4_ratio: float = 0.0018
    l5_ratio: float = 0.001
    l5_min_bytes: int = 10 * 1024 * 1024         # L5最低存储空间 10MB
    elastic_buffer_ratio: float = 0.0              # 弹性缓冲比例(动态调整后剩余)


@dataclass
class LayerAllocRequest:
    """分层容量分配请求（来自各层存储模块）"""
    layer: str                                     # L1-L5
    requested_bytes: int                           # 申请容量
    source_module: str = ""
    timestamp: float = field(default_factory=time.time)


@dataclass
class LayerAllocResponse:
    """分层容量分配确认"""
    allowed: bool
    layer: str
    allocated_bytes: int = 0
    remaining_bytes: int = 0
    layer_usage_rate: float = 0.0
    message: str = ""


@dataclass
class LayerCapacityReport:
    """分层容量状态报告"""
    layer_limits: Dict[str, int]                   # 各层容量上限
    layer_usages: Dict[str, int]                   # 各层当前占用
    layer_usage_rates: Dict[str, float]            # 各层使用率
    elastic_buffer_bytes: int = 0
    timestamp: float = field(default_factory=time.time)


# ==================== 默认分层比例 ====================

DEFAULT_LAYER_RATIOS = {
    "L1": 0.10,
    "L2": 0.02,
    "L3": 0.006,
    "L4": 0.0018,
    "L5": 0.0001,
}

MIN_LAYER_RATIO = 0.0001  # 最小比例防止为0


# ==================== 主类定义 ====================

class Layer_Size_Limit:
    """
    五层分层配额比例限制单元
    
    负责:
    1. 接收40号模块的分层配额基准值
    2. 按预设比例计算各层容量上限
    3. 处理各层存储模块的容量分配请求
    4. 监控各层容量使用率并触发调整
    5. 容量压力下通知28号调整遗忘阈值
    """
    
    # 各层使用率告警阈值
    LAYER_USAGE_WARNING = 0.80
    LAYER_USAGE_CRITICAL = 0.90
    
    def __init__(self):
        self.module_id = "41"
        self.module_name = "Layer_Size_Limit"
        
        # 分层比例配置
        self.layer_ratios: Dict[str, float] = dict(DEFAULT_LAYER_RATIOS)
        
        # 各层容量上限（字节）
        self._layer_limits: Dict[str, int] = {}
        
        # 各层当前占用（字节）
        self._layer_usages: Dict[str, int] = {
            "L1": 0, "L2": 0, "L3": 0, "L4": 0, "L5": 0
        }
        
        # 弹性缓冲空间
        self._elastic_buffer: int = 0
        
        # 全局总可用容量基准
        self._total_available: int = 0
        
        # 统计
        self._total_alloc_requests = 0
        self._total_rejections = 0
        
        print(f"[{self.module_id}] 分层配额比例限制单元初始化完成")
    
    # ==================== 配额基准更新 ====================
    
    def update_total_available(self, total_available_bytes: int) -> None:
        """
        接收40号模块下发的分层配额基准值
        
        Args:
            total_available_bytes: 总可用容量(字节)
        """
        self._total_available = total_available_bytes
        
        # 重新计算各层容量上限
        self._recalculate_layer_limits()
        
        print(f"[{self.module_id}] 配额基准更新: "
              f"总可用={self._format_bytes(total_available_bytes)}")
    
    def update_layer_ratios(self, ratios: Dict[str, float]) -> None:
        """
        更新分层比例配置（来源: 01号模块）
        
        Args:
            ratios: 各层比例
        """
        for layer, ratio in ratios.items():
            if layer in self.layer_ratios:
                self.layer_ratios[layer] = max(MIN_LAYER_RATIO, min(1.0, ratio))
        
        # 重新计算各层容量上限
        self._recalculate_layer_limits()
        
        print(f"[{self.module_id}] 分层比例更新: {self.layer_ratios}")
    
    def _recalculate_layer_limits(self) -> None:
        """根据总可用容量和分层比例重新计算各层容量上限"""
        total = self._total_available
        
        # 按比例分配
        assigned = 0
        for layer in ["L1", "L2", "L3", "L4", "L5"]:
            limit = int(total * self.layer_ratios.get(layer, 0.0))
            # L5强制最小空间
            if layer == "L5" and limit < 10 * 1024 * 1024:
                limit = 10 * 1024 * 1024
            self._layer_limits[layer] = limit
            assigned += limit
        
        # 剩余作为弹性缓冲
        self._elastic_buffer = max(0, total - assigned)
        
        print(f"[{self.module_id}] 各层容量上限: "
              f"L1={self._format_bytes(self._layer_limits['L1'])}, "
              f"L2={self._format_bytes(self._layer_limits['L2'])}, "
              f"L3={self._format_bytes(self._layer_limits['L3'])}, "
              f"L4={self._format_bytes(self._layer_limits['L4'])}, "
              f"L5={self._format_bytes(self._layer_limits['L5'])}, "
              f"弹性缓冲={self._format_bytes(self._elastic_buffer)}")
    
    # ==================== 容量分配请求 ====================
    
    def process_allocation_request(self, request: LayerAllocRequest) -> LayerAllocResponse:
        """
        处理分层容量分配请求
        
        Args:
            request: 分配请求
            
        Returns:
            分配确认
        """
        self._total_alloc_requests += 1
        layer = request.layer
        
        # 获取该层当前占用和上限
        current_usage = self._layer_usages.get(layer, 0)
        layer_limit = self._layer_limits.get(layer, 0)
        
        # 检查是否超限
        projected = current_usage + request.requested_bytes
        
        if projected <= layer_limit:
            # 允许分配
            self._layer_usages[layer] = projected
            remaining = layer_limit - projected
            usage_rate = projected / layer_limit if layer_limit > 0 else 1.0
            
            return LayerAllocResponse(
                allowed=True,
                layer=layer,
                allocated_bytes=request.requested_bytes,
                remaining_bytes=remaining,
                layer_usage_rate=usage_rate,
                message="分配成功"
            )
        
        # 超出该层上限，尝试从弹性缓冲中分配
        if self._elastic_buffer >= request.requested_bytes:
            self._elastic_buffer -= request.requested_bytes
            self._layer_usages[layer] = projected
            usage_rate = projected / layer_limit if layer_limit > 0 else 1.0
            
            print(f"[{self.module_id}] 弹性缓冲分配: {self._format_bytes(request.requested_bytes)}")
            
            return LayerAllocResponse(
                allowed=True,
                layer=layer,
                allocated_bytes=request.requested_bytes,
                remaining_bytes=0,
                layer_usage_rate=usage_rate,
                message="弹性缓冲分配成功"
            )
        
        # 超限且弹性缓冲不足
        self._total_rejections += 1
        return LayerAllocResponse(
            allowed=False,
            layer=layer,
            allocated_bytes=0,
            remaining_bytes=max(0, layer_limit - current_usage),
            layer_usage_rate=current_usage / layer_limit if layer_limit > 0 else 1.0,
            message="层级容量不足且弹性缓冲耗尽"
        )
    
    # ==================== 各层存储占用上报 ====================
    
    def update_layer_usage(self, layer: str, usage_bytes: int) -> None:
        """
        更新各层存储占用上报
        
        Args:
            layer: L1-L5
            usage_bytes: 当前占用字节数
        """
        if layer in self._layer_usages:
            self._layer_usages[layer] = usage_bytes
    
    # ==================== 容量监控与调整 ====================
    
    def get_layer_usage_rate(self, layer: str) -> float:
        """获取指定层的使用率"""
        usage = self._layer_usages.get(layer, 0)
        limit = self._layer_limits.get(layer, 0)
        return usage / limit if limit > 0 else 0.0
    
    def check_layer_pressure(self) -> Dict[str, str]:
        """
        检查各层容量压力并返回调整建议
        
        Returns:
            {layer: action} 需要调整的层级与建议动作
        """
        pressure_actions = {}
        
        for layer in ["L1", "L2", "L3", "L4"]:
            usage_rate = self.get_layer_usage_rate(layer)
            
            if usage_rate >= self.LAYER_USAGE_CRITICAL:
                pressure_actions[layer] = "critical"
            elif usage_rate >= self.LAYER_USAGE_WARNING:
                pressure_actions[layer] = "warning"
        
        if pressure_actions:
            print(f"[{self.module_id}] 容量压力检测: {pressure_actions}")
        
        return pressure_actions
    
    def generate_capacity_report(self) -> LayerCapacityReport:
        """生成分层容量状态报告"""
        usage_rates = {}
        for layer in ["L1", "L2", "L3", "L4", "L5"]:
            usage_rates[layer] = self.get_layer_usage_rate(layer)
        
        return LayerCapacityReport(
            layer_limits=dict(self._layer_limits),
            layer_usages=dict(self._layer_usages),
            layer_usage_rates=usage_rates,
            elastic_buffer_bytes=self._elastic_buffer
        )
    
    # ==================== 辅助方法 ====================
    
    def get_layer_limit(self, layer: str) -> int:
        """获取指定层的容量上限"""
        return self._layer_limits.get(layer, 0)
    
    def get_layer_usage(self, layer: str) -> int:
        """获取指定层的当前占用"""
        return self._layer_usages.get(layer, 0)
    
    def get_elastic_buffer(self) -> int:
        """获取弹性缓冲大小"""
        return self._elastic_buffer
    
    @staticmethod
    def _format_bytes(bytes_val: int) -> str:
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
            "layer_limits": self._layer_limits,
            "layer_usages": self._layer_usages,
            "elastic_buffer": self._elastic_buffer,
            "total_available": self._total_available,
            "alloc_requests": self._total_alloc_requests,
            "rejections": self._total_rejections,
        }


# ==================== 单元测试 ====================

if __name__ == "__main__":
    print("=" * 60)
    print("模块 41 - Layer_Size_Limit 单元测试")
    print("=" * 60)
    
    passed = 0
    failed = 0
    
    # TC41-01: 按比例计算各层容量
    print("\n[TC41-01] 总可用10GB, 按默认比例计算各层上限")
    try:
        limit = Layer_Size_Limit()
        limit.update_total_available(10 * 1024**3)
        
        assert limit.get_layer_limit("L1") > 0, "L1应有容量"
        assert limit.get_layer_limit("L5") >= 10 * 1024 * 1024, "L5应至少10MB"
        print(f"   L1={limit._format_bytes(limit.get_layer_limit('L1'))}")
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC41-02: 正常分配
    print("\n[TC41-02] L1分配100MB, 应成功")
    try:
        limit = Layer_Size_Limit()
        limit.update_total_available(10 * 1024**3)
        
        request = LayerAllocRequest(layer="L1", requested_bytes=100 * 1024 * 1024)
        response = limit.process_allocation_request(request)
        assert response.allowed, "应允许分配"
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC41-03: 超过层级容量但弹性缓冲可用
    print("\n[TC41-03] 超出L5限制，从弹性缓冲分配")
    try:
        limit = Layer_Size_Limit()
        limit.update_total_available(10 * 1024**3)
        # L5容量很小，申请一个大值，弹性缓冲应接管
        request = LayerAllocRequest(layer="L5", requested_bytes=50 * 1024 * 1024)
        response = limit.process_allocation_request(request)
        assert response.allowed, "弹性缓冲应允许"
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC41-04: 容量不足拒绝
    print("\n[TC41-04] 弹性缓冲耗尽，拒绝分配")
    try:
        limit = Layer_Size_Limit()
        limit.update_total_available(10 * 1024**3)
        # 耗尽弹性缓冲
        limit._elastic_buffer = 0
        # 尝试分配超过L1上限的量
        l1_limit = limit.get_layer_limit("L1")
        limit._layer_usages["L1"] = l1_limit
        request = LayerAllocRequest(layer="L1", requested_bytes=100)
        response = limit.process_allocation_request(request)
        assert not response.allowed, "应拒绝"
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC41-05: 使用率报告
    print("\n[TC41-05] 生成分层容量状态报告")
    try:
        limit = Layer_Size_Limit()
        limit.update_total_available(10 * 1024**3)
        report = limit.generate_capacity_report()
        assert report.layer_usage_rates["L1"] >= 0, "使用率应存在"
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    print(f"\n测试结果: {passed} PASS, {failed} FAIL")