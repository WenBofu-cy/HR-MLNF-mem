#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
模块编号: 31
模块名称: Funnel_Create_Unit（新子漏斗动态创建单元）
所属分区: 五、核心运行规则执行单元
核心职责: 按需动态创建新的子漏斗实例，初始化漏斗元数据与资源分配，为场景化经验存储提供容器

依赖模块: 01（创建许可与全局规则），32（数量上限校验），49（唯一ID生成）
被依赖模块: 02（新漏斗注册），34（漏斗合并目标），33（闲置回收目标）
"""

from typing import Dict, List, Optional, Any
from dataclasses import dataclass, field
from enum import Enum
import time
import uuid


# ==================== 枚举定义 ====================

class FunnelPriority(Enum):
    """漏斗优先级"""
    NORMAL = "NORMAL"
    HIGH = "HIGH"


class FunnelStatus(Enum):
    """漏斗状态"""
    ACTIVE = "ACTIVE"
    IDLE = "IDLE"
    MERGED = "MERGED"


# ==================== 数据结构 ====================

@dataclass
class FunnelCreateRequest:
    """漏斗创建请求 (来自模块02)"""
    scene_tags: List[str] = field(default_factory=list)
    semantic_features: List[float] = field(default_factory=list)
    priority: str = "NORMAL"
    request_id: str = ""
    timestamp: float = field(default_factory=time.time)


@dataclass
class FunnelMeta:
    """子漏斗元数据"""
    funnel_id: str
    create_time: float = field(default_factory=time.time)
    last_access_time: float = field(default_factory=time.time)
    scene_tags: List[str] = field(default_factory=list)
    priority: str = "NORMAL"
    status: str = "ACTIVE"
    storage_allocated: int = 0
    max_capacity: int = 10 * 1024 * 1024
    memory_item_count: int = 0
    lifecycle: int = 0
    parent_funnel_id: Optional[str] = None
    related_funnel_ids: List[str] = field(default_factory=list)


@dataclass
class FunnelCreateResult:
    """漏斗创建结果 (返回给模块02)"""
    success: bool
    funnel_id: Optional[str] = None
    funnel_meta: Optional[FunnelMeta] = None
    error_code: Optional[str] = None
    error_message: str = ""


@dataclass
class CreateEventLog:
    """创建操作日志 (推送给模块55)"""
    funnel_id: str
    create_time: float = field(default_factory=time.time)
    scene_tags: List[str] = field(default_factory=list)
    initial_capacity: int = 0
    success: bool = True


# ==================== 预置场景模板 ====================

PRESET_SCENE_TEMPLATES: Dict[str, List[str]] = {
    "厨房": ["厨房", "烹饪", "食材", "火源", "水槽"],
    "客厅": ["客厅", "休闲", "娱乐", "沙发", "电视"],
    "卧室": ["卧室", "休息", "睡眠", "衣柜", "床"],
    "卫生间": ["卫生间", "洗漱", "水", "清洁"],
    "玄关": ["玄关", "出入", "鞋柜", "门"],
}


# ==================== 主类定义 ====================

class Funnel_Create_Unit:
    """
    新子漏斗动态创建单元
    
    负责:
    1. 接收02号模块的创建请求
    2. 向32号模块查询数量上限
    3. 调用49号模块生成唯一FunnelID
    4. 初始化漏斗元数据
    5. 分配初始存储资源
    6. 匹配预置场景模板补充标签
    7. 返回创建结果
    """
    
    # 默认配置
    DEFAULT_INITIAL_CAPACITY = 10 * 1024 * 1024       # 10MB
    DEFAULT_MAX_CAPACITY = 50 * 1024 * 1024           # 50MB
    DEFAULT_LIFECYCLE = 0                              # 0表示永久
    DEFAULT_PRIORITY = "NORMAL"
    
    # 去重窗口(秒)
    DEDUP_WINDOW = 5.0
    
    def __init__(self):
        self.module_id = "31"
        self.module_name = "Funnel_Create_Unit"
        
        # 全局规则参数
        self.default_capacity = self.DEFAULT_INITIAL_CAPACITY
        self.default_max_capacity = self.DEFAULT_MAX_CAPACITY
        self.default_lifecycle = self.DEFAULT_LIFECYCLE
        
        # 场景特征去重缓存: fingerprint -> (timestamp, funnel_id)
        self._recent_creations: Dict[str, tuple] = {}
        
        # 统计
        self._total_created = 0
        self._total_rejected = 0
        
        print(f"[{self.module_id}] 新子漏斗动态创建单元初始化完成")
    
    # ========== 全局规则更新 ==========
    
    def update_global_rules(self, rules: Dict[str, Any]) -> None:
        """
        更新全局规则参数 (来源: 模块01)
        
        Args:
            rules: 包含默认容量、生命周期等参数
        """
        if "default_capacity" in rules:
            self.default_capacity = rules["default_capacity"]
        if "default_max_capacity" in rules:
            self.default_max_capacity = rules["default_max_capacity"]
        if "default_lifecycle" in rules:
            self.default_lifecycle = rules["default_lifecycle"]
        
        print(f"[{self.module_id}] 全局规则更新: "
              f"默认容量={self.default_capacity}, "
              f"生命周期={self.default_lifecycle}")
    
    # ========== 核心创建流程 ==========
    
    def create_funnel(
        self,
        request: FunnelCreateRequest,
        nmax_check_passed: bool = True,
        current_funnel_count: int = 0,
        nmax: int = 100
    ) -> FunnelCreateResult:
        """
        创建新的子漏斗实例
        
        处理流程:
        1. 检查数量上限
        2. 去重检查
        3. 生成唯一FunnelID
        4. 初始化元数据
        5. 匹配预置场景模板
        6. 分配存储资源
        7. 返回创建结果
        
        Args:
            request: 创建请求
            nmax_check_passed: 数量上限校验是否通过 (模拟32号模块)
            current_funnel_count: 当前漏斗数量
            nmax: 漏斗数量上限
            
        Returns:
            创建结果
        """
        # 数量上限校验
        if not nmax_check_passed or current_funnel_count >= nmax:
            self._total_rejected += 1
            return FunnelCreateResult(
                success=False,
                error_code="NMAX_REACHED",
                error_message=f"漏斗数量已达上限 ({current_funnel_count}/{nmax})"
            )
        
        # 去重检查
        fingerprint = self._generate_fingerprint(request)
        if fingerprint in self._recent_creations:
            last_time, existing_id = self._recent_creations[fingerprint]
            if time.time() - last_time < self.DEDUP_WINDOW:
                print(f"[{self.module_id}] 创建去重: 返回已有漏斗 {existing_id}")
                return FunnelCreateResult(
                    success=True,
                    funnel_id=existing_id,
                    error_code="DEDUP_REUSED",
                    error_message=f"重复创建请求, 复用已有漏斗 {existing_id}"
                )
        
        # 生成唯一FunnelID (生产环境调用49号模块)
        funnel_id = self._generate_funnel_id()
        
        # 场景标签处理
        scene_tags = list(request.scene_tags) if request.scene_tags else ["未分类"]
        
        # 匹配预置场景模板
        enriched_tags = self._enrich_tags_from_templates(scene_tags)
        
        # 确定优先级
        priority = request.priority if request.priority in ("NORMAL", "HIGH") else "NORMAL"
        
        # 初始化漏斗元数据
        now = time.time()
        meta = FunnelMeta(
            funnel_id=funnel_id,
            create_time=now,
            last_access_time=now,
            scene_tags=enriched_tags,
            priority=priority,
            status=FunnelStatus.ACTIVE.value,
            storage_allocated=self.default_capacity,
            max_capacity=self.default_max_capacity,
            lifecycle=self.default_lifecycle,
            parent_funnel_id=None,
            related_funnel_ids=[]
        )
        
        # 记录去重指纹
        self._recent_creations[fingerprint] = (now, funnel_id)
        
        self._total_created += 1
        
        print(f"[{self.module_id}] 新漏斗创建成功: {funnel_id} | "
              f"标签={enriched_tags}, 优先级={priority}")
        
        return FunnelCreateResult(
            success=True,
            funnel_id=funnel_id,
            funnel_meta=meta,
            error_message=""
        )
    
    # ========== 辅助方法 ==========
    
    def _generate_funnel_id(self) -> str:
        """
        生成唯一漏斗ID
        
        生产环境调用49号模块, 此处使用本地UUID作为备用
        
        Returns:
            唯一ID
        """
        return f"F-{uuid.uuid4().hex[:12]}"
    
    def _generate_fingerprint(self, request: FunnelCreateRequest) -> str:
        """
        生成场景特征指纹用于去重
        
        Args:
            request: 创建请求
            
        Returns:
            指纹字符串
        """
        tags_str = ",".join(sorted(request.scene_tags)) if request.scene_tags else "no_tags"
        priority_str = request.priority
        return f"{tags_str}|{priority_str}"
    
    def _enrich_tags_from_templates(self, scene_tags: List[str]) -> List[str]:
        """
        从预置场景模板中补充初始标签
        
        Args:
            scene_tags: 原始场景标签
            
        Returns:
            补充后的标签列表
        """
        enriched = set(scene_tags)
        
        # 检查是否匹配模板
        for template_name, template_tags in PRESET_SCENE_TEMPLATES.items():
            if template_name in enriched:
                enriched.update(template_tags)
                break
        
        # 限制最大标签数
        result = list(enriched)
        max_tags = 10
        if len(result) > max_tags:
            result = result[:max_tags]
        
        return result
    
    # ========== 日志生成 ==========
    
    def generate_create_log(self, result: FunnelCreateResult) -> CreateEventLog:
        """
        生成创建操作日志 (推送给55号模块)
        
        Args:
            result: 创建结果
            
        Returns:
            日志条目
        """
        tags = result.funnel_meta.scene_tags if result.funnel_meta else []
        capacity = result.funnel_meta.storage_allocated if result.funnel_meta else 0
        
        return CreateEventLog(
            funnel_id=result.funnel_id or "unknown",
            scene_tags=tags,
            initial_capacity=capacity,
            success=result.success
        )
    
    # ========== 缓存管理 ==========
    
    def cleanup_dedup_cache(self) -> int:
        """清理过期去重缓存"""
        now = time.time()
        expired = [
            fp for fp, (t, _) in self._recent_creations.items()
            if now - t > self.DEDUP_WINDOW * 2
        ]
        for fp in expired:
            del self._recent_creations[fp]
        return len(expired)
    
    # ========== 状态查询 ==========
    
    def get_statistics(self) -> Dict[str, Any]:
        """获取统计信息"""
        return {
            "total_created": self._total_created,
            "total_rejected": self._total_rejected,
            "dedup_cache_size": len(self._recent_creations),
            "default_capacity": self.default_capacity,
            "default_lifecycle": self.default_lifecycle
        }


# ==================== 单元测试 ====================

if __name__ == "__main__":
    print("=" * 60)
    print("模块 31 - Funnel_Create_Unit 单元测试")
    print("=" * 60)
    
    passed = 0
    failed = 0
    
    # TC31-01: 正常创建漏斗
    print("\n[TC31-01] 创建新漏斗: 场景标签=[厨房, 烹饪], 数量校验通过")
    try:
        unit = Funnel_Create_Unit()
        request = FunnelCreateRequest(
            scene_tags=["厨房", "烹饪"],
            priority="NORMAL",
            request_id="req_001"
        )
        result = unit.create_funnel(
            request,
            nmax_check_passed=True,
            current_funnel_count=20,
            nmax=100
        )
        assert result.success, f"应成功, 错误={result.error_message}"
        assert result.funnel_id is not None, "应返回FunnelID"
        assert result.funnel_meta is not None, "应返回元数据"
        assert "厨房" in result.funnel_meta.scene_tags, "应包含厨房相关标签"
        assert result.funnel_meta.status == "ACTIVE", "状态应为ACTIVE"
        assert unit._total_created == 1
        print(f"   FunnelID: {result.funnel_id}")
        print(f"   标签: {result.funnel_meta.scene_tags}")
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC31-02: 数量上限拒绝
    print("\n[TC31-02] 漏斗数量已达上限Nmax, 应拒绝创建")
    try:
        unit = Funnel_Create_Unit()
        request = FunnelCreateRequest(
            scene_tags=["测试场景"],
            priority="NORMAL"
        )
        result = unit.create_funnel(
            request,
            nmax_check_passed=False,
            current_funnel_count=100,
            nmax=100
        )
        assert not result.success, "应拒绝"
        assert result.error_code == "NMAX_REACHED", f"错误码应为NMAX_REACHED, 实际={result.error_code}"
        assert unit._total_rejected == 1
        print(f"   错误: {result.error_message}")
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC31-03: 空标签使用默认标签
    print("\n[TC31-03] 场景标签为空, 应使用默认标签'未分类'")
    try:
        unit = Funnel_Create_Unit()
        request = FunnelCreateRequest(
            scene_tags=[],
            priority="NORMAL"
        )
        result = unit.create_funnel(request)
        assert result.success, "应创建成功"
        assert result.funnel_meta is not None
        assert "未分类" in result.funnel_meta.scene_tags, f"应包含'未分类'标签, 实际={result.funnel_meta.scene_tags}"
        print(f"   标签: {result.funnel_meta.scene_tags}")
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC31-04: 匹配预置场景模板
    print("\n[TC31-04] 标签'客厅'触发预置模板补充")
    try:
        unit = Funnel_Create_Unit()
        request = FunnelCreateRequest(
            scene_tags=["客厅", "休闲"],
            priority="NORMAL"
        )
        result = unit.create_funnel(request)
        assert result.success, "应创建成功"
        tags = result.funnel_meta.scene_tags
        assert "沙发" in tags, f"应补充'沙发'标签, 实际={tags}"
        assert len(tags) >= 2, f"标签数应 >= 2, 实际={len(tags)}"
        print(f"   补充后标签: {tags}")
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC31-05: 短时间内去重
    print("\n[TC31-05] 5秒内重复创建请求, 应去重")
    try:
        unit = Funnel_Create_Unit()
        request = FunnelCreateRequest(
            scene_tags=["厨房", "清洁"],
            priority="HIGH"
        )
        r1 = unit.create_funnel(request)
        r2 = unit.create_funnel(request)  # 相同请求
        
        assert r2.success, "去重应返回成功"
        assert r2.error_code == "DEDUP_REUSED", f"应为DEDUP_REUSED, 实际={r2.error_code}"
        assert r2.funnel_id == r1.funnel_id, "应返回相同的FunnelID"
        print(f"   首次: {r1.funnel_id}, 去重: {r2.funnel_id}")
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC31-06: 高优先级漏斗
    print("\n[TC31-06] 创建高优先级漏斗")
    try:
        unit = Funnel_Create_Unit()
        request = FunnelCreateRequest(
            scene_tags=["安全", "紧急"],
            priority="HIGH"
        )
        result = unit.create_funnel(request)
        assert result.success, "应创建成功"
        assert result.funnel_meta.priority == "HIGH", f"优先级应为HIGH, 实际={result.funnel_meta.priority}"
        print(f"   优先级: {result.funnel_meta.priority}")
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC31-07: 创建日志生成
    print("\n[TC31-07] 生成创建操作日志")
    try:
        unit = Funnel_Create_Unit()
        request = FunnelCreateRequest(
            scene_tags=["测试"],
            priority="NORMAL"
        )
        result = unit.create_funnel(request)
        log = unit.generate_create_log(result)
        assert log.funnel_id == result.funnel_id, "日志ID应一致"
        assert log.success, "日志应记录成功"
        print(f"   日志: {log.funnel_id}, 标签={log.scene_tags}")
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC31-08: 统计信息
    print("\n[TC31-08] 统计信息检查")
    try:
        unit = Funnel_Create_Unit()
        stats = unit.get_statistics()
        assert "total_created" in stats
        assert "default_capacity" in stats, "应包含默认容量配置"
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    print(f"\n测试结果: {passed} PASS, {failed} FAIL")