#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
模块编号: 59
模块名称: 独立世界模型库（World_Model_Library）
所属分区: 十、外置独立扩展区（漏斗外 · 物理隔离 · 独立运行）
核心职责: 维护物理+社会双维度的结构化环境表征，存储物体属性基底、物理约束规则、实时环境图谱与场景先验数据，为ECC认知推理提供轻量化、可实时更新的世界常识基底

隔离声明: 本模块为漏斗外侧独立扩展模块，不介入01-57漏斗内核集群的记忆衰减、筛选、晋升、遗忘、自收敛全流程。对外仅做高层语义数据交互，不耦合记忆内部任意子模块
依赖模块: ECC-01 情境解析（世界模型写入源），ECC-03（物理规则查询），ECC-04（模拟环境查询），ECC-06（类比迁移属性查询）
被依赖模块: ECC认知层（环境图谱/属性/规则/先验数据输出），55（模型变更日志归档）
"""

from typing import Dict, List, Optional, Any, Set, Tuple
from dataclasses import dataclass, field
from enum import Enum
import time
import math


# ==================== 枚举与常量 ====================

class ObjectCategory(Enum):
    """物体类别"""
    FURNITURE = "家具"
    APPLIANCE = "电器"
    CONTAINER = "容器"
    TOOL = "工具"
    FOOD = "食物"
    PERSON = "人"
    ANIMAL = "动物"
    STRUCTURE = "建筑结构"
    OTHER = "其他"


class EdgeRelation(Enum):
    """环境图谱边关系"""
    ON = "on"                       # 放置于
    INSIDE = "inside"               # 内含
    NEXT_TO = "next_to"             # 相邻
    CONNECTED = "connected"         # 连接
    OBSTRUCTED_BY = "obstructed_by" # 被遮挡
    SUPPORTS = "supports"           # 支撑


class RuleSource(Enum):
    """规则来源"""
    FACTORY_PRESET = "factory_preset"       # 出厂预置
    PERCEPTION_AUTO = "perception_auto"     # 感知自动生成
    DEMONSTRATION = "demonstration"         # 示教学习


# ==================== 数据结构 ====================

@dataclass
class ObjectInstance:
    """
    物体实例记录
    """
    object_id: str                              # 物体唯一标识
    category: str = "其他"                      # 物体类别
    properties: Dict[str, float] = field(default_factory=dict)  # 属性向量
    state: str = "静态"                         # 当前状态
    position: Tuple[float, float, float] = (0.0, 0.0, 0.0)  # 空间坐标
    bounding_box: Tuple[float, float, float] = (0.0, 0.0, 0.0)  # 包围盒尺寸
    last_seen: float = field(default_factory=time.time)       # 最后观测时间
    confidence: float = 0.5                     # 识别置信度
    history_versions: List[Dict[str, Any]] = field(default_factory=list)  # 属性历史版本


@dataclass
class PhysicsRule:
    """
    物理规则条目 (IF-THEN形式)
    """
    rule_id: str
    condition: Dict[str, Any] = field(default_factory=dict)   # 前置条件
    conclusion: Dict[str, Any] = field(default_factory=dict)  # 物理后果
    confidence: float = 0.5
    source: str = "factory_preset"              # 规则来源
    applicable_categories: List[str] = field(default_factory=list)  # 适用的物体类别
    last_used: float = 0.0                      # 最后被引用时间


@dataclass
class EnvironmentGraph:
    """
    实时环境图谱
    """
    nodes: Dict[str, ObjectInstance] = field(default_factory=dict)       # 节点: object_id -> 物体实例
    edges: List[Tuple[str, str, str]] = field(default_factory=list)     # 边: (source_id, target_id, relation_type)
    last_updated: float = field(default_factory=time.time)
    snapshot_timestamp: float = field(default_factory=time.time)


@dataclass
class ScenePrior:
    """
    场景先验数据
    """
    scene_name: str
    typical_objects: List[str] = field(default_factory=list)         # 典型物体列表
    typical_layout: Dict[str, Any] = field(default_factory=dict)     # 典型布局特征
    interaction_hotspots: List[Tuple[float, float, float]] = field(default_factory=list)  # 交互热点
    risk_zones: List[Dict[str, Any]] = field(default_factory=list)   # 风险区域
    social_norms: Dict[str, Any] = field(default_factory=dict)       # 社会规范


@dataclass
class WorldModelStats:
    """世界模型统计报告"""
    total_objects: int = 0
    total_rules: int = 0
    graph_nodes: int = 0
    graph_edges: int = 0
    scene_priors: int = 0
    last_updated: float = field(default_factory=time.time)
    storage_estimate_bytes: int = 0


# ==================== 出厂预置基础物理规则 ====================

PRESET_PHYSICS_RULES = [
    PhysicsRule(
        rule_id="P001",
        condition={"description": "物体易碎 AND 掉落高度>0.5m", "brittleness_min": 4, "fall_height_min": 0.5},
        conclusion={"description": "破碎", "result": "break"},
        confidence=0.95,
        source="factory_preset",
        applicable_categories=["容器", "装饰品"]
    ),
    PhysicsRule(
        rule_id="P002",
        condition={"description": "容器有孔 AND 盛装液体", "has_hole": True, "contains_liquid": True},
        conclusion={"description": "液体泄漏", "result": "leak"},
        confidence=0.95,
        source="factory_preset",
        applicable_categories=["容器"]
    ),
    PhysicsRule(
        rule_id="P003",
        condition={"description": "物体高温(>60°C) AND 直接接触", "temperature_min": 60, "direct_contact": True},
        conclusion={"description": "烫伤风险", "result": "burn_risk"},
        confidence=0.95,
        source="factory_preset",
        applicable_categories=["电器", "容器"]
    ),
    PhysicsRule(
        rule_id="P004",
        condition={"description": "可移动物体 AND 施加外力>质量等级", "movable": True, "force_exceeds_mass": True},
        conclusion={"description": "物体位移", "result": "displace"},
        confidence=0.90,
        source="factory_preset",
        applicable_categories=["家具", "工具", "容器"]
    ),
]


# ==================== 主类定义 ====================

class World_Model_Library:
    """
    独立世界模型库
    
    存储结构分为四部分:
    1. 物体属性库: object_id -> ObjectInstance
    2. 物理规则库: rule_id -> PhysicsRule
    3. 实时环境图谱: EnvironmentGraph
    4. 场景先验库: scene_name -> ScenePrior
    """
    
    # 物体消失阈值（超过此时间未观测标记为"可能消失"）
    OBJECT_VANISH_THRESHOLD = 1800.0  # 30分钟
    
    # 物体保留观察期（标记"可能消失"后保留此时间再移除）
    OBJECT_RETENTION_PERIOD = 1800.0  # 30分钟
    
    # 属性历史版本最大保留数
    MAX_HISTORY_VERSIONS = 3
    
    # 非关键物体冷存储阈值
    COLD_STORAGE_THRESHOLD = 86400.0  # 24小时
    
    def __init__(self):
        self.module_id = "59"
        self.module_name = "World_Model_Library"
        
        # 物体属性库
        self._objects: Dict[str, ObjectInstance] = {}
        
        # 物理规则库（加载出厂预置规则）
        self._physics_rules: Dict[str, PhysicsRule] = {
            rule.rule_id: rule for rule in PRESET_PHYSICS_RULES
        }
        
        # 实时环境图谱
        self._environment_graph = EnvironmentGraph()
        
        # 场景先验库
        self._scene_priors: Dict[str, ScenePrior] = {}
        
        # 统计
        self._total_updates = 0
        self._total_queries = 0
        
        print(f"[{self.module_id}] 独立世界模型库初始化完成, "
              f"预置物理规则={len(self._physics_rules)}条")
    
    # ==================== 物体属性管理 ====================
    
    def upsert_object(self, object_id: str, category: str,
                      properties: Dict[str, float],
                      position: Tuple[float, float, float] = (0.0, 0.0, 0.0),
                      confidence: float = 0.5) -> ObjectInstance:
        """
        新增或更新物体实例
        
        Args:
            object_id: 物体ID
            category: 物体类别
            properties: 属性向量
            position: 空间坐标
            confidence: 识别置信度
            
        Returns:
            更新后的物体实例
        """
        self._total_updates += 1
        now = time.time()
        
        if object_id in self._objects:
            # 更新已有物体
            obj = self._objects[object_id]
            # 保存历史版本
            if len(obj.history_versions) < self.MAX_HISTORY_VERSIONS:
                obj.history_versions.append({
                    "properties": dict(obj.properties),
                    "position": obj.position,
                    "state": obj.state,
                    "updated_at": now
                })
            
            # 更新属性
            obj.properties.update(properties)
            obj.position = position
            obj.last_seen = now
            obj.confidence = max(obj.confidence, confidence)
        else:
            # 创建新物体
            obj = ObjectInstance(
                object_id=object_id,
                category=category,
                properties=properties,
                position=position,
                last_seen=now,
                confidence=confidence
            )
            self._objects[object_id] = obj
        
        # 同步更新环境图谱
        self._environment_graph.nodes[object_id] = obj
        self._environment_graph.last_updated = now
        
        return obj
    
    def get_object(self, object_id: str) -> Optional[ObjectInstance]:
        """获取物体属性"""
        self._total_queries += 1
        return self._objects.get(object_id)
    
    def get_objects_by_category(self, category: str) -> List[ObjectInstance]:
        """按类别查询物体"""
        self._total_queries += 1
        return [obj for obj in self._objects.values() if obj.category == category]
    
    def remove_stale_objects(self, current_time: Optional[float] = None) -> int:
        """
        移除超过阈值未观测的非关键物体
        
        Args:
            current_time: 当前时间
            
        Returns:
            移除的物体数量
        """
        if current_time is None:
            current_time = time.time()
        
        removed = 0
        to_remove = []
        
        for object_id, obj in self._objects.items():
            age = current_time - obj.last_seen
            if age >= self.OBJECT_VANISH_THRESHOLD + self.OBJECT_RETENTION_PERIOD:
                # 非关键物体（非人、非电器等）冷存储后移除
                if obj.category not in ("人", "电器", "建筑结构"):
                    to_remove.append(object_id)
        
        for object_id in to_remove:
            del self._objects[object_id]
            if object_id in self._environment_graph.nodes:
                del self._environment_graph.nodes[object_id]
            removed += 1
        
        if removed > 0:
            print(f"[{self.module_id}] 移除过期物体: {removed}个")
        
        return removed
    
    # ==================== 物理规则管理 ====================
    
    def add_physics_rule(self, condition: Dict[str, Any], conclusion: Dict[str, Any],
                         source: str = "perception_auto", confidence: float = 0.5,
                         categories: Optional[List[str]] = None) -> str:
        """
        添加物理规则（感知自动生成或示教学习）
        
        Args:
            condition: 前置条件
            conclusion: 物理后果
            source: 规则来源
            confidence: 置信度
            categories: 适用物体类别
            
        Returns:
            规则ID
        """
        rule_id = f"R{len(self._physics_rules) + 1:04d}"
        
        rule = PhysicsRule(
            rule_id=rule_id,
            condition=condition,
            conclusion=conclusion,
            confidence=confidence,
            source=source,
            applicable_categories=categories or []
        )
        
        # 冲突检测（简化：相同条件的规则保留高置信度）
        for existing_id, existing_rule in self._physics_rules.items():
            if existing_rule.condition.get("description") == condition.get("description"):
                if confidence > existing_rule.confidence:
                    existing_rule.confidence = confidence
                    existing_rule.conclusion = conclusion
                    print(f"[{self.module_id}] 规则更新: {existing_id} (置信度提升至{confidence})")
                    return existing_id
                else:
                    return existing_id
        
        self._physics_rules[rule_id] = rule
        return rule_id
    
    def query_physics_rules(self, action: str, object_category: str,
                            properties: Optional[Dict[str, float]] = None) -> List[PhysicsRule]:
        """
        查询匹配的物理规则
        
        Args:
            action: 动作描述
            object_category: 物体类别
            properties: 物体属性
            
        Returns:
            匹配的规则列表
        """
        self._total_queries += 1
        results = []
        
        for rule in self._physics_rules.values():
            # 类别匹配
            if rule.applicable_categories and object_category not in rule.applicable_categories:
                continue
            
            # 动作关键词匹配（简化）
            condition_desc = rule.condition.get("description", "")
            if action.lower() in condition_desc.lower() or any(
                kw in condition_desc for kw in action.split()
            ):
                results.append(rule)
                rule.last_used = time.time()
        
        # 按置信度降序排列
        results.sort(key=lambda r: r.confidence, reverse=True)
        return results
    
    # ==================== 环境图谱管理 ====================
    
    def add_graph_edge(self, source_id: str, target_id: str, relation: str) -> bool:
        """
        添加环境图谱边
        
        Args:
            source_id: 源物体ID
            target_id: 目标物体ID
            relation: 关系类型
            
        Returns:
            是否添加成功
        """
        if source_id not in self._objects or target_id not in self._objects:
            return False
        
        edge = (source_id, target_id, relation)
        if edge not in self._environment_graph.edges:
            self._environment_graph.edges.append(edge)
            self._environment_graph.last_updated = time.time()
        
        return True
    
    def get_environment_snapshot(self) -> EnvironmentGraph:
        """获取当前环境图谱快照"""
        self._total_queries += 1
        self._environment_graph.snapshot_timestamp = time.time()
        return self._environment_graph
    
    def get_nearby_objects(self, position: Tuple[float, float, float],
                          radius: float = 1.0) -> List[ObjectInstance]:
        """
        获取指定位置附近的物体
        
        Args:
            position: 参考位置
            radius: 搜索半径(米)
            
        Returns:
            附近的物体列表
        """
        nearby = []
        for obj in self._objects.values():
            dist = math.sqrt(
                (obj.position[0] - position[0]) ** 2 +
                (obj.position[1] - position[1]) ** 2 +
                (obj.position[2] - position[2]) ** 2
            )
            if dist <= radius:
                nearby.append(obj)
        
        return nearby
    
    # ==================== 场景先验管理 ====================
    
    def add_scene_prior(self, scene_name: str, typical_objects: List[str],
                        layout: Optional[Dict[str, Any]] = None,
                        hotspots: Optional[List[Tuple[float, float, float]]] = None,
                        risk_zones: Optional[List[Dict[str, Any]]] = None,
                        social_norms: Optional[Dict[str, Any]] = None) -> ScenePrior:
        """
        添加或更新场景先验知识
        
        Args:
            scene_name: 场景名称
            typical_objects: 典型物体列表
            layout: 典型布局特征
            hotspots: 交互热点
            risk_zones: 风险区域
            social_norms: 社会规范
            
        Returns:
            场景先验对象
        """
        prior = ScenePrior(
            scene_name=scene_name,
            typical_objects=typical_objects,
            typical_layout=layout or {},
            interaction_hotspots=hotspots or [],
            risk_zones=risk_zones or [],
            social_norms=social_norms or {}
        )
        
        self._scene_priors[scene_name] = prior
        return prior
    
    def get_scene_prior(self, scene_name: str) -> Optional[ScenePrior]:
        """查询场景先验数据"""
        self._total_queries += 1
        return self._scene_priors.get(scene_name)
    
    # ==================== 统计报告 ====================
    
    def generate_stats(self) -> WorldModelStats:
        """生成世界模型统计报告"""
        # 估算存储占用
        object_storage = len(self._objects) * 512  # 每个物体约512字节
        rule_storage = len(self._physics_rules) * 256  # 每条规则约256字节
        graph_storage = len(self._environment_graph.edges) * 64  # 每条边约64字节
        prior_storage = len(self._scene_priors) * 1024  # 每个场景约1KB
        
        total_estimate = object_storage + rule_storage + graph_storage + prior_storage
        
        return WorldModelStats(
            total_objects=len(self._objects),
            total_rules=len(self._physics_rules),
            graph_nodes=len(self._environment_graph.nodes),
            graph_edges=len(self._environment_graph.edges),
            scene_priors=len(self._scene_priors),
            last_updated=self._environment_graph.last_updated,
            storage_estimate_bytes=total_estimate
        )
    
    # ==================== 状态查询 ====================
    
    def get_object_count(self) -> int:
        return len(self._objects)
    
    def get_statistics(self) -> Dict[str, Any]:
        """获取统计信息"""
        stats = self.generate_stats()
        return {
            "total_objects": stats.total_objects,
            "total_rules": stats.total_rules,
            "graph_nodes": stats.graph_nodes,
            "graph_edges": stats.graph_edges,
            "scene_priors": stats.scene_priors,
            "storage_estimate_bytes": stats.storage_estimate_bytes,
            "total_updates": self._total_updates,
            "total_queries": self._total_queries,
        }


# ==================== 单元测试 ====================

if __name__ == "__main__":
    print("=" * 60)
    print("模块 59 - World_Model_Library 单元测试")
    print("=" * 60)
    
    passed = 0
    failed = 0
    
    # TC59-01: 添加新物体
    print("\n[TC59-01] 添加三个新物体")
    try:
        wm = World_Model_Library()
        wm.upsert_object("obj_001", "容器", {"硬度": 4, "脆性": 3, "质量": 2}, position=(1.0, 0.5, 0.0), confidence=0.9)
        wm.upsert_object("obj_002", "家具", {"硬度": 5, "质量": 5}, position=(2.0, 1.0, 0.0), confidence=0.95)
        wm.upsert_object("obj_003", "电器", {"硬度": 3, "质量": 3}, position=(0.5, 1.5, 0.5), confidence=0.85)
        
        assert wm.get_object_count() == 3, f"应有3个物体, 实际={wm.get_object_count()}"
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC59-02: 获取物体属性
    print("\n[TC59-02] 查询物体属性向量")
    try:
        wm = World_Model_Library()
        wm.upsert_object("obj_001", "容器", {"硬度": 4, "脆性": 3, "质量": 2})
        
        obj = wm.get_object("obj_001")
        assert obj is not None, "物体应存在"
        assert obj.properties["硬度"] == 4, f"硬度应为4, 实际={obj.properties['硬度']}"
        assert obj.category == "容器", f"类别应为容器, 实际={obj.category}"
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC59-03: 查询物理规则
    print("\n[TC59-03] 查询"抓取杯子"的物理规则")
    try:
        wm = World_Model_Library()
        rules = wm.query_physics_rules("掉落", "容器", {"硬度": 4, "脆性": 3})
        assert len(rules) > 0, "应返回物理规则"
        print(f"   匹配规则: {rules[0].condition.get('description', 'N/A')}")
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC59-04: 添加环境图谱边
    print("\n[TC59-04] 构建环境图谱关系")
    try:
        wm = World_Model_Library()
        wm.upsert_object("table", "家具", {"硬度": 5}, position=(0, 0, 0))
        wm.upsert_object("cup", "容器", {"硬度": 4}, position=(0, 0, 1))
        
        assert wm.add_graph_edge("cup", "table", "on"), "应成功添加边"
        snapshot = wm.get_environment_snapshot()
        assert len(snapshot.edges) == 1, f"应有1条边, 实际={len(snapshot.edges)}"
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC59-05: 场景先验查询
    print("\n[TC59-05] 查询"厨房"场景先验")
    try:
        wm = World_Model_Library()
        wm.add_scene_prior("厨房", ["灶台", "水槽", "冰箱"], 
                          layout={"type": "三角工作区"},
                          risk_zones=[{"name": "火源附近", "radius": 0.5}])
        
        prior = wm.get_scene_prior("厨房")
        assert prior is not None, "场景先验应存在"
        assert len(prior.typical_objects) == 3, "应有3个典型物体"
        assert len(prior.risk_zones) == 1, "应有1个风险区域"
        print(f"   典型物体: {prior.typical_objects}")
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC59-06: 物体更新历史版本
    print("\n[TC59-06] 物体属性更新保存历史版本")
    try:
        wm = World_Model_Library()
        wm.upsert_object("obj_hist", "容器", {"硬度": 3}, position=(0, 0, 0))
        wm.upsert_object("obj_hist", "容器", {"硬度": 4, "脆性": 2}, position=(0.1, 0, 0))
        wm.upsert_object("obj_hist", "容器", {"硬度": 5}, position=(0.2, 0, 0))
        
        obj = wm.get_object("obj_hist")
        assert obj is not None
        assert len(obj.history_versions) <= wm.MAX_HISTORY_VERSIONS, "历史版本不应超过上限"
        assert obj.properties["硬度"] == 5, "当前硬度应为最新的5"
        print(f"   历史版本数: {len(obj.history_versions)}")
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC59-07: 查询不存在的物体
    print("\n[TC59-07] 查询不存在的物体")
    try:
        wm = World_Model_Library()
        obj = wm.get_object("nonexistent")
        assert obj is None, "应返回None"
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC59-08: 统计报告
    print("\n[TC59-08] 生成世界模型统计报告")
    try:
        wm = World_Model_Library()
        wm.upsert_object("obj_stat", "家具", {"质量": 10})
        stats = wm.generate_stats()
        assert stats.total_objects == 1, f"应有1个物体, 实际={stats.total_objects}"
        assert stats.total_rules >= 4, f"应有预置规则, 实际={stats.total_rules}"
        print(f"   物体: {stats.total_objects}, 规则: {stats.total_rules}")
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC59-09: 附近物体查询
    print("\n[TC59-09] 查询位置附近的物体")
    try:
        wm = World_Model_Library()
        wm.upsert_object("near_1", "家具", {}, position=(1.0, 0.0, 0.0))
        wm.upsert_object("near_2", "容器", {}, position=(1.5, 0.0, 0.0))
        wm.upsert_object("far_1", "电器", {}, position=(10.0, 10.0, 0.0))
        
        nearby = wm.get_nearby_objects((1.0, 0.0, 0.0), radius=2.0)
        assert len(nearby) == 2, f"应有2个附近物体, 实际={len(nearby)}"
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC59-10: 统计信息
    print("\n[TC59-10] 统计信息检查")
    try:
        wm = World_Model_Library()
        stats = wm.get_statistics()
        assert "total_objects" in stats
        assert "storage_estimate_bytes" in stats
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    print(f"\n测试结果: {passed} PASS, {failed} FAIL")