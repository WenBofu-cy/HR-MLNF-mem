#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
模块注册表 - 60模块统一索引
"""

from typing import Dict, Optional

MODULE_REGISTRY: Dict[str, tuple] = {
    "01": ("总控漏斗 F₀", "01_f0_controller", "F0_Controller"),
    "02": ("动态子漏斗集群 F", "02_funnel_cluster", "FunnelCluster"),
    "03": ("L1临时存储", "03_l1_storage", "L1_Storage"),
    "04": ("L1时序衰减", "04_l1_time_decay", "L1_TimeDecayUnit"),
    "05": ("L1初筛过滤", "05_l1_filter_pre", "L1_FilterPreUnit"),
    "06": ("L2近期存储", "06_l2_storage", "L2_Storage"),
    "07": ("L2时间判定", "07_l2_time_threshold_judge", "L2_TimeThresholdJudge"),
    "08": ("L2热度匹配", "08_l2_heat_match", "L2_HeatMatchUnit"),
    "09": ("L3中期存储", "09_l3_storage", "L3_Storage"),
    "10": ("L3意义标签绑定", "10_l3_meaning_bind", "L3_MeaningBindUnit"),
    "11": ("L3相似归并", "11_l3_similar_merge", "L3_SimilarMergeUnit"),
    "12": ("L4长期存储", "12_l4_storage", "L4_Storage"),
    "13": ("L4复用强化", "13_l4_reinforce", "L4_ReinforceUnit"),
    "14": ("L4抽象提炼", "14_l4_abstract_extract", "L4_AbstractExtractUnit"),
    "15": ("L5核心存储", "15_l5_storage", "L5_Storage"),
    "16": ("L5安全锁定", "16_l5_safety_lock", "L5_SafetyLockUnit"),
    "17": ("L5只读管控", "17_l5_noedit_readonly", "L5_NoEditReadOnlyUnit"),
    "18": ("显著性直达L5", "18_driver_s_direct_l5", "Driver_S_DirectL5"),
    "19": ("意义标签驱动", "19_driver_v_meaning", "Driver_V_Meaning"),
    "20": ("复用计数驱动", "20_driver_c_repeat_count", "Driver_C_RepeatCount"),
    "21": ("基础重要度赋值", "21_i0_base_score", "I0_BaseScoreUnit"),
    "22": ("三权重系数配置", "22_coeff_config", "Coeff_Config_Unit"),
    "23": ("综合重要度计算", "23_i_calc", "I_Calc_Unit"),
    "24": ("经验条目结构化", "24_mem_item", "Mem_Item_Unit"),
    "25": ("知识条目结构化", "25_know_item", "Know_Item_Unit"),
    "26": ("晋升双条件判定", "26_promotion_condition_judge", "Promotion_Condition_Judge"),
    "27": ("层级单向搬运", "27_layer_transfer", "Layer_Transfer_Unit"),
    "28": ("遗忘阈值判定", "28_forget_threshold_judge", "Forget_Threshold_Judge"),
    "29": ("最低复用校验", "29_min_count_check", "Min_Count_Check"),
    "30": ("冗余清理归档", "30_redundancy_prune", "Redundancy_Prune_Unit"),
    "31": ("子漏斗创建", "31_funnel_create", "Funnel_Create_Unit"),
    "32": ("漏斗数量上限", "32_funnel_nmax_limit", "Funnel_Nmax_Limit"),
    "33": ("闲置回收", "33_funnel_idle_recycle", "Funnel_IdleRecycleUnit"),
    "34": ("漏斗合并", "34_funnel_merge", "Funnel_Merge_Unit"),
    "35": ("收敛触发检测", "35_convergence_trigger_detect", "Convergence_Trigger_Detect"),
    "36": ("全漏斗规则统一", "36_global_rule_unify", "Global_Rule_Unify"),
    "37": ("行为偏好沉淀", "37_behavior_tendency_precipitate", "Behavior_Tendency_Precipitate"),
    "38": ("一致性度量", "38_consistency_calc", "Consistency_Calc_Unit"),
    "39": ("漏斗事件总线", "39_funnel_event_bus", "Funnel_Event_Bus"),
    "40": ("全局容量配额", "40_global_mem_quota", "Global_Mem_Quota"),
    "41": ("五层分层配额", "41_layer_size_limit", "Layer_Size_Limit"),
    "42": ("压缩冷归档", "42_storage_compress_cold_archive", "Storage_CompressColdArchive"),
    "43": ("冷热负载均衡", "43_resource_balance", "Resource_Balance_Unit"),
    "44": ("条件检索查询", "44_mem_retrieve", "Mem_Retrieve_Unit"),
    "45": ("热点缓存加速", "45_hot_cache", "Hot_Cache_Unit"),
    "46": ("跨漏斗关联索引", "46_mem_relation_index", "Mem_Relation_Index"),
    "47": ("全生命周期状态机", "47_mem_state_machine", "Mem_StateMachine_Unit"),
    "48": ("后台批处理调度", "48_batch_task_scheduler", "Batch_Task_Scheduler"),
    "49": ("全局ID索引", "49_mem_id_manage", "Mem_ID_Manage"),
    "50": ("人工编辑管控", "50_mem_edit_control", "Mem_Edit_Control"),
    "51": ("预置安全隔离", "51_pre_set_safety_isolate", "Pre_Set_Safety_Isolate"),
    "52": ("导入导出", "52_mem_import_export", "Mem_Import_Export"),
    "53": ("冲突检测仲裁", "53_inner_conflict_arbitration", "Inner_Conflict_Arbitration"),
    "54": ("外部信号适配", "54_external_signal_adapter", "External_Signal_Adapter"),
    "55": ("变更日志追溯", "55_mem_change_log", "Mem_Change_Log_Unit"),
    "56": ("重要度定时刷新", "56_timing_i_refresh_manager", "Timing_I_Refresh_Manager"),
    "57": ("层级流转安全闸", "57_layer_security_gate", "Layer_Security_Gate"),
    "58": ("疑问议题缓存库", "58_issue_cache_library", "Issue_Cache_Library"),
    "59": ("独立世界模型库", "59_world_model_library", "World_Model_Library"),
    "60": ("社会心智规则库", "60_social_mind_rules", "Social_Mind_Rules_Library"),
}


def get_module_info(module_id: str) -> Optional[tuple]:
    return MODULE_REGISTRY.get(module_id)


def list_all_modules() -> list:
    return sorted(MODULE_REGISTRY.keys())


def get_module_count() -> int:
    return len(MODULE_REGISTRY)


if __name__ == "__main__":
    print("=" * 60)
    print("模块注册表 单元测试")
    print("=" * 60)
    
    passed, failed = 0, 0
    
    print("\n[TC-REG-01] 注册表应包含60个模块")
    try:
        assert get_module_count() == 60
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    print("\n[TC-REG-02] 查询01号模块信息")
    try:
        info = get_module_info("01")
        name, _, _ = info
        assert name == "总控漏斗 F₀"
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    print("\n[TC-REG-03] 编号01-60连续")
    try:
        assert list_all_modules() == [f"{i:02d}" for i in range(1, 61)]
        print("   ✅ PASS")
        passed += 1
    except Exception as e:
        print(f"   ❌ FAIL: {e}")
        failed += 1
    
    print(f"\n测试结果: {passed} PASS, {failed} FAIL")