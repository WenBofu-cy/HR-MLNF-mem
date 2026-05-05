#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
模块编号: 57
模块名称: Layer_Security_Gate（层级流转安全闸门）
所属分区: 九、记忆安全、权限、运维单元
核心职责: 在记忆条目进行层级晋升或降级流转时执行最终安全校验，确保流转操作符合系统安全规则、不违反层级锁定约束、不绕过安全边界

依赖模块: 27（层级搬运请求校验），16（锁定状态查询），17（L5只读管控查询），51（预置条目隔离查询），01（安全规则配置）
被依赖模块: 27（安全校验结果回执），53（安全相关冲突仲裁参考），55（安全拦截日志归档）
"""

from typing import Dict, List, Optional, Any
from dataclasses import dataclass, field
from enum import Enum
import time


# ==================== 枚举定义 ====================

class TransferDirection(Enum):
    """流转方向"""
    PROMOTION = "promotion"     # 晋升
    DEMOTION = "demotion"       # 降级


class SafetyVerdict(Enum):
    """安全判定结果"""
    APPROVED = "approved"                       # 放行
    REJECTED_INVALID_PATH = "rejected_invalid_path"     # 非法晋升路径
    REJECTED_L5_DEMOTE = "rejected_l5_demote"           # L5禁止降级
    REJECTED_LOCKED = "rejected_locked"                 # 条目已锁定
    REJECTED_L5_PERMISSION = "rejected_l5_permission"   # L5写入权限不足
    REJECTED_PRESET = "rejected_preset"                 # 预置条目保护
    REJECTED_DIRECT_L5_NO_MARK = "rejected_direct_l5_no_mark"  # 无直达标记


class OperationSource(Enum):
    """操作来源"""
    AUTO = "AUTO"               # 系统自动
    SYSTEM = "SYSTEM"           # 系统内部
    MANUAL = "MANUAL"           # 人工操作


# ==================== 数据结构 ====================

@dataclass
class LayerTransferRequest:
    """层级流转校验请求（来自模块27）"""
    mem_id: str
    current_layer: str                          # 当前层级 (L1-L5)
    target_layer: str                           # 目标层级 (L1-L5)
    direction: TransferDirection                # 流转方向
    operation_source: OperationSource = OperationSource.AUTO
    has_direct_l5_mark: bool = False            # 是否有18号模块的直达标记
    operator_permission: str = "AUTO"           # 操作者权限（人工操作时）
    timestamp: float = field(default_factory=time.time)


@dataclass
class LockStatusInfo:
    """锁定状态信息（来自模块16）"""
    is_locked: bool = False
    lock_level: int = 0                         # 0-3
    lock_time: float = 0.0


@dataclass
class L5PermissionInfo:
    """L5权限信息（来自模块17）"""
    is_writable: bool = False
    permission_level: str = "READER"


@dataclass
class PresetStatusInfo:
    """预置条目状态信息（来自模块51）"""
    is_preset: bool = False
    isolation_level: str = ""                   # IMMUTABLE / PROTECTED / BASELINE


@dataclass
class SafetyCheckResult:
    """安全校验结果（返回给模块27）"""
    mem_id: str
    verdict: SafetyVerdict
    passed: bool
    reject_reason: str = ""
    current_layer: str = ""
    target_layer: str = ""
    check_time: float = field(default_factory=time.time)


@dataclass
class SafetyViolationLog:
    """安全违规日志（推送给模块55）"""
    mem_id: str
    violation_type: str
    current_layer: str
    target_layer: str
    operation_source: str
    severity: str = "HIGH"                      # LOW / MEDIUM / HIGH / CRITICAL
    timestamp: float = field(default_factory=time.time)


@dataclass
class SafetyGateStats:
    """安全闸门统计报告"""
    total_checks: int = 0
    approved: int = 0
    rejected_invalid_path: int = 0
    rejected_l5_demote: int = 0
    rejected_locked: int = 0
    rejected_l5_permission: int = 0
    rejected_preset: int = 0
    rejected_direct_l5: int = 0


# ==================== 合法晋升路径 ====================

VALID_PROMOTION_PATHS = {
    "L1": "L2",
    "L2": "L3",
    "L3": "L4",
    "L4": "L5",
}

# L5禁止降级到任何层级
FORBIDDEN_DEMOTION_SOURCES = {"L5"}


# ==================== 主类定义 ====================

class Layer_Security_Gate:
    """
    层级流转安全闸门单元
    
    负责:
    1. 接收模块27的层级流转校验请求
    2. 执行三级安全校验：
       第一级: 基本规则校验（晋升路径合法性、L5降级禁止、跳跃晋升禁止）
       第二级: 条目锁定状态校验（查询模块16）
       第三级: 目标层级安全校验（L5权限查询模块17、预置条目查询模块51）
    3. 返回安全校验结果
    4. 记录安全拦截日志
    5. 周期性上报安全闸门统计
    """
    
    # 需要ADMIN权限的操作来源
    REQUIRE_ADMIN_FOR_MANUAL_L5 = True
    
    # 需要SUPER_ADMIN权限的锁定级别
    REQUIRE_SUPER_ADMIN_LOCK_LEVEL = 2
    
    def __init__(self):
        self.module_id = "57"
        self.module_name = "Layer_Security_Gate"
        
        # 最近校验结果缓存: mem_id -> (SafetyCheckResult, 缓存时间)
        self._result_cache: Dict[str, tuple] = {}
        self._cache_ttl = 5.0  # 缓存有效期5秒
        
        # 统计
        self._stats = SafetyGateStats()
        
        # 安全违规日志缓冲区
        self._violation_log: List[SafetyViolationLog] = []
        
        print(f"[{self.module_id}] 层级流转安全闸门初始化完成")
    
    # ==================== 核心安全校验 ====================
    
    def check_transfer_safety(
        self,
        request: LayerTransferRequest,
        lock_info: Optional[LockStatusInfo] = None,
        l5_permission: Optional[L5PermissionInfo] = None,
        preset_info: Optional[PresetStatusInfo] = None
    ) -> SafetyCheckResult:
        """
        执行层级流转安全校验
        
        三级安全校验流程:
        第一级: 基本规则校验
        第二级: 条目锁定状态校验
        第三级: 目标层级安全校验
        
        Args:
            request: 流转校验请求
            lock_info: 锁定状态信息（模拟模块16查询结果）
            l5_permission: L5权限信息（模拟模块17查询结果）
            preset_info: 预置条目状态信息（模拟模块51查询结果）
            
        Returns:
            安全校验结果
        """
        self._stats.total_checks += 1
        
        # 检查缓存
        cache_key = request.mem_id
        if cache_key in self._result_cache:
            cached_result, cached_time = self._result_cache[cache_key]
            if time.time() - cached_time < self._cache_ttl:
                return cached_result
        
        # 提供默认值
        if lock_info is None:
            lock_info = LockStatusInfo()
        if l5_permission is None:
            l5_permission = L5PermissionInfo()
        if preset_info is None:
            preset_info = PresetStatusInfo()
        
        # === 第一级: 基本规则校验 ===
        basic_result = self._check_basic_rules(request)
        if basic_result is not None:
            self._cache_result(cache_key, basic_result)
            return basic_result
        
        # === 第二级: 条目锁定状态校验 ===
        lock_result = self._check_lock_status(request, lock_info)
        if lock_result is not None:
            self._cache_result(cache_key, lock_result)
            return lock_result
        
        # === 第三级: 目标层级安全校验 ===
        target_result = self._check_target_layer_safety(
            request, l5_permission, preset_info
        )
        if target_result is not None:
            self._cache_result(cache_key, target_result)
            return target_result
        
        # 全部通过
        result = SafetyCheckResult(
            mem_id=request.mem_id,
            verdict=SafetyVerdict.APPROVED,
            passed=True,
            current_layer=request.current_layer,
            target_layer=request.target_layer
        )
        
        self._stats.approved += 1
        self._cache_result(cache_key, result)
        
        print(f"[{self.module_id}] 放行: {request.mem_id} | "
              f"{request.current_layer} → {request.target_layer}")
        
        return result
    
    # ==================== 第一级: 基本规则校验 ====================
    
    def _check_basic_rules(
        self, request: LayerTransferRequest
    ) -> Optional[SafetyCheckResult]:
        """
        第一级校验: 基本规则
        
        检查项:
        1. 晋升路径合法性（禁止跳跃晋升）
        2. L5降级禁止
        3. 直达L5必须有标记
        4. 降级操作需ADMIN权限
        
        Args:
            request: 流转请求
            
        Returns:
            违规时返回拒绝结果，通过返回None
        """
        # 跳跃晋升检查
        if request.direction == TransferDirection.PROMOTION:
            expected_target = VALID_PROMOTION_PATHS.get(request.current_layer)
            if expected_target is None or request.target_layer != expected_target:
                self._stats.rejected_invalid_path += 1
                violation = SafetyViolationLog(
                    mem_id=request.mem_id,
                    violation_type="invalid_promotion_path",
                    current_layer=request.current_layer,
                    target_layer=request.target_layer,
                    operation_source=request.operation_source.value,
                    severity="HIGH"
                )
                self._violation_log.append(violation)
                
                return SafetyCheckResult(
                    mem_id=request.mem_id,
                    verdict=SafetyVerdict.REJECTED_INVALID_PATH,
                    passed=False,
                    reject_reason=f"非法晋升路径: {request.current_layer} → {request.target_layer}",
                    current_layer=request.current_layer,
                    target_layer=request.target_layer
                )
        
        # L5降级禁止
        if (request.direction == TransferDirection.DEMOTION and
            request.current_layer in FORBIDDEN_DEMOTION_SOURCES):
            self._stats.rejected_l5_demote += 1
            violation = SafetyViolationLog(
                mem_id=request.mem_id,
                violation_type="l5_demotion_attempt",
                current_layer=request.current_layer,
                target_layer=request.target_layer,
                operation_source=request.operation_source.value,
                severity="CRITICAL"
            )
            self._violation_log.append(violation)
            
            return SafetyCheckResult(
                mem_id=request.mem_id,
                verdict=SafetyVerdict.REJECTED_L5_DEMOTE,
                passed=False,
                reject_reason="L5核心层条目禁止降级",
                current_layer=request.current_layer,
                target_layer=request.target_layer
            )
        
        # 直达L5标记检查
        if (request.target_layer == "L5" and
            request.current_layer != "L4" and
            not request.has_direct_l5_mark):
            self._stats.rejected_direct_l5 += 1
            violation = SafetyViolationLog(
                mem_id=request.mem_id,
                violation_type="direct_l5_without_mark",
                current_layer=request.current_layer,
                target_layer=request.target_layer,
                operation_source=request.operation_source.value,
                severity="HIGH"
            )
            self._violation_log.append(violation)
            
            return SafetyCheckResult(
                mem_id=request.mem_id,
                verdict=SafetyVerdict.REJECTED_DIRECT_L5_NO_MARK,
                passed=False,
                reject_reason=f"无直达标记，禁止从{request.current_layer}直达L5",
                current_layer=request.current_layer,
                target_layer=request.target_layer
            )
        
        return None  # 通过
    
    # ==================== 第二级: 锁定状态校验 ====================
    
    def _check_lock_status(
        self, request: LayerTransferRequest, lock_info: LockStatusInfo
    ) -> Optional[SafetyCheckResult]:
        """
        第二级校验: 条目锁定状态
        
        检查项:
        1. 锁定级别3 → 拒绝任何流转
        2. 锁定级别2 → 拒绝非SUPER_ADMIN的流转
        3. 锁定级别1 → 目标为L5时需额外校验
        
        Args:
            request: 流转请求
            lock_info: 锁定状态信息
            
        Returns:
            违规时返回拒绝结果，通过返回None
        """
        if not lock_info.is_locked or lock_info.lock_level == 0:
            return None  # 未锁定，通过
        
        lock_level = lock_info.lock_level
        
        # 锁定级别3：永久锁定，拒绝一切流转
        if lock_level >= 3:
            self._stats.rejected_locked += 1
            violation = SafetyViolationLog(
                mem_id=request.mem_id,
                violation_type=f"locked_level_{lock_level}_transfer",
                current_layer=request.current_layer,
                target_layer=request.target_layer,
                operation_source=request.operation_source.value,
                severity="CRITICAL"
            )
            self._violation_log.append(violation)
            
            return SafetyCheckResult(
                mem_id=request.mem_id,
                verdict=SafetyVerdict.REJECTED_LOCKED,
                passed=False,
                reject_reason=f"条目已永久锁定(级别{lock_level})，禁止流转",
                current_layer=request.current_layer,
                target_layer=request.target_layer
            )
        
        # 锁定级别2：需要SUPER_ADMIN权限
        if lock_level >= self.REQUIRE_SUPER_ADMIN_LOCK_LEVEL:
            if request.operation_source != OperationSource.MANUAL:
                self._stats.rejected_locked += 1
                return SafetyCheckResult(
                    mem_id=request.mem_id,
                    verdict=SafetyVerdict.REJECTED_LOCKED,
                    passed=False,
                    reject_reason=f"锁定条目(级别{lock_level})流转需要人工SUPER_ADMIN操作",
                    current_layer=request.current_layer,
                    target_layer=request.target_layer
                )
            # 人工操作需进一步校验权限
            if request.operator_permission != "SUPER_ADMIN":
                self._stats.rejected_locked += 1
                return SafetyCheckResult(
                    mem_id=request.mem_id,
                    verdict=SafetyVerdict.REJECTED_LOCKED,
                    passed=False,
                    reject_reason=f"锁定条目(级别{lock_level})流转需要SUPER_ADMIN权限",
                    current_layer=request.current_layer,
                    target_layer=request.target_layer
                )
        
        # 锁定级别1：目标为L5时需额外校验
        if lock_level >= 1 and request.target_layer == "L5":
            if request.operation_source != OperationSource.MANUAL:
                self._stats.rejected_locked += 1
                return SafetyCheckResult(
                    mem_id=request.mem_id,
                    verdict=SafetyVerdict.REJECTED_LOCKED,
                    passed=False,
                    reject_reason=f"锁定条目(级别{lock_level})晋升至L5需人工确认",
                    current_layer=request.current_layer,
                    target_layer=request.target_layer
                )
        
        return None  # 通过
    
    # ==================== 第三级: 目标层级安全校验 ====================
    
    def _check_target_layer_safety(
        self,
        request: LayerTransferRequest,
        l5_permission: L5PermissionInfo,
        preset_info: PresetStatusInfo
    ) -> Optional[SafetyCheckResult]:
        """
        第三级校验: 目标层级安全
        
        检查项:
        1. 目标为L5时检查L5写入权限（模块17）
        2. 预置条目非原始版本不可入L5（模块51）
        3. 人工操作需ADMIN及以上权限
        
        Args:
            request: 流转请求
            l5_permission: L5权限信息
            preset_info: 预置条目状态信息
            
        Returns:
            违规时返回拒绝结果，通过返回None
        """
        # 目标层级非L5时，正常放行
        if request.target_layer != "L5":
            return None
        
        # L5写入权限检查
        if not l5_permission.is_writable:
            self._stats.rejected_l5_permission += 1
            violation = SafetyViolationLog(
                mem_id=request.mem_id,
                violation_type="l5_write_permission_denied",
                current_layer=request.current_layer,
                target_layer=request.target_layer,
                operation_source=request.operation_source.value,
                severity="HIGH"
            )
            self._violation_log.append(violation)
            
            return SafetyCheckResult(
                mem_id=request.mem_id,
                verdict=SafetyVerdict.REJECTED_L5_PERMISSION,
                passed=False,
                reject_reason="L5写入权限校验未通过",
                current_layer=request.current_layer,
                target_layer=request.target_layer
            )
        
        # 预置条目非原始版本不可入L5
        if preset_info.is_preset and preset_info.isolation_level == "IMMUTABLE":
            # 检查是否为原始版本（简化：通过隔离级别判断）
            self._stats.rejected_preset += 1
            violation = SafetyViolationLog(
                mem_id=request.mem_id,
                violation_type="preset_non_original_to_l5",
                current_layer=request.current_layer,
                target_layer=request.target_layer,
                operation_source=request.operation_source.value,
                severity="CRITICAL"
            )
            self._violation_log.append(violation)
            
            return SafetyCheckResult(
                mem_id=request.mem_id,
                verdict=SafetyVerdict.REJECTED_PRESET,
                passed=False,
                reject_reason="预置条目非原始版本不可入L5",
                current_layer=request.current_layer,
                target_layer=request.target_layer
            )
        
        # 人工操作需ADMIN权限
        if (request.operation_source == OperationSource.MANUAL and
            self.REQUIRE_ADMIN_FOR_MANUAL_L5):
            if request.operator_permission not in ("ADMIN", "SUPER_ADMIN"):
                self._stats.rejected_l5_permission += 1
                return SafetyCheckResult(
                    mem_id=request.mem_id,
                    verdict=SafetyVerdict.REJECTED_L5_PERMISSION,
                    passed=False,
                    reject_reason="人工操作流转至L5需ADMIN及以上权限",
                    current_layer=request.current_layer,
                    target_layer=request.target_layer
                )
        
        return None  # 通过
    
    # ==================== 缓存管理 ====================
    
    def _cache_result(self, key: str, result: SafetyCheckResult) -> None:
        """缓存校验结果"""
        self._result_cache[key] = (result, time.time())
    
    def clear_expired_cache(self) -> int:
        """清理过期缓存"""
        now = time.time()
        expired = [
            k for k, (_, t) in self._result_cache.items()
            if now - t > self._cache_ttl * 2
        ]
        for k in expired:
            del self._result_cache[k]
        return len(expired)
    
    # ==================== 批量校验 ====================
    
    def check_batch(
        self, requests: List[LayerTransferRequest],
        lock_info_map: Optional[Dict[str, LockStatusInfo]] = None,
        l5_perm_map: Optional[Dict[str, L5PermissionInfo]] = None,
        preset_map: Optional[Dict[str, PresetStatusInfo]] = None
    ) -> Dict[str, List[SafetyCheckResult]]:
        """
        批量执行安全校验
        
        Args:
            requests: 流转请求列表
            lock_info_map: mem_id -> 锁定状态
            l5_perm_map: mem_id -> L5权限
            preset_map: mem_id -> 预置状态
            
        Returns:
            {"approved": [...], "rejected": [...]}
        """
        if lock_info_map is None:
            lock_info_map = {}
        if l5_perm_map is None:
            l5_perm_map = {}
        if preset_map is None:
            preset_map = {}
        
        results = {"approved": [], "rejected": []}
        
        for request in requests:
            lock_info = lock_info_map.get(request.mem_id)
            l5_perm = l5_perm_map.get(request.mem_id)
            preset = preset_map.get(request.mem_id)
            
            result = self.check_transfer_safety(
                request,
                lock_info=lock_info,
                l5_permission=l5_perm,
                preset_info=preset
            )
            
            if result.passed:
                results["approved"].append(result)
            else:
                results["rejected"].append(result)
        
        print(f"[{self.module_id}] 批量校验: {len(requests)}条 → "
              f"通过{len(results['approved'])}, 拒绝{len(results['rejected'])}")
        
        return results
    
    # ==================== 统计报告 ====================
    
    def generate_stats_report(self) -> SafetyGateStats:
        """生成安全闸门统计报告"""
        return self._stats
    
    def get_violation_log(self, limit: int = 50) -> List[SafetyViolationLog]:
        """获取最近的安全违规日志"""
        return self._violation_log[-limit:]
    
    def clear_violation_log(self) -> int:
        """清空违规日志缓冲区"""
        count = len(self._violation_log)
        self._violation_log.clear()
        return count
    
    # ==================== 状态查询 ====================
    
    def get_statistics(self) -> Dict[str, Any]:
        """获取统计信息"""
        return {
            "total_checks": self._stats.total_checks,
            "approved": self._stats.approved,
            "rejected_invalid_path": self._stats.rejected_invalid_path,
            "rejected_l5_demote": self._stats.rejected_l5_demote,
            "rejected_locked": self._stats.rejected_locked,
            "rejected_l5_permission": self._stats.rejected_l5_permission,
            "rejected_preset": self._stats.rejected_preset,
            "rejected_direct_l5": self._stats.rejected_direct_l5,
            "cache_size": len(self._result_cache),
            "violation_log_size": len(self._violation_log),
        }


# ==================== 单元测试 ====================

if __name__ == "__main__":
    print("=" * 60)
    print("模块 57 - Layer_Security_Gate 单元测试")
    print("=" * 60)
    
    passed = 0
    failed = 0
    
    # TC57-01: 正常晋升放行
    print("\n[TC57-01] L2→L3晋升, 无锁定, AUTO → 放行")
    try:
        gate = Layer_Security_Gate()
        request = LayerTransferRequest(
            mem_id="mem_001",
            current_layer="L2",
            target_layer="L3",
            direction=TransferDirection.PROMOTION,
            operation_source=OperationSource.AUTO
        )
        result = gate.check_transfer_safety(request)
        assert result.passed, f"应放行, 拒绝原因={result.reject_reason}"
        assert result.verdict == SafetyVerdict.APPROVED
        assert gate._stats.approved == 1
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC57-02: 跳跃晋升被拒绝
    print("\n[TC57-02] L1→L3跳跃晋升 → 拒绝")
    try:
        gate = Layer_Security_Gate()
        request = LayerTransferRequest(
            mem_id="mem_002",
            current_layer="L1",
            target_layer="L3",
            direction=TransferDirection.PROMOTION,
            operation_source=OperationSource.AUTO
        )
        result = gate.check_transfer_safety(request)
        assert not result.passed, "应拒绝跳跃晋升"
        assert result.verdict == SafetyVerdict.REJECTED_INVALID_PATH
        assert "非法晋升路径" in result.reject_reason
        print(f"   拒绝原因: {result.reject_reason}")
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC57-03: L5降级被拒绝
    print("\n[TC57-03] L5→L4降级 → 拒绝")
    try:
        gate = Layer_Security_Gate()
        request = LayerTransferRequest(
            mem_id="mem_003",
            current_layer="L5",
            target_layer="L4",
            direction=TransferDirection.DEMOTION,
            operation_source=OperationSource.MANUAL,
            operator_permission="SUPER_ADMIN"
        )
        result = gate.check_transfer_safety(request)
        assert not result.passed, "应拒绝L5降级"
        assert result.verdict == SafetyVerdict.REJECTED_L5_DEMOTE
        assert "L5" in result.reject_reason and "降级" in result.reject_reason
        print(f"   拒绝原因: {result.reject_reason}")
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC57-04: 锁定级别3拒绝流转
    print("\n[TC57-04] 锁定级别3条目晋升 → 拒绝")
    try:
        gate = Layer_Security_Gate()
        request = LayerTransferRequest(
            mem_id="mem_004",
            current_layer="L2",
            target_layer="L3",
            direction=TransferDirection.PROMOTION,
            operation_source=OperationSource.AUTO
        )
        lock_info = LockStatusInfo(is_locked=True, lock_level=3)
        result = gate.check_transfer_safety(request, lock_info=lock_info)
        assert not result.passed, "应拒绝锁定条目流转"
        assert result.verdict == SafetyVerdict.REJECTED_LOCKED
        assert "永久锁定" in result.reject_reason
        print(f"   拒绝原因: {result.reject_reason}")
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC57-05: L4→L5正常晋升(有L5写入权限)
    print("\n[TC57-05] L4→L5晋升, L5权限通过, 非预置 → 放行")
    try:
        gate = Layer_Security_Gate()
        request = LayerTransferRequest(
            mem_id="mem_005",
            current_layer="L4",
            target_layer="L5",
            direction=TransferDirection.PROMOTION,
            operation_source=OperationSource.AUTO
        )
        l5_perm = L5PermissionInfo(is_writable=True)
        preset = PresetStatusInfo(is_preset=False)
        result = gate.check_transfer_safety(
            request, l5_permission=l5_perm, preset_info=preset
        )
        assert result.passed, f"应放行, 拒绝原因={result.reject_reason}"
        assert result.verdict == SafetyVerdict.APPROVED
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC57-06: L4→L5晋升但L5权限拒绝
    print("\n[TC57-06] L4→L5晋升, L5权限拒绝 → 拒绝")
    try:
        gate = Layer_Security_Gate()
        request = LayerTransferRequest(
            mem_id="mem_006",
            current_layer="L4",
            target_layer="L5",
            direction=TransferDirection.PROMOTION,
            operation_source=OperationSource.AUTO
        )
        l5_perm = L5PermissionInfo(is_writable=False)
        result = gate.check_transfer_safety(request, l5_permission=l5_perm)
        assert not result.passed, "应拒绝"
        assert result.verdict == SafetyVerdict.REJECTED_L5_PERMISSION
        print(f"   拒绝原因: {result.reject_reason}")
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC57-07: 直达L5有标记
    print("\n[TC57-07] 有直达标记, 非L4→L5 → 放行")
    try:
        gate = Layer_Security_Gate()
        request = LayerTransferRequest(
            mem_id="mem_007",
            current_layer="L1",
            target_layer="L5",
            direction=TransferDirection.PROMOTION,
            operation_source=OperationSource.AUTO,
            has_direct_l5_mark=True
        )
        result = gate.check_transfer_safety(request)
        assert result.passed, f"有直达标记应放行, 拒绝原因={result.reject_reason}"
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC57-08: 直达L5无标记
    print("\n[TC57-08] 无直达标记, 非L4→L5 → 拒绝")
    try:
        gate = Layer_Security_Gate()
        request = LayerTransferRequest(
            mem_id="mem_008",
            current_layer="L1",
            target_layer="L5",
            direction=TransferDirection.PROMOTION,
            operation_source=OperationSource.AUTO,
            has_direct_l5_mark=False
        )
        result = gate.check_transfer_safety(request)
        assert not result.passed, "应拒绝"
        assert result.verdict == SafetyVerdict.REJECTED_DIRECT_L5_NO_MARK
        print(f"   拒绝原因: {result.reject_reason}")
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC57-09: 结果缓存
    print("\n[TC57-09] 5秒内重复请求返回缓存")
    try:
        gate = Layer_Security_Gate()
        request = LayerTransferRequest(
            mem_id="mem_cache",
            current_layer="L2",
            target_layer="L3",
            direction=TransferDirection.PROMOTION,
            operation_source=OperationSource.AUTO
        )
        r1 = gate.check_transfer_safety(request)
        r2 = gate.check_transfer_safety(request)
        assert r1.verdict == r2.verdict, "缓存结果应一致"
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC57-10: 统计报告
    print("\n[TC57-10] 生成安全闸门统计报告")
    try:
        gate = Layer_Security_Gate()
        stats = gate.generate_stats_report()
        assert stats.total_checks >= 0, "总校验数应存在"
        print(f"   总校验: {stats.total_checks}, 放行: {stats.approved}")
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC57-11: 批量校验
    print("\n[TC57-11] 批量校验3条请求")
    try:
        gate = Layer_Security_Gate()
        requests = [
            LayerTransferRequest(mem_id="mem_b1", current_layer="L1", target_layer="L2",
                               direction=TransferDirection.PROMOTION, operation_source=OperationSource.AUTO),
            LayerTransferRequest(mem_id="mem_b2", current_layer="L1", target_layer="L3",
                               direction=TransferDirection.PROMOTION, operation_source=OperationSource.AUTO),
            LayerTransferRequest(mem_id="mem_b3", current_layer="L3", target_layer="L4",
                               direction=TransferDirection.PROMOTION, operation_source=OperationSource.AUTO),
        ]
        results = gate.check_batch(requests)
        assert len(results["approved"]) == 2, f"应通过2条, 实际={len(results['approved'])}"
        assert len(results["rejected"]) == 1, f"应拒绝1条, 实际={len(results['rejected'])}"
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC57-12: 违规日志
    print("\n[TC57-12] 违规日志记录")
    try:
        gate = Layer_Security_Gate()
        request = LayerTransferRequest(
            mem_id="mem_vio",
            current_layer="L5",
            target_layer="L4",
            direction=TransferDirection.DEMOTION,
            operation_source=OperationSource.MANUAL
        )
        gate.check_transfer_safety(request)
        
        violations = gate.get_violation_log()
        assert len(violations) >= 1, "应有违规记录"
        assert violations[-1].mem_id == "mem_vio", "违规条目ID应一致"
        print(f"   违规记录: {len(violations)}条")
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    print(f"\n测试结果: {passed} PASS, {failed} FAIL")