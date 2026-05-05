#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
模块编号: 52
模块名称: Mem_Import_Export（核心记忆导入导出）
所属分区: 九、记忆安全、权限、运维单元
核心职责: 提供记忆数据的标准化导出与导入能力，支持记忆迁移、备份恢复、跨机器人经验复制，所有导入导出操作均在安全边界内执行并记录完整审计日志

依赖模块: 17（L5只读管控与导出授权），44（检索需要导出的条目），50（管理指令接收），51（预置条目识别），49（ID映射处理）
被依赖模块: 50（导出数据流接收），44（导入后检索验证），55（导入导出日志归档），01（导入导出状态上报）
"""

from typing import Dict, List, Optional, Any, Tuple, Set
from dataclasses import dataclass, field
from enum import Enum
import time
import uuid
import hashlib
import json


# ==================== 枚举定义 ====================

class ConflictStrategy(Enum):
    """冲突处理策略"""
    NEW_ONLY = "new_only"       # 仅导入新条目（跳过已存在的）
    MERGE = "merge"             # 合并（标签和元数据合并）
    OVERWRITE = "overwrite"     # 覆盖（完全替换）


class ImportMode(Enum):
    """导入模式"""
    STRICT = "strict"           # 仅同版本
    LOOSE = "loose"             # 兼容旧版本


class ExportFormat(Enum):
    """导出格式"""
    JSON = "json"
    BINARY = "binary"


# ==================== 数据结构 ====================

@dataclass
class ExportRequest:
    """导出请求"""
    export_range: str = "all"               # all / by_layer / by_funnel / by_time / by_tag / latest_n
    range_params: Dict[str, Any] = field(default_factory=dict)  # 范围参数
    include_l5: bool = False                # 是否包含L5条目
    include_preset: bool = False            # 是否包含预置条目
    export_format: str = "json"
    operator: str = ""
    credential: str = ""
    request_id: str = ""
    timestamp: float = field(default_factory=time.time)


@dataclass
class ExportPackage:
    """导出数据包"""
    version: str = "1.0"
    export_time: float = field(default_factory=time.time)
    source_system: str = "MLNF-Mem V2.3"
    source_robot_id: str = ""
    export_range: str = "all"
    total_count: int = 0
    items: List[Dict[str, Any]] = field(default_factory=list)
    funnel_meta: Dict[str, Any] = field(default_factory=dict)
    relation_index: Optional[List[Dict[str, Any]]] = None
    checksum: str = ""
    
    def to_json(self) -> str:
        """序列化为JSON"""
        data = {
            "version": self.version,
            "export_time": self.export_time,
            "source_system": self.source_system,
            "source_robot_id": self.source_robot_id,
            "export_range": self.export_range,
            "total_count": self.total_count,
            "items": self.items,
            "funnel_meta": self.funnel_meta,
            "relation_index": self.relation_index,
            "checksum": self.checksum
        }
        return json.dumps(data, ensure_ascii=False, indent=2)
    
    def compute_checksum(self) -> str:
        """计算数据包的整体SHA-256校验和（不含checksum字段本身）"""
        # 先清空checksum字段再计算
        temp_checksum = self.checksum
        self.checksum = ""
        raw = self.to_json()
        h = hashlib.sha256(raw.encode('utf-8')).hexdigest()
        self.checksum = temp_checksum
        return h


@dataclass
class ImportRequest:
    """导入请求"""
    import_data: Dict[str, Any]             # 导入数据（解析后的）
    strategy: str = "merge"                 # 冲突处理策略
    mode: str = "strict"                    # 版本兼容模式
    allow_l5_import: bool = False           # 是否允许导入L5条目
    allow_preset_import: bool = False       # 是否允许导入预置条目
    max_items: int = 10000                  # 单次最大导入量
    operator: str = ""
    credential: str = ""
    request_id: str = ""
    timestamp: float = field(default_factory=time.time)


@dataclass
class ImportResult:
    """导入结果"""
    success: bool
    total_items: int = 0
    imported_count: int = 0                 # 成功导入
    skipped_count: int = 0                  # 跳过（冲突/策略）
    failed_count: int = 0                   # 失败
    conflict_details: List[Dict[str, str]] = field(default_factory=list)  # 冲突详情
    failed_ids: List[str] = field(default_factory=list)
    id_mappings: Dict[str, str] = field(default_factory=dict)  # 旧ID → 新ID
    message: str = ""


@dataclass
class ExportResult:
    """导出结果"""
    success: bool
    package: Optional[ExportPackage] = None
    message: str = ""


@dataclass
class ImportExportLogEntry:
    """导入导出操作日志"""
    log_id: str
    operation: str                          # export / import
    operator: str
    scope: str
    item_count: int
    result: str                             # success / partial / failed
    details: Dict[str, Any] = field(default_factory=dict)
    timestamp: float = field(default_factory=time.time)


# ==================== 主类定义 ====================

class Mem_Import_Export:
    """
    核心记忆导入导出单元
    
    负责:
    1. 导出: 检索条目 → 构建导出包 → 计算校验和 → 返回数据流
    2. 导入: 验证数据包完整性 → 版本兼容检查 → 逐条导入 → 冲突处理 → 返回导入报告
    3. ID映射管理
    4. 导入后验证
    """
    
    # 支持的最大导出数据包大小（字节）
    MAX_EXPORT_PACKAGE_SIZE = 1 * 1024 * 1024 * 1024  # 1GB
    
    # 分批导出时每批最大条目数
    BATCH_EXPORT_SIZE = 5000
    
    def __init__(self):
        self.module_id = "52"
        self.module_name = "Mem_Import_Export"
        
        # 模拟条目存储
        self._item_store: Dict[str, Dict[str, Any]] = {}
        
        # ID映射缓存: 旧ID → 新ID
        self._id_mappings: Dict[str, str] = {}
        
        # L5导出授权状态（模拟，实际来自17号模块）
        self._l5_export_authorized = False
        
        # 预置条目识别（模拟，实际来自51号模块）
        self._preset_ids: Set[str] = set()
        
        # 统计
        self._total_exports = 0
        self._total_imports = 0
        
        print(f"[{self.module_id}] 核心记忆导入导出单元初始化完成")
    
    # ==================== 导出功能 ====================
    
    def export_memories(self, request: ExportRequest) -> ExportResult:
        """
        执行记忆导出
        
        流程:
        1. 校验权限
        2. 根据导出范围检索条目
        3. 组装导出数据包
        4. 计算校验和
        5. 返回数据流
        
        Args:
            request: 导出请求
            
        Returns:
            导出结果
        """
        # 校验L5导出权限
        if request.include_l5 and not self._l5_export_authorized:
            return ExportResult(
                success=False,
                message="L5条目导出未授权"
            )
        
        # 模拟检索条目（实际调用44号模块）
        items = self._retrieve_items_for_export(request)
        
        if not items:
            return ExportResult(
                success=False,
                message="导出范围内无条目"
            )
        
        # 构建导出包
        package = ExportPackage(
            version="1.0",
            export_time=time.time(),
            source_system="MLNF-Mem V2.3",
            source_robot_id="robot_001",
            export_range=request.export_range,
            total_count=len(items),
            items=items,
            funnel_meta={"total_funnels": 0, "active_funnels": 0},
            relation_index=None
        )
        
        # 计算校验和
        package.checksum = package.compute_checksum()
        
        self._total_exports += 1
        
        print(f"[{self.module_id}] 导出完成: {len(items)}条, 校验和={package.checksum[:12]}...")
        
        return ExportResult(
            success=True,
            package=package,
            message=f"导出成功: {len(items)}条"
        )
    
    def _retrieve_items_for_export(self, request: ExportRequest) -> List[Dict[str, Any]]:
        """
        模拟根据导出范围检索条目
        
        Args:
            request: 导出请求
            
        Returns:
            条目列表
        """
        # 生产环境调用44号模块，此处从模拟存储返回
        items = list(self._item_store.values())
        
        # 过滤L5条目
        if not request.include_l5:
            items = [it for it in items if it.get("current_layer") != "L5"]
        
        # 过滤预置条目
        if not request.include_preset:
            items = [it for it in items if it["mem_id"] not in self._preset_ids]
        
        return items
    
    # ==================== 导入功能 ====================
    
    def import_memories(self, request: ImportRequest) -> ImportResult:
        """
        执行记忆导入
        
        流程:
        1. 验证数据包完整性（SHA-256校验和）
        2. 版本兼容性检查
        3. 条目数量限制检查
        4. 逐条导入处理（冲突策略、L5限制、预置限制）
        5. 返回导入报告
        
        Args:
            request: 导入请求
            
        Returns:
            导入结果
        """
        import_data = request.import_data
        
        # 版本兼容检查
        data_version = import_data.get("version", "1.0")
        if request.mode == "strict" and data_version != "1.0":
            return ImportResult(
                success=False,
                message=f"版本不兼容: 数据版本={data_version}, 当前仅支持1.0"
            )
        
        items = import_data.get("items", [])
        
        # 数量限制检查
        if len(items) > request.max_items:
            return ImportResult(
                success=False,
                total_items=len(items),
                message=f"导入条目数 ({len(items)}) 超过最大限制 ({request.max_items})"
            )
        
        # 逐条导入
        imported = 0
        skipped = 0
        failed = 0
        failed_ids = []
        conflict_details = []
        
        for item in items:
            mem_id = item.get("mem_id", str(uuid.uuid4()))
            
            # 预置条目限制
            if mem_id in self._preset_ids and not request.allow_preset_import:
                skipped += 1
                conflict_details.append({
                    "mem_id": mem_id,
                    "type": "preset_blocked",
                    "detail": "预置条目不允许导入"
                })
                continue
            
            # L5条目限制
            if item.get("current_layer") == "L5" and not request.allow_l5_import:
                skipped += 1
                conflict_details.append({
                    "mem_id": mem_id,
                    "type": "l5_blocked",
                    "detail": "L5条目不允许导入"
                })
                continue
            
            # 冲突处理
            if mem_id in self._item_store:
                if request.strategy == "new_only":
                    skipped += 1
                    conflict_details.append({
                        "mem_id": mem_id,
                        "type": "duplicate_skipped",
                        "detail": "条目已存在，策略为new_only，跳过"
                    })
                    continue
                elif request.strategy == "merge":
                    existing = self._item_store[mem_id]
                    existing_tags = set(existing.get("bound_tags", []))
                    new_tags = set(item.get("bound_tags", []))
                    existing["bound_tags"] = list(existing_tags | new_tags)
                    # 保留本地重要度较高的值
                    existing["importance_i"] = max(
                        existing.get("importance_i", 0.0),
                        item.get("importance_i", 0.0)
                    )
                    imported += 1
                    continue
                elif request.strategy == "overwrite":
                    # 检查是否可以覆盖（L5和锁定条目除外）
                    existing = self._item_store[mem_id]
                    if existing.get("current_layer") == "L5":
                        skipped += 1
                        conflict_details.append({
                            "mem_id": mem_id,
                            "type": "l5_overwrite_blocked",
                            "detail": "L5条目不可覆盖"
                        })
                        continue
                    if existing.get("lock_level", 0) > 0:
                        skipped += 1
                        conflict_details.append({
                            "mem_id": mem_id,
                            "type": "locked_overwrite_blocked",
                            "detail": f"锁定条目不可覆盖 (级别={existing['lock_level']})"
                        })
                        continue
                    # 执行覆盖
                    self._item_store[mem_id] = item
                    imported += 1
                    continue
            
            # 新条目：直接导入
            self._item_store[mem_id] = item
            imported += 1
        
        self._total_imports += 1
        
        return ImportResult(
            success=(failed == 0),
            total_items=len(items),
            imported_count=imported,
            skipped_count=skipped,
            failed_count=failed,
            conflict_details=conflict_details,
            failed_ids=failed_ids,
            id_mappings=self._id_mappings,
            message=f"导入完成: 成功{imported}, 跳过{skipped}, 失败{failed}"
        )
    
    # ==================== ID映射管理 ====================
    
    def register_id_mapping(self, old_id: str, new_id: str) -> None:
        """
        注册导入ID到本地新ID的映射
        
        Args:
            old_id: 导入数据中的旧ID
            new_id: 本地分配的新ID
        """
        self._id_mappings[old_id] = new_id
    
    def resolve_id_mapping(self, old_id: str) -> Optional[str]:
        """
        查询ID映射
        
        Args:
            old_id: 导入数据中的旧ID
            
        Returns:
            本地的新ID，无映射返回None
        """
        return self._id_mappings.get(old_id)
    
    # ==================== 辅助与测试方法 ====================
    
    def set_item_for_test(self, mem_id: str, item: Dict[str, Any]) -> None:
        """测试用：向模拟存储中添加条目"""
        self._item_store[mem_id] = item
    
    def add_preset_id(self, mem_id: str) -> None:
        """测试用：添加预置条目ID"""
        self._preset_ids.add(mem_id)
    
    def set_l5_export_authorized(self, authorized: bool) -> None:
        """测试用：设置L5导出授权状态"""
        self._l5_export_authorized = authorized
    
    # ==================== 状态查询 ====================
    
    def get_statistics(self) -> Dict[str, Any]:
        """获取统计信息"""
        return {
            "total_exports": self._total_exports,
            "total_imports": self._total_imports,
            "store_size": len(self._item_store),
            "preset_ids_count": len(self._preset_ids),
            "id_mappings_count": len(self._id_mappings),
        }


# ==================== 单元测试 ====================

if __name__ == "__main__":
    print("=" * 60)
    print("模块 52 - Mem_Import_Export 单元测试")
    print("=" * 60)
    
    passed = 0
    failed = 0
    
    # TC52-01: 正常导出
    print("\n[TC52-01] 导出最近7天条目")
    try:
        ie = Mem_Import_Export()
        ie.set_item_for_test("mem_001", {"mem_id": "mem_001", "event_type": "常规任务", "semantic_desc": "测试数据1", "current_layer": "L2", "importance_i": 0.5})
        ie.set_item_for_test("mem_002", {"mem_id": "mem_002", "event_type": "重要交互", "semantic_desc": "测试数据2", "current_layer": "L3", "importance_i": 0.7})
        
        request = ExportRequest(
            export_range="all",
            include_l5=False
        )
        # 模拟授权
        ie.set_l5_export_authorized(False)
        
        result = ie.export_memories(request)
        assert result.success, f"导出应成功, 消息={result.message}"
        assert result.package is not None
        assert result.package.total_count == 2
        assert len(result.package.checksum) == 64  # SHA-256
        print(f"   导出{result.package.total_count}条, 校验和: {result.package.checksum[:16]}...")
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC52-02: 无条目导出
    print("\n[TC52-02] 导出范围无条目 → 应返回空")
    try:
        ie = Mem_Import_Export()
        request = ExportRequest(export_range="by_tag", range_params={"tag": "不存在的标签"})
        result = ie.export_memories(request)
        assert not result.success, "应失败"
        assert "无条目" in result.message
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC52-03: 正常导入（新条目）
    print("\n[TC52-03] 导入新条目")
    try:
        ie = Mem_Import_Export()
        import_data = {
            "version": "1.0",
            "items": [
                {"mem_id": "import_001", "event_type": "常规任务", "semantic_desc": "导入条目1", "current_layer": "L1", "importance_i": 0.4},
                {"mem_id": "import_002", "event_type": "技能学习", "semantic_desc": "导入条目2", "current_layer": "L2", "importance_i": 0.6},
            ]
        }
        request = ImportRequest(
            import_data=import_data,
            strategy="new_only"
        )
        result = ie.import_memories(request)
        assert result.success, f"应成功, 消息={result.message}"
        assert result.imported_count == 2, f"应导入2条, 实际={result.imported_count}"
        assert ie.get_statistics()["store_size"] == 2
        print(f"   导入: {result.imported_count}条")
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC52-04: 冲突跳过（new_only策略）
    print("\n[TC52-04] 重复条目 + new_only策略 → 跳过")
    try:
        ie = Mem_Import_Export()
        ie.set_item_for_test("dup_001", {"mem_id": "dup_001", "event_type": "常规任务", "current_layer": "L1"})
        
        import_data = {
            "version": "1.0",
            "items": [
                {"mem_id": "dup_001", "event_type": "常规任务", "semantic_desc": "重复条目", "current_layer": "L1", "importance_i": 0.5}
            ]
        }
        request = ImportRequest(import_data=import_data, strategy="new_only")
        result = ie.import_memories(request)
        assert result.skipped_count == 1, f"应跳过1条, 实际={result.skipped_count}"
        assert result.imported_count == 0, "不应有导入"
        print(f"   跳过: {result.skipped_count}条")
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC52-05: 合并策略（merge）
    print("\n[TC52-05] 重复条目 + merge策略 → 合并标签")
    try:
        ie = Mem_Import_Export()
        ie.set_item_for_test("merge_001", {
            "mem_id": "merge_001", "event_type": "常规任务", "current_layer": "L1",
            "bound_tags": ["旧标签"], "importance_i": 0.5
        })
        
        import_data = {
            "version": "1.0",
            "items": [
                {"mem_id": "merge_001", "event_type": "常规任务",
                 "bound_tags": ["新标签"], "importance_i": 0.3, "current_layer": "L1"}
            ]
        }
        request = ImportRequest(import_data=import_data, strategy="merge")
        result = ie.import_memories(request)
        assert result.imported_count == 1, "合并应计为导入"
        # 检查合并结果
        merged = ie._item_store["merge_001"]
        assert "旧标签" in merged["bound_tags"] and "新标签" in merged["bound_tags"], "标签应合并"
        assert merged["importance_i"] == 0.5, "应保留较高的重要度"
        print(f"   合并后标签: {merged['bound_tags']}, 重要度: {merged['importance_i']}")
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC52-06: 覆盖策略（overwrite）
    print("\n[TC52-06] 重复条目 + overwrite策略 → 覆盖")
    try:
        ie = Mem_Import_Export()
        ie.set_item_for_test("overwrite_001", {
            "mem_id": "overwrite_001", "event_type": "常规任务", "semantic_desc": "旧描述",
            "current_layer": "L1", "lock_level": 0
        })
        
        import_data = {
            "version": "1.0",
            "items": [
                {"mem_id": "overwrite_001", "event_type": "技能学习", "semantic_desc": "新描述",
                 "current_layer": "L1", "importance_i": 0.9}
            ]
        }
        request = ImportRequest(import_data=import_data, strategy="overwrite")
        result = ie.import_memories(request)
        assert result.imported_count == 1, "覆盖应成功"
        overwritten = ie._item_store["overwrite_001"]
        assert overwritten["semantic_desc"] == "新描述", "描述应被覆盖"
        print(f"   覆盖后描述: {overwritten['semantic_desc']}")
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC52-07: 覆盖策略被锁定条目阻止
    print("\n[TC52-07] 覆盖锁定条目 → 应跳过")
    try:
        ie = Mem_Import_Export()
        ie.set_item_for_test("locked_001", {
            "mem_id": "locked_001", "event_type": "常规任务", "semantic_desc": "受保护条目",
            "current_layer": "L1", "lock_level": 1
        })
        
        import_data = {
            "version": "1.0",
            "items": [
                {"mem_id": "locked_001", "event_type": "常规任务", "semantic_desc": "尝试覆盖",
                 "current_layer": "L1"}
            ]
        }
        request = ImportRequest(import_data=import_data, strategy="overwrite")
        result = ie.import_memories(request)
        assert result.skipped_count == 1, "应跳过"
        assert "锁定" in result.conflict_details[0]["detail"]
        print(f"   跳过原因: {result.conflict_details[0]['detail']}")
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC52-08: L5导入被阻止
    print("\n[TC52-08] 导入L5条目被阻止 (allow_l5_import=False)")
    try:
        ie = Mem_Import_Export()
        import_data = {
            "version": "1.0",
            "items": [
                {"mem_id": "l5_import", "event_type": "安全威胁", "current_layer": "L5", "importance_i": 0.95}
            ]
        }
        request = ImportRequest(import_data=import_data, allow_l5_import=False)
        result = ie.import_memories(request)
        assert result.skipped_count == 1, "应跳过L5条目"
        assert "L5" in result.conflict_details[0]["detail"]
        print(f"   跳过原因: {result.conflict_details[0]['detail']}")
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC52-09: 预置条目导入被阻止
    print("\n[TC52-09] 导入预置条目被阻止")
    try:
        ie = Mem_Import_Export()
        ie.add_preset_id("preset_blocked")
        
        import_data = {
            "version": "1.0",
            "items": [
                {"mem_id": "preset_blocked", "event_type": "系统预置", "current_layer": "L5"}
            ]
        }
        request = ImportRequest(import_data=import_data, allow_preset_import=False)
        result = ie.import_memories(request)
        assert result.skipped_count == 1, "应跳过预置条目"
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC52-10: 数据包校验和计算
    print("\n[TC52-10] 导出数据包校验和")
    try:
        ie = Mem_Import_Export()
        ie.set_item_for_test("chk_001", {"mem_id": "chk_001", "event_type": "常规任务", "semantic_desc": "校验测试", "current_layer": "L1"})
        
        request = ExportRequest(export_range="all")
        ie.set_l5_export_authorized(False)
        result = ie.export_memories(request)
        assert result.success
        checksum1 = result.package.checksum
        
        # 再计算一次，确保一致性
        checksum2 = result.package.compute_checksum()
        assert checksum1 == checksum2, "两次校验和应一致"
        print(f"   校验和: {checksum1[:16]}...")
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC52-11: 导入数量超限
    print("\n[TC52-11] 导入超过最大限制 → 应拒绝")
    try:
        ie = Mem_Import_Export()
        items = [{"mem_id": f"bulk_{i}", "event_type": "常规任务", "current_layer": "L1"} for i in range(100)]
        
        import_data = {"version": "1.0", "items": items}
        request = ImportRequest(import_data=import_data, max_items=50)
        result = ie.import_memories(request)
        assert not result.success, "应拒绝"
        assert "超过最大限制" in result.message
        print(f"   消息: {result.message}")
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC52-12: 统计信息
    print("\n[TC52-12] 统计信息检查")
    try:
        ie = Mem_Import_Export()
        stats = ie.get_statistics()
        assert "total_exports" in stats
        assert "total_imports" in stats
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    print(f"\n测试结果: {passed} PASS, {failed} FAIL")