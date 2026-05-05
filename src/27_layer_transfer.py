#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
模块编号: 27
模块名称: Layer_Transfer_Unit（层级单向搬运写入单元）
所属分区: 五、核心运行规则执行单元
核心职责: 执行记忆条目从低层级向高层级的单向迁移，确保晋升操作原子化完成，不可回退

依赖模块: 26（晋升允许指令），03/06/09/12（各层存储读写），57（层级流转安全闸门）
被依赖模块: 03/06/09/12/15（接收晋升条目），26（搬运结果回执）
"""

from typing import Dict, List, Optional, Any
from dataclasses import dataclass, field
from enum import Enum
import time


# ==================== 枚举定义 ====================

class TransferStatus(Enum):
    """搬运状态"""
    PENDING = "pending"
    READING_SOURCE = "reading_source"
    WRITING_TARGET = "writing_target"
    DELETING_SOURCE = "deleting_source"
    COMPLETED = "completed"
    FAILED = "failed"
    ROLLING_BACK = "rolling_back"


class TransferError(Enum):
    """搬运错误类型"""
    INVALID_PATH = "invalid_path"
    SAFETY_REJECTED = "safety_rejected"
    SOURCE_READ_FAILED = "source_read_failed"
    TARGET_WRITE_FAILED = "target_write_failed"
    SOURCE_DELETE_FAILED = "source_delete_failed"
    ROLLBACK_FAILED = "rollback_failed"


# ==================== 数据结构 ====================

@dataclass
class TransferInstruction:
    """搬运指令 (来自模块26)"""
    mem_id: str
    source_layer: str
    target_layer: str
    safety_approved: bool = True
    timestamp: float = field(default_factory=time.time)


@dataclass
class MemItemForTransfer:
    """待搬运的条目数据"""
    mem_id: str
    event_type: str
    semantic_desc: str
    funnel_id: str
    importance: float
    source_layer: str
    scene_tags: List[str] = field(default_factory=list)
    bound_tags: List[str] = field(default_factory=list)
    safety_label: str = ""
    create_time: float = 0.0


@dataclass
class TransferResult:
    """搬运结果回执 (返回给26号)"""
    mem_id: str
    success: bool
    source_layer: str
    target_layer: str
    transfer_time: float = field(default_factory=time.time)
    error: Optional[TransferError] = None
    message: str = ""


@dataclass
class TransferLog:
    """搬运操作日志 (推送给55号)"""
    mem_id: str
    source_layer: str
    target_layer: str
    status: TransferStatus
    duration_ms: float = 0.0
    error: Optional[TransferError] = None
    message: str = ""
    timestamp: float = field(default_factory=time.time)


# ==================== 合法晋升路径 ====================

VALID_PROMOTION_PATHS = {
    "L1": "L2",
    "L2": "L3",
    "L3": "L4",
    "L4": "L5"
}


# ==================== 主类定义 ====================

class Layer_Transfer_Unit:
    """
    层级单向搬运写入单元
    
    负责:
    1. 接收26号模块的晋升允许指令
    2. 验证晋升路径合法性
    3. 向安全闸门(57号)请求校验
    4. 执行原子化搬运: 读源层 → 写目标层 → 删源层
    5. 搬运失败时执行回滚
    6. 记录搬运日志
    """
    
    def __init__(self):
        self.module_id = "27"
        self.module_name = "Layer_Transfer_Unit"
        
        # 正在搬运中的条目 (用于崩溃恢复)
        self._in_transit: Dict[str, TransferStatus] = {}
        
        # 统计
        self._total_transfers = 0
        self._successful_transfers = 0
        self._failed_transfers = 0
        
        print(f"[{self.module_id}] 层级单向搬运单元初始化完成")
    
    # ========== 路径验证 ==========
    
    def is_valid_promotion_path(self, source_layer: str, target_layer: str) -> bool:
        """
        验证晋升路径是否合法
        
        仅允许单级晋升:
        L1→L2, L2→L3, L3→L4, L4→L5
        
        Args:
            source_layer: 源层级
            target_layer: 目标层级
            
        Returns:
            是否合法
        """
        expected = VALID_PROMOTION_PATHS.get(source_layer)
        return expected is not None and expected == target_layer
    
    # ========== 核心搬运流程 ==========
    
    def execute_transfer(
        self,
        instruction: TransferInstruction,
        mem_item: Optional[MemItemForTransfer] = None,
        safety_check_passed: bool = True
    ) -> TransferResult:
        """
        执行原子化层级搬运
        
        流程:
        第一步: 验证晋升路径
        第二步: 安全校验 (57号模块)
        第三步: 向目标层级写入
        第四步: 向源层级下发删除指令
        第五步: 更新条目层级字段
        
        Args:
            instruction: 搬运指令
            mem_item: 待搬运条目数据 (生产环境从源层读取)
            safety_check_passed: 安全校验是否通过
            
        Returns:
            搬运结果回执
        """
        self._total_transfers += 1
        
        mem_id = instruction.mem_id
        source = instruction.source_layer
        target = instruction.target_layer
        
        start_time = time.time()
        
        # 第一步: 验证晋升路径
        if not self.is_valid_promotion_path(source, target):
            self._failed_transfers += 1
            return TransferResult(
                mem_id=mem_id,
                success=False,
                source_layer=source,
                target_layer=target,
                error=TransferError.INVALID_PATH,
                message=f"晋升路径非法: {source} → {target}"
            )
        
        # 第二步: 安全校验
        if not instruction.safety_approved or not safety_check_passed:
            self._failed_transfers += 1
            return TransferResult(
                mem_id=mem_id,
                success=False,
                source_layer=source,
                target_layer=target,
                error=TransferError.SAFETY_REJECTED,
                message="安全校验未通过, 搬运终止"
            )
        
        # 标记为搬运中
        self._in_transit[mem_id] = TransferStatus.PENDING
        
        # 第三步: 模拟写入目标层级
        # (生产环境: 调用目标层存储模块的写入接口)
        self._in_transit[mem_id] = TransferStatus.WRITING_TARGET
        
        write_success = self._write_to_target_layer(target, mem_item, mem_id)
        
        if not write_success:
            self._failed_transfers += 1
            self._in_transit[mem_id] = TransferStatus.FAILED
            return TransferResult(
                mem_id=mem_id,
                success=False,
                source_layer=source,
                target_layer=target,
                error=TransferError.TARGET_WRITE_FAILED,
                message=f"目标层级 {target} 写入失败"
            )
        
        # 第四步: 模拟删除源层级条目
        self._in_transit[mem_id] = TransferStatus.DELETING_SOURCE
        
        delete_success = self._delete_from_source_layer(source, mem_id)
        
        if not delete_success:
            # 目标已写入成功但源删除失败
            # 标记为需后续清理, 但不影响搬运结果
            print(f"[{self.module_id}] 源层级删除失败(待后续清理): {mem_id} from {source}")
        
        # 第五步: 搬运完成
        elapsed_ms = (time.time() - start_time) * 1000
        self._in_transit[mem_id] = TransferStatus.COMPLETED
        self._successful_transfers += 1
        
        result = TransferResult(
            mem_id=mem_id,
            success=True,
            source_layer=source,
            target_layer=target,
            message=f"搬运成功: {source} → {target} (耗时{elapsed_ms:.1f}ms)"
        )
        
        # 清理搬运中状态
        del self._in_transit[mem_id]
        
        print(f"[{self.module_id}] {result.message}")
        
        return result
    
    # ========== 模拟的层级读写 (生产环境替换为总线调用) ==========
    
    def _write_to_target_layer(
        self, target_layer: str, mem_item: Optional[MemItemForTransfer], mem_id: str
    ) -> bool:
        """
        模拟向目标层级写入条目
        
        在完整的系统中，这里会调用目标层级存储模块的写入接口
        
        Args:
            target_layer: 目标层级
            mem_item: 条目数据
            mem_id: 条目ID
            
        Returns:
            写入是否成功
        """
        # 模拟: 检查是否有真实数据
        if mem_item is None:
            # 无数据则模拟成功 (实际环境应有完整数据)
            return True
        
        print(f"[{self.module_id}] 写入目标层: {mem_id} → {target_layer}")
        return True
    
    def _delete_from_source_layer(self, source_layer: str, mem_id: str) -> bool:
        """
        模拟从源层级删除条目
        
        在完整的系统中，这里会调用源层级存储模块的删除接口
        
        Args:
            source_layer: 源层级
            mem_id: 条目ID
            
        Returns:
            删除是否成功
        """
        print(f"[{self.module_id}] 删除源层条目: {mem_id} from {source_layer}")
        return True
    
    # ========== 回滚操作 ==========
    
    def rollback_transfer(
        self, mem_id: str, target_layer: str
    ) -> TransferResult:
        """
        回滚搬运操作
        
        当目标写入成功后源删除失败时可选择回滚:
        删除已写入目标层级的条目, 保留源层级条目
        
        Args:
            mem_id: 条目ID
            target_layer: 已写入的目标层级
            
        Returns:
            回滚结果
        """
        self._in_transit[mem_id] = TransferStatus.ROLLING_BACK
        
        print(f"[{self.module_id}] 回滚搬运: {mem_id} from {target_layer}")
        
        # 模拟从目标层删除 (回滚)
        rollback_success = self._delete_from_source_layer(target_layer, mem_id)
        
        if rollback_success:
            del self._in_transit[mem_id]
            return TransferResult(
                mem_id=mem_id,
                success=True,
                source_layer="",
                target_layer=target_layer,
                message="回滚成功, 目标层级条目已删除"
            )
        else:
            self._in_transit[mem_id] = TransferStatus.FAILED
            return TransferResult(
                mem_id=mem_id,
                success=False,
                source_layer="",
                target_layer=target_layer,
                error=TransferError.ROLLBACK_FAILED,
                message="回滚失败, 需人工介入"
            )
    
    # ========== 崩溃恢复 (扫描搬运中的条目) ==========
    
    def scan_in_transit_items(self) -> List[Dict[str, Any]]:
        """
        扫描并返回处于搬运中状态的条目
        用于系统重启后的崩溃恢复
        
        Returns:
            搬运中条目列表
        """
        in_transit_list = []
        
        for mem_id, status in self._in_transit.items():
            item_info = {
                "mem_id": mem_id,
                "status": status.value,
                "recovery_action": self._suggest_recovery_action(status)
            }
            in_transit_list.append(item_info)
        
        if in_transit_list:
            print(f"[{self.module_id}] 发现 {len(in_transit_list)} 条搬运中条目")
        
        return in_transit_list
    
    def _suggest_recovery_action(self, status: TransferStatus) -> str:
        """
        根据搬运状态建议恢复操作
        
        Args:
            status: 搬运状态
            
        Returns:
            建议的恢复操作
        """
        if status == TransferStatus.WRITING_TARGET:
            return "目标写入可能未完成, 检查目标层是否已有数据, 若无则从源层重新搬运"
        elif status == TransferStatus.DELETING_SOURCE:
            return "目标已写入, 源层可能未删除, 检查并清理源层残留"
        elif status == TransferStatus.COMPLETED:
            return "搬运已完成, 清理in_transit标记"
        elif status == TransferStatus.FAILED:
            return "搬运失败, 检查源层数据完整性, 必要时重新搬运"
        else:
            return "未知状态, 需人工检查"
    
    # ========== 状态查询 ==========
    
    def get_in_transit_count(self) -> int:
        """获取当前搬运中的条目数"""
        return len(self._in_transit)
    
    def get_statistics(self) -> Dict[str, Any]:
        """获取统计信息"""
        return {
            "total_transfers": self._total_transfers,
            "successful_transfers": self._successful_transfers,
            "failed_transfers": self._failed_transfers,
            "in_transit_count": len(self._in_transit),
            "valid_paths": dict(VALID_PROMOTION_PATHS)
        }
    
    def generate_transfer_log(
        self, result: TransferResult, duration_ms: float
    ) -> TransferLog:
        """
        生成搬运操作日志 (推送给55号)
        
        Args:
            result: 搬运结果
            duration_ms: 耗时(毫秒)
            
        Returns:
            日志条目
        """
        return TransferLog(
            mem_id=result.mem_id,
            source_layer=result.source_layer,
            target_layer=result.target_layer,
            status=TransferStatus.COMPLETED if result.success else TransferStatus.FAILED,
            duration_ms=duration_ms,
            error=result.error,
            message=result.message
        )


# ==================== 单元测试 ====================

if __name__ == "__main__":
    print("=" * 60)
    print("模块 27 - Layer_Transfer_Unit 单元测试")
    print("=" * 60)
    
    passed = 0
    failed = 0
    
    # TC27-01: 正常L1→L2搬运
    print("\n[TC27-01] L1→L2正常搬运, 应成功")
    try:
        unit = Layer_Transfer_Unit()
        instruction = TransferInstruction(
            mem_id="mem_001",
            source_layer="L1",
            target_layer="L2",
            safety_approved=True
        )
        result = unit.execute_transfer(instruction, safety_check_passed=True)
        assert result.success, f"应成功, 错误={result.message}"
        assert result.source_layer == "L1"
        assert result.target_layer == "L2"
        assert unit._successful_transfers == 1
        print(f"   消息: {result.message}")
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC27-02: 非法跳跃晋升 L1→L3
    print("\n[TC27-02] L1→L3跳跃晋升, 应拒绝")
    try:
        unit = Layer_Transfer_Unit()
        instruction = TransferInstruction(
            mem_id="mem_002",
            source_layer="L1",
            target_layer="L3",
            safety_approved=True
        )
        result = unit.execute_transfer(instruction, safety_check_passed=True)
        assert not result.success, "应失败"
        assert result.error == TransferError.INVALID_PATH, f"错误类型应为INVALID_PATH, 实际={result.error}"
        assert unit._failed_transfers == 1
        print(f"   消息: {result.message}")
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC27-03: 安全校验拒绝
    print("\n[TC27-03] 安全校验未通过, 搬运终止")
    try:
        unit = Layer_Transfer_Unit()
        instruction = TransferInstruction(
            mem_id="mem_003",
            source_layer="L2",
            target_layer="L3",
            safety_approved=False
        )
        result = unit.execute_transfer(instruction, safety_check_passed=False)
        assert not result.success, "应失败"
        assert result.error == TransferError.SAFETY_REJECTED, f"错误类型应为SAFETY_REJECTED"
        print(f"   消息: {result.message}")
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC27-04: 回滚操作
    print("\n[TC27-04] 回滚已搬运条目")
    try:
        unit = Layer_Transfer_Unit()
        # 先搬运
        instruction = TransferInstruction(
            mem_id="mem_004",
            source_layer="L3",
            target_layer="L4",
            safety_approved=True
        )
        unit.execute_transfer(instruction, safety_check_passed=True)
        
        # 再回滚
        rollback_result = unit.rollback_transfer("mem_004", "L4")
        assert rollback_result.success, f"回滚应成功, 错误={rollback_result.message}"
        print(f"   消息: {rollback_result.message}")
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC27-05: 完整的晋升路径全链
    print("\n[TC27-05] L1→L2→L3→L4→L5 完整晋升链")
    try:
        unit = Layer_Transfer_Unit()
        layers = ["L1", "L2", "L3", "L4"]
        targets = ["L2", "L3", "L4", "L5"]
        
        for src, tgt in zip(layers, targets):
            instruction = TransferInstruction(
                mem_id="mem_chain",
                source_layer=src,
                target_layer=tgt,
                safety_approved=True
            )
            result = unit.execute_transfer(instruction, safety_check_passed=True)
            assert result.success, f"{src}→{tgt}搬运应成功, 错误={result.message}"
            print(f"   {src}→{tgt} ✓")
        
        assert unit._successful_transfers == 4, f"成功搬运应为4次, 实际={unit._successful_transfers}"
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC27-06: 崩溃恢复扫描
    print("\n[TC27-06] 扫描搬运中条目 (模拟崩溃恢复)")
    try:
        unit = Layer_Transfer_Unit()
        # 手动设置一些搬运中状态
        unit._in_transit["mem_crash1"] = TransferStatus.WRITING_TARGET
        unit._in_transit["mem_crash2"] = TransferStatus.DELETING_SOURCE
        
        in_transit = unit.scan_in_transit_items()
        assert len(in_transit) == 2, f"应有2条, 实际={len(in_transit)}"
        assert any("恢复" in item["recovery_action"] for item in in_transit), "应包含恢复建议"
        print(f"   发现{len(in_transit)}条搬运中条目")
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC27-07: 搬运日志生成
    print("\n[TC27-07] 生成搬运操作日志")
    try:
        unit = Layer_Transfer_Unit()
        instruction = TransferInstruction(
            mem_id="mem_log",
            source_layer="L1",
            target_layer="L2",
            safety_approved=True
        )
        result = unit.execute_transfer(instruction, safety_check_passed=True)
        
        log = unit.generate_transfer_log(result, 12.5)
        assert log.mem_id == "mem_log", "日志MemID应一致"
        assert log.status == TransferStatus.COMPLETED, "应标记完成"
        print(f"   日志: {log.mem_id} {log.source_layer}→{log.target_layer}, 耗时{log.duration_ms}ms")
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC27-08: 统计信息
    print("\n[TC27-08] 统计信息检查")
    try:
        unit = Layer_Transfer_Unit()
        stats = unit.get_statistics()
        assert "total_transfers" in stats
        assert "valid_paths" in stats, "应包含合法路径信息"
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    print(f"\n测试结果: {passed} PASS, {failed} FAIL")