#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
模块编号: 12
模块名称: L4_Storage（长期技能&关键经验存储池）
所属分区: 二、五层记忆分层存储集群 · L4 长期层
核心职责: 固化关键经验与跨场景技能，支撑跨场景能力迁移，是长期记忆的核心存储层

依赖模块: 02(目标漏斗ID), 27(层级搬运写入), 13(强化结果回执), 14(抽象提炼结果)
被依赖模块: 13(强化数据源), 14(抽象提炼数据源), 27(晋升搬运源), 44(检索目标)
"""

from typing import Dict, List, Optional, Any
from dataclasses import dataclass, field
from enum import Enum
import time


# ==================== 数据结构 ====================

@dataclass
class L4MemItem:
    """L4层记忆条目"""
    mem_id: str
    event_type: str
    semantic_desc: str
    funnel_id: str
    importance: float
    create_time: float = field(default_factory=time.time)
    last_access_time: float = field(default_factory=time.time)
    access_count: int = 0
    source_layer: str = "L3"
    status: str = "active"              # active / pending_promotion
    scene_tags: List[str] = field(default_factory=list)
    bound_tags: List[str] = field(default_factory=list)
    abstract_ref_id: Optional[str] = None   # 关联的抽象知识条目ID


@dataclass
class L4WriteRequest:
    """L4写入请求"""
    mem_id: str
    event_type: str
    semantic_desc: str
    funnel_id: str
    importance: float
    source: str = "transfer"
    source_layer: str = "L3"
    scene_tags: List[str] = field(default_factory=list)
    timestamp: float = field(default_factory=time.time)


@dataclass
class L4WriteResponse:
    """L4写入响应"""
    success: bool
    mem_id: str
    action: str = "created"
    error_code: Optional[str] = None


@dataclass
class ReinforceResult:
    """强化结果回执"""
    mem_id: str
    new_weight: float
    success: bool


# ==================== 主类定义 ====================

class L4_Storage:
    """
    L4 长期技能与关键经验存储池
    
    负责:
    1. 接收L3→L4晋升条目并写入
    2. 推送强化数据源至13号模块
    3. 推送抽象提炼数据源至14号模块
    4. 接收强化结果和抽象提炼结果
    5. 管理L4→L5晋升候选
    """
    
    # 默认容量
    DEFAULT_MAX_ITEMS = 180
    CAPACITY_WARNING_RATIO = 0.80
    
    # 晋升阈值
    PROMOTION_TIME_THRESHOLD = 604800    # 7天
    PROMOTION_IMPORTANCE_THRESHOLD = 0.85
    
    def __init__(self, max_items: int = DEFAULT_MAX_ITEMS):
        self.module_id = "12"
        self.module_name = "L4_Storage"
        self.max_items = max_items
        
        self._items: Dict[str, L4MemItem] = {}
        self._write_count = 0
        self._hit_count = 0
        
        print(f"[{self.module_id}] L4存储池初始化完成, 最大容量={self.max_items}")
    
    # ========== 写入 ==========
    def receive_from_transfer(self, transfer_items: List[Dict[str, Any]]) -> List[L4WriteResponse]:
        responses = []
        for item_data in transfer_items:
            if item_data.get("source_layer", "L3") != "L3":
                responses.append(L4WriteResponse(False, item_data.get("mem_id", "unknown"), error_code="INVALID_SOURCE_LAYER"))
                continue
            
            response = self._write_item(
                mem_id=item_data["mem_id"],
                event_type=item_data.get("event_type", "常规任务"),
                semantic_desc=item_data.get("semantic_desc", ""),
                funnel_id=item_data.get("funnel_id", "default"),
                importance=item_data.get("importance", 0.6),
                source="transfer",
                scene_tags=item_data.get("scene_tags", [])
            )
            responses.append(response)
        
        print(f"[{self.module_id}] 搬运写入: {sum(1 for r in responses if r.success)}/{len(transfer_items)} 成功")
        return responses
    
    def _write_item(self, mem_id: str, event_type: str, semantic_desc: str,
                    funnel_id: str, importance: float, source: str,
                    scene_tags: List[str] = None) -> L4WriteResponse:
        if mem_id in self._items:
            existing = self._items[mem_id]
            existing.access_count += 1
            existing.last_access_time = time.time()
            existing.importance = max(existing.importance, importance)
            return L4WriteResponse(True, mem_id, "updated")
        
        if len(self._items) >= self.max_items:
            self._evict_low_value()
        
        now = time.time()
        item = L4MemItem(
            mem_id=mem_id, event_type=event_type, semantic_desc=semantic_desc,
            funnel_id=funnel_id, importance=importance,
            create_time=now, last_access_time=now,
            scene_tags=scene_tags or []
        )
        self._items[mem_id] = item
        self._write_count += 1
        return L4WriteResponse(True, mem_id, "created")
    
    def _evict_low_value(self):
        if not self._items:
            return
        sorted_items = sorted(self._items.items(),
                             key=lambda kv: (kv[1].importance, kv[1].access_count))
        evict_id = sorted_items[0][0]
        print(f"[{self.module_id}] 淘汰: {evict_id}")
        del self._items[evict_id]
    
    # ========== 强化与抽象 ==========
    def get_reinforce_data(self) -> List[Dict[str, Any]]:
        """获取强化数据源 → 13号"""
        return [{"mem_id": item.mem_id, "current_weight": item.importance,
                 "access_count": item.access_count}
                for item in self._items.values() if item.status == "active"]
    
    def apply_reinforce_result(self, result: ReinforceResult):
        if result.success and result.mem_id in self._items:
            self._items[result.mem_id].importance = result.new_weight
    
    def get_abstract_data(self) -> List[Dict[str, Any]]:
        """获取抽象提炼数据源 → 14号"""
        return [{"mem_id": item.mem_id, "semantic_desc": item.semantic_desc,
                 "scene_tags": item.scene_tags, "event_type": item.event_type,
                 "importance": item.importance}
                for item in self._items.values() if item.status == "active"]
    
    def apply_abstract_results(self, abstract_rules: List[Dict[str, Any]]):
        """应用14号返回的抽象提炼结果"""
        for rule in abstract_rules:
            print(f"[{self.module_id}] 接收抽象规则: {rule.get('mem_id', 'unknown')}")
            # 实际环境中会存储或更新关联条目
    
    def get_promotion_candidates(self) -> List[str]:
        """L4→L5晋升候选"""
        candidates = []
        now = time.time()
        for mem_id, item in self._items.items():
            if item.status != "active":
                continue
            if (now - item.create_time) >= self.PROMOTION_TIME_THRESHOLD and \
               item.importance >= self.PROMOTION_IMPORTANCE_THRESHOLD:
                candidates.append(mem_id)
                item.status = "pending_promotion"
        return candidates
    
    def get_item_count(self) -> int:
        return len(self._items)
    
    def get_active_count(self) -> int:
        return sum(1 for item in self._items.values() if item.status == "active")
    
    def is_near_capacity(self) -> bool:
        return len(self._items) >= self.max_items * self.CAPACITY_WARNING_RATIO
    
    def get_statistics(self) -> Dict[str, Any]:
        return {
            "total_items": len(self._items),
            "active_items": self.get_active_count(),
            "write_count": self._write_count,
            "capacity_usage": len(self._items) / max(1, self.max_items)
        }


# ==================== 单元测试 ====================
if __name__ == "__main__":
    print("=" * 60)
    print("模块 12 - L4_Storage 单元测试")
    print("=" * 60)
    
    passed = 0
    failed = 0
    
    try:
        storage = L4_Storage()
        transfer = [
            {"mem_id": "mem_a", "event_type": "技能学习", "semantic_desc": "修水管",
             "funnel_id": "funnel_1", "importance": 0.6, "source_layer": "L3"},
            {"mem_id": "mem_b", "event_type": "重要交互", "semantic_desc": "用户偏好",
             "funnel_id": "funnel_2", "importance": 0.7, "source_layer": "L3"},
        ]
        responses = storage.receive_from_transfer(transfer)
        assert len(responses) == 2 and all(r.success for r in responses), "应全部成功"
        assert storage.get_item_count() == 2
        print("   ✅ PASS: 写入成功")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    try:
        storage = L4_Storage()
        storage.receive_from_transfer([
            {"mem_id": "mem_x", "event_type": "常规任务", "semantic_desc": "测试",
             "funnel_id": "funnel", "importance": 0.5, "source_layer": "L3"}
        ])
        rein_data = storage.get_reinforce_data()
        assert len(rein_data) == 1 and "current_weight" in rein_data[0]
        print("   ✅ PASS: 强化数据")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    print(f"\n测试结果: {passed} PASS, {failed} FAIL")