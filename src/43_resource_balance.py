#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
模块编号: 43
模块名称: Resource_Balance_Unit（冷热记忆负载均衡）
所属分区: 七、全局容量 & 资源约束单元
核心职责: 动态调整冷热记忆数据的存储位置与资源分配，将高频热点数据保留在高速存储区，低频冷数据迁移至低速存储区，优化整体存储资源利用效率

依赖模块: 44（访问热度统计），45（热点缓存数据），40（容量配额参考），42（冷归档存储信息）
被依赖模块: 45（缓存预加载建议），03/06/09/12（存储迁移指令），40（资源使用率上报）
"""

from typing import Dict, List, Optional, Any
from dataclasses import dataclass, field
from enum import Enum
import time


# ==================== 枚举定义 ====================

class HeatLevel(Enum):
    """冷热数据分级"""
    HOT = "hot"            # 热（24小时内访问≥5次）→ 高速存储区
    WARM = "warm"          # 温（7天内访问≥3次）→ 标准存储区
    COLD = "cold"          # 冷（30天内访问≥1次）→ 低速存储区
    FROZEN = "frozen"      # 冻（30天内无访问）→ 归档存储区


class StorageTier(Enum):
    """存储分区"""
    HIGH_SPEED = "high_speed"      # 高速存储区（内存/缓存）
    STANDARD = "standard"           # 标准存储区（SSD持久化）
    LOW_SPEED = "low_speed"         # 低速存储区（HDD持久化）
    ARCHIVE = "archive"             # 归档存储区（压缩冷存储）


# ==================== 数据结构 ====================

@dataclass
class AccessHeatData:
    """访问热度统计数据（来自44号）"""
    mem_id: str
    access_count_24h: int = 0        # 24小时内访问次数
    access_count_7d: int = 0         # 7天内访问次数
    access_count_30d: int = 0        # 30天内访问次数
    last_access_time: float = 0.0    # 最近访问时间


@dataclass
class StorageTierStatus:
    """存储分区状态"""
    tier: StorageTier
    current_usage: int               # 当前占用（字节）
    target_capacity_ratio: float     # 目标容量占比
    target_load_ratio: float         # 目标负载率上限


@dataclass
class MigrationInstruction:
    """数据迁移指令（发送给各层存储模块）"""
    mem_id: str
    source_tier: StorageTier
    target_tier: StorageTier
    priority: int = 0                # 0最高
    reason: str = ""


@dataclass
class BalanceReport:
    """负载均衡状态报告"""
    high_speed_usage: float
    standard_usage: float
    low_speed_usage: float
    archive_usage: float
    migration_queue_size: int
    balance_index: float            # 负载均衡指数 [0, 1]
    trend: str = "stable"


@dataclass
class CachePreloadSuggestion:
    """缓存预加载建议（发送给45号）"""
    mem_ids: List[str]
    reason: str = "predicted_hotspot"
    timestamp: float = field(default_factory=time.time)


# ==================== 主类定义 ====================

class Resource_Balance_Unit:
    """
    冷热记忆负载均衡单元
    
    负责:
    1. 接收44号的访问热度统计数据
    2. 对条目进行冷热分级
    3. 监控各存储分区的占用率
    4. 生成数据迁移指令（热→标准、标准→低速、低速→归档）
    5. 生成缓存预加载建议
    6. 周期性上报负载均衡状态至01号模块
    """
    
    # 冷热分级标准
    HOT_ACCESS_24H = 5         # 24小时内访问≥5次为热
    WARM_ACCESS_7D = 3         # 7天内访问≥3次为温
    COLD_ACCESS_30D = 1        # 30天内访问≥1次为冷
    
    # 存储分区目标配置
    TIER_CONFIG = {
        StorageTier.HIGH_SPEED: {"capacity_ratio": 0.10, "load_ratio": 0.80},
        StorageTier.STANDARD: {"capacity_ratio": 0.40, "load_ratio": 0.85},
        StorageTier.LOW_SPEED: {"capacity_ratio": 0.30, "load_ratio": 0.90},
        StorageTier.ARCHIVE: {"capacity_ratio": 0.20, "load_ratio": 0.95},
    }
    
    def __init__(self):
        self.module_id = "43"
        self.module_name = "Resource_Balance_Unit"
        
        # 各存储分区当前占用（字节）
        self._tier_usage: Dict[StorageTier, int] = {
            StorageTier.HIGH_SPEED: 0,
            StorageTier.STANDARD: 0,
            StorageTier.LOW_SPEED: 0,
            StorageTier.ARCHIVE: 0,
        }
        
        # 全局总容量（由40号模块提供）
        self._total_capacity: int = 10 * 1024 * 1024 * 1024  # 默认10GB
        
        # 迁移队列
        self._migration_queue: List[MigrationInstruction] = []
        
        # 统计
        self._total_migrations = 0
        
        print(f"[{self.module_id}] 冷热记忆负载均衡单元初始化完成")
    
    # ==================== 热度分级 ====================
    
    def classify_heat_level(self, heat_data: AccessHeatData) -> HeatLevel:
        """
        根据访问统计数据对条目进行冷热分级
        
        Args:
            heat_data: 访问热度数据
            
        Returns:
            冷热级别
        """
        now = time.time()
        days_since_access = (now - heat_data.last_access_time) / 86400 if heat_data.last_access_time > 0 else 999
        
        if heat_data.access_count_24h >= self.HOT_ACCESS_24H:
            return HeatLevel.HOT
        elif heat_data.access_count_7d >= self.WARM_ACCESS_7D:
            return HeatLevel.WARM
        elif heat_data.access_count_30d >= self.COLD_ACCESS_30D or days_since_access <= 30:
            return HeatLevel.COLD
        else:
            return HeatLevel.FROZEN
    
    # ==================== 迁移决策 ====================
    
    def generate_migration_instructions(
        self, heat_classifications: Dict[str, HeatLevel]
    ) -> List[MigrationInstruction]:
        """
        根据冷热分级生成数据迁移指令
        
        规则:
        - 热数据不在高速区 → 迁移至高速区
        - 冻数据不在归档区 → 迁移至归档区
        - 根据各存储分区占用率进行上下迁移
        
        Args:
            heat_classifications: mem_id → HeatLevel 映射
            
        Returns:
            迁移指令列表
        """
        instructions = []
        
        for mem_id, heat_level in heat_classifications.items():
            current_tier = self._infer_current_tier(mem_id)  # 推断当前所在分区
            
            target_tier = self._heat_to_tier(heat_level)
            
            if current_tier != target_tier:
                # 高速区已满时，只降不升
                if target_tier == StorageTier.HIGH_SPEED and self._is_tier_full(StorageTier.HIGH_SPEED):
                    continue
                
                priority = 0 if heat_level == HeatLevel.HOT else 1
                instructions.append(MigrationInstruction(
                    mem_id=mem_id,
                    source_tier=current_tier,
                    target_tier=target_tier,
                    priority=priority,
                    reason=f"冷热分级变更: {heat_level.value}"
                ))
        
        self._migration_queue.extend(instructions)
        self._total_migrations += len(instructions)
        
        if instructions:
            print(f"[{self.module_id}] 生成迁移指令: {len(instructions)}条, "
                  f"队列总计{len(self._migration_queue)}条")
        
        return instructions
    
    def _infer_current_tier(self, mem_id: str) -> StorageTier:
        """推断条目当前所在存储分区（简化实现）"""
        # 实际系统中从各层存储模块查询，此处返回默认值
        return StorageTier.STANDARD
    
    def _heat_to_tier(self, heat_level: HeatLevel) -> StorageTier:
        """冷热级别到存储分区的映射"""
        mapping = {
            HeatLevel.HOT: StorageTier.HIGH_SPEED,
            HeatLevel.WARM: StorageTier.STANDARD,
            HeatLevel.COLD: StorageTier.LOW_SPEED,
            HeatLevel.FROZEN: StorageTier.ARCHIVE,
        }
        return mapping.get(heat_level, StorageTier.STANDARD)
    
    def _is_tier_full(self, tier: StorageTier) -> bool:
        """检查存储分区是否已满"""
        usage = self._tier_usage.get(tier, 0)
        config = self.TIER_CONFIG.get(tier, {})
        capacity_ratio = config.get("capacity_ratio", 0.1)
        load_ratio = config.get("load_ratio", 0.8)
        
        tier_capacity = int(self._total_capacity * capacity_ratio)
        if tier_capacity == 0:
            return True
        
        return usage / tier_capacity >= load_ratio
    
    # ==================== 存储分区管理 ====================
    
    def update_total_capacity(self, total_bytes: int) -> None:
        """更新全局总容量（40号模块提供）"""
        self._total_capacity = total_bytes
    
    def update_tier_usage(self, tier_usages: Dict[StorageTier, int]) -> None:
        """更新各存储分区占用"""
        self._tier_usage.update(tier_usages)
    
    # ==================== 缓存预加载建议 ====================
    
    def generate_preload_suggestions(
        self, heat_classifications: Dict[str, HeatLevel]
    ) -> Optional[CachePreloadSuggestion]:
        """
        生成缓存预加载建议
        
        将即将成为热点的条目预先加载到热点缓存
        
        Args:
            heat_classifications: 冷热分级结果
            
        Returns:
            预加载建议
        """
        # 筛选温数据中最近访问时间较近的条目作为潜在热点
        warm_candidates = [
            mem_id for mem_id, level in heat_classifications.items()
            if level == HeatLevel.WARM
        ]
        
        if not warm_candidates:
            return None
        
        # 限制预加载数量
        max_preload = min(len(warm_candidates), 50)
        selected = warm_candidates[:max_preload]
        
        return CachePreloadSuggestion(
            mem_ids=selected,
            reason="predicted_hotspot"
        )
    
    # ==================== 状态报告 ====================
    
    def generate_balance_report(self) -> BalanceReport:
        """生成负载均衡状态报告（上报01号）"""
        total = self._total_capacity
        if total == 0:
            return BalanceReport(0, 0, 0, 0, 0, 0)
        
        hs_usage = self._tier_usage.get(StorageTier.HIGH_SPEED, 0) / (total * 0.10) if total > 0 else 0
        std_usage = self._tier_usage.get(StorageTier.STANDARD, 0) / (total * 0.40) if total > 0 else 0
        ls_usage = self._tier_usage.get(StorageTier.LOW_SPEED, 0) / (total * 0.30) if total > 0 else 0
        ar_usage = self._tier_usage.get(StorageTier.ARCHIVE, 0) / (total * 0.20) if total > 0 else 0
        
        # 负载均衡指数（各分区使用率的标准差越小越均衡）
        import math
        usages = [hs_usage, std_usage, ls_usage, ar_usage]
        mean_usage = sum(usages) / len(usages) if usages else 0
        variance = sum((u - mean_usage) ** 2 for u in usages) / len(usages) if usages else 0
        std_dev = math.sqrt(variance)
        balance_index = max(0.0, min(1.0, 1.0 - std_dev))
        
        return BalanceReport(
            high_speed_usage=hs_usage,
            standard_usage=std_usage,
            low_speed_usage=ls_usage,
            archive_usage=ar_usage,
            migration_queue_size=len(self._migration_queue),
            balance_index=balance_index
        )
    
    # ==================== 状态查询 ====================
    
    def get_migration_queue_size(self) -> int:
        return len(self._migration_queue)
    
    def get_statistics(self) -> Dict[str, Any]:
        """获取统计信息"""
        return {
            "total_migrations": self._total_migrations,
            "migration_queue_size": len(self._migration_queue),
            "tier_usage": {k.value: v for k, v in self._tier_usage.items()},
            "total_capacity": self._total_capacity,
        }


# ==================== 单元测试 ====================

if __name__ == "__main__":
    print("=" * 60)
    print("模块 43 - Resource_Balance_Unit 单元测试")
    print("=" * 60)
    
    passed = 0
    failed = 0
    
    # TC43-01: 热度分级 - HOT
    print("\n[TC43-01] 24h访问≥5次 -> HOT")
    try:
        unit = Resource_Balance_Unit()
        data = AccessHeatData(mem_id="mem_hot", access_count_24h=8, access_count_7d=20, access_count_30d=50, last_access_time=time.time())
        level = unit.classify_heat_level(data)
        assert level == HeatLevel.HOT, f"应为HOT, 实际={level.value}"
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC43-02: 热度分级 - FROZEN
    print("\n[TC43-02] 30天内无访问 -> FROZEN")
    try:
        unit = Resource_Balance_Unit()
        data = AccessHeatData(mem_id="mem_frozen", access_count_24h=0, access_count_7d=0, access_count_30d=0, last_access_time=time.time() - 40*86400)
        level = unit.classify_heat_level(data)
        assert level == HeatLevel.FROZEN, f"应为FROZEN, 实际={level.value}"
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC43-03: 生成迁移指令
    print("\n[TC43-03] 冷热分级变更 -> 生成迁移")
    try:
        unit = Resource_Balance_Unit()
        classifications = {"mem_a": HeatLevel.HOT, "mem_b": HeatLevel.FROZEN}
        instructions = unit.generate_migration_instructions(classifications)
        assert len(instructions) >= 1, "应生成迁移指令"
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC43-04: 缓存预加载建议
    print("\n[TC43-04] 温数据预加载")
    try:
        unit = Resource_Balance_Unit()
        classifications = {"mem_warm": HeatLevel.WARM, "mem_cold": HeatLevel.COLD}
        suggestion = unit.generate_preload_suggestions(classifications)
        assert suggestion is not None, "应有预加载建议"
        assert "mem_warm" in suggestion.mem_ids, "应包含温数据"
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC43-05: 负载均衡报告
    print("\n[TC43-05] 生成负载均衡报告")
    try:
        unit = Resource_Balance_Unit()
        report = unit.generate_balance_report()
        assert 0.0 <= report.balance_index <= 1.0, "均衡指数应在[0,1]"
        print(f"   均衡指数: {report.balance_index:.3f}")
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    print(f"\n测试结果: {passed} PASS, {failed} FAIL")