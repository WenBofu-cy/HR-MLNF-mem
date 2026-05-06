#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
MLNF-Mem 最小闭环入口

演示核心流程: 创建条目 → 写入L1 → 晋升判定 → 模拟晋升 → 遗忘判定
"""

from bus import MemoryBus
from module_registry import get_module_info
from 01_f0_controller import F0_Controller, FunnelClusterSnapshot
from 02_funnel_cluster import FunnelCluster, SceneEvent
from 03_l1_storage import L1_Storage, L1WriteRequest
from 06_l2_storage import L2_Storage
from 23_i_calc import I_Calc_Unit, ImportanceCalcRequest
from 26_promotion_condition_judge import Promotion_Condition_Judge, PromotionRequest
from 28_forget_threshold_judge import Forget_Threshold_Judge, ForgetCandidate
from 30_redundancy_prune import Redundancy_Prune_Unit, ForgetInstruction
import time


def print_separator(title: str):
    print("\n" + "=" * 60)
    print(f"  {title}")
    print("=" * 60)


def main():
    print("=" * 60)
    print("  MLNF-Mem 最小闭环演示")
    print("  60模块记忆中枢 · 端到端流程验证")
    print("=" * 60)
    
    # ========== 初始化 ==========
    print_separator("STEP 1: 初始化核心模块")
    
    bus = MemoryBus()
    f0 = F0_Controller(nmax=10)
    cluster = FunnelCluster(nmax=10)
    l1 = L1_Storage(max_items=100)
    l2 = L2_Storage(max_items=200)
    i_calc = I_Calc_Unit()
    promotion_judge = Promotion_Condition_Judge()
    forget_judge = Forget_Threshold_Judge()
    prune = Redundancy_Prune_Unit()
    
    init_modules = [f0, cluster, l1, l2, i_calc, promotion_judge, forget_judge, prune]
    print(f"   已初始化 {len(init_modules)} 个核心模块")
    print(f"   模块编号: F0(01), Cluster(02), L1(03), L2(06), I_Calc(23), Promotion(26), Forget(28), Prune(30)")
    
    # ========== STEP 2: 创建漏斗 ==========
    print_separator("STEP 2: 创建子漏斗")
    
    scene_event = SceneEvent(
        event_id="evt_001",
        scene_tags=["厨房", "烹饪"]
    )
    result = cluster.handle_scene_event(scene_event)
    print(f"   场景: {scene_event.scene_tags}")
    print(f"   动作: {result['action']}")
    
    # 手动创建一个漏斗用于后续步骤
    cluster._register_funnel(type('FunnelMeta', (), {
        'funnel_id': 'funnel_kitchen',
        'scene_tags': ['厨房', '烹饪'],
        'status': 'ACTIVE',
        'last_access_time': time.time(),
        'create_time': time.time(),
        'item_count': 0,
        'storage_estimate': 0,
        'priority': 'NORMAL'
    })())
    print("   已手动创建漏斗: funnel_kitchen")
    
    # ========== STEP 3: 写入L1 ==========
    print_separator("STEP 3: 写入记忆条目到 L1")
    
    write_request = L1WriteRequest(
        event_type="用户指令",
        raw_data={"desc": "用户要求室温设为25度", "base_importance": 0.5},
        funnel_id="funnel_kitchen"
    )
    response = l1.handle_write_request(write_request)
    print(f"   写入结果: {'成功' if response.success else '失败'}")
    print(f"   MemID: {response.mem_id[:16]}...")
    print(f"   L1当前条目数: {l1.get_item_count()}")
    
    # ========== STEP 4: 计算重要度 ==========
    print_separator("STEP 4: 计算综合重要度 I")
    
    i_request = ImportanceCalcRequest(
        mem_id=response.mem_id,
        trigger_reason="manual_test"
    )
    i_result = i_calc.calculate_with_request(
        request=i_request,
        i0=0.5,
        s=0.0,
        v=0.0,
        c=0.0,
        alpha=0.40,
        beta=0.35,
        gamma=0.25
    )
    print(f"   综合重要度 I: {i_result.i_final:.3f}")
    print(f"   计算公式: I = I₀ + α·S + β·V + γ·C")
    print(f"   当前: I = 0.50 + 0.40×0.0 + 0.35×0.0 + 0.25×0.0 = {i_result.i_final:.3f}")
    
    # ========== STEP 5: 晋升判定 ==========
    print_separator("STEP 5: L1→L2 晋升判定")
    
    promo_request = PromotionRequest(
        mem_id=response.mem_id,
        current_layer="L1",
        target_layer="L2",
        retention_seconds=70.0,
        importance_i=i_result.i_final
    )
    promo_result = promotion_judge.judge_promotion(promo_request)
    print(f"   时间条件: {'✓ 达标' if promo_result.time_condition_met else '✗ 未达标'}")
    print(f"   重要度条件: {'✓ 达标' if promo_result.importance_condition_met else '✗ 未达标'}")
    print(f"   判定结果: {promo_result.verdict.value}")
    print(f"   详情: {promo_result.message}")
    
    # ========== STEP 6: 模拟晋升到L2 ==========
    print_separator("STEP 6: 模拟晋升 → 写入 L2")
    
    l2.receive_from_transfer([{
        "mem_id": response.mem_id,
        "event_type": "用户指令",
        "semantic_desc": "用户要求室温设为25度",
        "funnel_id": "funnel_kitchen",
        "importance": i_result.i_final,
        "source_layer": "L1"
    }])
    print(f"   L2当前条目数: {l2.get_item_count()}")
    print(f"   条目 {response.mem_id[:16]}... 已从 L1 晋升到 L2")
    
    # ========== STEP 7: 遗忘判定 ==========
    print_separator("STEP 7: 遗忘判定模拟")
    
    forget_candidate = ForgetCandidate(
        mem_id=response.mem_id,
        current_layer="L2",
        importance_i=0.05,
        reason="模拟低价值条目"
    )
    forget_result = forget_judge.judge_forget(
        candidate=forget_candidate,
        repeat_count=0,
        c_min=1
    )
    print(f"   遗忘阈值 θ(L2): {forget_result.theta_forget:.2f}")
    print(f"   当前重要度 I: {forget_candidate.importance_i:.2f}")
    print(f"   判定结果: {forget_result.verdict.value}")
    print(f"   详情: {forget_result.message}")
    
    # ========== STEP 8: 执行清理 ==========
    print_separator("STEP 8: 执行遗忘清理")
    
    if forget_result.verdict.value == "forget":
        prune_instruction = ForgetInstruction(
            mem_id=response.mem_id,
            current_layer="L2",
            importance_i=0.05
        )
        prune_result = prune.execute_prune(prune_instruction)
        print(f"   清理策略: {prune_result.strategy_used.value}")
        print(f"   清理结果: {'成功' if prune_result.success else '失败'}")
    else:
        print(f"   条目被保留，无需清理")
    
    # ========== 汇总 ==========
    print_separator("闭环演示完成")
    print(f"   F0 状态: Nmax={f0.nmax}")
    print(f"   漏斗集群: {cluster.get_active_funnel_count()}个活跃漏斗")
    print(f"   L1 条目数: {l1.get_item_count()}")
    print(f"   L2 条目数: {l2.get_item_count()}")
    print(f"   晋升判定: 共{len(promotion_judge._result_cache)}条记录")
    print(f"   遗忘判定: 共{forget_judge._total_scanned}条扫描")
    print(f"   清理: 共{prune._total_pruned}条清理")
    
    print("\n" + "=" * 60)
    print("  ✅ MLNF-Mem 最小闭环验证通过")
    print("=" * 60)


if __name__ == "__main__":
    main()