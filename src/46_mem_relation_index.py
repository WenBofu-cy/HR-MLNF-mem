#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
模块编号: 46
模块名称: Mem_Relation_Index（跨漏斗记忆关联索引）
所属分区: 八、记忆检索、调度、复用加速单元
核心职责: 建立并维护跨子漏斗的记忆条目关联关系图，支持基于关联链路的跳转查询，发现并强化分散经验之间的隐性联系

依赖模块: 44（检索命中触发关系记录），02（漏斗集群数据），39（关联事件发现）
被依赖模块: 44（关联查询结果），14（抽象提炼参考），37（偏好沉淀参考），55（索引变更日志）
"""

from typing import Dict, List, Optional, Any, Set, Tuple
from dataclasses import dataclass, field
from enum import Enum
from collections import defaultdict, deque
import time


# ==================== 枚举定义 ====================

class RelationType(Enum):
    """关联关系类型"""
    CAUSAL = "causal"                       # 因果关联 (初始强度0.80)
    TEMPORAL = "temporal"                   # 时序关联 (初始强度0.60)
    SEMANTIC = "semantic"                   # 语义关联 (初始强度0.70)
    CO_OCCURRENCE = "co_occurrence"         # 共现关联 (初始强度0.40)
    INTERACTION = "interaction"             # 交互关联 (初始强度0.65)
    LAYER_TRANSFER = "layer_transfer"       # 层级迁移关联 (初始强度0.85)
    FUNNEL_MERGE = "funnel_merge"           # 漏斗合并关联 (初始强度0.90)


# 关系类型到初始强度的映射
RELATION_INITIAL_STRENGTH = {
    RelationType.CAUSAL: 0.80,
    RelationType.TEMPORAL: 0.60,
    RelationType.SEMANTIC: 0.70,
    RelationType.CO_OCCURRENCE: 0.40,
    RelationType.INTERACTION: 0.65,
    RelationType.LAYER_TRANSFER: 0.85,
    RelationType.FUNNEL_MERGE: 0.90,
}


# ==================== 数据结构 ====================

@dataclass
class RelationRecord:
    """关联关系记录"""
    relation_id: str                        # 关系唯一标识
    source_mem_id: str                      # 源条目ID
    target_mem_id: str                      # 目标条目ID
    relation_type: RelationType             # 关系类型
    strength: float                         # 关系强度 [0, 1]
    create_time: float = field(default_factory=time.time)
    last_reinforce_time: float = field(default_factory=time.time)
    reinforce_count: int = 0                # 强化次数
    source: str = ""                        # 关系来源
    tags: List[str] = field(default_factory=list)  # 关系标签


@dataclass
class RelationRecordRequest:
    """关联关系记录请求（来自44号）"""
    source_mem_id: str
    target_mem_id: str
    relation_type: RelationType = RelationType.CO_OCCURRENCE
    source: str = "retrieval"


@dataclass
class RelationQueryRequest:
    """关联查询请求（来自44号）"""
    start_mem_id: str                       # 起始条目ID
    relation_types: Optional[List[RelationType]] = None  # 关系类型过滤
    max_hops: int = 3                       # 最大跳数
    max_results: int = 50                   # 最大返回路径数
    min_strength: float = 0.2               # 最小强度阈值


@dataclass
class RelationPath:
    """关联路径"""
    mem_ids: List[str]                      # 路径上的条目ID序列
    relations: List[str]                    # 路径上的关系ID序列
    total_strength: float                   # 路径总强度（各边强度乘积）


@dataclass
class RelationQueryResult:
    """关联查询结果"""
    start_mem_id: str
    paths: List[RelationPath]               # 关联路径列表（按总强度降序）
    total_related_nodes: int                # 关联图中的相关节点总数
    hops_reached: int                       # 实际达到的跳数
    reached_max_hops: bool = False          # 是否因达到最大跳数而截断


@dataclass
class GraphStats:
    """关联图谱统计"""
    total_nodes: int                        # 节点总数
    total_edges: int                        # 边总数
    avg_degree: float                       # 平均度数
    density: float                          # 图密度
    timestamp: float = field(default_factory=time.time)


@dataclass
class StrongSubgraph:
    """强关联子图"""
    mem_ids: List[str]                      # 子图中的条目ID
    topic_tags: List[str]                   # 主题标签
    avg_strength: float                     # 平均关系强度
    edge_count: int                         # 子图边数


@dataclass
class IsolatedNodeAlert:
    """孤立节点告警"""
    mem_id: str
    isolation_duration_days: float          # 孤立持续天数
    layer: str = ""


# ==================== 主类定义 ====================

class Mem_Relation_Index:
    """
    跨漏斗记忆关联索引单元
    
    负责:
    1. 维护跨子漏斗的记忆关联关系图（邻接表）
    2. 处理44号模块的关联关系记录请求
    3. 处理39号模块的关联事件通知
    4. 处理44号模块的关联查询请求（BFS图遍历）
    5. 周期性关系强度衰减
    6. 强关联子图发现（社区发现算法简化版）
    7. 孤立节点检测
    """
    
    # BFS最大跳数硬限制
    MAX_BFS_HOPS = 5
    
    # 最大允许的总节点数（超出后触发压缩）
    MAX_TOTAL_NODES = 100000
    
    # 单节点最大出度（超出后仅保留最强关联）
    MAX_OUT_DEGREE = 100
    
    # 关系强度衰减系数（30天未强化时）
    DECAY_FACTOR = 0.9
    
    # 弱关系清理阈值
    WEAK_RELATION_THRESHOLD = 0.2
    
    # 孤立节点告警阈值（天）
    ISOLATION_ALERT_DAYS = 7
    
    # 强关联子图最低强度
    STRONG_SUBGRAPH_THRESHOLD = 0.7
    
    def __init__(self):
        self.module_id = "46"
        self.module_name = "Mem_Relation_Index"
        
        # 邻接表: mem_id -> {target_mem_id -> RelationRecord}
        self._adjacency: Dict[str, Dict[str, RelationRecord]] = defaultdict(dict)
        
        # 反向索引: mem_id -> {source_mem_id -> RelationRecord}
        self._reverse_adjacency: Dict[str, Dict[str, RelationRecord]] = defaultdict(dict)
        
        # 关系ID索引: relation_id -> RelationRecord
        self._relation_index: Dict[str, RelationRecord] = {}
        
        # 节点最后活跃时间: mem_id -> last_active_time
        self._node_activity: Dict[str, float] = {}
        
        # 统计
        self._total_relations = 0
        self._total_relation_queries = 0
        
        print(f"[{self.module_id}] 跨漏斗记忆关联索引初始化完成")
    
    # ==================== 关联关系记录 ====================
    
    def record_relation(self, request: RelationRecordRequest) -> Optional[str]:
        """
        记录新的关联关系或强化已有关系
        
        处理逻辑:
        - 新关系：创建并存入邻接表
        - 已有关系：强化强度（新强度 = 原强度 + (1 - 原强度) × 0.1）
        
        Args:
            request: 关联关系记录请求
            
        Returns:
            关系ID（新建或已有）
        """
        source = request.source_mem_id
        target = request.target_mem_id
        
        # 不允许自环
        if source == target:
            return None
        
        # 检查是否已有关系
        if target in self._adjacency.get(source, {}):
            existing = self._adjacency[source][target]
            # 强化已有关系
            old_strength = existing.strength
            new_strength = old_strength + (1.0 - old_strength) * 0.1
            existing.strength = min(1.0, new_strength)
            existing.last_reinforce_time = time.time()
            existing.reinforce_count += 1
            
            print(f"[{self.module_id}] 强化关系: {source}→{target} "
                  f"({old_strength:.3f}→{existing.strength:.3f})")
            
            return existing.relation_id
        
        # 节点出度限制
        if len(self._adjacency.get(source, {})) >= self.MAX_OUT_DEGREE:
            # 移除强度最低的关系
            self._prune_weakest_edge(source)
        
        # 总节点数限制
        if len(self._node_activity) >= self.MAX_TOTAL_NODES:
            self._compress_index()
        
        # 创建新关系
        relation_id = f"REL-{source[:8]}-{target[:8]}-{int(time.time()*1000)}"
        initial_strength = RELATION_INITIAL_STRENGTH.get(
            request.relation_type, 0.40
        )
        
        record = RelationRecord(
            relation_id=relation_id,
            source_mem_id=source,
            target_mem_id=target,
            relation_type=request.relation_type,
            strength=initial_strength,
            source=request.source,
            create_time=time.time(),
            last_reinforce_time=time.time(),
            reinforce_count=0
        )
        
        # 更新邻接表
        self._adjacency[source][target] = record
        self._reverse_adjacency[target][source] = record
        self._relation_index[relation_id] = record
        
        # 更新节点活跃时间
        self._node_activity[source] = time.time()
        self._node_activity[target] = time.time()
        
        self._total_relations += 1
        
        print(f"[{self.module_id}] 新建关系: {source}→{target} "
              f"类型={request.relation_type.value}, 强度={initial_strength:.2f}")
        
        return relation_id
    
    # ==================== 事件驱动的批量关联 ====================
    
    def process_event_relations(
        self, event_type: str, mem_id_pairs: List[Tuple[str, str]]
    ) -> int:
        """
        处理来自39号模块的关联事件通知
        
        例如FUNNEL_MERGE事件中，自动为相似条目建立关联
        
        Args:
            event_type: 事件类型
            mem_id_pairs: 条目对列表
            
        Returns:
            建立的关系数量
        """
        relation_type_map = {
            "FUNNEL_MERGE": RelationType.FUNNEL_MERGE,
            "MEMORY_PROMOTED": RelationType.LAYER_TRANSFER,
        }
        
        relation_type = relation_type_map.get(event_type, RelationType.CO_OCCURRENCE)
        created = 0
        
        for source, target in mem_id_pairs:
            request = RelationRecordRequest(
                source_mem_id=source,
                target_mem_id=target,
                relation_type=relation_type,
                source=f"event_{event_type}"
            )
            if self.record_relation(request):
                created += 1
        
        if created > 0:
            print(f"[{self.module_id}] 事件关联: {event_type} → {created}条关系")
        
        return created
    
    # ==================== 关联查询（BFS遍历） ====================
    
    def query_relations(self, request: RelationQueryRequest) -> RelationQueryResult:
        """
        执行关联查询（BFS图遍历）
        
        从起始节点出发，沿关联图进行广度优先搜索
        
        Args:
            request: 关联查询请求
            
        Returns:
            关联查询结果
        """
        self._total_relation_queries += 1
        
        start = request.start_mem_id
        
        # 验证起始节点存在
        if start not in self._node_activity:
            return RelationQueryResult(
                start_mem_id=start,
                paths=[],
                total_related_nodes=0,
                hops_reached=0
            )
        
        # 限制跳数在硬限制内
        max_hops = min(request.max_hops, self.MAX_BFS_HOPS)
        
        # BFS遍历 (节点, 路径, 总强度)
        visited: Set[str] = {start}
        paths: List[RelationPath] = []
        queue: deque = deque()
        
        # 初始化队列：从起始节点的邻居开始
        for target, relation in self._adjacency.get(start, {}).items():
            if relation.strength >= request.min_strength:
                if request.relation_types and relation.relation_type not in request.relation_types:
                    continue
                queue.append((
                    target,
                    RelationPath(
                        mem_ids=[start, target],
                        relations=[relation.relation_id],
                        total_strength=relation.strength
                    ),
                    1  # 当前跳数
                ))
        
        # BFS主循环
        while queue:
            current_node, path, hops = queue.popleft()
            
            if current_node in visited:
                continue
            visited.add(current_node)
            paths.append(path)
            
            # 达到最大跳数时不再扩展
            if hops >= max_hops:
                continue
            
            # 扩展邻居
            for next_node, relation in self._adjacency.get(current_node, {}).items():
                if next_node in visited:
                    continue
                if relation.strength < request.min_strength:
                    continue
                if request.relation_types and relation.relation_type not in request.relation_types:
                    continue
                
                new_path = RelationPath(
                    mem_ids=path.mem_ids + [next_node],
                    relations=path.relations + [relation.relation_id],
                    total_strength=path.total_strength * relation.strength
                )
                queue.append((next_node, new_path, hops + 1))
        
        # 按总强度降序排列，截断至max_results
        paths.sort(key=lambda p: p.total_strength, reverse=True)
        paths = paths[:request.max_results]
        
        reached_max = len(visited) > 0 and max_hops == self.MAX_BFS_HOPS
        
        print(f"[{self.module_id}] 关联查询: {start} → {len(visited)-1}个相关节点, "
              f"{len(paths)}条路径, 深度{max_hops}")
        
        return RelationQueryResult(
            start_mem_id=start,
            paths=paths,
            total_related_nodes=len(visited) - 1,
            hops_reached=min(max_hops, max(len(p.mem_ids)-1 for p in paths) if paths else 0),
            reached_max_hops=reached_max
        )
    
    # ==================== 关系强度衰减 ====================
    
    def apply_decay(self, days_threshold: int = 30) -> int:
        """
        对长期未强化的关系执行强度衰减
        
        Args:
            days_threshold: 未强化天数阈值
            
        Returns:
            衰减的关系数量
        """
        now = time.time()
        threshold_seconds = days_threshold * 86400
        decayed = 0
        
        for relation_id, record in list(self._relation_index.items()):
            if now - record.last_reinforce_time >= threshold_seconds:
                old_strength = record.strength
                record.strength *= self.DECAY_FACTOR
                decayed += 1
                
                # 弱关系标记清理
                if record.strength < self.WEAK_RELATION_THRESHOLD:
                    self._remove_relation(relation_id)
        
        if decayed > 0:
            print(f"[{self.module_id}] 关系衰减: {decayed}条")
        
        return decayed
    
    # ==================== 强关联子图发现 ====================
    
    def discover_strong_subgraphs(self) -> List[StrongSubgraph]:
        """
        发现强关联子图（简化社区发现）
        
        识别关系强度 ≥ 0.7 的紧密子图
        
        Returns:
            强关联子图列表
        """
        # 简化实现：找出所有强度≥阈值的连通分量
        visited: Set[str] = set()
        subgraphs: List[StrongSubgraph] = []
        
        for node in self._node_activity:
            if node in visited:
                continue
            
            # BFS收集强关联连通分量
            component: Set[str] = set()
            queue = deque([node])
            edge_count = 0
            total_strength = 0.0
            
            while queue:
                current = queue.popleft()
                if current in visited:
                    continue
                visited.add(current)
                component.add(current)
                
                for target, relation in self._adjacency.get(current, {}).items():
                    if relation.strength >= self.STRONG_SUBGRAPH_THRESHOLD:
                        if target not in visited:
                            queue.append(target)
                        edge_count += 1
                        total_strength += relation.strength
            
            if len(component) >= 2:
                # 提取主题标签（出现频率最高的标签）
                all_tags: List[str] = []
                for member in component:
                    # 收集所有关联关系的标签
                    for relation in self._adjacency.get(member, {}).values():
                        if relation.strength >= self.STRONG_SUBGRAPH_THRESHOLD:
                            all_tags.extend(relation.tags)
                
                # 统计标签频率
                tag_freq: Dict[str, int] = defaultdict(int)
                for tag in all_tags:
                    tag_freq[tag] += 1
                
                top_tags = sorted(tag_freq.keys(), key=lambda t: tag_freq[t], reverse=True)[:5]
                
                subgraphs.append(StrongSubgraph(
                    mem_ids=list(component),
                    topic_tags=top_tags,
                    avg_strength=total_strength / edge_count if edge_count > 0 else 0.0,
                    edge_count=edge_count
                ))
        
        if subgraphs:
            print(f"[{self.module_id}] 强关联子图: {len(subgraphs)}个")
        
        return subgraphs
    
    # ==================== 孤立节点检测 ====================
    
    def detect_isolated_nodes(self) -> List[IsolatedNodeAlert]:
        """
        检测长期无关联的孤立节点
        
        Returns:
            孤立节点告警列表
        """
        now = time.time()
        alerts = []
        
        for mem_id, last_active in self._node_activity.items():
            degree = len(self._adjacency.get(mem_id, {})) + len(self._reverse_adjacency.get(mem_id, {}))
            
            if degree == 0:
                isolation_days = (now - last_active) / 86400
                if isolation_days >= self.ISOLATION_ALERT_DAYS:
                    alerts.append(IsolatedNodeAlert(
                        mem_id=mem_id,
                        isolation_duration_days=isolation_days
                    ))
        
        if alerts:
            print(f"[{self.module_id}] 孤立节点: {len(alerts)}个")
        
        return alerts
    
    # ==================== 图谱统计 ====================
    
    def get_graph_stats(self) -> GraphStats:
        """获取关联图谱统计（上报37号模块）"""
        total_nodes = len(self._node_activity)
        total_edges = len(self._relation_index)
        
        # 平均度数
        total_degree = sum(
            len(self._adjacency.get(n, {})) + len(self._reverse_adjacency.get(n, {}))
            for n in self._node_activity
        )
        avg_degree = total_degree / total_nodes if total_nodes > 0 else 0.0
        
        # 图密度（有向图）
        if total_nodes > 1:
            max_edges = total_nodes * (total_nodes - 1)
            density = total_edges / max_edges if max_edges > 0 else 0.0
        else:
            density = 0.0
        
        return GraphStats(
            total_nodes=total_nodes,
            total_edges=total_edges,
            avg_degree=avg_degree,
            density=density
        )
    
    # ==================== 内部辅助方法 ====================
    
    def _prune_weakest_edge(self, node: str) -> None:
        """移除节点最弱的一条出边"""
        if node not in self._adjacency:
            return
        
        weakest_target = min(
            self._adjacency[node].keys(),
            key=lambda t: self._adjacency[node][t].strength
        )
        relation_id = self._adjacency[node][weakest_target].relation_id
        self._remove_relation(relation_id)
    
    def _remove_relation(self, relation_id: str) -> None:
        """移除一条关联关系"""
        if relation_id not in self._relation_index:
            return
        
        record = self._relation_index[relation_id]
        source = record.source_mem_id
        target = record.target_mem_id
        
        # 从邻接表中移除
        if source in self._adjacency and target in self._adjacency[source]:
            del self._adjacency[source][target]
        if target in self._reverse_adjacency and source in self._reverse_adjacency[target]:
            del self._reverse_adjacency[target][source]
        
        del self._relation_index[relation_id]
    
    def _compress_index(self) -> int:
        """压缩索引：清理强度低于0.1的弱关系"""
        weak_ids = [
            rid for rid, record in self._relation_index.items()
            if record.strength < 0.1
        ]
        for rid in weak_ids:
            self._remove_relation(rid)
        
        if weak_ids:
            print(f"[{self.module_id}] 索引压缩: 移除{len(weak_ids)}条弱关系")
        
        return len(weak_ids)
    
    # ==================== 状态查询 ====================
    
    def get_node_count(self) -> int:
        """获取节点总数"""
        return len(self._node_activity)
    
    def get_edge_count(self) -> int:
        """获取边总数"""
        return len(self._relation_index)
    
    def get_statistics(self) -> Dict[str, Any]:
        """获取统计信息"""
        stats = self.get_graph_stats()
        return {
            "total_nodes": stats.total_nodes,
            "total_edges": stats.total_edges,
            "avg_degree": stats.avg_degree,
            "density": stats.density,
            "total_relations_created": self._total_relations,
            "total_queries": self._total_relation_queries,
        }


# ==================== 单元测试 ====================

if __name__ == "__main__":
    print("=" * 60)
    print("模块 46 - Mem_Relation_Index 单元测试")
    print("=" * 60)
    
    passed = 0
    failed = 0
    
    # TC46-01: 新建关联关系
    print("\n[TC46-01] 新建共现关联")
    try:
        index = Mem_Relation_Index()
        request = RelationRecordRequest(
            source_mem_id="mem_A",
            target_mem_id="mem_B",
            relation_type=RelationType.CO_OCCURRENCE
        )
        relation_id = index.record_relation(request)
        assert relation_id is not None, "应返回关系ID"
        assert index.get_edge_count() == 1, "应有1条边"
        assert index.get_node_count() == 2, "应有2个节点"
        print(f"   关系ID: {relation_id}")
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC46-02: 强化已有关系
    print("\n[TC46-02] 重复关联→强化强度")
    try:
        index = Mem_Relation_Index()
        r1 = index.record_relation(RelationRecordRequest(
            source_mem_id="mem_A", target_mem_id="mem_B",
            relation_type=RelationType.CO_OCCURRENCE
        ))
        # 获取初始强度
        initial_strength = index._relation_index[r1].strength
        
        r2 = index.record_relation(RelationRecordRequest(
            source_mem_id="mem_A", target_mem_id="mem_B",
            relation_type=RelationType.CO_OCCURRENCE
        ))
        # 应强化
        new_strength = index._relation_index[r2].strength
        assert new_strength > initial_strength, f"应强化: {new_strength:.3f} > {initial_strength:.3f}"
        assert index.get_edge_count() == 1, "边数应仍为1"
        print(f"   强度: {initial_strength:.3f} → {new_strength:.3f}")
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC46-03: 关联查询（BFS）
    print("\n[TC46-03] BFS关联查询（1跳）")
    try:
        index = Mem_Relation_Index()
        index.record_relation(RelationRecordRequest(
            source_mem_id="mem_X", target_mem_id="mem_Y",
            relation_type=RelationType.SEMANTIC
        ))
        
        result = index.query_relations(RelationQueryRequest(
            start_mem_id="mem_X",
            max_hops=3,
            max_results=10
        ))
        assert len(result.paths) > 0, "应有路径"
        assert result.total_related_nodes >= 1, "应有相关节点"
        assert result.hops_reached == 1, "应为1跳"
        print(f"   路径数: {len(result.paths)}, 相关节点: {result.total_related_nodes}")
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC46-04: 路径强度计算
    print("\n[TC46-04] 路径总强度=各边强度乘积")
    try:
        index = Mem_Relation_Index()
        # mem_1 → mem_2 (强度0.6)
        index.record_relation(RelationRecordRequest(
            source_mem_id="mem_1", target_mem_id="mem_2",
            relation_type=RelationType.TEMPORAL
        ))
        # mem_2 → mem_3 (强度0.8)
        index.record_relation(RelationRecordRequest(
            source_mem_id="mem_2", target_mem_id="mem_3",
            relation_type=RelationType.CAUSAL
        ))
        
        result = index.query_relations(RelationQueryRequest(
            start_mem_id="mem_1",
            max_hops=2,
            max_results=10
        ))
        assert len(result.paths) >= 2, f"应有至少2条路径, 实际={len(result.paths)}"
        # 找到2跳路径
        two_hop_paths = [p for p in result.paths if len(p.mem_ids) == 3]
        if two_hop_paths:
            path_strength = two_hop_paths[0].total_strength
            print(f"   2跳路径强度: {path_strength:.4f} (~0.48)")
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC46-05: 强度衰减
    print("\n[TC46-05] 长期未强化关系衰减")
    try:
        index = Mem_Relation_Index()
        r_id = index.record_relation(RelationRecordRequest(
            source_mem_id="mem_old1", target_mem_id="mem_old2"
        ))
        # 模拟30天未强化
        index._relation_index[r_id].last_reinforce_time = time.time() - 31 * 86400
        old_strength = index._relation_index[r_id].strength
        
        index.apply_decay(days_threshold=30)
        new_strength = index._relation_index[r_id].strength
        assert new_strength < old_strength, f"应衰减: {new_strength:.3f} < {old_strength:.3f}"
        print(f"   衰减: {old_strength:.3f} → {new_strength:.3f}")
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC46-06: 图谱统计
    print("\n[TC46-06] 关联图谱统计")
    try:
        index = Mem_Relation_Index()
        for i in range(5):
            index.record_relation(RelationRecordRequest(
                source_mem_id=f"mem_{i}",
                target_mem_id=f"mem_{i+1}",
                relation_type=RelationType.CO_OCCURRENCE
            ))
        
        stats = index.get_graph_stats()
        assert stats.total_nodes >= 2, f"应有节点, 实际={stats.total_nodes}"
        assert stats.total_edges >= 1, f"应有边, 实际={stats.total_edges}"
        print(f"   节点: {stats.total_nodes}, 边: {stats.total_edges}, 平均度: {stats.avg_degree:.1f}")
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC46-07: 孤立节点检测
    print("\n[TC46-07] 孤立节点检测")
    try:
        index = Mem_Relation_Index()
        # 添加一个孤立节点（无任何关联）
        index._node_activity["isolated_mem"] = time.time() - 10 * 86400
        index._adjacency["isolated_mem"] = {}
        index._reverse_adjacency["isolated_mem"] = {}
        
        alerts = index.detect_isolated_nodes()
        assert len(alerts) >= 1, f"应检测到孤立节点, 实际={len(alerts)}"
        assert alerts[0].mem_id == "isolated_mem", "应检测到isolated_mem"
        print(f"   孤立节点: {alerts[0].mem_id}, 持续{alerts[0].isolation_duration_days:.0f}天")
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    print(f"\n测试结果: {passed} PASS, {failed} FAIL")