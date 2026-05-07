# HR-mlnf-mem · MLNF-Mem 记忆中枢

**多级嵌套漏斗记忆与经验中枢系统**，面向人形机器人的类脑认知与记忆经验中枢。

60 模块 | 五层记忆晋升 | 宏观自收敛 | 终身记忆 1-10GB


## 1. 这是什么？

MLNF-Mem 是 EM-Core 通用智能架构的记忆中枢，负责长期记忆沉淀、经验演化、行为一致性与安全约束。采用总控漏斗 + 动态子漏斗双层架构，模拟人类大脑海马体到大脑皮层的记忆巩固通路，实现信息的筛选、沉淀、固化与自然遗忘。

与大模型松耦合：大模型负责感知与推理，MLNF-Mem 负责长期记忆与经验沉淀。

阅读完整设计：[MLNF-Mem 架构规范 V2.3](MLNF-Mem-V2.3-Spec.md)


## 2. 核心特性

- **五层记忆层级**：L1 临时层 → L2 近期层 → L3 中期层 → L4 长期层 → L5 核心层，单向晋升，不可回退
- **三驱动重要度**：情绪等价信号 + 意义标签 + 重复复用，共同决定记忆生命周期
- **宏观自收敛**：子漏斗数量达上限后自动合并复用，行为风格趋于稳定
- **主动遗忘**：选择性、确定性修剪低价值信息，防止记忆爆炸
- **轻量化约束**：终身记忆容量 1-10GB 可配置


## 3. 仓库目录

```
HR-mlnf-mem/
├── README.md
├── MLNF-Mem-V2.3-Spec.md
├── DISCLAIMER.md
├── spec/
├── src/
│   ├── __init__.py
│   ├── bus.py
│   ├── module_registry.py
│   └── main.py
├── tests/
└── changelog/
```

- [spec/](spec/) — 60 个模块接口规格
- [src/](src/) — 60 个模块代码骨架
- [bus.py](src/bus.py) — MemoryBus 内部总线
- [module_registry.py](src/module_registry.py) — 模块注册表
- [main.py](src/main.py) — 最小闭环入口


## 4. 快速开始

1. 阅读 [架构规范](MLNF-Mem-V2.3-Spec.md) 理解设计原理
2. 查看 [接口规格](spec/) 了解各模块输入输出
3. 运行 `python src/main.py` 体验最小闭环（创建条目→晋升→遗忘）


## 5. 许可证与免责

采用 [CC BY 4.0](https://gitee.com/expanding-research/em-core-hr-spec/blob/master/LICENSE) 协议开源。使用前请阅读 [免责声明](DISCLAIMER.md)。