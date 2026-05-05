#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
模块编号: 03
模块名称: L1_Storage（临时原始记忆存储池）
所属分区: 二、五层记忆分层存储集群 · L1 临时层
核心职责: 快速暂存新输入信息，作为记忆入口的第一站，完成初步分拣与重要度初判

依赖模块: 02(目标漏斗ID), 24(条目结构化), 05(初筛结果反馈)
被依赖模块: 04(时序衰减输入), 05(初筛数据源), 27(晋升搬运源)
"""

from typing import Dict, List, Optional, Any
from dataclasses import dataclass, field
from enum import Enum
import time
import uuid


# ==================== 枚举定义 ====================

class MemItemStatus(Enum):
    """记忆条目状态"""
    ACTIVE = "active"
    PENDING_PROMOTION = "pending_promotion"
    DISCARDED = "discarded"


class FilterFeedback(Enum):
    """初筛反馈"""
    KEEP = "keep"
    DISCARD = "discard"


# ==================== 数据结构 ====================

@dataclass
class MemItem:
    """
    标准记忆条目结构 (与模块24对齐, 此处为L1层使用的轻量版)
    """
    mem_id: str
    event_type: str
    semantic_desc: str
    funnel_id: str
    timestamp: float
    create_time: float = field(default_factory=time.time)
    importance: float = 0.0
    base_importance: float = 0.0
    status: MemItemStatus = MemItemStatus.ACTIVE
    # 初筛相关
    filter_feedback: Optional[FilterFeedback] = None
    # 晋升追踪
    promotion_retry_count: int = 0
    max_promotion_retries: int = 3


@dataclass
class L1WriteRequest:
    """L1写入请求 (来自MemoryBus)"""
    event_type: str
    raw_data: Dict[str, Any]
    funnel_id: str
    timestamp: float = field(default_factory=time.time)


@dataclass
class WriteResponse:
    """写入响应"""
    success: bool
    mem_id: Optional[str] = None
    error_code: Optional[str] = None


# ==================== 主类定义 ====================

class L1_Storage:
    """
    L1临时原始记忆存储池
    
    负责:
    1. 接收并暂存新记忆条目
    2. 周期性推送时序数据和初筛数据
    3. 管理晋升候选列表
    4. 处理初筛反馈
    """
    
    # 默认容量限制
    DEFAULT_MAX_ITEMS = 10000
    # 晋升阈值(时间+重要度) - 默认值, 实际由01号下发
    PROMOTION_TIME_THRESHOLD = 60       # 秒
    PROMOTION_IMPORTANCE_THRESHOLD = 0.15
    
    def __init__(self, max_items: int = DEFAULT_MAX_ITEMS):
        """
        初始化L1存储池
        
        Args:
            max_items: 最大容量
        """
        self.module_id = "03"
        self.module_name = "L1_Storage"
        
        self.max_items = max_items
        
        # 主存储池: mem_id -> MemItem
        self._items: Dict[str, MemItem] = {}
        
        # 晋升候选队列
        self._promotion_queue: List[str] = []
        
        # 初筛结果待处理队列
        self._filter_feedback_queue: Dict[str, FilterFeedback] = {}
        
        # 统计信息
        self._write_count = 0
        self._discard_count = 0
        
        print(f"[{self.module_id}] L1临时存储池初始化完成, 最大容量={self.max_items}")
    
    # ========== 写入流程 ==========
    
    def handle_write_request(self, request: L1WriteRequest) -> WriteResponse:
        """
        处理来自MemoryBus的新记忆写入请求
        
        核心逻辑:
        1. 验证请求格式
        2. 调用24号模块结构化 (此处模拟, 实际通过总线)
        3. 写入L1存储池
        4. 返回存储确认回执
        
        Args:
            request: 写入请求
            
        Returns:
            写入响应
        """
        print(f"[{self.module_id}] 收到写入请求: 类型={request.event_type}, "
              f"漏斗={request.funnel_id}")
        
        # 格式验证
        if not request.event_type or not request.funnel_id:
            print(f"[{self.module_id}] 写入请求格式不合法")
            return WriteResponse(success=False, error_code="INVALID_FORMAT")
        
        # 模拟24号模块结构化 (生产环境通过总线调用)
        mem_item = self._create_mem_item(request)
        if mem_item is None:
            return WriteResponse(success=False, error_code="STRUCTURING_FAILED")
        
        # 容量检查与淘汰
        if len(self._items) >= self.max_items:
            self._evict_oldest_item()
        
        # 写入存储池
        self._items[mem_item.mem_id] = mem_item
        self._write_count += 1
        
        # 推送给05号模块 (此处模拟, 实际通过总线)
        self._send_to_filter(mem_item)
        
        print(f"[{self.module_id}] 条目写入成功: {mem_item.mem_id}")
        return WriteResponse(success=True, mem_id=mem_item.mem_id)
    
    def _create_mem_item(self, request: L1WriteRequest) -> Optional[MemItem]:
        """模拟模块24的条目结构化"""
        if not request.raw_data:
            return None
        
        mem_id = str(uuid.uuid4())
        base_importance = request.raw_data.get("base_importance", 0.3)
        
        return MemItem(
            mem_id=mem_id,
            event_type=request.event_type,
            semantic_desc=request.raw_data.get("desc", ""),
            funnel_id=request.funnel_id,
            timestamp=request.timestamp,
            create_time=time.time(),
            importance=base_importance,
            base_importance=base_importance
        )
    
    def _evict_oldest_item(self) -> None:
        """淘汰最旧的条目"""
        if not self._items:
            return
        
        oldest_id = min(
            self._items.keys(),
            key=lambda mid: self._items[mid].create_time
        )
        
        print(f"[{self.module_id}] 容量满, 淘汰条目: {oldest_id}")
        del self._items[oldest_id]
    
    # ========== 数据输出 ==========
    
    def get_time_decay_data(self) -> List[Dict[str, Any]]:
        """
        生成时序衰减数据 (推送给模块04, 每1秒)
        
        Returns:
            条目ID和创建时间戳列表
        """
        return [
            {"mem_id": item.mem_id, "create_time": item.create_time}
            for item in self._items.values()
        ]
    
    def get_filter_data(self) -> List[MemItem]:
        """
        获取初筛数据源 (推送给模块05)
        
        Returns:
            所有活跃条目的浅拷贝列表
        """
        return [
            item for item in self._items.values()
            if item.status == MemItemStatus.ACTIVE
        ]
    
    def get_promotion_candidates(self) -> List[str]:
        """
        获取满足L1→L2晋升条件的条目 (推送给模块27)
        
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
            print(f"[{self.module_id}] 发现 {len(candidates)} 个晋升候选")
        
        return candidates
    
    # ========== 初筛反馈处理 ==========
    
    def receive_filter_feedback(self, mem_id: str, feedback: FilterFeedback) -> None:
        """
        接收模块05的初筛结果反馈
        
        Args:
            mem_id: 记忆ID
            feedback: 保留/丢弃
        """
        if mem_id not in self._items:
            print(f"[{self.module_id}] 初筛反馈: MemID不存在 {mem_id}")
            return
        
        item = self._items[mem_id]
        item.filter_feedback = feedback
        
        if feedback == FilterFeedback.DISCARD:
            item.status = MemItemStatus.DISCARDED
            self._discard_count += 1
            print(f"[{self.module_id}] 初筛丢弃: {mem_id}")
        else:
            print(f"[{self.module_id}] 初筛保留: {mem_id}")
    
    def get_discarded_items(self) -> List[str]:
        """
        获取被丢弃的条目列表 (推送给模块30清理)
        
        Returns:
            待清理的MemID列表
        """
        discarded = [
            mid for mid, item in self._items.items()
            if item.status == MemItemStatus.DISCARDED
        ]
        return discarded
    
    # ========== 异常处理 ==========
    
    def handle_structuring_failure(self, request_id: str, reason: str) -> None:
        """
        处理模块24结构化失败的原始数据暂存
        
        Args:
            request_id: 请求ID
            reason: 失败原因
        """
        print(f"[{self.module_id}] 结构化失败, 请求ID={request_id}, 原因={reason}")
        # 实际环境中暂存到异常队列, 此处记录日志
    
    # ========== 状态查询 ==========
    
    def get_item_count(self) -> int:
        """获取当前存储条目数"""
        return len(self._items)
    
    def get_active_count(self) -> int:
        """获取活跃条目数"""
        return sum(
            1 for item in self._items.values()
            if item.status == MemItemStatus.ACTIVE
        )
    
    def is_full(self) -> bool:
        """检查是否已满"""
        return len(self._items) >= self.max_items
    
    # ========== 模拟交互 (生产环境通过总线) ==========
    
    def _send_to_filter(self, item: MemItem) -> None:
        """
        模拟推送至模块05
        在完整系统中通过Funnel_Event_Bus或直接调用实现
        """
        print(f"[{self.module_id}] 推送至05初筛: {item.mem_id}")


# ==================== 单元测试 ====================

if __name__ == "__main__":
    print("=" * 60)
    print("模块 03 - L1_Storage 单元测试")
    print("=" * 60)
    
    passed = 0
    failed = 0
    
    # --- TC03-01: 合法写入 ---
    print("\n[TC03-01] 合法的新记忆写入请求")
    try:
        storage = L1_Storage()
        request = L1WriteRequest(
            event_type="常规任务",
            raw_data={"desc": "打开客厅灯", "base_importance": 0.4},
            funnel_id="funnel_001"
        )
        response = storage.handle_write_request(request)
        assert response.success, "写入应成功"
        assert response.mem_id is not None, "应返回MemID"
        assert storage.get_item_count() == 1, "应新增1条条目"
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # --- TC03-02: 格式不合法写入 ---
    print("\n[TC03-02] 格式不合法的写入请求")
    try:
        storage = L1_Storage()
        request = L1WriteRequest(
            event_type="",           # 空事件类型
            raw_data={},
            funnel_id=""             # 空漏斗ID
        )
        response = storage.handle_write_request(request)
        assert not response.success, "应写入失败"
        assert response.error_code == "INVALID_FORMAT", "应为格式错误"
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # --- TC03-03: 容量满时淘汰 ---
    print("\n[TC03-03] L1存储池容量已满")
    try:
        storage = L1_Storage(max_items=3)
        
        # 填满
        for i in range(3):
            request = L1WriteRequest(
                event_type="常规任务",
                raw_data={"desc": f"事件{i}", "base_importance": 0.3},
                funnel_id="funnel_test"
            )
            response = storage.handle_write_request(request)
            assert response.success, f"前{i}次写入应成功"
        
        # 第4次写入应触发淘汰
        request = L1WriteRequest(
            event_type="常规任务",
            raw_data={"desc": "事件4", "base_importance": 0.3},
            funnel_id="funnel_test"
        )
        response = storage.handle_write_request(request)
        assert response.success, "新写入应成功"
        assert storage.get_item_count() == 3, "总数应仍为3"
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # --- TC03-04: 晋升候选检测 ---
    print("\n[TC03-04] 条目满足时间+重要度晋升条件")
    try:
        storage = L1_Storage()
        # 降低时间阈值以便测试
        storage.PROMOTION_TIME_THRESHOLD = 0
        
        request = L1WriteRequest(
            event_type="重要交互",
            raw_data={"desc": "测试晋升", "base_importance": 0.5},
            funnel_id="funnel_test"
        )
        response = storage.handle_write_request(request)
        assert response.success, "写入应成功"
        
        candidates = storage.get_promotion_candidates()
        assert len(candidates) == 1, "应检测到1个晋升候选"
        assert candidates[0] == response.mem_id, "晋升候选ID应一致"
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # --- TC03-05: 初筛丢弃反馈 ---
    print("\n[TC03-05] 05号返回丢弃反馈")
    try:
        storage = L1_Storage()
        request = L1WriteRequest(
            event_type="背景感知",
            raw_data={"desc": "测试丢弃", "base_importance": 0.1},
            funnel_id="funnel_test"
        )
        response = storage.handle_write_request(request)
        mem_id = response.mem_id
        
        storage.receive_filter_feedback(mem_id, FilterFeedback.DISCARD)
        
        discarded_list = storage.get_discarded_items()
        assert len(discarded_list) == 1, "应有一个待清理条目"
        assert discarded_list[0] == mem_id, "应与丢弃条目ID一致"
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # --- TC03-06: 结构化失败 ---
    print("\n[TC03-06] 24号结构化失败")
    try:
        storage = L1_Storage()
        request = L1WriteRequest(
            event_type="未知",
            raw_data=None,        # 无原始数据
            funnel_id="funnel_test"
        )
        response = storage.handle_write_request(request)
        assert not response.success, "应写入失败"
        assert response.error_code == "STRUCTURING_FAILED", "应为结构化失败"
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # --- 测试结果汇总 ---
    print("\n" + "=" * 60)
    print(f"测试结果: {passed} PASS, {failed} FAIL")
    print("=" * 60)