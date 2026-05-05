#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
模块编号: 48
模块名称: Batch_Task_Scheduler（记忆后台批处理调度）
所属分区: 八、记忆检索、调度、复用加速单元
核心职责: 统一调度记忆系统的所有后台批处理任务，管理任务队列、优先级、执行周期与并发控制，确保核心实时操作不受后台任务干扰

依赖模块: 01（任务策略配置），56（定时刷新触发），28（遗忘扫描触发），35（收敛检测触发），43（负载均衡触发），33（闲置扫描触发），42（过期清理触发），47（批量状态同步触发）
被依赖模块: 56/28/35/43/33/42/47（任务触发信号），01（调度状态上报），55（调度日志归档）
"""

from typing import Dict, List, Optional, Any, Callable
from dataclasses import dataclass, field
from enum import Enum
import time
import heapq


# ==================== 枚举定义 ====================

class TaskPriority(Enum):
    """任务优先级（0最高）"""
    CRITICAL = 0    # 系统关键任务，不可延迟
    HIGH = 1        # 重要维护任务，优先执行
    NORMAL = 2      # 常规维护任务
    LOW = 3         # 优化类任务，可延后
    IDLE = 4        # 仅在系统完全空闲时执行


class TaskStatus(Enum):
    """任务状态"""
    ACTIVE = "active"
    PAUSED = "paused"
    DISABLED = "disabled"
    RUNNING = "running"


class ScheduleType(Enum):
    """调度类型"""
    PERIODIC = "periodic"       # 周期执行
    CRON = "cron"               # 定时表达式
    EVENT_DRIVEN = "event"      # 事件驱动
    MANUAL = "manual"           # 手动触发


# ==================== 数据结构 ====================

@dataclass
class TaskRegistration:
    """任务注册信息"""
    task_id: str
    task_type: str                          # 任务类型描述
    target_module: str                      # 目标模块编号
    priority: TaskPriority = TaskPriority.NORMAL
    schedule_type: ScheduleType = ScheduleType.PERIODIC
    interval_seconds: float = 3600.0        # 执行间隔（秒）
    max_duration_seconds: float = 300.0     # 最大执行时长
    max_retries: int = 3                    # 最大重试次数
    status: TaskStatus = TaskStatus.ACTIVE
    last_run_time: float = 0.0
    next_run_time: float = 0.0
    retry_count: int = 0
    # 回调（生产环境为总线信号）
    callback: Optional[Callable] = None


@dataclass
class ScheduleConfig:
    """调度策略配置"""
    max_concurrent_tasks: int = 3           # 最大并发任务数
    time_slice_ms: int = 100                # 单个任务时间片（毫秒）
    max_queue_size: int = 500               # 任务队列最大长度
    system_busy_cpu_threshold: float = 0.80 # CPU繁忙阈值
    system_busy_mem_threshold: float = 0.85 # 内存繁忙阈值
    max_duration_by_priority: Dict[int, float] = field(default_factory=lambda: {
        0: 30.0,   # CRITICAL: 30秒
        1: 120.0,  # HIGH: 120秒
        2: 300.0,  # NORMAL: 300秒
        3: 600.0,  # LOW: 600秒
        4: 1800.0, # IDLE: 1800秒
    })


@dataclass
class TaskSignal:
    """任务触发信号（发送给目标模块）"""
    task_id: str
    task_type: str
    target_module: str
    trigger_time: float
    priority: TaskPriority


@dataclass
class SchedulerStatus:
    """调度器状态报告"""
    queue_length: int
    running_tasks: int
    active_tasks: int
    paused_tasks: int
    avg_wait_time_seconds: float
    total_signals_sent: int
    system_busy: bool
    timestamp: float = field(default_factory=time.time)


# ==================== 主类定义 ====================

class Batch_Task_Scheduler:
    """
    记忆后台批处理调度单元
    
    负责:
    1. 接收各模块的任务注册与注销请求
    2. 维护基于优先级的任务就绪队列
    3. 按调度周期触发任务执行
    4. 管理并发执行的任务数
    5. 系统繁忙时自动暂停低优先级任务
    6. 任务超时监控与失败重试
    7. 周期性上报调度器状态
    """
    
    def __init__(self):
        self.module_id = "48"
        self.module_name = "Batch_Task_Scheduler"
        
        # 调度策略配置
        self.config = ScheduleConfig()
        
        # 任务注册表: task_id -> TaskRegistration
        self._registry: Dict[str, TaskRegistration] = {}
        
        # 当前正在运行的任务: task_id -> start_time
        self._running_tasks: Dict[str, float] = {}
        
        # 模拟系统负载（简化实现）
        self._cpu_usage: float = 0.0
        self._mem_usage: float = 0.0
        
        # 统计
        self._total_signals_sent = 0
        self._total_tasks_registered = 0
        
        # 记录最近的任务等待时间用于计算平均值
        self._recent_wait_times: List[float] = []
        
        print(f"[{self.module_id}] 记忆后台批处理调度器初始化完成, "
              f"最大并发={self.config.max_concurrent_tasks}")
    
    # ==================== 任务注册与注销 ====================
    
    def register_task(self, task: TaskRegistration) -> Tuple[bool, str]:
        """
        注册新任务
        
        Args:
            task: 任务注册信息
            
        Returns:
            (是否成功, 消息)
        """
        # 检查队列长度
        active_count = sum(
            1 for t in self._registry.values()
            if t.status in (TaskStatus.ACTIVE, TaskStatus.RUNNING)
        )
        if active_count >= self.config.max_queue_size:
            return False, f"任务队列已满 ({active_count}/{self.config.max_queue_size})"
        
        # 设置首次执行时间
        if task.next_run_time == 0.0:
            task.next_run_time = time.time() + task.interval_seconds
        
        self._registry[task.task_id] = task
        self._total_tasks_registered += 1
        
        print(f"[{self.module_id}] 注册任务: {task.task_id} | "
              f"类型={task.task_type}, 优先级={task.priority.name}, "
              f"周期={task.interval_seconds}s")
        
        return True, f"任务 {task.task_id} 注册成功"
    
    def unregister_task(self, task_id: str) -> bool:
        """
        注销任务
        
        Args:
            task_id: 任务ID
            
        Returns:
            是否成功
        """
        if task_id in self._registry:
            del self._registry[task_id]
            # 如果正在运行，也清理运行记录
            if task_id in self._running_tasks:
                del self._running_tasks[task_id]
            print(f"[{self.module_id}] 注销任务: {task_id}")
            return True
        return False
    
    # ==================== 调度主循环 ====================
    
    def tick(self, current_time: Optional[float] = None) -> List[TaskSignal]:
        """
        调度主循环（每100ms调用一次）
        
        处理逻辑:
        1. 扫描注册表中所有ACTIVE状态的任务
        2. 当前时间 ≥ next_run_time 的任务加入就绪队列
        3. 就绪队列按优先级排序
        4. 检查系统负载状态
        5. 检查并发数限制
        6. 发送任务触发信号
        
        Args:
            current_time: 模拟的当前时间（测试用）
            
        Returns:
            本轮触发的任务信号列表
        """
        if current_time is None:
            current_time = time.time()
        
        signals = []
        
        # 第一步: 收集就绪任务
        ready_tasks = []
        for task_id, task in self._registry.items():
            if task.status != TaskStatus.ACTIVE:
                continue
            if task.next_run_time <= current_time:
                ready_tasks.append(task)
        
        # 第二步: 按优先级排序（优先级数值小的在前）
        ready_tasks.sort(key=lambda t: (t.priority.value, t.next_run_time))
        
        # 第三步: 检查系统繁忙状态
        is_system_busy = self._is_system_busy()
        
        # 第四步: 逐个触发任务
        for task in ready_tasks:
            # 系统繁忙时仅执行CRITICAL和HIGH任务
            if is_system_busy and task.priority.value > TaskPriority.HIGH.value:
                continue
            
            # 并发数限制
            if len(self._running_tasks) >= self.config.max_concurrent_tasks:
                break
            
            # 发送触发信号
            signal = TaskSignal(
                task_id=task.task_id,
                task_type=task.task_type,
                target_module=task.target_module,
                trigger_time=current_time,
                priority=task.priority
            )
            signals.append(signal)
            
            # 更新任务状态
            task.status = TaskStatus.RUNNING
            task.last_run_time = current_time
            self._running_tasks[task.task_id] = current_time
            
            self._total_signals_sent += 1
        
        if signals:
            print(f"[{self.module_id}] 调度触发: {len(signals)}个任务, "
                  f"系统繁忙={is_system_busy}")
        
        return signals
    
    # ==================== 任务完成与失败处理 ====================
    
    def mark_completed(self, task_id: str, success: bool = True) -> None:
        """
        标记任务执行完成
        
        Args:
            task_id: 任务ID
            success: 是否执行成功
        """
        if task_id not in self._registry:
            return
        
        task = self._registry[task_id]
        
        # 从运行列表中移除
        if task_id in self._running_tasks:
            start_time = self._running_tasks.pop(task_id)
            wait_time = time.time() - start_time
            self._recent_wait_times.append(wait_time)
            # 只保留最近100个样本
            if len(self._recent_wait_times) > 100:
                self._recent_wait_times = self._recent_wait_times[-100:]
        
        if success:
            # 成功: 重置重试计数，计算下次执行时间
            task.retry_count = 0
            task.next_run_time = time.time() + task.interval_seconds
            task.status = TaskStatus.ACTIVE
        else:
            # 失败: 增加重试计数
            task.retry_count += 1
            if task.retry_count >= task.max_retries:
                task.status = TaskStatus.PAUSED
                print(f"[{self.module_id}] 任务 {task_id} 已达最大重试次数({task.max_retries}), 自动暂停")
            else:
                # 重试: 较短间隔后再次执行
                task.next_run_time = time.time() + min(60, task.interval_seconds / 10)
                task.status = TaskStatus.ACTIVE
    
    # ==================== 超时监控 ====================
    
    def check_timeouts(self) -> List[str]:
        """
        检查运行中任务的超时情况
        
        Returns:
            超时的任务ID列表
        """
        now = time.time()
        timeout_ids = []
        
        for task_id, start_time in list(self._running_tasks.items()):
            task = self._registry.get(task_id)
            if task is None:
                continue
            
            max_duration = self.config.max_duration_by_priority.get(
                task.priority.value, 300.0
            )
            
            elapsed = now - start_time
            if elapsed >= max_duration:
                timeout_ids.append(task_id)
                # 标记为暂停，等待人工处理
                task.status = TaskStatus.PAUSED
                del self._running_tasks[task_id]
                
                print(f"[{self.module_id}] 任务超时: {task_id} | "
                      f"已执行{elapsed:.0f}秒 > 最大{max_duration:.0f}秒, 自动暂停")
        
        return timeout_ids
    
    # ==================== 系统繁忙自适应 ====================
    
    def update_system_load(self, cpu_usage: float, mem_usage: float) -> None:
        """更新系统负载状态"""
        self._cpu_usage = cpu_usage
        self._mem_usage = mem_usage
    
    def _is_system_busy(self) -> bool:
        """检查系统是否繁忙"""
        return (self._cpu_usage >= self.config.system_busy_cpu_threshold or
                self._mem_usage >= self.config.system_busy_mem_threshold)
    
    def handle_system_busy(self) -> int:
        """
        系统繁忙时暂停LOW和IDLE任务
        
        Returns:
            暂停的任务数
        """
        if not self._is_system_busy():
            return 0
        
        paused = 0
        for task in self._registry.values():
            if task.status == TaskStatus.ACTIVE and task.priority.value >= TaskPriority.LOW.value:
                task.status = TaskStatus.PAUSED
                paused += 1
        
        if paused > 0:
            print(f"[{self.module_id}] 系统繁忙: 暂停{paused}个低优先级任务")
        
        return paused
    
    def handle_system_idle(self) -> int:
        """
        系统恢复空闲时恢复被暂停的任务
        
        Returns:
            恢复的任务数
        """
        if self._is_system_busy():
            return 0
        
        resumed = 0
        for task in self._registry.values():
            if task.status == TaskStatus.PAUSED and task.priority.value >= TaskPriority.LOW.value:
                task.status = TaskStatus.ACTIVE
                task.next_run_time = time.time() + task.interval_seconds
                resumed += 1
        
        if resumed > 0:
            print(f"[{self.module_id}] 系统空闲: 恢复{resumed}个低优先级任务")
        
        return resumed
    
    # ==================== 手动触发 ====================
    
    def manual_trigger(self, task_id: str) -> TaskSignal:
        """
        手动触发任务执行
        
        Args:
            task_id: 任务ID
            
        Returns:
            任务触发信号
            
        Raises:
            ValueError: 任务不存在或正在运行
        """
        task = self._registry.get(task_id)
        if task is None:
            raise ValueError(f"任务 {task_id} 不存在")
        if task.status == TaskStatus.RUNNING:
            raise ValueError(f"任务 {task_id} 正在执行中")
        
        signal = TaskSignal(
            task_id=task_id,
            task_type=task.task_type,
            target_module=task.target_module,
            trigger_time=time.time(),
            priority=task.priority
        )
        
        task.status = TaskStatus.RUNNING
        task.last_run_time = time.time()
        self._running_tasks[task_id] = time.time()
        self._total_signals_sent += 1
        
        print(f"[{self.module_id}] 手动触发: {task_id}")
        
        return signal
    
    # ==================== 状态报告 ====================
    
    def generate_status_report(self) -> SchedulerStatus:
        """生成调度器状态报告"""
        active_count = sum(
            1 for t in self._registry.values()
            if t.status == TaskStatus.ACTIVE
        )
        paused_count = sum(
            1 for t in self._registry.values()
            if t.status == TaskStatus.PAUSED
        )
        
        avg_wait = (sum(self._recent_wait_times) / len(self._recent_wait_times)
                    if self._recent_wait_times else 0.0)
        
        return SchedulerStatus(
            queue_length=len(self._registry),
            running_tasks=len(self._running_tasks),
            active_tasks=active_count,
            paused_tasks=paused_count,
            avg_wait_time_seconds=avg_wait,
            total_signals_sent=self._total_signals_sent,
            system_busy=self._is_system_busy()
        )
    
    # ==================== 状态查询 ====================
    
    def get_registry_size(self) -> int:
        """获取注册任务总数"""
        return len(self._registry)
    
    def get_running_count(self) -> int:
        """获取当前运行中任务数"""
        return len(self._running_tasks)
    
    def get_statistics(self) -> Dict[str, Any]:
        """获取统计信息"""
        status = self.generate_status_report()
        return {
            "queue_length": status.queue_length,
            "running_tasks": status.running_tasks,
            "active_tasks": status.active_tasks,
            "paused_tasks": status.paused_tasks,
            "avg_wait_time_seconds": status.avg_wait_time_seconds,
            "total_signals_sent": status.total_signals_sent,
            "system_busy": status.system_busy,
            "max_concurrent": self.config.max_concurrent_tasks,
        }


# ==================== 单元测试 ====================

if __name__ == "__main__":
    print("=" * 60)
    print("模块 48 - Batch_Task_Scheduler 单元测试")
    print("=" * 60)
    
    passed = 0
    failed = 0
    
    # TC48-01: 任务注册
    print("\n[TC48-01] 注册一个周期任务")
    try:
        scheduler = Batch_Task_Scheduler()
        task = TaskRegistration(
            task_id="task_001",
            task_type="遗忘扫描",
            target_module="28",
            priority=TaskPriority.HIGH,
            interval_seconds=600.0
        )
        success, msg = scheduler.register_task(task)
        assert success, f"应成功, 消息={msg}"
        assert scheduler.get_registry_size() == 1, "应有1个注册任务"
        print(f"   消息: {msg}")
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC48-02: 调度触发
    print("\n[TC48-02] 到达执行时间时触发任务")
    try:
        scheduler = Batch_Task_Scheduler()
        task = TaskRegistration(
            task_id="task_002",
            task_type="定时刷新",
            target_module="56",
            priority=TaskPriority.NORMAL,
            interval_seconds=3600.0,
            next_run_time=time.time() - 10  # 已到执行时间
        )
        scheduler.register_task(task)
        
        signals = scheduler.tick()
        assert len(signals) >= 1, f"应触发至少1个任务, 实际={len(signals)}"
        assert signals[0].task_id == "task_002", "触发的任务ID应一致"
        assert scheduler.get_running_count() == 1, "应有1个运行中任务"
        print(f"   触发信号: {signals[0].task_type}")
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC48-03: 任务完成标记
    print("\n[TC48-03] 任务完成后状态恢复ACTIVE")
    try:
        scheduler = Batch_Task_Scheduler()
        task = TaskRegistration(
            task_id="task_003",
            task_type="过期清理",
            target_module="42",
            priority=TaskPriority.HIGH,
            interval_seconds=3600.0,
            next_run_time=time.time() - 10
        )
        scheduler.register_task(task)
        scheduler.tick()
        
        assert scheduler.get_running_count() == 1, "触发后应有1个运行中"
        
        scheduler.mark_completed("task_003", success=True)
        assert scheduler.get_running_count() == 0, "完成后应无运行中"
        assert task.status == TaskStatus.ACTIVE, "应恢复ACTIVE"
        assert task.retry_count == 0, "重试计数应重置"
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC48-04: 任务失败重试
    print("\n[TC48-04] 任务失败增加重试计数")
    try:
        scheduler = Batch_Task_Scheduler()
        task = TaskRegistration(
            task_id="task_004",
            task_type="状态同步",
            target_module="47",
            priority=TaskPriority.NORMAL,
            interval_seconds=600.0,
            max_retries=3,
            next_run_time=time.time() - 10
        )
        scheduler.register_task(task)
        scheduler.tick()
        
        # 标记失败
        scheduler.mark_completed("task_004", success=False)
        assert task.retry_count == 1, f"重试计数应为1, 实际={task.retry_count}"
        assert task.status == TaskStatus.ACTIVE, "应仍为ACTIVE以重试"
        
        # 连续失败3次
        scheduler.mark_completed("task_004", success=False)
        scheduler.mark_completed("task_004", success=False)
        assert task.status == TaskStatus.PAUSED, f"3次失败后应PAUSED, 实际={task.status.value}"
        print(f"   重试计数: {task.retry_count}, 状态: {task.status.value}")
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC48-05: 并发限制
    print("\n[TC48-05] 超过最大并发数时排队")
    try:
        scheduler = Batch_Task_Scheduler()
        scheduler.config.max_concurrent_tasks = 2
        
        for i in range(5):
            task = TaskRegistration(
                task_id=f"task_c_{i}",
                task_type=f"测试任务{i}",
                target_module="28",
                priority=TaskPriority.NORMAL,
                interval_seconds=600.0,
                next_run_time=time.time() - 10
            )
            scheduler.register_task(task)
        
        signals = scheduler.tick()
        # 最大并发2，所以本轮应只触发2个
        assert len(signals) == 2, f"并发限制应为2, 实际触发={len(signals)}"
        assert scheduler.get_running_count() == 2, "运行中应为2"
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC48-06: 系统繁忙暂停低优先级
    print("\n[TC48-06] 系统繁忙时暂停LOW/IDLE任务")
    try:
        scheduler = Batch_Task_Scheduler()
        scheduler.update_system_load(0.85, 0.60)  # CPU繁忙
        
        # 注册一个LOW优先级任务
        task = TaskRegistration(
            task_id="task_low",
            task_type="低优先任务",
            target_module="28",
            priority=TaskPriority.LOW,
            interval_seconds=600.0
        )
        scheduler.register_task(task)
        
        paused = scheduler.handle_system_busy()
        assert paused >= 1, f"应暂停LOW任务, 实际={paused}"
        assert task.status == TaskStatus.PAUSED, f"应为PAUSED, 实际={task.status.value}"
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC48-07: 系统空闲恢复低优先级
    print("\n[TC48-07] 系统空闲时恢复被暂停的任务")
    try:
        scheduler = Batch_Task_Scheduler()
        scheduler.update_system_load(0.50, 0.50)  # 正常
        
        # 手动暂停一个任务
        task = TaskRegistration(
            task_id="task_resume",
            task_type="可恢复任务",
            target_module="28",
            priority=TaskPriority.LOW,
            interval_seconds=600.0,
            status=TaskStatus.PAUSED
        )
        scheduler.register_task(task)
        
        resumed = scheduler.handle_system_idle()
        assert resumed >= 1, f"应恢复任务, 实际={resumed}"
        assert task.status == TaskStatus.ACTIVE, f"应为ACTIVE, 实际={task.status.value}"
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC48-08: 超时检测
    print("\n[TC48-08] 任务执行超时自动暂停")
    try:
        scheduler = Batch_Task_Scheduler()
        task = TaskRegistration(
            task_id="task_timeout",
            task_type="超时任务",
            target_module="28",
            priority=TaskPriority.NORMAL,
            interval_seconds=600.0,
            max_duration_seconds=0.1  # 极短超时
        )
        scheduler.register_task(task)
        
        # 模拟运行中
        scheduler._running_tasks["task_timeout"] = time.time() - 10  # 已运行10秒
        
        timeout_ids = scheduler.check_timeouts()
        assert len(timeout_ids) == 1, f"应检测到1个超时, 实际={len(timeout_ids)}"
        assert "task_timeout" in timeout_ids, "超时任务ID应匹配"
        assert task.status == TaskStatus.PAUSED, "超时应自动暂停"
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC48-09: 手动触发
    print("\n[TC48-09] 手动触发任务")
    try:
        scheduler = Batch_Task_Scheduler()
        task = TaskRegistration(
            task_id="task_manual",
            task_type="手动任务",
            target_module="28",
            priority=TaskPriority.NORMAL,
            interval_seconds=600.0
        )
        scheduler.register_task(task)
        
        signal = scheduler.manual_trigger("task_manual")
        assert signal is not None, "应返回信号"
        assert signal.task_id == "task_manual", "信号任务ID应一致"
        assert scheduler.get_running_count() == 1, "应有1个运行中"
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC48-10: 手动触发正在运行的任务 → 拒绝
    print("\n[TC48-10] 手动触发正在运行的任务 → 应拒绝")
    try:
        scheduler = Batch_Task_Scheduler()
        task = TaskRegistration(
            task_id="task_running",
            task_type="运行中任务",
            target_module="28",
            priority=TaskPriority.NORMAL,
            interval_seconds=600.0
        )
        scheduler.register_task(task)
        scheduler.manual_trigger("task_running")
        
        # 再次手动触发应抛异常
        raised = False
        try:
            scheduler.manual_trigger("task_running")
        except ValueError:
            raised = True
        
        assert raised, "应抛出ValueError"
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC48-11: 状态报告
    print("\n[TC48-11] 生成调度器状态报告")
    try:
        scheduler = Batch_Task_Scheduler()
        report = scheduler.generate_status_report()
        assert report.queue_length >= 0, "队列长度应存在"
        assert report.total_signals_sent >= 0, "总信号数应存在"
        print(f"   队列: {report.queue_length}, 运行: {report.running_tasks}")
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    # TC48-12: CRITICAL任务不受系统繁忙限制
    print("\n[TC48-12] CRITICAL任务在系统繁忙时仍触发")
    try:
        scheduler = Batch_Task_Scheduler()
        scheduler.update_system_load(0.90, 0.90)  # 极繁忙
        
        task = TaskRegistration(
            task_id="task_critical",
            task_type="关键安全任务",
            target_module="01",
            priority=TaskPriority.CRITICAL,
            interval_seconds=600.0,
            next_run_time=time.time() - 10
        )
        scheduler.register_task(task)
        
        signals = scheduler.tick()
        assert len(signals) >= 1, f"CRITICAL应仍触发, 实际={len(signals)}"
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    print(f"\n测试结果: {passed} PASS, {failed} FAIL")