#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
模块编号: 06
模块名称: L2_Storage（近期高频记忆存储池）
所属分区: 二、五层记忆分层存储集群 · L2 近期层
核心职责: 存储近期高频访问的经验，支持快速检索与行为回溯

依赖模块: 05（保留条目输入），27（层级搬运写入）
被依赖模块: 07（时间阈值判定源），08（热度统计源），27（晋升搬运源）
"""

from typing import Dict, List, Optional, Any, Tuple
from dataclasses import dataclass, field
from enum import Enum
import time
import math


# ==================== 枚举定义 ====================

class MemItemStatus(Enum):
    """记忆条目状态"""
    ACTIVE = "active"
    PENDING_PROMOTION = "pending_promotion"
    ARCHIVED = "archived"


class WriteSource(Enum):
    """写入来源"""
    FILTER_KEEP = "filter_keep"       # 来自05号保留
    LAYER_TRANSFER = "layer_transfer" # 来自27号搬运


# ==================== 数据结构 ====================

@dataclass
class L2MemItem:
    """
    L2层记忆条目
    """
    mem_id: str
    event_type: str
    semantic_desc: str
    funnel_id: str
    importance: float
    create_time: float = field(default_factory=time.time)
    last_access_time: float = field(default_factory=time.time)
    access_count: int = 0
    source_layer: str = "L1"
    status: MemItemStatus = MemItemStatus.ACTIVE
    scene_tags: List[str] = field(default_factory=list)


@dataclass
class L2WriteRequest:
    """L2写入请求"""
    mem_id: str
    event_type: str
    semantic_desc: str
    funnel_id: str
    importance: float
    source: WriteSource
    source_layer: str = "L1"
    scene_tags: List[str] = field(default_factory=list)
    timestamp: float = field(default_factory=time.time)


@dataclass
class L2WriteResponse:
    """L2写入响应"""
    success: bool
    mem_id: str
    action: str = "created"           # created / updated / merged
    error_code: Optional[str] = None


@dataclass
class L2QueryRequest:
    """L2查询请求"""
    query_type: str = "semantic"      # semantic / exact / hybrid
    keywords: List[str] = field(default_factory=list)
    funnel_ids: List[str] = field(default_factory=list)
    event_types: List[str] = field(default_factory=list)
    importance_min: float = 0.0
    importance_max: float = 1.0
    max_results: int = 50
    timestamp: float = field(default_factory=time.time)


@dataclass
class L2QueryResult:
    """L2查询结果"""
    items: List[L2MemItem]
    total_matches: int
    query_time_ms: float


@dataclass
class L2TimeData:
    """时间阈值判定数据 (推送给07号)"""
    mem_id: str
    create_time: float
    current_layer: str = "L2"


# ==================== 主类定义 ====================

class L2_Storage:
    """
    L2 近期高频记忆存储池
    
    负责:
    1. 存储近期高频访问的经验条目
    2. 处理来自05号的保留条目和27号的层级搬运
    3. 提供时间数据给07号、热度数据给08号
    4. 处理查询请求，检测晋升候选
    """
    
    # 默认容量限制
    DEFAULT_MAX_ITEMS = 2000
    # 容量告警阈值
    CAPACITY_WARNING_RATIO = 0.9
    
    # 晋升阈值(时间+重要度) - 默认值
    PROMOTION_TIME_THRESHOLD = 3600    # 1小时
    PROMOTION_IMPORTANCE_THRESHOLD = 0.30
    
    # 热度衰减系数(时间未达标条目热度打折)
    HEAT_DECAY_RATE = 0.9
    
    def __init__(self, max_items: int = DEFAULT_MAX_ITEMS):
        """
        初始化L2存储池
        
        Args:
            max_items: 最大容量
        """
        self.module_id = "06"
        self.module_name = "L2_Storage"
        
        self.max_items = max_items
        
        # 主存储池: mem_id -> L2MemItem
        self._items: Dict[str, L2MemItem] = {}
        
        # 热度排名表 (由08号模块计算后回写, 此处维护本地缓存)
        self._heat_scores: Dict[str, float] = {}
        
        # 统计信息
        self._write_count = 0
        self._hit_count = 0
        self._miss_count = 0
        
        print(f"[{self.module_id}] L2存储池初始化完成, 最大容量={self.max_items}")
    
    # ========== 写入流程 ==========
    
    def receive_from_filter(self, keep_items: List[Dict[str, Any]]) -> List[L2WriteResponse]:
        """
        接收来自05号模块的保留条目
        
        核心逻辑:
        1. 逐条写入L2存储池
        2. 重复MemID执行合并更新
        3. 容量满时淘汰低热度条目
        
        Args:
            keep_items: 保留条目列表
            
        Returns:
            写入响应列表
        """
        responses = []
        
        for item_data in keep_items:
            response = self._write_item(
                mem_id=item_data["mem_id"],
                event_type=item_data.get("event_type", "常规任务"),
                semantic_desc=item_data.get("semantic_desc", ""),
                funnel_id=item_data.get("funnel_id", "default"),
                importance=item_data.get("importance", 0.3),
                source=WriteSource.FILTER_KEEP,
                scene_tags=item_data.get("scene_tags", [])
            )
            responses.append(response)
        
        kept_count = sum(1 for r in responses if r.success)
        print(f"[{self.module_id}] 批量写入完成: {kept_count}/{len(keep_items)} 成功")
        
        return responses
    
    def receive_from_transfer(self, transfer_items: List[Dict[str, Any]]) -> List[L2WriteResponse]:
        """
        接收来自27号模块的层级搬运条目 (L1→L2)
        
        Args:
            transfer_items: 搬运条目列表
            
        Returns:
            写入响应列表
        """
        responses = []
        
        for item_data in transfer_items:
            # 验证来源层
            source_layer = item_data.get("source_layer", "L1")
            if source_layer != "L1":
                responses.append(L2WriteResponse(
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
                source=WriteSource.LAYER_TRANSFER,
                scene_tags=item_data.get("scene_tags", [])
            )
            responses.append(response)
        
        print(f"[{self.module_id}] 搬运写入完成: {sum(1 for r in responses if r.success)}/{len(transfer_items)} 成功")
        
        return responses
    
    def _write_item(
        self,
        mem_id: str,
        event_type: str,
        semantic_desc: str,
        funnel_id: str,
        importance: float,
        source: WriteSource,
        scene_tags: List[str] = None
    ) -> L2WriteResponse:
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
            
            print(f"[{self.module_id}] 合并更新条目: {mem_id}")
            return L2WriteResponse(
                success=True, mem_id=mem_id, action="updated"
            )
        
        # 容量检查与淘汰
        if len(self._items) >= self.max_items:
            self._evict_coldest_item()
        
        # 创建新条目
        now = time.time()
        item = L2MemItem(
            mem_id=mem_id,
            event_type=event_type,
            semantic_desc=semantic_desc,
            funnel_id=funnel_id,
            importance=importance,
            create_time=now,
            last_access_time=now,
            access_count=0,
            source_layer="L1",
            scene_tags=scene_tags or []
        )
        
        self._items[mem_id] = item
        self._write_count += 1
        
        return L2WriteResponse(
            success=True, mem_id=mem_id, action="created"
        )
    
    def _evict_coldest_item(self) -> None:
        """淘汰最低热度的条目"""
        if not self._items:
            return
        
        # 按热度分数升序排列, 淘汰最低者
        sorted_items = sorted(
            self._items.items(),
            key=lambda kv: self._heat_scores.get(kv[0], 0.0)
        )
        
        evict_id = sorted_items[0][0]
        print(f"[{self.module_id}] 容量满, 淘汰低热度条目: {evict_id}")
        del self._items[evict_id]
        if evict_id in self._heat_scores:
            del self._heat_scores[evict_id]
    
    # ========== 查询处理 ==========
    
    def handle_query(self, request: L2QueryRequest) -> L2QueryResult:
        """
        处理来自44号模块的查询请求
        
        Args:
            request: 查询请求
            
        Returns:
            查询结果
        """
        start_time = time.time()
        matches = []
        
        for item in self._items.values():
            if item.status != MemItemStatus.ACTIVE:
                continue
            
            # 漏斗过滤
            if request.funnel_ids and item.funnel_id not in request.funnel_ids:
                continue
            
            # 事件类型过滤
            if request.event_types and item.event_type not in request.event_types:
                continue
            
            # 重要度范围过滤
            if not (request.importance_min <= item.importance <= request.importance_max):
                continue
            
            # 关键词匹配(简单子串匹配, 生产环境可替换为语义向量匹配)
            if request.keywords:
                desc_lower = item.semantic_desc.lower()
                matched = any(kw.lower() in desc_lower for kw in request.keywords)
                if not matched:
                    continue
            
            matches.append(item)
        
        # 按重要度降序 + 最近访问降序排列
        matches.sort(key=lambda x: (x.importance, x.last_access_time), reverse=True)
        
        # 截断至最大返回数
        total = len(matches)
        matches = matches[:request.max_results]
        
        elapsed = (time.time() - start_time) * 1000
        
        if total > 0:
            self._hit_count += 1
            # 更新命中条目的访问计数
            for item in matches:
                item.access_count += 1
                item.last_access_time = time.time()
        else:
            self._miss_count += 1
        
        print(f"[{self.module_id}] 查询完成: 命中{total}条, 返回{len(matches)}条, "
              f"耗时{elapsed:.1f}ms")
        
        return L2QueryResult(
            items=matches,
            total_matches=total,
            query_time_ms=elapsed
        )
    
    # ========== 数据输出 ==========
    
    def get_time_data(self) -> List[L2TimeData]:
        """
        生成时间阈值判定数据 (推送给模块07, 每5秒)
        
        Returns:
            条目ID和创建时间列表
        """
        return [
            L2TimeData(mem_id=item.mem_id, create_time=item.create_time)
            for item in self._items.values()
            if item.status == MemItemStatus.ACTIVE
        ]
    
    def get_heat_data(self) -> List[Dict[str, Any]]:
        """
        生成热度统计数据 (推送给模块08, 每5秒)
        
        Returns:
            条目的访问次数和最近访问时间
        """
        return [
            {
                "mem_id": item.mem_id,
                "access_count": item.access_count,
                "last_access_time": item.last_access_time,
                "importance": item.importance
            }
            for item in self._items.values()
            if item.status == MemItemStatus.ACTIVE
        ]
    
    def update_heat_scores(self, heat_scores: Dict[str, float]) -> None:
        """
        接收08号模块回传的热度排名数据
        
        Args:
            heat_scores: mem_id -> 热度分数
        """
        self._heat_scores.update(heat_scores)
        print(f"[{self.module_id}] 热度排名更新: {len(heat_scores)}条")
    
    def get_promotion_candidates(self) -> List[str]:
        """
        获取满足L2→L3晋升条件的条目 (推送给模块27)
        
        判定条件:
        - 存储时长 >= PROMOTION_TIME_THRESHOLD
        - 重要度 >= PROMOTION_IMPORTANCE_THRESHOLD
        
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
            print(f"[{self.module_id}] 发现 {len(candidates)} 个L2→L3晋升候选")
        
        return candidates
    
    # ========== 容量管理 ==========
    
    def is_near_capacity(self) -> bool:
        """检查是否接近容量上限"""
        return len(self._items) >= self.max_items * self.CAPACITY_WARNING_RATIO
    
    def get_item_count(self) -> int:
        """获取当前条目数"""
        return len(self._items)
    
    def get_active_count(self) -> int:
        """获取活跃条目数"""
        return sum(
            1 for item in self._items.values()
            if item.status == MemItemStatus.ACTIVE
        )
    
    # ========== 统计信息 ==========
    
    def get_statistics(self) -> Dict[str, Any]:
        """获取统计信息"""
        return {
            "total_items": len(self._items),
            "active_items": self.get_active_count(),
            "max_capacity": self.max_items,
            "write_count": self._write_count,
            "hit_count": self._hit_count,
            "miss_count": self._miss_count,
            "capacity_usage": len(self._items) / self.max_items if self.max_items > 0 else 0.0
        }


# ==================== 单元测试 ====================

if __name__ == "__main__":
    print("=" * 60)
    print("模块 06 - L2_Storage 单元测试")
    print("=" * 60)
    
    passed = 0
    failed = 0
    
    # --- TC06-01: 接收05号保留条目 ---
    print("\n[TC06-01] 05号推送保留条目列表(含3条)")
    try:
        storage = L2_Storage()
        keep_items = [
            {"mem_id": "mem_a", "event_type": "常规任务", "semantic_desc": "打开客厅灯",
             "funnel_id": "funnel_1", "importance": 0.5},
            {"mem_id": "mem_b", "event_type": "重要交互", "semantic_desc": "用户问候",
             "funnel_id": "funnel_1", "importance": 0.7},
            {"mem_id": "mem_c", "event_type": "背景感知", "semantic_desc": "温度检测",
             "funnel_id": "funnel_2", "importance": 0.3},
        ]
        responses = storage.receive_from_filter(keep_items)
        assert len(responses) == 3, "应有3个响应"
        assert all(r.success for r in responses), "全部应写入成功"
        assert storage.get_item_count() == 3, "应有3条条目"
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # --- TC06-02: 接收27号搬运条目 ---
    print("\n[TC06-02] 27号推送L1→L2晋升条目")
    try:
        storage = L2_Storage()
        transfer_items = [
            {"mem_id": "mem_x", "event_type": "技能学习", "semantic_desc": "学会擦桌子",
             "funnel_id": "funnel_3", "importance": 0.6, "source_layer": "L1"},
        ]
        responses = storage.receive_from_transfer(transfer_items)
        assert len(responses) == 1, "应有1个响应"
        assert responses[0].success, "搬运应成功"
        assert responses[0].action == "created", "应为新建"
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # --- TC06-03: 查询匹配 ---
    print("\n[TC06-03] 44号发起语义查询请求")
    try:
        storage = L2_Storage()
        # 预先写入一些条目
        keep_items = [
            {"mem_id": f"mem_{i}", "event_type": "常规任务",
             "semantic_desc": f"测试事件{i}", "funnel_id": "funnel_a",
             "importance": 0.4 + i * 0.1}
            for i in range(5)
        ]
        storage.receive_from_filter(keep_items)
        
        # 查询
        query = L2QueryRequest(
            keywords=["事件"],
            funnel_ids=["funnel_a"],
            max_results=10
        )
        result = storage.handle_query(query)
        assert result.total_matches == 5, "应匹配5条"
        assert len(result.items) <= 10, "返回数应不超过上限"
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # --- TC06-04: 查询无匹配 ---
    print("\n[TC06-04] 44号发起查询但无匹配")
    try:
        storage = L2_Storage()
        query = L2QueryRequest(keywords=["不存在的关键词"], max_results=10)
        result = storage.handle_query(query)
        assert result.total_matches == 0, "应无匹配"
        assert len(result.items) == 0, "返回列表应为空"
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # --- TC06-05: 容量满时淘汰 ---
    print("\n[TC06-05] L2存储池容量>90%, 淘汰低热度条目")
    try:
        storage = L2_Storage(max_items=3)
        
        # 填满
        for i in range(3):
            keep_items = [
                {"mem_id": f"mem_{i}", "event_type": "常规任务",
                 "semantic_desc": f"事件{i}", "funnel_id": "funnel",
                 "importance": 0.5}
            ]
            storage.receive_from_filter(keep_items)
        
        # 设置热度分数(模拟08号回传)
        storage.update_heat_scores({
            "mem_0": 0.9, "mem_1": 0.5, "mem_2": 0.2
        })
        
        assert storage.get_item_count() == 3, "当前应满3条"
        
        # 第4次写入触发淘汰
        new_items = [
            {"mem_id": "mem_new", "event_type": "重要交互",
             "semantic_desc": "新事件", "funnel_id": "funnel",
             "importance": 0.8}
        ]
        responses = storage.receive_from_filter(new_items)
        assert responses[0].success, "新写入应成功"
        assert storage.get_item_count() == 3, "总数应仍为3"
        assert "mem_2" not in storage._items, "最低热度条目应被淘汰"
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # --- TC06-06: 晋升候选检测 ---
    print("\n[TC06-06] 条目满足L2→L3晋升条件")
    try:
        storage = L2_Storage()
        storage.PROMOTION_TIME_THRESHOLD = 0   # 降低阈值便于测试
        
        keep_items = [
            {"mem_id": "mem_promo", "event_type": "重要交互",
             "semantic_desc": "测试晋升", "funnel_id": "funnel",
             "importance": 0.55}
        ]
        storage.receive_from_filter(keep_items)
        
        candidates = storage.get_promotion_candidates()
        assert len(candidates) == 1, "应检测到1个晋升候选"
        assert candidates[0] == "mem_promo", "晋升候选ID应一致"
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # --- TC06-07: 重复写入合并 ---
    print("\n[TC06-07] 重复MemID写入时合并更新")
    try:
        storage = L2_Storage()
        # 首次写入
        storage.receive_from_filter([
            {"mem_id": "mem_dup", "event_type": "常规任务",
             "semantic_desc": "原始描述", "funnel_id": "funnel",
             "importance": 0.4}
        ])
        # 重复写入
        responses = storage.receive_from_filter([
            {"mem_id": "mem_dup", "event_type": "常规任务",
             "semantic_desc": "更新描述", "funnel_id": "funnel",
             "importance": 0.6}
        ])
        assert responses[0].success, "应写入成功"
        assert responses[0].action == "updated", "应为更新操作"
        assert storage.get_item_count() == 1, "条目数应仍为1"
        assert storage._items["mem_dup"].importance == 0.6, "重要度应更新为更高值"
        assert storage._items["mem_dup"].access_count == 1, "访问计数应累加"
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # --- TC06-08: 生成时间数据 ---
    print("\n[TC06-08] 生成时间阈值判定数据")
    try:
        storage = L2_Storage()
        storage.receive_from_filter([
            {"mem_id": "mem_time", "event_type": "常规任务",
             "semantic_desc": "时间测试", "funnel_id": "funnel",
             "importance": 0.5}
        ])
        time_data = storage.get_time_data()
        assert len(time_data) == 1, "应有1条时间数据"
        assert time_data[0].mem_id == "mem_time", "ID应一致"
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # --- TC06-09: 生成热度数据 ---
    print("\n[TC06-09] 生成热度统计数据")
    try:
        storage = L2_Storage()
        storage.receive_from_filter([
            {"mem_id": "mem_heat", "event_type": "常规任务",
             "semantic_desc": "热度测试", "funnel_id": "funnel",
             "importance": 0.5}
        ])
        heat_data = storage.get_heat_data()
        assert len(heat_data) == 1, "应有1条热度数据"
        assert "access_count" in heat_data[0], "应包含访问计数"
        assert "last_access_time" in heat_data[0], "应包含最后访问时间"
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # --- TC06-10: 来源层校验 ---
    print("\n[TC06-10] 搬运条目来源层非L1时拒绝")
    try:
        storage = L2_Storage()
        transfer_items = [
            {"mem_id": "mem_bad", "event_type": "常规任务",
             "semantic_desc": "来源错误", "funnel_id": "funnel",
             "importance": 0.5, "source_layer": "L3"}  # 错误的来源层
        ]
        responses = storage.receive_from_transfer(transfer_items)
        assert not responses[0].success, "应拒绝写入"
        assert responses[0].error_code == "INVALID_SOURCE_LAYER", "应为来源层错误"
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # --- 测试结果汇总 ---
    print("\n" + "=" * 60)
    print(f"测试结果: {passed} PASS, {failed} FAIL")
    print("=" * 60)