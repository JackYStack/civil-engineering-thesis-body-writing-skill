# 夹心墙板科研计算与写作

[计算入口](../../scripts/pcsp.py)随技能安装。用 Python 3.11 从技能目录执行，或给脚本绝对路径。项目和数据路径均相对于调用时的工作目录。数值程序只用标准库，绘图校样另外依赖 Matplotlib 和微软雅黑。选择本题需要的命令即可。原始曲线、论文、预测答案、试验记录和会话均留在各自项目。

需要多轮补证、撤回、恢复或换人时，从 [Research Agent](../architecture/research-agent.md) 进入。夹心墙板是其中的应用场景。当前任务遵守项目下的知识和工具使用范围。追查两点首次反超可在已确认首达先后时加 `--换序`。

## 先判断哪项证据值得写

取数前确定对象、对照、窗口和待判分歧。方法检查中的“应当验证”“需补测”“不能据此推广”不随读数进入正文。先判断反例能否推翻原句。若能，写出相反工况与造成差异的条件。若两种解释仍难区分，只有在本段需要区分它们时才交代具体缺量及其影响。参见[正文、反例与证据边界](../style/academic-prose-cleanup.md)。

完整回执中，`--原预测` 的 A、B 或同帧只针对首达记录。`记录预测复核` 比较记录次序，取代旧版 `预测复核`。同帧时另看 `帧内实际先后`，模型达限不能决定 `试件起裂先后`。正文优先取 `--正文依据`，若涉及反例、判据不足或未能区分的解释，按[净稿与作者定位](../style/academic-prose-cleanup.md)分开交付。

## 新资料可以直接计算

```text
python -B -X utf8 scripts/pcsp.py evidence --资料 观测.json --编号 Q1 --正文依据
python -B -X utf8 scripts/pcsp.py evidence --逐组 观测.json
python -B -X utf8 scripts/pcsp.py curve 单件.csv --对象 梁甲 --使用荷载 30 --等级 试验
python -B -X utf8 scripts/pcsp.py inclined 60 100 2.54 --opening 0.20 --loads 4.30 1.83
python -B -X utf8 scripts/pcsp.py research 实物 --仅判据
```

- **双通道首达。** JSON 数组示例如下。先核实同件、同步、同单位、同阈值和记录完整性。按坐标递增的原始顺序查首次达到或超过阈值的记录。B 减 A 为正时 A 先。用 `--截至` 给出确有记录的截止坐标。首帧已达限、缺测或帧序异常时用 `--逐组` 分列查原因，保留另一列可查的值。同帧保留两个坐标，不在帧内插值分先后。新资料直接按定义计算，未核本课题封存记录时不声称通过迁移验证。
- **荷载与挠度。** UTF-8 CSV，默认列名为 `荷载kN`、`挠度mm`，可用 `--荷载列` 和 `--挠度列` 指定同单位的其他名称。先核实单件、正向、加载段与采样连续性。保留卸载和回升，按原始行序在首次跨过指定荷载的相邻两行间插值。首帧已超过或窗口内尚未达到时，仅报告可查的量。等级由输入者声明。窗口最高读数和极限承载力要分别取证。
- **理论对照。** 镜像斜杆依次给杆轴与板面夹角、净距和滑移，长度均为 mm。假定等轴向刚度、两端铰接、无锚固滑移、附加抗力相同，检查缩短侧仍受压。`--opening` 为两向共同张开假设，`--loads` 给同滑移下两方向的荷载。用 `--cap` 代替 `--opening` 可检验限位干预的区分能力。结果是模型条件下的界限。
- **观测方案与反馈。** `protocol 方案.json` 在同一工况下比较两点误差、几何可见性、安装扰动、资源冲突和授权，`ledger 事件.json --截至 时点` 追查晚到证据与局部撤回。结构分别见 [protocol.py](../../scripts/pcsp_research/protocol.py)、[ledger.py](../../scripts/pcsp_research/ledger.py) 的 example。无参数的 protocol 是演练。无参数的 ledger 需项目历程。
- **分离事前判据。** `research 实物 --仅判据` 不读取历史判断。若只允许使用新材料，直接读原件。对 53° 杆件两档边距表面检出区间的比较，`research 实物 --观测 文件.json` 需要提供同批同判据的观测。输入字段、相邻未见与检出区间、重复试件筛查见 [physical](../../scripts/pcsp_research/research.py)。表面检出、初始软化、内部起裂分别取证。

```json
[{"id":"Q1","context":"合成练习，同一试件，A 左 B 右","unit":"μm","axis":"时间/s","limit":2,"frames":[[0,0,0],[3,2,1],[4,2,3]]}]
```

## 复做有归档的课题

显式传入 `--project 项目根目录`，置于子命令前。仅对对应项目和工况使用归档。与当前问题不匹配时查本题原件，原档案不可见时列明缺失项。不要求安装独立项目 Skill。

```text
python -B -X utf8 scripts/pcsp.py --project 项目根目录 evidence --边距 120 --约束 30000 --步长 0.015 --截至 0.33 --正文依据
python -B -X utf8 scripts/pcsp.py --project 项目根目录 research 共同区 --边距 120 --步长 0.03 --层数 5 --滑移 1.86
python -B -X utf8 scripts/pcsp.py --project 项目根目录 claims 布置编号 100m
python -B -X utf8 scripts/pcsp.py --project 项目根目录 check B0463-30m --goal 减量 --budget 2 --next
```

| 需要解决的问题 | 子命令与依赖 |
|---|---|
| 保护层、边距、约束改变后能否沿用判断 | `opening` 读入口与保护层开口历程。`research` 的入口、复用、约束、共同区与实物分别检验局部响应。先区分总量、占比及共同区。归档首达用 `evidence`，`--仅终点` 不提供先后 |
| 第五章单项与联合结论 | `claims` 复核归档挠度表。 `check` 逐案核查承载与挠度。原曲线与产品需项目记录和外盘。已完成或末帧回落到已观测最高荷载的 85% 及以下是该批次的历史取值标准，仅适用于该批次 |
| 预算、复查和接手 | `check` 的 `--next` 查一案，`--auto` 在额度内按目标继续。显式 `--session 名称` 才写项目接续回执。`handoff 会话目录 --goal 减量 --expected-budget 2` 只读核对已付次数与目标。签名不一致保留原账，按原版继续 |
| 经验复核 | `transfer` 核对封存方法及首答，`capability` 分查知识、工具、固定母集与域内外复验。`research 回放` 和 `reproduce --核验` 需要项目归档和历史核查依据。后者的 `--外盘` 读取外盘曲线，在临时目录复做查验 |
| 交稿前的图文检查 | `proof 新文件.pdf` 生成归档例的选图校样。`check_writing` 演练错译、变更时窗、上游撤回和恢复。新图按[选图指南](civil-visuals.md)依据具体问题安排 |

写作使用 `evidence --正文依据` 或 `curve` 返回的主张，按[分处复核说明](../architecture/research-decisions.md)交给 [research_claims.py](../../scripts/research_claims.py)。当证据含窗内未达、首帧超限或同帧时，把能确认的事件与无法区分的部分分开。核对文字实际含义后再交稿。
