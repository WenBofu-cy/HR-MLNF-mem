#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
模块编号: 42
模块名称: Storage_Compress&ColdArchive（压缩+冷归档一体化）
所属分区: 七、全局容量 & 资源约束单元
核心职责: 对低优先级、低访问频率的记忆数据执行压缩存储与冷归档，提供归档数据的检索回读能力，在保证数据可恢复的前提下最大化节省存储空间

依赖模块: 30（归档数据输入），33（漏斗归档数据），39（事件归档数据），40（容量统计上报）
被依赖模块: 30（归档确认），44（归档数据检索），40（冷归档容量统计），03/06/09/12（淘汰数据接收）
"""

from typing import Dict, List, Optional, Any, Tuple
from dataclasses import dataclass, field
from enum import Enum
import time
import zlib
import uuid


# ==================== 枚举定义 ====================

class CompressionLevel(Enum):
    """压缩级别"""
    FAST = 1            # 快速压缩（L1淘汰条目）
    STANDARD = 3        # 标准压缩（L2淘汰条目、事件归档）
    HIGH = 6            # 高压缩（L4降级条目、漏斗归档）


class CompressionAlgorithm(Enum):
    """压缩算法"""
    ZLIB = "zlib"       # 默认使用zlib


class ArchiveStatus(Enum):
    """归档状态"""
    ACTIVE = "active"           # 活跃（可回读）
    EXPIRED = "expired"         # 已过期待清理
    CORRUPTED = "corrupted"     # 数据损坏


# ==================== 数据结构 ====================

@dataclass
class ArchiveRequest:
    """归档请求"""
    source_type: str                # 来源类型: MEMORY_ITEM / FUNNEL / EVENT
    items: List[Dict[str, Any]]     # 待归档条目/事件列表
    compression_level: CompressionLevel = CompressionLevel.STANDARD
    retention_days: int = 7         # 保留期限（天）
    tags: List[str] = field(default_factory=list)


@dataclass
class ArchiveEntry:
    """归档条目元数据"""
    archive_id: str                 # 归档包唯一标识
    source_type: str                # 来源类型
    original_size: int              # 原始数据大小（字节）
    compressed_size: int            # 压缩后大小（字节）
    compression_ratio: float        # 压缩率
    item_count: int                 # 包含的条目/事件数量
    source_ids: List[str]           # 原始MemID或EventID列表
    create_time: float              # 归档时间
    expire_time: float              # 过期时间
    tags: List[str]                 # 语义标签
    storage_path: str               # 物理存储路径（模拟为内存）
    compressed_data: bytes          # 压缩后的数据
    status: ArchiveStatus = ArchiveStatus.ACTIVE


@dataclass
class ArchiveResult:
    """归档结果"""
    success: bool
    archive_id: Optional[str] = None
    original_size: int = 0
    compressed_size: int = 0
    compression_ratio: float = 0.0
    error_message: str = ""


@dataclass
class RetrieveRequest:
    """归档回读请求"""
    mem_id_or_event_id: str
    source_type: Optional[str] = None


@dataclass
class RetrieveResult:
    """归档回读结果"""
    found: bool
    data: Optional[Dict[str, Any]] = None
    decompress_time_ms: float = 0.0
    message: str = ""


@dataclass
class ColdArchiveStats:
    """冷归档容量统计"""
    total_archives: int
    total_original_size: int
    total_compressed_size: int
    average_compression_ratio: float
    active_archives: int
    expired_archives: int


# ==================== 主类定义 ====================

class Storage_CompressColdArchive:
    """
    压缩与冷归档一体化单元
    
    负责:
    1. 接收来自30/33/39/03/06/09/12号模块的归档请求
    2. 执行数据压缩（使用zlib）
    3. 维护归档索引表
    4. 提供归档数据回读
    5. 周期性清理过期归档
    6. 统计冷归档容量上报40号
    """
    
    # 保留期限默认值（天）
    DEFAULT_RETENTION = {
        "L1": 1,            # 临时数据1天
        "L2": 7,            # 近期数据7天
        "L3": 30,           # 中期经验30天
        "L4": 90,           # 长期技能90天
        "FUNNEL": 180,      # 漏斗归档180天
        "EVENT": 90,        # 事件归档90天
    }
    
    # 归档存储上限（总配额的20%由外部管控，此处设置内部警告阈值）
    MAX_ARCHIVE_COUNT = 10000
    
    def __init__(self):
        self.module_id = "42"
        self.module_name = "Storage_CompressColdArchive"
        
        # 归档索引: archive_id -> ArchiveEntry
        self._archives: Dict[str, ArchiveEntry] = {}
        
        # 快速查找索引: source_id -> archive_id
        self._source_index: Dict[str, str] = {}
        
        # 统计
        self._total_archived = 0
        self._total_retrieved = 0
        self._total_cleaned = 0
        
        print(f"[{self.module_id}] 压缩冷归档单元初始化完成")
    
    # ==================== 归档操作 ====================
    
    def archive(self, request: ArchiveRequest) -> ArchiveResult:
        """
        执行数据压缩归档
        
        流程:
        1. 序列化并压缩数据
        2. 生成归档包
        3. 更新索引
        4. 返回归档确认
        
        Args:
            request: 归档请求
            
        Returns:
            归档结果
        """
        if not request.items:
            return ArchiveResult(
                success=False,
                error_message="归档数据为空"
            )
        
        # 序列化原始数据
        raw_bytes = self._serialize_items(request.items)
        original_size = len(raw_bytes)
        
        # 压缩
        try:
            compressed_bytes = zlib.compress(raw_bytes, level=request.compression_level.value)
        except Exception as e:
            return ArchiveResult(
                success=False,
                original_size=original_size,
                error_message=f"压缩失败: {str(e)}"
            )
        
        compressed_size = len(compressed_bytes)
        compression_ratio = compressed_size / original_size if original_size > 0 else 1.0
        
        # 生成归档包
        archive_id = str(uuid.uuid4())
        create_time = time.time()
        expire_time = create_time + request.retention_days * 86400
        
        entry = ArchiveEntry(
            archive_id=archive_id,
            source_type=request.source_type,
            original_size=original_size,
            compressed_size=compressed_size,
            compression_ratio=compression_ratio,
            item_count=len(request.items),
            source_ids=[item.get("mem_id", item.get("event_id", "")) for item in request.items],
            create_time=create_time,
            expire_time=expire_time,
            tags=request.tags,
            storage_path=f"cold_storage/{archive_id}.zlib",
            compressed_data=compressed_bytes,
            status=ArchiveStatus.ACTIVE
        )
        
        # 更新索引
        self._archives[archive_id] = entry
        for source_id in entry.source_ids:
            if source_id:
                self._source_index[source_id] = archive_id
        
        self._total_archived += 1
        
        print(f"[{self.module_id}] 归档成功: {archive_id} | "
              f"{self._format_bytes(original_size)} → {self._format_bytes(compressed_size)} "
              f"({compression_ratio:.0%}) | 条目{len(request.items)}")
        
        return ArchiveResult(
            success=True,
            archive_id=archive_id,
            original_size=original_size,
            compressed_size=compressed_size,
            compression_ratio=compression_ratio
        )
    
    def _serialize_items(self, items: List[Dict[str, Any]]) -> bytes:
        """序列化条目列表为字节流（简化实现）"""
        # 使用字符串拼接模拟序列化，生产环境可用pickle或json
        serialized = "\n".join([str(item) for item in items])
        return serialized.encode('utf-8')
    
    # ==================== 回读操作 ====================
    
    def retrieve(self, request: RetrieveRequest) -> RetrieveResult:
        """
        回读归档数据
        
        Args:
            request: 回读请求
            
        Returns:
            回读结果
        """
        # 先通过源ID索引查找归档包
        archive_id = self._source_index.get(request.mem_id_or_event_id)
        
        if archive_id is None:
            # 未找到对应的归档记录
            return RetrieveResult(
                found=False,
                message=f"未找到 {request.mem_id_or_event_id} 的归档数据"
            )
        
        entry = self._archives.get(archive_id)
        if entry is None:
            return RetrieveResult(found=False, message="归档包数据缺失")
        
        if entry.status == ArchiveStatus.CORRUPTED:
            return RetrieveResult(found=False, message="归档数据已损坏")
        
        # 解压
        start_time = time.time()
        try:
            raw_bytes = zlib.decompress(entry.compressed_data)
        except Exception as e:
            entry.status = ArchiveStatus.CORRUPTED
            return RetrieveResult(
                found=False,
                message=f"解压失败: {str(e)}"
            )
        decompress_time = (time.time() - start_time) * 1000
        
        # 反序列化（简化：返回原始字节表示）
        raw_text = raw_bytes.decode('utf-8')
        
        self._total_retrieved += 1
        
        return RetrieveResult(
            found=True,
            data={"raw_content": raw_text, "archive_id": archive_id},
            decompress_time_ms=decompress_time,
            message="回读成功"
        )
    
    # ==================== 过期清理 ====================
    
    def clean_expired(self, current_time: Optional[float] = None) -> Tuple[int, int]:
        """
        清理过期归档数据
        
        Args:
            current_time: 当前时间，为None时使用系统时间
            
        Returns:
            (清理的归档包数, 释放空间字节数)
        """
        if current_time is None:
            current_time = time.time()
        
        expired_ids = []
        for archive_id, entry in self._archives.items():
            if entry.expire_time <= current_time and entry.status == ArchiveStatus.ACTIVE:
                expired_ids.append(archive_id)
        
        freed_space = 0
        for archive_id in expired_ids:
            entry = self._archives[archive_id]
            freed_space += entry.compressed_size
            
            # 清理源ID索引
            for source_id in entry.source_ids:
                if source_id in self._source_index:
                    del self._source_index[source_id]
            
            # 删除归档数据
            del self._archives[archive_id]
        
        self._total_cleaned += len(expired_ids)
        
        if expired_ids:
            print(f"[{self.module_id}] 清理过期归档: {len(expired_ids)}个包, "
                  f"释放{self._format_bytes(freed_space)}")
        
        return len(expired_ids), freed_space
    
    # ==================== 统计上报 ====================
    
    def get_cold_archive_stats(self) -> ColdArchiveStats:
        """获取冷归档容量统计（上报40号）"""
        total_original = sum(e.original_size for e in self._archives.values())
        total_compressed = sum(e.compressed_size for e in self._archives.values())
        active = sum(1 for e in self._archives.values() if e.status == ArchiveStatus.ACTIVE)
        expired = sum(1 for e in self._archives.values() if e.status == ArchiveStatus.EXPIRED)
        
        avg_ratio = total_compressed / total_original if total_original > 0 else 0.0
        
        return ColdArchiveStats(
            total_archives=len(self._archives),
            total_original_size=total_original,
            total_compressed_size=total_compressed,
            average_compression_ratio=avg_ratio,
            active_archives=active,
            expired_archives=expired
        )
    
    # ==================== 辅助方法 ====================
    
    def get_archive_storage_size(self) -> int:
        """获取归档存储总占用（字节）"""
        return sum(e.compressed_size for e in self._archives.values())
    
    @staticmethod
    def _format_bytes(bytes_val: int) -> str:
        if bytes_val >= 1024 * 1024:
            return f"{bytes_val / (1024 * 1024):.2f} MB"
        elif bytes_val >= 1024:
            return f"{bytes_val / 1024:.2f} KB"
        else:
            return f"{bytes_val} B"
    
    def get_statistics(self) -> Dict[str, Any]:
        """获取统计信息"""
        stats = self.get_cold_archive_stats()
        return {
            "total_archives": stats.total_archives,
            "total_original_size": stats.total_original_size,
            "total_compressed_size": stats.total_compressed_size,
            "average_compression_ratio": stats.average_compression_ratio,
            "active_archives": stats.active_archives,
            "expired_archives": stats.expired_archives,
            "total_archived_count": self._total_archived,
            "total_retrieved": self._total_retrieved,
            "total_cleaned": self._total_cleaned,
        }


# ==================== 单元测试 ====================

if __name__ == "__main__":
    print("=" * 60)
    print("模块 42 - Storage_Compress&ColdArchive 单元测试")
    print("=" * 60)
    
    passed = 0
    failed = 0
    
    # TC42-01: 标准压缩归档
    print("\n[TC42-01] 条目标压缩归档")
    try:
        store = Storage_CompressColdArchive()
        items = [
            {"mem_id": "mem_001", "event_type": "常规任务", "semantic_desc": "测试数据" * 20}
        ]
        request = ArchiveRequest(
            source_type="MEMORY_ITEM",
            items=items,
            compression_level=CompressionLevel.STANDARD,
            retention_days=7
        )
        result = store.archive(request)
        assert result.success, f"归档应成功, 错误={result.error_message}"
        assert result.compression_ratio <= 1.0, "压缩率应 ≤ 1.0"
        assert store._total_archived == 1
        print(f"   原始: {store._format_bytes(result.original_size)} → "
              f"压缩后: {store._format_bytes(result.compressed_size)} "
              f"({result.compression_ratio:.0%})")
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC42-02: 归档回读
    print("\n[TC42-02] 回读归档条目")
    try:
        store = Storage_CompressColdArchive()
        items = [{"mem_id": "mem_002", "event_type": "重要交互", "semantic_desc": "用户偏好温度25度"}]
        store.archive(ArchiveRequest(source_type="MEMORY_ITEM", items=items, retention_days=7))
        
        result = store.retrieve(RetrieveRequest(mem_id_or_event_id="mem_002"))
        assert result.found, "应找到归档数据"
        assert result.data is not None
        print(f"   回读成功, 解压耗时: {result.decompress_time_ms:.2f}ms")
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC42-03: 回读不存在的条目
    print("\n[TC42-03] 回读不存在的条目")
    try:
        store = Storage_CompressColdArchive()
        result = store.retrieve(RetrieveRequest(mem_id_or_event_id="nonexistent"))
        assert not result.found, "应未找到"
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC42-04: 过期清理
    print("\n[TC42-04] 清理过期归档")
    try:
        store = Storage_CompressColdArchive()
        items = [{"mem_id": "mem_003", "event_type": "常规任务"}]
        store.archive(ArchiveRequest(source_type="MEMORY_ITEM", items=items, retention_days=0))
        
        # 强制过期清理
        future_time = time.time() + 86400  # 1天后
        cleaned, freed = store.clean_expired(current_time=future_time)
        assert cleaned == 1, f"应清理1个归档包, 实际={cleaned}"
        assert store._total_cleaned == 1
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC42-05: 冷归档统计
    print("\n[TC42-05] 冷归档容量统计")
    try:
        store = Storage_CompressColdArchive()
        for i in range(3):
            items = [{"mem_id": f"mem_{i}"}]
            store.archive(ArchiveRequest(source_type="MEMORY_ITEM", items=items))
        
        stats = store.get_cold_archive_stats()
        assert stats.total_archives == 3, f"应有3个归档包, 实际={stats.total_archives}"
        print(f"   归档包: {stats.total_archives}, 总压缩大小: {store._format_bytes(stats.total_compressed_size)}")
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC42-06: 空数据归档被拒绝
    print("\n[TC42-06] 空数据归档应拒绝")
    try:
        store = Storage_CompressColdArchive()
        result = store.archive(ArchiveRequest(source_type="MEMORY_ITEM", items=[]))
        assert not result.success, "应拒绝"
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    print(f"\n测试结果: {passed} PASS, {failed} FAIL")