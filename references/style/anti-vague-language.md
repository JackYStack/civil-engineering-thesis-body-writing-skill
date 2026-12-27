# Anti-Vague Language Rules

修订学位论文和期刊稿时，先找出原句让读者相信的判断，再查看同段、相邻图表和原始记录能否支撑它。空泛可能源于缺少比较对象、阶段、判据或中间的力学关系。只补决定判断的那一环。

比较读数时，同一工况下的可比观测即可回答。声称某种机制起主导作用时，须说明该机制解释了哪项观测，哪些对照可以辨别其他解释。若依据只支持关联，写到关联为止。若检验机制本身就是任务，则说明为什么分不开，按[清稿与作者定位](academic-prose-cleanup.md)处理。

## Vague Word Watchlist

These words are allowed only when supported by indicators, evidence, and boundaries:

- degree words: `显著`, `明显`, `较大`, `较高`, `较好`, `良好`, `有效`, `重要`, `复杂`;
- value words: `具有重要意义`, `具有较高价值`, `工程应用价值`, `推广价值`, `参考价值`;
- effect words: `优化效果明显`, `预测效果较好`, `吻合较好`, `验证了可靠性`, `提高了精度`, `改善了性能`;
- method words: `可行可靠`, `准确预测`, `快速设计`, `智能优化`, `有效指导`, `合理反映`;
- broad nouns: `性能`, `规律`, `机制`, `影响`, `作用`, `水平`, `能力`, `效果`.

When these words appear, ask:

- 相对谁？
- 体现在哪个指标？
- 由哪张图、哪张表、哪个公式、哪个误差或哪篇文献支持？
- 在什么参数范围、模型假定或工程条件下成立？

用段内已有信息回答相关的问题。读者能从上文明确识别对象、基准和范围时，后句从新发现接续。

## Evidence and wording

以下为假设情境，演示如何取舍信息。实际用数、论文中的图表编号与试验条件回到本题核读。

| 写作问题 | 可采用的材料与表述 | 需要先解决的分歧 |
|---|---|---|
| 拉结件间距变化 | 两组曲线只支持定性比较时，可写“在相同荷载下，拉结件间距较大的一组板端滑移较大。” | 两组间距不能证明整个区间单调变化。检查是否同时改变了杆径或锚固条件。 |
| 模型吻合程度 | 荷载–挠度曲线起初接近、后来分开时，写清分开的荷载段与偏差方向。 | 若只知峰值误差，直接报告峰值。刚度、滑移及破坏部位另取相应依据。 |
| 方法的工程用途 | 明确该步骤从哪些候选布置中筛掉了哪些不满足条件的方案。 | 仅取得程序输出时，说明已完成的计算。正式验算是否完成由实际记录决定。 |
| 两种预测方法的优劣 | 按同一测试集、同一指标比较。若两种误差指标的排序相反，分别说明适用的评价目标。 | 稳定性需要重复划分、独立工况或其他与稳定性对应的证据。未核到这些证据时不评价稳定性。 |
| 缺少所需资料 | 如果问题是比较两个模型的精度，且已核实两者只报告了不同量纲的误差，可交代误差对应的响应量及为何不能据此排名。 | 材料可继续获取时先回查。未找到读数、计划复核和措辞建议只交作者。 |

## PCSP-Specific Rewrite Rules

### DCA and connector spacing

刚度组合度和承载力组合度各按所用响应量及两端参照定义。报告一项时写清它的用途。改变拉结件间距后，分别核对板端滑移、叶板受力和整体响应。若试验没有测得滑移，不凭挠度变化替作者补出局部滑移的增减。

### Connector Stiffness and Capacity

Separate stiffness and capacity:

- `初始刚度` mainly supports service-stage stiffness, slip control, and stiffness DCA.
- `极限承载力` mainly supports ultimate shear transfer, interface failure delay, and capacity DCA.

Do not merge them into a vague `拉结件性能较好`.

### FE Validation

Select the response that tests the model assumption or intended use. Relevant evidence may include

- load-deflection curve agreement;
- peak load error;
- initial stiffness difference;
- failure mode or damage location;
- strain/slip response;
- applicability range.

### ML Prediction

Evaluate the stated prediction claim using the relevant information below. Keep method details in the methods section.

- dataset size and source;
- input and output variables;
- train/test or cross-validation setting;
- metrics such as `R2`, `MAE`, `RMSE`, `MAPE`;
- comparison baseline;
- parameter range or extrapolation warning.

### SHAP and assisted design

SHAP 反映输入变量对模型预测的贡献。若要提出构造调整，交代如何从这一线索提出候选方案、用何种对照判断实际响应。界面演示只说明实际执行的计算。在设计方法章节，把筛选条件与后续验算的分工放在流程相应位置。

## SCI Phrase Template Guardrails

SCI phrase templates are allowed only after the technical claim is clear. Do not let English fluency hide missing evidence.

### English Judgement Words

Words such as `significant`, `effective`, `robust`, `promising`, `valuable`, `superior`, `accurate`, `efficient`, and `reliable` must be tied to at least one of the following:

- a metric, such as `R2`, `MAE`, `RMSE`, `MAPE`, peak-load error, stiffness error, or capacity ratio;
- a comparison baseline, such as another model, code formula, specimen group, parameter level, or published result;
- a specific response indicator, such as DCA, deflection, capacity, stiffness, slip, strain, ductility, or failure mode;
- an applicability boundary, such as dataset range, connector type, loading condition, or preliminary design stage.

If none is available, downgrade the claim or move the missing item to `需补充或确认`.

### Template Sentence Failure Modes

Revise these patterns:

- `This method is effective.` -> state which indicator improves or which workflow step it supports.
- `The model shows high accuracy.` -> report metrics and the comparison model or validation setting.
- `The results agree with previous studies.` -> identify the study group, response indicator, and agreement or difference.
- `The GUI is useful for design.` -> state whether it supports preliminary screening, parameter sensitivity analysis, or assisted evaluation, and note required FE/code verification.
- `The proposed approach has broad application prospects.` -> replace with the design stage and parameter range actually covered.

### Figure and Table Sentence Guardrails

Do not use generic figure phrases without a result:

Weak:

`Figure X presents the results of the analysis.`

Better:

When values can be read, report the change against an explicit baseline. A qualitative figure may support “At the same load, specimens with wider connector spacing showed greater end slip.” Use the actual figure and groups, and avoid inferring a numerical slope from visual separation.

### Discussion Sentence Guardrails

Identify the comparable result and the conditions shared with the cited study. Mention a difference in loading or specimen geometry when it changes the interpretation. For example, two studies may report the same ranking of peak loads but opposite rankings of residual slip. Name the comparison that bears on the question.

Do not write a causal claim from SHAP alone. SHAP explains model behavior within the dataset; mechanical causality must be supported by structural reasoning, tests, FE results, or literature.

## Section-Specific Checks

### Background and Significance

Identify the engineering difficulty and how it affects the specific decision or response being studied.

### Literature Review

Avoid `研究较多` and `研究不足` without topic boundaries. State:

- which object has been studied;
- which method was used;
- what conclusion is established;
- which parameter, loading condition, connector type, or design method remains insufficient.

### Result Analysis

Do not write a result paragraph without figure/table/equation/data support. If no value is available, explicitly refer to curve trend, failure process, or visual comparison.

### Chapter Summary and Conclusion

Tie each conclusion to a finding. Use the [qualification check](academic-prose-cleanup.md) to decide whether the reader needs further context.

Do not introduce new data, new literature, or unverified engineering recommendations in summaries.

## Output Behavior

When using this skill:

- silently replace vague wording when the missing details are available in the user's material;
- downgrade the claim when only partial evidence is available;
- list the missing evidence under `需补充或确认` when the claim cannot be made defensibly;
- do not add a separate warning for every minor word if the final prose has already been corrected.
