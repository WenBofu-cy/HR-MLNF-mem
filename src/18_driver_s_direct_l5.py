#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
模块编号: 18
模块名称: Driver_S_DirectL5_Unit（显著性驱动+高优事件直达L5）
所属分区: 三、记忆驱动 & I值计算引擎
核心职责: 识别高风险、高奖励、高惩罚等极显著性事件，满足阈值条件时一次性直接写入 L5 核心层

依赖模块: 15（L5 写入目标），21（I₀ 计算参考），24（条目结构化）
被依赖模块: 15（直达写入数据源），26（晋升判定参考）
"""

from typing import Dict, List, Optional, Any
from dataclasses import dataclass, field
from enum import Enum
import time


# ==================== 数据结构 ====================

@dataclass
class HighSignificanceEvent:
    """高显著性事件 (来自MemoryBus/ECC)"""
    event_id: str
    event_type: str
    semantic_desc: str
    funnel_id: str = ""
    significance_score: float = 0.0          # S值 [0, 1]
    raw_data: Dict[str, Any] = field(default_factory=dict)
    timestamp: float = field(default_factory=time.time)


@dataclass
class DirectL5Request:
    """直达L5写入请求 (发送给15号模块)"""
    mem_id: str
    event_type: str
    semantic_desc: str
    funnel_id: str
    importance: float
    significance_score: float
    safety_label: str = ""
    scene_tags: List[str] = field(default_factory=list)
    source: str = "direct"


@dataclass
class DirectL5Result:
    """直达L5写入结果"""
    mem_id: str
    success: bool
    action: str = ""              # "direct_write" / "fallback_to_L1" / "rejected"
    message: str = ""


@dataclass
class DirectL5Config:
    """直达L5阈值配置 (来自模块01)"""
    threshold: float = 0.9        # S值达标阈值
    fallback_on_failure: bool = False  # 写入失败时是否降级写入L1


@dataclass
class EventLogEntry:
    """显著性事件日志 (推送给55号)"""
    event_id: str
    mem_id: Optional[str]
    significance_score: float
    action: str
    result: str
    timestamp: float = field(default_factory=time.time)


# ==================== 主类定义 ====================

class Driver_S_DirectL5:
    """
    显著性驱动 + 高优事件直达L5
    
    负责:
    1. 接收高显著性事件
    2. 比较S值与直达阈值
    3. 达标则结构化并请求15号模块写入L5
    4. 不达标则移交常规L1入口
    5. 处理写入失败(不降级)或去重
    """
    
    # 默认阈值
    DEFAULT_DIRECT_THRESHOLD = 0.9
    # 去重窗口(秒)
    DEDUP_WINDOW = 5.0
    
    def __init__(self, threshold: float = DEFAULT_DIRECT_THRESHOLD):
        self.module_id = "18"
        self.module_name = "Driver_S_DirectL5"
        
        self.config = DirectL5Config(threshold=threshold)
        
        # 近期事件去重缓存: event_fingerprint -> (timestamp, mem_id)
        self._recent_events: Dict[str, tuple] = {}
        
        # 统计
        self._total_received = 0
        self._direct_writes = 0
        self._fallbacks = 0
        self._rejected = 0
        
        print(f"[{self.module_id}] 高优事件直达L5驱动初始化, 阈值={self.config.threshold}")
    
    # ========== 配置 ==========
    def update_threshold(self, threshold: float) -> None:
        if 0.0 <= threshold <= 1.0:
            self.config.threshold = threshold
            print(f"[{self.module_id}] 直达阈值更新: {threshold}")
        else:
            print(f"[{self.module_id}] 阈值超出范围: {threshold}, 保持原值")
    
    # ========== 核心处理 ==========
    
    def evaluate_event(self, event: HighSignificanceEvent) -> DirectL5Result:
        """
        评估并处理高显著性事件
        
        处理逻辑:
        1. 检查S值是否达标
        2. 去重检查
        3. 达标：生成MemItem并创建直达写入请求
        4. 不达标：返回降级到L1的建议
        
        Args:
            event: 高显著性事件
            
        Returns:
            处理结果
        """
        self._total_received += 1
        
        # 如果S值缺失或无效，使用默认值0.5并降级
        sig_score = event.significance_score
        if not isinstance(sig_score, (int, float)) or sig_score < 0 or sig_score > 1:
            print(f"[{self.module_id}] S值无效({sig_score}), 设为0.5并降级")
            sig_score = 0.5
        
        # 低于阈值 -> 降级到L1
        if sig_score < self.config.threshold:
            self._fallbacks += 1
            return DirectL5Result(
                mem_id="",
                success=False,
                action="fallback_to_L1",
                message=f"S值({sig_score:.2f})低于阈值({self.config.threshold})，移交常规L1入口"
            )
        
        # 去重检查: 基于事件类型+语义指纹
        fingerprint = f"{event.event_type}|{event.semantic_desc[:50]}"
        if fingerprint in self._recent_events:
            last_time, existing_mem_id = self._recent_events[fingerprint]
            if time.time() - last_time < self.DEDUP_WINDOW:
                print(f"[{self.module_id}] 重复事件去重: {fingerprint}")
                return DirectL5Result(
                    mem_id=existing_mem_id,
                    success=True,
                    action="dedup",
                    message=f"去重，复用已有条目 {existing_mem_id}"
                )
        
        # 达标，创建直达写入请求
        mem_id = f"direct_{int(time.time()*1000)}_{self._direct_writes}"
        # 实际环境下会调用21号和24号模块生成完整的MemItem
        # 这里模拟生成基本请求数据
        
        # 记录到去重缓存
        self._recent_events[fingerprint] = (time.time(), mem_id)
        
        self._direct_writes += 1
        
        return DirectL5Result(
            mem_id=mem_id,
            success=True,
            action="direct_write",
            message=f"达标(S={sig_score:.2f} ≥ {self.config.threshold})，发起直达L5写入"
        )
    
    def build_direct_l5_request(
        self, event: HighSignificanceEvent, mem_id: str, base_importance: float = 0.95
    ) -> DirectL5Request:
        """
        构建直达L5写入请求 (发送给15号模块)
        
        在实际系统中会调用:
        - 21号模块计算I₀
        - 24号模块结构化MemItem
        
        Args:
            event: 原始事件
            mem_id: 分配的MemID
            base_importance: 基础重要度I₀(默认为高值)
            
        Returns:
            直达L5写入请求
        """
        # 简单确定安全标签
        safety_label = ""
        if event.event_type in ("安全威胁", "环境异常"):
            safety_label = "安全底线"
        elif event.significance_score >= 0.95:
            safety_label = "关键经验"
        
        request = DirectL5Request(
            mem_id=mem_id,
            event_type=event.event_type,
            semantic_desc=event.semantic_desc,
            funnel_id=event.funnel_id,
            importance=max(0.85, base_importance),
            significance_score=event.significance_score,
            safety_label=safety_label,
            scene_tags=event.raw_data.get("scene_tags", [])
        )
        
        return request
    
    # ========== 接收写入确认 ==========
    
    def handle_write_response(self, mem_id: str, success: bool, error_msg: str = "") -> DirectL5Result:
        """
        处理15号模块的写入确认回执
        
        Args:
            mem_id: 条目ID
            success: 是否写入成功
            error_msg: 失败原因
            
        Returns:
            最终处理结果
        """
        if success:
            return DirectL5Result(
                mem_id=mem_id,
                success=True,
                action="direct_write",
                message="直达L5写入成功"
            )
        else:
            # 写入失败不降级，保留事件数据告警
            self._rejected += 1
            print(f"[{self.module_id}] 直达L5写入失败: {mem_id}, 原因={error_msg}")
            return DirectL5Result(
                mem_id=mem_id,
                success=False,
                action="rejected",
                message=f"写入失败: {error_msg}，不降级，保留事件数据"
            )
    
    # ========== 日志与统计 ==========
    
    def generate_event_log(
        self, event: HighSignificanceEvent, result: DirectL5Result
    ) -> EventLogEntry:
        """生成事件日志 (推送给55号模块)"""
        return EventLogEntry(
            event_id=event.event_id,
            mem_id=result.mem_id if result.mem_id else None,
            significance_score=event.significance_score,
            action=result.action,
            result="success" if result.success else "failed"
        )
    
    def get_statistics(self) -> Dict[str, Any]:
        return {
            "total_received": self._total_received,
            "direct_writes": self._direct_writes,
            "fallbacks": self._fallbacks,
            "rejected": self._rejected,
            "threshold": self.config.threshold
        }
    
    # ========== 清理过期去重缓存 ==========
    def cleanup_dedup_cache(self) -> int:
        """清理超过去重窗口的缓存条目"""
        now = time.time()
        expired = [fp for fp, (t, _) in self._recent_events.items()
                   if now - t > self.DEDUP_WINDOW * 2]
        for fp in expired:
            del self._recent_events[fp]
        return len(expired)


# ==================== 单元测试 ====================

if __name__ == "__main__":
    print("=" * 60)
    print("模块 18 - Driver_S_DirectL5 单元测试")
    print("=" * 60)
    
    passed = 0
    failed = 0
    
    # TC18-01: S值达标，触发直达
    print("\n[TC18-01] S=0.95, 阈值=0.9, 应触发直达")
    try:
        driver = Driver_S_DirectL5(threshold=0.9)
        event = HighSignificanceEvent(
            event_id="evt_001",
            event_type="安全威胁",
            semantic_desc="检测到碰撞风险",
            significance_score=0.95
        )
        result = driver.evaluate_event(event)
        assert result.action == "direct_write", f"应为direct_write, 实际={result.action}"
        assert result.success, "应成功"
        assert driver._direct_writes == 1
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC18-02: S值低于阈值，降级到L1
    print("\n[TC18-02] S=0.7, 阈值=0.9, 应降级到L1")
    try:
        driver = Driver_S_DirectL5(threshold=0.9)
        event = HighSignificanceEvent(
            event_id="evt_002",
            event_type="常规任务",
            semantic_desc="打扫房间",
            significance_score=0.7
        )
        result = driver.evaluate_event(event)
        assert result.action == "fallback_to_L1", f"应为fallback, 实际={result.action}"
        assert not result.success
        assert driver._fallbacks == 1
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC18-03: S值缺失，默认0.5并降级
    print("\n[TC18-03] S值缺失(无效), 默认0.5降级")
    try:
        driver = Driver_S_DirectL5()
        event = HighSignificanceEvent(
            event_id="evt_003",
            event_type="未知",
            semantic_desc="无S值事件",
            significance_score=None  # 缺失
        )
        result = driver.evaluate_event(event)
        assert result.action == "fallback_to_L1", "应降级"
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC18-04: 短期内重复事件去重
    print("\n[TC18-04] 5秒内重复事件去重")
    try:
        driver = Driver_S_DirectL5(threshold=0.9)
        event = HighSignificanceEvent(
            event_id="evt_004",
            event_type="安全威胁",
            semantic_desc="重复碰撞检测",
            significance_score=0.92
        )
        r1 = driver.evaluate_event(event)
        assert r1.action == "direct_write", "第一次应直达"
        
        # 重复事件
        r2 = driver.evaluate_event(event)
        assert r2.action == "dedup", f"第二次应去重, 实际={r2.action}"
        assert r2.mem_id == r1.mem_id, "MemID应相同"
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC18-05: 写入失败不降级
    print("\n[TC18-05] 15号写入失败, 不降级")
    try:
        driver = Driver_S_DirectL5()
        result = driver.handle_write_response("mem_fail", False, "容量满")
        assert not result.success, "应失败"
        assert result.action == "rejected", "应为rejected"
        assert "不降级" in result.message, "应提示不降级"
        assert driver._rejected == 1
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC18-06: 构建直达请求(安全标签自动推断)
    print("\n[TC18-06] 安全威胁事件自动标记安全底线")
    try:
        driver = Driver_S_DirectL5()
        event = HighSignificanceEvent(
            event_id="evt_006",
            event_type="安全威胁",
            semantic_desc="紧急停止",
            significance_score=0.98
        )
        request = driver.build_direct_l5_request(event, "mem_006")
        assert request.safety_label == "安全底线", f"应为安全底线, 实际={request.safety_label}"
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC18-07: 去重缓存过期后新事件可再次直达
    print("\n[TC18-07] 缓存过期后相同事件可再次直达")
    try:
        driver = Driver_S_DirectL5(threshold=0.9)
        driver.DEDUP_WINDOW = 0.0  # 立即过期
        event = HighSignificanceEvent(
            event_id="evt_007",
            event_type="安全威胁",
            semantic_desc="缓存过期测试",
            significance_score=0.91
        )
        r1 = driver.evaluate_event(event)
        assert r1.action == "direct_write"
        
        # 手动清理去重缓存模拟过期
        driver.cleanup_dedup_cache()
        
        r2 = driver.evaluate_event(event)
        assert r2.action == "direct_write", "过期后应再次直达"
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC18-08: 统计信息
    print("\n[TC18-08] 驱动统计信息检查")
    try:
        driver = Driver_S_DirectL5()
        stats = driver.get_statistics()
        assert "total_received" in stats
        assert "threshold" in stats
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    print(f"\n测试结果: {passed} PASS, {failed} FAIL")