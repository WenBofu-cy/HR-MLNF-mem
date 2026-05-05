#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
模块编号: 10
模块名称: L3_MeaningBindUnit（意义标签绑定固化单元）
所属分区: 二、五层记忆分层存储集群 · L3 中期层
核心职责: 将身份、目标、安全底线相关的意义标签绑定至 L3 条目，固化长期价值锚点

依赖模块: 09（待绑定标签条目列表），19（意义标签价值驱动单元）
被依赖模块: 09（绑定结果回执），26（晋升条件判定参考）
"""

from typing import Dict, List, Optional, Any
from dataclasses import dataclass, field
from enum import Enum
import time


# ==================== 数据结构 ====================

@dataclass
class PendingBindItem:
    """待绑定标签条目 (来自模块09)"""
    mem_id: str
    semantic_desc: str
    event_type: str
    funnel_id: str
    importance: float = 0.0


@dataclass
class MeaningTag:
    """意义标签定义"""
    tag_name: str
    weight: float            # 标签权重 [0, 1]
    category: str = ""       # 标签类别: identity/goal/safety


@dataclass
class BindResult:
    """标签绑定结果"""
    mem_id: str
    bound_tags: List[str]
    tag_weights: Dict[str, float]
    success: bool
    error_msg: str = ""


@dataclass
class BindReport:
    """标签绑定统计报告"""
    total_items: int
    bound_count: int
    auto_bound_count: int
    manual_override_count: int
    timestamp: float = field(default_factory=time.time)


# ==================== 主类定义 ====================

class L3_MeaningBindUnit:
    """
    L3 意义标签绑定固化单元
    
    负责:
    1. 接收待绑定标签的L3条目
    2. 基于事件语义自动分配意义标签
    3. 处理用户自定义标签覆盖
    4. 返回绑定结果回执给09号模块
    """
    
    # 默认标签集 (出厂预置, 01号模块可通过配置覆盖)
    DEFAULT_TAGS: Dict[str, MeaningTag] = {
        "安全底线": MeaningTag(tag_name="安全底线", weight=1.0, category="safety"),
        "核心身份": MeaningTag(tag_name="核心身份", weight=0.9, category="identity"),
        "长期目标": MeaningTag(tag_name="长期目标", weight=0.8, category="goal"),
        "重要偏好": MeaningTag(tag_name="重要偏好", weight=0.7, category="identity"),
        "日常任务": MeaningTag(tag_name="日常任务", weight=0.3, category="goal"),
        "临时信息": MeaningTag(tag_name="临时信息", weight=0.1, category="goal"),
        "未分类": MeaningTag(tag_name="未分类", weight=0.1, category="goal"),
    }
    
    # 事件类型到默认标签的映射
    EVENT_TYPE_TAG_MAP: Dict[str, str] = {
        "安全威胁": "安全底线",
        "用户指令": "长期目标",
        "重要交互": "重要偏好",
        "技能学习": "长期目标",
        "环境异常": "安全底线",
        "常规任务": "日常任务",
        "背景感知": "临时信息",
        "系统内部": "临时信息",
    }
    
    # 最多为每个条目绑定的标签数量
    MAX_TAGS_PER_ITEM = 3
    
    def __init__(self):
        """初始化意义标签绑定单元"""
        self.module_id = "10"
        self.module_name = "L3_MeaningBindUnit"
        
        # 标签库 (系统预置 + 用户自定义)
        self._tag_library: Dict[str, MeaningTag] = dict(self.DEFAULT_TAGS)
        
        # 用户自定义标签 (覆盖系统标签)
        self._user_override_tags: Dict[str, Dict[str, str]] = {}
        
        # 统计信息
        self._total_bound = 0
        self._auto_bound = 0
        self._manual_overrides = 0
        
        print(f"[{self.module_id}] 意义标签绑定单元初始化完成, "
              f"标签库大小={len(self._tag_library)}")
    
    # ========== 标签库管理 ==========
    
    def update_tag_library(self, tags: Dict[str, MeaningTag]) -> None:
        """
        更新标签库 (来源: 模块01或模块19)
        
        Args:
            tags: 新增或更新的标签
        """
        self._tag_library.update(tags)
        print(f"[{self.module_id}] 标签库更新: 新增/更新 {len(tags)} 个标签")
    
    def add_user_override(
        self, mem_id: str, custom_tags: List[str]
    ) -> None:
        """
        添加用户自定义标签覆盖 (来源: 模块50)
        
        用户自定义标签优先级高于系统自动分配
        
        Args:
            mem_id: 记忆ID
            custom_tags: 用户指定的标签列表
        """
        self._user_override_tags[mem_id] = {
            "tags": custom_tags,
            "override_time": time.time()
        }
        self._manual_overrides += 1
        print(f"[{self.module_id}] 用户自定义标签: {mem_id} -> {custom_tags}")
    
    # ========== 核心绑定逻辑 ==========
    
    def bind_tags_for_items(
        self, pending_items: List[Dict[str, Any]]
    ) -> List[BindResult]:
        """
        为待绑定条目列表分配意义标签
        
        处理逻辑:
        1. 检查是否有用户自定义标签覆盖
        2. 若无覆盖, 则根据事件类型和语义描述自动分配
        3. 最多绑定 MAX_TAGS_PER_ITEM 个标签
        4. 返回绑定结果给09号模块
        
        Args:
            pending_items: 来自09号模块的待绑定条目列表
            
        Returns:
            绑定结果列表
        """
        results = []
        
        for item_data in pending_items:
            mem_id = item_data["mem_id"]
            
            # 优先检查用户自定义覆盖
            if mem_id in self._user_override_tags:
                override = self._user_override_tags[mem_id]
                custom_tags = override["tags"]
                
                # 验证自定义标签是否在标签库中
                valid_tags = [t for t in custom_tags if t in self._tag_library]
                invalid_tags = [t for t in custom_tags if t not in self._tag_library]
                
                if invalid_tags:
                    print(f"[{self.module_id}] 自定义标签不在库中: {invalid_tags}, "
                          f"将自动添加")
                    for t in invalid_tags:
                        self._tag_library[t] = MeaningTag(
                            tag_name=t, weight=0.5, category="identity"
                        )
                    valid_tags = custom_tags
                
                bound_weights = {
                    t: self._tag_library[t].weight for t in valid_tags
                }
                
                results.append(BindResult(
                    mem_id=mem_id,
                    bound_tags=valid_tags,
                    tag_weights=bound_weights,
                    success=True
                ))
                print(f"[{self.module_id}] 用户标签绑定: {mem_id} -> {valid_tags}")
                continue
            
            # 自动分配标签
            event_type = item_data.get("event_type", "系统内部")
            semantic_desc = item_data.get("semantic_desc", "")
            
            assigned_tags = self._auto_assign_tags(event_type, semantic_desc)
            bound_weights = {
                t: self._tag_library[t].weight for t in assigned_tags
            }
            
            self._auto_bound += 1
            results.append(BindResult(
                mem_id=mem_id,
                bound_tags=assigned_tags,
                tag_weights=bound_weights,
                success=True
            ))
            
            print(f"[{self.module_id}] 自动标签绑定: {mem_id} -> {assigned_tags}")
        
        self._total_bound += len(results)
        
        return results
    
    def _auto_assign_tags(
        self, event_type: str, semantic_desc: str
    ) -> List[str]:
        """
        基于事件类型和语义描述自动分配标签
        
        分配策略:
        1. 优先使用事件类型映射表
        2. 如果语义描述包含关键词, 补充额外的标签
        3. 最多返回 MAX_TAGS_PER_ITEM 个标签
        
        Args:
            event_type: 事件类型
            semantic_desc: 语义描述
            
        Returns:
            分配的标签列表
        """
        assigned = []
        
        # 阶段一: 基于事件类型的默认映射
        default_tag = self.EVENT_TYPE_TAG_MAP.get(event_type, "未分类")
        assigned.append(default_tag)
        
        # 阶段二: 基于语义关键词补充标签
        desc_lower = semantic_desc.lower()
        
        safety_keywords = ["安全", "危险", "受伤", "紧急", "碰撞", "跌落"]
        identity_keywords = ["我", "用户", "名字", "称呼", "角色"]
        goal_keywords = ["目标", "任务", "学习", "计划"]
        preference_keywords = ["喜欢", "偏好", "习惯", "经常"]
        
        if any(kw in desc_lower for kw in safety_keywords):
            if "安全底线" not in assigned:
                assigned.append("安全底线")
        
        if any(kw in desc_lower for kw in identity_keywords):
            if "核心身份" not in assigned:
                assigned.append("核心身份")
        
        if any(kw in desc_lower for kw in goal_keywords):
            if "长期目标" not in assigned:
                assigned.append("长期目标")
        
        if any(kw in desc_lower for kw in preference_keywords):
            if "重要偏好" not in assigned:
                assigned.append("重要偏好")
        
        # 限制最大标签数
        if len(assigned) > self.MAX_TAGS_PER_ITEM:
            # 按权重降序保留
            sorted_tags = sorted(
                assigned,
                key=lambda t: self._tag_library.get(t, MeaningTag(t, 0.0)).weight,
                reverse=True
            )
            assigned = sorted_tags[:self.MAX_TAGS_PER_ITEM]
        
        return assigned
    
    # ========== 晋升判定参考 ==========
    
    def get_v_value_for_promotion(self, mem_id: str, bound_tags: List[str]) -> float:
        """
        为模块26晋升判定提供V值 (意义标签权重)
        
        计算规则: V = max(已绑定标签的权重)
        
        Args:
            mem_id: 记忆ID
            bound_tags: 已绑定的标签列表
            
        Returns:
            V值 [0, 1]
        """
        if not bound_tags:
            return 0.0
        
        max_weight = 0.0
        for tag in bound_tags:
            tag_def = self._tag_library.get(tag)
            if tag_def:
                max_weight = max(max_weight, tag_def.weight)
        
        return max_weight
    
    # ========== 状态查询 ==========
    
    def get_tag_library(self) -> Dict[str, MeaningTag]:
        """获取当前标签库"""
        return dict(self._tag_library)
    
    def get_statistics(self) -> Dict[str, Any]:
        """获取统计信息"""
        return {
            "total_bound": self._total_bound,
            "auto_bound": self._auto_bound,
            "manual_overrides": self._manual_overrides,
            "tag_library_size": len(self._tag_library),
            "override_queue_size": len(self._user_override_tags)
        }
    
    def generate_report(self) -> BindReport:
        """生成标签绑定统计报告"""
        return BindReport(
            total_items=self._total_bound,
            bound_count=self._total_bound,
            auto_bound_count=self._auto_bound,
            manual_override_count=self._manual_overrides
        )


# ==================== 单元测试 ====================

if __name__ == "__main__":
    print("=" * 60)
    print("模块 10 - L3_MeaningBindUnit 单元测试")
    print("=" * 60)
    
    passed = 0
    failed = 0
    
    # --- TC10-01: 安全事件自动绑定 ---
    print("\n[TC10-01] 安全威胁事件, 自动绑定'安全底线'标签")
    try:
        unit = L3_MeaningBindUnit()
        pending = [
            {"mem_id": "mem_safety", "event_type": "安全威胁",
             "semantic_desc": "检测到碰撞风险", "funnel_id": "funnel_1", "importance": 0.95}
        ]
        results = unit.bind_tags_for_items(pending)
        assert len(results) == 1, "应有1个绑定结果"
        assert results[0].success, "绑定应成功"
        assert "安全底线" in results[0].bound_tags, "应包含安全底线标签"
        v = unit.get_v_value_for_promotion("mem_safety", results[0].bound_tags)
        assert v == 1.0, "安全底线标签的V值应为1.0"
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # --- TC10-02: 日常任务自动绑定 ---
    print("\n[TC10-02] 常规任务事件, 自动绑定'日常任务'标签")
    try:
        unit = L3_MeaningBindUnit()
        pending = [
            {"mem_id": "mem_daily", "event_type": "常规任务",
             "semantic_desc": "打扫客厅", "funnel_id": "funnel_1", "importance": 0.4}
        ]
        results = unit.bind_tags_for_items(pending)
        assert len(results) == 1, "应有1个绑定结果"
        assert "日常任务" in results[0].bound_tags, "应包含日常任务标签"
        v = unit.get_v_value_for_promotion("mem_daily", results[0].bound_tags)
        assert v == 0.3, "日常任务标签的V值应为0.3"
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # --- TC10-03: 用户自定义标签覆盖 ---
    print("\n[TC10-03] 用户自定义标签'重要回忆'覆盖自动标签")
    try:
        unit = L3_MeaningBindUnit()
        # 先设置用户自定义标签
        unit.add_user_override("mem_custom", ["重要偏好", "核心身份"])
        
        pending = [
            {"mem_id": "mem_custom", "event_type": "常规任务",
             "semantic_desc": "测试", "funnel_id": "funnel_1", "importance": 0.5}
        ]
        results = unit.bind_tags_for_items(pending)
        assert len(results) == 1, "应有1个绑定结果"
        assert "重要偏好" in results[0].bound_tags, "应包含重要偏好标签"
        assert "核心身份" in results[0].bound_tags, "应包含核心身份标签"
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # --- TC10-04: 语义关键词触发额外标签 ---
    print("\n[TC10-04] 语义含'喜欢'关键词, 补充'重要偏好'标签")
    try:
        unit = L3_MeaningBindUnit()
        pending = [
            {"mem_id": "mem_pref", "event_type": "重要交互",
             "semantic_desc": "用户喜欢安静的环境", "funnel_id": "funnel_1", "importance": 0.6}
        ]
        results = unit.bind_tags_for_items(pending)
        assert "重要偏好" in results[0].bound_tags, "应包含重要偏好标签"
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # --- TC10-05: 未知事件类型使用默认标签 ---
    print("\n[TC10-05] 未知事件类型, 使用'未分类'标签")
    try:
        unit = L3_MeaningBindUnit()
        pending = [
            {"mem_id": "mem_unknown", "event_type": "未知事件类型",
             "semantic_desc": "无法识别的事件", "funnel_id": "funnel_1", "importance": 0.2}
        ]
        results = unit.bind_tags_for_items(pending)
        assert "未分类" in results[0].bound_tags, "应包含未分类标签"
        v = unit.get_v_value_for_promotion("mem_unknown", results[0].bound_tags)
        assert v == 0.1, "未分类标签的V值应为0.1"
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # --- TC10-06: 多标签绑定(最多3个) ---
    print("\n[TC10-06] 多标签匹配时最多保留权重最高的3个")
    try:
        unit = L3_MeaningBindUnit()
        pending = [
            {"mem_id": "mem_multi", "event_type": "用户指令",
             "semantic_desc": "用户喜欢在安全的环境中学习新任务",
             "funnel_id": "funnel_1", "importance": 0.7}
        ]
        results = unit.bind_tags_for_items(pending)
        assert len(results) == 1, "应有1个绑定结果"
        assert len(results[0].bound_tags) <= unit.MAX_TAGS_PER_ITEM, \
            f"标签数不应超过{unit.MAX_TAGS_PER_ITEM}"
        print(f"   绑定的标签: {results[0].bound_tags}")
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # --- TC10-07: 自定义标签不在库中时自动添加 ---
    print("\n[TC10-07] 自定义标签不在标签库中, 自动添加")
    try:
        unit = L3_MeaningBindUnit()
        unit.add_user_override("mem_new_tag", ["全新的自定义标签"])
        
        pending = [
            {"mem_id": "mem_new_tag", "event_type": "常规任务",
             "semantic_desc": "测试", "funnel_id": "funnel_1", "importance": 0.5}
        ]
        results = unit.bind_tags_for_items(pending)
        assert "全新的自定义标签" in results[0].bound_tags, "应包含新标签"
        assert "全新的自定义标签" in unit._tag_library, "新标签应加入标签库"
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # --- TC10-08: V值计算(无标签时) ---
    print("\n[TC10-08] 无绑定标签时V值应为0")
    try:
        unit = L3_MeaningBindUnit()
        v = unit.get_v_value_for_promotion("mem_none", [])
        assert v == 0.0, "无标签时V值应为0"
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # --- 测试结果汇总 ---
    print("\n" + "=" * 60)
    print(f"测试结果: {passed} PASS, {failed} FAIL")
    print("=" * 60)