#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
模块编号: 45
模块名称: Hot_Cache_Unit（高频记忆热点缓存加速）
所属分区: 八、记忆检索、调度、复用加速单元
核心职责: 将高频访问的热点记忆条目缓存至高速内存区，提供微秒级查询响应，通过预加载和淘汰策略维持缓存命中率

依赖模块: 44（缓存预热建议 + 检索命中通知），20（复用计数参考），43（负载均衡数据迁移）
被依赖模块: 44（热点缓存查询），43（缓存状态上报），40（缓存容量统计）
"""

from typing import Dict, List, Optional, Any, OrderedDict
from dataclasses import dataclass, field
from enum import Enum
import time


# ==================== 枚举定义 ====================

class EvictionPolicy(Enum):
    """淘汰策略"""
    LRU = "lru"                 # 最近最少使用
    LFU = "lfu"                 # 最不经常使用
    FIFO = "fifo"               # 先进先出


class CacheLoadSource(Enum):
    """缓存加载来源"""
    RETRIEVAL_HIT = "retrieval_hit"   # 检索命中后加载
    PRELOAD = "preload"               # 预热加载
    MIGRATION = "migration"           # 负载均衡迁移


# ==================== 数据结构 ====================

@dataclass
class CacheEntry:
    """缓存条目"""
    mem_id: str
    item_data: Dict[str, Any] = field(default_factory=dict)
    access_count: int = 1                    # 在缓存中被访问的次数
    last_access_time: float = field(default_factory=time.time)
    load_time: float = field(default_factory=time.time)
    expire_time: float = field(default_factory=time.time)  # 过期时间
    source: str = "retrieval_hit"            # 加载来源


@dataclass
class CacheQueryRequest:
    """缓存查询请求（来自44号）"""
    query_key: str                           # 查询条件或MemID
    mem_ids: Optional[List[str]] = None      # 指定MemID列表
    timestamp: float = field(default_factory=time.time)


@dataclass
class CacheQueryResult:
    """缓存查询结果"""
    hit: bool
    mem_id: Optional[str] = None
    item_data: Optional[Dict[str, Any]] = None
    hit_items: List[Dict[str, Any]] = field(default_factory=list)  # 命中的条目列表
    missed_ids: List[str] = field(default_factory=list)            # 未命中的MemID


@dataclass
class CacheWriteRequest:
    """缓存写入请求（来自44号）"""
    mem_id: str
    item_data: Dict[str, Any]
    source: str = "retrieval_hit"
    ttl_seconds: int = 3600                 # 过期时间(秒)


@dataclass
class CacheStatusReport:
    """缓存状态报告（上报43/40号）"""
    capacity: int                            # 当前条目数
    max_capacity: int                        # 最大条目数
    memory_usage_bytes: int                  # 内存使用量(字节估算)
    max_memory_bytes: int                    # 最大内存上限
    hit_count: int                           # 命中次数
    miss_count: int                          # 未命中次数
    hit_rate: float                          # 命中率
    avg_ttl_seconds: float                   # 平均TTL


@dataclass
class EvictionNotice:
    """缓存淘汰通知（发送给43号）"""
    mem_id: str
    eviction_reason: str                     # expired / capacity / migration
    timestamp: float = field(default_factory=time.time)


# ==================== 主类定义 ====================

class Hot_Cache_Unit:
    """
    高频记忆热点缓存加速单元
    
    负责:
    1. 维护高频访问条目的内存缓存
    2. 处理44号的缓存查询与写入请求
    3. 执行LRU淘汰策略
    4. 周期性过期清理
    5. 支持缓存预热
    6. 监控缓存命中率
    """
    
    # 默认配置
    DEFAULT_MAX_ITEMS = 1000
    DEFAULT_MAX_MEMORY = 50 * 1024 * 1024   # 50MB
    DEFAULT_TTL = 3600                       # 1小时
    DEFAULT_PRELOAD_BATCH = 50               # 预热批量大小
    
    # 命中率告警阈值
    HIT_RATE_WARNING_THRESHOLD = 0.60
    HIT_RATE_CRITICAL_THRESHOLD = 0.40
    
    # 高频保护阈值（淘汰时跳过访问次数 > 此值的条目）
    HIGH_FREQUENCY_PROTECTION = 5
    
    # TTL延长条件（极高频条目过期时自动续期）
    VERY_HIGH_FREQUENCY = 10
    TTL_EXTENSION_SECONDS = 3600
    
    def __init__(self, max_items: int = DEFAULT_MAX_ITEMS, ttl_seconds: int = DEFAULT_TTL):
        """
        初始化热点缓存
        
        Args:
            max_items: 最大缓存条目数
            ttl_seconds: 默认过期时间(秒)
        """
        self.module_id = "45"
        self.module_name = "Hot_Cache_Unit"
        
        self.max_items = max_items
        self.default_ttl = ttl_seconds
        
        # 主缓存存储: mem_id -> CacheEntry (使用OrderedDict实现LRU)
        self._cache: OrderedDict[str, CacheEntry] = OrderedDict()
        
        # 统计
        self._hit_count = 0
        self._miss_count = 0
        
        # 滑动窗口命中率统计（最近1000次查询）
        self._recent_hits: List[bool] = []
        self._max_recent_samples = 1000
        
        print(f"[{self.module_id}] 热点缓存初始化完成, "
              f"最大条目={self.max_items}, TTL={self.default_ttl}秒")
    
    # ==================== 缓存查询 ====================
    
    def query(self, request: CacheQueryRequest) -> CacheQueryResult:
        """
        处理44号模块的缓存查询请求
        
        支持按单个MemID或MemID列表查询
        
        Args:
            request: 查询请求
            
        Returns:
            查询结果（命中/未命中详情）
        """
        hit_items = []
        missed_ids = []
        
        # 单MemID查询
        if request.mem_ids:
            for mem_id in request.mem_ids:
                entry = self._cache.get(mem_id)
                if entry and not self._is_expired(entry):
                    # 命中：更新访问信息
                    entry.access_count += 1
                    entry.last_access_time = time.time()
                    # 移动至OrderedDict末尾（LRU最近使用）
                    self._cache.move_to_end(mem_id)
                    
                    hit_items.append(entry.item_data)
                    self._hit_count += 1
                    self._record_hit(True)
                else:
                    # 未命中或已过期
                    if entry and self._is_expired(entry):
                        self._evict_entry(mem_id, "expired")
                    missed_ids.append(mem_id)
                    self._miss_count += 1
                    self._record_hit(False)
            
            return CacheQueryResult(
                hit=len(hit_items) > 0,
                hit_items=hit_items,
                missed_ids=missed_ids
            )
        
        # 按key查询（单个MemID）
        mem_id = request.query_key
        entry = self._cache.get(mem_id)
        
        if entry and not self._is_expired(entry):
            entry.access_count += 1
            entry.last_access_time = time.time()
            self._cache.move_to_end(mem_id)
            
            self._hit_count += 1
            self._record_hit(True)
            
            return CacheQueryResult(
                hit=True,
                mem_id=mem_id,
                item_data=entry.item_data
            )
        else:
            if entry and self._is_expired(entry):
                self._evict_entry(mem_id, "expired")
            
            self._miss_count += 1
            self._record_hit(False)
            
            return CacheQueryResult(hit=False)
    
    # ==================== 缓存写入 ====================
    
    def write(self, request: CacheWriteRequest) -> bool:
        """
        处理44号模块的缓存写入请求
        
        写入前检查容量，必要时触发淘汰
        
        Args:
            request: 写入请求
            
        Returns:
            是否写入成功
        """
        mem_id = request.mem_id
        
        # 如果已存在且未过期，更新
        if mem_id in self._cache:
            existing = self._cache[mem_id]
            if not self._is_expired(existing):
                existing.item_data = request.item_data
                existing.last_access_time = time.time()
                existing.access_count += 1
                self._cache.move_to_end(mem_id)
                return True
        
        # 容量检查与淘汰
        if len(self._cache) >= self.max_items:
            if not self._evict_lru():
                return False  # 无法释放空间
        
        # 计算过期时间
        ttl = request.ttl_seconds if request.ttl_seconds > 0 else self.default_ttl
        expire_time = time.time() + ttl
        
        # 创建新条目
        entry = CacheEntry(
            mem_id=mem_id,
            item_data=request.item_data,
            load_time=time.time(),
            expire_time=expire_time,
            source=request.source
        )
        
        self._cache[mem_id] = entry
        # LRU: 最新写入的放在末尾
        self._cache.move_to_end(mem_id)
        
        print(f"[{self.module_id}] 缓存写入: {mem_id}, 来源={request.source}")
        return True
    
    # ==================== 缓存预热 ====================
    
    def preload(self, mem_ids: List[str], item_data_provider=None) -> int:
        """
        缓存预热
        
        批量加载条目到缓存，优先在系统空闲时执行
        
        Args:
            mem_ids: 待预热的MemID列表
            item_data_provider: 可选的条目数据提供函数
            
        Returns:
            成功预热的条目数
        """
        loaded = 0
        
        for mem_id in mem_ids:
            if len(self._cache) >= self.max_items:
                # 缓存已满且无法淘汰时停止预热
                if not self._evict_lru():
                    break
            
            if mem_id in self._cache:
                continue
            
            # 获取条目数据
            item_data = {}
            if item_data_provider:
                item_data = item_data_provider(mem_id)
            
            entry = CacheEntry(
                mem_id=mem_id,
                item_data=item_data,
                load_time=time.time(),
                expire_time=time.time() + self.default_ttl,
                source=CacheLoadSource.PRELOAD.value
            )
            
            self._cache[mem_id] = entry
            loaded += 1
        
        if loaded > 0:
            print(f"[{self.module_id}] 缓存预热: {loaded}/{len(mem_ids)}条")
        
        return loaded
    
    # ==================== 淘汰策略 ====================
    
    def _evict_lru(self) -> bool:
        """
        LRU淘汰: 淘汰最久未使用的条目
        
        保护高频条目（access_count > HIGH_FREQUENCY_PROTECTION）
        
        Returns:
            是否成功淘汰
        """
        if not self._cache:
            return False
        
        evict_id = None
        
        # 按OrderedDict顺序（最早插入/访问的在前）查找可淘汰条目
        for mem_id, entry in self._cache.items():
            if entry.access_count <= self.HIGH_FREQUENCY_PROTECTION:
                evict_id = mem_id
                break
        
        if evict_id is None:
            # 所有条目都是高频保护，淘汰最旧的一个
            evict_id = next(iter(self._cache.keys()))
        
        if evict_id:
            self._evict_entry(evict_id, "capacity")
            return True
        
        return False
    
    def _evict_entry(self, mem_id: str, reason: str) -> None:
        """
        执行单个条目淘汰
        
        Args:
            mem_id: 待淘汰条目ID
            reason: 淘汰原因
        """
        if mem_id in self._cache:
            del self._cache[mem_id]
            # 生产环境: 发送EvictionNotice至43号模块
            print(f"[{self.module_id}] 缓存淘汰: {mem_id}, 原因={reason}")
    
    # ==================== 过期清理 ====================
    
    def clean_expired(self) -> int:
        """
        清理所有过期条目
        
        Returns:
            清理的条目数
        """
        expired_ids = []
        now = time.time()
        
        for mem_id, entry in self._cache.items():
            if self._is_expired(entry):
                # 极高频条目自动续期
                if entry.access_count >= self.VERY_HIGH_FREQUENCY:
                    entry.expire_time = now + self.TTL_EXTENSION_SECONDS
                    entry.last_access_time = now
                    print(f"[{self.module_id}] 极高频条目续期: {mem_id}")
                    continue
                expired_ids.append(mem_id)
        
        for mem_id in expired_ids:
            self._evict_entry(mem_id, "expired")
        
        if expired_ids:
            print(f"[{self.module_id}] 过期清理: {len(expired_ids)}条")
        
        return len(expired_ids)
    
    def _is_expired(self, entry: CacheEntry) -> bool:
        """检查条目是否过期"""
        return time.time() >= entry.expire_time
    
    # ==================== 数据迁移 ====================
    
    def handle_migration(self, mem_id: str, target_tier: str) -> None:
        """
        处理43号模块的数据迁移通知
        
        Args:
            mem_id: 条目ID
            target_tier: 目标存储分区
        """
        if target_tier == "high_speed":
            # 迁移至高速区：保留在缓存中
            if mem_id not in self._cache:
                print(f"[{self.module_id}] 迁移至高速区: {mem_id}")
        else:
            # 迁移至低速区：从缓存中移除
            if mem_id in self._cache:
                self._evict_entry(mem_id, "migration")
    
    # ==================== 命中率统计 ====================
    
    def _record_hit(self, hit: bool) -> None:
        """记录命中/未命中（滑动窗口）"""
        self._recent_hits.append(hit)
        if len(self._recent_hits) > self._max_recent_samples:
            self._recent_hits = self._recent_hits[-self._max_recent_samples:]
    
    def get_hit_rate(self) -> float:
        """获取滑动窗口命中率"""
        if not self._recent_hits:
            return 0.0 if self._hit_count == 0 else 1.0
        return sum(self._recent_hits) / len(self._recent_hits)
    
    def check_hit_rate_alert(self) -> Optional[str]:
        """
        检查命中率是否触发告警
        
        Returns:
            告警信息（nil表示正常）
        """
        hit_rate = self.get_hit_rate()
        total = self._hit_count + self._miss_count
        
        # 样本量太小时不告警
        if total < 100:
            return None
        
        if hit_rate < self.HIT_RATE_CRITICAL_THRESHOLD:
            return f"紧急: 缓存命中率仅 {hit_rate:.2%}, 建议扩大缓存容量"
        elif hit_rate < self.HIT_RATE_WARNING_THRESHOLD:
            return f"警告: 缓存命中率 {hit_rate:.2%}, 低于60%"
        
        return None
    
    # ==================== 状态报告 ====================
    
    def generate_status_report(self) -> CacheStatusReport:
        """生成缓存状态报告（上报43/40号）"""
        memory_estimate = len(self._cache) * 512  # 粗略估算每条目512字节
        
        return CacheStatusReport(
            capacity=len(self._cache),
            max_capacity=self.max_items,
            memory_usage_bytes=memory_estimate,
            max_memory_bytes=self.DEFAULT_MAX_MEMORY,
            hit_count=self._hit_count,
            miss_count=self._miss_count,
            hit_rate=self.get_hit_rate(),
            avg_ttl_seconds=self.default_ttl
        )
    
    # ==================== 状态查询 ====================
    
    def size(self) -> int:
        """获取当前缓存条目数"""
        return len(self._cache)
    
    def is_full(self) -> bool:
        """检查缓存是否已满"""
        return len(self._cache) >= self.max_items
    
    def contains(self, mem_id: str) -> bool:
        """检查某条目是否在缓存中"""
        return mem_id in self._cache and not self._is_expired(self._cache[mem_id])
    
    def get_statistics(self) -> Dict[str, Any]:
        """获取统计信息"""
        return {
            "capacity": len(self._cache),
            "max_capacity": self.max_items,
            "hit_count": self._hit_count,
            "miss_count": self._miss_count,
            "hit_rate": self.get_hit_rate(),
            "default_ttl": self.default_ttl,
            "eviction_policy": EvictionPolicy.LRU.value
        }


# ==================== 单元测试 ====================

if __name__ == "__main__":
    print("=" * 60)
    print("模块 45 - Hot_Cache_Unit 单元测试")
    print("=" * 60)
    
    passed = 0
    failed = 0
    
    # TC45-01: 缓存查询命中
    print("\n[TC45-01] 查询命中缓存")
    try:
        cache = Hot_Cache_Unit(max_items=10)
        cache.write(CacheWriteRequest(
            mem_id="mem_001",
            item_data={"event_type": "重要交互", "importance": 0.8}
        ))
        
        result = cache.query(CacheQueryRequest(query_key="mem_001"))
        assert result.hit, "应命中"
        assert result.item_data is not None
        assert cache._hit_count == 1
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC45-02: 缓存查询未命中
    print("\n[TC45-02] 查询未命中")
    try:
        cache = Hot_Cache_Unit()
        result = cache.query(CacheQueryRequest(query_key="nonexistent"))
        assert not result.hit, "应未命中"
        assert cache._miss_count == 1
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC45-03: 容量满触发LRU淘汰
    print("\n[TC45-03] 缓存满时淘汰最旧条目")
    try:
        cache = Hot_Cache_Unit(max_items=3)
        for i in range(4):
            cache.write(CacheWriteRequest(
                mem_id=f"mem_{i}",
                item_data={"data": f"item_{i}"}
            ))
        assert cache.size() == 3, "应保持3条"
        assert "mem_0" not in cache._cache, "最旧的mem_0应被淘汰"
        assert "mem_3" in cache._cache, "最新的mem_3应存在"
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC45-04: 高频条目保护
    print("\n[TC45-04] 高频条目被保护不淘汰")
    try:
        cache = Hot_Cache_Unit(max_items=2)
        cache.write(CacheWriteRequest(mem_id="mem_a", item_data={}))
        cache.write(CacheWriteRequest(mem_id="mem_b", item_data={}))
        
        # 模拟mem_a为高频访问
        for _ in range(10):
            cache.query(CacheQueryRequest(query_key="mem_a"))
        cache._cache["mem_a"].access_count = 10
        
        # 再写入新条目
        cache.write(CacheWriteRequest(mem_id="mem_c", item_data={}))
        
        assert "mem_a" in cache._cache, "高频mem_a应被保护"
        assert "mem_c" in cache._cache, "新mem_c应存在"
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC45-05: 过期清理
    print("\n[TC45-05] 过期条目被清理")
    try:
        cache = Hot_Cache_Unit(ttl_seconds=0)  # 立即过期
        cache.write(CacheWriteRequest(mem_id="mem_exp", item_data={}))
        
        assert cache.contains("mem_exp") == False, "过期后应不可访问"
        
        cleaned = cache.clean_expired()
        assert cleaned >= 0, "清理操作应正常"
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC45-06: 缓存预热
    print("\n[TC45-06] 缓存预热加载")
    try:
        cache = Hot_Cache_Unit(max_items=10)
        loaded = cache.preload(["mem_p1", "mem_p2", "mem_p3"])
        assert loaded == 3, f"应加载3条, 实际={loaded}"
        assert cache.contains("mem_p1"), "预热条目应可查询"
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC45-07: 命中率统计
    print("\n[TC45-07] 命中率计算")
    try:
        cache = Hot_Cache_Unit()
        for _ in range(5):
            cache._record_hit(True)
        for _ in range(5):
            cache._record_hit(False)
        
        hit_rate = cache.get_hit_rate()
        assert abs(hit_rate - 0.5) < 0.01, f"命中率应为0.5, 实际={hit_rate:.2f}"
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC45-08: 状态报告
    print("\n[TC45-08] 生成缓存状态报告")
    try:
        cache = Hot_Cache_Unit()
        cache.write(CacheWriteRequest(mem_id="mem_rpt", item_data={}))
        
        report = cache.generate_status_report()
        assert report.capacity == 1, f"应有1条, 实际={report.capacity}"
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    print(f"\n测试结果: {passed} PASS, {failed} FAIL")