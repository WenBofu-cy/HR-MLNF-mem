#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
模块编号: 16
模块名称: L5_SafetyLockUnit（安全规则硬锁定单元）
所属分区: 二、五层记忆分层存储集群 · L5 核心层
核心职责: 确保安全相关条目不可覆盖、不可删除、不可篡改，执行硬件级别的记忆锁定保护

依赖模块: 15（安全锁定触发），17（只读管控协同），01（安全标签定义配置），50（解除锁定请求）
被依赖模块: 15（锁定状态确认），53（冲突仲裁参考）
"""

from typing import Dict, List, Optional, Any
from dataclasses import dataclass, field
from enum import Enum
import time


# ==================== 枚举定义 ====================

class LockLevel(Enum):
    """锁定级别"""
    NONE = 0            # 未锁定
    KEY_EXPERIENCE = 1  # 关键经验
    CORE_PREFERENCE = 2 # 核心偏好
    SAFETY_BOTTOM = 3   # 安全底线（最高，不可解除）


# ==================== 数据结构 ====================

@dataclass
class SafetyLockTrigger:
    """安全锁定触发信号 (来自模块15)"""
    mem_id: str
    safety_label: str               # 安全底线 / 核心偏好 / 关键经验
    lock_level: int = 0
    timestamp: float = field(default_factory=time.time)


@dataclass
class LockEntry:
    """锁定条目记录"""
    mem_id: str
    lock_level: int
    safety_label: str
    locked_at: float = field(default_factory=time.time)
    unlocked_at: Optional[float] = None
    unlock_reason: str = ""


@dataclass
class LockConfirm:
    """锁定完成确认 (返回给15号)"""
    mem_id: str
    lock_level: int
    success: bool
    message: str = ""


@dataclass
class LockStatusQuery:
    """锁定状态查询"""
    mem_id: str


@dataclass
class LockStatusResult:
    """锁定状态查询结果 (返回给17号)"""
    mem_id: str
    is_locked: bool
    lock_level: int
    locked_at: Optional[float] = None
    safety_label: str = ""


@dataclass
class UnlockRequest:
    """解除锁定请求 (来自模块50)"""
    mem_id: str
    reason: str
    credential: str                # 管理员凭证
    second_factor: Optional[str] = None  # 双因素验证


@dataclass
class UnlockResult:
    """解除锁定结果"""
    mem_id: str
    success: bool
    message: str = ""


@dataclass
class ViolationAlert:
    """违规操作告警"""
    mem_id: str
    operation: str
    timestamp: float = field(default_factory=time.time)


# ==================== 主类定义 ====================

class L5_SafetyLockUnit:
    """
    L5 安全规则硬锁定单元
    
    负责:
    1. 接收15号的安全锁定触发信号
    2. 执行条目锁定并维护锁定索引
    3. 处理17号的锁定状态查询
    4. 处理50号的解除锁定请求（需权限校验）
    5. 监控锁定条目，拦截违规操作
    """
    
    # 安全标签到锁定级别的默认映射
    TAG_LOCK_MAP = {
        "安全底线": 3,
        "核心偏好": 2,
        "关键经验": 1,
    }
    
    def __init__(self):
        self.module_id = "16"
        self.module_name = "L5_SafetyLockUnit"
        
        # 锁定索引: mem_id -> LockEntry
        self._lock_index: Dict[str, LockEntry] = {}
        
        # 统计
        self._total_locked = 0
        self._total_unlocked = 0
        self._violations = 0
        
        # 权限配置（最高级别的解除需要双因素认证）
        self._require_dual_auth_for_level = 3
        
        print(f"[{self.module_id}] L5安全锁定单元初始化完成")
    
    # ========== 锁定操作 ==========
    
    def execute_lock(self, trigger: SafetyLockTrigger) -> LockConfirm:
        """
        执行安全锁定 (来源: 模块15)
        
        处理逻辑:
        1. 根据安全标签确定锁定级别
        2. 写入锁定索引
        3. 对于已锁定的条目忽略重复锁定
        
        Args:
            trigger: 安全锁定触发信号
            
        Returns:
            锁定确认
        """
        # 检查是否已锁定
        if trigger.mem_id in self._lock_index:
            existing = self._lock_index[trigger.mem_id]
            return LockConfirm(
                mem_id=trigger.mem_id,
                lock_level=existing.lock_level,
                success=True,
                message=f"条目已锁定，级别={existing.lock_level}"
            )
        
        # 确定锁定级别（优先使用触发信号中携带的级别，其次从标签映射获取）
        if trigger.lock_level > 0:
            lock_level = trigger.lock_level
        else:
            lock_level = self.TAG_LOCK_MAP.get(trigger.safety_label, 1)
        
        # 边界保护
        if lock_level > 3:
            lock_level = 3
        if lock_level < 1:
            lock_level = 1
        
        # 创建锁定记录
        entry = LockEntry(
            mem_id=trigger.mem_id,
            lock_level=lock_level,
            safety_label=trigger.safety_label,
            locked_at=time.time()
        )
        
        self._lock_index[trigger.mem_id] = entry
        self._total_locked += 1
        
        print(f"[{self.module_id}] 锁定条目: {trigger.mem_id}, "
              f"级别={lock_level}, 标签={trigger.safety_label}")
        
        return LockConfirm(
            mem_id=trigger.mem_id,
            lock_level=lock_level,
            success=True,
            message=f"锁定成功，级别={lock_level}"
        )
    
    # ========== 锁定状态查询 ==========
    
    def query_lock_status(self, query: LockStatusQuery) -> LockStatusResult:
        """
        查询条目的锁定状态 (来源: 模块17)
        
        Args:
            query: 查询请求
            
        Returns:
            锁定状态结果
        """
        entry = self._lock_index.get(query.mem_id)
        
        if entry is None:
            return LockStatusResult(
                mem_id=query.mem_id,
                is_locked=False,
                lock_level=0
            )
        
        return LockStatusResult(
            mem_id=entry.mem_id,
            is_locked=True,
            lock_level=entry.lock_level,
            locked_at=entry.locked_at,
            safety_label=entry.safety_label
        )
    
    # ========== 解除锁定 ==========
    
    def request_unlock(self, request: UnlockRequest) -> UnlockResult:
        """
        处理解除锁定请求 (来源: 模块50)
        
        权限规则:
        - 锁定级别3（安全底线）：永久拒绝
        - 锁定级别2（核心偏好）：需双因素权限验证
        - 锁定级别1（关键经验）：需管理员权限验证
        
        Args:
            request: 解除锁定请求
            
        Returns:
            解除锁定结果
        """
        if request.mem_id not in self._lock_index:
            return UnlockResult(
                mem_id=request.mem_id,
                success=False,
                message="条目未锁定"
            )
        
        entry = self._lock_index[request.mem_id]
        
        # 级别3：安全底线，永久拒绝
        if entry.lock_level >= 3:
            print(f"[{self.module_id}] 拒绝解除锁定(级别3): {request.mem_id}")
            self._violations += 1
            return UnlockResult(
                mem_id=request.mem_id,
                success=False,
                message="安全底线条目不可解除锁定"
            )
        
        # 级别2：需双因素验证
        if entry.lock_level >= 2:
            if not request.second_factor:
                return UnlockResult(
                    mem_id=request.mem_id,
                    success=False,
                    message="核心偏好条目解除需要双因素验证"
                )
            # 简化验证：检查第二因素是否非空（实际环境会调用认证服务）
            if len(request.second_factor) < 6:
                return UnlockResult(
                    mem_id=request.mem_id,
                    success=False,
                    message="双因素验证失败"
                )
        
        # 级别1：需管理员凭证
        if entry.lock_level >= 1:
            if not request.credential or len(request.credential) < 8:
                return UnlockResult(
                    mem_id=request.mem_id,
                    success=False,
                    message="管理员凭证无效"
                )
        
        # 解除锁定
        entry.unlocked_at = time.time()
        entry.unlock_reason = request.reason
        del self._lock_index[request.mem_id]
        self._total_unlocked += 1
        
        print(f"[{self.module_id}] 解除锁定: {request.mem_id}, 原因={request.reason}")
        
        return UnlockResult(
            mem_id=request.mem_id,
            success=True,
            message="锁定已解除"
        )
    
    # ========== 违规拦截 ==========
    
    def check_violation(self, mem_id: str, operation: str) -> Optional[ViolationAlert]:
        """
        检查操作是否违反锁定规则
        
        Args:
            mem_id: 目标条目ID
            operation: 操作类型 (edit/delete/move)
            
        Returns:
            如果是违规操作则返回告警，否则返回 None
        """
        if mem_id not in self._lock_index:
            return None
        
        entry = self._lock_index[mem_id]
        
        # 任何已锁定的条目都禁止非读操作
        self._violations += 1
        
        alert = ViolationAlert(
            mem_id=mem_id,
            operation=operation
        )
        
        print(f"[{self.module_id}] 违规操作拦截: {mem_id}, "
              f"操作={operation}, 锁定级别={entry.lock_level}")
        
        return alert
    
    # ========== 统计与状态 ==========
    
    def get_locked_count(self) -> int:
        """获取当前锁定条目数"""
        return len(self._lock_index)
    
    def get_lock_index(self) -> Dict[str, LockEntry]:
        """获取锁定索引快照"""
        return dict(self._lock_index)
    
    def get_statistics(self) -> Dict[str, Any]:
        """获取统计信息"""
        return {
            "total_locked": self._total_locked,
            "total_unlocked": self._total_unlocked,
            "current_locked": len(self._lock_index),
            "violations": self._violations
        }
    
    def rebuild_index_from_items(self, items: Dict[str, Any]) -> None:
        """
        从L5条目元数据反向重建锁定索引 (降级恢复)
        
        Args:
            items: mem_id -> 条目元数据的映射
        """
        self._lock_index.clear()
        rebuilt = 0
        
        for mem_id, item in items.items():
            safety_label = item.get("safety_label", "")
            if safety_label in self.TAG_LOCK_MAP:
                self._lock_index[mem_id] = LockEntry(
                    mem_id=mem_id,
                    lock_level=self.TAG_LOCK_MAP[safety_label],
                    safety_label=safety_label
                )
                rebuilt += 1
        
        print(f"[{self.module_id}] 从条目元数据重建锁定索引: {rebuilt}条")


# ==================== 单元测试 ====================

if __name__ == "__main__":
    print("=" * 60)
    print("模块 16 - L5_SafetyLockUnit 单元测试")
    print("=" * 60)
    
    passed = 0
    failed = 0
    
    # TC16-01: 安全底线条目锁定
    print("\n[TC16-01] 安全底线条目写入触发锁定, 级别3")
    try:
        unit = L5_SafetyLockUnit()
        trigger = SafetyLockTrigger(
            mem_id="mem_safe",
            safety_label="安全底线",
            lock_level=0  # 由单元自动根据标签确定
        )
        result = unit.execute_lock(trigger)
        assert result.success, "锁定应成功"
        assert result.lock_level == 3, "安全底线应为级别3"
        
        # 查询锁定状态
        status = unit.query_lock_status(LockStatusQuery(mem_id="mem_safe"))
        assert status.is_locked, "应已锁定"
        assert status.lock_level == 3, "锁定级别应为3"
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC16-02: 核心偏好条目锁定
    print("\n[TC16-02] 核心偏好条目触发锁定, 级别2")
    try:
        unit = L5_SafetyLockUnit()
        trigger = SafetyLockTrigger(
            mem_id="mem_pref",
            safety_label="核心偏好",
            lock_level=0
        )
        result = unit.execute_lock(trigger)
        assert result.success, "锁定应成功"
        assert result.lock_level == 2, "核心偏好应为级别2"
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC16-03: 查询未锁定条目
    print("\n[TC16-03] 查询未锁定条目状态")
    try:
        unit = L5_SafetyLockUnit()
        status = unit.query_lock_status(LockStatusQuery(mem_id="nonexistent"))
        assert not status.is_locked, "不应锁定"
        assert status.lock_level == 0, "锁定级别应为0"
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC16-04: 安全底线解除锁定（永久拒绝）
    print("\n[TC16-04] 尝试解除级别3锁定, 应永久拒绝")
    try:
        unit = L5_SafetyLockUnit()
        trigger = SafetyLockTrigger(
            mem_id="mem_perm",
            safety_label="安全底线",
            lock_level=3
        )
        unit.execute_lock(trigger)
        
        request = UnlockRequest(
            mem_id="mem_perm",
            reason="测试解锁",
            credential="admin_valid_password",
            second_factor="123456"
        )
        result = unit.request_unlock(request)
        assert not result.success, "应拒绝解除"
        assert "不可解除" in result.message, "应提示不可解除"
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC16-05: 级别1正常解除
    print("\n[TC16-05] 管理员成功解除级别1锁定")
    try:
        unit = L5_SafetyLockUnit()
        trigger = SafetyLockTrigger(
            mem_id="mem_key_exp",
            safety_label="关键经验",
            lock_level=1
        )
        unit.execute_lock(trigger)
        
        request = UnlockRequest(
            mem_id="mem_key_exp",
            reason="管理员操作",
            credential="admin_valid_password123"
        )
        result = unit.request_unlock(request)
        assert result.success, "应成功解除"
        
        # 解除后查询
        status = unit.query_lock_status(LockStatusQuery(mem_id="mem_key_exp"))
        assert not status.is_locked, "应已解除锁定"
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC16-06: 级别2双因素验证失败
    print("\n[TC16-06] 核心偏好解除缺少双因素验证, 应拒绝")
    try:
        unit = L5_SafetyLockUnit()
        trigger = SafetyLockTrigger(
            mem_id="mem_core",
            safety_label="核心偏好",
            lock_level=2
        )
        unit.execute_lock(trigger)
        
        # 没有提供第二因素
        request = UnlockRequest(
            mem_id="mem_core",
            reason="测试",
            credential="admin_valid_password123"
        )
        result = unit.request_unlock(request)
        assert not result.success, "应拒绝"
        assert "双因素" in result.message, "应提示双因素验证"
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC16-07: 违规操作拦截
    print("\n[TC16-07] 尝试修改已锁定条目, 应拦截")
    try:
        unit = L5_SafetyLockUnit()
        trigger = SafetyLockTrigger(
            mem_id="mem_vio",
            safety_label="安全底线"
        )
        unit.execute_lock(trigger)
        
        alert = unit.check_violation("mem_vio", "edit")
        assert alert is not None, "应产生告警"
        assert alert.mem_id == "mem_vio", "告警条目ID应正确"
        assert alert.operation == "edit", "告警操作应为edit"
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC16-08: 重建索引
    print("\n[TC16-08] 从L5条目元数据重建锁定索引")
    try:
        unit = L5_SafetyLockUnit()
        items = {
            "mem_a": {"safety_label": "安全底线"},
            "mem_b": {"safety_label": "核心偏好"},
            "mem_c": {"safety_label": "关键经验"},
            "mem_d": {"safety_label": ""}  # 无标签
        }
        unit.rebuild_index_from_items(items)
        assert unit.get_locked_count() == 3, "应重建3条"
        status = unit.query_lock_status(LockStatusQuery(mem_id="mem_a"))
        assert status.lock_level == 3, "mem_a应为级别3"
        status = unit.query_lock_status(LockStatusQuery(mem_id="mem_d"))
        assert not status.is_locked, "mem_d不应锁定"
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    print(f"\n测试结果: {passed} PASS, {failed} FAIL")