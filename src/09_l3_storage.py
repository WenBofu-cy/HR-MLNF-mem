#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
模块编号: 09
模块名称: L3_Storage（中期习惯记忆存储池）
所属分区: 二、五层记忆分层存储集群 · L3 中期层
核心职责: 沉淀重要但非核心的经验，形成稳定行为习惯雏形，支撑意义标签绑定与相似记忆归并

依赖模块: 02(目标漏斗ID), 27(层级搬运写入), 11(归并结果回执)
被依赖模块: 10(意义标签绑定源), 11(相似归并数据源), 27(晋升搬运源)
"""

from typing import Dict, List, Optional, Any
from dataclasses import dataclass, field
from enum import Enum
import time


# ==================== 枚举定义 ====================

class MemItemStatus(Enum):
    """记忆条目状态"""
    ACTIVE = "active"
    PENDING_PROMOTION = "pending_promotion"
    PENDING_TAG_BIND = "pending_tag_bind"   # 标签待绑定
    ARCHIVED = "archived"


# ==================== 数据结构 ====================

@dataclass
class L3MemItem:
    """
    L3层记忆条目
    """
    mem_id: str
    event_type: str
    semantic_desc: str
    funnel_id: str
    importance: float
    create_time: float = field(default_factory=time.time)
    last_access_time: float = field(default_factory=time.time)
    access_count: int = 0
    source_layer: str = "L2"
    status: MemItemStatus = MemItemStatus.PENDING_TAG_BIND
    scene_tags: List[str] = field(default_factory=list)
    bound_tags: List[str] = field(default_factory=list)  # 已绑定的意义标签
    # 晋升追踪
    promotion_retry_count: int = 0
    max_promotion_retries: int = 3


@dataclass
class L3WriteRequest:
    """L3写入请求"""
    mem_id: str
    event_type: str
    semantic_desc: str
    funnel_id: str
    importance: float
    source: str = "transfer"        # transfer / merge
    source_layer: str = "L2"
    scene_tags: List[str] = field(default_factory=list)
    timestamp: float = field(default_factory=time.time)


@dataclass
class L3WriteResponse:
    """L3写入响应"""
    success: bool
    mem_id: str
    action: str = "created"         # created / updated / merged
    error_code: Optional[str] = None


@dataclass
class MergeResultReceipt:
    """归并结果回执 (来自11号模块)"""
    original_ids: List[str]
    merged_item: Dict[str, Any]
    success: bool


# ==================== 主类定义 ====================

class L3_Storage:
    """
    L3 中期习惯记忆存储池
    
    负责:
    1. 接收来自L2的晋升条目并写入
    2. 推送待绑定标签条目至10号模块
    3. 推送归并数据源至11号模块
    4. 处理来自11号的归并结果
    5. 管理晋升候选列表
    """
    
    # 默认容量限制
    DEFAULT_MAX_ITEMS = 600
    # 容量告警阈值
    CAPACITY_WARNING_RATIO = 0.85
    
    # 晋升阈值(时间+重要度) - 默认值
    PROMOTION_TIME_THRESHOLD = 86400    # 24小时
    PROMOTION_IMPORTANCE_THRESHOLD = 0.55
    
    def __init__(self, max_items: int = DEFAULT_MAX_ITEMS):
        """
        初始化L3存储池
        
        Args:
            max_items: 最大容量
        """
        self.module_id = "09"
        self.module_name = "L3_Storage"
        
        self.max_items = max_items
        
        # 主存储池: mem_id -> L3MemItem
        self._items: Dict[str, L3MemItem] = {}
        
        # 待绑定标签的条目队列 (推送给10号)
        self._pending_tag_bind: List[str] = []
        
        # 统计信息
        self._write_count = 0
        self._hit_count = 0
        self._miss_count = 0
        
        print(f"[{self.module_id}] L3存储池初始化完成, 最大容量={self.max_items}")
    
    # ========== 写入流程 ==========
    
    def receive_from_transfer(self, transfer_items: List[Dict[str, Any]]) -> List[L3WriteResponse]:
        """
        接收来自27号模块的层级搬运条目 (L2→L3)
        
        Args:
            transfer_items: 搬运条目列表
            
        Returns:
            写入响应列表
        """
        responses = []
        
        for item_data in transfer_items:
            source_layer = item_data.get("source_layer", "L2")
            if source_layer != "L2":
                responses.append(L3WriteResponse(
                    success=False,
                    mem_id=item_data.get("mem_id", "unknown"),
                    error_code="INVALID_SOURCE_LAYER"
                ))
                continue
            
            response = self._write_item(
                mem_id=item_data["mem_id"],
                event_type=item_data.get("event_type", "常规任务"),
                semantic_desc=item_data.get("semantic_desc", ""),
                funnel_id=item_data.get("funnel_id", "default"),
                importance=item_data.get("importance", 0.3),
                source="transfer",
                scene_tags=item_data.get("scene_tags", [])
            )
            responses.append(response)
        
        promoted = sum(1 for r in responses if r.success)
        print(f"[{self.module_id}] 搬运写入完成: {promoted}/{len(transfer_items)} 成功")
        
        return responses
    
    def apply_merge_receipt(self, receipt: MergeResultReceipt) -> None:
        """
        应用来自11号模块的归并结果
        
        处理逻辑:
        1. 移除被合并的旧条目
        2. 写入合并后的新条目 (或更新已有条目)
        
        Args:
            receipt: 归并结果回执
        """
        if not receipt.success:
            print(f"[{self.module_id}] 归并失败: ids={receipt.original_ids}")
            return
        
        # 移除被合并的源条目
        for old_id in receipt.original_ids:
            if old_id in self._items:
                del self._items[old_id]
                print(f"[{self.module_id}] 移除被合并条目: {old_id}")
        
        # 写入合并后的条目
        merged_data = receipt.merged_item
        response = self._write_item(
            mem_id=merged_data.get("mem_id", f"merged_{int(time.time())}"),
            event_type=merged_data.get("event_type", "常规任务"),
            semantic_desc=merged_data.get("semantic_desc", ""),
            funnel_id=merged_data.get("funnel_id", "default"),
            importance=merged_data.get("importance", 0.5),
            source="merge",
            scene_tags=merged_data.get("scene_tags", [])
        )
        
        if response.success:
            print(f"[{self.module_id}] 归并条目写入成功: {response.mem_id}")
        else:
            print(f"[{self.module_id}] 归并条目写入失败: {response.error_code}")
    
    def _write_item(
        self,
        mem_id: str,
        event_type: str,
        semantic_desc: str,
        funnel_id: str,
        importance: float,
        source: str = "transfer",
        scene_tags: List[str] = None
    ) -> L3WriteResponse:
        """
        写入单条条目
        
        Args:
            mem_id: 记忆ID
            event_type: 事件类型
            semantic_desc: 语义描述
            funnel_id: 漏斗ID
            importance: 重要度
            source: 写入来源
            scene_tags: 场景标签
            
        Returns:
            写入响应
        """
        # 检查是否重复写入
        if mem_id in self._items:
            existing = self._items[mem_id]
            existing.access_count += 1
            existing.last_access_time = time.time()
            existing.importance = max(existing.importance, importance)
            if scene_tags:
                existing.scene_tags = list(set(existing.scene_tags + scene_tags))
            
            return L3WriteResponse(
                success=True, mem_id=mem_id, action="updated"
            )
        
        # 容量检查与淘汰
        if len(self._items) >= self.max_items:
            self._evict_low_value()
        
        # 创建新条目
        now = time.time()
        item = L3MemItem(
            mem_id=mem_id,
            event_type=event_type,
            semantic_desc=semantic_desc,
            funnel_id=funnel_id,
            importance=importance,
            create_time=now,
            last_access_time=now,
            access_count=0,
            source_layer="L2",
            status=MemItemStatus.PENDING_TAG_BIND,
            scene_tags=scene_tags or []
        )
        
        self._items[mem_id] = item
        self._write_count += 1
        
        # 加入待绑定标签队列
        if item.status == MemItemStatus.PENDING_TAG_BIND:
            self._pending_tag_bind.append(mem_id)
        
        return L3WriteResponse(
            success=True, mem_id=mem_id, action="created"
        )
    
    def _evict_low_value(self) -> None:
        """淘汰低价值条目 (低重要度且低热度)"""
        if not self._items:
            return
        
        # 选择重要度最低的条目淘汰
        sorted_items = sorted(
            self._items.items(),
            key=lambda kv: (kv[1].importance, kv[1].access_count)
        )
        
        evict_id = sorted_items[0][0]
        print(f"[{self.module_id}] 容量满, 淘汰低价值条目: {evict_id}, "
              f"I={self._items[evict_id].importance:.2f}")
        del self._items[evict_id]
    
    # ========== 数据输出 ==========
    
    def get_pending_tag_bind_items(self) -> List[Dict[str, Any]]:
        """
        获取待绑定标签的条目列表 (推送给模块10)
        
        Returns:
            条目列表 (含mem_id和semantic_desc)
        """
        pending = []
        for mem_id in self._pending_tag_bind:
            if mem_id in self._items:
                item = self._items[mem_id]
                pending.append({
                    "mem_id": item.mem_id,
                    "semantic_desc": item.semantic_desc,
                    "event_type": item.event_type,
                    "funnel_id": item.funnel_id,
                    "importance": item.importance
                })
        
        # 清空待处理队列 (已推送)
        self._pending_tag_bind.clear()
        
        if pending:
            print(f"[{self.module_id}] 推送待绑定标签条目: {len(pending)}条")
        
        return pending
    
    def get_merge_data_source(self) -> List[Dict[str, Any]]:
        """
        获取归并数据源 (周期性推送至模块11, 每10秒)
        
        Returns:
            所有活跃条目的基本信息
        """
        return [
            {
                "mem_id": item.mem_id,
                "semantic_desc": item.semantic_desc,
                "scene_tags": item.scene_tags,
                "event_type": item.event_type,
                "funnel_id": item.funnel_id,
                "importance": item.importance
            }
            for item in self._items.values()
            if item.status in (MemItemStatus.ACTIVE, MemItemStatus.PENDING_TAG_BIND)
        ]
    
    def update_tag_bind_complete(self, mem_id: str, bound_tags: List[str]) -> None:
        """
        接收10号模块的标签绑定完成回执
        
        Args:
            mem_id: 记忆ID
            bound_tags: 绑定成功的标签列表
        """
        if mem_id in self._items:
            self._items[mem_id].bound_tags = bound_tags
            self._items[mem_id].status = MemItemStatus.ACTIVE
            print(f"[{self.module_id}] 标签绑定完成: {mem_id}, tags={bound_tags}")
    
    def get_promotion_candidates(self) -> List[str]:
        """
        获取满足L3→L4晋升条件的条目 (推送给模块27)
        
        判定条件:
        - 存储时长 >= PROMOTION_TIME_THRESHOLD
        - 重要度 >= PROMOTION_IMPORTANCE_THRESHOLD
        - 状态为 ACTIVE
        
        Returns:
            晋升候选MemID列表
        """
        candidates = []
        now = time.time()
        
        for mem_id, item in self._items.items():
            if item.status != MemItemStatus.ACTIVE:
                continue
            
            age = now - item.create_time
            if age >= self.PROMOTION_TIME_THRESHOLD and \
               item.importance >= self.PROMOTION_IMPORTANCE_THRESHOLD:
                candidates.append(mem_id)
                item.status = MemItemStatus.PENDING_PROMOTION
        
        if candidates:
            print(f"[{self.module_id}] 发现 {len(candidates)} 个L3→L4晋升候选")
        
        return candidates
    
    # ========== 状态查询 ==========
    
    def get_item_count(self) -> int:
        """获取当前条目数"""
        return len(self._items)
    
    def get_active_count(self) -> int:
        """获取活跃条目数"""
        return sum(
            1 for item in self._items.values()
            if item.status == MemItemStatus.ACTIVE
        )
    
    def is_near_capacity(self) -> bool:
        """检查是否接近容量上限"""
        return len(self._items) >= self.max_items * self.CAPACITY_WARNING_RATIO
    
    def get_statistics(self) -> Dict[str, Any]:
        """获取统计信息"""
        return {
            "total_items": len(self._items),
            "active_items": self.get_active_count(),
            "pending_tag_bind": len(self._pending_tag_bind),
            "write_count": self._write_count,
            "capacity_usage": len(self._items) / max(1, self.max_items)
        }


# ==================== 单元测试 ====================

if __name__ == "__main__":
    print("=" * 60)
    print("模块 09 - L3_Storage 单元测试")
    print("=" * 60)
    
    passed = 0
    failed = 0
    
    # --- TC09-01: 搬运写入成功 ---
    print("\n[TC09-01] 27号推送L2→L3晋升条目(含2条)")
    try:
        storage = L3_Storage()
        transfer_items = [
            {"mem_id": "mem_a", "event_type": "重要交互", "semantic_desc": "用户偏好温度",
             "funnel_id": "funnel_1", "importance": 0.6, "source_layer": "L2"},
            {"mem_id": "mem_b", "event_type": "技能学习", "semantic_desc": "学会擦桌子",
             "funnel_id": "funnel_2", "importance": 0.7, "source_layer": "L2"},
        ]
        responses = storage.receive_from_transfer(transfer_items)
        assert len(responses) == 2, "应有2个响应"
        assert all(r.success for r in responses), "全部应成功"
        assert storage.get_item_count() == 2, "应有2条"
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # --- TC09-02: 推送待绑定标签条目 ---
    print("\n[TC09-02] 新条目写入后即时推送至10号")
    try:
        storage = L3_Storage()
        transfer_items = [
            {"mem_id": "mem_tag", "event_type": "重要交互", "semantic_desc": "用户偏好",
             "funnel_id": "funnel_1", "importance": 0.6, "source_layer": "L2"}
        ]
        storage.receive_from_transfer(transfer_items)
        
        pending = storage.get_pending_tag_bind_items()
        assert len(pending) == 1, "应有1条待绑定标签条目"
        assert pending[0]["mem_id"] == "mem_tag", "条目ID应一致"
        # 再次查询应为空(已清空队列)
        pending2 = storage.get_pending_tag_bind_items()
        assert len(pending2) == 0, "队列应为空"
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # --- TC09-03: 归并结果回执处理 ---
    print("\n[TC09-03] 11号返回归并结果, 更新存储池")
    try:
        storage = L3_Storage()
        # 先写入两条条目
        transfer_items = [
            {"mem_id": "mem_x", "event_type": "常规任务", "semantic_desc": "事件X",
             "funnel_id": "funnel_1", "importance": 0.5, "source_layer": "L2"},
            {"mem_id": "mem_y", "event_type": "常规任务", "semantic_desc": "事件Y",
             "funnel_id": "funnel_1", "importance": 0.5, "source_layer": "L2"},
        ]
        storage.receive_from_transfer(transfer_items)
        assert storage.get_item_count() == 2, "应有2条"
        
        # 模拟归并回执
        receipt = MergeResultReceipt(
            original_ids=["mem_x", "mem_y"],
            merged_item={
                "mem_id": "mem_merged",
                "event_type": "常规任务",
                "semantic_desc": "事件XY合并",
                "funnel_id": "funnel_1",
                "importance": 0.6,
                "scene_tags": ["测试"]
            },
            success=True
        )
        storage.apply_merge_receipt(receipt)
        assert "mem_x" not in storage._items, "旧条目X应被移除"
        assert "mem_y" not in storage._items, "旧条目Y应被移除"
        assert "mem_merged" in storage._items, "新条目应存在"
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # --- TC09-04: 标签绑定完成回执 ---
    print("\n[TC09-04] 10号标签绑定完成回执")
    try:
        storage = L3_Storage()
        transfer_items = [
            {"mem_id": "mem_bind", "event_type": "重要交互", "semantic_desc": "测试",
             "funnel_id": "funnel_1", "importance": 0.6, "source_layer": "L2"}
        ]
        storage.receive_from_transfer(transfer_items)
        
        storage.update_tag_bind_complete("mem_bind", ["安全底线", "重要偏好"])
        assert storage._items["mem_bind"].status == MemItemStatus.ACTIVE, "状态应为ACTIVE"
        assert storage._items["mem_bind"].bound_tags == ["安全底线", "重要偏好"], "标签应绑定"
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # --- TC09-05: 来源层非法拒绝 ---
    print("\n[TC09-05] 搬运条目来源层非L2时拒绝")
    try:
        storage = L3_Storage()
        transfer_items = [
            {"mem_id": "mem_bad", "event_type": "常规任务", "semantic_desc": "来源错误",
             "funnel_id": "funnel", "importance": 0.5, "source_layer": "L4"}
        ]
        responses = storage.receive_from_transfer(transfer_items)
        assert not responses[0].success, "应拒绝"
        assert responses[0].error_code == "INVALID_SOURCE_LAYER", "应为来源层错误"
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # --- TC09-06: 容量满时淘汰低重要度条目 ---
    print("\n[TC09-06] L3存储池容量>85%, 淘汰低重要度条目")
    try:
        storage = L3_Storage(max_items=3)
        
        # 填满
        for i in range(3):
            transfer = [
                {"mem_id": f"mem_{i}", "event_type": "常规任务", "semantic_desc": f"事件{i}",
                 "funnel_id": "funnel", "importance": 0.4 + i*0.1, "source_layer": "L2"}
            ]
            storage.receive_from_transfer(transfer)
        
        assert storage.get_item_count() == 3, "应已满"
        
        # 第4次写入(3条中重要性最低为0.4)，应触发淘汰
        transfer_new = [
            {"mem_id": "mem_new", "event_type": "重要交互", "semantic_desc": "新事件",
             "funnel_id": "funnel", "importance": 0.8, "source_layer": "L2"}
        ]
        responses = storage.receive_from_transfer(transfer_new)
        assert responses[0].success, "新写入应成功"
        assert storage.get_item_count() == 3, "总数应仍为3"
        # 最低重要度0.4的条目应被淘汰
        assert "mem_0" not in storage._items, "低重要度条目应被淘汰"
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # --- TC09-07: 生成归并数据源 ---
    print("\n[TC09-07] 周期性推送归并数据源至11号")
    try:
        storage = L3_Storage()
        transfer_items = [
            {"mem_id": "mem_src", "event_type": "常规任务", "semantic_desc": "归并测试",
             "funnel_id": "funnel_1", "importance": 0.5, "source_layer": "L2"}
        ]
        storage.receive_from_transfer(transfer_items)
        
        merge_data = storage.get_merge_data_source()
        assert len(merge_data) == 1, "应有1条数据"
        assert merge_data[0]["mem_id"] == "mem_src", "ID应一致"
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # --- TC09-08: 晋升候选检测 ---
    print("\n[TC09-08] 条目满足L3→L4晋升条件")
    try:
        storage = L3_Storage()
        storage.PROMOTION_TIME_THRESHOLD = 0
        
        transfer_items = [
            {"mem_id": "mem_prom", "event_type": "重要交互", "semantic_desc": "测试晋升",
             "funnel_id": "funnel", "importance": 0.7, "source_layer": "L2"}
        ]
        storage.receive_from_transfer(transfer_items)
        # 手动标记为ACTIVE (模拟标签绑定完成)
        storage.update_tag_bind_complete("mem_prom", ["重要偏好"])
        
        candidates = storage.get_promotion_candidates()
        assert len(candidates) == 1, "应检测到1个晋升候选"
        assert candidates[0] == "mem_prom", "晋升候选ID应一致"
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # --- 测试结果汇总 ---
    print("\n" + "=" * 60)
    print(f"测试结果: {passed} PASS, {failed} FAIL")
    print("=" * 60)