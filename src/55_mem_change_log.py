#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
模块编号: 55
模块名称: Mem_Change_Log_Unit（记忆变更日志追溯）
所属分区: 九、记忆安全、权限、运维单元
核心职责: 记录MLNF-Mem系统内所有记忆变更操作的完整审计日志，提供按时间、模块、操作类型、MemID等多维度的日志查询与追溯能力，支撑安全审计、问题排查与数据恢复

依赖模块: 01（日志策略配置），49（ID反查辅助），42（历史日志冷归档）
被依赖模块: 全部模块（日志写入目标），01（安全审计查询），50（编辑历史查询）
"""

from typing import Dict, List, Optional, Any, Set
from dataclasses import dataclass, field
from enum import Enum
import time
import uuid
from collections import deque


# ==================== 枚举定义 ====================

class LogLevel(Enum):
    """日志级别"""
    INFO = "INFO"
    WARNING = "WARNING"
    ERROR = "ERROR"
    CRITICAL = "CRITICAL"
    SECURITY = "SECURITY"


class OperationType(Enum):
    """操作类型枚举"""
    # 记忆条目相关
    MEM_CREATED = "mem_created"
    MEM_PROMOTED = "mem_promoted"
    MEM_FORGOTTEN = "mem_forgotten"
    MEM_ARCHIVED = "mem_archived"
    MEM_RETRIEVED = "mem_retrieved"
    MEM_EDITED = "mem_edited"
    MEM_EXPORTED = "mem_exported"
    MEM_IMPORTED = "mem_imported"
    
    # 漏斗相关
    FUNNEL_CREATED = "funnel_created"
    FUNNEL_MERGED = "funnel_merged"
    FUNNEL_RECYCLED = "funnel_recycled"
    
    # 规则相关
    RULE_EXTRACTED = "rule_extracted"
    RULE_CONFLICT_RESOLVED = "rule_conflict_resolved"
    
    # 重要度/锁定相关
    I_VALUE_CHANGED = "i_value_changed"
    SAFETY_LOCKED = "safety_locked"
    SAFETY_VIOLATION = "safety_violation"
    
    # 收敛/配置相关
    CONVERGENCE_TRIGGERED = "convergence_triggered"
    CONFIG_CHANGED = "config_changed"
    
    # 外部信号
    EXTERNAL_SIGNAL_ADAPTED = "external_signal_adapted"


class LogResult(Enum):
    """操作结果"""
    SUCCESS = "success"
    FAILED = "failed"
    PARTIAL = "partial"
    PENDING = "pending"


# ==================== 数据结构 ====================

@dataclass
class LogEntry:
    """
    日志条目标准结构
    """
    log_id: str                                 # 日志唯一标识
    timestamp: float                            # 日志生成时间（毫秒精度）
    log_level: LogLevel                         # 日志级别
    operation_type: OperationType                # 操作类型
    source_module: str                          # 日志来源模块编号（01-60）
    target_mem_id: Optional[str] = None         # 操作目标MemID
    target_funnel_id: Optional[str] = None      # 操作目标FunnelID
    operator: str = "SYSTEM"                    # 操作者标识
    operation_detail: Dict[str, Any] = field(default_factory=dict)  # 操作详情
    result: LogResult = LogResult.SUCCESS       # 操作结果
    error_code: Optional[str] = None            # 失败时的错误码
    duration_ms: Optional[float] = None         # 操作耗时（毫秒）
    ip_address: str = "127.0.0.1"               # 操作来源IP
    related_log_ids: List[str] = field(default_factory=list)  # 关联的其他日志ID


@dataclass
class LogQueryRequest:
    """日志查询请求"""
    time_start: Optional[float] = None          # 开始时间
    time_end: Optional[float] = None            # 结束时间
    module_ids: Optional[List[str]] = None      # 模块编号过滤
    operation_types: Optional[List[str]] = None # 操作类型过滤
    target_mem_id: Optional[str] = None         # 目标MemID过滤
    log_levels: Optional[List[str]] = None      # 日志级别过滤
    operator: Optional[str] = None              # 操作者过滤
    result_filter: Optional[str] = None         # 结果过滤 (success/failed)
    page: int = 1                               # 页码
    page_size: int = 50                         # 每页条数
    max_results: int = 10000                    # 最大返回结果数


@dataclass
class LogQueryResult:
    """日志查询结果"""
    entries: List[LogEntry] = field(default_factory=list)
    total_matches: int = 0
    page: int = 1
    page_size: int = 50
    total_pages: int = 0
    message: str = ""


@dataclass
class LogWriteRequest:
    """日志写入请求"""
    log_level: LogLevel
    operation_type: OperationType
    source_module: str
    target_mem_id: Optional[str] = None
    target_funnel_id: Optional[str] = None
    operator: str = "SYSTEM"
    operation_detail: Optional[Dict[str, Any]] = None
    result: LogResult = LogResult.SUCCESS
    error_code: Optional[str] = None
    duration_ms: Optional[float] = None
    ip_address: str = "127.0.0.1"
    related_log_ids: Optional[List[str]] = None


@dataclass
class LogArchivePayload:
    """日志归档数据包"""
    archive_id: str
    log_count: int
    time_range_start: float
    time_range_end: float
    compressed_size: int
    archive_time: float = field(default_factory=time.time)


# ==================== 主类定义 ====================

class Mem_Change_Log_Unit:
    """
    记忆变更日志追溯单元
    
    负责:
    1. 接收来自所有01-60模块的日志写入请求
    2. 按日志级别执行不同的持久化策略
    3. 支持多维度日志查询与分页
    4. 日志存储空间管理与分层归档
    5. 周期性统计报告
    """
    
    # 日志缓冲区最大容量
    MAX_BUFFER_SIZE = 10000
    
    # 持久化刷盘周期（秒）
    FLUSH_INTERVALS = {
        LogLevel.SECURITY: 0,       # 立即
        LogLevel.CRITICAL: 0,       # 立即
        LogLevel.ERROR: 5,
        LogLevel.WARNING: 10,
        LogLevel.INFO: 30,
    }
    
    # 日志保留期限（天）
    DEFAULT_RETENTION_DAYS = 90
    SECURITY_RETENTION_DAYS = 365
    
    # 存储空间告警阈值
    STORAGE_WARNING_RATIO = 0.75
    STORAGE_CRITICAL_RATIO = 0.85
    STORAGE_MELTDOWN_RATIO = 0.95
    
    # 查询最大时间跨度（天）
    MAX_QUERY_SPAN_DAYS = 365
    
    # 每页最大条数
    MAX_PAGE_SIZE = 100
    
    def __init__(self):
        self.module_id = "55"
        self.module_name = "Mem_Change_Log_Unit"
        
        # 日志主存储（简化实现，生产环境使用数据库）
        self._log_storage: List[LogEntry] = []
        
        # 内存缓冲区（环形缓冲区）
        self._buffer: deque = deque(maxlen=self.MAX_BUFFER_SIZE)
        
        # 归档索引: archive_id -> LogArchivePayload
        self._archives: Dict[str, LogArchivePayload] = {}
        
        # 存储空间使用量估计
        self._estimated_storage_bytes: int = 0
        self._max_storage_bytes: int = 1024 * 1024 * 1024  # 1GB默认
        
        # 持久化时间戳跟踪
        self._last_flush_times: Dict[LogLevel, float] = {
            level: time.time() for level in LogLevel
        }
        
        # 统计
        self._total_logs_written = 0
        self._total_logs_queried = 0
        self._total_logs_archived = 0
        
        print(f"[{self.module_id}] 记忆变更日志追溯单元初始化完成, "
              f"缓冲区容量={self.MAX_BUFFER_SIZE}")
    
    # ==================== 日志写入 ====================
    
    def write_log(self, request: LogWriteRequest) -> str:
        """
        写入一条日志
        
        处理流程:
        1. 验证必填字段
        2. 生成唯一LogID
        3. 写入内存缓冲区
        4. 根据日志级别决定是否立即持久化
        
        Args:
            request: 日志写入请求
            
        Returns:
            日志ID
        """
        log_id = str(uuid.uuid4())
        
        entry = LogEntry(
            log_id=log_id,
            timestamp=time.time(),
            log_level=request.log_level,
            operation_type=request.operation_type,
            source_module=request.source_module,
            target_mem_id=request.target_mem_id,
            target_funnel_id=request.target_funnel_id,
            operator=request.operator,
            operation_detail=request.operation_detail or {},
            result=request.result,
            error_code=request.error_code,
            duration_ms=request.duration_ms,
            ip_address=request.ip_address,
            related_log_ids=request.related_log_ids or []
        )
        
        # 写入缓冲区
        self._buffer.append(entry)
        self._estimated_storage_bytes += self._estimate_entry_size(entry)
        self._total_logs_written += 1
        
        # 安全/关键日志立即持久化
        if request.log_level in (LogLevel.SECURITY, LogLevel.CRITICAL):
            self._persist_entry(entry)
        
        # 检查是否需要刷盘
        self._check_flush()
        
        # 检查存储空间
        self._check_storage_pressure()
        
        return log_id
    
    def write_batch(self, requests: List[LogWriteRequest]) -> int:
        """
        批量写入日志
        
        Args:
            requests: 日志写入请求列表
            
        Returns:
            成功写入数量
        """
        count = 0
        for req in requests:
            self.write_log(req)
            count += 1
        
        if count > 0:
            print(f"[{self.module_id}] 批量写入日志: {count}条")
        
        return count
    
    # ==================== 持久化与刷盘 ====================
    
    def _persist_entry(self, entry: LogEntry) -> None:
        """将单条日志持久化到主存储"""
        self._log_storage.append(entry)
    
    def _check_flush(self) -> None:
        """检查是否需要按级别刷盘"""
        now = time.time()
        
        for level, interval in self.FLUSH_INTERVALS.items():
            if interval == 0:
                continue  # 立即持久化的已在write_log中处理
            
            if now - self._last_flush_times.get(level, 0) >= interval:
                # 从缓冲区中筛选该级别的日志并持久化
                to_flush = [
                    entry for entry in self._buffer
                    if entry.log_level == level
                ]
                
                for entry in to_flush:
                    self._persist_entry(entry)
                
                self._last_flush_times[level] = now
                
                if to_flush:
                    print(f"[{self.module_id}] 刷盘 {level.value}级别日志: {len(to_flush)}条")
    
    def force_flush(self) -> int:
        """强制刷盘所有缓冲区日志"""
        flushed = 0
        
        for entry in list(self._buffer):
            if entry not in self._log_storage:
                self._persist_entry(entry)
                flushed += 1
        
        print(f"[{self.module_id}] 强制刷盘: {flushed}条日志")
        return flushed
    
    # ==================== 日志查询 ====================
    
    def query_logs(self, request: LogQueryRequest) -> LogQueryResult:
        """
        查询日志
        
        支持多维度条件组合查询，结果分页返回
        
        Args:
            request: 查询请求
            
        Returns:
            查询结果
        """
        self._total_logs_queried += 1
        
        # 时间范围校验
        if request.time_start and request.time_end:
            span_days = (request.time_end - request.time_start) / 86400
            if span_days > self.MAX_QUERY_SPAN_DAYS:
                request.time_end = request.time_start + self.MAX_QUERY_SPAN_DAYS * 86400
                print(f"[{self.module_id}] 查询时间范围过大，已限制至{self.MAX_QUERY_SPAN_DAYS}天")
        
        # 分页参数钳位
        page_size = min(request.page_size, self.MAX_PAGE_SIZE)
        page = max(1, request.page)
        
        # 从缓冲区和持久化存储中收集候选
        all_entries = list(self._buffer) + self._log_storage
        
        # 去重（同一个entry可能在缓冲区和存储中同时存在）
        seen_ids: Set[str] = set()
        unique_entries = []
        for entry in all_entries:
            if entry.log_id not in seen_ids:
                seen_ids.add(entry.log_id)
                unique_entries.append(entry)
        
        # 应用过滤条件
        filtered = []
        for entry in unique_entries:
            if not self._matches_filter(entry, request):
                continue
            
            filtered.append(entry)
            
            if len(filtered) >= request.max_results:
                break
        
        # 按时间戳降序排列
        filtered.sort(key=lambda e: e.timestamp, reverse=True)
        
        total_matches = len(filtered)
        total_pages = max(1, (total_matches + page_size - 1) // page_size)
        
        # 分页截取
        start_idx = (page - 1) * page_size
        end_idx = min(start_idx + page_size, total_matches)
        page_entries = filtered[start_idx:end_idx]
        
        print(f"[{self.module_id}] 查询日志: 匹配{total_matches}条, "
              f"返回第{page}页共{len(page_entries)}条")
        
        return LogQueryResult(
            entries=page_entries,
            total_matches=total_matches,
            page=page,
            page_size=page_size,
            total_pages=total_pages,
            message="查询成功"
        )
    
    def _matches_filter(self, entry: LogEntry, request: LogQueryRequest) -> bool:
        """检查日志条目是否匹配查询条件"""
        # 时间范围
        if request.time_start and entry.timestamp < request.time_start:
            return False
        if request.time_end and entry.timestamp > request.time_end:
            return False
        
        # 模块编号
        if request.module_ids and entry.source_module not in request.module_ids:
            return False
        
        # 操作类型
        if request.operation_types and entry.operation_type.value not in request.operation_types:
            return False
        
        # 目标MemID
        if request.target_mem_id and entry.target_mem_id != request.target_mem_id:
            return False
        
        # 日志级别
        if request.log_levels and entry.log_level.value not in request.log_levels:
            return False
        
        # 操作者
        if request.operator and request.operator.lower() not in entry.operator.lower():
            return False
        
        # 结果过滤
        if request.result_filter and entry.result.value != request.result_filter:
            return False
        
        return True
    
    # ==================== 日志归档 ====================
    
    def archive_expired_logs(self, current_time: Optional[float] = None) -> int:
        """
        归档超过保留期的日志
        
        Args:
            current_time: 当前时间
            
        Returns:
            归档的日志数量
        """
        if current_time is None:
            current_time = time.time()
        
        # 安全日志保留更长时间
        security_cutoff = current_time - self.SECURITY_RETENTION_DAYS * 86400
        default_cutoff = current_time - self.DEFAULT_RETENTION_DAYS * 86400
        
        archived_count = 0
        remaining = []
        
        for entry in self._log_storage:
            cutoff = security_cutoff if entry.log_level == LogLevel.SECURITY else default_cutoff
            
            if entry.timestamp < cutoff:
                archived_count += 1
            else:
                remaining.append(entry)
        
        if archived_count > 0:
            # 创建归档包（简化实现）
            archive_id = f"LOG-ARCHIVE-{int(time.time())}"
            self._archives[archive_id] = LogArchivePayload(
                archive_id=archive_id,
                log_count=archived_count,
                time_range_start=min(e.timestamp for e in self._log_storage if e.timestamp < default_cutoff),
                time_range_end=max(e.timestamp for e in self._log_storage if e.timestamp < default_cutoff),
                compressed_size=archived_count * 256  # 估算
            )
            
            self._log_storage = remaining
            self._total_logs_archived += archived_count
            
            print(f"[{self.module_id}] 日志归档: {archived_count}条, 归档ID={archive_id}")
        
        return archived_count
    
    # ==================== 存储空间管理 ====================
    
    def _estimate_entry_size(self, entry: LogEntry) -> int:
        """估算单条日志的存储大小（字节）"""
        # 粗略估算：基本字段 + 详情字典
        base_size = 256
        detail_size = len(str(entry.operation_detail)) * 2
        return base_size + min(detail_size, 1024)
    
    def _check_storage_pressure(self) -> Optional[str]:
        """
        检查存储空间压力
        
        Returns:
            告警信息，正常返回None
        """
        if self._max_storage_bytes <= 0:
            return None
        
        usage_ratio = self._estimated_storage_bytes / self._max_storage_bytes
        
        if usage_ratio >= self.STORAGE_MELTDOWN_RATIO:
            # 仅保留SECURITY级别日志
            self._buffer = deque(
                [e for e in self._buffer if e.log_level == LogLevel.SECURITY],
                maxlen=self.MAX_BUFFER_SIZE
            )
            return f"日志存储熔断 (使用率={usage_ratio:.1%})"
        elif usage_ratio >= self.STORAGE_CRITICAL_RATIO:
            # 强制归档
            self.archive_expired_logs()
            return f"日志存储告警 (使用率={usage_ratio:.1%})"
        elif usage_ratio >= self.STORAGE_WARNING_RATIO:
            return f"日志存储预警 (使用率={usage_ratio:.1%})"
        
        return None
    
    def update_max_storage(self, max_bytes: int) -> None:
        """更新日志存储空间上限"""
        self._max_storage_bytes = max_bytes
        print(f"[{self.module_id}] 日志存储上限更新: {max_bytes} bytes")
    
    # ==================== 统计报告 ====================
    
    def generate_stats(self) -> Dict[str, Any]:
        """生成日志统计报告"""
        all_entries = list(self._buffer) + self._log_storage
        
        level_counts = {level.value: 0 for level in LogLevel}
        operation_counts: Dict[str, int] = {}
        module_counts: Dict[str, int] = {}
        
        for entry in all_entries:
            level_counts[entry.log_level.value] = level_counts.get(entry.log_level.value, 0) + 1
            op_name = entry.operation_type.value
            operation_counts[op_name] = operation_counts.get(op_name, 0) + 1
            module_counts[entry.source_module] = module_counts.get(entry.source_module, 0) + 1
        
        return {
            "total_logs": len(all_entries),
            "buffer_size": len(self._buffer),
            "stored_size": len(self._log_storage),
            "by_level": level_counts,
            "by_operation": operation_counts,
            "by_module": module_counts,
            "archived_count": self._total_logs_archived,
            "estimated_storage_bytes": self._estimated_storage_bytes,
        }
    
    # ==================== 状态查询 ====================
    
    def get_log_count_by_mem_id(self, mem_id: str) -> int:
        """查询某MemID的所有变更日志数量"""
        all_entries = list(self._buffer) + self._log_storage
        return sum(1 for e in all_entries if e.target_mem_id == mem_id)
    
    def get_statistics(self) -> Dict[str, Any]:
        """获取统计信息"""
        return {
            "total_logs_written": self._total_logs_written,
            "total_logs_queried": self._total_logs_queried,
            "total_logs_archived": self._total_logs_archived,
            "buffer_size": len(self._buffer),
            "storage_size": len(self._log_storage),
        }


# ==================== 单元测试 ====================

if __name__ == "__main__":
    print("=" * 60)
    print("模块 55 - Mem_Change_Log_Unit 单元测试")
    print("=" * 60)
    
    passed = 0
    failed = 0
    
    # TC55-01: 单条日志写入
    print("\n[TC55-01] 写入一条INFO日志")
    try:
        logger = Mem_Change_Log_Unit()
        request = LogWriteRequest(
            log_level=LogLevel.INFO,
            operation_type=OperationType.MEM_CREATED,
            source_module="24",
            target_mem_id="mem_001",
            operator="SYSTEM"
        )
        log_id = logger.write_log(request)
        assert len(log_id) > 0, "应返回日志ID"
        assert logger._total_logs_written == 1, "总写入数应为1"
        print(f"   日志ID: {log_id[:16]}...")
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC55-02: 安全日志立即持久化
    print("\n[TC55-02] 写入SECURITY级别日志（立即持久化）")
    try:
        logger = Mem_Change_Log_Unit()
        request = LogWriteRequest(
            log_level=LogLevel.SECURITY,
            operation_type=OperationType.SAFETY_VIOLATION,
            source_module="51",
            target_mem_id="mem_preset",
            operator="ADMIN"
        )
        log_id = logger.write_log(request)
        # SECURITY日志应立即持久化到主存储
        assert any(e.log_id == log_id for e in logger._log_storage), "应在已持久化存储中找到"
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC55-03: 查询日志（按模块过滤）
    print("\n[TC55-03] 查询模块24的所有日志")
    try:
        logger = Mem_Change_Log_Unit()
        for i in range(5):
            logger.write_log(LogWriteRequest(
                log_level=LogLevel.INFO,
                operation_type=OperationType.MEM_CREATED,
                source_module="24",
                target_mem_id=f"mem_{i}"
            ))
        for i in range(3):
            logger.write_log(LogWriteRequest(
                log_level=LogLevel.INFO,
                operation_type=OperationType.MEM_PROMOTED,
                source_module="27",
                target_mem_id=f"mem_{i}"
            ))
        
        # 强制刷盘让所有日志进入存储
        logger.force_flush()
        
        result = logger.query_logs(LogQueryRequest(
            module_ids=["24"]
        ))
        assert result.total_matches >= 5, f"模块24应有至少5条, 实际={result.total_matches}"
        print(f"   模块24日志: {result.total_matches}条")
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC55-04: 查询某MemID的所有变更历史
    print("\n[TC55-04] 查询mem_002的所有变更日志")
    try:
        logger = Mem_Change_Log_Unit()
        logger.write_log(LogWriteRequest(
            log_level=LogLevel.INFO,
            operation_type=OperationType.MEM_CREATED,
            source_module="24",
            target_mem_id="mem_002"
        ))
        logger.write_log(LogWriteRequest(
            log_level=LogLevel.INFO,
            operation_type=OperationType.MEM_PROMOTED,
            source_module="27",
            target_mem_id="mem_002"
        ))
        logger.force_flush()
        
        count = logger.get_log_count_by_mem_id("mem_002")
        assert count >= 2, f"mem_002应有至少2条, 实际={count}"
        print(f"   mem_002日志数: {count}")
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC55-05: 日志归档
    print("\n[TC55-05] 归档过期日志")
    try:
        logger = Mem_Change_Log_Unit()
        # 写入一些"旧"日志
        old_time = time.time() - 100 * 86400  # 100天前
        for i in range(10):
            entry = LogEntry(
                log_id=str(uuid.uuid4()),
                timestamp=old_time + i,
                log_level=LogLevel.INFO,
                operation_type=OperationType.MEM_CREATED,
                source_module="24",
                target_mem_id=f"old_mem_{i}"
            )
            logger._log_storage.append(entry)
        
        archived = logger.archive_expired_logs()
        assert archived == 10, f"应归档10条, 实际={archived}"
        assert logger._total_logs_archived == 10
        print(f"   归档: {archived}条")
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC55-06: 存储空间压力处理
    print("\n[TC55-06] 存储使用率超过95% → 熔断")
    try:
        logger = Mem_Change_Log_Unit()
        logger._max_storage_bytes = 1000
        logger._estimated_storage_bytes = 960  # 96%
        
        alert = logger._check_storage_pressure()
        assert alert is not None, "应有告警"
        assert "熔断" in alert, "应触发熔断"
        print(f"   告警: {alert}")
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC55-07: 批量写入
    print("\n[TC55-07] 批量写入日志")
    try:
        logger = Mem_Change_Log_Unit()
        requests = [
            LogWriteRequest(
                log_level=LogLevel.INFO,
                operation_type=OperationType.MEM_CREATED,
                source_module="24",
                target_mem_id=f"batch_{i}"
            )
            for i in range(20)
        ]
        count = logger.write_batch(requests)
        assert count == 20, f"应写入20条, 实际={count}"
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC55-08: 按操作类型查询
    print("\n[TC55-08] 查询所有MEM_PROMOTED类型的日志")
    try:
        logger = Mem_Change_Log_Unit()
        logger.write_log(LogWriteRequest(
            log_level=LogLevel.INFO,
            operation_type=OperationType.MEM_PROMOTED,
            source_module="27",
            target_mem_id="promo_1"
        ))
        logger.force_flush()
        
        result = logger.query_logs(LogQueryRequest(
            operation_types=["mem_promoted"]
        ))
        assert result.total_matches >= 1, "应有匹配结果"
        print(f"   MEM_PROMOTED日志: {result.total_matches}条")
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC55-09: 分页查询
    print("\n[TC55-09] 分页查询（每页3条）")
    try:
        logger = Mem_Change_Log_Unit()
        for i in range(10):
            logger.write_log(LogWriteRequest(
                log_level=LogLevel.INFO,
                operation_type=OperationType.MEM_CREATED,
                source_module="24",
                target_mem_id=f"page_{i}"
            ))
        logger.force_flush()
        
        result = logger.query_logs(LogQueryRequest(page=1, page_size=3))
        assert len(result.entries) == 3, f"第1页应有3条, 实际={len(result.entries)}"
        assert result.total_pages >= 3, f"总页数应≥3, 实际={result.total_pages}"
        print(f"   第1页: {len(result.entries)}条, 总页数: {result.total_pages}")
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC55-10: 日志统计报告
    print("\n[TC55-10] 生成日志统计报告")
    try:
        logger = Mem_Change_Log_Unit()
        stats = logger.generate_stats()
        assert "total_logs" in stats
        assert "by_level" in stats
        print(f"   总日志: {stats['total_logs']}, 级别分布: {stats['by_level']}")
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    print(f"\n测试结果: {passed} PASS, {failed} FAIL")