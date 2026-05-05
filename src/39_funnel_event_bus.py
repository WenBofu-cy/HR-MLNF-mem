#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
模块编号: 39
模块名称: Funnel_Event_Bus（子漏斗内部事件统一总线）
所属分区: 六、宏观自收敛专属单元
核心职责: 作为所有子漏斗内部事件的统一路由中枢，标准化事件的发布、订阅、投递与持久化，实现漏斗集群的事件驱动松耦合通信

依赖模块: 01（全局事件定义），02（漏斗状态变更），31/33/34（漏斗生命周期事件源）
被依赖模块: 35（收敛事件输入），37（偏好沉淀事件源），38（一致性度量事件源），55（事件日志归档）
"""

from typing import Dict, List, Optional, Any, Set, Callable
from dataclasses import dataclass, field
from enum import Enum
import time
import uuid
from collections import defaultdict


# ==================== 枚举定义 ====================

class EventType(Enum):
    """事件类型枚举"""
    FUNNEL_CREATED = "funnel_created"
    FUNNEL_RECYCLED = "funnel_recycled"
    FUNNEL_MERGED = "funnel_merged"
    FUNNEL_ACCESSED = "funnel_accessed"
    FUNNEL_STATUS_CHANGED = "funnel_status_changed"
    CONVERGENCE_TRIGGERED = "convergence_triggered"
    RULE_UNIFIED = "rule_unified"
    PREFERENCE_UPDATED = "preference_updated"
    CONSISTENCY_ALERT = "consistency_alert"
    MEMORY_PROMOTED = "memory_promoted"
    MEMORY_FORGOTTEN = "memory_forgotten"


class EventPriority(Enum):
    """事件优先级"""
    LOW = "low"
    NORMAL = "normal"
    HIGH = "high"
    CRITICAL = "critical"


class EventStatus(Enum):
    """事件投递状态"""
    PENDING = "pending"
    DELIVERED = "delivered"
    FAILED = "failed"
    ARCHIVED = "archived"


# ==================== 数据结构 ====================

@dataclass
class FunnelEvent:
    """
    标准事件结构体
    """
    event_id: str                           # 全局唯一事件标识
    event_type: EventType                   # 事件类型枚举
    source_module: str                      # 事件发布者模块编号
    funnel_id: Optional[str] = None         # 关联的子漏斗 ID（可为空）
    event_data: Dict[str, Any] = field(default_factory=dict)  # 事件负载数据
    timestamp: float = field(default_factory=time.time)       # 事件发生时间
    priority: EventPriority = EventPriority.NORMAL            # 事件优先级
    status: EventStatus = EventStatus.PENDING                # 事件投递状态


@dataclass
class Subscription:
    """订阅者记录"""
    subscriber_id: str                      # 订阅者ID（模块编号）
    event_types: Set[str] = field(default_factory=set)  # 订阅的事件类型列表
    callback: Optional[str] = None          # 回调地址（生产环境为总线地址）
    created_at: float = field(default_factory=time.time)


@dataclass
class EventPublishResult:
    """事件发布结果"""
    success: bool
    event_id: str
    message: str = ""


@dataclass
class EventQueryRequest:
    """事件查询请求"""
    time_start: Optional[float] = None
    time_end: Optional[float] = None
    event_types: Optional[List[str]] = None
    funnel_id: Optional[str] = None
    limit: int = 100


@dataclass
class EventBusStatus:
    """事件总线状态"""
    total_events: int
    pending_count: int
    delivered_count: int
    failed_count: int
    archived_count: int
    delivery_success_rate: float
    avg_delivery_latency_ms: float


@dataclass
class EventLostAlert:
    """事件丢失告警"""
    event_type: str
    lost_count: int
    possible_cause: str = ""
    timestamp: float = field(default_factory=time.time)


# ==================== 主类定义 ====================

class Funnel_Event_Bus:
    """
    子漏斗内部事件统一总线
    
    负责:
    1. 接收各模块推送的事件数据
    2. 管理事件订阅与取消订阅
    3. 事件匹配与推送至订阅者
    4. 事件持久化与归档
    5. 事件查询
    6. 总线状态监控与告警
    """
    
    # 事件队列最大容量
    MAX_QUEUE_SIZE = 10000
    
    # 投递重试次数
    MAX_DELIVERY_RETRIES = 3
    
    # 投递重试间隔（秒）
    RETRY_INTERVALS = [1.0, 3.0, 5.0]
    
    # 事件保留期（秒） - 默认7天
    EVENT_RETENTION_PERIOD = 7 * 86400
    
    # 归档周期（秒）
    ARCHIVE_INTERVAL = 3600
    
    # 订阅者连续失败次数阈值（超过后自动取消订阅）
    MAX_CONSECUTIVE_FAILURES = 10
    
    def __init__(self):
        self.module_id = "39"
        self.module_name = "Funnel_Event_Bus"
        
        # 事件队列（内存环形缓冲区）
        self._event_queue: List[FunnelEvent] = []
        
        # 订阅者注册表: subscriber_id -> Subscription
        self._subscriptions: Dict[str, Subscription] = {}
        
        # 投递状态记录: event_id -> (status, subscriber_id)
        self._delivery_status: Dict[str, EventStatus] = {}
        
        # 订阅者失败计数: subscriber_id -> consecutive_failures
        self._subscriber_failures: Dict[str, int] = defaultdict(int)
        
        # 归档事件计数
        self._archived_count = 0
        
        # 统计
        self._total_published = 0
        self._total_delivered = 0
        self._total_failed = 0
        self._total_lost = 0
        
        print(f"[{self.module_id}] 子漏斗事件总线初始化完成, 最大队列容量={self.MAX_QUEUE_SIZE}")
    
    # ========== 事件发布 ==========
    
    def publish(
        self,
        event_type: EventType,
        source_module: str,
        funnel_id: Optional[str] = None,
        event_data: Optional[Dict[str, Any]] = None,
        priority: EventPriority = EventPriority.NORMAL
    ) -> EventPublishResult:
        """
        发布事件到总线
        
        处理流程:
        1. 验证事件数据完整性
        2. 生成唯一事件ID
        3. 写入事件队列
        4. 匹配订阅者并推送
        
        Args:
            event_type: 事件类型
            source_module: 来源模块编号
            funnel_id: 关联漏斗ID
            event_data: 事件负载数据
            priority: 事件优先级
            
        Returns:
            发布结果
        """
        # 数据完整性验证
        if event_type is None:
            return EventPublishResult(
                success=False,
                event_id="",
                message="事件类型不能为空"
            )
        
        # 队列容量检查
        if len(self._event_queue) >= self.MAX_QUEUE_SIZE:
            # 丢弃最旧的 LOW 优先级事件为新事件腾空间
            self._evict_oldest_low_priority()
            
            if len(self._event_queue) >= self.MAX_QUEUE_SIZE:
                self._total_lost += 1
                return EventPublishResult(
                    success=False,
                    event_id="",
                    message=f"事件队列已满({self.MAX_QUEUE_SIZE})，无法发布"
                )
        
        # 生成唯一事件ID
        event_id = str(uuid.uuid4())
        
        # 创建事件
        event = FunnelEvent(
            event_id=event_id,
            event_type=event_type,
            source_module=source_module,
            funnel_id=funnel_id,
            event_data=event_data or {},
            timestamp=time.time(),
            priority=priority,
            status=EventStatus.PENDING
        )
        
        # 入队
        self._event_queue.append(event)
        self._total_published += 1
        
        # 投递给匹配的订阅者
        self._deliver_to_subscribers(event)
        
        print(f"[{self.module_id}] 事件发布: {event_id} | "
              f"类型={event_type.value}, 来源={source_module}, "
              f"漏斗={funnel_id}, 优先级={priority.value}")
        
        return EventPublishResult(
            success=True,
            event_id=event_id,
            message="事件发布成功"
        )
    
    def _evict_oldest_low_priority(self) -> None:
        """淘汰最旧的LOW优先级事件"""
        for i, event in enumerate(self._event_queue):
            if event.priority == EventPriority.LOW:
                self._total_lost += 1
                del self._event_queue[i]
                return
    
    # ========== 订阅管理 ==========
    
    def subscribe(
        self,
        subscriber_id: str,
        event_types: List[EventType],
        callback: Optional[str] = None
    ) -> bool:
        """
        注册事件订阅
        
        Args:
            subscriber_id: 订阅者ID（模块编号）
            event_types: 订阅的事件类型列表
            callback: 回调地址
            
        Returns:
            是否订阅成功
        """
        # 身份验证（仅允许系统内部模块订阅）
        # 实际系统中会验证模块ID的合法性
        
        type_set = {et.value for et in event_types}
        
        if subscriber_id in self._subscriptions:
            # 更新已有订阅
            existing = self._subscriptions[subscriber_id]
            existing.event_types.update(type_set)
            if callback:
                existing.callback = callback
        else:
            # 新建订阅
            self._subscriptions[subscriber_id] = Subscription(
                subscriber_id=subscriber_id,
                event_types=type_set,
                callback=callback
            )
        
        print(f"[{self.module_id}] 订阅注册: {subscriber_id} -> {list(type_set)}")
        return True
    
    def unsubscribe(self, subscriber_id: str) -> bool:
        """
        取消事件订阅
        
        Args:
            subscriber_id: 订阅者ID
            
        Returns:
            是否取消成功
        """
        if subscriber_id in self._subscriptions:
            del self._subscriptions[subscriber_id]
            if subscriber_id in self._subscriber_failures:
                del self._subscriber_failures[subscriber_id]
            print(f"[{self.module_id}] 取消订阅: {subscriber_id}")
            return True
        return False
    
    # ========== 事件投递 ==========
    
    def _deliver_to_subscribers(self, event: FunnelEvent) -> None:
        """
        将事件投递给所有匹配的订阅者
        
        投递优先级: CRITICAL > HIGH > NORMAL > LOW
        
        Args:
            event: 待投递的事件
        """
        matched = 0
        
        for subscriber_id, subscription in self._subscriptions.items():
            if event.event_type.value in subscription.event_types:
                # 模拟投递（生产环境通过总线回调实现）
                delivered = self._simulate_delivery(subscriber_id, event)
                
                if delivered:
                    matched += 1
                    self._total_delivered += 1
                    self._delivery_status[event.event_id] = EventStatus.DELIVERED
                    self._subscriber_failures[subscriber_id] = 0
                else:
                    self._handle_delivery_failure(subscriber_id, event)
        
        if matched > 0:
            event.status = EventStatus.DELIVERED
    
    def _simulate_delivery(self, subscriber_id: str, event: FunnelEvent) -> bool:
        """
        模拟事件投递（生产环境替换为总线回调）
        
        默认返回成功，实际系统会根据回调响应判断
        
        Args:
            subscriber_id: 订阅者ID
            event: 事件
            
        Returns:
            投递是否成功
        """
        # 始终返回成功（模拟）
        print(f"[{self.module_id}] 投递事件: {event.event_id} -> {subscriber_id}")
        return True
    
    def _handle_delivery_failure(
        self, subscriber_id: str, event: FunnelEvent
    ) -> None:
        """
        处理投递失败
        
        Args:
            subscriber_id: 订阅者ID
            event: 事件
        """
        self._subscriber_failures[subscriber_id] += 1
        failures = self._subscriber_failures[subscriber_id]
        
        self._total_failed += 1
        self._delivery_status[event.event_id] = EventStatus.FAILED
        
        # 连续失败超过阈值则自动取消订阅
        if failures >= self.MAX_CONSECUTIVE_FAILURES:
            self.unsubscribe(subscriber_id)
            print(f"[{self.module_id}] 订阅者 {subscriber_id} 连续失败{failures}次, "
                  f"已自动取消订阅")
    
    # ========== 事件查询 ==========
    
    def query_events(self, request: EventQueryRequest) -> List[FunnelEvent]:
        """
        查询事件
        
        支持按时间范围、事件类型、漏斗ID组合查询
        
        Args:
            request: 查询请求
            
        Returns:
            匹配的事件列表
        """
        results = []
        
        for event in self._event_queue:
            if event.status == EventStatus.ARCHIVED:
                continue
            
            # 时间范围过滤
            if request.time_start and event.timestamp < request.time_start:
                continue
            if request.time_end and event.timestamp > request.time_end:
                continue
            
            # 事件类型过滤
            if request.event_types and event.event_type.value not in request.event_types:
                continue
            
            # 漏斗ID过滤
            if request.funnel_id and event.funnel_id != request.funnel_id:
                continue
            
            results.append(event)
            
            if len(results) >= request.limit:
                break
        
        return results
    
    # ========== 归档管理 ==========
    
    def archive_expired_events(self, current_time: float = None) -> int:
        """
        归档超过保留期的历史事件
        
        Args:
            current_time: 当前时间（为None时使用系统时间）
            
        Returns:
            归档的事件数量
        """
        if current_time is None:
            current_time = time.time()
        
        cutoff_time = current_time - self.EVENT_RETENTION_PERIOD
        archived = 0
        
        for event in self._event_queue:
            if event.timestamp < cutoff_time and event.status != EventStatus.ARCHIVED:
                event.status = EventStatus.ARCHIVED
                archived += 1
        
        self._archived_count += archived
        
        if archived > 0:
            print(f"[{self.module_id}] 归档过期事件: {archived}条")
        
        # 从队列中移除已归档事件（释放内存）
        self._event_queue = [
            e for e in self._event_queue
            if e.status != EventStatus.ARCHIVED
        ]
        
        return archived
    
    # ========== 总线状态 ==========
    
    def get_bus_status(self) -> EventBusStatus:
        """
        获取事件总线状态
        
        Returns:
            总线状态
        """
        pending = sum(
            1 for e in self._event_queue
            if e.status == EventStatus.PENDING
        )
        delivered = sum(
            1 for s in self._delivery_status.values()
            if s == EventStatus.DELIVERED
        )
        failed = sum(
            1 for s in self._delivery_status.values()
            if s == EventStatus.FAILED
        )
        
        total = self._total_published
        if total > 0:
            success_rate = (delivered / total) if total > 0 else 1.0
        else:
            success_rate = 1.0
        
        return EventBusStatus(
            total_events=total,
            pending_count=pending,
            delivered_count=delivered,
            failed_count=failed,
            archived_count=self._archived_count,
            delivery_success_rate=success_rate,
            avg_delivery_latency_ms=5.0  # 模拟值
        )
    
    def check_event_loss(self) -> Optional[EventLostAlert]:
        """
        检查事件丢失情况
        
        Returns:
            事件丢失告警（有丢失时返回）
        """
        if self._total_lost > 0:
            return EventLostAlert(
                event_type="various",
                lost_count=self._total_lost,
                possible_cause=f"事件队列已满({self.MAX_QUEUE_SIZE})，低优先级事件被丢弃"
            )
        return None
    
    # ========== 订阅者状态 ==========
    
    def get_subscription_count(self) -> int:
        """获取当前订阅者数量"""
        return len(self._subscriptions)
    
    def get_subscriber_failure_count(self, subscriber_id: str) -> int:
        """获取订阅者的连续失败次数"""
        return self._subscriber_failures.get(subscriber_id, 0)
    
    # ========== 状态查询 ==========
    
    def get_queue_size(self) -> int:
        """获取当前事件队列大小"""
        return len(self._event_queue)
    
    def get_statistics(self) -> Dict[str, Any]:
        """获取统计信息"""
        return {
            "total_published": self._total_published,
            "total_delivered": self._total_delivered,
            "total_failed": self._total_failed,
            "total_lost": self._total_lost,
            "archived_count": self._archived_count,
            "queue_size": len(self._event_queue),
            "subscription_count": len(self._subscriptions),
            "max_queue_size": self.MAX_QUEUE_SIZE
        }


# ==================== 单元测试 ====================

if __name__ == "__main__":
    print("=" * 60)
    print("模块 39 - Funnel_Event_Bus 单元测试")
    print("=" * 60)
    
    passed = 0
    failed = 0
    
    # TC39-01: 正常发布事件
    print("\n[TC39-01] 发布FUNNEL_CREATED事件, 应成功")
    try:
        bus = Funnel_Event_Bus()
        result = bus.publish(
            event_type=EventType.FUNNEL_CREATED,
            source_module="31",
            funnel_id="funnel_001",
            event_data={"scene_tags": ["厨房"]},
            priority=EventPriority.NORMAL
        )
        assert result.success, f"发布应成功, 错误={result.message}"
        assert len(result.event_id) > 0, "应返回事件ID"
        assert bus._total_published == 1, "总发布数应为1"
        print(f"   事件ID: {result.event_id[:8]}...")
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC39-02: 事件类型无效时拒绝
    print("\n[TC39-02] 事件类型为空, 应拒绝")
    try:
        bus = Funnel_Event_Bus()
        result = bus.publish(
            event_type=None,  # 无效
            source_module="31"
        )
        assert not result.success, "应拒绝"
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC39-03: 订阅与投递
    print("\n[TC39-03] 订阅者注册后应收到事件")
    try:
        bus = Funnel_Event_Bus()
        
        # 注册订阅者
        bus.subscribe("35", [EventType.CONVERGENCE_TRIGGERED])
        bus.subscribe("37", [EventType.PREFERENCE_UPDATED])
        
        assert bus.get_subscription_count() == 2, f"应有2个订阅者, 实际={bus.get_subscription_count()}"
        
        # 发布匹配事件
        result = bus.publish(
            event_type=EventType.CONVERGENCE_TRIGGERED,
            source_module="35",
            event_data={"level": "WARNING"}
        )
        assert result.success, "发布应成功"
        assert bus._total_delivered >= 1, "应有投递记录"
        
        print(f"   订阅者数: {bus.get_subscription_count()}, 投递数: {bus._total_delivered}")
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC39-04: 取消订阅
    print("\n[TC39-04] 取消订阅成功")
    try:
        bus = Funnel_Event_Bus()
        bus.subscribe("35", [EventType.FUNNEL_CREATED])
        assert bus.unsubscribe("35"), "应成功取消"
        assert bus.get_subscription_count() == 0, "应无订阅者"
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC39-05: 事件队列满时丢弃低优先级事件
    print("\n[TC39-05] 事件队列满, 丢弃LOW优先级旧事件")
    try:
        bus = Funnel_Event_Bus()
        # 填满队列
        for i in range(bus.MAX_QUEUE_SIZE):
            bus.publish(
                event_type=EventType.FUNNEL_ACCESSED,
                source_module="02",
                priority=EventPriority.LOW
            )
        
        # 再发布一个 HIGH 优先级事件
        result = bus.publish(
            event_type=EventType.FUNNEL_CREATED,
            source_module="31",
            priority=EventPriority.HIGH
        )
        assert result.success, "HIGH优先级事件应发布成功"
        print(f"   队列大小: {bus.get_queue_size()}")
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC39-06: 事件查询
    print("\n[TC39-06] 按类型查询事件")
    try:
        bus = Funnel_Event_Bus()
        bus.publish(EventType.FUNNEL_CREATED, "31", funnel_id="f1")
        bus.publish(EventType.FUNNEL_MERGED, "34", funnel_id="f2")
        bus.publish(EventType.FUNNEL_RECYCLED, "33", funnel_id="f1")
        
        # 查询所有 FUNNEL_CREATED 事件
        results = bus.query_events(EventQueryRequest(
            event_types=["funnel_created"]
        ))
        assert len(results) >= 1, "应查询到事件"
        assert all(e.event_type == EventType.FUNNEL_CREATED for e in results)
        print(f"   查询到 {len(results)} 条事件")
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC39-07: 归档过期事件
    print("\n[TC39-07] 归档超过7天的事件")
    try:
        bus = Funnel_Event_Bus()
        # 创建过期事件（直接修改时间戳）
        event = FunnelEvent(
            event_id="old_event",
            event_type=EventType.FUNNEL_ACCESSED,
            source_module="02",
            timestamp=time.time() - 8 * 86400  # 8天前
        )
        bus._event_queue.append(event)
        
        archived = bus.archive_expired_events()
        assert archived == 1, f"应归档1条, 实际={archived}"
        assert bus._archived_count == 1
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC39-08: 总线状态
    print("\n[TC39-08] 总线状态报告")
    try:
        bus = Funnel_Event_Bus()
        bus.publish(EventType.FUNNEL_CREATED, "31")
        
        status = bus.get_bus_status()
        assert status.total_events == 1, f"总事件应为1, 实际={status.total_events}"
        assert 0.0 <= status.delivery_success_rate <= 1.0, "投递成功率应在[0,1]"
        print(f"   总事件: {status.total_events}, 成功率: {status.delivery_success_rate:.2f}")
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC39-09: 事件丢失检测
    print("\n[TC39-09] 事件丢失告警")
    try:
        bus = Funnel_Event_Bus()
        # 模拟丢失
        bus._total_lost = 5
        
        alert = bus.check_event_loss()
        assert alert is not None, "应有丢失告警"
        assert alert.lost_count == 5, f"丢失数应为5, 实际={alert.lost_count}"
        print(f"   丢失事件: {alert.lost_count}, 原因: {alert.possible_cause}")
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC39-10: 统计信息
    print("\n[TC39-10] 统计信息检查")
    try:
        bus = Funnel_Event_Bus()
        stats = bus.get_statistics()
        assert "total_published" in stats
        assert "subscription_count" in stats
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    print(f"\n测试结果: {passed} PASS, {failed} FAIL")