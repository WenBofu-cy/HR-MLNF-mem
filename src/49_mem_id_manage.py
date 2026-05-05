#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
模块编号: 49
模块名称: Mem_ID_Manage（全局记忆唯一ID索引）
所属分区: 九、记忆安全、权限、运维单元
核心职责: 生成并管理全局唯一的记忆条目标识符，维护ID索引与反向查询能力，确保MemID在MLNF-Mem体系内的唯一性、可追溯性与不可篡改性

依赖模块: 01（ID生成策略配置），55（ID变更日志）
被依赖模块: 24（新条目ID申请），31（新漏斗ID申请），42（归档条目ID保留），44（ID反查），46（关联索引ID引用），所有记忆存储模块（ID校验）
"""

from typing import Dict, List, Optional, Any, Set, Tuple
from dataclasses import dataclass, field
from enum import Enum
import time
import uuid


# ==================== 枚举定义 ====================

class IDType(Enum):
    """ID类型"""
    MEMORY = "memory"           # 记忆条目ID
    FUNNEL = "funnel"           # 漏斗ID
    EVENT = "event"             # 事件ID
    ARCHIVE = "archive"         # 归档包ID
    RELATION = "relation"       # 关联关系ID


class IDStatus(Enum):
    """ID状态"""
    ACTIVE = "active"           # 活跃使用中
    RECYCLED = "recycled"       # 已回收（保留追溯期）
    RELEASED = "released"       # 已释放（可重用，但实现为永不重用）


# ==================== 数据结构 ====================

@dataclass
class IDRecord:
    """ID索引记录"""
    id_str: str                             # 完整ID字符串
    id_type: IDType                         # ID类型
    status: IDStatus = IDStatus.ACTIVE      # 当前状态
    create_time: float = field(default_factory=time.time)
    last_used_time: float = field(default_factory=time.time)
    owner_module: str = ""                  # 申请方模块编号
    current_layer: str = ""                 # 关联条目的当前层级（仅MEMORY类型）
    memo: str = ""                          # 备注信息


@dataclass
class IDGenerationRequest:
    """ID生成请求"""
    id_type: IDType
    source_module: str                      # 请求来源模块
    count: int = 1                          # 申请数量
    timestamp: float = field(default_factory=time.time)


@dataclass
class IDGenerationResult:
    """ID生成结果"""
    success: bool
    generated_ids: List[str] = field(default_factory=list)
    error_message: str = ""


@dataclass
class ReverseLookupRequest:
    """ID反查请求"""
    id_str: str
    purpose: str = ""                       # 查询目的
    timestamp: float = field(default_factory=time.time)


@dataclass
class ReverseLookupResult:
    """ID反查结果"""
    found: bool
    id_str: str
    id_type: Optional[IDType] = None
    status: Optional[IDStatus] = None
    create_time: Optional[float] = None
    current_layer: str = ""
    message: str = ""


@dataclass
class IDValidationResult:
    """ID有效性校验结果"""
    is_valid: bool
    id_str: str
    id_type: Optional[IDType] = None
    invalid_reason: str = ""


@dataclass
class IDIndexStats:
    """ID索引统计报告"""
    total_allocated: int
    active_count: int
    recycled_count: int
    released_count: int
    by_type: Dict[str, int] = field(default_factory=dict)


# ==================== 主类定义 ====================

class Mem_ID_Manage:
    """
    全局记忆唯一ID索引管理单元
    
    负责:
    1. 生成全局唯一MemID、FunnelID、EventID等
    2. 维护ID索引表，记录所有已分配ID
    3. 支持ID反查与有效性校验
    4. ID回收管理（RECYCLED状态保留90天后释放）
    5. 碰撞检测与备用ID生成
    """
    
    # RECYCLED状态ID的保留期限（秒）
    RECYCLED_RETENTION_SECONDS = 90 * 86400  # 90天
    
    # ID类型前缀
    TYPE_PREFIX = {
        IDType.MEMORY: "",
        IDType.FUNNEL: "F-",
        IDType.EVENT: "E-",
        IDType.ARCHIVE: "A-",
        IDType.RELATION: "REL-",
    }
    
    # 批量生成时的最大数量
    MAX_BATCH_SIZE = 1000
    
    def __init__(self):
        self.module_id = "49"
        self.module_name = "Mem_ID_Manage"
        
        # 全局ID索引: id_str -> IDRecord
        self._index: Dict[str, IDRecord] = {}
        
        # 备用ID生成器计数器（UUID碰撞时启用）
        self._fallback_counter: int = 0
        
        # 统计
        self._total_generated = 0
        self._total_recycled = 0
        self._total_released = 0
        
        print(f"[{self.module_id}] 全局记忆唯一ID索引初始化完成")
    
    # ==================== ID生成 ====================
    
    def generate_id(self, request: IDGenerationRequest) -> IDGenerationResult:
        """
        生成唯一ID
        
        使用UUID v4算法，添加类型前缀，并执行碰撞检测
        
        Args:
            request: ID生成请求
            
        Returns:
            生成结果
        """
        if request.count < 1:
            return IDGenerationResult(
                success=False,
                error_message="申请数量必须 ≥ 1"
            )
        
        if request.count > self.MAX_BATCH_SIZE:
            return IDGenerationResult(
                success=False,
                error_message=f"批量申请数量超过上限 ({request.count} > {self.MAX_BATCH_SIZE})"
            )
        
        generated = []
        prefix = self.TYPE_PREFIX.get(request.id_type, "")
        
        for _ in range(request.count):
            id_str = self._generate_single(prefix, request.id_type)
            if id_str is None:
                # 连续碰撞切换备用算法
                id_str = self._generate_fallback(prefix, request.id_type)
            
            # 注册到索引表
            record = IDRecord(
                id_str=id_str,
                id_type=request.id_type,
                status=IDStatus.ACTIVE,
                create_time=time.time(),
                last_used_time=time.time(),
                owner_module=request.source_module
            )
            self._index[id_str] = record
            self._total_generated += 1
            generated.append(id_str)
        
        return IDGenerationResult(
            success=True,
            generated_ids=generated
        )
    
    def _generate_single(self, prefix: str, id_type: IDType) -> Optional[str]:
        """
        生成单个ID（UUID v4 + 碰撞检测）
        
        Args:
            prefix: 类型前缀
            id_type: ID类型
            
        Returns:
            生成的ID，碰撞时返回None
        """
        for _ in range(3):  # 最多重试3次
            raw_uuid = str(uuid.uuid4())
            id_str = f"{prefix}{raw_uuid}"
            
            # 碰撞检测
            if id_str not in self._index:
                return id_str
        
        # 连续碰撞3次
        print(f"[{self.module_id}] UUID连续碰撞3次, 切换备用算法")
        return None
    
    def _generate_fallback(self, prefix: str, id_type: IDType) -> str:
        """
        备用ID生成算法（时间戳 + 计数器）
        
        Args:
            prefix: 类型前缀
            id_type: ID类型
            
        Returns:
            生成的ID
        """
        self._fallback_counter += 1
        timestamp_ms = int(time.time() * 1000)
        id_str = f"{prefix}{timestamp_ms:x}-{self._fallback_counter:08x}-fb"
        
        # 确保唯一性
        while id_str in self._index:
            self._fallback_counter += 1
            id_str = f"{prefix}{timestamp_ms:x}-{self._fallback_counter:08x}-fb"
        
        print(f"[{self.module_id}] 使用备用算法生成ID: {id_str}")
        return id_str
    
    # ==================== ID反查 ====================
    
    def reverse_lookup(self, request: ReverseLookupRequest) -> ReverseLookupResult:
        """
        ID反查：根据ID字符串获取其索引信息
        
        Args:
            request: 反查请求
            
        Returns:
            反查结果
        """
        record = self._index.get(request.id_str)
        
        if record is None:
            return ReverseLookupResult(
                found=False,
                id_str=request.id_str,
                message="ID不存在"
            )
        
        return ReverseLookupResult(
            found=True,
            id_str=record.id_str,
            id_type=record.id_type,
            status=record.status,
            create_time=record.create_time,
            current_layer=record.current_layer,
            message="反查成功"
        )
    
    # ==================== ID有效性校验 ====================
    
    def validate_id(self, id_str: str) -> IDValidationResult:
        """
        校验ID是否有效
        
        检查:
        1. 格式是否符合UUID标准
        2. ID是否在全局索引表中
        3. ID状态是否为ACTIVE
        
        Args:
            id_str: 待校验的ID字符串
            
        Returns:
            校验结果
        """
        # 去除前缀进行格式检查
        stripped = id_str
        for prefix in self.TYPE_PREFIX.values():
            if prefix and id_str.startswith(prefix):
                stripped = id_str[len(prefix):]
                break
        
        # 简单格式检查（UUID格式：含连字符和十六进制字符）
        # 不进行严格正则匹配，检查基本结构
        if len(stripped) < 8:
            return IDValidationResult(
                is_valid=False,
                id_str=id_str,
                invalid_reason="ID格式错误"
            )
        
        # 索引检查
        record = self._index.get(id_str)
        if record is None:
            return IDValidationResult(
                is_valid=False,
                id_str=id_str,
                invalid_reason="ID不存在"
            )
        
        if record.status == IDStatus.RECYCLED:
            return IDValidationResult(
                is_valid=False,
                id_str=id_str,
                id_type=record.id_type,
                invalid_reason=f"ID已回收 (回收时间: {record.last_used_time})"
            )
        
        if record.status == IDStatus.RELEASED:
            return IDValidationResult(
                is_valid=False,
                id_str=id_str,
                id_type=record.id_type,
                invalid_reason="ID已释放"
            )
        
        return IDValidationResult(
            is_valid=True,
            id_str=id_str,
            id_type=record.id_type
        )
    
    # ==================== ID回收管理 ====================
    
    def mark_recycled(self, id_str: str) -> bool:
        """
        标记ID为已回收
        
        RECYCLED状态的ID保留90天后彻底释放
        
        Args:
            id_str: 待回收的ID
            
        Returns:
            是否成功
        """
        record = self._index.get(id_str)
        if record is None:
            return False
        
        record.status = IDStatus.RECYCLED
        record.last_used_time = time.time()
        self._total_recycled += 1
        
        print(f"[{self.module_id}] ID回收: {id_str}")
        return True
    
    def clean_released_ids(self) -> int:
        """
        清理超过保留期的RECYCLED状态ID
        
        Returns:
            释放的ID数量
        """
        now = time.time()
        to_release = []
        
        for id_str, record in self._index.items():
            if record.status == IDStatus.RECYCLED:
                if now - record.last_used_time >= self.RECYCLED_RETENTION_SECONDS:
                    to_release.append(id_str)
        
        for id_str in to_release:
            record = self._index[id_str]
            record.status = IDStatus.RELEASED
            record.last_used_time = now
            self._total_released += 1
        
        if to_release:
            print(f"[{self.module_id}] ID释放: {len(to_release)}个")
        
        return len(to_release)
    
    # ==================== 索引维护 ====================
    
    def update_layer(self, id_str: str, layer: str) -> bool:
        """
        更新ID关联的条目层级（条目晋升时调用）
        
        Args:
            id_str: 条目ID
            layer: 新层级
            
        Returns:
            是否更新成功
        """
        record = self._index.get(id_str)
        if record is None or record.id_type != IDType.MEMORY:
            return False
        
        record.current_layer = layer
        record.last_used_time = time.time()
        return True
    
    # ==================== 统计与报告 ====================
    
    def generate_stats(self) -> IDIndexStats:
        """生成ID索引统计报告"""
        active = sum(1 for r in self._index.values() if r.status == IDStatus.ACTIVE)
        recycled = sum(1 for r in self._index.values() if r.status == IDStatus.RECYCLED)
        released = sum(1 for r in self._index.values() if r.status == IDStatus.RELEASED)
        
        by_type = {}
        for record in self._index.values():
            type_name = record.id_type.value
            by_type[type_name] = by_type.get(type_name, 0) + 1
        
        return IDIndexStats(
            total_allocated=len(self._index),
            active_count=active,
            recycled_count=recycled,
            released_count=released,
            by_type=by_type
        )
    
    # ==================== 状态查询 ====================
    
    def id_exists(self, id_str: str) -> bool:
        """检查ID是否存在于索引中"""
        return id_str in self._index
    
    def is_active(self, id_str: str) -> bool:
        """检查ID是否为ACTIVE状态"""
        record = self._index.get(id_str)
        return record is not None and record.status == IDStatus.ACTIVE
    
    def get_index_size(self) -> int:
        """获取当前索引条目数"""
        return len(self._index)
    
    def get_statistics(self) -> Dict[str, Any]:
        """获取统计信息"""
        stats = self.generate_stats()
        return {
            "total_allocated": stats.total_allocated,
            "active_count": stats.active_count,
            "recycled_count": stats.recycled_count,
            "released_count": stats.released_count,
            "by_type": stats.by_type,
            "fallback_count": self._fallback_counter,
        }


# ==================== 单元测试 ====================

if __name__ == "__main__":
    print("=" * 60)
    print("模块 49 - Mem_ID_Manage 单元测试")
    print("=" * 60)
    
    passed = 0
    failed = 0
    
    # TC49-01: 单MemID生成
    print("\n[TC49-01] 生成单个MemID")
    try:
        mgr = Mem_ID_Manage()
        request = IDGenerationRequest(
            id_type=IDType.MEMORY,
            source_module="24",
            count=1
        )
        result = mgr.generate_id(request)
        assert result.success, f"应成功, 错误={result.error_message}"
        assert len(result.generated_ids) == 1, "应生成1个ID"
        assert mgr.get_index_size() == 1, "索引应有1条记录"
        generated = result.generated_ids[0]
        assert not generated.startswith("F-"), "MemID不应有F-前缀"
        print(f"   生成ID: {generated[:20]}...")
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC49-02: FunnelID生成（带前缀）
    print("\n[TC49-02] 生成FunnelID（带F-前缀）")
    try:
        mgr = Mem_ID_Manage()
        request = IDGenerationRequest(
            id_type=IDType.FUNNEL,
            source_module="31",
            count=1
        )
        result = mgr.generate_id(request)
        assert result.success, "应成功"
        generated = result.generated_ids[0]
        assert generated.startswith("F-"), f"FunnelID应以F-开头, 实际={generated[:10]}"
        print(f"   生成ID: {generated}")
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC49-03: 批量生成
    print("\n[TC49-03] 批量生成100个MemID")
    try:
        mgr = Mem_ID_Manage()
        request = IDGenerationRequest(
            id_type=IDType.MEMORY,
            source_module="48",
            count=100
        )
        result = mgr.generate_id(request)
        assert result.success, "应成功"
        assert len(result.generated_ids) == 100, f"应生成100个, 实际={len(result.generated_ids)}"
        assert mgr.get_index_size() == 100, "索引应有100条"
        # 检查唯一性
        assert len(set(result.generated_ids)) == 100, "所有ID应唯一"
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC49-04: 反查存在的ID
    print("\n[TC49-04] 反查已存在的ID")
    try:
        mgr = Mem_ID_Manage()
        result = mgr.generate_id(IDGenerationRequest(
            id_type=IDType.MEMORY, source_module="24", count=1
        ))
        gen_id = result.generated_ids[0]
        
        lookup = mgr.reverse_lookup(ReverseLookupRequest(id_str=gen_id))
        assert lookup.found, "应找到"
        assert lookup.id_type == IDType.MEMORY, "应为MEMORY类型"
        assert lookup.status == IDStatus.ACTIVE, "应为ACTIVE"
        print(f"   反查成功: 类型={lookup.id_type.value}, 状态={lookup.status.value}")
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC49-05: 反查不存在的ID
    print("\n[TC49-05] 反查不存在的ID")
    try:
        mgr = Mem_ID_Manage()
        lookup = mgr.reverse_lookup(ReverseLookupRequest(id_str="nonexistent-id"))
        assert not lookup.found, "应未找到"
        assert "不存在" in lookup.message
        print(f"   消息: {lookup.message}")
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC49-06: 有效性校验 - 有效ID
    print("\n[TC49-06] 校验有效ID")
    try:
        mgr = Mem_ID_Manage()
        result = mgr.generate_id(IDGenerationRequest(
            id_type=IDType.MEMORY, source_module="24", count=1
        ))
        gen_id = result.generated_ids[0]
        
        validation = mgr.validate_id(gen_id)
        assert validation.is_valid, "应有效"
        assert validation.id_type == IDType.MEMORY, "应为MEMORY类型"
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC49-07: 有效性校验 - 已回收ID
    print("\n[TC49-07] 校验已回收ID → 无效")
    try:
        mgr = Mem_ID_Manage()
        result = mgr.generate_id(IDGenerationRequest(
            id_type=IDType.MEMORY, source_module="24", count=1
        ))
        gen_id = result.generated_ids[0]
        
        # 标记回收
        mgr.mark_recycled(gen_id)
        
        validation = mgr.validate_id(gen_id)
        assert not validation.is_valid, "应无效"
        assert "已回收" in validation.invalid_reason, "应提示已回收"
        print(f"   原因: {validation.invalid_reason}")
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC49-08: ID回收与释放
    print("\n[TC49-08] ID回收后90天自动释放")
    try:
        mgr = Mem_ID_Manage()
        result = mgr.generate_id(IDGenerationRequest(
            id_type=IDType.MEMORY, source_module="24", count=1
        ))
        gen_id = result.generated_ids[0]
        
        mgr.mark_recycled(gen_id)
        assert mgr._total_recycled == 1, "回收计数应为1"
        
        # 模拟超过90天
        record = mgr._index[gen_id]
        record.last_used_time = time.time() - mgr.RECYCLED_RETENTION_SECONDS - 1
        
        released = mgr.clean_released_ids()
        assert released == 1, f"应释放1个, 实际={released}"
        assert mgr._index[gen_id].status == IDStatus.RELEASED, "应变为RELEASED"
        print(f"   释放: {released}个ID")
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC49-09: 统计报告
    print("\n[TC49-09] ID索引统计报告")
    try:
        mgr = Mem_ID_Manage()
        for i in range(10):
            mgr.generate_id(IDGenerationRequest(
                id_type=IDType.MEMORY if i % 2 == 0 else IDType.FUNNEL,
                source_module="24",
                count=1
            ))
        
        stats = mgr.generate_stats()
        assert stats.total_allocated == 10, f"应有10条, 实际={stats.total_allocated}"
        assert "memory" in stats.by_type, "应有memory类型"
        assert "funnel" in stats.by_type, "应有funnel类型"
        print(f"   总数: {stats.total_allocated}, 分布: {stats.by_type}")
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC49-10: 批量超过上限拒绝
    print("\n[TC49-10] 批量申请超过1000 → 拒绝")
    try:
        mgr = Mem_ID_Manage()
        request = IDGenerationRequest(
            id_type=IDType.MEMORY,
            source_module="24",
            count=2000
        )
        result = mgr.generate_id(request)
        assert not result.success, "应拒绝"
        assert "超过上限" in result.error_message, "应提示超过上限"
        print(f"   消息: {result.error_message}")
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    print(f"\n测试结果: {passed} PASS, {failed} FAIL")