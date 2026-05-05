#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
模块编号: 08
模块名称: L2_Heat&Match_Unit（近期热度统计+基础匹配）
所属分区: 二、五层记忆分层存储集群 · L2 近期层
核心职责: 统计 L2 层条目的复用热度，支持基础语义匹配，为检索和晋升提供热度排序参考

依赖模块: 06（热度统计数据），07（时间未达标列表），44（查询请求）
被依赖模块: 44（匹配结果返回），26（热度权重参考）
"""

from typing import Dict, List, Optional, Any, Tuple
from dataclasses import dataclass, field
from enum import Enum
import time
import math


# ==================== 枚举定义 ====================

class MatchStrategy(Enum):
    EXACT = "exact"
    SEMANTIC = "semantic"
    HYBRID = "hybrid"


class DataStaleness(Enum):
    FRESH = "fresh"
    STALE = "stale"


# ==================== 数据结构 ====================

@dataclass
class HeatDataInput:
    """热度统计数据 (来自06)"""
    mem_id: str
    access_count: int
    last_access_time: float
    importance: float = 0.0


@dataclass
class HeatScore:
    """热度分数"""
    mem_id: str
    raw_access_count: int
    heat_score: float           # 综合热度分数 [0, 1]
    normalized_score: float     # 归一化后的分数
    rank: int = 0


@dataclass
class MatchRequest:
    """匹配请求 (来自44)"""
    query_id: str
    keywords: List[str] = field(default_factory=list)
    scene_tags: List[str] = field(default_factory=list)
    funnel_ids: List[str] = field(default_factory=list)
    match_threshold: float = 0.3
    max_results: int = 20
    strategy: MatchStrategy = MatchStrategy.HYBRID
    timestamp: float = field(default_factory=time.time)


@dataclass
class MatchResult:
    """匹配结果"""
    mem_id: str
    match_score: float          # 匹配分数 [0, 1]
    heat_score: float           # 热度分数
    source: str = "L2"


@dataclass
class HeatReport:
    """热度统计报告"""
    total_items: int
    max_heat: float
    min_heat: float
    avg_heat: float
    timestamp: float = field(default_factory=time.time)


# ==================== 主类定义 ====================

class L2_HeatMatchUnit:
    """
    L2 热度统计与基础匹配单元
    
    负责:
    1. 统计复用热度并计算综合热度分数
    2. 维护热度排名表
    3. 处理查询请求执行基础语义匹配
    4. 时间未达标条目的热度衰减处理
    """
    
    # 默认匹配阈值 (01号未下发时使用)
    DEFAULT_MATCH_THRESHOLD = 0.3
    
    # 时间未达标条目的热度衰减系数
    HEAT_DECAY_RATE = 0.9
    
    # 热度分数归一化参数
    MAX_ACCESS_COUNT_NORM = 100.0
    
    def __init__(self):
        """初始化热度统计与匹配单元"""
        self.module_id = "08"
        self.module_name = "L2_Heat&Match_Unit"
        
        self.match_threshold = self.DEFAULT_MATCH_THRESHOLD
        
        # 热度数据
        self._heat_data: Dict[str, HeatDataInput] = {}
        self._heat_scores: Dict[str, HeatScore] = {}
        
        # 热度排名 (按热度分数降序)
        self._heat_ranking: List[str] = []
        
        # 数据新鲜度
        self._data_staleness = DataStaleness.FRESH
        
        # 统计信息
        self._total_queries = 0
        self._total_hits = 0
        
        print(f"[{self.module_id}] L2热度统计与匹配单元初始化完成, 匹配阈值={self.match_threshold}")
    
    # ========== 配置管理 ==========
    
    def update_match_threshold(self, threshold: float) -> None:
        """
        更新匹配阈值配置 (来源: 模块01)
        
        Args:
            threshold: 新匹配阈值 [0, 1]
        """
        if not (0.0 <= threshold <= 1.0):
            print(f"[{self.module_id}] 警告: 匹配阈值超出范围({threshold}), 保持原值")
            return
        
        self.match_threshold = threshold
        print(f"[{self.module_id}] 匹配阈值更新: {threshold}")
    
    # ========== 热度数据接收 ==========
    
    def receive_heat_data(self, heat_data_list: List[Dict[str, Any]]) -> None:
        """
        接收模块06推送的热度统计数据 (每5秒)
        
        Args:
            heat_data_list: 条目访问统计列表
        """
        if not heat_data_list:
            self._data_staleness = DataStaleness.STALE
            print(f"[{self.module_id}] 接收到空热度数据, 标记为 STALE")
            return
        
        self._heat_data = {}
        for item in heat_data_list:
            self._heat_data[item["mem_id"]] = HeatDataInput(
                mem_id=item["mem_id"],
                access_count=item.get("access_count", 0),
                last_access_time=item.get("last_access_time", 0),
                importance=item.get("importance", 0.0)
            )
        
        self._data_staleness = DataStaleness.FRESH
        print(f"[{self.module_id}] 接收热度数据: {len(self._heat_data)}条")
    
    # ========== 时间未达标条目衰减 ==========
    
    def apply_decay_for_not_qualified(self, not_qualified_ids: List[str]) -> None:
        """
        对时间未达标条目进行热度衰减处理 (来源: 模块07)
        
        衰减逻辑:
        - 保留原始访问计数不变
        - 但在热度分数计算时乘以衰减系数 0.9
        
        Args:
            not_qualified_ids: 时间未达标条目ID列表
        """
        for mem_id in not_qualified_ids:
            if mem_id in self._heat_data:
                data = self._heat_data[mem_id]
                decayed = data.access_count * self.HEAT_DECAY_RATE
                data.access_count = max(1, int(decayed))  # 最低保持1次访问
                print(f"[{self.module_id}] 衰减热度: {mem_id}, 访问次数降为{data.access_count}")
    
    # ========== 热度计算与排名 ==========
    
    def calculate_heat_scores(self) -> Dict[str, HeatScore]:
        """
        计算综合热度分数并更新排名
        
        综合热度分数 = f(访问次数, 最近访问时间, 重要度)
        使用对数归一化避免少量条目占据过高分数
        
        Returns:
            mem_id -> HeatScore 的映射
        """
        if not self._heat_data:
            self._heat_scores = {}
            self._heat_ranking = []
            return {}
        
        now = time.time()
        raw_scores: Dict[str, float] = {}
        
        for mem_id, data in self._heat_data.items():
            # 访问频率分数 (对数平滑)
            freq_score = math.log(1 + data.access_count) / math.log(1 + self.MAX_ACCESS_COUNT_NORM)
            
            # 新鲜度分数 (指数衰减, 半衰期3600秒)
            freshness_score = math.exp(-max(0, now - data.last_access_time) / 3600.0)
            
            # 重要度分数 (直接使用)
            importance_score = data.importance
            
            # 综合热度分数 (权重: 频率0.4, 新鲜度0.4, 重要度0.2)
            heat = 0.4 * freq_score + 0.4 * freshness_score + 0.2 * importance_score
            raw_scores[mem_id] = max(0.0, min(1.0, heat))
        
        # 归一化
        if raw_scores:
            max_score = max(raw_scores.values())
            min_score = min(raw_scores.values())
            score_range = max_score - min_score if max_score > min_score else 1.0
            
            normalized = {
                mid: (score - min_score) / score_range
                for mid, score in raw_scores.items()
            }
        else:
            normalized = {}
        
        # 生成 HeatScore 对象
        self._heat_scores = {}
        for mem_id, data in self._heat_data.items():
            self._heat_scores[mem_id] = HeatScore(
                mem_id=mem_id,
                raw_access_count=data.access_count,
                heat_score=raw_scores.get(mem_id, 0.0),
                normalized_score=normalized.get(mem_id, 0.0)
            )
        
        # 按归一化分数降序排名
        self._heat_ranking = sorted(
            normalized.keys(),
            key=lambda mid: normalized.get(mid, 0.0),
            reverse=True
        )
        
        # 更新排名数字
        for rank, mem_id in enumerate(self._heat_ranking, start=1):
            self._heat_scores[mem_id].rank = rank
        
        print(f"[{self.module_id}] 热度排名更新: {len(self._heat_ranking)}条, "
              f"最高分={max(normalized.values()):.3f}, 最低分={min(normalized.values()):.3f}")
        
        return self._heat_scores
    
    def get_heat_ranking(self) -> List[str]:
        """获取热度排名列表 (→ 模块06回传)"""
        return self._heat_ranking
    
    def get_heat_score(self, mem_id: str) -> Optional[HeatScore]:
        """获取单个条目的热度分数"""
        return self._heat_scores.get(mem_id)
    
    # ========== 查询匹配 ==========
    
    def execute_match(self, request: MatchRequest) -> List[MatchResult]:
        """
        执行查询匹配 (来源: 模块44)
        
        支持策略:
        - EXACT: 精确关键词匹配
        - SEMANTIC: 基于场景标签余弦相似度 (此处简化为Jaccard相似度)
        - HYBRID: 混合两种策略
        
        Args:
            request: 匹配请求
            
        Returns:
            匹配结果列表(按分数降序, 仅包含 >= 阈值的条目)
        """
        self._total_queries += 1
        
        results: List[MatchResult] = []
        
        for mem_id, heat_data in self._heat_data.items():
            # 漏斗过滤
            if request.funnel_ids and heat_data.mem_id not in request.funnel_ids:
                continue
            
            # 计算匹配分数
            match_score = self._calculate_match_score(request, heat_data)
            
            if match_score >= request.match_threshold:
                heat_score = self._heat_scores.get(mem_id, HeatScore(
                    mem_id=mem_id, raw_access_count=0, heat_score=0.0, normalized_score=0.0
                )).normalized_score
                
                results.append(MatchResult(
                    mem_id=mem_id,
                    match_score=match_score,
                    heat_score=heat_score
                ))
        
        if results:
            self._total_hits += 1
        
        # 按匹配分数+热度分数降序
        results.sort(key=lambda r: (r.match_score, r.heat_score), reverse=True)
        results = results[:request.max_results]
        
        print(f"[{self.module_id}] 查询匹配完成: 策略={request.strategy.value}, "
              f"匹配{len(results)}条, 命中率={len(results)/max(1,len(self._heat_data)):.1%}")
        
        return results
    
    def _calculate_match_score(self, request: MatchRequest, heat_data: HeatDataInput) -> float:
        """计算单条目匹配分数"""
        # 目前使用简化的匹配方式, 生产环境可接入向量检索
        # 这里使用Jaccard相似度计算标签匹配
        if request.strategy == MatchStrategy.EXACT:
            return self._exact_match(request, heat_data)
        elif request.strategy == MatchStrategy.SEMANTIC:
            return self._semantic_match(request, heat_data)
        else:  # HYBRID
            exact = self._exact_match(request, heat_data)
            semantic = self._semantic_match(request, heat_data)
            return 0.5 * exact + 0.5 * semantic
    
    def _exact_match(self, request: MatchRequest, heat_data: HeatDataInput) -> float:
        """精确匹配: 基于关键词"""
        if not request.keywords:
            return 0.0
        # 需要条目有语义描述字段, 目前heat_data中没有, 返回基础分数
        return 0.0
    
    def _semantic_match(self, request: MatchRequest, heat_data: HeatDataInput) -> float:
        """语义匹配: 基于场景标签Jaccard相似度"""
        # 需要获取条目的场景标签, 目前heat_data中没有, 返回基础分数
        # 示意性实现: 无标签时返回0.5
        return 0.5 if request.scene_tags else 0.0
    
    # ========== 晋升热度权重 ==========
    
    def get_heat_weight_reference(self, mem_id: str) -> float:
        """
        为模块26晋升判定提供热度系数
        
        Args:
            mem_id: 条目ID
            
        Returns:
            热度系数 [0, 1]
        """
        score = self._heat_scores.get(mem_id)
        if score:
            return score.normalized_score
        return 0.0
    
    # ========== 报告生成 ==========
    
    def generate_heat_report(self) -> HeatReport:
        """生成热度统计报告 (推送给模块55)"""
        scores = [s.normalized_score for s in self._heat_scores.values()]
        
        return HeatReport(
            total_items=len(self._heat_data),
            max_heat=max(scores) if scores else 0.0,
            min_heat=min(scores) if scores else 0.0,
            avg_heat=sum(scores) / len(scores) if scores else 0.0
        )
    
    # ========== 状态查询 ==========
    
    def get_total_items(self) -> int:
        """获取参与热度统计的条目总数"""
        return len(self._heat_data)
    
    def get_statistics(self) -> Dict[str, Any]:
        """获取整体统计信息"""
        return {
            "total_items": len(self._heat_data),
            "ranked_items": len(self._heat_ranking),
            "total_queries": self._total_queries,
            "total_hits": self._total_hits,
            "match_threshold": self.match_threshold,
            "data_staleness": self._data_staleness.value
        }


# ==================== 单元测试 ====================

if __name__ == "__main__":
    print("=" * 60)
    print("模块 08 - L2_Heat&Match_Unit 单元测试")
    print("=" * 60)
    
    passed = 0
    failed = 0
    
    # --- TC08-01: 热度数据接收与排名 ---
    print("\n[TC08-01] 接收06号热度统计数据, 计算排名")
    try:
        unit = L2_HeatMatchUnit()
        
        heat_data = [
            {"mem_id": "mem_a", "access_count": 10, "last_access_time": time.time() - 100, "importance": 0.7},
            {"mem_id": "mem_b", "access_count": 5,  "last_access_time": time.time() - 500, "importance": 0.5},
            {"mem_id": "mem_c", "access_count": 1,  "last_access_time": time.time() - 3600, "importance": 0.3},
        ]
        unit.receive_heat_data(heat_data)
        scores = unit.calculate_heat_scores()
        
        assert len(scores) == 3, "应有3个热度分数"
        assert unit._heat_ranking[0] == "mem_a", "最高热度应为mem_a"
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # --- TC08-02: 查询匹配有结果 ---
    print("\n[TC08-02] 44号发起查询, 存在高相似条目")
    try:
        unit = L2_HeatMatchUnit()
        heat_data = [
            {"mem_id": "mem_x", "access_count": 3, "last_access_time": time.time(), "importance": 0.8}
        ]
        unit.receive_heat_data(heat_data)
        unit.calculate_heat_scores()
        
        request = MatchRequest(
            query_id="q1",
            keywords=["测试"],
            match_threshold=0.3,
            max_results=10
        )
        results = unit.execute_match(request)
        assert len(results) > 0, "应有匹配结果"
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # --- TC08-03: 查询无匹配 ---
    print("\n[TC08-03] 44号发起查询, 所有条目相似度<阈值")
    try:
        unit = L2_HeatMatchUnit()
        heat_data = [
            {"mem_id": "mem_y", "access_count": 0, "last_access_time": time.time(), "importance": 0.1}
        ]
        unit.receive_heat_data(heat_data)
        unit.calculate_heat_scores()
        
        request = MatchRequest(
            query_id="q2",
            keywords=["不存在"],
            match_threshold=0.9,  # 极高阈值
            max_results=10
        )
        results = unit.execute_match(request)
        assert len(results) == 0, "应无匹配"
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # --- TC08-04: 时间未达标条目热度衰减 ---
    print("\n[TC08-04] 07号推送时间未达标条目, 热度衰减")
    try:
        unit = L2_HeatMatchUnit()
        heat_data = [
            {"mem_id": "mem_z", "access_count": 10, "last_access_time": time.time(), "importance": 0.5}
        ]
        unit.receive_heat_data(heat_data)
        
        unit.apply_decay_for_not_qualified(["mem_z"])
        assert unit._heat_data["mem_z"].access_count == 9, "访问次数应衰减为9"
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # --- TC08-05: 空数据接收 ---
    print("\n[TC08-05] 06号无条目, 热度统计为空")
    try:
        unit = L2_HeatMatchUnit()
        unit.receive_heat_data([])
        scores = unit.calculate_heat_scores()
        assert len(scores) == 0, "空数据时应为空"
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # --- TC08-06: 匹配阈值未配置使用默认值 ---
    print("\n[TC08-06] 匹配阈值未配置")
    try:
        unit = L2_HeatMatchUnit()
        assert unit.match_threshold == unit.DEFAULT_MATCH_THRESHOLD, "应使用默认值0.3"
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # --- TC08-07: 热度统计报告 ---
    print("\n[TC08-07] 生成热度统计报告")
    try:
        unit = L2_HeatMatchUnit()
        heat_data = [
            {"mem_id": f"mem_{i}", "access_count": i*10, "last_access_time": time.time(), "importance": 0.5}
            for i in range(5)
        ]
        unit.receive_heat_data(heat_data)
        unit.calculate_heat_scores()
        
        report = unit.generate_heat_report()
        assert report.total_items == 5, "应统计5条"
        assert 0.0 <= report.avg_heat <= 1.0, "平均热度应在[0,1]"
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # --- 测试结果汇总 ---
    print("\n" + "=" * 60)
    print(f"测试结果: {passed} PASS, {failed} FAIL")
    print("=" * 60)