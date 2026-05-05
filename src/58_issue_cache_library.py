#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
模块编号: 58
模块名称: 疑问议题缓存库（Issue_Cache_Library）
所属分区: 十、外置独立扩展区（漏斗外 · 物理隔离 · 独立运行）
核心职责: 缓存ECC认知层无法立即解决的推理断点、逻辑矛盾、待确认认知项与未完成推理议题，作为延后学习与认知补全的待处理问题池，支撑自主提问与主动学习闭环

隔离声明: 本模块为漏斗外侧独立扩展模块，不介入01-57漏斗内核集群的记忆衰减、筛选、晋升、遗忘、自收敛全流程。对外仅做高层语义数据交互
依赖模块: ECC认知层（推理断点输入），01（查询议题状态）
被依赖模块: ECC认知层（待解疑问输出），55（议题操作日志归档）
"""

from typing import Dict, List, Optional, Any, Set, Tuple
from dataclasses import dataclass, field
from enum import Enum
import time
import uuid


# ==================== 枚举定义 ====================

class IssueType(Enum):
    """议题类型"""
    INFERENCE_GAP = "inference_gap"             # 推理断点
    LOGIC_CONTRADICTION = "logic_contradiction" # 逻辑矛盾
    COGNITION_UNCERTAINTY = "cognition_uncertainty"  # 认知不确定
    INCOMPLETE_TASK = "incomplete_task"         # 未完成任务


class IssueStatus(Enum):
    """议题状态"""
    PENDING = "pending"                         # 待处理
    IN_PROGRESS = "in_progress"                 # 处理中
    RETRYING = "retrying"                       # 重试中
    RESOLVED = "resolved"                       # 已解决
    TIMEOUT = "timeout"                         # 已超时
    ARCHIVED = "archived"                       # 已归档


class IssuePriority(Enum):
    """议题优先级"""
    LOW = "LOW"
    NORMAL = "NORMAL"
    HIGH = "HIGH"
    CRITICAL = "CRITICAL"


# ==================== 数据结构 ====================

@dataclass
class CachedIssue:
    """
    疑问议题标准结构
    """
    issue_id: str                               # 议题唯一标识
    issue_type: IssueType                       # 议题类型
    source_module: str                          # 议题来源模块（ECC-01/03/08/53等）
    description: str = ""                       # 议题的自然语言描述
    context: Dict[str, Any] = field(default_factory=dict)   # 议题产生的上下文
    missing_info: str = ""                      # 缺失的具体信息或待确认维度
    priority: IssuePriority = IssuePriority.NORMAL
    priority_score: float = 0.5                 # 优先级量化分数 [0, 1]
    confidence: float = 0.5                     # 当前假设的置信度 [0, 1]
    create_time: float = field(default_factory=time.time)
    last_update_time: float = field(default_factory=time.time)
    max_cache_time: float = 86400.0             # 最长缓存时间（秒），超时标记TIMEOUT
    status: IssueStatus = IssueStatus.PENDING
    retry_count: int = 0
    max_retries: int = 3
    resolution: str = ""                        # 解决方案或结论
    related_issues: List[str] = field(default_factory=list)  # 关联的其他议题ID


@dataclass
class IssueSubmission:
    """议题提交请求（来自ECC认知层）"""
    issue_type: IssueType
    source_module: str
    description: str = ""
    context: Optional[Dict[str, Any]] = None
    missing_info: str = ""
    priority: IssuePriority = IssuePriority.NORMAL
    confidence: float = 0.5
    max_cache_time: Optional[float] = None
    timestamp: float = field(default_factory=time.time)


@dataclass
class IssueQueryResult:
    """议题查询结果"""
    issues: List[CachedIssue] = field(default_factory=list)
    total_count: int = 0
    message: str = ""


@dataclass
class IssueUpdateRequest:
    """议题更新请求"""
    issue_id: str
    new_status: Optional[IssueStatus] = None
    resolution: Optional[str] = None
    new_priority: Optional[IssuePriority] = None
    new_confidence: Optional[float] = None
    operator: str = "ECC"
    timestamp: float = field(default_factory=time.time)


@dataclass
class IssueStats:
    """议题缓存状态报告"""
    total_issues: int
    pending_count: int
    in_progress_count: int
    resolved_count: int
    timeout_count: int
    by_type: Dict[str, int] = field(default_factory=dict)
    avg_cache_duration: float = 0.0


# ==================== 议题类型默认配置 ====================

ISSUE_DEFAULTS = {
    IssueType.INFERENCE_GAP: {
        "max_cache_time": 86400.0,      # 24小时
        "priority": IssuePriority.NORMAL,
    },
    IssueType.LOGIC_CONTRADICTION: {
        "max_cache_time": 3600.0,       # 1小时
        "priority": IssuePriority.HIGH,
    },
    IssueType.COGNITION_UNCERTAINTY: {
        "max_cache_time": 604800.0,     # 7天
        "priority": IssuePriority.NORMAL,
    },
    IssueType.INCOMPLETE_TASK: {
        "max_cache_time": 259200.0,     # 72小时
        "priority": IssuePriority.NORMAL,
    },
}


# ==================== 主类定义 ====================

class Issue_Cache_Library:
    """
    疑问议题缓存库
    
    负责:
    1. 接收ECC认知层的各类议题提交
    2. 相似议题去重合并
    3. 议题优先级动态调整
    4. 处理ECC-09的议题查询与学习任务请求
    5. 议题生命周期管理（超时、重试、归档）
    6. 周期性统计报告
    """
    
    # 议题缓存库最大容量
    MAX_CAPACITY = 1000
    
    # 相似议题去重阈值
    DEDUP_SIMILARITY_THRESHOLD = 0.85
    
    # 优先级动态调整周期（秒）
    PRIORITY_REFRESH_INTERVAL = 300.0
    
    # 已解决议题观察保留期（天）
    RESOLVED_RETENTION_DAYS = 7.0
    
    def __init__(self):
        self.module_id = "58"
        self.module_name = "Issue_Cache_Library"
        
        # 主缓存: issue_id -> CachedIssue
        self._issues: Dict[str, CachedIssue] = {}
        
        # 统计
        self._total_submitted = 0
        self._total_resolved = 0
        self._total_timeout = 0
        
        print(f"[{self.module_id}] 疑问议题缓存库初始化完成, 最大容量={self.MAX_CAPACITY}")
    
    # ==================== 议题提交 ====================
    
    def submit_issue(self, submission: IssueSubmission) -> str:
        """
        提交新议题
        
        流程:
        1. 校验必填字段
        2. 相似议题去重检查
        3. 创建议题并存储
        4. 返回议题ID
        
        Args:
            submission: 议题提交请求
            
        Returns:
            议题ID
        """
        self._total_submitted += 1
        
        # 容量检查
        if len(self._issues) >= self.MAX_CAPACITY:
            self._evict_resolved_or_oldest()
        
        # 去重检查
        duplicate_id = self._find_duplicate(submission)
        if duplicate_id:
            existing = self._issues[duplicate_id]
            existing.related_issues.append(duplicate_id)
            existing.last_update_time = time.time()
            print(f"[{self.module_id}] 去重合并: 新议题与 {duplicate_id} 高度相似")
            return duplicate_id
        
        # 创建新议题
        issue_id = f"ISSUE-{uuid.uuid4().hex[:12]}"
        
        # 使用类型默认配置
        defaults = ISSUE_DEFAULTS.get(submission.issue_type, {})
        max_cache = submission.max_cache_time or defaults.get("max_cache_time", 86400.0)
        priority = submission.priority if submission.priority != IssuePriority.NORMAL else defaults.get("priority", IssuePriority.NORMAL)
        
        issue = CachedIssue(
            issue_id=issue_id,
            issue_type=submission.issue_type,
            source_module=submission.source_module,
            description=submission.description,
            context=submission.context or {},
            missing_info=submission.missing_info,
            priority=priority,
            priority_score=self._calculate_priority_score(priority, 0.0, submission.confidence),
            confidence=submission.confidence,
            create_time=time.time(),
            last_update_time=time.time(),
            max_cache_time=max_cache,
            status=IssueStatus.PENDING
        )
        
        self._issues[issue_id] = issue
        
        print(f"[{self.module_id}] 议题提交: {issue_id} | 类型={submission.issue_type.value}, "
              f"优先级={priority.value}")
        
        return issue_id
    
    def _find_duplicate(self, submission: IssueSubmission) -> Optional[str]:
        """
        查找与提交议题高度相似且仍为待处理状态的已有议题
        
        Args:
            submission: 议题提交请求
            
        Returns:
            相似议题ID，无匹配返回None
        """
        desc_words = set(submission.description.lower().split())
        if not desc_words:
            return None
        
        for issue_id, issue in self._issues.items():
            if issue.status not in (IssueStatus.PENDING, IssueStatus.IN_PROGRESS):
                continue
            
            existing_words = set(issue.description.lower().split())
            if not existing_words:
                continue
            
            intersection = desc_words & existing_words
            union = desc_words | existing_words
            similarity = len(intersection) / len(union) if union else 0.0
            
            if similarity >= self.DEDUP_SIMILARITY_THRESHOLD and submission.missing_info == issue.missing_info:
                return issue_id
        
        return None
    
    # ==================== 议题查询 ====================
    
    def query_pending_issues(
        self, limit: int = 20, min_priority: Optional[IssuePriority] = None
    ) -> IssueQueryResult:
        """
        查询待处理议题（供ECC-09调用）
        
        返回按优先级分数降序排列的待解疑问清单
        
        Args:
            limit: 返回数量上限
            min_priority: 最低优先级过滤
            
        Returns:
            查询结果
        """
        pending = [
            issue for issue in self._issues.values()
            if issue.status == IssueStatus.PENDING
        ]
        
        # 优先级过滤
        if min_priority:
            priority_order = {IssuePriority.LOW: 0, IssuePriority.NORMAL: 1,
                            IssuePriority.HIGH: 2, IssuePriority.CRITICAL: 3}
            min_level = priority_order.get(min_priority, 0)
            pending = [
                i for i in pending
                if priority_order.get(i.priority, 0) >= min_level
            ]
        
        # 按优先级分数降序排列
        pending.sort(key=lambda i: i.priority_score, reverse=True)
        pending = pending[:limit]
        
        # 将返回的议题标记为处理中
        for issue in pending:
            issue.status = IssueStatus.IN_PROGRESS
            issue.last_update_time = time.time()
        
        print(f"[{self.module_id}] 查询待处理议题: {len(pending)}条")
        
        return IssueQueryResult(
            issues=pending,
            total_count=len(pending),
            message="查询成功" if pending else "无待解决议题"
        )
    
    def get_issue_by_id(self, issue_id: str) -> Optional[CachedIssue]:
        """按ID获取议题"""
        return self._issues.get(issue_id)
    
    def query_by_type(self, issue_type: IssueType) -> List[CachedIssue]:
        """按类型查询议题"""
        return [
            issue for issue in self._issues.values()
            if issue.issue_type == issue_type
        ]
    
    # ==================== 议题更新 ====================
    
    def update_issue(self, request: IssueUpdateRequest) -> bool:
        """
        更新议题状态
        
        Args:
            request: 更新请求
            
        Returns:
            是否更新成功
        """
        issue = self._issues.get(request.issue_id)
        if issue is None:
            return False
        
        if request.new_status is not None:
            old_status = issue.status
            issue.status = request.new_status
            issue.last_update_time = time.time()
            
            if request.new_status == IssueStatus.RESOLVED:
                self._total_resolved += 1
                if request.resolution:
                    issue.resolution = request.resolution
            
            print(f"[{self.module_id}] 议题状态更新: {request.issue_id} | "
                  f"{old_status.value} → {request.new_status.value}")
        
        if request.new_priority is not None:
            issue.priority = request.new_priority
            issue.priority_score = self._calculate_priority_score(
                request.new_priority, 0.0, issue.confidence
            )
        
        if request.new_confidence is not None:
            issue.confidence = max(0.0, min(1.0, request.new_confidence))
        
        return True
    
    def retry_issue(self, issue_id: str) -> bool:
        """
        重试议题
        
        Args:
            issue_id: 议题ID
            
        Returns:
            是否成功发起重试
        """
        issue = self._issues.get(issue_id)
        if issue is None:
            return False
        
        if issue.retry_count >= issue.max_retries:
            issue.status = IssueStatus.TIMEOUT
            self._total_timeout += 1
            print(f"[{self.module_id}] 议题已达最大重试次数: {issue_id}")
            return False
        
        issue.retry_count += 1
        issue.status = IssueStatus.RETRYING
        issue.last_update_time = time.time()
        
        print(f"[{self.module_id}] 议题重试: {issue_id} (第{issue.retry_count}次)")
        return True
    
    # ==================== 超时与归档 ====================
    
    def check_timeouts(self, current_time: Optional[float] = None) -> List[str]:
        """
        检查超时议题
        
        Args:
            current_time: 当前时间
            
        Returns:
            超时的议题ID列表
        """
        if current_time is None:
            current_time = time.time()
        
        timeout_ids = []
        
        for issue_id, issue in self._issues.items():
            if issue.status in (IssueStatus.RESOLVED, IssueStatus.TIMEOUT, IssueStatus.ARCHIVED):
                continue
            
            age = current_time - issue.create_time
            if age >= issue.max_cache_time:
                issue.status = IssueStatus.TIMEOUT
                timeout_ids.append(issue_id)
                self._total_timeout += 1
                print(f"[{self.module_id}] 议题超时: {issue_id} (缓存{age:.0f}秒)")
        
        return timeout_ids
    
    def archive_resolved(self, current_time: Optional[float] = None) -> int:
        """
        归档已解决且超过保留期的议题
        
        Args:
            current_time: 当前时间
            
        Returns:
            归档数量
        """
        if current_time is None:
            current_time = time.time()
        
        cutoff = current_time - self.RESOLVED_RETENTION_DAYS * 86400
        archived = 0
        
        for issue in self._issues.values():
            if issue.status == IssueStatus.RESOLVED and issue.last_update_time < cutoff:
                issue.status = IssueStatus.ARCHIVED
                archived += 1
        
        if archived > 0:
            print(f"[{self.module_id}] 归档已解决议题: {archived}条")
        
        return archived
    
    # ==================== 优先级动态调整 ====================
    
    def refresh_priorities(self) -> int:
        """
        刷新所有PENDING议题的优先级分数
        
        优先级分数 = 基础优先级权重 × 等待时间系数 × 关联重要度系数
        
        Returns:
            分数变化超过0.2的议题数量
        """
        now = time.time()
        changed = 0
        
        for issue in self._issues.values():
            if issue.status != IssueStatus.PENDING:
                continue
            
            old_score = issue.priority_score
            
            # 基础优先级权重
            priority_weights = {
                IssuePriority.CRITICAL: 1.0,
                IssuePriority.HIGH: 0.75,
                IssuePriority.NORMAL: 0.5,
                IssuePriority.LOW: 0.25,
            }
            base_weight = priority_weights.get(issue.priority, 0.5)
            
            # 等待时间系数（越接近超时分数越高）
            age = now - issue.create_time
            time_factor = min(1.0, age / issue.max_cache_time) if issue.max_cache_time > 0 else 0.0
            
            # 关联重要度系数（置信度作为替代）
            relevance_factor = issue.confidence
            
            new_score = base_weight * 0.4 + time_factor * 0.35 + relevance_factor * 0.25
            
            if abs(new_score - old_score) > 0.2:
                changed += 1
            
            issue.priority_score = max(0.0, min(1.0, new_score))
        
        if changed > 0:
            print(f"[{self.module_id}] 优先级刷新: {changed}个议题分数显著变化")
        
        return changed
    
    # ==================== 容量管理 ====================
    
    def _evict_resolved_or_oldest(self) -> None:
        """容量满时淘汰已解决或最旧的议题"""
        # 优先淘汰已解决的议题
        resolved = [
            (iid, issue) for iid, issue in self._issues.items()
            if issue.status == IssueStatus.RESOLVED
        ]
        if resolved:
            resolved.sort(key=lambda x: x[1].last_update_time)
            evict_id = resolved[0][0]
            del self._issues[evict_id]
            print(f"[{self.module_id}] 淘汰已解决议题: {evict_id}")
            return
        
        # 其次淘汰最旧的TIMEOUT议题
        timeout = [
            (iid, issue) for iid, issue in self._issues.items()
            if issue.status == IssueStatus.TIMEOUT
        ]
        if timeout:
            timeout.sort(key=lambda x: x[1].last_update_time)
            evict_id = timeout[0][0]
            del self._issues[evict_id]
            print(f"[{self.module_id}] 淘汰超时议题: {evict_id}")
            return
        
        # 最后淘汰最旧的PENDING议题
        if self._issues:
            oldest = min(self._issues.items(), key=lambda x: x[1].create_time)
            del self._issues[oldest[0]]
            print(f"[{self.module_id}] 淘汰最旧议题: {oldest[0]}")
    
    # ==================== 辅助方法 ====================
    
    def _calculate_priority_score(
        self, priority: IssuePriority, time_factor: float, confidence: float
    ) -> float:
        """计算优先级量化分数"""
        priority_weights = {
            IssuePriority.CRITICAL: 1.0,
            IssuePriority.HIGH: 0.75,
            IssuePriority.NORMAL: 0.5,
            IssuePriority.LOW: 0.25,
        }
        base = priority_weights.get(priority, 0.5)
        return base * 0.5 + time_factor * 0.2 + confidence * 0.3
    
    # ==================== 统计报告 ====================
    
    def generate_stats(self) -> IssueStats:
        """生成议题缓存状态报告"""
        pending = sum(1 for i in self._issues.values() if i.status == IssueStatus.PENDING)
        in_progress = sum(1 for i in self._issues.values() if i.status == IssueStatus.IN_PROGRESS)
        resolved = sum(1 for i in self._issues.values() if i.status == IssueStatus.RESOLVED)
        timeout = sum(1 for i in self._issues.values() if i.status == IssueStatus.TIMEOUT)
        
        by_type = {}
        for issue in self._issues.values():
            type_name = issue.issue_type.value
            by_type[type_name] = by_type.get(type_name, 0) + 1
        
        return IssueStats(
            total_issues=len(self._issues),
            pending_count=pending,
            in_progress_count=in_progress,
            resolved_count=resolved,
            timeout_count=timeout,
            by_type=by_type
        )
    
    # ==================== 状态查询 ====================
    
    def get_issue_count(self) -> int:
        """获取当前议题总数"""
        return len(self._issues)
    
    def get_pending_count(self) -> int:
        """获取待处理议题数"""
        return sum(1 for i in self._issues.values() if i.status == IssueStatus.PENDING)
    
    def get_statistics(self) -> Dict[str, Any]:
        """获取统计信息"""
        stats = self.generate_stats()
        return {
            "total_issues": stats.total_issues,
            "pending_count": stats.pending_count,
            "in_progress_count": stats.in_progress_count,
            "resolved_count": stats.resolved_count,
            "timeout_count": stats.timeout_count,
            "by_type": stats.by_type,
            "total_submitted": self._total_submitted,
            "total_resolved": self._total_resolved,
            "total_timeout": self._total_timeout,
        }


# ==================== 单元测试 ====================

if __name__ == "__main__":
    print("=" * 60)
    print("模块 58 - Issue_Cache_Library 单元测试")
    print("=" * 60)
    
    passed = 0
    failed = 0
    
    # TC58-01: 提交新议题
    print("\n[TC58-01] ECC-03推送推理断点")
    try:
        cache = Issue_Cache_Library()
        submission = IssueSubmission(
            issue_type=IssueType.INFERENCE_GAP,
            source_module="ECC-03",
            description="因果链缺少物体硬度信息",
            missing_info="物体硬度属性"
        )
        issue_id = cache.submit_issue(submission)
        assert len(issue_id) > 0, "应返回议题ID"
        assert cache.get_issue_count() == 1, "应有1个议题"
        print(f"   议题ID: {issue_id}")
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC58-02: 提交高优先级逻辑矛盾
    print("\n[TC58-02] ECC-03推送逻辑矛盾, 优先级HIGH")
    try:
        cache = Issue_Cache_Library()
        submission = IssueSubmission(
            issue_type=IssueType.LOGIC_CONTRADICTION,
            source_module="ECC-03",
            description="两条规则冲突无法自动仲裁",
            priority=IssuePriority.HIGH
        )
        issue_id = cache.submit_issue(submission)
        issue = cache.get_issue_by_id(issue_id)
        assert issue is not None, "议题应存在"
        assert issue.priority == IssuePriority.HIGH, f"应为HIGH, 实际={issue.priority.value}"
        assert issue.max_cache_time == 3600.0, f"应为3600秒, 实际={issue.max_cache_time}"
        print(f"   优先级: {issue.priority.value}, 缓存时限: {issue.max_cache_time}s")
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC58-03: 相似议题去重
    print("\n[TC58-03] 提交高度相似议题 → 去重合并")
    try:
        cache = Issue_Cache_Library()
        sub1 = IssueSubmission(
            issue_type=IssueType.INFERENCE_GAP,
            source_module="ECC-03",
            description="缺少物体重量信息",
            missing_info="物体重量"
        )
        id1 = cache.submit_issue(sub1)
        
        sub2 = IssueSubmission(
            issue_type=IssueType.INFERENCE_GAP,
            source_module="ECC-03",
            description="缺少物体重量信息",  # 相同
            missing_info="物体重量"           # 相同
        )
        id2 = cache.submit_issue(sub2)
        
        assert id1 == id2, f"应返回相同ID, id1={id1}, id2={id2}"
        assert cache.get_issue_count() == 1, "议题数应保持1"
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC58-04: 查询待处理议题
    print("\n[TC58-04] ECC-09请求待解疑问清单")
    try:
        cache = Issue_Cache_Library()
        for i in range(5):
            cache.submit_issue(IssueSubmission(
                issue_type=IssueType.INFERENCE_GAP,
                source_module="ECC-03",
                description=f"推理断点{i}",
                priority=IssuePriority.HIGH if i < 2 else IssuePriority.NORMAL
            ))
        
        result = cache.query_pending_issues(limit=5)
        assert len(result.issues) > 0, "应有返回议题"
        # 高优先级应在前面
        if len(result.issues) >= 2:
            assert result.issues[0].priority.value in ("HIGH", "CRITICAL"), "高优先级应在前"
        # 查询后议题应变为IN_PROGRESS
        for issue in result.issues:
            assert issue.status == IssueStatus.IN_PROGRESS, f"应变为IN_PROGRESS, 实际={issue.status.value}"
        print(f"   返回{len(result.issues)}条, 优先级={result.issues[0].priority.value}")
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC58-05: 议题更新为已解决
    print("\n[TC58-05] ECC确认某议题已解决")
    try:
        cache = Issue_Cache_Library()
        issue_id = cache.submit_issue(IssueSubmission(
            issue_type=IssueType.INFERENCE_GAP,
            source_module="ECC-03",
            description="测试议题"
        ))
        
        updated = cache.update_issue(IssueUpdateRequest(
            issue_id=issue_id,
            new_status=IssueStatus.RESOLVED,
            resolution="通过查询知识库获得补充信息"
        ))
        assert updated, "应更新成功"
        issue = cache.get_issue_by_id(issue_id)
        assert issue.status == IssueStatus.RESOLVED, f"应为RESOLVED, 实际={issue.status.value}"
        assert "知识库" in issue.resolution, "应记录解决方案"
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC58-06: 议题超时
    print("\n[TC58-06] 议题缓存超时标记TIMEOUT")
    try:
        cache = Issue_Cache_Library()
        issue_id = cache.submit_issue(IssueSubmission(
            issue_type=IssueType.LOGIC_CONTRADICTION,
            source_module="ECC-03",
            description="逻辑矛盾",
            max_cache_time=0.01  # 极短超时
        ))
        
        time.sleep(0.02)  # 等待超时
        timeout_ids = cache.check_timeouts()
        assert len(timeout_ids) == 1, f"应有1个超时, 实际={len(timeout_ids)}"
        assert issue_id in timeout_ids, "超时议题ID应一致"
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC58-07: 议题重试
    print("\n[TC58-07] 议题重试，第三次达到上限")
    try:
        cache = Issue_Cache_Library()
        issue_id = cache.submit_issue(IssueSubmission(
            issue_type=IssueType.INCOMPLETE_TASK,
            source_module="ECC-02",
            description="未完成任务"
        ))
        
        # 重试3次
        for i in range(3):
            success = cache.retry_issue(issue_id)
            assert success, f"第{i+1}次重试应成功"
        
        # 第4次应失败
        success = cache.retry_issue(issue_id)
        assert not success, "第4次重试应失败"
        issue = cache.get_issue_by_id(issue_id)
        assert issue.status == IssueStatus.TIMEOUT, f"应标记TIMEOUT, 实际={issue.status.value}"
        print(f"   状态: {issue.status.value}")
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC58-08: 空队列查询
    print("\n[TC58-08] ECC-09请求议题但PENDING为空 → 返回空")
    try:
        cache = Issue_Cache_Library()
        result = cache.query_pending_issues()
        assert len(result.issues) == 0, "应返回空"
        assert "无待解决" in result.message, "应提示无议题"
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC58-09: 容量满时淘汰
    print("\n[TC58-09] 超过1000条上限时淘汰旧议题")
    try:
        cache = Issue_Cache_Library()
        # 快速填满缓存
        for i in range(cache.MAX_CAPACITY):
            cache._issues[f"issue_{i}"] = CachedIssue(
                issue_id=f"issue_{i}",
                issue_type=IssueType.INFERENCE_GAP,
                source_module="ECC-03",
                description=f"议题{i}",
                status=IssueStatus.RESOLVED if i < 500 else IssueStatus.PENDING,
                create_time=time.time() - (cache.MAX_CAPACITY - i) * 100
            )
        
        # 再提交一个新议题
        new_id = cache.submit_issue(IssueSubmission(
            issue_type=IssueType.INFERENCE_GAP,
            source_module="ECC-03",
            description="新议题"
        ))
        assert new_id is not None, "应成功提交"
        assert cache.get_issue_count() <= cache.MAX_CAPACITY, f"不应超过容量, 实际={cache.get_issue_count()}"
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC58-10: 統計信息
    print("\n[TC58-10] 統計信息檢查")
    try:
        cache = Issue_Cache_Library()
        stats = cache.get_statistics()
        assert "total_issues" in stats
        assert "by_type" in stats
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    print(f"\n测试结果: {passed} PASS, {failed} FAIL")