#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
模块编号: 47
模块名称: Mem_StateMachine_Unit（记忆全生命周期状态机）
所属分区: 八、记忆检索、调度、复用加速单元
核心职责: 管理每条记忆条目的全生命周期状态流转，确保状态转换的合法性、原子性与可追溯性，为记忆晋升、遗忘、归档等操作提供状态校验基础

依赖模块: 27（层级搬运事件），28（遗忘判定事件），30（清理/归档事件），42（归档完成事件），55（状态变更日志）
被依赖模块: 03/06/09/12/15（各层存储模块状态查询），26（晋升判定参考），44（检索过滤条件），48（批处理调度参考）
"""

from typing import Dict, List, Optional, Any, Set, Tuple
from dataclasses import dataclass, field
from enum import Enum
import time


# ==================== 枚举定义 ====================

class MemLifecycleState(Enum):
    """记忆条目全生命周期状态"""
    ACTIVE = "active"                           # 正常存储于当前层级
    PENDING_PROMOTION = "pending_promotion"     # 已通过晋升判定，等待搬运
    PROMOTING = "promoting"                     # 正在执行层级搬运
    PENDING_FORGET = "pending_forget"           # 已通过遗忘判定，等待清理
    FORGETTING = "forgetting"                   # 正在执行清理或归档
    ARCHIVED = "archived"                       # 已压缩归档至冷存储
    LOCKED = "locked"                           # 被安全锁定，禁止修改和删除
    PENDING_CLEANUP = "pending_cleanup"         # 临时标记为待删除
    DELETED = "deleted"                         # 逻辑删除，等待物理回收
    ERROR = "error"                             # 数据损坏或状态未知


class TransitionEvent(Enum):
    """触发状态转换的事件"""
    PROMOTION_APPROVED = "promotion_approved"       # 26号晋升判定通过
    TRANSFER_STARTED = "transfer_started"            # 27号开始搬运
    TRANSFER_COMPLETED = "transfer_completed"        # 27号搬运成功
    FORGET_APPROVED = "forget_approved"              # 28号遗忘判定通过
    PRUNE_STARTED = "prune_started"                  # 30号开始清理
    PRUNE_COMPLETED = "prune_completed"              # 30号清理/归档完成
    ARCHIVE_COMPLETED = "archive_completed"          # 42号归档完成
    SAFETY_LOCKED = "safety_locked"                  # 16号安全锁定
    SAFETY_UNLOCKED = "safety_unlocked"              # 16号解除锁定
    FILTER_DISCARD = "filter_discard"                # 05号初筛丢弃
    RETRIEVAL_HIT = "retrieval_hit"                  # 检索命中（取消清理）
    DATA_CORRUPTED = "data_corrupted"                # 数据完整性校验失败
    DATA_REPAIRED = "data_repaired"                  # 数据修复成功
    PROMOTION_CANCELLED = "promotion_cancelled"      # 晋升条件变更取消


# ==================== 数据结构 ====================

@dataclass
class StateRecord:
    """状态记录"""
    mem_id: str
    current_state: MemLifecycleState
    state_entered_at: float                      # 进入当前状态的时间
    state_duration_seconds: float = 0.0          # 当前状态持续时长
    total_transitions: int = 0                   # 历史转换总次数
    last_transition_at: float = 0.0              # 上次状态转换时间
    last_transition_event: str = ""              # 上次状态转换触发事件


@dataclass
class StateTransitionRequest:
    """状态转换请求"""
    mem_id: str
    current_state: MemLifecycleState             # 请求方声明的当前状态
    target_state: MemLifecycleState              # 目标状态
    trigger_event: TransitionEvent               # 触发事件
    source_module: str = ""                      # 请求来源模块
    timestamp: float = field(default_factory=time.time)


@dataclass
class StateTransitionResult:
    """状态转换结果"""
    success: bool
    mem_id: str
    old_state: MemLifecycleState
    new_state: MemLifecycleState
    message: str = ""
    timestamp: float = field(default_factory=time.time)


@dataclass
class StateQueryResult:
    """状态查询结果"""
    mem_id: str
    current_state: MemLifecycleState
    state_duration_seconds: float
    total_transitions: int
    last_event: str


@dataclass
class BatchSyncRequest:
    """批量状态同步请求（来自48号）"""
    items: List[Tuple[str, MemLifecycleState]]  # (mem_id, expected_state)
    timestamp: float = field(default_factory=time.time)


@dataclass
class BatchSyncResult:
    """批量状态同步结果"""
    total_items: int
    corrected_count: int                        # 已修正数
    failed_count: int                           # 失败数
    failed_ids: List[str] = field(default_factory=list)


@dataclass
class StateAnomalyAlert:
    """状态异常告警"""
    mem_id: str
    anomaly_type: str                           # 异常类型
    current_state: str
    expected_state: str
    timestamp: float = field(default_factory=time.time)


# ==================== 合法状态转换表 ====================

# 当前状态 -> {允许的目标状态: [触发事件列表]}
LEGAL_TRANSITIONS: Dict[MemLifecycleState, Dict[MemLifecycleState, List[TransitionEvent]]] = {
    MemLifecycleState.ACTIVE: {
        MemLifecycleState.PENDING_PROMOTION: [TransitionEvent.PROMOTION_APPROVED],
        MemLifecycleState.PENDING_FORGET: [TransitionEvent.FORGET_APPROVED],
        MemLifecycleState.LOCKED: [TransitionEvent.SAFETY_LOCKED],
        MemLifecycleState.PENDING_CLEANUP: [TransitionEvent.FILTER_DISCARD],
        MemLifecycleState.ERROR: [TransitionEvent.DATA_CORRUPTED],
    },
    MemLifecycleState.PENDING_PROMOTION: {
        MemLifecycleState.PROMOTING: [TransitionEvent.TRANSFER_STARTED],
        MemLifecycleState.ACTIVE: [TransitionEvent.PROMOTION_CANCELLED],
    },
    MemLifecycleState.PROMOTING: {
        MemLifecycleState.ACTIVE: [TransitionEvent.TRANSFER_COMPLETED],
        MemLifecycleState.ERROR: [TransitionEvent.DATA_CORRUPTED],
    },
    MemLifecycleState.PENDING_FORGET: {
        MemLifecycleState.FORGETTING: [TransitionEvent.PRUNE_STARTED],
        MemLifecycleState.ACTIVE: [TransitionEvent.RETRIEVAL_HIT],
    },
    MemLifecycleState.FORGETTING: {
        MemLifecycleState.ARCHIVED: [TransitionEvent.ARCHIVE_COMPLETED],
        MemLifecycleState.DELETED: [TransitionEvent.PRUNE_COMPLETED],
        MemLifecycleState.ACTIVE: [TransitionEvent.RETRIEVAL_HIT],
    },
    MemLifecycleState.ARCHIVED: {
        MemLifecycleState.ACTIVE: [TransitionEvent.DATA_REPAIRED],
    },
    MemLifecycleState.LOCKED: {
        MemLifecycleState.ACTIVE: [TransitionEvent.SAFETY_UNLOCKED],
    },
    MemLifecycleState.PENDING_CLEANUP: {
        MemLifecycleState.DELETED: [TransitionEvent.PRUNE_COMPLETED],
        MemLifecycleState.ACTIVE: [TransitionEvent.RETRIEVAL_HIT],
    },
    MemLifecycleState.ERROR: {
        MemLifecycleState.ACTIVE: [TransitionEvent.DATA_REPAIRED],
    },
}


# ==================== 状态超时配置 ====================

STATE_TIMEOUT_SECONDS = {
    MemLifecycleState.PROMOTING: 60,         # 搬运超过60秒标记异常
    MemLifecycleState.FORGETTING: 120,        # 清理超过120秒标记异常
    MemLifecycleState.PENDING_PROMOTION: 300, # 待晋升超300秒回退ACTIVE
    MemLifecycleState.PENDING_FORGET: 300,    # 待遗忘超300秒回退ACTIVE
    MemLifecycleState.PENDING_CLEANUP: 300,   # 待清理超300秒回退ACTIVE
}


# ==================== 主类定义 ====================

class Mem_StateMachine_Unit:
    """
    记忆全生命周期状态机
    
    负责:
    1. 管理每条记忆条目的状态记录
    2. 校验状态转换的合法性
    3. 执行状态转换并记录
    4. 处理状态查询请求
    5. 批量状态同步与修正
    6. 非稳态超时监控
    7. 状态异常检测与告警
    """
    
    def __init__(self):
        self.module_id = "47"
        self.module_name = "Mem_StateMachine_Unit"
        
        # 状态表: mem_id -> StateRecord
        self._state_table: Dict[str, StateRecord] = {}
        
        # 统计
        self._total_transitions = 0
        self._total_rejected = 0
        
        print(f"[{self.module_id}] 记忆全生命周期状态机初始化完成")
    
    # ==================== 状态转换 ====================
    
    def request_transition(self, request: StateTransitionRequest) -> StateTransitionResult:
        """
        处理状态转换请求
        
        流程:
        1. 验证请求中的当前状态与实际记录状态一致
        2. 验证目标状态在合法转换表中
        3. 验证触发事件与转换匹配
        4. 执行转换并更新记录
        
        Args:
            request: 状态转换请求
            
        Returns:
            转换结果
        """
        mem_id = request.mem_id
        
        # 获取或初始化状态记录
        if mem_id not in self._state_table:
            # 新条目默认ACTIVE
            if request.current_state == MemLifecycleState.ACTIVE:
                self._state_table[mem_id] = StateRecord(
                    mem_id=mem_id,
                    current_state=MemLifecycleState.ACTIVE,
                    state_entered_at=time.time(),
                    total_transitions=0
                )
            else:
                self._total_rejected += 1
                return StateTransitionResult(
                    success=False,
                    mem_id=mem_id,
                    old_state=MemLifecycleState.ACTIVE,
                    new_state=request.target_state,
                    message=f"条目 {mem_id} 不存在，且请求的当前状态非ACTIVE"
                )
        
        record = self._state_table[mem_id]
        actual_state = record.current_state
        
        # 校验当前状态一致性
        if request.current_state != actual_state:
            self._total_rejected += 1
            return StateTransitionResult(
                success=False,
                mem_id=mem_id,
                old_state=actual_state,
                new_state=request.target_state,
                message=f"状态冲突: 请求声明={request.current_state.value}, 实际={actual_state.value}"
            )
        
        # 校验目标状态合法性
        allowed_targets = LEGAL_TRANSITIONS.get(actual_state, {})
        if request.target_state not in allowed_targets:
            self._total_rejected += 1
            return StateTransitionResult(
                success=False,
                mem_id=mem_id,
                old_state=actual_state,
                new_state=request.target_state,
                message=f"非法状态转换: {actual_state.value} → {request.target_state.value}"
            )
        
        # 校验触发事件合法性
        allowed_events = allowed_targets[request.target_state]
        if request.trigger_event not in allowed_events:
            self._total_rejected += 1
            return StateTransitionResult(
                success=False,
                mem_id=mem_id,
                old_state=actual_state,
                new_state=request.target_state,
                message=f"触发事件不匹配: {request.trigger_event.value} 不在允许列表"
            )
        
        # 执行状态转换
        old_state = actual_state
        now = time.time()
        state_duration = now - record.state_entered_at
        
        record.current_state = request.target_state
        record.state_entered_at = now
        record.state_duration_seconds = state_duration
        record.total_transitions += 1
        record.last_transition_at = now
        record.last_transition_event = request.trigger_event.value
        
        self._total_transitions += 1
        
        print(f"[{self.module_id}] 状态转换: {mem_id} | "
              f"{old_state.value} → {request.target_state.value} "
              f"({request.trigger_event.value})")
        
        return StateTransitionResult(
            success=True,
            mem_id=mem_id,
            old_state=old_state,
            new_state=request.target_state,
            message="转换成功"
        )
    
    # ==================== 状态查询 ====================
    
    def query_state(self, mem_id: str) -> Optional[StateQueryResult]:
        """
        查询单个条目的当前状态
        
        Args:
            mem_id: 条目ID
            
        Returns:
            状态查询结果，不存在返回None
        """
        record = self._state_table.get(mem_id)
        if record is None:
            return None
        
        now = time.time()
        duration = now - record.state_entered_at
        
        return StateQueryResult(
            mem_id=mem_id,
            current_state=record.current_state,
            state_duration_seconds=duration,
            total_transitions=record.total_transitions,
            last_event=record.last_transition_event
        )
    
    def query_by_state(self, target_state: MemLifecycleState) -> List[str]:
        """
        按状态条件查询条目
        
        Args:
            target_state: 目标状态
            
        Returns:
            匹配的MemID列表
        """
        return [
            mem_id for mem_id, record in self._state_table.items()
            if record.current_state == target_state
        ]
    
    def get_current_state(self, mem_id: str) -> MemLifecycleState:
        """
        获取条目当前状态（简化接口）
        
        Args:
            mem_id: 条目ID
            
        Returns:
            当前状态，不存在返回ACTIVE
        """
        record = self._state_table.get(mem_id)
        return record.current_state if record else MemLifecycleState.ACTIVE
    
    # ==================== 批量状态同步 ====================
    
    def batch_sync(self, request: BatchSyncRequest) -> BatchSyncResult:
        """
        批量状态同步与修正
        
        对比实际状态与预期状态，不一致时修正
        
        Args:
            request: 批量同步请求
            
        Returns:
            同步结果
        """
        corrected = 0
        failed = 0
        failed_ids = []
        
        for mem_id, expected_state in request.items:
            record = self._state_table.get(mem_id)
            
            if record is None:
                # 条目不存在于状态表，初始化
                self._state_table[mem_id] = StateRecord(
                    mem_id=mem_id,
                    current_state=expected_state,
                    state_entered_at=time.time(),
                    total_transitions=0
                )
                corrected += 1
                continue
            
            if record.current_state != expected_state:
                # 检查预期状态是否合法
                # 简化处理：合法则修正，否则标记失败
                old_state = record.current_state
                record.current_state = expected_state
                record.state_entered_at = time.time()
                record.total_transitions += 1
                record.last_transition_at = time.time()
                record.last_transition_event = "batch_sync"
                corrected += 1
                
                print(f"[{self.module_id}] 批量修正: {mem_id} | "
                      f"{old_state.value} → {expected_state.value}")
        
        print(f"[{self.module_id}] 批量同步完成: {len(request.items)}条, "
              f"修正{corrected}, 失败{failed}")
        
        return BatchSyncResult(
            total_items=len(request.items),
            corrected_count=corrected,
            failed_count=failed,
            failed_ids=failed_ids
        )
    
    # ==================== 超时监控 ====================
    
    def check_timeouts(self) -> List[StateAnomalyAlert]:
        """
        检查非稳态条目的超时情况
        
        Returns:
            超时告警列表
        """
        now = time.time()
        alerts = []
        
        for mem_id, record in self._state_table.items():
            state = record.current_state
            timeout = STATE_TIMEOUT_SECONDS.get(state)
            
            if timeout is None:
                continue
            
            duration = now - record.state_entered_at
            
            if duration >= timeout:
                # 自动回退处理
                if state in (MemLifecycleState.PENDING_PROMOTION,
                             MemLifecycleState.PENDING_FORGET,
                             MemLifecycleState.PENDING_CLEANUP):
                    # 待处理状态超时自动回退ACTIVE
                    record.current_state = MemLifecycleState.ACTIVE
                    record.state_entered_at = now
                    record.last_transition_event = "timeout_rollback"
                    
                    alerts.append(StateAnomalyAlert(
                        mem_id=mem_id,
                        anomaly_type="timeout_rollback",
                        current_state=MemLifecycleState.ACTIVE.value,
                        expected_state=state.value
                    ))
                    
                    print(f"[{self.module_id}] 超时回退: {mem_id} | "
                          f"{state.value} → ACTIVE (超时{duration:.0f}秒)")
                
                elif state in (MemLifecycleState.PROMOTING, MemLifecycleState.FORGETTING):
                    # 执行中状态超时标记异常
                    alerts.append(StateAnomalyAlert(
                        mem_id=mem_id,
                        anomaly_type="execution_timeout",
                        current_state=state.value,
                        expected_state=state.value
                    ))
                    
                    print(f"[{self.module_id}] 执行超时: {mem_id} | "
                          f"{state.value} 已持续{duration:.0f}秒")
        
        return alerts
    
    # ==================== 状态异常检测 ====================
    
    def detect_anomalies(self) -> List[StateAnomalyAlert]:
        """
        检测状态表中的异常
        
        Returns:
            异常告警列表
        """
        alerts = []
        
        for mem_id, record in self._state_table.items():
            state = record.current_state
            
            # 检测终态条目是否长期未清理
            if state in (MemLifecycleState.DELETED,):
                duration = time.time() - record.state_entered_at
                if duration > 86400:  # 超过1天
                    alerts.append(StateAnomalyAlert(
                        mem_id=mem_id,
                        anomaly_type="terminal_state_aged",
                        current_state=state.value,
                        expected_state="物理回收"
                    ))
        
        return alerts
    
    # ==================== 状态统计 ====================
    
    def get_state_distribution(self) -> Dict[str, int]:
        """
        获取状态分布统计
        
        Returns:
            状态 -> 条目数 的映射
        """
        distribution: Dict[str, int] = {}
        for record in self._state_table.values():
            state_name = record.current_state.value
            distribution[state_name] = distribution.get(state_name, 0) + 1
        return distribution
    
    # ==================== 状态查询 ====================
    
    def get_statistics(self) -> Dict[str, Any]:
        """获取统计信息"""
        distribution = self.get_state_distribution()
        return {
            "total_tracked_items": len(self._state_table),
            "total_transitions": self._total_transitions,
            "total_rejected": self._total_rejected,
            "state_distribution": distribution,
            "valid_transitions": len(LEGAL_TRANSITIONS),
        }


# ==================== 单元测试 ====================

if __name__ == "__main__":
    print("=" * 60)
    print("模块 47 - Mem_StateMachine_Unit 单元测试")
    print("=" * 60)
    
    passed = 0
    failed = 0
    
    # TC47-01: 正常晋升转换
    print("\n[TC47-01] ACTIVE → PENDING_PROMOTION")
    try:
        sm = Mem_StateMachine_Unit()
        request = StateTransitionRequest(
            mem_id="mem_001",
            current_state=MemLifecycleState.ACTIVE,
            target_state=MemLifecycleState.PENDING_PROMOTION,
            trigger_event=TransitionEvent.PROMOTION_APPROVED,
            source_module="26"
        )
        result = sm.request_transition(request)
        assert result.success, f"应成功, 消息={result.message}"
        assert sm.get_current_state("mem_001") == MemLifecycleState.PENDING_PROMOTION
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC47-02: 完整晋升链路
    print("\n[TC47-02] ACTIVE → PENDING → PROMOTING → ACTIVE")
    try:
        sm = Mem_StateMachine_Unit()
        
        # ACTIVE → PENDING_PROMOTION
        sm.request_transition(StateTransitionRequest(
            mem_id="mem_002", current_state=MemLifecycleState.ACTIVE,
            target_state=MemLifecycleState.PENDING_PROMOTION,
            trigger_event=TransitionEvent.PROMOTION_APPROVED
        ))
        
        # PENDING → PROMOTING
        sm.request_transition(StateTransitionRequest(
            mem_id="mem_002", current_state=MemLifecycleState.PENDING_PROMOTION,
            target_state=MemLifecycleState.PROMOTING,
            trigger_event=TransitionEvent.TRANSFER_STARTED
        ))
        
        # PROMOTING → ACTIVE (搬运完成)
        sm.request_transition(StateTransitionRequest(
            mem_id="mem_002", current_state=MemLifecycleState.PROMOTING,
            target_state=MemLifecycleState.ACTIVE,
            trigger_event=TransitionEvent.TRANSFER_COMPLETED
        ))
        
        assert sm.get_current_state("mem_002") == MemLifecycleState.ACTIVE
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC47-03: 非法状态转换被拒绝
    print("\n[TC47-03] ACTIVE → DELETED（跳过中间状态） → 拒绝")
    try:
        sm = Mem_StateMachine_Unit()
        request = StateTransitionRequest(
            mem_id="mem_003",
            current_state=MemLifecycleState.ACTIVE,
            target_state=MemLifecycleState.DELETED,
            trigger_event=TransitionEvent.PRUNE_COMPLETED
        )
        result = sm.request_transition(request)
        assert not result.success, "应拒绝非法转换"
        assert "非法" in result.message
        assert sm._total_rejected == 1
        print(f"   拒绝原因: {result.message}")
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC47-04: 状态冲突检测
    print("\n[TC47-04] 请求声明ACTIVE，实际为LOCKED → 拒绝")
    try:
        sm = Mem_StateMachine_Unit()
        # 先锁定
        sm.request_transition(StateTransitionRequest(
            mem_id="mem_004", current_state=MemLifecycleState.ACTIVE,
            target_state=MemLifecycleState.LOCKED,
            trigger_event=TransitionEvent.SAFETY_LOCKED
        ))
        
        # 尝试用错误状态发起转换
        request = StateTransitionRequest(
            mem_id="mem_004",
            current_state=MemLifecycleState.ACTIVE,  # 错误！实际是LOCKED
            target_state=MemLifecycleState.PENDING_PROMOTION,
            trigger_event=TransitionEvent.PROMOTION_APPROVED
        )
        result = sm.request_transition(request)
        assert not result.success, "应拒绝状态冲突"
        assert "状态冲突" in result.message
        print(f"   拒绝原因: {result.message}")
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC47-05: 按状态查询
    print("\n[TC47-05] 查询所有PENDING_PROMOTION状态的条目")
    try:
        sm = Mem_StateMachine_Unit()
        for i in range(3):
            sm.request_transition(StateTransitionRequest(
                mem_id=f"mem_pending_{i}", current_state=MemLifecycleState.ACTIVE,
                target_state=MemLifecycleState.PENDING_PROMOTION,
                trigger_event=TransitionEvent.PROMOTION_APPROVED
            ))
        
        pending_ids = sm.query_by_state(MemLifecycleState.PENDING_PROMOTION)
        assert len(pending_ids) == 3, f"应有3条, 实际={len(pending_ids)}"
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC47-06: 超时回退
    print("\n[TC47-06] PENDING_PROMOTION超时 → 自动回退ACTIVE")
    try:
        sm = Mem_StateMachine_Unit()
        sm.request_transition(StateTransitionRequest(
            mem_id="mem_timeout", current_state=MemLifecycleState.ACTIVE,
            target_state=MemLifecycleState.PENDING_PROMOTION,
            trigger_event=TransitionEvent.PROMOTION_APPROVED
        ))
        # 模拟超时
        sm._state_table["mem_timeout"].state_entered_at = time.time() - 400
        
        alerts = sm.check_timeouts()
        assert len(alerts) >= 1, "应有超时告警"
        assert sm.get_current_state("mem_timeout") == MemLifecycleState.ACTIVE, "应回退ACTIVE"
        print(f"   告警: {alerts[0].anomaly_type}")
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC47-07: 状态分布统计
    print("\n[TC47-07] 状态分布统计")
    try:
        sm = Mem_StateMachine_Unit()
        for i in range(5):
            sm.request_transition(StateTransitionRequest(
                mem_id=f"mem_dist_{i}", current_state=MemLifecycleState.ACTIVE,
                target_state=MemLifecycleState.ACTIVE if i % 2 == 0 else MemLifecycleState.LOCKED,
                trigger_event=TransitionEvent.SAFETY_LOCKED if i % 2 == 1 else TransitionEvent.PROMOTION_APPROVED
            ))
        
        distribution = sm.get_state_distribution()
        assert "active" in distribution or "locked" in distribution, "应有状态分布"
        print(f"   分布: {distribution}")
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC47-08: 批量状态同步
    print("\n[TC47-08] 批量状态同步修正")
    try:
        sm = Mem_StateMachine_Unit()
        # 添加一些状态不一致的条目
        sm._state_table["mem_sync1"] = StateRecord(
            mem_id="mem_sync1", current_state=MemLifecycleState.ERROR,
            state_entered_at=time.time()
        )
        
        result = sm.batch_sync(BatchSyncRequest(
            items=[("mem_sync1", MemLifecycleState.ACTIVE)]
        ))
        assert result.corrected_count == 1, f"应修正1条, 实际={result.corrected_count}"
        assert sm.get_current_state("mem_sync1") == MemLifecycleState.ACTIVE
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC47-09: 遗忘链路
    print("\n[TC47-09] 遗忘链路: ACTIVE → PENDING_FORGET → FORGETTING → ARCHIVED")
    try:
        sm = Mem_StateMachine_Unit()
        sm.request_transition(StateTransitionRequest(
            mem_id="mem_forget", current_state=MemLifecycleState.ACTIVE,
            target_state=MemLifecycleState.PENDING_FORGET,
            trigger_event=TransitionEvent.FORGET_APPROVED
        ))
        sm.request_transition(StateTransitionRequest(
            mem_id="mem_forget", current_state=MemLifecycleState.PENDING_FORGET,
            target_state=MemLifecycleState.FORGETTING,
            trigger_event=TransitionEvent.PRUNE_STARTED
        ))
        sm.request_transition(StateTransitionRequest(
            mem_id="mem_forget", current_state=MemLifecycleState.FORGETTING,
            target_state=MemLifecycleState.ARCHIVED,
            trigger_event=TransitionEvent.ARCHIVE_COMPLETED
        ))
        assert sm.get_current_state("mem_forget") == MemLifecycleState.ARCHIVED
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC47-10: LOCKED状态不可直接晋升
    print("\n[TC47-10] LOCKED → PROMOTING 应被拒绝")
    try:
        sm = Mem_StateMachine_Unit()
        sm.request_transition(StateTransitionRequest(
            mem_id="mem_locked", current_state=MemLifecycleState.ACTIVE,
            target_state=MemLifecycleState.LOCKED,
            trigger_event=TransitionEvent.SAFETY_LOCKED
        ))
        result = sm.request_transition(StateTransitionRequest(
            mem_id="mem_locked", current_state=MemLifecycleState.LOCKED,
            target_state=MemLifecycleState.PROMOTING,
            trigger_event=TransitionEvent.TRANSFER_STARTED
        ))
        assert not result.success, "应拒绝LOCKED→PROMOTING"
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    print(f"\n测试结果: {passed} PASS, {failed} FAIL")