#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
模块编号: 24
模块名称: Mem_Item_Unit（个体经验记忆条目结构化+入库校验）
所属分区: 四、记忆数据实体载体
核心职责: 定义经验记忆条目的标准数据结构，将原始事件数据封装为结构化 MemItem，并执行入库前的完整性校验

依赖模块: 49（唯一ID生成），54（外部信号适配），21（I₀ 初始赋值）
被依赖模块: 03/06/09/12/15（各层存储入口），26（晋升判定数据源），23（重要度计算数据源）
"""

from typing import Dict, List, Optional, Any
from dataclasses import dataclass, field
from enum import Enum
import time
import uuid


# ==================== 枚举定义 ====================

class EventType(Enum):
    """事件类型枚举"""
    SAFETY_THREAT = "安全威胁"
    USER_COMMAND = "用户指令"
    IMPORTANT_INTERACTION = "重要交互"
    SKILL_LEARNING = "技能学习"
    ENVIRONMENT_ANOMALY = "环境异常"
    ROUTINE_TASK = "常规任务"
    BACKGROUND_AWARENESS = "背景感知"
    SYSTEM_INTERNAL = "系统内部"
    UNKNOWN = "未知"


class MemItemStatus(Enum):
    """记忆条目状态"""
    ACTIVE = "active"
    PENDING_PROMOTION = "pending_promotion"
    ARCHIVED = "archived"
    DELETED = "deleted"


class SourcePath(Enum):
    """来源路径"""
    REGULAR_L1 = "regular_l1"
    DIRECT_L5 = "direct_l5"


class SafetyLabel(Enum):
    """安全标签"""
    SAFETY_BOTTOM = "安全底线"
    CORE_PREFERENCE = "核心偏好"
    KEY_EXPERIENCE = "关键经验"
    NONE = ""


# ==================== 标准数据结构定义 ====================

@dataclass
class MemItem:
    """
    标准记忆条目结构体
    
    这是 MLNF-Mem 系统中所有记忆条目的统一数据格式
    """
    # 必填字段
    mem_id: str                              # 全局唯一标识
    event_type: str                          # 事件类型
    semantic_desc: str                       # 事件语义描述
    funnel_id: str                           # 所属子漏斗 ID
    timestamp: float                         # 事件发生时间（毫秒精度）
    create_time: float = field(default_factory=time.time)  # 条目创建时间
    
    # 层级与重要度
    current_layer: str = "L1"                # 当前所在层级
    importance_i: float = 0.0                # 当前综合重要度
    base_importance_i0: float = 0.0          # 基础重要度
    significance_s: float = 0.0              # 显著性评分
    meaning_v: float = 0.0                   # 意义标签贡献值
    repeat_count_c: int = 0                  # 复用计数
    
    # 标签与安全
    bound_tags: List[str] = field(default_factory=list)      # 绑定的意义标签
    safety_label: str = ""                   # 安全标签
    lock_level: int = 0                      # 锁定级别 0-3
    
    # 来源与状态
    source_path: str = "regular_l1"          # 来源路径
    status: str = "active"                   # 当前状态
    last_access_time: float = field(default_factory=time.time)  # 最近访问时间
    
    # 可选字段
    sensor_data: Dict[str, Any] = field(default_factory=dict)  # 原始感知数据
    edit_history: List[Dict[str, Any]] = field(default_factory=list)  # 编辑历史
    scene_tags: List[str] = field(default_factory=list)        # 场景标签


@dataclass
class RawEventData:
    """原始事件数据 (来自MemoryBus或54号模块)"""
    event_type: str
    semantic_desc: str
    funnel_id: str
    timestamp: float = field(default_factory=time.time)
    raw_data: Dict[str, Any] = field(default_factory=dict)
    base_importance: float = 0.0
    significance_score: float = 0.0
    safety_label: str = ""
    source_path: str = "regular_l1"
    scene_tags: List[str] = field(default_factory=list)


@dataclass
class ValidationResult:
    """入库校验结果"""
    is_valid: bool
    mem_item: Optional[MemItem] = None
    error_code: Optional[str] = None
    error_detail: str = ""


# ==================== 主类定义 ====================

class Mem_Item_Unit:
    """
    个体经验记忆条目结构化与入库校验单元
    
    负责:
    1. 定义标准MemItem数据结构
    2. 将原始事件数据封装为结构化MemItem
    3. 执行入库前的完整性校验
    4. 处理必填字段检查、类型检查、值域检查、时间戳合理性检查
    """
    
    # 时间戳允许的未来偏差（秒）
    TIMESTAMP_FUTURE_TOLERANCE = 1.0
    
    # 语义描述最大长度
    MAX_DESC_LENGTH = 2000
    
    # 去重窗口（秒）
    DEDUP_WINDOW = 5.0
    
    def __init__(self):
        self.module_id = "24"
        self.module_name = "Mem_Item_Unit"
        
        # 近期事件指纹去重缓存
        self._recent_fingerprints: Dict[str, tuple] = {}
        
        # 统计
        self._total_processed = 0
        self._total_valid = 0
        self._total_invalid = 0
        self._total_duplicates = 0
        
        print(f"[{self.module_id}] 记忆条目结构化单元初始化完成")
    
    # ========== 核心处理 ==========
    
    def structure_and_validate(self, raw_event: RawEventData) -> ValidationResult:
        """
        将原始事件数据封装为结构化MemItem并校验
        
        校验流程:
        1. 必填字段检查
        2. 数据类型检查
        3. 值域检查
        4. 时间戳合理性检查
        
        Args:
            raw_event: 原始事件数据
            
        Returns:
            校验结果
        """
        self._total_processed += 1
        
        # 第一步: 必填字段检查
        missing_fields = self._check_required_fields(raw_event)
        if missing_fields:
            self._total_invalid += 1
            return ValidationResult(
                is_valid=False,
                error_code="MISSING_REQUIRED_FIELDS",
                error_detail=f"缺少必填字段: {', '.join(missing_fields)}"
            )
        
        # 第二步: 数据类型与值域校验
        type_errors = self._validate_types_and_ranges(raw_event)
        if type_errors:
            self._total_invalid += 1
            return ValidationResult(
                is_valid=False,
                error_code="TYPE_OR_RANGE_ERROR",
                error_detail=type_errors
            )
        
        # 第三步: 时间戳合理性检查
        time_error = self._validate_timestamp(raw_event.timestamp)
        if time_error:
            print(f"[{self.module_id}] 时间戳异常: {time_error}, 使用当前时间")
            raw_event.timestamp = time.time()
        
        # 第四步: 去重检查
        fingerprint = self._generate_fingerprint(raw_event)
        if fingerprint in self._recent_fingerprints:
            last_time, existing_mem_id = self._recent_fingerprints[fingerprint]
            if time.time() - last_time < self.DEDUP_WINDOW:
                self._total_duplicates += 1
                return ValidationResult(
                    is_valid=True,
                    mem_item=None,  # 去重时不返回新条目
                    error_code="DUPLICATE",
                    error_detail=f"事件去重, 已有条目: {existing_mem_id}"
                )
        
        # 第五步: 构建MemItem
        mem_item = self._build_mem_item(raw_event)
        
        # 第六步: 记录去重指纹
        self._recent_fingerprints[fingerprint] = (time.time(), mem_item.mem_id)
        
        self._total_valid += 1
        
        return ValidationResult(
            is_valid=True,
            mem_item=mem_item
        )
    
    # ========== 必填字段检查 ==========
    
    def _check_required_fields(self, event: RawEventData) -> List[str]:
        """
        检查必填字段
        
        必填字段: event_type, semantic_desc, funnel_id, timestamp
        
        Args:
            event: 原始事件数据
            
        Returns:
            缺失的字段名列表
        """
        missing = []
        
        if not event.event_type or not event.event_type.strip():
            missing.append("event_type")
        
        if not event.semantic_desc or not event.semantic_desc.strip():
            missing.append("semantic_desc")
        
        if not event.funnel_id or not event.funnel_id.strip():
            missing.append("funnel_id")
        
        if event.timestamp is None or event.timestamp <= 0:
            missing.append("timestamp")
        
        return missing
    
    # ========== 类型与值域校验 ==========
    
    def _validate_types_and_ranges(self, event: RawEventData) -> str:
        """
        校验数据类型和值域
        
        Args:
            event: 原始事件数据
            
        Returns:
            错误描述字符串，无错误返回空字符串
        """
        errors = []
        
        # EventType 枚举校验
        valid_types = {e.value for e in EventType}
        if event.event_type not in valid_types:
            # 不在枚举范围内，自动设置为"未知"类型
            print(f"[{self.module_id}] 未知事件类型: {event.event_type}, 设为'系统内部'")
            event.event_type = EventType.SYSTEM_INTERNAL.value
        
        # base_importance 范围校验
        if event.base_importance is not None:
            if event.base_importance < 0.0 or event.base_importance > 1.0:
                event.base_importance = max(0.0, min(1.0, event.base_importance))
                errors.append(f"base_importance 超出[0,1], 已钳位至{event.base_importance:.2f}")
        
        # significance_score 范围校验
        if event.significance_score is not None:
            if event.significance_score < 0.0 or event.significance_score > 1.0:
                event.significance_score = max(0.0, min(1.0, event.significance_score))
                errors.append(f"significance_score 超出[0,1], 已钳位至{event.significance_score:.2f}")
        
        # 语义描述长度检查
        if len(event.semantic_desc) > self.MAX_DESC_LENGTH:
            event.semantic_desc = event.semantic_desc[:self.MAX_DESC_LENGTH] + "..."
            errors.append(f"semantic_desc 超过最大长度{self.MAX_DESC_LENGTH}, 已截断")
        
        return "; ".join(errors) if errors else ""
    
    # ========== 时间戳校验 ==========
    
    def _validate_timestamp(self, timestamp: float) -> str:
        """
        校验时间戳合理性
        
        Args:
            timestamp: 事件时间戳
            
        Returns:
            错误描述，无错误返回空字符串
        """
        current_time = time.time()
        
        # 未来时间检查
        if timestamp > current_time + self.TIMESTAMP_FUTURE_TOLERANCE:
            return f"时间戳为未来时间(偏差{timestamp - current_time:.1f}秒)"
        
        # 过于久远的时间（超过1年）
        if timestamp < current_time - 365 * 86400:
            return f"时间戳过于久远(距今{(current_time - timestamp)/86400:.0f}天)"
        
        return ""
    
    # ========== 指纹生成（去重用） ==========
    
    def _generate_fingerprint(self, event: RawEventData) -> str:
        """
        生成事件指纹用于去重
        
        Args:
            event: 原始事件
            
        Returns:
            事件指纹字符串
        """
        # 基于事件类型 + 语义描述前50字符 + 漏斗ID
        desc_preview = event.semantic_desc[:50] if event.semantic_desc else ""
        return f"{event.event_type}|{desc_preview}|{event.funnel_id}"
    
    # ========== MemItem构建 ==========
    
    def _build_mem_item(self, event: RawEventData) -> MemItem:
        """
        基于原始事件构建标准MemItem结构体
        
        Args:
            event: 原始事件数据
            
        Returns:
            标准MemItem
        """
        # 生成唯一MemID（生产环境调用49号模块）
        mem_id = str(uuid.uuid4())
        
        now = time.time()
        
        # 构建MemItem
        item = MemItem(
            # 必填
            mem_id=mem_id,
            event_type=event.event_type,
            semantic_desc=event.semantic_desc,
            funnel_id=event.funnel_id,
            timestamp=event.timestamp,
            create_time=now,
            
            # 重要度
            current_layer="L1",
            importance_i=event.base_importance,
            base_importance_i0=event.base_importance,
            significance_s=event.significance_score,
            
            # 标签与安全
            safety_label=event.safety_label if event.safety_label else "",
            lock_level=self._determine_lock_level(event),
            
            # 来源与状态
            source_path=event.source_path if event.source_path else "regular_l1",
            status=MemItemStatus.ACTIVE.value,
            last_access_time=now,
            
            # 可选
            sensor_data=event.raw_data.get("sensor_data", {}),
            scene_tags=event.scene_tags if event.scene_tags else [],
        )
        
        return item
    
    # ========== 锁定级别判定 ==========
    
    def _determine_lock_level(self, event: RawEventData) -> int:
        """
        根据安全标签确定初始锁定级别
        
        Args:
            event: 原始事件数据
            
        Returns:
            锁定级别 0-3
        """
        if not event.safety_label:
            return 0
        
        lock_map = {
            SafetyLabel.SAFETY_BOTTOM.value: 3,
            SafetyLabel.CORE_PREFERENCE.value: 2,
            SafetyLabel.KEY_EXPERIENCE.value: 1,
        }
        
        return lock_map.get(event.safety_label, 0)
    
    # ========== 用户编辑处理 ==========
    
    def apply_user_edit(
        self, mem_item: MemItem, edit_data: Dict[str, Any]
    ) -> MemItem:
        """
        应用用户手动编辑 (来源: 模块50)
        
        编辑前自动保存快照到 edit_history
        
        Args:
            mem_item: 原有的MemItem
            edit_data: 编辑内容
            
        Returns:
            编辑后的MemItem
        """
        # 保存编辑前快照
        snapshot = {
            "mem_id": mem_item.mem_id,
            "event_type": mem_item.event_type,
            "semantic_desc": mem_item.semantic_desc,
            "importance_i": mem_item.importance_i,
            "bound_tags": list(mem_item.bound_tags),
            "edited_at": time.time()
        }
        mem_item.edit_history.append(snapshot)
        
        # 应用编辑
        if "semantic_desc" in edit_data:
            mem_item.semantic_desc = edit_data["semantic_desc"]
        if "importance_i" in edit_data:
            mem_item.importance_i = max(0.0, min(1.0, edit_data["importance_i"]))
        if "bound_tags" in edit_data:
            mem_item.bound_tags = edit_data["bound_tags"]
        if "safety_label" in edit_data:
            mem_item.safety_label = edit_data["safety_label"]
            mem_item.lock_level = self._determine_lock_level(RawEventData(
                event_type=mem_item.event_type,
                semantic_desc=mem_item.semantic_desc,
                funnel_id=mem_item.funnel_id,
                safety_label=edit_data["safety_label"]
            ))
        
        return mem_item
    
    # ========== 状态查询 ==========
    
    def get_statistics(self) -> Dict[str, Any]:
        """获取统计信息"""
        return {
            "total_processed": self._total_processed,
            "total_valid": self._total_valid,
            "total_invalid": self._total_invalid,
            "total_duplicates": self._total_duplicates,
            "dedup_cache_size": len(self._recent_fingerprints)
        }
    
    def cleanup_dedup_cache(self) -> int:
        """清理过期去重缓存"""
        now = time.time()
        expired = [
            fp for fp, (t, _) in self._recent_fingerprints.items()
            if now - t > self.DEDUP_WINDOW * 2
        ]
        for fp in expired:
            del self._recent_fingerprints[fp]
        return len(expired)


# ==================== 单元测试 ====================

if __name__ == "__main__":
    print("=" * 60)
    print("模块 24 - Mem_Item_Unit 单元测试")
    print("=" * 60)
    
    passed = 0
    failed = 0
    
    # TC24-01: 完整合法事件
    print("\n[TC24-01] 完整事件, 应成功结构化")
    try:
        unit = Mem_Item_Unit()
        event = RawEventData(
            event_type="常规任务",
            semantic_desc="打开客厅灯",
            funnel_id="funnel_001",
            timestamp=time.time(),
            base_importance=0.4
        )
        result = unit.structure_and_validate(event)
        assert result.is_valid, f"应有效, 错误={result.error_detail}"
        assert result.mem_item is not None, "应返回MemItem"
        assert result.mem_item.event_type == "常规任务"
        assert result.mem_item.current_layer == "L1"
        assert result.mem_item.status == "active"
        print(f"   MemID: {result.mem_item.mem_id[:8]}...")
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC24-02: 缺少必填字段
    print("\n[TC24-02] 缺少语义描述, 应拒绝")
    try:
        unit = Mem_Item_Unit()
        event = RawEventData(
            event_type="常规任务",
            semantic_desc="",          # 空
            funnel_id="funnel_001",
            timestamp=time.time()
        )
        result = unit.structure_and_validate(event)
        assert not result.is_valid, "应拒绝"
        assert result.error_code == "MISSING_REQUIRED_FIELDS"
        assert "semantic_desc" in result.error_detail
        print(f"   错误: {result.error_detail}")
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC24-03: 未知事件类型自动纠正
    print("\n[TC24-03] 未知事件类型, 自动设为'系统内部'")
    try:
        unit = Mem_Item_Unit()
        event = RawEventData(
            event_type="奇怪的事件类型",
            semantic_desc="测试",
            funnel_id="funnel_001",
            timestamp=time.time()
        )
        result = unit.structure_and_validate(event)
        assert result.is_valid, f"应仍有效, 错误={result.error_detail}"
        assert result.mem_item.event_type == "系统内部", f"应为'系统内部', 实际={result.mem_item.event_type}"
        print(f"   自动纠正为: {result.mem_item.event_type}")
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC24-04: 重要度超出范围钳位
    print("\n[TC24-04] base_importance=1.5, 钳位至1.0")
    try:
        unit = Mem_Item_Unit()
        event = RawEventData(
            event_type="重要交互",
            semantic_desc="测试",
            funnel_id="funnel_001",
            timestamp=time.time(),
            base_importance=1.5
        )
        result = unit.structure_and_validate(event)
        assert result.is_valid
        assert abs(result.mem_item.base_importance_i0 - 1.0) < 0.01, f"应钳位至1.0, 实际={result.mem_item.base_importance_i0}"
        print(f"   base_importance_i0={result.mem_item.base_importance_i0}")
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC24-05: 时间戳为未来时间，自动使用当前时间
    print("\n[TC24-05] 时间戳为未来1小时, 使用当前时间")
    try:
        unit = Mem_Item_Unit()
        future_time = time.time() + 3600
        event = RawEventData(
            event_type="常规任务",
            semantic_desc="测试",
            funnel_id="funnel_001",
            timestamp=future_time
        )
        result = unit.structure_and_validate(event)
        assert result.is_valid
        # 应该被修正为当前时间
        assert abs(result.mem_item.timestamp - time.time()) < 5.0, "应修正为当前时间"
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC24-06: 去重检查
    print("\n[TC24-06] 短时间内重复事件去重")
    try:
        unit = Mem_Item_Unit()
        event = RawEventData(
            event_type="安全威胁",
            semantic_desc="碰撞检测",
            funnel_id="funnel_001",
            timestamp=time.time()
        )
        r1 = unit.structure_and_validate(event)
        assert r1.is_valid and r1.mem_item is not None, "第一次应成功"
        
        # 重复事件
        r2 = unit.structure_and_validate(event)
        assert not r2.mem_item, "去重时应无新条目"
        assert r2.error_code == "DUPLICATE"
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC24-07: 安全标签确定锁定级别
    print("\n[TC24-07] 安全底线条目, 锁定级别=3")
    try:
        unit = Mem_Item_Unit()
        event = RawEventData(
            event_type="安全威胁",
            semantic_desc="紧急停止",
            funnel_id="funnel_001",
            timestamp=time.time(),
            safety_label="安全底线"
        )
        result = unit.structure_and_validate(event)
        assert result.is_valid
        assert result.mem_item.lock_level == 3, f"锁定级别应为3, 实际={result.mem_item.lock_level}"
        assert result.mem_item.safety_label == "安全底线"
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC24-08: 用户编辑自动保存快照
    print("\n[TC24-08] 用户编辑自动保存快照到edit_history")
    try:
        unit = Mem_Item_Unit()
        event = RawEventData(
            event_type="常规任务",
            semantic_desc="原始描述",
            funnel_id="funnel_001",
            timestamp=time.time()
        )
        result = unit.structure_and_validate(event)
        original = result.mem_item
        
        # 编辑
        edited = unit.apply_user_edit(original, {"semantic_desc": "编辑后的描述", "importance_i": 0.8})
        assert edited.semantic_desc == "编辑后的描述", "语义描述应更新"
        assert len(edited.edit_history) == 1, "应保存1条编辑历史"
        assert edited.edit_history[0]["semantic_desc"] == "原始描述", "历史应包含原始描述"
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC24-09: 语义描述超长截断
    print("\n[TC24-09] 语义描述超长, 自动截断")
    try:
        unit = Mem_Item_Unit()
        long_desc = "A" * 3000
        event = RawEventData(
            event_type="常规任务",
            semantic_desc=long_desc,
            funnel_id="funnel_001",
            timestamp=time.time()
        )
        result = unit.structure_and_validate(event)
        assert result.is_valid
        assert len(result.mem_item.semantic_desc) <= unit.MAX_DESC_LENGTH + 3, "应被截断"
        print(f"   截断后长度: {len(result.mem_item.semantic_desc)}")
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    print(f"\n测试结果: {passed} PASS, {failed} FAIL")