#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
MLNF-Mem 记忆晋升/遗忘核心算法引擎
严格依据 MLNF-Mem V2.3 架构规范实现

核心机制：
1. 三驱动重要度计算：I = I₀ + α·S + β·V + γ·C
2. 五层单向晋升判定：时间达标 AND 重要度达标 → 晋升
3. 主动遗忘规则：I < θ_forget AND 复用次数 < c_min → 遗忘
"""

import time
import math
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple
from enum import Enum


# ==================== 枚举定义 ====================

class MemoryLayer(Enum):
    """五层记忆层级"""
    L1_TEMPORARY = 1    # 临时层 - 快速暂存，初步分拣
    L2_RECENT = 2       # 近期层 - 高频经验，快速回溯
    L3_MEDIUM = 3       # 中期层 - 重要但非核心，习惯雏形
    L4_LONGTERM = 4     # 长期层 - 关键经验与技能固化
    L5_CORE = 5         # 核心层 - 终身关键经验，不可删除


class SignalType(Enum):
    """三驱动信号类型"""
    BASE_IMPORTANCE = "I0"        # 基础重要度 I₀
    EMOTIONAL_EQUIVALENT = "S"    # 情绪等价信号 S
    MEANING_TAG = "V"             # 意义标签 V
    REPETITION_COUNT = "C"        # 复用计数 C


# ==================== 数据结构 ====================

@dataclass
class MemoryEntry:
    """记忆条目"""
    entry_id: str
    content: Dict[str, object]               # 记忆内容（对象/事件/行为特征等）
    layer: MemoryLayer = MemoryLayer.L1_TEMPORARY
    importance: float = 0.5                  # 当前重要度 I [0, 1]
    base_importance: float = 0.5             # 基础重要度 I₀
    emotional_signal: float = 0.0            # 情绪等价信号 S
    meaning_tag_value: float = 0.0           # 意义标签值 V
    repetition_count: int = 0                # 复用次数 C
    created_at: float = field(default_factory=time.time)
    last_accessed: float = field(default_factory=time.time)
    promoted_at: Dict[int, float] = field(default_factory=dict)  # 各层晋升时间
    is_deleted: bool = False


# ==================== 配置参数 ====================

@dataclass
class MLNFConfig:
    """MLNF-Mem 核心配置参数"""
    # 三驱动权重 (α + β + γ = 1.0)
    alpha: float = 0.35      # 情绪等价信号权重
    beta: float = 0.25       # 意义标签权重
    gamma: float = 0.40      # 复用计数权重

    # 各层晋升阈值 (时间阈值 τ, 重要度阈值 θ)
    # 格式: {目标层: (最短留存时间_秒, 最低重要度)}
    promotion_thresholds: Dict[MemoryLayer, Tuple[float, float]] = field(default_factory=lambda: {
        MemoryLayer.L2_RECENT:    (60.0,   0.15),   # 至少留存60秒，重要度≥0.15
        MemoryLayer.L3_MEDIUM:    (600.0,  0.30),   # 至少留存10分钟，重要度≥0.30
        MemoryLayer.L4_LONGTERM:  (3600.0, 0.55),   # 至少留存1小时，重要度≥0.55
        MemoryLayer.L5_CORE:      (7200.0, 0.80),   # 至少留存2小时，重要度≥0.80
    })

    # 遗忘阈值
    forget_importance_threshold: float = 0.08   # θ_forget: 重要度低于此值
    forget_min_repetition: int = 2              # c_min: 最低复用次数

    # 各层容量限制（占总容量百分比）
    layer_capacity: Dict[MemoryLayer, float] = field(default_factory=lambda: {
        MemoryLayer.L1_TEMPORARY: 0.80,   # 临时层最多占80%
        MemoryLayer.L2_RECENT:    0.10,   # 近期层最多占10%
        MemoryLayer.L3_MEDIUM:    0.05,   # 中期层最多占5%
        MemoryLayer.L4_LONGTERM:  0.03,   # 长期层最多占3%
        MemoryLayer.L5_CORE:      0.02,   # 核心层最多占2%
    })

    # 全局容量上限
    max_total_entries: int = 10000


# ==================== 晋升/遗忘核心引擎 ====================

class MLNFEngine:
    """
    MLNF-Mem 记忆晋升与遗忘核心引擎

    严格实现 V2.3 架构规范定义的：
    1. 三驱动重要度更新: I = I₀ + α·S + β·V + γ·C
    2. 分层晋升规则: T > τᵢ AND I > θᵢ → 晋升至 i+1 层
    3. 主动遗忘规则: I < θ_forget AND Count(m) < c_min → 遗忘
    """

    def __init__(self, config: Optional[MLNFConfig] = None):
        self.config = config or MLNFConfig()
        self._entries: Dict[str, MemoryEntry] = {}
        self._stats = {
            "total_promotions": 0,
            "total_forgotten": 0,
            "total_entries_created": 0,
        }

    # ==================== 记忆创建 ====================

    def create_entry(
        self,
        entry_id: str,
        content: Dict[str, object],
        base_importance: float = 0.5,
        emotional_signal: float = 0.0,
        meaning_tag_value: float = 0.0
    ) -> MemoryEntry:
        """
        创建一条新的记忆条目，初始置于 L1 临时层

        初始重要度按照三驱动公式计算:
        I = I₀ + α·S + β·V + γ·C
        其中 C 初始为 0
        """
        entry = MemoryEntry(
            entry_id=entry_id,
            content=content,
            layer=MemoryLayer.L1_TEMPORARY,
            base_importance=base_importance,
            emotional_signal=emotional_signal,
            meaning_tag_value=meaning_tag_value,
            repetition_count=0,
        )
        # 计算初始重要度
        entry.importance = self._calculate_importance(entry)
        entry.promoted_at[1] = time.time()

        self._entries[entry_id] = entry
        self._stats["total_entries_created"] += 1
        return entry

    # ==================== 三驱动重要度计算 ====================

    def _calculate_importance(self, entry: MemoryEntry) -> float:
        """
        核心公式: I = I₀ + α·S + β·V + γ·C

        - I₀: base_importance (基础重要度，由事件语义、任务相关性联合决定)
        - S: emotional_signal (情绪等价信号，高风险/高奖励/高惩罚事件)
        - V: meaning_tag_value (意义标签值，绑定身份/目标/安全底线)
        - C: repetition_count (重复复用次数，调用越多权重越强)

        注: S, V 均在 [0,1] 范围，C 经过 sigmoid 归一化到 [0,1]

        Returns:
            重要度 I ∈ [0, 1]
        """
        I0 = entry.base_importance
        S = entry.emotional_signal
        V = entry.meaning_tag_value
        C_normalized = self._normalize_repetition(entry.repetition_count)

        I = (
            I0
            + self.config.alpha * S
            + self.config.beta * V
            + self.config.gamma * C_normalized
        )
        return max(0.0, min(1.0, I))

    def _normalize_repetition(self, count: int) -> float:
        """将复用次数归一化到 [0, 1]，使用 sigmoid 函数"""
        if count <= 0:
            return 0.0
        # sigmoid: 1 / (1 + e^(-k*(x - x0)))
        # x0=5 表示5次左右达到0.5，k=0.5控制斜率
        return 1.0 / (1.0 + math.exp(-0.5 * (count - 5)))

    # ==================== 情绪等价信号直达L5 ====================

    def apply_emotional_signal(
        self, entry_id: str, signal_strength: float
    ) -> bool:
        """
        应用情绪等价信号 (高风险/高奖励/高惩罚事件)

        规则（来自 V2.3 原稿）：
        满足阈值时一次性写入核心层 L5，实现"一次经历终身留存"

        Args:
            entry_id: 记忆条目ID
            signal_strength: 信号强度 [0, 1]

        Returns:
            是否触发了直达L5
        """
        entry = self._entries.get(entry_id)
        if not entry:
            return False

        entry.emotional_signal = max(entry.emotional_signal, signal_strength)
        entry.importance = self._calculate_importance(entry)

        # 信号强度 ≥ 0.7 时直接晋升至 L5
        if signal_strength >= 0.7 and entry.layer != MemoryLayer.L5_CORE:
            old_layer = entry.layer
            entry.layer = MemoryLayer.L5_CORE
            entry.promoted_at[5] = time.time()
            self._stats["total_promotions"] += 1
            print(f"[MLNF] 情绪等价信号直达L5: {entry_id} "
                  f"(L{old_layer.value} → L5, S={signal_strength:.2f})")
            return True
        return False

    # ==================== 复用计数更新 ====================

    def record_access(self, entry_id: str) -> None:
        """
        记录一次记忆访问，增加复用计数并更新重要度

        复用次数越多 → C 越大 → 重要度越高 → 越不容易被遗忘
        """
        entry = self._entries.get(entry_id)
        if not entry:
            return
        entry.repetition_count += 1
        entry.last_accessed = time.time()
        entry.importance = self._calculate_importance(entry)

    # ==================== 意义标签绑定 ====================

    def bind_meaning_tag(self, entry_id: str, tag_value: float) -> None:
        """
        绑定意义标签 (身份/目标/安全底线相关记忆)

        意义标签值绑定后稳定保留于中高层级，塑造个体行为底色
        """
        entry = self._entries.get(entry_id)
        if not entry:
            return
        entry.meaning_tag_value = max(entry.meaning_tag_value, tag_value)
        entry.importance = self._calculate_importance(entry)

    # ==================== 晋升判定主流程 ====================

    def process_promotions(self) -> List[Tuple[str, MemoryLayer, MemoryLayer]]:
        """
        遍历所有记忆条目，检查是否满足晋升条件

        晋升规则: T > τᵢ AND I > θᵢ → 晋升至 i+1 层
        单向不可逆: L1 → L2 → L3 → L4 → L5，不可回退

        Returns:
            本次晋升的条目列表 [(entry_id, 旧层级, 新层级), ...]
        """
        promotions = []
        now = time.time()

        for entry in self._entries.values():
            if entry.is_deleted:
                continue

            current_layer = entry.layer

            # L5 已达最高层，不再晋升
            if current_layer == MemoryLayer.L5_CORE:
                continue

            # 获取晋升到下一层的阈值
            next_layer = MemoryLayer(current_layer.value + 1)
            thresholds = self.config.promotion_thresholds.get(next_layer)
            if not thresholds:
                continue

            tau, theta = thresholds  # 时间阈值 τ，重要度阈值 θ

            # 计算当前层留存时间
            promoted_time = entry.promoted_at.get(current_layer.value, entry.created_at)
            retention_time = now - promoted_time

            # 双条件判定: 时间达标 AND 重要度达标
            if retention_time > tau and entry.importance > theta:
                old_layer = entry.layer
                entry.layer = next_layer
                entry.promoted_at[next_layer.value] = now
                promotions.append((entry.entry_id, old_layer, next_layer))
                self._stats["total_promotions"] += 1

                print(f"[MLNF] 晋升: {entry.entry_id} "
                      f"(L{old_layer.value} → L{next_layer.value}, "
                      f"I={entry.importance:.3f}, T={retention_time:.0f}s)")

        return promotions

    # ==================== 主动遗忘判定 ====================

    def process_forgetting(self) -> List[str]:
        """
        执行主动遗忘，清理低价值记忆

        遗忘规则: I < θ_forget AND Count(m) < c_min → 遗忘
        两个条件同时满足才遗忘，优先保留高重要度、高复用次数的关键经验

        特殊保护: L5 核心层条目不可删除

        Returns:
            本次遗忘的条目ID列表
        """
        forgotten = []

        for entry_id, entry in list(self._entries.items()):
            if entry.is_deleted:
                continue

            # L5 核心层受保护，不可删除
            if entry.layer == MemoryLayer.L5_CORE:
                continue

            # 双条件判定: 重要度低于遗忘阈值 AND 复用次数不足
            if (entry.importance < self.config.forget_importance_threshold
                    and entry.repetition_count < self.config.forget_min_repetition):
                entry.is_deleted = True
                forgotten.append(entry_id)
                self._stats["total_forgotten"] += 1

                print(f"[MLNF] 遗忘: {entry_id} "
                      f"(I={entry.importance:.3f}, C={entry.repetition_count}, "
                      f"L{entry.layer.value})")

        # 物理删除
        for entry_id in forgotten:
            del self._entries[entry_id]

        return forgotten

    # ==================== 单条目晋升检查 ====================

    def check_single_promotion(self, entry_id: str) -> Optional[MemoryLayer]:
        """
        检查单条记忆是否满足晋升条件

        用于实时场景：某条记忆的重要度刚刚被更新，立刻检查
        """
        entry = self._entries.get(entry_id)
        if not entry or entry.is_deleted:
            return None

        current = entry.layer
        if current == MemoryLayer.L5_CORE:
            return None

        next_layer = MemoryLayer(current.value + 1)
        thresholds = self.config.promotion_thresholds.get(next_layer)
        if not thresholds:
            return None

        tau, theta = thresholds
        promoted_time = entry.promoted_at.get(current.value, entry.created_at)
        retention_time = time.time() - promoted_time

        if retention_time > tau and entry.importance > theta:
            entry.layer = next_layer
            entry.promoted_at[next_layer.value] = time.time()
            self._stats["total_promotions"] += 1
            return next_layer
        return None

    # ==================== 统计查询 ====================

    def get_layer_distribution(self) -> Dict[MemoryLayer, int]:
        """获取各层记忆分布"""
        dist = {layer: 0 for layer in MemoryLayer}
        for entry in self._entries.values():
            if not entry.is_deleted:
                dist[entry.layer] += 1
        return dist

    def get_entry(self, entry_id: str) -> Optional[MemoryEntry]:
        return self._entries.get(entry_id)

    def get_all_entries(self) -> List[MemoryEntry]:
        return [e for e in self._entries.values() if not e.is_deleted]

    def get_stats(self) -> Dict[str, object]:
        return {
            **self._stats,
            "total_active": len([e for e in self._entries.values() if not e.is_deleted]),
            "layer_distribution": {
                f"L{layer.value}": count
                for layer, count in self.get_layer_distribution().items()
            },
        }


# ==================== 单元测试 ====================

if __name__ == "__main__":
    print("=" * 60)
    print("MLNF-Mem 晋升/遗忘核心算法引擎 测试")
    print("=" * 60)

    passed, failed = 0, 0

    print("\n[TC-01] 创建记忆条目 → 初始置于L1")
    try:
        engine = MLNFEngine()
        entry = engine.create_entry("MEM-001", {"event": "测试"}, base_importance=0.5)
        assert entry.layer == MemoryLayer.L1_TEMPORARY
        assert 0 <= entry.importance <= 1
        print(f"   ✅ PASS (I={entry.importance:.3f}, L{entry.layer.value})")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1

    print("\n[TC-02] 高情绪等价信号 → 直达L5")
    try:
        engine = MLNFEngine()
        entry = engine.create_entry("MEM-002", {"event": "碰撞"}, base_importance=0.6)
        assert entry.layer == MemoryLayer.L1_TEMPORARY
        result = engine.apply_emotional_signal("MEM-002", 0.85)
        assert result is True
        assert entry.layer == MemoryLayer.L5_CORE
        print(f"   ✅ PASS (L1 → L5, S=0.85)")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1

    print("\n[TC-03] 复用次数增加 → 重要度上升")
    try:
        engine = MLNFEngine()
        entry = engine.create_entry("MEM-003", {"skill": "抓取"}, base_importance=0.3)
        i_before = entry.importance
        for _ in range(10):
            engine.record_access("MEM-003")
        assert entry.importance > i_before
        print(f"   ✅ PASS (I: {i_before:.3f} → {entry.importance:.3f}, C={entry.repetition_count})")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1

    print("\n[TC-04] 晋升判定 → L1→L2 (强制时间条件)")
    try:
        engine = MLNFEngine()
        # 调低时间阈值以便测试
        engine.config.promotion_thresholds[MemoryLayer.L2_RECENT] = (1.0, 0.1)
        entry = engine.create_entry("MEM-004", {"task": "测试"}, base_importance=0.5)
        entry.repetition_count = 9  # 高复用 → 高重要度
        entry.importance = engine._calculate_importance(entry)
        time.sleep(1.1)  # 等待超过 τ=1.0s
        promotions = engine.process_promotions()
        assert len(promotions) == 1
        assert entry.layer == MemoryLayer.L2_RECENT
        print(f"   ✅ PASS ({promotions[0][1].name} → {promotions[0][2].name})")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1

    print("\n[TC-05] 遗忘判定 → 低价值条目被清理")
    try:
        engine = MLNFEngine()
        entry = engine.create_entry("MEM-005", {"noise": "冗余"}, base_importance=0.02)
        entry.repetition_count = 0  # 从未复用
        entry.importance = engine._calculate_importance(entry)
        forgotten = engine.process_forgetting()
        assert "MEM-005" in forgotten
        assert engine.get_entry("MEM-005") is None
        print(f"   ✅ PASS (遗忘 {len(forgotten)} 条)")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1

    print("\n[TC-06] L5核心层 → 遗忘保护")
    try:
        engine = MLNFEngine()
        entry = engine.create_entry("MEM-006", {"safety": "硬约束"}, base_importance=0.9)
        engine.apply_emotional_signal("MEM-006", 0.95)
        assert entry.layer == MemoryLayer.L5_CORE
        # 手动降低重要度
        entry.importance = 0.01
        entry.repetition_count = 0
        forgotten = engine.process_forgetting()
        assert "MEM-006" not in forgotten
        assert engine.get_entry("MEM-006") is not None
        print(f"   ✅ PASS (L5受保护, 未被遗忘)")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1

    print(f"\n{'='*60}")
    print(f"测试结果: {passed} PASS, {failed} FAIL")
    print(f"{'='*60}")