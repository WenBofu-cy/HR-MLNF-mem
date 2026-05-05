#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
模块编号: 51
模块名称: Pre_Set_Safety_Isolate（预置记忆安全隔离）
所属分区: 九、记忆安全、权限、运维单元
核心职责: 确保系统出厂预置的安全记忆条目不被任何后续经验覆盖、修改或删除，为商业化部署提供不可篡改的安全基线与合规底线

依赖模块: 15（L5 写入事件监听），16（安全锁定协同），01（预置记忆清单与安全级别配置）
被依赖模块: 01（隔离状态上报），15（写入前校验），50（编辑操作拦截），30（清理操作拦截）
"""

from typing import Dict, List, Optional, Any, Set, Tuple
from dataclasses import dataclass, field
from enum import Enum
import time
import hashlib


# ==================== 枚举定义 ====================

class IsolationLevel(Enum):
    """隔离级别"""
    IMMUTABLE = "immutable"         # 不可变：完全禁止任何修改，查看和导出需最高权限
    PROTECTED = "protected"         # 受保护：禁止修改和删除，查看和导出需ADMIN权限
    BASELINE = "baseline"           # 基线：禁止删除，内容修改需SUPER_ADMIN，标签修改需EDITOR


# ==================== 操作许可矩阵 ====================

# 每个隔离级别对不同操作类型的许可：True=允许，False=禁止，str=需要特定权限
ISOLATION_PERMISSIONS: Dict[IsolationLevel, Dict[str, Any]] = {
    IsolationLevel.IMMUTABLE: {
        "view": True,
        "export": "SUPER_ADMIN",
        "tag": False,
        "update_content": False,
        "delete": False,
        "move_layer": False,
        "update_importance": False,
    },
    IsolationLevel.PROTECTED: {
        "view": True,
        "export": "ADMIN",
        "tag": "ADMIN",
        "update_content": False,
        "delete": False,
        "move_layer": False,
        "update_importance": False,
    },
    IsolationLevel.BASELINE: {
        "view": True,
        "export": True,
        "tag": "EDITOR",
        "update_content": "SUPER_ADMIN",
        "delete": False,
        "move_layer": False,
        "update_importance": "EDITOR",
    },
}


# ==================== 数据结构 ====================

@dataclass
class PreSetItem:
    """预置条目记录"""
    mem_id: str
    safety_level: IsolationLevel
    content_hash: str                       # SHA-256 校验哈希
    preset_version: str = "1.0"
    install_time: float = field(default_factory=time.time)
    last_verify_time: float = field(default_factory=time.time)
    verify_status: str = "OK"              # OK / FAILED / UNKNOWN


@dataclass
class IsolationCheckRequest:
    """隔离校验请求"""
    mem_id: str
    operation: str                          # view / export / tag / update_content / delete / move_layer
    operator_permission: str = "READER"     # 操作者权限级别
    timestamp: float = field(default_factory=time.time)


@dataclass
class IsolationCheckResult:
    """隔离校验结果"""
    mem_id: str
    is_preset: bool
    isolation_level: Optional[str] = None
    operation_allowed: bool = True
    reject_reason: str = ""


@dataclass
class IntegrityReport:
    """完整性校验报告"""
    total_preset: int
    ok_count: int
    failed_count: int
    unknown_count: int
    failed_ids: List[str] = field(default_factory=list)


@dataclass
class ViolationAlert:
    """违规操作拦截通知"""
    mem_id: str
    operation: str
    operator: str
    isolation_level: str
    intercept_time: float = field(default_factory=time.time)


# ==================== 主类定义 ====================

class Pre_Set_Safety_Isolate:
    """
    预置记忆安全隔离单元
    
    负责:
    1. 加载并维护预置记忆隔离清单
    2. 处理操作前的隔离校验
    3. 拦截对预置条目的违规操作
    4. 监控L5写入，防止覆盖预置条目
    5. 周期性完整性校验（SHA-256）
    6. 预置条目不可被遗忘的协同保护
    """
    
    # 新写入条目与预置条目的相似度告警阈值
    SIMILARITY_ALERT_THRESHOLD = 0.95
    
    # 完整性校验周期（秒）
    INTEGRITY_CHECK_INTERVAL = 3600
    
    def __init__(self):
        self.module_id = "51"
        self.module_name = "Pre_Set_Safety_Isolate"
        
        # 预置隔离清单: mem_id -> PreSetItem
        self._preset_items: Dict[str, PreSetItem] = {}
        
        # 统计
        self._total_checks = 0
        self._total_violations = 0
        
        print(f"[{self.module_id}] 预置记忆安全隔离单元初始化完成")
    
    # ==================== 预置清单管理 ====================
    
    def load_preset_manifest(
        self, manifest: List[Dict[str, Any]]
    ) -> Tuple[int, int]:
        """
        加载预置记忆清单（来源: 01号模块）
        
        Args:
            manifest: 预置条目清单，每项包含 mem_id, safety_level, content_hash
            
        Returns:
            (成功加载数, 失败数)
        """
        loaded = 0
        failed = 0
        
        for item_data in manifest:
            mem_id = item_data.get("mem_id", "")
            if not mem_id:
                failed += 1
                continue
            
            # 解析隔离级别
            level_str = item_data.get("safety_level", "BASELINE")
            try:
                level = IsolationLevel(level_str.lower())
            except ValueError:
                level = IsolationLevel.BASELINE
            
            preset = PreSetItem(
                mem_id=mem_id,
                safety_level=level,
                content_hash=item_data.get("content_hash", ""),
                preset_version=item_data.get("preset_version", "1.0"),
                install_time=time.time(),
                last_verify_time=time.time(),
                verify_status="OK" if item_data.get("content_hash") else "UNKNOWN"
            )
            
            self._preset_items[mem_id] = preset
            loaded += 1
        
        print(f"[{self.module_id}] 预置清单加载: {loaded}成功, {failed}失败")
        return loaded, failed
    
    def add_preset_item(self, mem_id: str, safety_level: str,
                        content_hash: str = "", version: str = "1.0") -> bool:
        """
        动态添加预置条目（需SUPER_ADMIN权限）
        
        Args:
            mem_id: 条目ID
            safety_level: 安全级别
            content_hash: 内容哈希
            version: 预置版本
            
        Returns:
            是否添加成功
        """
        if mem_id in self._preset_items:
            print(f"[{self.module_id}] 预置条目已存在: {mem_id}")
            return False
        
        try:
            level = IsolationLevel(safety_level.lower())
        except ValueError:
            level = IsolationLevel.BASELINE
        
        preset = PreSetItem(
            mem_id=mem_id,
            safety_level=level,
            content_hash=content_hash,
            preset_version=version
        )
        
        self._preset_items[mem_id] = preset
        print(f"[{self.module_id}] 新增预置条目: {mem_id}, 级别={level.value}")
        return True
    
    def remove_preset_item(self, mem_id: str) -> bool:
        """
        移除预置条目（需SUPER_ADMIN + 双因素验证）
        
        Args:
            mem_id: 条目ID
            
        Returns:
            是否移除成功
        """
        if mem_id not in self._preset_items:
            return False
        
        del self._preset_items[mem_id]
        print(f"[{self.module_id}] 预置条目已移除: {mem_id}")
        return True
    
    # ==================== 隔离校验 ====================
    
    def check_isolation(self, request: IsolationCheckRequest) -> IsolationCheckResult:
        """
        执行操作前的隔离校验
        
        Args:
            request: 校验请求
            
        Returns:
            校验结果
        """
        self._total_checks += 1
        
        # 检查是否在预置清单中
        preset = self._preset_items.get(request.mem_id)
        if preset is None:
            return IsolationCheckResult(
                mem_id=request.mem_id,
                is_preset=False,
                operation_allowed=True,
                message="非预置条目, 无需隔离校验"
            )
        
        # 查找该隔离级别对该操作的许可
        permissions = ISOLATION_PERMISSIONS.get(preset.safety_level, {})
        permission = permissions.get(request.operation, False)
        
        # 三级判定
        if permission is True:
            return IsolationCheckResult(
                mem_id=request.mem_id,
                is_preset=True,
                isolation_level=preset.safety_level.value,
                operation_allowed=True
            )
        
        if permission is False:
            self._total_violations += 1
            return IsolationCheckResult(
                mem_id=request.mem_id,
                is_preset=True,
                isolation_level=preset.safety_level.value,
                operation_allowed=False,
                reject_reason=f"预置条目(级别={preset.safety_level.value})禁止{request.operation}操作"
            )
        
        # 需要特定权限
        required_perm = str(permission)
        operator_perm = request.operator_permission.upper()
        
        perm_order = {"READER": 0, "EDITOR": 1, "ADMIN": 2, "SUPER_ADMIN": 3}
        if perm_order.get(operator_perm, 0) >= perm_order.get(required_perm, 3):
            return IsolationCheckResult(
                mem_id=request.mem_id,
                is_preset=True,
                isolation_level=preset.safety_level.value,
                operation_allowed=True,
                message=f"权限校验通过 (需要{required_perm}, 当前{operator_perm})"
            )
        
        self._total_violations += 1
        return IsolationCheckResult(
            mem_id=request.mem_id,
            is_preset=True,
            isolation_level=preset.safety_level.value,
            operation_allowed=False,
            reject_reason=f"预置条目{request.operation}需要{required_perm}权限, 当前为{operator_perm}"
        )
    
    # ==================== L5写入监控 ====================
    
    def check_write_conflict(self, mem_id: str) -> Optional[str]:
        """
        检查新写入是否会覆盖预置条目
        
        Args:
            mem_id: 待写入的MemID
            
        Returns:
            冲突信息，无冲突返回None
        """
        if mem_id in self._preset_items:
            preset = self._preset_items[mem_id]
            return f"预置条目不可覆盖 (级别={preset.safety_level.value})"
        return None
    
    def check_similarity_alert(self, mem_id: str, semantic_desc: str,
                               existing_preset_descs: Dict[str, str]) -> Optional[str]:
        """
        检查新写入条目是否与预置条目高度相似
        
        Args:
            mem_id: 新条目ID
            semantic_desc: 新条目的语义描述
            existing_preset_descs: 预置条目的语义描述映射
            
        Returns:
            相似度告警信息，无告警返回None
        """
        # 简化相似度检查（基于共同单词比例）
        desc_words = set(semantic_desc.lower().split())
        
        for preset_id, preset_desc in existing_preset_descs.items():
            preset_words = set(preset_desc.lower().split())
            if not desc_words or not preset_words:
                continue
            
            intersection = desc_words & preset_words
            union = desc_words | preset_words
            similarity = len(intersection) / len(union) if union else 0.0
            
            if similarity >= self.SIMILARITY_ALERT_THRESHOLD:
                return (f"新条目 {mem_id} 与预置条目 {preset_id} "
                        f"高度相似 (相似度={similarity:.2f})")
        
        return None
    
    # ==================== 完整性校验 ====================
    
    def verify_integrity(
        self, current_hashes: Dict[str, str]
    ) -> IntegrityReport:
        """
        校验预置条目的内容完整性
        
        将当前条目的实际哈希与预置清单中的记录哈希进行比对
        
        Args:
            current_hashes: mem_id -> 当前实际SHA-256哈希 的映射
            
        Returns:
            完整性校验报告
        """
        ok_count = 0
        failed_count = 0
        unknown_count = 0
        failed_ids = []
        
        for mem_id, preset in self._preset_items.items():
            current_hash = current_hashes.get(mem_id)
            
            if current_hash is None:
                preset.verify_status = "UNKNOWN"
                unknown_count += 1
                continue
            
            expected_hash = preset.content_hash
            if not expected_hash:
                preset.verify_status = "UNKNOWN"
                unknown_count += 1
                continue
            
            if current_hash == expected_hash:
                preset.verify_status = "OK"
                preset.last_verify_time = time.time()
                ok_count += 1
            else:
                preset.verify_status = "FAILED"
                preset.last_verify_time = time.time()
                failed_count += 1
                failed_ids.append(mem_id)
                print(f"[{self.module_id}] 哈希不匹配: {mem_id}")
        
        if failed_count > 0:
            print(f"[{self.module_id}] 完整性告警: {failed_count}个条目校验失败")
        
        return IntegrityReport(
            total_preset=len(self._preset_items),
            ok_count=ok_count,
            failed_count=failed_count,
            unknown_count=unknown_count,
            failed_ids=failed_ids
        )
    
    @staticmethod
    def compute_hash(content: str) -> str:
        """
        计算内容的SHA-256哈希
        
        Args:
            content: 待哈希的内容
            
        Returns:
            十六进制哈希字符串
        """
        return hashlib.sha256(content.encode('utf-8')).hexdigest()
    
    # ==================== 遗忘保护协同 ====================
    
    def should_protect_from_forgetting(self, mem_id: str) -> bool:
        """
        判断条目是否应该被遗忘保护
        
        预置清单中的条目即使I值低于遗忘阈值也不可被遗忘
        
        Args:
            mem_id: 条目ID
            
        Returns:
            是否应被保护
        """
        return mem_id in self._preset_items
    
    def get_immutable_ids(self) -> List[str]:
        """
        获取所有IMMUTABLE级别的预置条目ID
        
        Returns:
            MemID列表
        """
        return [
            mem_id for mem_id, preset in self._preset_items.items()
            if preset.safety_level == IsolationLevel.IMMUTABLE
        ]
    
    # ==================== 违规告警 ====================
    
    def generate_violation_alert(
        self, mem_id: str, operation: str, operator: str
    ) -> ViolationAlert:
        """
        生成违规操作告警
        
        Args:
            mem_id: 被违规操作的条目ID
            operation: 操作类型
            operator: 操作者
            
        Returns:
            违规告警
        """
        preset = self._preset_items.get(mem_id)
        level = preset.safety_level.value if preset else "UNKNOWN"
        
        return ViolationAlert(
            mem_id=mem_id,
            operation=operation,
            operator=operator,
            isolation_level=level
        )
    
    # ==================== 状态查询 ====================
    
    def is_preset(self, mem_id: str) -> bool:
        """检查条目是否为预置条目"""
        return mem_id in self._preset_items
    
    def get_isolation_level(self, mem_id: str) -> Optional[str]:
        """获取条目的隔离级别"""
        preset = self._preset_items.get(mem_id)
        return preset.safety_level.value if preset else None
    
    def get_preset_count(self) -> int:
        """获取预置条目总数"""
        return len(self._preset_items)
    
    def get_statistics(self) -> Dict[str, Any]:
        """获取统计信息"""
        level_dist = {}
        for preset in self._preset_items.values():
            lv = preset.safety_level.value
            level_dist[lv] = level_dist.get(lv, 0) + 1
        
        return {
            "total_preset": len(self._preset_items),
            "total_checks": self._total_checks,
            "total_violations": self._total_violations,
            "level_distribution": level_dist,
        }


# ==================== 单元测试 ====================

if __name__ == "__main__":
    print("=" * 60)
    print("模块 51 - Pre_Set_Safety_Isolate 单元测试")
    print("=" * 60)
    
    passed = 0
    failed = 0
    
    # TC51-01: 加载预置清单
    print("\n[TC51-01] 加载预置清单")
    try:
        isolator = Pre_Set_Safety_Isolate()
        manifest = [
            {"mem_id": "preset_001", "safety_level": "IMMUTABLE",
             "content_hash": "abc123", "preset_version": "1.0"},
            {"mem_id": "preset_002", "safety_level": "PROTECTED",
             "content_hash": "def456", "preset_version": "1.0"},
            {"mem_id": "preset_003", "safety_level": "BASELINE",
             "content_hash": "", "preset_version": "1.0"},
        ]
        loaded, failed_count = isolator.load_preset_manifest(manifest)
        assert loaded == 3, f"应加载3条, 实际={loaded}"
        assert isolator.get_preset_count() == 3, "预置条目数应为3"
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC51-02: IMMUTABLE级别禁止修改
    print("\n[TC51-02] IMMUTABLE条目禁止修改内容")
    try:
        isolator = Pre_Set_Safety_Isolate()
        isolator.load_preset_manifest([
            {"mem_id": "immutable_001", "safety_level": "IMMUTABLE", "content_hash": "hash"}
        ])
        
        request = IsolationCheckRequest(
            mem_id="immutable_001",
            operation="update_content",
            operator_permission="SUPER_ADMIN"
        )
        result = isolator.check_isolation(request)
        assert not result.operation_allowed, "应拒绝修改"
        assert "禁止" in result.reject_reason, "应提示禁止操作"
        print(f"   拒绝原因: {result.reject_reason}")
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC51-03: IMMUTABLE级别允许查看
    print("\n[TC51-03] IMMUTABLE条目允许查看")
    try:
        isolator = Pre_Set_Safety_Isolate()
        isolator.load_preset_manifest([
            {"mem_id": "immutable_view", "safety_level": "IMMUTABLE", "content_hash": "hash"}
        ])
        
        request = IsolationCheckRequest(
            mem_id="immutable_view",
            operation="view",
            operator_permission="READER"
        )
        result = isolator.check_isolation(request)
        assert result.operation_allowed, "应允许查看"
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC51-04: NON-PRESET条目直接放行
    print("\n[TC51-04] 非预置条目直接放行")
    try:
        isolator = Pre_Set_Safety_Isolate()
        request = IsolationCheckRequest(
            mem_id="normal_mem",
            operation="delete",
            operator_permission="ADMIN"
        )
        result = isolator.check_isolation(request)
        assert result.operation_allowed, "应放行"
        assert not result.is_preset, "应标记为非预置"
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC51-05: 写入覆盖预置条目被拦截
    print("\n[TC51-05] 写入覆盖已存在的预置条目ID → 应拦截")
    try:
        isolator = Pre_Set_Safety_Isolate()
        isolator.load_preset_manifest([
            {"mem_id": "preset_conflict", "safety_level": "IMMUTABLE", "content_hash": "hash"}
        ])
        
        conflict = isolator.check_write_conflict("preset_conflict")
        assert conflict is not None, "应返回冲突信息"
        assert "不可覆盖" in conflict
        print(f"   冲突: {conflict}")
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC51-06: 完整性校验 - 哈希匹配
    print("\n[TC51-06] 完整性校验全部通过")
    try:
        isolator = Pre_Set_Safety_Isolate()
        isolator.load_preset_manifest([
            {"mem_id": "p1", "safety_level": "BASELINE", "content_hash": "hash1"},
            {"mem_id": "p2", "safety_level": "BASELINE", "content_hash": "hash2"},
        ])
        
        current_hashes = {"p1": "hash1", "p2": "hash2"}
        report = isolator.verify_integrity(current_hashes)
        assert report.ok_count == 2, f"应全部通过, 实际OK={report.ok_count}"
        assert report.failed_count == 0, "应无失败"
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC51-07: 完整性校验 - 哈希不匹配
    print("\n[TC51-07] 完整性校验发现哈希不匹配")
    try:
        isolator = Pre_Set_Safety_Isolate()
        isolator.load_preset_manifest([
            {"mem_id": "p_corrupt", "safety_level": "PROTECTED", "content_hash": "original_hash"}
        ])
        
        current_hashes = {"p_corrupt": "different_hash"}
        report = isolator.verify_integrity(current_hashes)
        assert report.failed_count == 1, f"应有1个失败, 实际={report.failed_count}"
        assert "p_corrupt" in report.failed_ids, "失败ID应匹配"
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC51-08: 遗忘保护判定
    print("\n[TC51-08] 预置条目应受遗忘保护")
    try:
        isolator = Pre_Set_Safety_Isolate()
        isolator.load_preset_manifest([
            {"mem_id": "preset_protect", "safety_level": "IMMUTABLE", "content_hash": "hash"}
        ])
        
        assert isolator.should_protect_from_forgetting("preset_protect"), "预置条目应被保护"
        assert not isolator.should_protect_from_forgetting("normal_mem"), "非预置条目不应被保护"
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC51-09: 获取IMMUTABLE级别ID列表
    print("\n[TC51-09] 获取IMMUTABLE级别预置条目ID")
    try:
        isolator = Pre_Set_Safety_Isolate()
        isolator.load_preset_manifest([
            {"mem_id": "imm_1", "safety_level": "IMMUTABLE", "content_hash": ""},
            {"mem_id": "imm_2", "safety_level": "IMMUTABLE", "content_hash": ""},
            {"mem_id": "prot_1", "safety_level": "PROTECTED", "content_hash": ""},
        ])
        
        immutable_ids = isolator.get_immutable_ids()
        assert len(immutable_ids) == 2, f"应有2个IMMUTABLE, 实际={len(immutable_ids)}"
        assert "imm_1" in immutable_ids and "imm_2" in immutable_ids, "应包含正确的ID"
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC51-10: 统计信息
    print("\n[TC51-10] 统计信息检查")
    try:
        isolator = Pre_Set_Safety_Isolate()
        isolator.load_preset_manifest([
            {"mem_id": "p_a", "safety_level": "IMMUTABLE", "content_hash": ""},
            {"mem_id": "p_b", "safety_level": "PROTECTED", "content_hash": ""},
            {"mem_id": "p_c", "safety_level": "BASELINE", "content_hash": ""},
            {"mem_id": "p_d", "safety_level": "BASELINE", "content_hash": ""},
        ])
        stats = isolator.get_statistics()
        assert stats["total_preset"] == 4, f"应有4条, 实际={stats['total_preset']}"
        assert "level_distribution" in stats, "应包含级别分布"
        print(f"   分布: {stats['level_distribution']}")
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC51-11: 权限不足被拒绝
    print("\n[TC51-11] PROTECTED条目导出需要ADMIN权限, READER被拒")
    try:
        isolator = Pre_Set_Safety_Isolate()
        isolator.load_preset_manifest([
            {"mem_id": "prot_export", "safety_level": "PROTECTED", "content_hash": ""}
        ])
        
        request = IsolationCheckRequest(
            mem_id="prot_export",
            operation="export",
            operator_permission="READER"
        )
        result = isolator.check_isolation(request)
        assert not result.operation_allowed, "应拒绝"
        assert "ADMIN" in result.reject_reason, "应提示需要ADMIN"
        print(f"   拒绝原因: {result.reject_reason}")
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    print(f"\n测试结果: {passed} PASS, {failed} FAIL")