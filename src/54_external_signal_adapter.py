#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
模块编号: 54
模块名称: External_Signal_Adapter（跨系统感知数据标准化适配器）
所属分区: 九、记忆安全、权限、运维单元
核心职责: 将ECC认知层及其他外部系统的多模态感知数据转换为MLNF-Mem内部统一的标准记忆事件格式，完成数据清洗、标准化、语义标注与质量评估，作为外部信号进入记忆系统的唯一入口适配层

依赖模块: 21（I₀初始赋值参考），24（结构化条目写入），49（ID预生成）
被依赖模块: 03（标准化事件输入），24（标准化后数据写入），55（适配日志归档）
"""

from typing import Dict, List, Optional, Any
from dataclasses import dataclass, field
from enum import Enum
import time


# ==================== 枚举定义 ====================

class SignalSource(Enum):
    """外部信号来源"""
    ECC_PERCEPTION = "ecc_perception"           # ECC环境感知
    USER_INTERACTION = "user_interaction"       # 用户交互
    SYSTEM_INTERNAL = "system_internal"         # 系统内部事件
    EXTERNAL_API = "external_api"               # 外部系统API调用


class StandardEventType(Enum):
    """标准事件类型"""
    SAFETY_THREAT = "安全威胁"
    USER_COMMAND = "用户指令"
    IMPORTANT_INTERACTION = "重要交互"
    SKILL_LEARNING = "技能学习"
    ENVIRONMENT_ANOMALY = "环境异常"
    ROUTINE_TASK = "常规任务"
    BACKGROUND_AWARENESS = "背景感知"
    SYSTEM_INTERNAL = "系统内部"


class EventPriority(Enum):
    """事件优先级"""
    LOW = "LOW"
    NORMAL = "NORMAL"
    HIGH = "HIGH"
    CRITICAL = "CRITICAL"


class SafetyRelevance(Enum):
    """安全相关性"""
    NONE = "NONE"
    LOW = "LOW"
    MEDIUM = "MEDIUM"
    HIGH = "HIGH"
    CRITICAL = "CRITICAL"


# ==================== 数据结构 ====================

@dataclass
class RawExternalSignal:
    """原始外部信号"""
    source: SignalSource
    sensor_type: str = ""                       # 传感器类型
    raw_data: Dict[str, Any] = field(default_factory=dict)
    confidence: float = 0.5                     # 数据置信度
    timestamp: float = field(default_factory=time.time)
    priority: EventPriority = EventPriority.NORMAL
    auth_credential: str = ""                   # 认证凭证（外部API）


@dataclass
class StandardMemoryEvent:
    """标准化记忆事件（输出到模块24）"""
    event_type: StandardEventType
    semantic_desc: str = ""
    scene_tags: List[str] = field(default_factory=list)
    sensor_data: Dict[str, Any] = field(default_factory=dict)
    timestamp: float = field(default_factory=time.time)
    confidence: float = 0.5
    priority: EventPriority = EventPriority.NORMAL
    source: SignalSource = SignalSource.ECC_PERCEPTION
    funnel_hint: str = ""                       # 建议的目标漏斗ID
    safety_relevance: SafetyRelevance = SafetyRelevance.NONE
    quality_score: float = 0.5                  # 数据质量评分 [0, 1]


@dataclass
class AdapterConfig:
    """适配规则配置（来源: 模块01）"""
    # 数据类型映射表
    type_mapping: Dict[str, StandardEventType] = field(default_factory=dict)
    # 必填字段清单
    required_fields: List[str] = field(default_factory=lambda: [
        "source", "raw_data", "timestamp"
    ])
    # 质量评分阈值（低于此值拒绝适配）
    quality_threshold: float = 0.3
    # 质量评分各维度权重
    quality_weights: Dict[str, float] = field(default_factory=lambda: {
        "completeness": 0.35,   # 完整性
        "confidence": 0.30,     # 置信度
        "timeliness": 0.20,     # 时效性
        "consistency": 0.15,    # 一致性
    })


@dataclass
class AdaptationResult:
    """适配结果"""
    success: bool
    standard_event: Optional[StandardMemoryEvent] = None
    error_message: str = ""
    quality_score: float = 0.0


@dataclass
class AdapterStats:
    """适配器统计报告"""
    total_received: int
    total_adapted: int
    total_rejected: int
    by_source: Dict[str, int] = field(default_factory=dict)
    avg_quality_score: float = 0.0
    avg_adaptation_time_ms: float = 0.0


# ==================== 数据类型映射表（出厂预置） ====================

DEFAULT_TYPE_MAPPING: Dict[str, StandardEventType] = {
    "obstacle_detection": StandardEventType.SAFETY_THREAT,
    "collision_warning": StandardEventType.SAFETY_THREAT,
    "fall_risk": StandardEventType.SAFETY_THREAT,
    "voice_command": StandardEventType.USER_COMMAND,
    "gesture_command": StandardEventType.USER_COMMAND,
    "user_touch": StandardEventType.IMPORTANT_INTERACTION,
    "close_interaction": StandardEventType.IMPORTANT_INTERACTION,
    "emotional_exchange": StandardEventType.IMPORTANT_INTERACTION,
    "demonstration": StandardEventType.SKILL_LEARNING,
    "imitation": StandardEventType.SKILL_LEARNING,
    "new_skill_acquired": StandardEventType.SKILL_LEARNING,
    "temperature_change": StandardEventType.ENVIRONMENT_ANOMALY,
    "light_change": StandardEventType.ENVIRONMENT_ANOMALY,
    "abnormal_sound": StandardEventType.ENVIRONMENT_ANOMALY,
    "housework": StandardEventType.ROUTINE_TASK,
    "object_transport": StandardEventType.ROUTINE_TASK,
    "switch_operation": StandardEventType.ROUTINE_TASK,
    "environment_modeling": StandardEventType.BACKGROUND_AWARENESS,
    "object_recognition": StandardEventType.BACKGROUND_AWARENESS,
    "spatial_scanning": StandardEventType.BACKGROUND_AWARENESS,
    "system_startup": StandardEventType.SYSTEM_INTERNAL,
    "module_status": StandardEventType.SYSTEM_INTERNAL,
    "self_check": StandardEventType.SYSTEM_INTERNAL,
}


# ==================== 安全关键词 ====================

SAFETY_KEYWORDS = [
    "安全", "危险", "受伤", "紧急", "碰撞", "跌落", "火灾", "烫伤",
    "摔倒", "触电", "窒息", "中毒", "切割", "夹伤"
]


# ==================== 主类定义 ====================

class External_Signal_Adapter:
    """
    跨系统感知数据标准化适配器
    
    负责:
    1. 接收ECC认知层及其他外部系统的多模态感知数据
    2. 按数据类型映射表确定标准事件类型
    3. 数据标准化处理：
       - 图像数据: 提取物体标签和空间位置
       - 音频数据: 提取语义文本和情感标签
       - 触觉数据: 提取力度等级和接触类型
       - IMU数据: 提取姿态变化和加速度特征
    4. 自动生成语义描述
    5. 计算数据质量评分
    6. 质量过滤后输出标准化记忆事件至24号模块
    7. 外部API调用的认证凭证校验
    """
    
    # 高频事件限流阈值（次/秒）
    HIGH_FREQ_LIMIT = 1000
    
    # 低置信度阈值
    LOW_CONFIDENCE_THRESHOLD = 0.1
    
    def __init__(self):
        self.module_id = "54"
        self.module_name = "External_Signal_Adapter"
        
        # 适配配置
        self.config = AdapterConfig(
            type_mapping=dict(DEFAULT_TYPE_MAPPING)
        )
        
        # 最近适配事件时间戳（用于限流）
        self._recent_adapt_times: List[float] = []
        
        # 统计
        self._total_received = 0
        self._total_adapted = 0
        self._total_rejected = 0
        self._by_source: Dict[str, int] = {}
        self._total_adapt_time: float = 0.0
        
        print(f"[{self.module_id}] 跨系统感知数据标准化适配器初始化完成")
    
    # ==================== 配置更新 ====================
    
    def update_type_mapping(self, new_mappings: Dict[str, str]) -> None:
        """
        更新数据类型映射表（来源: 01号模块）
        
        Args:
            new_mappings: 传感器类型 → 标准事件类型字符串
        """
        for sensor_type, event_type_str in new_mappings.items():
            try:
                self.config.type_mapping[sensor_type] = StandardEventType(event_type_str)
            except ValueError:
                print(f"[{self.module_id}] 未知事件类型: {event_type_str}, 跳过")
        
        print(f"[{self.module_id}] 类型映射表更新: {len(new_mappings)}项")
    
    def update_quality_threshold(self, threshold: float) -> None:
        """更新质量评分阈值"""
        self.config.quality_threshold = max(0.0, min(1.0, threshold))
    
    # ==================== 核心适配流程 ====================
    
    def adapt(self, signal: RawExternalSignal) -> AdaptationResult:
        """
        将原始外部信号适配为标准化记忆事件
        
        处理流程:
        1. 验证必填字段
        2. 认证校验（外部API）
        3. 数据类型映射
        4. 数据标准化处理
        5. 生成语义描述
        6. 计算质量评分
        7. 质量过滤
        8. 返回标准化事件
        
        Args:
            signal: 原始外部信号
            
        Returns:
            适配结果
        """
        start_time = time.time()
        self._total_received += 1
        
        # 记录来源分布
        source_name = signal.source.value
        self._by_source[source_name] = self._by_source.get(source_name, 0) + 1
        
        # 限流检查
        if not self._check_rate_limit():
            self._total_rejected += 1
            return AdaptationResult(
                success=False,
                error_message="适配频率过高，已限流"
            )
        
        # 第一步: 认证校验（外部API）
        if signal.source == SignalSource.EXTERNAL_API:
            if not self._verify_credential(signal.auth_credential):
                self._total_rejected += 1
                return AdaptationResult(
                    success=False,
                    error_message="外部API认证凭证无效"
                )
        
        # 第二步: 数据类型映射
        sensor_type = signal.sensor_type
        event_type = self.config.type_mapping.get(
            sensor_type, StandardEventType.SYSTEM_INTERNAL
        )
        
        # 未知传感器类型的告警处理
        if sensor_type not in self.config.type_mapping:
            print(f"[{self.module_id}] 未知传感器类型: {sensor_type}, 默认归为系统内部事件")
        
        # 第三步: 数据标准化处理
        standardized_data = self._standardize_data(signal)
        
        # 第四步: 生成语义描述
        semantic_desc = self._generate_semantic_description(
            signal.source, sensor_type, signal.raw_data
        )
        
        # 第五步: 提取场景标签
        scene_tags = self._extract_scene_tags(signal.raw_data)
        
        # 第六步: 确定事件优先级
        priority = self._determine_priority(event_type, signal.confidence)
        
        # 第七步: 评估安全相关性
        safety_relevance = self._assess_safety_relevance(
            event_type, semantic_desc
        )
        
        # 第八步: 计算数据质量评分
        quality_score = self._calculate_quality_score(signal)
        
        # 第九步: 质量过滤
        if quality_score < self.config.quality_threshold:
            self._total_rejected += 1
            return AdaptationResult(
                success=False,
                error_message=f"数据质量评分不足 ({quality_score:.2f} < {self.config.quality_threshold})",
                quality_score=quality_score
            )
        
        # 第十步: 构建标准化事件
        standard_event = StandardMemoryEvent(
            event_type=event_type,
            semantic_desc=semantic_desc,
            scene_tags=scene_tags,
            sensor_data=standardized_data,
            timestamp=signal.timestamp,
            confidence=signal.confidence,
            priority=priority,
            source=signal.source,
            safety_relevance=safety_relevance,
            quality_score=quality_score
        )
        
        # 更新统计
        self._total_adapted += 1
        elapsed_ms = (time.time() - start_time) * 1000
        self._total_adapt_time += elapsed_ms
        
        print(f"[{self.module_id}] 适配成功: {sensor_type} → {event_type.value} "
              f"(质量={quality_score:.2f}, 耗时={elapsed_ms:.1f}ms)")
        
        return AdaptationResult(
            success=True,
            standard_event=standard_event,
            quality_score=quality_score
        )
    
    # ==================== 数据标准化 ====================
    
    def _standardize_data(self, signal: RawExternalSignal) -> Dict[str, Any]:
        """
        对不同类型的感知数据进行标准化处理
        
        Args:
            signal: 原始信号
            
        Returns:
            标准化后的数据字典
        """
        raw = signal.raw_data
        sensor = signal.sensor_type
        
        # 图像数据: 提取物体标签和空间位置
        if sensor in ("camera", "image", "visual"):
            return {
                "detected_objects": raw.get("objects", []),
                "positions": raw.get("positions", []),
                "image_features": raw.get("features", [])
            }
        
        # 音频数据: 提取语义文本和情感标签
        if sensor in ("microphone", "audio", "voice"):
            return {
                "transcript": raw.get("transcript", ""),
                "emotion_label": raw.get("emotion", "neutral"),
                "volume_level": raw.get("volume", 0.5)
            }
        
        # 触觉数据: 提取力度等级和接触类型
        if sensor in ("touch", "tactile", "contact"):
            return {
                "force_level": raw.get("force", 0.0),
                "contact_type": raw.get("contact_type", "unknown"),
                "duration_ms": raw.get("duration", 0)
            }
        
        # IMU数据: 提取姿态变化和加速度特征
        if sensor in ("imu", "gyroscope", "accelerometer"):
            return {
                "acceleration": raw.get("acceleration", []),
                "angular_velocity": raw.get("angular_velocity", []),
                "orientation": raw.get("orientation", [])
            }
        
        # 其他类型直接透传
        return dict(raw)
    
    # ==================== 语义描述生成 ====================
    
    def _generate_semantic_description(
        self, source: SignalSource, sensor_type: str, raw_data: Dict[str, Any]
    ) -> str:
        """
        自动生成语义描述
        
        Args:
            source: 信号来源
            sensor_type: 传感器类型
            raw_data: 原始数据
            
        Returns:
            语义描述文本
        """
        # 根据来源和传感器类型组合生成
        parts = [f"[{source.value}]"]
        
        if sensor_type:
            parts.append(f"传感器={sensor_type}")
        
        # 从原始数据中提取关键信息
        if "transcript" in raw_data:
            parts.append(f"语音内容='{raw_data['transcript'][:50]}'")
        if "objects" in raw_data:
            objects = raw_data["objects"][:3]
            parts.append(f"检测物体={objects}")
        if "force" in raw_data:
            parts.append(f"力度={raw_data['force']:.2f}")
        if "emotion" in raw_data:
            parts.append(f"情感={raw_data['emotion']}")
        
        return " | ".join(parts)
    
    # ==================== 场景标签提取 ====================
    
    def _extract_scene_tags(self, raw_data: Dict[str, Any]) -> List[str]:
        """
        从原始数据中提取场景标签
        
        Args:
            raw_data: 原始数据
            
        Returns:
            场景标签列表
        """
        tags = set()
        
        # 从检测物体推断场景
        objects = raw_data.get("objects", [])
        scene_keywords = {
            "厨房": ["灶台", "水槽", "冰箱", "锅", "碗"],
            "客厅": ["沙发", "电视", "茶几", "遥控器"],
            "卧室": ["床", "衣柜", "枕头", "被子"],
        }
        
        for scene, keywords in scene_keywords.items():
            if any(kw in str(objects) for kw in keywords):
                tags.add(scene)
        
        # 从语音内容推断
        transcript = raw_data.get("transcript", "")
        if any(kw in transcript for kw in ["做饭", "烹饪", "炒菜"]):
            tags.add("厨房")
        if any(kw in transcript for kw in ["打扫", "清洁", "整理"]):
            tags.add("清洁")
        
        return list(tags) if tags else ["通用场景"]
    
    # ==================== 优先级判定 ====================
    
    def _determine_priority(
        self, event_type: StandardEventType, confidence: float
    ) -> EventPriority:
        """
        根据事件类型和置信度确定优先级
        
        Args:
            event_type: 标准事件类型
            confidence: 置信度
            
        Returns:
            事件优先级
        """
        # 安全威胁始终最高优先级
        if event_type == StandardEventType.SAFETY_THREAT:
            return EventPriority.CRITICAL
        
        # 用户指令和重要交互为高优先级
        if event_type in (StandardEventType.USER_COMMAND,
                          StandardEventType.IMPORTANT_INTERACTION):
            return EventPriority.HIGH
        
        # 低置信度事件降低优先级
        if confidence < self.LOW_CONFIDENCE_THRESHOLD:
            return EventPriority.LOW
        
        # 背景感知和系统内部为低优先级
        if event_type in (StandardEventType.BACKGROUND_AWARENESS,
                          StandardEventType.SYSTEM_INTERNAL):
            return EventPriority.LOW
        
        return EventPriority.NORMAL
    
    # ==================== 安全相关性评估 ====================
    
    def _assess_safety_relevance(
        self, event_type: StandardEventType, semantic_desc: str
    ) -> SafetyRelevance:
        """
        评估事件的安全相关性
        
        Args:
            event_type: 事件类型
            semantic_desc: 语义描述
            
        Returns:
            安全相关性级别
        """
        # 安全威胁事件直接标记为最高
        if event_type == StandardEventType.SAFETY_THREAT:
            return SafetyRelevance.CRITICAL
        
        # 环境异常标记为高
        if event_type == StandardEventType.ENVIRONMENT_ANOMALY:
            return SafetyRelevance.HIGH
        
        # 语义描述中包含安全关键词
        desc_lower = semantic_desc.lower()
        if any(kw in desc_lower for kw in SAFETY_KEYWORDS):
            return SafetyRelevance.HIGH
        
        return SafetyRelevance.NONE
    
    # ==================== 质量评分计算 ====================
    
    def _calculate_quality_score(self, signal: RawExternalSignal) -> float:
        """
        计算数据的综合质量评分
        
        四个维度:
        - 完整性: 必填字段缺失情况
        - 置信度: 传感器数据置信度
        - 时效性: 时间戳延迟
        - 一致性: 与最近同类事件的一致性（简化默认0.8）
        
        Args:
            signal: 原始信号
            
        Returns:
            综合质量评分 [0, 1]
        """
        # 完整性评分
        completeness = self._score_completeness(signal)
        
        # 置信度评分（直接使用）
        confidence_score = max(0.0, min(1.0, signal.confidence))
        
        # 时效性评分
        timeliness = self._score_timeliness(signal.timestamp)
        
        # 一致性评分（默认0.8，实际需比对历史数据）
        consistency = 0.8
        
        # 加权计算
        weights = self.config.quality_weights
        quality = (
            weights["completeness"] * completeness +
            weights["confidence"] * confidence_score +
            weights["timeliness"] * timeliness +
            weights["consistency"] * consistency
        )
        
        return max(0.0, min(1.0, quality))
    
    def _score_completeness(self, signal: RawExternalSignal) -> float:
        """评估数据完整性"""
        missing_count = 0
        
        if not signal.sensor_type:
            missing_count += 1
        if not signal.raw_data:
            missing_count += 1
        if signal.timestamp <= 0:
            missing_count += 1
        
        # 0个缺失=1.0, 1个缺失=0.7, 2个缺失=0.4, ≥3个缺失=0.1
        if missing_count == 0:
            return 1.0
        elif missing_count == 1:
            return 0.7
        elif missing_count == 2:
            return 0.4
        else:
            return 0.1
    
    def _score_timeliness(self, timestamp: float) -> float:
        """评估数据时效性"""
        if timestamp <= 0:
            return 0.2
        
        delay = time.time() - timestamp
        
        if delay < 1.0:
            return 1.0
        elif delay < 5.0:
            return 0.8
        elif delay < 30.0:
            return 0.5
        else:
            return 0.2
    
    # ==================== 认证与限流 ====================
    
    def _verify_credential(self, credential: str) -> bool:
        """
        验证外部API认证凭证
        
        Args:
            credential: 认证凭证
            
        Returns:
            是否有效
        """
        # 简化实现：凭证长度≥8视为有效
        return len(credential) >= 8
    
    def _check_rate_limit(self) -> bool:
        """检查是否超过限流阈值"""
        now = time.time()
        # 清理1秒前的记录
        self._recent_adapt_times = [
            t for t in self._recent_adapt_times
            if now - t < 1.0
        ]
        
        if len(self._recent_adapt_times) >= self.HIGH_FREQ_LIMIT:
            return False
        
        self._recent_adapt_times.append(now)
        return True
    
    # ==================== 统计报告 ====================
    
    def generate_stats(self) -> AdapterStats:
        """生成适配器统计报告"""
        avg_quality = 0.0
        avg_time = 0.0
        
        if self._total_adapted > 0:
            avg_time = self._total_adapt_time / self._total_adapted
        
        return AdapterStats(
            total_received=self._total_received,
            total_adapted=self._total_adapted,
            total_rejected=self._total_rejected,
            by_source=dict(self._by_source),
            avg_adaptation_time_ms=avg_time
        )
    
    # ==================== 状态查询 ====================
    
    def get_statistics(self) -> Dict[str, Any]:
        """获取统计信息"""
        stats = self.generate_stats()
        return {
            "total_received": stats.total_received,
            "total_adapted": stats.total_adapted,
            "total_rejected": stats.total_rejected,
            "by_source": stats.by_source,
            "quality_threshold": self.config.quality_threshold,
            "mapping_count": len(self.config.type_mapping),
        }


# ==================== 单元测试 ====================

if __name__ == "__main__":
    print("=" * 60)
    print("模块 54 - External_Signal_Adapter 单元测试")
    print("=" * 60)
    
    passed = 0
    failed = 0
    
    # TC54-01: ECC障碍物检测适配
    print("\n[TC54-01] 障碍物检测事件适配 → 安全威胁")
    try:
        adapter = External_Signal_Adapter()
        signal = RawExternalSignal(
            source=SignalSource.ECC_PERCEPTION,
            sensor_type="obstacle_detection",
            raw_data={"objects": ["桌子", "椅子"], "distance": 0.5},
            confidence=0.95
        )
        result = adapter.adapt(signal)
        assert result.success, f"应成功, 错误={result.error_message}"
        assert result.standard_event is not None, "应返回标准化事件"
        assert result.standard_event.event_type == StandardEventType.SAFETY_THREAT, "应为安全威胁"
        assert result.standard_event.priority == EventPriority.CRITICAL, "应为CRITICAL优先级"
        assert result.quality_score >= 0.7, f"质量评分应较高, 实际={result.quality_score:.2f}"
        print(f"   事件类型: {result.standard_event.event_type.value}, 质量: {result.quality_score:.2f}")
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC54-02: 语音指令适配
    print("\n[TC54-02] 用户语音指令适配 → 用户指令")
    try:
        adapter = External_Signal_Adapter()
        signal = RawExternalSignal(
            source=SignalSource.USER_INTERACTION,
            sensor_type="voice_command",
            raw_data={"transcript": "打开客厅灯", "emotion": "neutral", "volume": 0.6},
            confidence=0.9
        )
        result = adapter.adapt(signal)
        assert result.success, f"应成功, 错误={result.error_message}"
        assert result.standard_event.event_type == StandardEventType.USER_COMMAND, "应为用户指令"
        assert result.standard_event.priority == EventPriority.HIGH, "应为HIGH优先级"
        print(f"   语义描述: {result.standard_event.semantic_desc}")
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC54-03: 外部API认证失败
    print("\n[TC54-03] 外部API认证凭证无效 → 拒绝适配")
    try:
        adapter = External_Signal_Adapter()
        signal = RawExternalSignal(
            source=SignalSource.EXTERNAL_API,
            sensor_type="external_data",
            raw_data={"data": "test"},
            auth_credential="short"  # 太短
        )
        result = adapter.adapt(signal)
        assert not result.success, "应拒绝"
        assert "认证" in result.error_message, "应提示认证失败"
        print(f"   错误: {result.error_message}")
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC54-04: 数据质量过低被拒绝
    print("\n[TC54-04] 数据质量评分低于阈值 → 拒绝")
    try:
        adapter = External_Signal_Adapter()
        adapter.config.quality_threshold = 0.5
        signal = RawExternalSignal(
            source=SignalSource.ECC_PERCEPTION,
            sensor_type="",                     # 缺失传感器类型
            raw_data={},                        # 空数据
            confidence=0.1,                     # 低置信度
            timestamp=0                         # 无效时间戳
        )
        result = adapter.adapt(signal)
        assert not result.success, "应拒绝"
        assert "质量评分" in result.error_message, "应提示质量不足"
        print(f"   错误: {result.error_message}, 评分: {result.quality_score:.2f}")
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC54-05: 未知传感器类型默认处理
    print("\n[TC54-05] 未知传感器类型 → 默认系统内部")
    try:
        adapter = External_Signal_Adapter()
        signal = RawExternalSignal(
            source=SignalSource.ECC_PERCEPTION,
            sensor_type="unknown_sensor_type",
            raw_data={"some": "data"},
            confidence=0.7
        )
        result = adapter.adapt(signal)
        assert result.success, "应成功（默认处理）"
        assert result.standard_event.event_type == StandardEventType.SYSTEM_INTERNAL, "应默认为系统内部"
        print(f"   事件类型: {result.standard_event.event_type.value}")
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC54-06: 安全相关性评估
    print("\n[TC54-06] 安全关键词触发高安全相关性")
    try:
        adapter = External_Signal_Adapter()
        # 模拟一个包含安全关键词的环境异常事件
        signal = RawExternalSignal(
            source=SignalSource.ECC_PERCEPTION,
            sensor_type="abnormal_sound",
            raw_data={"transcript": "检测到危险碰撞声音"},
            confidence=0.85
        )
        result = adapter.adapt(signal)
        assert result.success, "应成功"
        assert result.standard_event.safety_relevance in (SafetyRelevance.HIGH, SafetyRelevance.CRITICAL), \
            f"安全相关性应较高, 实际={result.standard_event.safety_relevance.value}"
        print(f"   安全相关性: {result.standard_event.safety_relevance.value}")
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC54-07: 场景标签提取
    print("\n[TC54-07] 从检测物体提取场景标签")
    try:
        adapter = External_Signal_Adapter()
        signal = RawExternalSignal(
            source=SignalSource.ECC_PERCEPTION,
            sensor_type="camera",
            raw_data={"objects": ["沙发", "电视", "茶几"]},
            confidence=0.9
        )
        result = adapter.adapt(signal)
        assert result.success, "应成功"
        assert "客厅" in result.standard_event.scene_tags, f"应提取客厅标签, 实际={result.standard_event.scene_tags}"
        print(f"   场景标签: {result.standard_event.scene_tags}")
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC54-08: 统计报告
    print("\n[TC54-08] 适配器统计报告")
    try:
        adapter = External_Signal_Adapter()
        stats = adapter.generate_stats()
        assert stats.total_received >= 0, "接收总数应存在"
        print(f"   接收: {stats.total_received}, 适配: {stats.total_adapted}, 拒绝: {stats.total_rejected}")
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC54-09: 类型映射表更新
    print("\n[TC54-09] 更新数据类型映射表")
    try:
        adapter = External_Signal_Adapter()
        adapter.update_type_mapping({"new_sensor": "环境异常"})
        assert "new_sensor" in adapter.config.type_mapping, "应添加新映射"
        assert adapter.config.type_mapping["new_sensor"] == StandardEventType.ENVIRONMENT_ANOMALY
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC54-10: 统计信息
    print("\n[TC54-10] 统计信息检查")
    try:
        adapter = External_Signal_Adapter()
        stats = adapter.get_statistics()
        assert "total_received" in stats
        assert "quality_threshold" in stats
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    print(f"\n测试结果: {passed} PASS, {failed} FAIL")