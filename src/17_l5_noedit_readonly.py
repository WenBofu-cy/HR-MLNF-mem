#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
模块编号: 17
模块名称: L5_NoEdit&ReadOnly_Unit（核心记忆防篡改+高层只读管控）
所属分区: 二、五层记忆分层存储集群 · L5 核心层
核心职责: 实施 L5 层严格的只读访问控制，确保核心记忆不被篡改，所有写入操作必须经过权限校验

依赖模块: 15（只读管控触发），16（锁定状态查询），01（权限白名单配置）
被依赖模块: 15（写入权限校验），44（检索授权），50（编辑管控协同），52（导出授权）
"""

from typing import Dict, List, Optional, Any, Set
from dataclasses import dataclass, field
from enum import Enum
import time


# ==================== 枚举定义 ====================

class Permission(Enum):
    """权限级别"""
    READ_ONLY = "read_only"           # 只读
    READ_WRITE = "read_write"        # 可读可写（仅管理员）
    FULL_ACCESS = "full_access"      # 完全访问（仅超级管理员）


class Operation(Enum):
    """操作类型"""
    READ = "read"
    WRITE = "write"
    EDIT = "edit"
    DELETE = "delete"
    EXPORT = "export"
    MOVE = "move"


class AuthSource(Enum):
    """授权来源"""
    AUTO = "auto"                   # 系统自动
    ADMIN = "admin"                 # 管理员
    SUPER_ADMIN = "super_admin"    # 超级管理员


# ==================== 数据结构 ====================

@dataclass
class ReadOnlyTrigger:
    """只读管控触发信号 (来自模块15)"""
    mem_id: str
    source_path: str = "promotion"
    timestamp: float = field(default_factory=time.time)


@dataclass
class PermissionRecord:
    """条目权限记录"""
    mem_id: str
    permission: Permission = Permission.READ_ONLY
    auth_source: AuthSource = AuthSource.AUTO
    allowed_readers: Set[str] = field(default_factory=lambda: {"ALL"})
    created_at: float = field(default_factory=time.time)


@dataclass
class WritePermissionRequest:
    """写入权限校验请求 (来自模块15)"""
    mem_id: str
    operation: Operation
    source: str = ""              # 请求来源模块
    credential: str = ""          # 操作者凭证


@dataclass
class PermissionResult:
    """权限校验结果"""
    mem_id: str
    allowed: bool
    reason: str = ""              # 拒绝原因(如有)
    timestamp: float = field(default_factory=time.time)


@dataclass
class ReadAuthRequest:
    """读取授权请求 (来自模块44)"""
    mem_id: str
    source_module: str
    credential: str = ""


@dataclass
class ExportAuthRequest:
    """导出授权请求 (来自模块52)"""
    mem_id: str
    export_scope: str             # 导出范围
    credential: str = ""
    second_factor: Optional[str] = None


@dataclass
class EditAuthRequest:
    """编辑授权请求 (来自模块50)"""
    mem_id: str
    edit_content: Dict[str, Any]
    credential: str = ""


@dataclass
class ViolationAlert:
    """违规访问告警"""
    mem_id: str
    operation: str
    source: str
    reason: str
    timestamp: float = field(default_factory=time.time)


@dataclass
class PermissionStats:
    """权限管控统计"""
    total_checks: int = 0
    allowed_count: int = 0
    denied_count: int = 0
    violation_count: int = 0


# ==================== 主类定义 ====================

class L5_NoEditReadOnlyUnit:
    """
    L5 核心记忆防篡改与只读管控单元
    
    负责:
    1. 为每个新写入的L5条目初始化只读权限
    2. 处理15号的写入权限校验请求
    3. 处理44号的读取授权请求
    4. 处理52号的导出授权请求
    5. 处理50号的编辑授权请求
    6. 监控并记录所有违规访问
    """
    
    # 默认权限缓存时间（秒）
    PERMISSION_CACHE_TTL = 5.0
    
    # 锁定级别到最低权限要求的映射
    LOCK_LEVEL_PERMISSION = {
        3: AuthSource.SUPER_ADMIN,  # 安全底线 - 需要超级管理员
        2: AuthSource.ADMIN,         # 核心偏好 - 需要管理员
        1: AuthSource.ADMIN,         # 关键经验 - 需要管理员
    }
    
    # 可信来源模块白名单
    TRUSTED_SOURCES = {
        "01", "02", "03", "06", "09", "12", "15",
        "16", "17", "44", "50", "52", "55"
    }
    
    def __init__(self):
        self.module_id = "17"
        self.module_name = "L5_NoEdit&ReadOnly_Unit"
        
        # 权限记录表: mem_id -> PermissionRecord
        self._permission_table: Dict[str, PermissionRecord] = {}
        
        # 权限校验缓存 (5秒内重复请求直接返回)
        self._permission_cache: Dict[str, PermissionResult] = {}
        self._cache_timestamps: Dict[str, float] = {}
        
        # 统计
        self._stats = PermissionStats()
        self._violation_log: List[ViolationAlert] = []
        
        print(f"[{self.module_id}] L5只读管控单元初始化完成")
    
    # ========== 权限初始化 ==========
    
    def init_permission(self, trigger: ReadOnlyTrigger) -> PermissionRecord:
        """
        为新写入的L5条目初始化权限记录
        
        默认权限:
        - 权限类型: READ_ONLY
        - 授权来源: AUTO
        - 允许读取角色: ALL（所有经认证的内部模块）
        
        Args:
            trigger: 只读管控触发信号
            
        Returns:
            初始化的权限记录
        """
        if trigger.mem_id in self._permission_table:
            existing = self._permission_table[trigger.mem_id]
            print(f"[{self.module_id}] 权限记录已存在: {trigger.mem_id}")
            return existing
        
        record = PermissionRecord(
            mem_id=trigger.mem_id,
            permission=Permission.READ_ONLY,
            auth_source=AuthSource.AUTO,
            allowed_readers={"ALL"}
        )
        
        self._permission_table[trigger.mem_id] = record
        
        print(f"[{self.module_id}] 初始化权限: {trigger.mem_id}, "
              f"默认只读, 来源={trigger.source_path}")
        
        return record
    
    # ========== 写入权限校验 ==========
    
    def check_write_permission(
        self, request: WritePermissionRequest, lock_level: int = 0
    ) -> PermissionResult:
        """
        处理15号的写入权限校验请求
        
        规则:
        - L5条目默认只读，拒绝所有写入
        - 锁定级别3：无条件拒绝
        - 锁定级别2或1：需管理员凭证
        
        Args:
            request: 写入权限校验请求
            lock_level: 条目锁定级别(由16号查询获得)
            
        Returns:
            权限校验结果
        """
        self._stats.total_checks += 1
        
        # 缓存检查
        cache_key = f"write_{request.mem_id}_{request.operation.value}"
        cached = self._check_cache(cache_key)
        if cached:
            return cached
        
        # 锁定级别3：无条件拒绝
        if lock_level >= 3:
            result = PermissionResult(
                mem_id=request.mem_id,
                allowed=False,
                reason="条目已永久锁定(级别3)，不可写入"
            )
            self._record_denied(result)
            self._log_violation(request.mem_id, request.operation.value, request.source, result.reason)
            self._update_cache(cache_key, result)
            return result
        
        # 锁定级别2或1：需要管理员凭证
        if lock_level >= 1:
            if not request.credential or len(request.credential) < 8:
                result = PermissionResult(
                    mem_id=request.mem_id,
                    allowed=False,
                    reason=f"锁定条目(级别{lock_level})需要管理员凭证"
                )
                self._record_denied(result)
                self._log_violation(request.mem_id, request.operation.value, request.source, result.reason)
                self._update_cache(cache_key, result)
                return result
        
        # L5默认只读：拒绝所有写入（未锁定但无权限）
        if request.operation in (Operation.WRITE, Operation.EDIT, Operation.DELETE, Operation.MOVE):
            result = PermissionResult(
                mem_id=request.mem_id,
                allowed=False,
                reason="L5条目默认只读，禁止写入/编辑/删除/移动操作"
            )
            self._record_denied(result)
            self._log_violation(request.mem_id, request.operation.value, request.source, result.reason)
            self._update_cache(cache_key, result)
            return result
        
        # 读取操作：允许
        if request.operation == Operation.READ:
            return self._allow_and_cache(request.mem_id, cache_key)
        
        result = PermissionResult(
            mem_id=request.mem_id,
            allowed=False,
            reason=f"未知操作类型: {request.operation.value}"
        )
        self._record_denied(result)
        self._update_cache(cache_key, result)
        return result
    
    # ========== 读取授权 ==========
    
    def authorize_read(self, request: ReadAuthRequest) -> PermissionResult:
        """
        处理44号的读取授权请求
        
        规则:
        - 来源模块在可信白名单中 → 允许读取
        - 来源模块不在白名单中 → 拒绝读取
        
        Args:
            request: 读取授权请求
            
        Returns:
            授权结果
        """
        self._stats.total_checks += 1
        
        cache_key = f"read_{request.mem_id}_{request.source_module}"
        cached = self._check_cache(cache_key)
        if cached:
            return cached
        
        # 检查来源是否可信
        if request.source_module not in self.TRUSTED_SOURCES:
            result = PermissionResult(
                mem_id=request.mem_id,
                allowed=False,
                reason=f"来源模块 {request.source_module} 不在可信白名单中"
            )
            self._record_denied(result)
            self._log_violation(request.mem_id, "read", request.source_module, result.reason)
            self._update_cache(cache_key, result)
            return result
        
        # 权限记录存在性检查
        if request.mem_id not in self._permission_table:
            result = PermissionResult(
                mem_id=request.mem_id,
                allowed=False,
                reason="条目无权限记录"
            )
            self._record_denied(result)
            self._update_cache(cache_key, result)
            return result
        
        # 允许读取
        return self._allow_and_cache(request.mem_id, cache_key)
    
    # ========== 导出授权 ==========
    
    def authorize_export(self, request: ExportAuthRequest, lock_level: int = 0) -> PermissionResult:
        """
        处理52号的导出授权请求
        
        规则:
        - 锁定级别3：导出需双因素验证
        - 其他条目：管理员权限即可
        
        Args:
            request: 导出授权请求
            lock_level: 条目锁定级别
            
        Returns:
            授权结果
        """
        self._stats.total_checks += 1
        
        cache_key = f"export_{request.mem_id}"
        cached = self._check_cache(cache_key)
        if cached:
            return cached
        
        # 锁定级别3：需要双因素验证
        if lock_level >= 3:
            if not request.second_factor or len(request.second_factor) < 6:
                result = PermissionResult(
                    mem_id=request.mem_id,
                    allowed=False,
                    reason="安全底线条目导出需要双因素验证"
                )
                self._record_denied(result)
                self._update_cache(cache_key, result)
                return result
        
        # 凭证校验
        if not request.credential or len(request.credential) < 8:
            result = PermissionResult(
                mem_id=request.mem_id,
                allowed=False,
                reason="导出需要管理员凭证"
            )
            self._record_denied(result)
            self._update_cache(cache_key, result)
            return result
        
        return self._allow_and_cache(request.mem_id, cache_key)
    
    # ========== 编辑授权 ==========
    
    def authorize_edit(self, request: EditAuthRequest, lock_level: int = 0) -> PermissionResult:
        """
        处理50号的编辑授权请求
        
        规则:
        - 锁定级别3：无条件拒绝
        - 锁定级别2或1：需管理员凭证
        - 无锁定但L5条目：默认拒绝编辑
        
        Args:
            request: 编辑授权请求
            lock_level: 条目锁定级别
            
        Returns:
            授权结果
        """
        self._stats.total_checks += 1
        
        cache_key = f"edit_{request.mem_id}"
        cached = self._check_cache(cache_key)
        if cached:
            return cached
        
        # 锁定级别3：无条件拒绝
        if lock_level >= 3:
            result = PermissionResult(
                mem_id=request.mem_id,
                allowed=False,
                reason="安全底线条目(级别3)不可编辑"
            )
            self._record_denied(result)
            self._log_violation(request.mem_id, "edit", "50", result.reason)
            self._update_cache(cache_key, result)
            return result
        
        # L5条目默认不可编辑
        result = PermissionResult(
            mem_id=request.mem_id,
            allowed=False,
            reason="L5条目不可编辑(只读保护)"
        )
        self._record_denied(result)
        self._update_cache(cache_key, result)
        return result
    
    # ========== 缓存管理 ==========
    
    def _check_cache(self, key: str) -> Optional[PermissionResult]:
        """检查权限缓存"""
        if key in self._permission_cache and key in self._cache_timestamps:
            age = time.time() - self._cache_timestamps[key]
            if age < self.PERMISSION_CACHE_TTL:
                return self._permission_cache[key]
            # 过期清理
            del self._permission_cache[key]
            del self._cache_timestamps[key]
        return None
    
    def _update_cache(self, key: str, result: PermissionResult) -> None:
        """更新权限缓存"""
        self._permission_cache[key] = result
        self._cache_timestamps[key] = time.time()
    
    def _allow_and_cache(self, mem_id: str, cache_key: str) -> PermissionResult:
        """允许操作并缓存"""
        self._stats.allowed_count += 1
        
        result = PermissionResult(
            mem_id=mem_id,
            allowed=True,
            reason="授权通过"
        )
        self._update_cache(cache_key, result)
        return result
    
    def _record_denied(self, result: PermissionResult) -> None:
        """记录拒绝"""
        self._stats.denied_count += 1
    
    # ========== 违规告警 ==========
    
    def _log_violation(
        self, mem_id: str, operation: str, source: str, reason: str
    ) -> None:
        """记录违规访问告警"""
        self._stats.violation_count += 1
        
        alert = ViolationAlert(
            mem_id=mem_id,
            operation=operation,
            source=source,
            reason=reason
        )
        
        self._violation_log.append(alert)
        
        print(f"[{self.module_id}] 违规访问告警: {mem_id}, "
              f"操作={operation}, 来源={source}, 原因={reason}")
    
    def get_violation_log(self, limit: int = 50) -> List[ViolationAlert]:
        """获取最近的违规告警"""
        return self._violation_log[-limit:]
    
    # ========== 权限表维护 ==========
    
    def get_permission_record(self, mem_id: str) -> Optional[PermissionRecord]:
        """获取条目的权限记录"""
        return self._permission_table.get(mem_id)
    
    def rebuild_permission_table(self, items: Dict[str, Any]) -> int:
        """
        从L5条目元数据反向重建权限表 (降级恢复)
        
        Args:
            items: mem_id -> 条目元数据的映射
            
        Returns:
            重建的权限记录数
        """
        self._permission_table.clear()
        rebuilt = 0
        
        for mem_id, item in items.items():
            record = PermissionRecord(
                mem_id=mem_id,
                permission=Permission.READ_ONLY,
                auth_source=AuthSource.AUTO
            )
            self._permission_table[mem_id] = record
            rebuilt += 1
        
        print(f"[{self.module_id}] 权限表重建: {rebuilt}条")
        return rebuilt
    
    # ========== 统计 ==========
    
    def get_statistics(self) -> Dict[str, Any]:
        """获取统计信息"""
        return {
            "total_checks": self._stats.total_checks,
            "allowed_count": self._stats.allowed_count,
            "denied_count": self._stats.denied_count,
            "violation_count": self._stats.violation_count,
            "permission_table_size": len(self._permission_table),
            "cache_size": len(self._permission_cache)
        }
    
    def generate_stats_report(self) -> PermissionStats:
        """生成权限管控统计报告"""
        return self._stats


# ==================== 单元测试 ====================

if __name__ == "__main__":
    print("=" * 60)
    print("模块 17 - L5_NoEdit&ReadOnly_Unit 单元测试")
    print("=" * 60)
    
    passed = 0
    failed = 0
    
    # TC17-01: 写入权限校验 - 锁定级别3拒绝
    print("\n[TC17-01] L5写入, 锁定级别3, 应拒绝")
    try:
        unit = L5_NoEditReadOnlyUnit()
        request = WritePermissionRequest(
            mem_id="mem_001",
            operation=Operation.WRITE,
            source="15"
        )
        result = unit.check_write_permission(request, lock_level=3)
        assert not result.allowed, "应拒绝写入"
        assert "永久锁定" in result.reason, "应提示永久锁定"
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC17-02: 写入权限校验 - L5默认只读
    print("\n[TC17-02] L5写入, 无锁定标记, 应拒绝(L5默认只读)")
    try:
        unit = L5_NoEditReadOnlyUnit()
        request = WritePermissionRequest(
            mem_id="mem_002",
            operation=Operation.EDIT,
            source="15"
        )
        result = unit.check_write_permission(request, lock_level=0)
        assert not result.allowed, "应拒绝编辑"
        assert "默认只读" in result.reason, "应提示默认只读"
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC17-03: 读取授权 - 可信来源通过
    print("\n[TC17-03] 44号读取L5条目, 来源可信(15号)")
    try:
        unit = L5_NoEditReadOnlyUnit()
        # 先初始化权限
        unit.init_permission(ReadOnlyTrigger(mem_id="mem_003"))
        
        request = ReadAuthRequest(
            mem_id="mem_003",
            source_module="15"
        )
        result = unit.authorize_read(request)
        assert result.allowed, "应允许读取"
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC17-04: 读取授权 - 不可信来源拒绝
    print("\n[TC17-04] 不可信来源读取L5条目, 应拒绝")
    try:
        unit = L5_NoEditReadOnlyUnit()
        unit.init_permission(ReadOnlyTrigger(mem_id="mem_004"))
        
        request = ReadAuthRequest(
            mem_id="mem_004",
            source_module="unknown_module"
        )
        result = unit.authorize_read(request)
        assert not result.allowed, "应拒绝读取"
        assert "不在可信白名单" in result.reason, "应提示不在白名单"
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC17-05: 导出授权 - 凭证有效通过
    print("\n[TC17-05] 52号导出L5条目, 凭证有效")
    try:
        unit = L5_NoEditReadOnlyUnit()
        unit.init_permission(ReadOnlyTrigger(mem_id="mem_005"))
        
        request = ExportAuthRequest(
            mem_id="mem_005",
            export_scope="single",
            credential="admin_valid_password123"
        )
        result = unit.authorize_export(request, lock_level=0)
        assert result.allowed, "应允许导出"
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC17-06: 编辑授权 - 锁定级别3拒绝
    print("\n[TC17-06] 50号编辑锁定级别3条目, 应拒绝")
    try:
        unit = L5_NoEditReadOnlyUnit()
        unit.init_permission(ReadOnlyTrigger(mem_id="mem_006"))
        
        request = EditAuthRequest(
            mem_id="mem_006",
            edit_content={"importance": 0.95},
            credential="admin_valid_password123"
        )
        result = unit.authorize_edit(request, lock_level=3)
        assert not result.allowed, "应拒绝编辑"
        assert "级别3" in result.reason, "应提示级别3不可编辑"
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC17-07: 权限缓存 - 5秒内返回缓存
    print("\n[TC17-07] 5秒内重复请求返回缓存结果")
    try:
        unit = L5_NoEditReadOnlyUnit()
        request = WritePermissionRequest(
            mem_id="mem_cache",
            operation=Operation.WRITE,
            source="15"
        )
        result1 = unit.check_write_permission(request, lock_level=3)
        result2 = unit.check_write_permission(request, lock_level=3)
        assert result1.reason == result2.reason, "应返回相同结果"
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC17-08: 权限初始化
    print("\n[TC17-08] 新L5条目初始化权限")
    try:
        unit = L5_NoEditReadOnlyUnit()
        trigger = ReadOnlyTrigger(mem_id="mem_new", source_path="promotion")
        record = unit.init_permission(trigger)
        assert record.permission == Permission.READ_ONLY, "默认应为只读"
        assert record.auth_source == AuthSource.AUTO, "来源应为自动"
        assert "ALL" in record.allowed_readers, "应允许所有可信模块读取"
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC17-09: 权限表重建
    print("\n[TC17-09] 从L5条目元数据反向重建权限表")
    try:
        unit = L5_NoEditReadOnlyUnit()
        items = {
            "mem_a": {"safety_label": "安全底线"},
            "mem_b": {"safety_label": "核心偏好"},
            "mem_c": {}
        }
        count = unit.rebuild_permission_table(items)
        assert count == 3, "应重建3条"
        assert "mem_a" in unit._permission_table, "mem_a应有权限记录"
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC17-10: 违规日志记录
    print("\n[TC17-10] 违规访问记录到日志")
    try:
        unit = L5_NoEditReadOnlyUnit()
        request = WritePermissionRequest(
            mem_id="mem_vio",
            operation=Operation.DELETE,
            source="unknown"
        )
        unit.check_write_permission(request, lock_level=3)
        
        violations = unit.get_violation_log()
        assert len(violations) >= 1, "应有违规记录"
        assert violations[-1].mem_id == "mem_vio", "违规条目ID应一致"
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    print(f"\n测试结果: {passed} PASS, {failed} FAIL")