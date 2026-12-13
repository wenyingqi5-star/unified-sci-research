# unified-sci-research

**一个面向计算机、机器学习和时间序列研究的 Codex 技能。** 从查新、推导和独立评估准备，到稿件核对与审稿回复。入口为 [SKILL.md](SKILL.md)，含 19 个按需查阅的参考模块和 6 个离线 Python 命令。当前版本为 2.1。

## 从五个点开始

固定两个检测器的输出，仅将一次异常的终点左移。两个指标为什么都会先换领先者再恢复？

~~~sh
python -B scripts/boundary_audit.py examples/five.csv --radius 2 --trace
~~~

| 原异常段 [1,4) | A 的 AUROC | B 的 AUROC | A 的 AP | B 的 AP | 领先者 |
|---|---:|---:|---:|---:|---|
| 原标注 | 5/6 | 1/3 | 11/12 | 7/10 | A |
| 终点左移 1 点 | 1/2 | 2/3 | 1/2 | 3/4 | B |
| 终点左移 2 点 | 3/4 | 1/4 | 1/2 | 1/4 | A |

这组人工数据解释了只检查最远位置为何会漏检。程序也枚举其他合法方向。详见[分数与边界定义](references/boundaries.md)。

## 如何使用

下载或克隆后，将含 `SKILL.md` 的目录命名为 `unified-sci-research`，放入当前客户端的技能发现目录。若已有同名技能，先备份。参考 [Codex Skills](https://developers.openai.com/codex/skills/)。在会话中用 `$unified-sci-research` 指定任务。

- 用 `$unified-sci-research` 将我的方法与相近论文逐式比较，列出能推翻主张的反例。
- 用 `$unified-sci-research` 只检查划分清单和已见历史，指出哪些样本还不能进入正式评估。
- 用 `$unified-sci-research` 复算主表分母和百分比，再检查摘要、图注和结论是否一致。

## 2.1 的两项新检查

[文献对照与修订演练](references/correspondence.md)把研究条件逐篇核对，提示哪些结论需要尝试特例还原。修订检查从前后稿、评审意见、回复和账本中定位改动，保留未完成的研究问题。

## 本地验证

工具使用 Python 3.10+ 标准库。从仓库根目录执行，无需模型、联网、API 密钥或私有数据。

~~~sh
python -B scripts/boundary_probe.py examples/series.csv --warmup 48 --radius 3
python -B scripts/split_guard.py examples/split.csv --plan examples/plan.json --history examples/seen.csv
python -B scripts/evidence.py examples/evidence.json
python -B scripts/compare_claims.py examples/comparison.json
python -B scripts/revision_check.py examples/revision.json
python -B -m unittest discover -s tests -v
~~~

示例清单、数字和哈希专为功能演示构造。用真实数据时替换为已核实的元数据。程序校验登记的输入与规则，科学判断仍需阅读原文和检验假设。详见[工具指南](references/tools.md)、[实验设计](references/experiments.md)与[自测范围](tests/acceptance.md)。

## 来源与使用条件

本仓库保留七个上游项目的选定文档、许可证和版本指纹。各部分按各自许可使用，05 号材料采用 [CC BY-NC 4.0](https://creativecommons.org/licenses/by-nc/4.0/)，作者 Cheng-I Wu。请参阅[来源与署名](THIRD_PARTY_NOTICES.md)及[全部模块](references/catalog.md)。本仓库未给自编部分另行授予统一开源许可。
