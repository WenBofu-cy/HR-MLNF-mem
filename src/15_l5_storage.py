#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
模块编号: 15
模块名称: L5_Storage（核心底线&偏好固化存储池）
所属分区: 二、五层记忆分层存储集群 · L5 核心层
核心职责: 存储终身关键经验、安全硬约束与个体核心偏好，是记忆体系的最高层级，不可删除

依赖模块: 02(目标漏斗ID), 18(高优事件直达), 27(层级搬运写入)
被依赖模块: 16(安全锁定源), 17(只读管控源), 27(晋升终点确认)
"""

from typing import Dict, List, Optional, Any
from dataclasses import dataclass, field
from enum import Enum
import time


# ==================== 数据结构 ====================

@dataclass
class L5MemItem:
    """L5层记忆条目 - 最高层级，永久保留"""
    mem_id: str
    event_type: str
    semantic_desc: str
    funnel_id: str
    importance: float
    create_time: float = field(default_factory=time.time)
    source_path: str = "promotion"      # promotion(晋升) / direct(直达)
    safety_label: str = ""              # 安全底线 / 核心偏好 / 关键经验 / ""
    permanent: bool = True              # 永久保留标记
    lock_level: int = 0                 # 锁定级别 0-3
    access_count: int = 0
    last_access_time: float = field(default_factory=time.time)


@dataclass
class L5WriteRequest:
    """L5写入请求"""
    mem_id: str
    event_type: str
    semantic_desc: str
    funnel_id: str
    importance: float
    source: str = "promotion"           # promotion / direct
    source_layer: str = "L4"
    safety_label: str = ""
    scene_tags: List[str] = field(default_factory=list)
    timestamp: float = field(default_factory=time.time)


@dataclass
class L5WriteResponse:
    """L5写入响应"""
    success: bool
    mem_id: str
    action: str = "created"
    error_code: Optional[str] = None


@dataclass
class SafetyLockTrigger:
    """安全锁定触发信号 (→ 16号)"""
    mem_id: str
    safety_label: str
    lock_level: int


@dataclass
class ReadOnlyTrigger:
    """只读管控触发信号 (→ 17号)"""
    mem_id: str
    source_path: str


# ==================== 主类定义 ====================

class L5_Storage:
    """
    L5 核心底线与偏好固化存储池
    
    负责:
    1. 接收L4→L5晋升条目和高显著性直达条目
    2. 写入前权限校验(通过17号)
    3. 触发安全锁定(16号)和只读管控(17号)
    4. 维护L5存储状态
    """
    
    # 容量极小(终身记忆总量的 ~0.1%)
    DEFAULT_MAX_ITEMS = 100
    MIN_IMPORTANCE_FOR_L5 = 0.85
    
    def __init__(self, max_items: int = DEFAULT_MAX_ITEMS):
        self.module_id = "15"
        self.module_name = "L5_Storage"
        self.max_items = max_items
        
        self._items: Dict[str, L5MemItem] = {}
        self._write_count = 0
        self._reject_count = 0
        
        print(f"[{self.module_id}] L5核心存储池初始化完成, 最大容量={self.max_items}")
    
    # ========== 写入 ==========
    def receive_from_transfer(self, transfer_items: List[Dict[str, Any]]) -> List[L5WriteResponse]:
        """接收27号的L4→L5晋升条目"""
        responses = []
        for item_data in transfer_items:
            if item_data.get("source_layer", "L4") != "L4":
                responses.append(L5WriteResponse(False, item_data.get("mem_id", "unknown"), error_code="INVALID_SOURCE_LAYER"))
                continue
            
            response = self._write_item(
                item_data["mem_id"],
                item_data.get("event_type", ""),
                item_data.get("semantic_desc", ""),
                item_data.get("funnel_id", ""),
                item_data.get("importance", 0.9),
                source="promotion",
                safety_label=item_data.get("safety_label", "")
            )
            responses.append(response)
        
        print(f"[{self.module_id}] 晋升写入: {sum(1 for r in responses if r.success)}/{len(transfer_items)}")
        return responses
    
    def receive_direct(self, direct_items: List[Dict[str, Any]]) -> List[L5WriteResponse]:
        """接收18号的直达L5条目(高显著性事件)"""
        responses = []
        for item_data in direct_items:
            response = self._write_item(
                item_data["mem_id"],
                item_data.get("event_type", ""),
                item_data.get("semantic_desc", ""),
                item_data.get("funnel_id", ""),
                item_data.get("importance", 0.95),
                source="direct",
                safety_label=item_data.get("safety_label", "关键经验")
            )
            responses.append(response)
        
        print(f"[{self.module_id}] 直达写入: {sum(1 for r in responses if r.success)}/{len(direct_items)}")
        return responses
    
    def _write_item(self, mem_id: str, event_type: str, semantic_desc: str,
                    funnel_id: str, importance: float, source: str,
                    safety_label: str = "") -> L5WriteResponse:
        # 重复写入拒绝
        if mem_id in self._items:
            self._reject_count += 1
            return L5WriteResponse(False, mem_id, error_code="DUPLICATE")
        
        # 重要度下限
        if importance < self.MIN_IMPORTANCE_FOR_L5:
            self._reject_count += 1
            return L5WriteResponse(False, mem_id, error_code="IMPORTANCE_TOO_LOW")
        
        # 容量检查
        if len(self._items) >= self.max_items:
            self._reject_count += 1
            return L5WriteResponse(False, mem_id, error_code="CAPACITY_FULL")
        
        now = time.time()
        item = L5MemItem(
            mem_id=mem_id, event_type=event_type, semantic_desc=semantic_desc,
            funnel_id=funnel_id, importance=importance,
            create_time=now, last_access_time=now,
            source_path=source, safety_label=safety_label,
            permanent=True,
            lock_level=3 if safety_label == "安全底线" else (2 if safety_label == "核心偏好" else 1)
        )
        
        self._items[mem_id] = item
        self._write_count += 1
        
        # 触发安全锁定和只读管控信号(生产环境通过总线发送)
        print(f"[{self.module_id}] 触发安全锁定: {mem_id}, 级别={item.lock_level}")
        print(f"[{self.module_id}] 触发只读管控: {mem_id}")
        
        return L5WriteResponse(True, mem_id, "created")
    
    # ========== 触发信号 ==========
    def get_safety_lock_triggers(self, mem_id: str) -> Optional[SafetyLockTrigger]:
        """获取安全锁定触发信号 → 16号"""
        if mem_id not in self._items:
            return None
        item = self._items[mem_id]
        return SafetyLockTrigger(mem_id=mem_id, safety_label=item.safety_label, lock_level=item.lock_level)
    
    def get_readonly_triggers(self, mem_id: str) -> Optional[ReadOnlyTrigger]:
        """获取只读管控触发信号 → 17号"""
        if mem_id not in self._items:
            return None
        item = self._items[mem_id]
        return ReadOnlyTrigger(mem_id=mem_id, source_path=item.source_path)
    
    # ========== 状态查询 ==========
    def get_item(self, mem_id: str) -> Optional[L5MemItem]:
        return self._items.get(mem_id)
    
    def get_item_count(self) -> int:
        return len(self._items)
    
    def get_storage_report(self) -> Dict[str, Any]:
        return {
            "total_items": len(self._items),
            "capacity": self.max_items,
            "write_count": self._write_count,
            "reject_count": self._reject_count
        }
    
    def get_statistics(self) -> Dict[str, Any]:
        return self.get_storage_report()


# ==================== 单元测试 ====================
if __name__ == "__main__":
    print("=" * 60)
    print("模块 15 - L5_Storage 单元测试")
    print("=" * 60)
    
    passed = 0
    failed = 0
    
    # TC15-01: 正常晋升写入
    print("\n[TC15-01] L4→L5晋升写入")
    try:
        storage = L5_Storage()
        responses = storage.receive_from_transfer([
            {"mem_id": "mem_promo", "event_type": "技能学习", "semantic_desc": "关键技能",
             "funnel_id": "funnel_1", "importance": 0.9, "source_layer": "L4"}
        ])
        assert responses[0].success, "应写入成功"
        assert storage.get_item_count() == 1
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC15-02: 直达写入
    print("\n[TC15-02] 18号高显著性直达写入")
    try:
        storage = L5_Storage()
        responses = storage.receive_direct([
            {"mem_id": "mem_direct", "event_type": "安全威胁", "semantic_desc": "紧急事件",
             "funnel_id": "funnel_1", "importance": 0.98, "safety_label": "安全底线"}
        ])
        assert responses[0].success, "直达应成功"
        assert storage._items["mem_direct"].lock_level == 3, "安全底线路标级别应为3"
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC15-03: 重复写入拒绝
    print("\n[TC15-03] 重复MemID写入拒绝")
    try:
        storage = L5_Storage()
        storage.receive_from_transfer([
            {"mem_id": "mem_dup", "event_type": "重要交互", "semantic_desc": "测试",
             "funnel_id": "funnel_1", "importance": 0.9, "source_layer": "L4"}
        ])
        responses = storage.receive_from_transfer([
            {"mem_id": "mem_dup", "event_type": "重要交互", "semantic_desc": "测试2",
             "funnel_id": "funnel_1", "importance": 0.95, "source_layer": "L4"}
        ])
        assert not responses[0].success, "应拒绝"
        assert responses[0].error_code == "DUPLICATE"
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC15-04: 容量满
    print("\n[TC15-04] L5容量满拒绝")
    try:
        storage = L5_Storage(max_items=2)
        for i in range(3):
            responses = storage.receive_from_transfer([
                {"mem_id": f"mem_{i}", "event_type": "重要交互", "semantic_desc": f"事件{i}",
                 "funnel_id": "funnel", "importance": 0.9, "source_layer": "L4"}
            ])
            if i < 2:
                assert responses[0].success
            else:
                assert not responses[0].success and responses[0].error_code == "CAPACITY_FULL"
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC15-05: 安全锁定触发
    print("\n[TC15-05] 安全底线条目触发锁定")
    try:
        storage = L5_Storage()
        storage.receive_direct([
            {"mem_id": "mem_safe", "event_type": "安全威胁", "semantic_desc": "安全事件",
             "funnel_id": "funnel", "importance": 0.98, "safety_label": "安全底线"}
        ])
        trigger = storage.get_safety_lock_triggers("mem_safe")
        assert trigger is not None and trigger.lock_level == 3
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC15-06: 来源层非法
    print("\n[TC15-06] 来源层非L4时拒绝")
    try:
        storage = L5_Storage()
        responses = storage.receive_from_transfer([
            {"mem_id": "mem_bad", "event_type": "常规任务", "semantic_desc": "来源错误",
             "funnel_id": "funnel", "importance": 0.9, "source_layer": "L2"}
        ])
        assert not responses[0].success and responses[0].error_code == "INVALID_SOURCE_LAYER"
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    print(f"\n测试结果: {passed} PASS, {failed} FAIL")