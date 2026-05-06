#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
MemoryBus 总线模拟桩

为 MLNF-Mem 60个模块提供松耦合的通信层。
在完整系统中，MemoryBus 由中间件实现（如 ZeroMQ / DDS）。
此处为最小实现，用于模块联调和单元测试。
"""

from typing import Dict, List, Any, Callable, Optional
from dataclasses import dataclass, field
from collections import defaultdict
import time
import uuid


@dataclass
class BusMessage:
    """总线消息"""
    msg_id: str
    source_module: str
    target_module: str
    msg_type: str
    payload: Dict[str, Any] = field(default_factory=dict)
    timestamp: float = field(default_factory=time.time)


class MemoryBus:
    """
    MemoryBus 总线模拟桩
    
    支持:
    - 模块间点对点消息投递
    - 广播消息
    - 消息日志记录（调试用）
    """
    
    def __init__(self):
        self._inboxes: Dict[str, List[BusMessage]] = defaultdict(list)
        self._subscribers: Dict[str, Callable] = {}
        self._message_log: List[BusMessage] = []
        self._max_log_size = 1000
        self._total_sent = 0
        self._total_delivered = 0
        print("[MemoryBus] 总线模拟桩初始化完成")
    
    def register_module(self, module_id: str, callback: Callable) -> None:
        """注册模块到总线"""
        self._subscribers[module_id] = callback
        print(f"[MemoryBus] 注册模块: {module_id}")
    
    def send(self, source: str, target: str, msg_type: str, 
             payload: Dict[str, Any] = None) -> str:
        """发送点对点消息"""
        msg = BusMessage(
            msg_id=str(uuid.uuid4())[:8],
            source_module=source,
            target_module=target,
            msg_type=msg_type,
            payload=payload or {}
        )
        self._inboxes[target].append(msg)
        self._total_sent += 1
        if len(self._message_log) >= self._max_log_size:
            self._message_log = self._message_log[-self._max_log_size:]
        self._message_log.append(msg)
        return msg.msg_id
    
    def broadcast(self, source: str, msg_type: str,
                  payload: Dict[str, Any] = None) -> List[str]:
        """广播消息到所有已注册模块"""
        msg_ids = []
        for target in self._subscribers.keys():
            if target != source:
                msg_id = self.send(source, target, msg_type, payload)
                msg_ids.append(msg_id)
        return msg_ids
    
    def poll(self, module_id: str, max_messages: int = 10) -> List[BusMessage]:
        """轮询模块收件箱"""
        inbox = self._inboxes[module_id]
        messages = inbox[:max_messages]
        self._inboxes[module_id] = inbox[max_messages:]
        self._total_delivered += len(messages)
        return messages
    
    def get_stats(self) -> Dict[str, Any]:
        """获取总线统计"""
        return {
            "total_sent": self._total_sent,
            "total_delivered": self._total_delivered,
            "registered_modules": len(self._subscribers),
            "pending_messages": sum(len(inbox) for inbox in self._inboxes.values()),
        }


# ==================== 单元测试 ====================

if __name__ == "__main__":
    print("=" * 60)
    print("MemoryBus 总线模拟桩 单元测试")
    print("=" * 60)
    
    passed, failed = 0, 0
    
    print("\n[TC-BUS-01] 发送点对点消息")
    try:
        bus = MemoryBus()
        bus.register_module("01", lambda msg: None)
        bus.register_module("02", lambda msg: None)
        msg_id = bus.send("01", "02", "test", {"data": "hello"})
        inbox = bus.poll("02")
        assert len(inbox) == 1 and inbox[0].payload["data"] == "hello"
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    print("\n[TC-BUS-02] 广播消息到所有模块")
    try:
        bus = MemoryBus()
        bus.register_module("01", lambda msg: None)
        bus.register_module("02", lambda msg: None)
        bus.register_module("03", lambda msg: None)
        msg_ids = bus.broadcast("01", "broadcast", {"alert": "test"})
        assert len(msg_ids) == 2
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    print(f"\n测试结果: {passed} PASS, {failed} FAIL")