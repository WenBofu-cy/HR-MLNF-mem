#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
模块编号: 44
模块名称: Mem_Retrieve_Unit（条件化记忆检索查询）
所属分区: 八、记忆检索、调度、复用加速单元
核心职责: 提供多条件组合的记忆检索能力，支持语义相似度匹配、时间范围过滤、标签精确匹配、漏斗范围限定等多种查询策略，为上层模块提供统一的记忆查询入口

依赖模块: 08（L2热度匹配），45（热点缓存查询），46（关联索引查询），42（归档回读），03/06/09/12/15（各层存储读取）
被依赖模块: ECC认知层（MemoryBus查询入口），20（检索命中触发复用计数），43（访问热度统计来源），02（检索漏斗范围）
"""

from typing import Dict, List, Optional, Any, Tuple
from dataclasses import dataclass, field
from enum import Enum
import time


# ==================== 枚举定义 ====================

class MatchStrategy(Enum):
    """匹配策略"""
    EXACT = "exact"
    SEMANTIC = "semantic"
    HYBRID = "hybrid"


class QueryStatus(Enum):
    """查询状态"""
    SUCCESS = "success"
    PARTIAL = "partial"
    TIMEOUT = "timeout"
    EMPTY = "empty"
    ERROR = "error"


# ==================== 数据结构 ====================

@dataclass
class QueryConditions:
    """查询条件组合"""
    semantic_query: Optional[str] = None          # 语义描述文本
    scene_tags: Optional[List[str]] = None        # 场景标签列表
    time_range: Optional[Tuple[float, float]] = None  # 时间范围 (start, end)
    funnel_ids: Optional[List[str]] = None        # 限定漏斗范围
    layers: Optional[List[str]] = None            # 限定记忆层级 L1-L5
    importance_range: Optional[Tuple[float, float]] = None  # 重要度范围 (min, max)
    event_types: Optional[List[str]] = None       # 事件类型过滤
    safety_labels: Optional[List[str]] = None     # 安全标签过滤
    mem_ids: Optional[List[str]] = None           # 指定MemID列表


@dataclass
class QueryRequest:
    """记忆查询请求（来自MemoryBus）"""
    request_id: str
    conditions: QueryConditions
    match_strategy: MatchStrategy = MatchStrategy.HYBRID
    max_results: int = 20
    min_confidence: float = 0.3
    include_archived: bool = False
    timestamp: float = field(default_factory=time.time)


@dataclass
class QueryResultItem:
    """单条查询结果"""
    mem_id: str
    item_data: Dict[str, Any] = field(default_factory=dict)
    match_score: float = 0.0           # 匹配分数
    source_layer: str = "L1"           # 来源层级
    is_archived: bool = False          # 是否已归档
    archive_decompress_time_ms: float = 0.0  # 归档解压耗时


@dataclass
class QueryResponse:
    """查询响应（返回给MemoryBus）"""
    request_id: str
    results: List[QueryResultItem] = field(default_factory=list)
    total_matches: int = 0
    status: QueryStatus = QueryStatus.EMPTY
    query_time_ms: float = 0.0
    search_level_reached: int = 0       # 搜索深达的级别（0-5）
    message: str = ""


@dataclass
class RetrievalHitNotification:
    """检索命中通知（推送给20号模块）"""
    mem_id: str
    hit_time: float
    query_type: str


@dataclass
class CacheWarmupSuggestion:
    """缓存预热建议（推送给45号模块）"""
    mem_ids: List[str]
    reason: str = "frequent_search_miss"
    timestamp: float = field(default_factory=time.time)


# ==================== 主类定义 ====================

class Mem_Retrieve_Unit:
    """
    条件化记忆检索查询单元
    
    负责:
    1. 接收来自MemoryBus的查询请求
    2. 执行五级分级检索:
       第一级: 热点缓存查询 (45号)
       第二级: 关联索引查询 (46号)
       第三级: L2热度匹配查询 (08号)
       第四级: 分层逐层检索 (03/06/09/12/15号)
       第五级: 归档回读查询 (42号)
    3. 结果合并、去重、排序、截断
    4. 通知20号更新复用计数
    5. 周期性分析生成缓存预热建议
    """
    
    # 最大返回结果钳位范围
    MIN_RESULTS = 1
    MAX_RESULTS = 1000
    
    # 查询频率限流（次/秒）
    MAX_QUERIES_PER_SECOND = 100
    
    # 归档回读超时（秒）
    ARCHIVE_RETRIEVE_TIMEOUT = 5.0
    
    def __init__(self):
        self.module_id = "44"
        self.module_name = "Mem_Retrieve_Unit"
        
        # 最近查询时间戳（用于限流）
        self._recent_query_times: List[float] = []
        
        # 高频未命中记录（用于缓存预热分析）
        self._frequent_misses: Dict[str, int] = {}
        
        # 统计
        self._total_queries = 0
        self._total_hits = 0
        self._total_misses = 0
        
        print(f"[{self.module_id}] 条件化记忆检索查询单元初始化完成")
    
    # ==================== 查询入口 ====================
    
    def retrieve(self, request: QueryRequest) -> QueryResponse:
        """
        执行记忆检索（主入口）
        
        Args:
            request: 查询请求
            
        Returns:
            查询响应
        """
        start_time = time.time()
        self._total_queries += 1
        
        # 限流检查
        if not self._check_rate_limit():
            return QueryResponse(
                request_id=request.request_id,
                status=QueryStatus.ERROR,
                message="查询频率过高，请稍后重试"
            )
        
        # 参数校验与钳位
        request = self._sanitize_request(request)
        
        # 收集所有层级的匹配结果
        all_results: Dict[str, QueryResultItem] = {}
        search_level = 0
        
        # 第一级: 热点缓存查询 (模拟45号)
        cache_results = self._query_hot_cache(request)
        if cache_results:
            search_level = 1
            for item in cache_results:
                all_results[item.mem_id] = item
        
        # 第二级: 关联索引查询 (模拟46号)
        if request.conditions.mem_ids:
            related_results = self._query_relation_index(request.conditions.mem_ids)
            for item in related_results:
                if item.mem_id not in all_results:
                    all_results[item.mem_id] = item
            if related_results:
                search_level = max(search_level, 2)
        
        # 第三级: L2热度匹配查询 (模拟08号)
        if request.match_strategy in (MatchStrategy.SEMANTIC, MatchStrategy.HYBRID):
            semantic_results = self._query_semantic_match(request)
            for item in semantic_results:
                if item.mem_id not in all_results:
                    all_results[item.mem_id] = item
            if semantic_results:
                search_level = max(search_level, 3)
        
        # 第四级: 分层逐层检索 (模拟各层存储)
        layer_results = self._query_layers(request)
        for item in layer_results:
            if item.mem_id not in all_results:
                all_results[item.mem_id] = item
        if layer_results:
            search_level = max(search_level, 4)
        
        # 第五级: 归档回读查询 (模拟42号)
        if request.include_archived:
            archive_results = self._query_archives(request)
            for item in archive_results:
                if item.mem_id not in all_results:
                    all_results[item.mem_id] = item
            if archive_results:
                search_level = max(search_level, 5)
        
        # 结果去重排序截断
        sorted_results = self._sort_and_truncate(
            list(all_results.values()), request.max_results
        )
        
        total_matches = len(all_results)
        
        if total_matches > 0:
            self._total_hits += 1
            # 通知20号更新被命中条目的复用计数
            for item in sorted_results:
                self._notify_repeat_count(item.mem_id, request.match_strategy.value)
        else:
            self._total_misses += 1
            # 记录高频未命中（用于缓存预热分析）
            self._record_miss(request)
        
        elapsed_ms = (time.time() - start_time) * 1000
        
        # 确定状态
        if total_matches == 0:
            status = QueryStatus.EMPTY
        elif search_level >= 4:
            status = QueryStatus.SUCCESS
        else:
            status = QueryStatus.PARTIAL
        
        response = QueryResponse(
            request_id=request.request_id,
            results=sorted_results,
            total_matches=total_matches,
            status=status,
            query_time_ms=elapsed_ms,
            search_level_reached=search_level,
            message=f"查询完成: {total_matches}条匹配, 搜索深度{search_level}级"
        )
        
        print(f"[{self.module_id}] 查询完成: {total_matches}条匹配, "
              f"耗时{elapsed_ms:.1f}ms, 深度{search_level}级")
        
        return response
    
    # ==================== 五级检索 ====================
    
    def _query_hot_cache(self, request: QueryRequest) -> List[QueryResultItem]:
        """第一级: 热点缓存查询（模拟45号）"""
        # 生产环境: 调用45号模块的缓存查询接口
        return []
    
    def _query_relation_index(self, mem_ids: List[str]) -> List[QueryResultItem]:
        """第二级: 关联索引查询（模拟46号）"""
        # 生产环境: 调用46号模块的关联查询接口
        return []
    
    def _query_semantic_match(self, request: QueryRequest) -> List[QueryResultItem]:
        """第三级: L2热度匹配查询（模拟08号）"""
        # 生产环境: 调用08号模块的语义匹配接口
        return []
    
    def _query_layers(self, request: QueryRequest) -> List[QueryResultItem]:
        """
        第四级: 分层逐层检索
        
        按 L5→L4→L3→L2→L1 顺序检索各层存储
        """
        layers_to_search = request.conditions.layers or ["L5", "L4", "L3", "L2", "L1"]
        results = []
        remaining = request.max_results
        
        for layer in layers_to_search:
            if remaining <= 0:
                break
            # 模拟从各层存储模块检索
            layer_results = self._search_layer(layer, request.conditions, remaining)
            results.extend(layer_results)
            remaining -= len(layer_results)
        
        return results
    
    def _search_layer(
        self, layer: str, conditions: QueryConditions, limit: int
    ) -> List[QueryResultItem]:
        """模拟单层检索"""
        # 生产环境: 调用对应层级的存储模块检索接口
        return []
    
    def _query_archives(self, request: QueryRequest) -> List[QueryResultItem]:
        """第五级: 归档回读查询（模拟42号）"""
        # 生产环境: 调用42号模块的归档检索接口
        return []
    
    # ==================== 结果处理 ====================
    
    def _sort_and_truncate(
        self, results: List[QueryResultItem], max_results: int
    ) -> List[QueryResultItem]:
        """
        结果排序与截断
        
        排序优先级: 匹配分数降序 → 层级降序(L5>L4>L3>L2>L1) → 重要度降序
        """
        layer_priority = {"L5": 5, "L4": 4, "L3": 3, "L2": 2, "L1": 1}
        
        def sort_key(item: QueryResultItem):
            importance = item.item_data.get("importance", 0.0)
            layer_score = layer_priority.get(item.source_layer, 0)
            return (item.match_score, layer_score, importance)
        
        results.sort(key=sort_key, reverse=True)
        return results[:max_results]
    
    # ==================== 复用计数通知 ====================
    
    def _notify_repeat_count(self, mem_id: str, query_type: str) -> None:
        """通知20号模块更新复用计数"""
        notification = RetrievalHitNotification(
            mem_id=mem_id,
            hit_time=time.time(),
            query_type=query_type
        )
        # 生产环境: 通过总线发送通知至20号模块
        print(f"[{self.module_id}] 检索命中: {mem_id}")
    
    # ==================== 缓存预热分析 ====================
    
    def _record_miss(self, request: QueryRequest) -> None:
        """记录未命中的查询关键词（用于缓存预热分析）"""
        semantic = request.conditions.semantic_query
        if semantic:
            key = semantic[:50]  # 使用前50字符作为键
            self._frequent_misses[key] = self._frequent_misses.get(key, 0) + 1
    
    def generate_cache_warmup_suggestions(self, threshold: int = 3) -> Optional[CacheWarmupSuggestion]:
        """
        生成缓存预热建议
        
        Args:
            threshold: 未命中次数阈值
            
        Returns:
            预热建议（高频未命中超过阈值时）
        """
        frequent = [
            key for key, count in self._frequent_misses.items()
            if count >= threshold
        ]
        if not frequent:
            return None
        
        # 清空已记录的高频未命中
        for key in frequent:
            del self._frequent_misses[key]
        
        return CacheWarmupSuggestion(
            mem_ids=frequent[:50],
            reason="frequent_search_miss"
        )
    
    # ==================== 参数校验与限流 ====================
    
    def _sanitize_request(self, request: QueryRequest) -> QueryRequest:
        """参数校验与钳位"""
        # MaxResults钳位
        if request.max_results < self.MIN_RESULTS:
            request.max_results = self.MIN_RESULTS
        elif request.max_results > self.MAX_RESULTS:
            request.max_results = self.MAX_RESULTS
        
        # min_confidence钳位
        request.min_confidence = max(0.0, min(1.0, request.min_confidence))
        
        return request
    
    def _check_rate_limit(self) -> bool:
        """限流检查"""
        now = time.time()
        # 清理1秒前的记录
        self._recent_query_times = [
            t for t in self._recent_query_times
            if now - t < 1.0
        ]
        
        if len(self._recent_query_times) >= self.MAX_QUERIES_PER_SECOND:
            return False
        
        self._recent_query_times.append(now)
        return True
    
    # ==================== 状态查询 ====================
    
    def get_statistics(self) -> Dict[str, Any]:
        """获取统计信息"""
        return {
            "total_queries": self._total_queries,
            "total_hits": self._total_hits,
            "total_misses": self._total_misses,
            "miss_rate": self._total_misses / max(1, self._total_queries),
            "frequent_miss_count": len(self._frequent_misses),
        }


# ==================== 单元测试 ====================

if __name__ == "__main__":
    print("=" * 60)
    print("模块 44 - Mem_Retrieve_Unit 单元测试")
    print("=" * 60)
    
    passed = 0
    failed = 0
    
    # TC44-01: 正常查询（返回空结果）
    print("\n[TC44-01] 语义查询, 无匹配")
    try:
        unit = Mem_Retrieve_Unit()
        conditions = QueryConditions(semantic_query="用户喜欢室温多少度")
        request = QueryRequest(
            request_id="req_001",
            conditions=conditions,
            match_strategy=MatchStrategy.SEMANTIC
        )
        response = unit.retrieve(request)
        assert response.status in (QueryStatus.EMPTY, QueryStatus.PARTIAL, QueryStatus.SUCCESS), f"状态异常: {response.status.value}"
        # 当前模拟实现返回空，所以是EMPTY
        print(f"   状态: {response.status.value}, 匹配: {response.total_matches}")
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC44-02: 精确查询
    print("\n[TC44-02] 精确查询: 指定层级和漏斗")
    try:
        unit = Mem_Retrieve_Unit()
        conditions = QueryConditions(
            funnel_ids=["funnel_001"],
            layers=["L5"],
            event_types=["重要交互"]
        )
        request = QueryRequest(
            request_id="req_002",
            conditions=conditions,
            match_strategy=MatchStrategy.EXACT
        )
        response = unit.retrieve(request)
        assert response.status in (QueryStatus.EMPTY, QueryStatus.SUCCESS), f"状态异常: {response.status.value}"
        print(f"   深度: {response.search_level_reached}")
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC44-03: MaxResults钳位
    print("\n[TC44-03] MaxResults=2000 → 钳位至1000")
    try:
        unit = Mem_Retrieve_Unit()
        conditions = QueryConditions()
        request = QueryRequest(
            request_id="req_003",
            conditions=conditions,
            max_results=2000
        )
        sanitized = unit._sanitize_request(request)
        assert sanitized.max_results == 1000, f"应钳位至1000, 实际={sanitized.max_results}"
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC44-04: 查询条件为空
    print("\n[TC44-04] 空查询条件 — 应正常返回")
    try:
        unit = Mem_Retrieve_Unit()
        conditions = QueryConditions()
        request = QueryRequest(request_id="req_004", conditions=conditions)
        response = unit.retrieve(request)
        assert response.status in (QueryStatus.EMPTY, QueryStatus.SUCCESS), f"状态异常: {response.status.value}"
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC44-05: 缓存预热建议
    print("\n[TC44-05] 高频未命中生成预热建议")
    try:
        unit = Mem_Retrieve_Unit()
        # 模拟多次未命中
        for _ in range(5):
            unit._record_miss(QueryRequest(
                request_id="x",
                conditions=QueryConditions(semantic_query="用户偏好温度")
            ))
        suggestion = unit.generate_cache_warmup_suggestions(threshold=3)
        assert suggestion is not None, "应有预热建议"
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC44-06: 限流
    print("\n[TC44-06] 超过100次/秒 → 限流")
    try:
        unit = Mem_Retrieve_Unit()
        # 模拟100次查询在1秒内
        unit._recent_query_times = [time.time()] * 100
        assert not unit._check_rate_limit(), "应触发限流"
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    print(f"\n测试结果: {passed} PASS, {failed} FAIL")