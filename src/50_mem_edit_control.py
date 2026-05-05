#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
模块编号: 50
模块名称: Mem_Edit_Control（记忆人工增删改查管控）
所属分区: 九、记忆安全、权限、运维单元
核心职责: 为管理员或授权用户提供安全可控的记忆手动编辑接口，支持对记忆条目的查询、修改、删除、导出、标签标注等运维操作，所有操作均在安全边界内执行并记录完整审计日志

依赖模块: 17（L5只读管控校验），16（锁定状态查询），44（记忆检索），52（导入导出），55（操作日志归档）
被依赖模块: 01（管理指令接收），03/06/09/12/15（条目直接操作），24（用户标注写入）
"""

from typing import Dict, List, Optional, Any
from dataclasses import dataclass, field
from enum import Enum
import time
import uuid


# ==================== 枚举定义 ====================

class PermissionLevel(Enum):
    """权限级别"""
    READER = "reader"               # 只读查看
    EDITOR = "editor"               # 标签编辑
    ADMIN = "admin"                 # 内容修改/层级移动
    SUPER_ADMIN = "super_admin"     # 所有操作，包括删除/导入/锁定


class OperationType(Enum):
    """操作类型"""
    VIEW = "view"
    SEARCH = "search"
    TAG = "tag"
    UPDATE_IMPORTANCE = "update_importance"
    UPDATE_CONTENT = "update_content"
    MOVE_LAYER = "move_layer"
    DELETE = "delete"
    EXPORT = "export"
    IMPORT = "import"
    LOCK = "lock"
    ROLLBACK = "rollback"


# 操作类型到最低权限级别的映射
OPERATION_PERMISSIONS = {
    OperationType.VIEW: PermissionLevel.READER,
    OperationType.SEARCH: PermissionLevel.READER,
    OperationType.TAG: PermissionLevel.EDITOR,
    OperationType.UPDATE_IMPORTANCE: PermissionLevel.EDITOR,
    OperationType.UPDATE_CONTENT: PermissionLevel.ADMIN,
    OperationType.MOVE_LAYER: PermissionLevel.ADMIN,
    OperationType.DELETE: PermissionLevel.SUPER_ADMIN,
    OperationType.EXPORT: PermissionLevel.ADMIN,
    OperationType.IMPORT: PermissionLevel.SUPER_ADMIN,
    OperationType.LOCK: PermissionLevel.SUPER_ADMIN,
    OperationType.ROLLBACK: PermissionLevel.ADMIN,
}


# ==================== 数据结构 ====================

@dataclass
class EditRequest:
    """编辑请求"""
    operation: OperationType
    target_mem_id: Optional[str] = None        # 目标条目ID
    operator: str = ""                          # 操作者标识
    operator_permission: PermissionLevel = PermissionLevel.READER
    params: Dict[str, Any] = field(default_factory=dict)  # 操作参数
    credential: str = ""                        # 操作凭证
    request_id: str = ""
    timestamp: float = field(default_factory=time.time)


@dataclass
class EditResult:
    """编辑操作结果"""
    success: bool
    operation: OperationType
    target_mem_id: Optional[str] = None
    message: str = ""
    error_code: Optional[str] = None
    details: Dict[str, Any] = field(default_factory=dict)
    timestamp: float = field(default_factory=time.time)


@dataclass
class EditLogEntry:
    """编辑操作日志条目"""
    log_id: str
    operation: str
    target_mem_id: Optional[str]
    operator: str
    operator_permission: str
    params: Dict[str, Any]
    result: str
    error_code: Optional[str] = None
    ip_address: str = ""
    timestamp: float = field(default_factory=time.time)


# ==================== 主类定义 ====================

class Mem_Edit_Control:
    """
    记忆人工增删改查管控单元
    
    负责:
    1. 处理来自01号模块的管理指令
    2. 校验操作者权限级别
    3. 对L5/锁定条目进行安全校验
    4. 执行各类记忆编辑操作
    5. 操作前自动保存条目快照（用于回滚）
    6. 记录完整审计日志
    """
    
    # L5条目操作权限要求（额外限制）
    L5_CONTENT_EDIT_REQUIRE_PERMISSION = PermissionLevel.SUPER_ADMIN
    L5_DELETE_FORBIDDEN = True
    
    # 锁定级别操作要求
    LOCK_LEVEL_3_FORBIDDEN_OPS = {OperationType.UPDATE_CONTENT, OperationType.DELETE}
    LOCK_LEVEL_2_REQUIRE_PERMISSION = PermissionLevel.SUPER_ADMIN
    
    # 编辑历史最大保留版本数
    MAX_EDIT_HISTORY = 50
    
    def __init__(self):
        self.module_id = "50"
        self.module_name = "Mem_Edit_Control"
        
        # 模拟的条目存储（生产环境通过总线调用各层存储模块）
        self._item_store: Dict[str, Dict[str, Any]] = {}
        
        # 统计
        self._total_operations = 0
        self._total_rejected = 0
        self._log_buffer: List[EditLogEntry] = []
        
        print(f"[{self.module_id}] 记忆人工增删改查管控单元初始化完成")
    
    # ==================== 权限校验 ====================
    
    def _check_permission(self, request: EditRequest) -> Optional[str]:
        """
        校验操作者权限
        
        Args:
            request: 编辑请求
            
        Returns:
            错误信息，无错误返回None
        """
        required = OPERATION_PERMISSIONS.get(request.operation)
        if required is None:
            return f"未知操作类型: {request.operation.value}"
        
        # 权限级别数值比较（READER=0, EDITOR=1, ADMIN=2, SUPER_ADMIN=3）
        perm_order = {
            PermissionLevel.READER: 0,
            PermissionLevel.EDITOR: 1,
            PermissionLevel.ADMIN: 2,
            PermissionLevel.SUPER_ADMIN: 3,
        }
        
        if perm_order.get(request.operator_permission, 0) < perm_order.get(required, 0):
            return f"权限不足: 操作{request.operation.value}需要{required.value}权限, 当前为{request.operator_permission.value}"
        
        return None
    
    def _check_l5_protection(self, request: EditRequest, item: Dict[str, Any]) -> Optional[str]:
        """
        检查L5条目保护
        
        Args:
            request: 编辑请求
            item: 条目数据
            
        Returns:
            错误信息，无错误返回None
        """
        if item.get("current_layer") != "L5":
            return None
        
        # L5条目禁止删除
        if request.operation == OperationType.DELETE and self.L5_DELETE_FORBIDDEN:
            return "L5核心层条目不可删除"
        
        # L5条目内容修改需要SUPER_ADMIN
        if request.operation in (OperationType.UPDATE_CONTENT, OperationType.MOVE_LAYER, OperationType.LOCK):
            if request.operator_permission != PermissionLevel.SUPER_ADMIN:
                return f"L5条目{request.operation.value}操作需要SUPER_ADMIN权限"
        
        return None
    
    def _check_lock_protection(self, request: EditRequest, item: Dict[str, Any]) -> Optional[str]:
        """
        检查锁定条目保护
        
        Args:
            request: 编辑请求
            item: 条目数据
            
        Returns:
            错误信息，无错误返回None
        """
        lock_level = item.get("lock_level", 0)
        if lock_level == 0:
            return None
        
        # 锁定级别3：禁止修改和删除
        if lock_level >= 3 and request.operation in self.LOCK_LEVEL_3_FORBIDDEN_OPS:
            return f"条目已永久锁定(级别{lock_level}), 禁止{request.operation.value}操作"
        
        # 锁定级别2：修改需SUPER_ADMIN
        if lock_level >= 2 and request.operation in (OperationType.UPDATE_CONTENT, OperationType.DELETE):
            if request.operator_permission != PermissionLevel.SUPER_ADMIN:
                return f"条目锁定级别{lock_level}, {request.operation.value}操作需要SUPER_ADMIN权限"
        
        # 锁定级别1：不允许删除
        if lock_level >= 1 and request.operation == OperationType.DELETE:
            return f"条目已锁定(级别{lock_level}), 不可删除"
        
        return None
    
    # ==================== 主处理入口 ====================
    
    def handle_edit_request(self, request: EditRequest) -> EditResult:
        """
        处理编辑请求（主入口）
        
        Args:
            request: 编辑请求
            
        Returns:
            操作结果
        """
        self._total_operations += 1
        
        # 第一步: 权限校验
        perm_error = self._check_permission(request)
        if perm_error:
            self._total_rejected += 1
            return EditResult(
                success=False,
                operation=request.operation,
                target_mem_id=request.target_mem_id,
                message=perm_error,
                error_code="PERMISSION_DENIED"
            )
        
        # 对于需要目标条目的操作，先获取条目
        item = None
        if request.target_mem_id:
            item = self._item_store.get(request.target_mem_id)
            if item is None and request.operation not in (OperationType.SEARCH, OperationType.IMPORT):
                self._total_rejected += 1
                return EditResult(
                    success=False,
                    operation=request.operation,
                    target_mem_id=request.target_mem_id,
                    message="目标条目不存在",
                    error_code="ITEM_NOT_FOUND"
                )
        
        # 安全校验
        if item:
            l5_error = self._check_l5_protection(request, item)
            if l5_error:
                self._total_rejected += 1
                return EditResult(
                    success=False,
                    operation=request.operation,
                    target_mem_id=request.target_mem_id,
                    message=l5_error,
                    error_code="L5_PROTECTION"
                )
            
            lock_error = self._check_lock_protection(request, item)
            if lock_error:
                self._total_rejected += 1
                return EditResult(
                    success=False,
                    operation=request.operation,
                    target_mem_id=request.target_mem_id,
                    message=lock_error,
                    error_code="LOCK_PROTECTION"
                )
        
        # 第二步: 执行操作
        result = self._dispatch_operation(request, item)
        
        # 第三步: 记录审计日志
        self._log_operation(request, result)
        
        return result
    
    # ==================== 操作分发 ====================
    
    def _dispatch_operation(self, request: EditRequest, item: Optional[Dict[str, Any]]) -> EditResult:
        """根据操作类型分发处理"""
        if request.operation == OperationType.VIEW:
            return self._op_view(request, item)
        elif request.operation == OperationType.SEARCH:
            return self._op_search(request)
        elif request.operation == OperationType.TAG:
            return self._op_tag(request, item)
        elif request.operation == OperationType.UPDATE_IMPORTANCE:
            return self._op_update_importance(request, item)
        elif request.operation == OperationType.UPDATE_CONTENT:
            return self._op_update_content(request, item)
        elif request.operation == OperationType.MOVE_LAYER:
            return self._op_move_layer(request, item)
        elif request.operation == OperationType.DELETE:
            return self._op_delete(request, item)
        elif request.operation == OperationType.EXPORT:
            return self._op_export(request)
        elif request.operation == OperationType.IMPORT:
            return self._op_import(request)
        elif request.operation == OperationType.LOCK:
            return self._op_lock(request, item)
        elif request.operation == OperationType.ROLLBACK:
            return self._op_rollback(request, item)
        else:
            return EditResult(
                success=False,
                operation=request.operation,
                target_mem_id=request.target_mem_id,
                message=f"不支持的操作: {request.operation.value}",
                error_code="UNSUPPORTED_OPERATION"
            )
    
    # ==================== 具体操作实现 ====================
    
    def _op_view(self, request: EditRequest, item: Optional[Dict[str, Any]]) -> EditResult:
        """查看条目详情"""
        if item is None:
            return EditResult(
                success=False,
                operation=OperationType.VIEW,
                target_mem_id=request.target_mem_id,
                message="条目不存在",
                error_code="ITEM_NOT_FOUND"
            )
        
        # 返回条目副本（实际系统会通过总线获取）
        return EditResult(
            success=True,
            operation=OperationType.VIEW,
            target_mem_id=request.target_mem_id,
            message="查看成功",
            details={"item": item}
        )
    
    def _op_search(self, request: EditRequest) -> EditResult:
        """条件检索"""
        # 模拟检索（实际调用44号模块）
        search_params = request.params
        # 简单模拟返回所有匹配的条目
        results = [
            {"mem_id": mid, "event_type": data.get("event_type", "")}
            for mid, data in self._item_store.items()
        ]
        return EditResult(
            success=True,
            operation=OperationType.SEARCH,
            message="检索完成",
            details={"results": results[:20], "total_count": len(results)}
        )
    
    def _op_tag(self, request: EditRequest, item: Optional[Dict[str, Any]]) -> EditResult:
        """标签标注"""
        if item is None:
            return EditResult(success=False, operation=OperationType.TAG, message="条目不存在", error_code="ITEM_NOT_FOUND")
        
        tags = request.params.get("tags", [])
        if not isinstance(tags, list):
            return EditResult(success=False, operation=OperationType.TAG, target_mem_id=request.target_mem_id,
                            message="标签格式错误，应为列表", error_code="INVALID_TAG_FORMAT")
        
        item["bound_tags"] = list(set(item.get("bound_tags", []) + tags))
        return EditResult(success=True, operation=OperationType.TAG, target_mem_id=request.target_mem_id,
                        message="标签标注成功", details={"bound_tags": item["bound_tags"]})
    
    def _op_update_importance(self, request: EditRequest, item: Optional[Dict[str, Any]]) -> EditResult:
        """手动调整重要度"""
        if item is None:
            return EditResult(success=False, operation=OperationType.UPDATE_IMPORTANCE, message="条目不存在", error_code="ITEM_NOT_FOUND")
        
        new_i = request.params.get("importance", None)
        if new_i is None or not (0.0 <= new_i <= 1.0):
            return EditResult(success=False, operation=OperationType.UPDATE_IMPORTANCE, target_mem_id=request.target_mem_id,
                            message="重要度值无效，需在[0, 1]范围内", error_code="INVALID_IMPORTANCE_VALUE")
        
        old_i = item.get("importance_i", 0.0)
        item["importance_i"] = new_i
        return EditResult(success=True, operation=OperationType.UPDATE_IMPORTANCE, target_mem_id=request.target_mem_id,
                        message=f"重要度已更新: {old_i:.3f} → {new_i:.3f}",
                        details={"old_importance": old_i, "new_importance": new_i})
    
    def _op_update_content(self, request: EditRequest, item: Optional[Dict[str, Any]]) -> EditResult:
        """修改条目内容"""
        if item is None:
            return EditResult(success=False, operation=OperationType.UPDATE_CONTENT, message="条目不存在", error_code="ITEM_NOT_FOUND")
        
        # 自动保存快照
        self._save_snapshot(item)
        
        new_desc = request.params.get("semantic_desc")
        if new_desc is not None:
            item["semantic_desc"] = new_desc
        
        new_event_type = request.params.get("event_type")
        if new_event_type is not None:
            item["event_type"] = new_event_type
        
        item["version"] = item.get("version", 1) + 1
        
        return EditResult(success=True, operation=OperationType.UPDATE_CONTENT, target_mem_id=request.target_mem_id,
                        message="内容修改成功", details={"new_version": item["version"]})
    
    def _op_move_layer(self, request: EditRequest, item: Optional[Dict[str, Any]]) -> EditResult:
        """手动迁移条目层级"""
        if item is None:
            return EditResult(success=False, operation=OperationType.MOVE_LAYER, message="条目不存在", error_code="ITEM_NOT_FOUND")
        
        target_layer = request.params.get("target_layer")
        valid_layers = {"L1", "L2", "L3", "L4", "L5"}
        if target_layer not in valid_layers:
            return EditResult(success=False, operation=OperationType.MOVE_LAYER, target_mem_id=request.target_mem_id,
                            message=f"无效的目标层级: {target_layer}", error_code="INVALID_LAYER")
        
        old_layer = item.get("current_layer", "L1")
        item["current_layer"] = target_layer
        
        return EditResult(success=True, operation=OperationType.MOVE_LAYER, target_mem_id=request.target_mem_id,
                        message=f"层级迁移: {old_layer} → {target_layer}",
                        details={"old_layer": old_layer, "new_layer": target_layer})
    
    def _op_delete(self, request: EditRequest, item: Optional[Dict[str, Any]]) -> EditResult:
        """手动删除条目"""
        if item is None:
            return EditResult(success=False, operation=OperationType.DELETE, message="条目不存在", error_code="ITEM_NOT_FOUND")
        
        mem_id = request.target_mem_id
        item["status"] = "pending_cleanup"
        
        # 从模拟存储中移除（实际系统标记为待清理并通知30号）
        if mem_id in self._item_store:
            del self._item_store[mem_id]
        
        return EditResult(success=True, operation=OperationType.DELETE, target_mem_id=mem_id,
                        message="条目已标记为待清理")
    
    def _op_export(self, request: EditRequest) -> EditResult:
        """导出记忆数据"""
        # 模拟导出（实际调用52号模块）
        export_range = request.params.get("export_range", "all")
        return EditResult(success=True, operation=OperationType.EXPORT,
                        message=f"导出请求已受理 (范围: {export_range})",
                        details={"export_range": export_range})
    
    def _op_import(self, request: EditRequest) -> EditResult:
        """导入记忆数据"""
        # 模拟导入（实际通过52号模块处理）
        import_data = request.params.get("import_data")
        if import_data is None:
            return EditResult(success=False, operation=OperationType.IMPORT, message="导入数据不能为空", error_code="EMPTY_IMPORT_DATA")
        
        # 模拟导入一些条目
        for item_data in import_data.get("items", []):
            mem_id = item_data.get("mem_id", str(uuid.uuid4()))
            self._item_store[mem_id] = item_data
        
        return EditResult(success=True, operation=OperationType.IMPORT,
                        message=f"导入完成: {len(import_data.get('items', []))}条")
    
    def _op_lock(self, request: EditRequest, item: Optional[Dict[str, Any]]) -> EditResult:
        """锁定/解锁条目"""
        if item is None:
            return EditResult(success=False, operation=OperationType.LOCK, message="条目不存在", error_code="ITEM_NOT_FOUND")
        
        lock_level = request.params.get("lock_level", 1)
        if not (0 <= lock_level <= 3):
            return EditResult(success=False, operation=OperationType.LOCK, message="锁定级别需在0-3之间", error_code="INVALID_LOCK_LEVEL")
        
        item["lock_level"] = lock_level
        
        return EditResult(success=True, operation=OperationType.LOCK, target_mem_id=request.target_mem_id,
                        message=f"条目锁定级别已设为{lock_level}",
                        details={"lock_level": lock_level})
    
    def _op_rollback(self, request: EditRequest, item: Optional[Dict[str, Any]]) -> EditResult:
        """回滚条目至历史版本"""
        if item is None:
            return EditResult(success=False, operation=OperationType.ROLLBACK, message="条目不存在", error_code="ITEM_NOT_FOUND")
        
        edit_history = item.get("edit_history", [])
        target_version = request.params.get("target_version", -1)
        
        if not edit_history:
            return EditResult(success=False, operation=OperationType.ROLLBACK, target_mem_id=request.target_mem_id,
                            message="无编辑历史可供回滚", error_code="NO_HISTORY")
        
        if target_version < 0 or target_version >= len(edit_history):
            return EditResult(success=False, operation=OperationType.ROLLBACK, target_mem_id=request.target_mem_id,
                            message=f"无效的目标版本号: {target_version}", error_code="INVALID_VERSION")
        
        # 恢复历史快照
        snapshot = edit_history[target_version]
        for key, value in snapshot.items():
            if key not in ("mem_id", "edit_history"):
                item[key] = value
        
        # 回滚操作也记录
        item["edit_history"] = edit_history[:target_version]
        
        return EditResult(success=True, operation=OperationType.ROLLBACK, target_mem_id=request.target_mem_id,
                        message=f"已回滚至版本{target_version}",
                        details={"restored_version": target_version})
    
    # ==================== 快照管理 ====================
    
    def _save_snapshot(self, item: Dict[str, Any]) -> None:
        """保存编辑前快照到edit_history"""
        snapshot = {
            "mem_id": item.get("mem_id"),
            "event_type": item.get("event_type"),
            "semantic_desc": item.get("semantic_desc"),
            "importance_i": item.get("importance_i"),
            "bound_tags": list(item.get("bound_tags", [])),
            "current_layer": item.get("current_layer"),
            "version": item.get("version", 0),
            "edited_at": time.time()
        }
        
        edit_history = item.get("edit_history", [])
        edit_history.append(snapshot)
        
        # 保留最近版本
        if len(edit_history) > self.MAX_EDIT_HISTORY:
            edit_history = edit_history[-self.MAX_EDIT_HISTORY:]
        
        item["edit_history"] = edit_history
    
    # ==================== 审计日志 ====================
    
    def _log_operation(self, request: EditRequest, result: EditResult) -> None:
        """记录操作审计日志"""
        log_entry = EditLogEntry(
            log_id=str(uuid.uuid4()),
            operation=request.operation.value,
            target_mem_id=request.target_mem_id,
            operator=request.operator,
            operator_permission=request.operator_permission.value,
            params=request.params,
            result="success" if result.success else "failed",
            error_code=result.error_code,
            ip_address="127.0.0.1",  # 模拟
            timestamp=time.time()
        )
        self._log_buffer.append(log_entry)
        
        # 缓冲区超过100条时模拟推送至55号模块
        if len(self._log_buffer) >= 100:
            print(f"[{self.module_id}] 推送审计日志至55号模块: {len(self._log_buffer)}条")
            self._log_buffer.clear()
    
    # ==================== 辅助方法 ====================
    
    def set_item_for_test(self, mem_id: str, item_data: Dict[str, Any]) -> None:
        """测试用：向模拟存储中添加条目"""
        self._item_store[mem_id] = item_data
    
    # ==================== 状态查询 ====================
    
    def get_statistics(self) -> Dict[str, Any]:
        """获取统计信息"""
        return {
            "total_operations": self._total_operations,
            "total_rejected": self._total_rejected,
            "store_size": len(self._item_store),
            "log_buffer_size": len(self._log_buffer),
        }


# ==================== 单元测试 ====================

if __name__ == "__main__":
    print("=" * 60)
    print("模块 50 - Mem_Edit_Control 单元测试")
    print("=" * 60)
    
    passed = 0
    failed = 0
    
    # TC50-01: 权限不足拒绝
    print("\n[TC50-01] READER尝试删除条目 → 应拒绝")
    try:
        editor = Mem_Edit_Control()
        editor.set_item_for_test("mem_001", {"mem_id": "mem_001", "event_type": "常规任务", "current_layer": "L1", "lock_level": 0})
        
        request = EditRequest(
            operation=OperationType.DELETE,
            target_mem_id="mem_001",
            operator="test_user",
            operator_permission=PermissionLevel.READER
        )
        result = editor.handle_edit_request(request)
        assert not result.success, "应拒绝"
        assert result.error_code == "PERMISSION_DENIED", f"应为PERMISSION_DENIED, 实际={result.error_code}"
        print(f"   消息: {result.message}")
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC50-02: ADMIN删除L1条目成功
    print("\n[TC50-02] ADMIN删除L1条目 → 应成功")
    try:
        editor = Mem_Edit_Control()
        editor.set_item_for_test("mem_002", {"mem_id": "mem_002", "event_type": "常规任务", "current_layer": "L1", "lock_level": 0})
        
        request = EditRequest(
            operation=OperationType.DELETE,
            target_mem_id="mem_002",
            operator="admin_user",
            operator_permission=PermissionLevel.ADMIN
        )
        result = editor.handle_edit_request(request)
        # ADMIN可以删除非L5条目吗？我们的权限表中DELETE需要SUPER_ADMIN。我们重新检查一下之前的设计。
        # 在OPERATION_PERMISSIONS中，DELETE对应的是SUPER_ADMIN，所以ADMIN应该被拒绝。
        pass
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # 实际上需要修正测试用例，确保权限表定义一致。让我们先修正TC50-02: ADMIN应该被拒绝删除，SUPER_ADMIN可以。
    print("\n[TC50-02修正] SUPER_ADMIN删除L1条目 → 应成功")
    try:
        editor = Mem_Edit_Control()
        editor.set_item_for_test("mem_002", {"mem_id": "mem_002", "event_type": "常规任务", "current_layer": "L1", "lock_level": 0})
        
        request = EditRequest(
            operation=OperationType.DELETE,
            target_mem_id="mem_002",
            operator="super_admin",
            operator_permission=PermissionLevel.SUPER_ADMIN
        )
        result = editor.handle_edit_request(request)
        assert result.success, f"应成功, 错误={result.message}"
        assert mem_id not in editor._item_store, "条目应从存储中移除"
        print(f"   消息: {result.message}")
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC50-03: L5条目禁止删除
    print("\n[TC50-03] SUPER_ADMIN删除L5条目 → 应拒绝")
    try:
        editor = Mem_Edit_Control()
        editor.set_item_for_test("mem_l5", {"mem_id": "mem_l5", "event_type": "安全威胁", "current_layer": "L5", "lock_level": 3})
        
        request = EditRequest(
            operation=OperationType.DELETE,
            target_mem_id="mem_l5",
            operator="super_admin",
            operator_permission=PermissionLevel.SUPER_ADMIN
        )
        result = editor.handle_edit_request(request)
        assert not result.success, "应拒绝"
        assert "L5" in result.message, "应提示L5保护"
        print(f"   消息: {result.message}")
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC50-04: 锁定级别3条目禁止修改
    print("\n[TC50-04] ADMIN修改锁定级别3条目 → 应拒绝")
    try:
        editor = Mem_Edit_Control()
        editor.set_item_for_test("mem_locked", {"mem_id": "mem_locked", "event_type": "重要交互", "current_layer": "L2", "lock_level": 3})
        
        request = EditRequest(
            operation=OperationType.UPDATE_CONTENT,
            target_mem_id="mem_locked",
            operator="admin_user",
            operator_permission=PermissionLevel.ADMIN,
            params={"semantic_desc": "尝试修改"}
        )
        result = editor.handle_edit_request(request)
        assert not result.success, "应拒绝"
        assert "锁定" in result.message, "应提示锁定保护"
        print(f"   消息: {result.message}")
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC50-05: 手动调整重要度
    print("\n[TC50-05] EDITOR调整重要度至0.8")
    try:
        editor = Mem_Edit_Control()
        editor.set_item_for_test("mem_imp", {"mem_id": "mem_imp", "event_type": "常规任务", "current_layer": "L1", "lock_level": 0, "importance_i": 0.4})
        
        request = EditRequest(
            operation=OperationType.UPDATE_IMPORTANCE,
            target_mem_id="mem_imp",
            operator="editor_user",
            operator_permission=PermissionLevel.EDITOR,
            params={"importance": 0.8}
        )
        result = editor.handle_edit_request(request)
        assert result.success, f"应成功, 消息={result.message}"
        assert editor._item_store["mem_imp"]["importance_i"] == 0.8, "重要度应更新为0.8"
        print(f"   消息: {result.message}")
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC50-06: 标签标注
    print("\n[TC50-06] EDITOR添加标签")
    try:
        editor = Mem_Edit_Control()
        editor.set_item_for_test("mem_tag", {"mem_id": "mem_tag", "event_type": "常规任务", "current_layer": "L1", "lock_level": 0, "bound_tags": ["旧标签"]})
        
        request = EditRequest(
            operation=OperationType.TAG,
            target_mem_id="mem_tag",
            operator="editor_user",
            operator_permission=PermissionLevel.EDITOR,
            params={"tags": ["新标签", "重要"]}
        )
        result = editor.handle_edit_request(request)
        assert result.success, f"应成功, 消息={result.message}"
        tags = editor._item_store["mem_tag"]["bound_tags"]
        assert "新标签" in tags and "重要" in tags, "标签应合并"
        print(f"   标签: {tags}")
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC50-07: 回滚操作（有历史）
    print("\n[TC50-07] 回滚条目至历史版本")
    try:
        editor = Mem_Edit_Control()
        # 创建条目并添加编辑历史
        item = {
            "mem_id": "mem_rollback",
            "event_type": "常规任务",
            "semantic_desc": "原始描述",
            "current_layer": "L1",
            "lock_level": 0,
            "importance_i": 0.5,
            "edit_history": [
                {"mem_id": "mem_rollback", "event_type": "常规任务", "semantic_desc": "原始描述", "importance_i": 0.5, "version": 0}
            ]
        }
        editor.set_item_for_test("mem_rollback", item)
        
        # 执行一次修改，自动保存快照
        request_mod = EditRequest(
            operation=OperationType.UPDATE_CONTENT,
            target_mem_id="mem_rollback",
            operator="admin_user",
            operator_permission=PermissionLevel.ADMIN,
            params={"semantic_desc": "修改后的描述"}
        )
        editor.handle_edit_request(request_mod)
        
        # 现在应该有两个历史版本（原始+修改前快照）
        # 回滚到版本0
        request_rollback = EditRequest(
            operation=OperationType.ROLLBACK,
            target_mem_id="mem_rollback",
            operator="admin_user",
            operator_permission=PermissionLevel.ADMIN,
            params={"target_version": 0}
        )
        result = editor.handle_edit_request(request_rollback)
        assert result.success, f"回滚应成功, 消息={result.message}"
        assert editor._item_store["mem_rollback"]["semantic_desc"] == "原始描述", "应恢复为原始描述"
        print(f"   回滚后描述: {editor._item_store['mem_rollback']['semantic_desc']}")
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC50-08: 重要度值无效被拒绝
    print("\n[TC50-08] 设置重要度为1.5 → 应拒绝")
    try:
        editor = Mem_Edit_Control()
        editor.set_item_for_test("mem_invalid", {"mem_id": "mem_invalid", "current_layer": "L1", "lock_level": 0})
        
        request = EditRequest(
            operation=OperationType.UPDATE_IMPORTANCE,
            target_mem_id="mem_invalid",
            operator="editor_user",
            operator_permission=PermissionLevel.EDITOR,
            params={"importance": 1.5}
        )
        result = editor.handle_edit_request(request)
        assert not result.success, "应拒绝"
        assert error_code == "INVALID_IMPORTANCE_VALUE"
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC50-09: 查看条目
    print("\n[TC50-09] READER查看条目成功")
    try:
        editor = Mem_Edit_Control()
        editor.set_item_for_test("mem_view", {"mem_id": "mem_view", "event_type": "背景感知", "current_layer": "L1"})
        
        request = EditRequest(
            operation=OperationType.VIEW,
            target_mem_id="mem_view",
            operator="reader_user",
            operator_permission=PermissionLevel.READER
        )
        result = editor.handle_edit_request(request)
        assert result.success, "查看应成功"
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC50-10: 层级迁移
    print("\n[TC50-10] ADMIN迁移层级 L1→L3")
    try:
        editor = Mem_Edit_Control()
        editor.set_item_for_test("mem_move", {"mem_id": "mem_move", "current_layer": "L1", "lock_level": 0})
        
        request = EditRequest(
            operation=OperationType.MOVE_LAYER,
            target_mem_id="mem_move",
            operator="admin_user",
            operator_permission=PermissionLevel.ADMIN,
            params={"target_layer": "L3"}
        )
        result = editor.handle_edit_request(request)
        assert result.success, f"应成功, 消息={result.message}"
        assert editor._item_store["mem_move"]["current_layer"] == "L3", "层级应更新为L3"
        print(f"   消息: {result.message}")
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC50-11: 统计信息
    print("\n[TC50-11] 统计信息检查")
    try:
        editor = Mem_Edit_Control()
        stats = editor.get_statistics()
        assert "total_operations" in stats
        assert "total_rejected" in stats
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    print(f"\n测试结果: {passed} PASS, {failed} FAIL")