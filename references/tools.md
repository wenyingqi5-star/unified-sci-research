# 离线核查工具

从技能根目录执行，使用 Python 3.10 及以上标准库。示例不依赖私人项目。PowerShell 中文终端可使用 `python -B -X utf8`。先看[演示数据](../examples/five.csv)和[固定分数说明](boundaries.md)。

## 划分与冻结

~~~sh
python -B scripts/split_guard.py examples/split.csv --plan examples/plan.json --history examples/seen.csv
~~~

[当前清单](../examples/split.csv)用 UTF-8 CSV，至少含 id、role、source、entity、sha256。[历史清单](../examples/seen.csv)省去 role，全部按已见开发记录处理。示例中的哈希是专用于测试分区逻辑的人工值。正式数据用可信清单给出的原始序列 SHA-256。若未提供，先记为未核实，不为补全元数据提前查看评估内容。

- id 是唯一的稳定样本 ID，保留前导零，比较时忽略首尾空白和大小写。role 可取 dev、eval、exclude。旧开发样例即使在当前表中排除，也要进历史表，防止另一个 ID 的同一原始内容被使用。
- entity 必须是已核实的全局实体标识，同一设备不同通道应归在一起。可选 labels_sha 为标签掩码哈希，跨组相同只提示复核。相同内容、同一实体复用和标签重复具有不同含义。
- [方案 JSON](../examples/plan.json)示例给出所有必填字段。isolation 取 entity 时不同分区的实体分离。forward 要给当前和历史活动对象提供统一整数单位的 start、stop，采用半开区间并纳入特征回看。同一实体的最早评估起点至少为最后开发终点加 embargo。forward 用于已知实体的向前预测，缺少该实体的历史窗口时标记为 INCOMPLETE。评估窗口彼此重叠时提醒检查依赖。无已见样本时提供只有表头的历史表并填写 empty_history_reason。
- 返回码 0 表示已执行的检查通过，1 表示冲突，2 表示条件不足或参数错误。读取 status、errors、pending 和 warnings。只有开发集时返回 INCOMPLETE。相同标签提醒、实体别名、缺失的历史、时间单位、真实内容与声明哈希是否一致仍需人工核查。
- 人工定稿和复核后，才使用 `--write-lock 新路径.json` 创建指纹文件。相同路径拒绝覆盖。`--check-lock 指纹.json` 核对方案、清单、历史和脚本的字节指纹。指纹用于本地变更检测，不证明登记时间。真实项目绝不能用示例清单代替。

## 文献、结果和稿件

~~~sh
python -B scripts/evidence.py examples/evidence.json
~~~

复制[示例账本](../examples/evidence.json)并替换演示数据。stage 取 synthetic、exploratory、confirmatory 之一。files 按逻辑名保存路径和 SHA-256。可用 PowerShell 的 `Get-FileHash -Algorithm SHA256 -LiteralPath 文件名` 取得指纹，写入小写十六进制。文件默认在账本目录下，可用 `--root 项目目录` 指定只读根目录。路径须相对于根目录，禁止越界。检查失败先追查差异原因，再决定是否更新账本。

- sources 每项给出 id、title、version、url、level、locator，doi 有则填写。level 可取 full、excerpt、abstract、metadata。完整论文查阅过相关部分用 excerpt，记录公式或页码。仅有题录或摘要时对应主张保持 open。DOI 重复触发错误，同题名提示合并版本。
- claims 每项填写 id、class、statement、sources、overlap、delta、falsifier。分类见[查新](novelty.md)。工具核验格式和证据等级，引用原意、适用假设与是否等价由作者逐项判断。
- checks 每项给出 id、file、where、op、reported。where 是按 CSV 原始字符串完全匹配的列值字典。reported 必须是带明确精度的十进制字符串，可带 %。按最后一位四舍五入，等距向远离零方向取舍。用有理数运算。
- cell 读取唯一行的 field 列。ratio 读取同一行 numerator 和 denominator 两列。count、sum、mean、share 用 keys 指定分析单位的联合唯一键，后 3 种另给 field，share 对 0/1 列统计占比。ratio、share 同时填写未约分的 fraction 及带 % 的 reported。分别核对分母、比例、聚合方式与计量单位。
- document 指向 [Markdown 样稿](../examples/excerpt.md) 对应的文件名键。每一项使用一个独立行，以 [编号] 开始，行内只登记一项主张或一组数值。引文分开写作 [R1] [R2]，避免混合不同指标、多个比例或多对分子分母。主张行逐字包含 statement 和 [引用编号]。数值行包含 reported、适用的 fraction 和 where.metric，可加 anchor 限定上下文。标记可放在内部核查稿而不放最终投稿稿件。缺稿件时只查清单与表格。未标记段落、语义方向和舍入前计算依据需要人工审读。
- 每条记录的 ID 全局唯一。返回码 0 表示已声明的机械检查通过，可含未决项。返回码 1 表示数据或声明冲突，2 表示命令行参数错误。更正后重跑，保留修改前后的错误原因与证据。

## 独立评估的附加条件

stage 选 confirmatory 时，账本还须声明 confirmation。将方案、划分、历史、锁和结果各自列在 files 中。以下字符串表示文件逻辑名，details 对应实际参与核验的逐样本结果表。

~~~json
{
  "confirmation": {
    "plan": "protocol", "manifest": "split", "history": "seen",
    "lock": "snapshot", "units": {"details": "id"}
  }
}
~~~

程序重核指纹、重新运行分区检查，并要求 units 所列每张表的样本 ID 集合与评估清单完全相同。多行可对应同一对象。另按预先定义的主键检查重复和每种方法的覆盖。只登记总表不足以通过。若真实评估有缺失个案，保留独立的全体状态表和排除原因，将状态表纳入上述核验。结果来自何时、历史清单是否完整、标签和模型是否真正独立仍要查实验日志。

## 文献比对与回复跟踪

[格式、示例与核查范围](correspondence.md)解释如何逐篇检查研究条件、核实新旧文稿和回复，以及核对中英文稿中的数值。

## 自测

运行 `python -B -m unittest discover -s tests -v`。查看[验收任务](../tests/acceptance.md)以区分程序测试与研究质量评阅。新案例先保留一套独立计算，再追加回归测试。
