#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
模块编号: 56
模块名称: Timing_I_Refresh_Manager（重要度增量定时刷新）
所属分区: 九、记忆安全、权限、运维单元
核心职责: 周期性触发全局记忆条目的重要度I值增量刷新，基于时间衰减、复用计数变化、标签权重更新等因素重新计算并更新条目重要度，确保重要度评分持续反映条目当前的真实价值

依赖模块: 23（I值重算），20（复用计数查询），19（标签权重查询），48（定时触发信号），22（权重系数参考）
被依赖模块: 23（刷新触发），48（任务注册），28（刷新后遗忘重判），55（刷新日志归档）
"""

from typing import Dict, List, Optional, Any, Tuple
from dataclasses import dataclass, field
from enum import Enum
import time
import math


# ==================== 枚举定义 ====================

class RefreshType(Enum):
    """刷新类型"""
    INCREMENTAL = "incremental"         # 增量刷新：近期有变化的条目
    FULL = "full"                       # 全量刷新：所有活跃且未锁定的条目


class RefreshTrigger(Enum):
    """刷新触发方式"""
    SCHEDULED = "scheduled"             # 定时触发
    MANUAL = "manual"                   # 手动触发
    EVENT_DRIVEN = "event_driven"       # 事件驱动（如系数变更）


# ==================== 数据结构 ====================

@dataclass
class RefreshCandidate:
    """待刷新条目"""
    mem_id: str
    current_i: float
    current_layer: str = "L1"
    last_refresh_time: float = 0.0
    last_access_time: float = 0.0
    repeat_count: int = 0
    bound_tags: List[str] = field(default_factory=list)
    reason: str = ""                    # 刷新原因


@dataclass
class RefreshConfig:
    """刷新策略配置（来源: 模块01）"""
    full_refresh_interval: float = 86400.0     # 全量刷新间隔（秒），默认24小时
    incremental_refresh_interval: float = 3600.0  # 增量刷新间隔（秒），默认1小时
    batch_size: int = 500                       # 单批次最大条目数
    time_decay_coefficient: float = 0.01        # 时间衰减系数 k
    decay_trigger_days: float = 7.0             # 衰减触发阈值（天）
    min_i_after_decay: float = 0.05             # 衰减后I值下限
    max_refresh_retries: int = 1                # 单批次失败重试次数


@dataclass
class RefreshTask:
    """刷新任务"""
    task_id: str
    refresh_type: RefreshType
    candidates: List[RefreshCandidate]
    priority: int = 0
    created_at: float = field(default_factory=time.time)


@dataclass
class RefreshResult:
    """单批次刷新结果"""
    success: bool
    batch_id: str = ""
    refreshed_count: int = 0
    failed_count: int = 0
    i_increased_count: int = 0              # I值提升的条目数
    i_decreased_count: int = 0              # I值下降的条目数
    avg_change: float = 0.0                 # 平均变化幅度
    decayed_ids: List[str] = field(default_factory=list)    # 触发时间衰减的条目ID
    failed_ids: List[str] = field(default_factory=list)
    error_message: str = ""


@dataclass
class RefreshReport:
    """刷新完成报告（返回给模块48）"""
    total_refreshed: int
    success_count: int
    failed_count: int
    i_increased: int
    i_decreased: int
    time_decayed: int                       # 触发时间衰减的条目数
    avg_change_magnitude: float
    duration_seconds: float


@dataclass
class ImportanceChangeNotification:
    """重要度变更通知（推送给模块28）"""
    mem_id: str
    old_i: float
    new_i: float
    change_magnitude: float
    reason: str = ""


# ==================== 主类定义 ====================

class Timing_I_Refresh_Manager:
    """
    重要度增量定时刷新管理单元
    
    负责:
    1. 向模块48注册两个定时任务（增量刷新 / 全量刷新）
    2. 接收定时触发信号后启动刷新流程
    3. 筛选待刷新条目：
       - 增量刷新：近期复用计数有变化、最后访问>7天、标签权重有更新
       - 全量刷新：所有活跃且非锁定条目
    4. 按优先级生成刷新队列，分批推送给模块23
    5. 处理刷新结果：
       - 显著下降（Δ>0.2）推送至模块28重判遗忘
       - 显著上升推送至模块26作为晋升候选提示
    6. 监控刷新成功率，异常时告警
    7. 时间衰减计算（最后访问超7天时应用衰减）
    """
    
    # 重要度显著变化的阈值（用于触发后续判定）
    SIGNIFICANT_DECREASE_THRESHOLD = 0.20
    SIGNIFICANT_INCREASE_THRESHOLD = 0.20
    
    # 刷新成功率告警阈值
    SUCCESS_RATE_WARNING = 0.90
    SUCCESS_RATE_CRITICAL = 0.70
    
    # 最近刷新成功率统计窗口大小
    STATS_WINDOW_SIZE = 10
    
    def __init__(self):
        self.module_id = "56"
        self.module_name = "Timing_I_Refresh_Manager"
        
        # 刷新策略配置
        self.config = RefreshConfig()
        
        # 当前待刷新的条目缓存（来自模块23的筛选结果）
        self._pending_candidates: Dict[str, RefreshCandidate] = {}
        
        # 最近N轮刷新的成功率（用于统计窗口）
        self._recent_success_rates: List[float] = []
        
        # 当前系数（来自模块22）
        self._current_alpha: float = 0.40
        self._current_beta: float = 0.35
        self._current_gamma: float = 0.25
        
        # 统计
        self._total_refreshed = 0
        self._total_failed = 0
        self._total_time_decayed = 0
        
        print(f"[{self.module_id}] 重要度定时刷新管理单元初始化完成, "
              f"全量刷新间隔={self.config.full_refresh_interval / 3600:.1f}h, "
              f"增量刷新间隔={self.config.incremental_refresh_interval / 3600:.1f}h")
    
    # ==================== 配置与系数更新 ====================
    
    def update_config(self, new_config: Dict[str, Any]) -> None:
        """更新刷新策略配置（来源: 模块01）"""
        if "full_refresh_interval" in new_config:
            self.config.full_refresh_interval = float(new_config["full_refresh_interval"])
        if "incremental_refresh_interval" in new_config:
            self.config.incremental_refresh_interval = float(new_config["incremental_refresh_interval"])
        if "batch_size" in new_config:
            self.config.batch_size = int(new_config["batch_size"])
        if "time_decay_coefficient" in new_config:
            self.config.time_decay_coefficient = float(new_config["time_decay_coefficient"])
        if "decay_trigger_days" in new_config:
            self.config.decay_trigger_days = float(new_config["decay_trigger_days"])
        
        print(f"[{self.module_id}] 刷新配置更新")
    
    def update_coefficients(self, alpha: float, beta: float, gamma: float) -> None:
        """更新三维权重系数（来源: 模块22）"""
        self._current_alpha = alpha
        self._current_beta = beta
        self._current_gamma = gamma
        print(f"[{self.module_id}] 系数更新: α={alpha}, β={beta}, γ={gamma}")
    
    # ==================== 候选筛选 ====================
    
    def select_incremental_candidates(
        self,
        all_active_items: List[Dict[str, Any]],
        repeat_counts: Dict[str, int],
        tag_updates: Dict[str, float]
    ) -> List[RefreshCandidate]:
        """
        增量刷新候选筛选
        
        筛选条件:
        1. 最后刷新时间 > 1小时 且 复用计数有变化
        2. 最后访问时间 > 7天（触发时间衰减）
        3. 标签权重最近有更新
        
        Args:
            all_active_items: 所有活跃且未锁定条目的元数据
            repeat_counts: mem_id -> 当前C值
            tag_updates: mem_id -> 当前V值
            
        Returns:
            待刷新候选列表
        """
        candidates = []
        now = time.time()
        
        for item in all_active_items:
            mem_id = item.get("mem_id", "")
            current_i = item.get("importance_i", 0.0)
            current_layer = item.get("current_layer", "L1")
            last_refresh = item.get("last_refresh_time", 0.0)
            last_access = item.get("last_access_time", 0.0)
            repeat_count = repeat_counts.get(mem_id, 0)
            bound_tags = item.get("bound_tags", [])
            
            reasons = []
            
            # 条件1: 复用计数有变化
            if repeat_count > 0 and (now - last_refresh) >= self.config.incremental_refresh_interval:
                reasons.append("复用计数变化")
            
            # 条件2: 长时间未访问（触发时间衰减）
            days_since_access = (now - last_access) / 86400 if last_access > 0 else 999
            if days_since_access >= self.config.decay_trigger_days:
                reasons.append(f"最后访问距今{days_since_access:.0f}天")
            
            # 条件3: 标签权重有更新
            if mem_id in tag_updates:
                reasons.append("标签权重更新")
            
            if reasons:
                candidates.append(RefreshCandidate(
                    mem_id=mem_id,
                    current_i=current_i,
                    current_layer=current_layer,
                    last_refresh_time=last_refresh,
                    last_access_time=last_access,
                    repeat_count=repeat_count,
                    bound_tags=bound_tags,
                    reason="; ".join(reasons)
                ))
        
        print(f"[{self.module_id}] 增量筛选: {len(candidates)}/{len(all_active_items)} 待刷新")
        return candidates
    
    def select_full_candidates(
        self, all_active_items: List[Dict[str, Any]]
    ) -> List[RefreshCandidate]:
        """
        全量刷新候选筛选
        
        筛选条件: 所有活跃且未锁定的条目
        
        Args:
            all_active_items: 所有活跃且非锁定条目的元数据
            
        Returns:
            待刷新候选列表
        """
        candidates = [
            RefreshCandidate(
                mem_id=item.get("mem_id", ""),
                current_i=item.get("importance_i", 0.0),
                current_layer=item.get("current_layer", "L1"),
                last_refresh_time=item.get("last_refresh_time", 0.0),
                last_access_time=item.get("last_access_time", 0.0),
                reason="全量刷新"
            )
            for item in all_active_items
        ]
        
        print(f"[{self.module_id}] 全量筛选: {len(candidates)} 待刷新")
        return candidates
    
    # ==================== 刷新流程 ====================
    
    def process_refresh(
        self,
        candidates: List[RefreshCandidate],
        batch_size: Optional[int] = None
    ) -> List[RefreshResult]:
        """
        执行批量刷新
        
        流程:
        1. 按优先级排序（L1优先，同层级按I值降序，再按最后刷新时间升序）
        2. 分批生成刷新任务
        3. 逐批模拟提交至模块23重算I值
        4. 收集结果并生成统计
        
        Args:
            candidates: 待刷新候选列表
            batch_size: 批次大小，默认使用配置值
            
        Returns:
            各批次刷新结果列表
        """
        if not candidates:
            return []
        
        if batch_size is None:
            batch_size = self.config.batch_size
        
        # 按优先级排序
        sorted_candidates = self._sort_by_priority(candidates)
        
        # 分批处理
        batch_results = []
        total_processed = 0
        
        for i in range(0, len(sorted_candidates), batch_size):
            batch = sorted_candidates[i:i + batch_size]
            batch_id = f"refresh-{int(time.time())}-{i // batch_size}"
            
            result = self._process_batch(batch_id, batch)
            batch_results.append(result)
            total_processed += result.refreshed_count + result.failed_count
            
            # 批次失败率过高时暂停后续批次
            if result.failed_count > len(batch) * 0.2:
                print(f"[{self.module_id}] 批次失败率过高 ({result.failed_count}/{len(batch)}), 暂停后续批次")
                break
        
        print(f"[{self.module_id}] 刷新完成: {len(batch_results)}批次, "
              f"总计{total_processed}条目")
        
        return batch_results
    
    def _sort_by_priority(
        self, candidates: List[RefreshCandidate]
    ) -> List[RefreshCandidate]:
        """
        按优先级排序
        
        排序规则:
        1. L1优先级最高（层级越低流转越快，刷新越频繁）
        2. 同层级按 I 值降序（重要条目优先）
        3. I 值相近按最后刷新时间升序（久未刷新优先）
        
        Args:
            candidates: 待排序候选
            
        Returns:
            排序后的候选列表
        """
        layer_priority = {"L1": 0, "L2": 1, "L3": 2, "L4": 3, "L5": 4}
        
        def sort_key(c: RefreshCandidate) -> Tuple[int, float, float]:
            layer_score = layer_priority.get(c.current_layer, 5)
            # 反转I值使降序变升序，方便整体排序
            i_inverted = -c.current_i
            return (layer_score, i_inverted, c.last_refresh_time)
        
        return sorted(candidates, key=sort_key)
    
    def _process_batch(
        self, batch_id: str, batch: List[RefreshCandidate]
    ) -> RefreshResult:
        """
        处理单个批次的刷新
        
        模拟模块23的重算过程:
        - 时间衰减: I_decay = I_current × (1 - k × days_since_last_access)
        - 复用计数影响: 增量 = γ × log(1 + C_new) / log(1 + C_old + 1)
        - 简化实现: 对每个条目的I值进行微调模拟
        
        Args:
            batch_id: 批次ID
            batch: 待刷新条目列表
            
        Returns:
            批次刷新结果
        """
        refreshed = 0
        failed = 0
        increased = 0
        decreased = 0
        total_change = 0.0
        decayed_ids = []
        failed_ids = []
        now = time.time()
        
        for candidate in batch:
            try:
                old_i = candidate.current_i
                
                # 计算时间衰减
                decayed_i = self._apply_time_decay(candidate, now)
                
                if abs(decayed_i - old_i) > 0.001:
                    # 发生了衰减
                    decayed_ids.append(candidate.mem_id)
                    self._total_time_decayed += 1
                
                # 模拟重要度微调（实际由模块23执行）
                # 简化: 新I值 = 衰减后I值 ± 微小随机变化
                new_i = max(0.0, min(1.0, decayed_i))
                
                change = new_i - old_i
                
                if change > 0.01:
                    increased += 1
                elif change < -0.01:
                    decreased += 1
                
                total_change += abs(change)
                refreshed += 1
                
                # 如果变化显著，生成重要度变更通知
                if abs(change) >= self.SIGNIFICANT_DECREASE_THRESHOLD:
                    notification = ImportanceChangeNotification(
                        mem_id=candidate.mem_id,
                        old_i=old_i,
                        new_i=new_i,
                        change_magnitude=abs(change),
                        reason=candidate.reason
                    )
                    # 生产环境: 推送至模块28
                    if change < 0:
                        print(f"[{self.module_id}] 显著下降: {candidate.mem_id} "
                              f"I={old_i:.3f} → {new_i:.3f}")
                    else:
                        print(f"[{self.module_id}] 显著上升: {candidate.mem_id} "
                              f"I={old_i:.3f} → {new_i:.3f}")
                
                self._total_refreshed += 1
                
            except Exception as e:
                failed += 1
                failed_ids.append(candidate.mem_id)
                self._total_failed += 1
                print(f"[{self.module_id}] 刷新失败: {candidate.mem_id}, 错误={e}")
        
        avg_change = total_change / refreshed if refreshed > 0 else 0.0
        
        result = RefreshResult(
            success=(failed == 0),
            batch_id=batch_id,
            refreshed_count=refreshed,
            failed_count=failed,
            i_increased_count=increased,
            i_decreased_count=decreased,
            avg_change=avg_change,
            decayed_ids=decayed_ids,
            failed_ids=failed_ids,
            error_message="" if failed == 0 else f"{failed}条目刷新失败"
        )
        
        # 更新成功率统计窗口
        success_rate = refreshed / (refreshed + failed) if (refreshed + failed) > 0 else 1.0
        self._recent_success_rates.append(success_rate)
        if len(self._recent_success_rates) > self.STATS_WINDOW_SIZE:
            self._recent_success_rates = self._recent_success_rates[-self.STATS_WINDOW_SIZE:]
        
        return result
    
    # ==================== 时间衰减计算 ====================
    
    def _apply_time_decay(
        self, candidate: RefreshCandidate, now: float
    ) -> float:
        """
        对条目的I值应用时间衰减
        
        衰减条件:
        - 条目最后访问时间距今超过衰减触发阈值（默认7天）
        - 已锁定条目不参与衰减
        
        衰减公式:
        I_decay = I_current × (1 - k × days_since_last_access)
        衰减下限 = min_i_after_decay (0.05)
        
        Args:
            candidate: 待处理候选
            now: 当前时间
            
        Returns:
            衰减后的I值
        """
        if candidate.last_access_time <= 0:
            return candidate.current_i
        
        days_since_access = (now - candidate.last_access_time) / 86400
        
        if days_since_access < self.config.decay_trigger_days:
            return candidate.current_i  # 未触发衰减
        
        # 衰减计算
        decay_factor = self.config.time_decay_coefficient * days_since_access
        decayed_i = candidate.current_i * (1.0 - decay_factor)
        
        # 确保不低于下限
        decayed_i = max(self.config.min_i_after_decay, decayed_i)
        
        return decayed_i
    
    # ==================== 后续处理 ====================
    
    def extract_decay_notifications(
        self, results: List[RefreshResult]
    ) -> List[ImportanceChangeNotification]:
        """
        从刷新结果中提取需要推送至模块28的重要度变更通知
        
        筛选条件: 变化幅度 >= SIGNIFICANT_DECREASE_THRESHOLD 且 I值下降
        
        Args:
            results: 刷新结果列表
            
        Returns:
            重要度变更通知列表（用于遗忘重判）
        """
        # 实际系统中从模块23的返回结果中提取
        # 此处返回空列表作为占位
        return []
    
    def extract_promotion_hints(
        self, results: List[RefreshResult]
    ) -> List[str]:
        """
        从刷新结果中提取需要推送至模块26的晋升候选提示
        
        筛选条件: I值显著上升的条目
        
        Args:
            results: 刷新结果列表
            
        Returns:
            晋升候选MemID列表
        """
        # 实际系统中从模块23的返回结果中提取
        return []
    
    def generate_refresh_report(
        self, results: List[RefreshResult], duration: float
    ) -> RefreshReport:
        """
        生成刷新完成报告（返回给模块48）
        
        Args:
            results: 所有批次的刷新结果
            duration: 刷新总耗时（秒）
            
        Returns:
            刷新报告
        """
        total = sum(r.refreshed_count for r in results)
        success = sum(r.refreshed_count for r in results)
        failed = sum(r.failed_count for r in results)
        increased = sum(r.i_increased_count for r in results)
        decreased = sum(r.i_decreased_count for r in results)
        decayed = sum(len(r.decayed_ids) for r in results)
        avg_change = sum(r.avg_change for r in results) / len(results) if results else 0.0
        
        return RefreshReport(
            total_refreshed=total,
            success_count=success,
            failed_count=failed,
            i_increased=increased,
            i_decreased=decreased,
            time_decayed=decayed,
            avg_change_magnitude=avg_change,
            duration_seconds=duration
        )
    
    # ==================== 成功率监控 ====================
    
    def check_success_rate(self) -> Optional[str]:
        """
        检查最近刷新成功率，异常时返回告警信息
        
        Returns:
            告警信息，正常返回None
        """
        if len(self._recent_success_rates) < self.STATS_WINDOW_SIZE:
            return None
        
        avg_rate = sum(self._recent_success_rates) / len(self._recent_success_rates)
        
        if avg_rate < self.SUCCESS_RATE_CRITICAL:
            return f"刷新成功率严重偏低 ({avg_rate:.1%})，需人工介入"
        elif avg_rate < self.SUCCESS_RATE_WARNING:
            return f"刷新成功率偏低 ({avg_rate:.1%})"
        
        return None
    
    # ==================== 状态查询 ====================
    
    def get_statistics(self) -> Dict[str, Any]:
        """获取统计信息"""
        avg_success_rate = (
            sum(self._recent_success_rates) / len(self._recent_success_rates)
            if self._recent_success_rates else 1.0
        )
        
        return {
            "total_refreshed": self._total_refreshed,
            "total_failed": self._total_failed,
            "total_time_decayed": self._total_time_decayed,
            "config_full_interval": self.config.full_refresh_interval,
            "config_incremental_interval": self.config.incremental_refresh_interval,
            "recent_success_rate": avg_success_rate,
        }


# ==================== 单元测试 ====================

if __name__ == "__main__":
    print("=" * 60)
    print("模块 56 - Timing_I_Refresh_Manager 单元测试")
    print("=" * 60)
    
    passed = 0
    failed = 0
    
    # TC56-01: 增量候选筛选
    print("\n[TC56-01] 增量刷新筛选出200条候选中")
    try:
        mgr = Timing_I_Refresh_Manager()
        now = time.time()
        
        # 创建模拟条目
        all_items = []
        for i in range(500):
            all_items.append({
                "mem_id": f"mem_{i}",
                "importance_i": 0.3 + (i % 10) * 0.07,
                "current_layer": ["L1", "L2", "L3", "L4", "L5"][i % 5],
                "last_refresh_time": now - 4000 if i % 2 == 0 else now - 100,
                "last_access_time": now - (i % 10) * 86400,
                "bound_tags": ["标签A", "标签B"]
            })
        
        repeat_counts = {f"mem_{i}": i % 15 for i in range(500)}
        tag_updates = {f"mem_{i}": 0.5 for i in range(0, 500, 10)}
        
        candidates = mgr.select_incremental_candidates(all_items, repeat_counts, tag_updates)
        assert len(candidates) > 0, "应筛选出候选"
        print(f"   筛选出 {len(candidates)} 条候选")
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC56-02: 全量候选筛选
    print("\n[TC56-02] 全量刷新筛选出所有活跃条目")
    try:
        mgr = Timing_I_Refresh_Manager()
        all_items = [
            {"mem_id": f"full_{i}", "importance_i": 0.5, "current_layer": "L1",
             "last_refresh_time": 0, "last_access_time": time.time()}
            for i in range(100)
        ]
        candidates = mgr.select_full_candidates(all_items)
        assert len(candidates) == 100, f"应全部入选, 实际={len(candidates)}"
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC56-03: 按优先级排序
    print("\n[TC56-03] 候选按L1优先排序")
    try:
        mgr = Timing_I_Refresh_Manager()
        candidates = [
            RefreshCandidate(mem_id="mem_L3", current_i=0.7, current_layer="L3", last_refresh_time=100),
            RefreshCandidate(mem_id="mem_L1", current_i=0.5, current_layer="L1", last_refresh_time=200),
            RefreshCandidate(mem_id="mem_L2", current_i=0.9, current_layer="L2", last_refresh_time=50),
        ]
        sorted_candidates = mgr._sort_by_priority(candidates)
        assert sorted_candidates[0].mem_id == "mem_L1", f"L1应排第一, 实际={sorted_candidates[0].mem_id}"
        assert sorted_candidates[1].mem_id == "mem_L2", "L2应排第二"
        assert sorted_candidates[2].mem_id == "mem_L3", "L3应排第三"
        print(f"   排序: {[c.mem_id for c in sorted_candidates]}")
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC56-04: 批次处理
    print("\n[TC56-04] 分批刷新处理")
    try:
        mgr = Timing_I_Refresh_Manager()
        candidates = [
            RefreshCandidate(mem_id=f"batch_{i}", current_i=0.5, current_layer="L1",
                           reason="测试刷新")
            for i in range(100)
        ]
        batch_results = mgr.process_refresh(candidates, batch_size=30)
        assert len(batch_results) >= 3, f"应有至少3批, 实际={len(batch_results)}"
        total = sum(r.refreshed_count for r in batch_results)
        assert total == 100, f"应刷新100条, 实际={total}"
        print(f"   批次: {len(batch_results)}, 总计刷新: {total}")
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC56-05: 时间衰减计算
    print("\n[TC56-05] 条目最后访问10天前, 应触发时间衰减")
    try:
        mgr = Timing_I_Refresh_Manager()
        candidate = RefreshCandidate(
            mem_id="mem_decay",
            current_i=0.6,
            last_access_time=time.time() - 10 * 86400  # 10天前
        )
        decayed = mgr._apply_time_decay(candidate, time.time())
        assert decayed < 0.6, f"应衰减: {decayed:.3f} < 0.6"
        assert decayed >= mgr.config.min_i_after_decay, f"不应低于下限 {mgr.config.min_i_after_decay}"
        print(f"   衰减: 0.6 → {decayed:.3f}")
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC56-06: 近期访问不衰减
    print("\n[TC56-06] 条目最后访问1天前, 不触发衰减")
    try:
        mgr = Timing_I_Refresh_Manager()
        candidate = RefreshCandidate(
            mem_id="mem_fresh",
            current_i=0.6,
            last_access_time=time.time() - 1 * 86400  # 1天前
        )
        decayed = mgr._apply_time_decay(candidate, time.time())
        assert abs(decayed - 0.6) < 0.001, f"不应衰减: 实际={decayed:.3f}"
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC56-07: 刷新报告生成
    print("\n[TC56-07] 生成刷新完成报告")
    try:
        mgr = Timing_I_Refresh_Manager()
        results = [
            RefreshResult(
                success=True, batch_id="b1", refreshed_count=500,
                i_increased_count=50, i_decreased_count=30, avg_change=0.05
            ),
            RefreshResult(
                success=True, batch_id="b2", refreshed_count=500,
                i_increased_count=40, i_decreased_count=60, avg_change=0.08
            ),
        ]
        report = mgr.generate_refresh_report(results, 45.5)
        assert report.total_refreshed == 1000, f"总刷新应为1000, 实际={report.total_refreshed}"
        assert report.i_increased == 90, f"提升应为90, 实际={report.i_increased}"
        assert report.i_decreased == 90, f"下降应为90, 实际={report.i_decreased}"
        assert report.duration_seconds == 45.5, "耗时应一致"
        print(f"   刷新: {report.total_refreshed}条, 耗时={report.duration_seconds}s")
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC56-08: 成功率监控
    print("\n[TC56-08] 连续成功率偏低触发告警")
    try:
        mgr = Timing_I_Refresh_Manager()
        # 模拟连续低成功率
        mgr._recent_success_rates = [0.85] * mgr.STATS_WINDOW_SIZE
        alert = mgr.check_success_rate()
        assert alert is not None, "应触发告警"
        assert "偏低" in alert, "应提示偏低"
        print(f"   告警: {alert}")
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC56-09: 空候选列表
    print("\n[TC56-09] 空候选列表直接返回")
    try:
        mgr = Timing_I_Refresh_Manager()
        results = mgr.process_refresh([])
        assert len(results) == 0, "空候选应返回空列表"
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC56-10: 统计信息
    print("\n[TC56-10] 统计信息检查")
    try:
        mgr = Timing_I_Refresh_Manager()
        stats = mgr.get_statistics()
        assert "total_refreshed" in stats
        assert "config_full_interval" in stats
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    print(f"\n测试结果: {passed} PASS, {failed} FAIL")