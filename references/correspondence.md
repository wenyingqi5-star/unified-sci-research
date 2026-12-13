# 查新和修订的可复核记录

这两项核查针对已有文献和审稿材料。只需解释方法时，直接解答。正在准备真实稿件时，从影响结论的主张和修改开始。内部评审注明模拟，保留不同意、未完成和证据不足的事项。

## 共同输入

从技能根目录执行。示例是小型演练，用户可将整套 examples 复制到自己的项目再替换内容。

~~~sh
python -B -X utf8 scripts/compare_claims.py examples/comparison.json
python -B -X utf8 scripts/revision_check.py examples/revision.json
~~~

两份清单均用 `version` 为 1。`ledger` 及文档条目写成包含相对路径 `path` 与小写 `sha256` 的对象。用 [账本格式](tools.md) 列入原始文献、数字来源与核查稿。它们共用一个根目录，默认是当前清单所在目录，根目录不同则用 `--root` 指定。检测到版本差异先核对原因，审核后为新版本另存清单。两项核查都先重跑账本。脚本只读取登记的项目内文件。

PowerShell 可用 `(Get-FileHash -LiteralPath 当前稿.md -Algorithm SHA256).Hash.ToLowerInvariant()` 取文件摘要。Python 可用 `hashlib.sha256(Path("当前稿.md").read_bytes()).hexdigest()`。表格换行或文本编码改变也会影响摘要。

## 同一来源能推出什么

从[比较清单](../examples/comparison.json)开始。每个问题有唯一 id、claim、至少两个 axes、能推翻它的 test 及 comparisons。先界定输入、允许的变动、目标、输出和适用条件。各轴需能单独判断。若复杂度是主张，另设复杂度与计算模型轴。原文没有给出时标 unknown。

每条比较对应账本的一个 source，并含原文 locator、区分实验 check 和与 axes 完全一致的 cells。每个单元格都注明 relation 与 basis，可以另给该条件的 locator。方向始终从原工作看待当前问题。

| relation | 意义 | 处理 |
|---|---|---|
| same | 原文中的对应条件相同 | 列符号对应和等价前提。 |
| broader | 原文能处理更一般的情形 | 写出本题到该输入的变换和输出还原，计入代价。 |
| narrower | 已有工作需要更强的前提 | 找到一个超出前提但本题允许的例子。 |
| different | 两者的条件或输出不同 | 检验差异能否通过预处理或后处理消除。 |
| unknown | 证据不足 | 记录待看章节、代码或版本。摘要和题录只能使用此项。 |

全部条件在同一来源一致时，`check_equivalence` 要求优先核验已有解。`test_reduction` 需要做特例还原。`distinction_recorded` 只表示已记录差异。`unresolved` 表示至少一格仍未知。结果逐篇输出，不跨文献拼接等价判断。若几篇文献组合即可推出同样结论，仍应按直接推论处理，写清组合步骤与每个出处。输出中没有候选等价也不足以认定创新。

## 审稿意见与改动

用[前稿](../examples/previous.md)、[后稿](../examples/current.md)、[内部评审](../examples/review.md)、[答复](../examples/response.md)及[修订清单](../examples/revision.json)演练。意见和回复各占一行，分别写成 `[C1] 问题` 与 `[C1] (resolved) 答复`。空行和 Markdown 标题可用，不在单行内混入第二个方括号编号。真实来信可另行保存，核查稿保留原意见的完整含义和稳定编号。

- `items` 每项登记 id、state、evidence、remaining。原稿和新稿中的定位句 old、new 在对应文件内都必须唯一，不跨行。仅新增段落时，可用相邻原段落和扩展后的整句定位。记录实际改动的最小有意义片段。改版前后表述完全相同的事项不能当成已修改。
- `resolved` 需要前后定位句、已核实的证据编号、空 remaining，且旧定位句不能留在后稿。`partial` 同样要有实际改动、证据以及逐字出现在回复中的剩余事项。`open` 和 `disagree` 记录待做事项或不同意的理由，原样写入回复和 remaining。修改过的部分仍需 old 与 new 成对出现。待核主张不能用来结清意见。
- 每个数字证据还需在 numbers 中用同一编号登记新稿中唯一的数字句，逐句复核分子分母、比例、单位和指定指标。若内部台账是中文、投稿稿为英文，允许定位文本不同。一次只登记一个数字结论。还应手工核对新句中的数据版本、因果关系、比较方向、组别、否定词和上下文。
- 结果列出评论行、回复行、两版文稿定位和未决清单。`PASS` 表示已登记的对应关系可核对。仍需读取 pending、disagreements 和 warnings。它不能证明答复已说服评审、遗漏的实验已执行或投稿要求均已满足。

## 正式写作前的自审练习

先固定一份含摘要、引言、方法、结果、讨论、局限和数据说明的完整内部稿。给五条最强意见编号，其中至少一条针对最接近的论文，一条针对改变结论的阴性结果，一条针对数据独立性。先保存前稿和意见，再运行必要的实验并另存后稿。回复解释做了什么、依据是什么、改在哪里、还缺什么。后稿与核查记录一起复跑。不要为了获得全部 resolved 而删去未决项。
