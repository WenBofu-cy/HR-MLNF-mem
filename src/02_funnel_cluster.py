#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
模块编号: 02
模块名称: 动态子漏斗集群 F (F_Dynamic_Funnel_Cluster)
所属分区: 一、顶层根级底座模块
核心职责: 管理所有子漏斗实例的生命周期，按需创建、激活、合并、回收，维护全局漏斗注册表

依赖模块: 01(调度指令), 31(创建执行), 33(回收执行), 34(合并执行)
被依赖模块: 01(状态上报), 03/06/09/12/15(各层存储目标), 44(检索目标范围)
"""

from typing import Dict, List, Optional, Any, Set
from dataclasses import dataclass, field
from enum import Enum
import time
import math


# ==================== 枚举与常量 ====================

class FunnelStatus(Enum):
    """漏斗状态"""
    ACTIVE = "active"
    IDLE = "idle"
    MERGED = "merged"
    RECYCLED = "recycled"


class FunnelOperation(Enum):
    """漏斗操作"""
    CREATE = "create"
    MERGE = "merge"
    RECYCLE = "recycle"


class ClusterHealth(Enum):
    """集群运行状态"""
    NORMAL = "normal"
    DEGRADED = "degraded"
    ERROR = "error"


# ==================== 数据结构 ====================

@dataclass
class FunnelMeta:
    """子漏斗元数据"""
    funnel_id: str
    scene_tags: List[str] = field(default_factory=list)
    create_time: float = field(default_factory=time.time)
    last_access_time: float = field(default_factory=time.time)
    storage_estimate: int = 0
    status: FunnelStatus = FunnelStatus.ACTIVE
    item_count: int = 0
    priority: str = "NORMAL"


@dataclass
class SceneEvent:
    """场景事件"""
    event_id: str
    scene_tags: List[str] = field(default_factory=list)
    semantic_features: List[float] = field(default_factory=list)
    timestamp: float = field(default_factory=time.time)


@dataclass
class FunnelClusterSnapshot:
    """子漏斗集群状态快照"""
    active_funnels: int
    idle_funnels: int
    total_items: int
    funnel_ids: List[str]
    timestamp: float = field(default_factory=time.time)


# ==================== 主类定义 ====================

class FunnelCluster:
    """
    动态子漏斗集群 F - 场景经验容器池
    
    负责:
    1. 管理所有子漏斗实例的生命周期
    2. 按需创建、激活、合并、回收子漏斗
    3. 维护全局漏斗注册表
    4. 周期性状态上报
    """
    
    # 匹配阈值与闲置参数
    SIMILARITY_MATCH_THRESHOLD = 0.5
    IDLE_TIMEOUT_SECONDS = 1800      # 30分钟
    SNAPSHOT_INTERVAL = 1.0          # 1秒
    
    def __init__(self, nmax: int = 100):
        """
        初始化动态子漏斗集群
        
        Args:
            nmax: 子漏斗数量上限
        """
        self.module_id = "02"
        self.module_name = "F_Dynamic_Funnel_Cluster"
        
        self.nmax = nmax
        
        # 核心注册表: funnel_id -> FunnelMeta
        self._registry: Dict[str, FunnelMeta] = {}
        
        # 当前活跃漏斗计数
        self._active_count = 0
        
        # 上次快照时间
        self._last_snapshot_time = time.time()
        
        # 操作计数器(用于统计)
        self._create_count = 0
        self._merge_count = 0
        self._recycle_count = 0
        
        # 集群健康状态
        self._health = ClusterHealth.NORMAL
        
        # 用于接收外部回调的占位(实际由总线填充)
        self._create_callback = None
        self._merge_callback = None
        self._recycle_callback = None
        
        print(f"[{self.module_id}] 动态子漏斗集群初始化完成, Nmax={self.nmax}")
    
    # ========== 注册表管理 ==========
    
    def _register_funnel(self, meta: FunnelMeta) -> None:
        """注册新漏斗"""
        self._registry[meta.funnel_id] = meta
        if meta.status == FunnelStatus.ACTIVE:
            self._active_count += 1
    
    def _unregister_funnel(self, funnel_id: str) -> None:
        """注销漏斗"""
        if funnel_id in self._registry:
            if self._registry[funnel_id].status == FunnelStatus.ACTIVE:
                self._active_count -= 1
            del self._registry[funnel_id]
    
    def _get_funnel(self, funnel_id: str) -> Optional[FunnelMeta]:
        """获取漏斗元数据"""
        return self._registry.get(funnel_id)
    
    def _active_funnels(self) -> List[FunnelMeta]:
        """获取所有活跃漏斗"""
        return [
            meta for meta in self._registry.values()
            if meta.status == FunnelStatus.ACTIVE
        ]
    
    # ========== 相似度计算 ==========
    
    def _calculate_tag_similarity(
        self, tags_a: List[str], tags_b: List[str]
    ) -> float:
        """
        基于场景标签计算余弦相似度
        
        Args:
            tags_a: 标签列表A
            tags_b: 标签列表B
            
        Returns:
            相似度 [0.0, 1.0]
        """
        if not tags_a or not tags_b:
            return 0.0
        
        all_tags: Set[str] = set(tags_a) | set(tags_b)
        if not all_tags:
            return 0.0
        
        vec_a = [1.0 if tag in tags_a else 0.0 for tag in all_tags]
        vec_b = [1.0 if tag in tags_b else 0.0 for tag in all_tags]
        
        dot_product = sum(a * b for a, b in zip(vec_a, vec_b))
        norm_a = math.sqrt(sum(a * a for a in vec_a))
        norm_b = math.sqrt(sum(b * b for b in vec_b))
        
        if norm_a == 0 or norm_b == 0:
            return 0.0
        
        return dot_product / (norm_a * norm_b)
    
    def _find_best_match(self, scene_tags: List[str]) -> Optional[str]:
        """
        查找与场景标签最匹配的已有漏斗
        
        Args:
            scene_tags: 场景标签
            
        Returns:
            最佳匹配的漏斗ID, 无匹配返回 None
        """
        best_id = None
        best_score = 0.0
        
        for funnel_id, meta in self._registry.items():
            if meta.status != FunnelStatus.ACTIVE:
                continue
            
            score = self._calculate_tag_similarity(scene_tags, meta.scene_tags)
            if score > best_score:
                best_score = score
                best_id = funnel_id
        
        if best_score >= self.SIMILARITY_MATCH_THRESHOLD:
            return best_id
        return None
    
    # ========== 场景事件处理 ==========
    
    def handle_scene_event(self, event: SceneEvent) -> Dict[str, Any]:
        """
        处理新场景事件 (来源: MemoryBus)
        
        处理逻辑:
        1. 查找相似漏斗
        2. 如匹配则复用
        3. 如不匹配且未达上限则创建
        4. 如不匹配且已达上限则强制复用最相似漏斗
        
        Args:
            event: 场景事件
            
        Returns:
            处理结果: {funnel_id, action, warning}
        """
        print(f"[{self.module_id}] 处理场景事件: 标签={event.scene_tags}")
        
        # 查找最佳匹配
        matched_id = self._find_best_match(event.scene_tags)
        
        if matched_id is not None:
            meta = self._get_funnel(matched_id)
            if meta:
                meta.last_access_time = time.time()
                print(f"[{self.module_id}] 复用漏斗: {matched_id}")
                return {
                    "funnel_id": matched_id,
                    "action": "reuse",
                    "warning": None
                }
        
        # 无匹配 - 检查是否可以创建
        if self._active_count < self.nmax:
            print(f"[{self.module_id}] 无匹配漏斗, 准备创建新漏斗")
            return {
                "funnel_id": None,
                "action": "create",
                "scene_tags": event.scene_tags,
                "warning": None
            }
        
        # 已达上限 - 强制复用最相似漏斗
        forced_id = self._find_best_match_forced(event.scene_tags)
        print(f"[{self.module_id}] 已达上限, 强制复用: {forced_id}")
        return {
            "funnel_id": forced_id,
            "action": "force_reuse",
            "warning": f"漏斗数已达上限 ({self._active_count}/{self.nmax})"
        }
    
    def _find_best_match_forced(self, scene_tags: List[str]) -> str:
        """强制匹配(即使分数低于阈值)"""
        best_id = None
        best_score = -1.0
        
        for funnel_id, meta in self._registry.items():
            if meta.status != FunnelStatus.ACTIVE:
                continue
            score = self._calculate_tag_similarity(scene_tags, meta.scene_tags)
            if score > best_score:
                best_score = score
                best_id = funnel_id
        
        if best_id is None and self._registry:
            best_id = next(iter(self._registry.keys()))
        
        if best_id:
            meta = self._get_funnel(best_id)
            if meta:
                meta.last_access_time = time.time()
        
        return best_id or "default_funnel"
    
    # ========== 漏斗调度操作 ==========
    
    def process_schedule_signal(self, operation: FunnelOperation, **kwargs) -> Dict[str, Any]:
        """
        处理来自01号模块的调度信号
        
        Args:
            operation: 操作类型
            **kwargs: 操作参数
            
        Returns:
            操作结果
        """
        print(f"[{self.module_id}] 收到调度信号: {operation.value}")
        
        if operation == FunnelOperation.CREATE:
            return self._handle_create(kwargs.get("scene_tags", []))
        elif operation == FunnelOperation.MERGE:
            return self._handle_merge(
                kwargs.get("funnel_a", ""),
                kwargs.get("funnel_b", "")
            )
        elif operation == FunnelOperation.RECYCLE:
            return self._handle_recycle(kwargs.get("funnel_id", ""))
        else:
            return {"success": False, "error": "未知操作类型"}
    
    def _handle_create(self, scene_tags: List[str]) -> Dict[str, Any]:
        """处理创建操作"""
        if self._active_count >= self.nmax:
            return {"success": False, "error": "已达到漏斗数量上限"}
        
        # 调用创建回调(实际由总线转发给31号模块)
        new_id = f"funnel_{int(time.time() * 1000)}_{self._create_count}"
        self._create_count += 1
        
        meta = FunnelMeta(
            funnel_id=new_id,
            scene_tags=scene_tags,
            create_time=time.time(),
            last_access_time=time.time()
        )
        self._register_funnel(meta)
        
        print(f"[{self.module_id}] 创建新漏斗: {new_id}, 标签={scene_tags}")
        return {"success": True, "funnel_id": new_id}
    
    def _handle_merge(self, funnel_a: str, funnel_b: str) -> Dict[str, Any]:
        """处理合并操作"""
        meta_a = self._get_funnel(funnel_a)
        meta_b = self._get_funnel(funnel_b)
        
        if not meta_a or not meta_b:
            return {"success": False, "error": "漏斗不存在"}
        
        self._merge_count += 1
        
        merged_id = f"merged_{funnel_a}_{funnel_b}"
        merged_tags = list(set(meta_a.scene_tags + meta_b.scene_tags))
        
        merged_meta = FunnelMeta(
            funnel_id=merged_id,
            scene_tags=merged_tags,
            create_time=min(meta_a.create_time, meta_b.create_time),
            last_access_time=time.time(),
            storage_estimate=meta_a.storage_estimate + meta_b.storage_estimate,
            item_count=meta_a.item_count + meta_b.item_count
        )
        
        meta_a.status = FunnelStatus.MERGED
        meta_b.status = FunnelStatus.MERGED
        
        self._register_funnel(merged_meta)
        
        print(f"[{self.module_id}] 合并漏斗: {funnel_a} + {funnel_b} -> {merged_id}")
        return {"success": True, "merged_funnel_id": merged_id}
    
    def _handle_recycle(self, funnel_id: str) -> Dict[str, Any]:
        """处理回收操作"""
        meta = self._get_funnel(funnel_id)
        if not meta:
            return {"success": False, "error": "漏斗不存在"}
        
        self._recycle_count += 1
        meta.status = FunnelStatus.RECYCLED
        
        print(f"[{self.module_id}] 回收漏斗: {funnel_id}")
        return {"success": True, "recycled_funnel_id": funnel_id}
    
    # ========== 闲置检测 ==========
    
    def detect_idle_funnels(self) -> List[str]:
        """
        检测闲置漏斗 (超过 T_idle 未访问)
        
        Returns:
            闲置漏斗ID列表
        """
        idle_ids = []
        now = time.time()
        
        for funnel_id, meta in self._registry.items():
            if meta.status != FunnelStatus.ACTIVE:
                continue
            if now - meta.last_access_time > self.IDLE_TIMEOUT_SECONDS:
                idle_ids.append(funnel_id)
        
        if idle_ids:
            print(f"[{self.module_id}] 检测到 {len(idle_ids)} 个闲置漏斗")
        
        return idle_ids
    
    # ========== 状态上报 ==========
    
    def generate_snapshot(self) -> FunnelClusterSnapshot:
        """
        生成集群状态快照 (每1秒上报至模块01)
        
        Returns:
            集群状态快照
        """
        active_funnels = [
            meta for meta in self._registry.values()
            if meta.status == FunnelStatus.ACTIVE
        ]
        idle_count = len(self.detect_idle_funnels())
        total_items = sum(meta.item_count for meta in self._registry.values())
        
        self._last_snapshot_time = time.time()
        
        return FunnelClusterSnapshot(
            active_funnels=len(active_funnels),
            idle_funnels=idle_count,
            total_items=total_items,
            funnel_ids=[meta.funnel_id for meta in self._registry.keys()]
        )
    
    def get_cluster_health(self) -> ClusterHealth:
        """获取集群健康状态"""
        return self._health
    
    def get_active_funnel_count(self) -> int:
        """获取当前活跃漏斗数量"""
        return self._active_count
    
    def is_at_capacity(self) -> bool:
        """检查是否达到容量上限"""
        return self._active_count >= self.nmax
    
    # ========== 统计信息 ==========
    
    def get_statistics(self) -> Dict[str, Any]:
        """获取集群统计信息"""
        return {
            "total_registered": len(self._registry),
            "active_count": self._active_count,
            "max_capacity": self.nmax,
            "create_count": self._create_count,
            "merge_count": self._merge_count,
            "recycle_count": self._recycle_count,
            "health": self._health.value,
        }


# ==================== 单元测试 ====================

if __name__ == "__main__":
    print("=" * 60)
    print("模块 02 - 动态子漏斗集群 F 单元测试")
    print("=" * 60)
    
    passed = 0
    failed = 0
    
    # --- TC02-01: 新场景事件，漏斗数 < Nmax，无相似漏斗 ---
    print("\n[TC02-01] 新场景, 漏斗数 < Nmax, 无相似漏斗")
    try:
        cluster = FunnelCluster(nmax=10)
        event = SceneEvent(
            event_id="evt_001",
            scene_tags=["厨房", "烹饪"],
            semantic_features=[1.0, 2.0, 3.0]
        )
        result = cluster.handle_scene_event(event)
        assert result["action"] == "create", "应触发创建操作"
        assert result["funnel_id"] is None, "尚未分配ID"
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # --- TC02-02: 新场景事件，存在相似漏斗 ---
    print("\n[TC02-02] 新场景, 存在相似度 > 阈值的已有漏斗")
    try:
        cluster = FunnelCluster(nmax=10)
        
        # 预付创建一个厨房相关漏斗
        cluster._register_funnel(FunnelMeta(
            funnel_id="funnel_kitchen",
            scene_tags=["厨房", "料理"],
            create_time=time.time(),
            last_access_time=time.time()
        ))
        
        event = SceneEvent(
            event_id="evt_002",
            scene_tags=["厨房", "烹饪"]
        )
        result = cluster.handle_scene_event(event)
        assert result["action"] == "reuse", "应复用已有漏斗"
        assert result["funnel_id"] == "funnel_kitchen", "应匹配到厨房漏斗"
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # --- TC02-03: 漏斗数 = Nmax，新场景无匹配 ---
    print("\n[TC02-03] 漏斗数 = Nmax, 新场景无匹配")
    try:
        cluster = FunnelCluster(nmax=3)
        
        # 填满漏斗
        for i in range(3):
            cluster._register_funnel(FunnelMeta(
                funnel_id=f"funnel_{i}",
                scene_tags=[f"tag_{i}"],
                create_time=time.time(),
                last_access_time=time.time()
            ))
        
        event = SceneEvent(
            event_id="evt_003",
            scene_tags=["全新场景"]
        )
        result = cluster.handle_scene_event(event)
        assert result["action"] == "force_reuse", "应强制复用"
        assert result["warning"] is not None, "应包含警告信息"
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # --- TC02-04: 收到01号合并指令 ---
    print("\n[TC02-04] 收到01号下发的合并指令")
    try:
        cluster = FunnelCluster(nmax=10)
        
        # 创建两个漏斗
        cluster._register_funnel(FunnelMeta(
            funnel_id="funnel_a",
            scene_tags=["客厅", "休闲"],
            create_time=time.time(),
            last_access_time=time.time()
        ))
        cluster._register_funnel(FunnelMeta(
            funnel_id="funnel_b",
            scene_tags=["客厅", "娱乐"],
            create_time=time.time(),
            last_access_time=time.time()
        ))
        
        result = cluster.process_schedule_signal(
            FunnelOperation.MERGE,
            funnel_a="funnel_a",
            funnel_b="funnel_b"
        )
        assert result["success"], "合并应成功"
        assert "merged_funnel_id" in result, "应返回合并后的ID"
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # --- TC02-05: 闲置漏斗检测 ---
    print("\n[TC02-05] 闲置漏斗超过 T_idle 未被访问")
    try:
        cluster = FunnelCluster(nmax=10)
        cluster.IDLE_TIMEOUT_SECONDS = 0  # 立即视为闲置
        
        cluster._register_funnel(FunnelMeta(
            funnel_id="idle_funnel",
            scene_tags=["test"],
            create_time=time.time() - 10000,
            last_access_time=time.time() - 10000
        ))
        
        idle_list = cluster.detect_idle_funnels()
        assert len(idle_list) == 1, "应检测到1个闲置漏斗"
        assert idle_list[0] == "idle_funnel", "闲置漏斗ID应正确"
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # --- TC02-06: 周期性快照上报 ---
    print("\n[TC02-06] 周期1秒生成快照")
    try:
        cluster = FunnelCluster(nmax=10)
        
        cluster._register_funnel(FunnelMeta(
            funnel_id="f1",
            scene_tags=["tag1"],
            create_time=time.time(),
            last_access_time=time.time()
        ))
        
        snapshot = cluster.generate_snapshot()
        assert snapshot.active_funnels == 1, "应有1个活跃漏斗"
        assert len(snapshot.funnel_ids) > 0, "漏斗ID列表应非空"
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # --- TC02-07: 创建失败处理 ---
    print("\n[TC02-07] 创建失败时复用默认漏斗")
    try:
        cluster = FunnelCluster(nmax=1)
        
        cluster._register_funnel(FunnelMeta(
            funnel_id="only_funnel",
            scene_tags=["default"],
            create_time=time.time(),
            last_access_time=time.time()
        ))
        
        event = SceneEvent(
            event_id="evt_007",
            scene_tags=["新场景"]
        )
        result = cluster.handle_scene_event(event)
        assert result["action"] == "force_reuse", "容量满应强制复用"
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # --- 测试结果汇总 ---
    print("\n" + "=" * 60)
    print(f"测试结果: {passed} PASS, {failed} FAIL")
    print("=" * 60)