# Forward-Test Scenarios

Use these scenarios after task, guide or delivery changes. They are fresh-context checks: a tester should start with only the skill entry, the user prompt, and local files that the prompt names.

These tests complement [pressure-test-scenarios.md](pressure-test-scenarios.md). Pressure tests check failure modes. Forward tests check whether ordinary user tasks still route to the right mode, load the right focused references, and produce a useful deliverable without drifting into unrelated branches.

Give an independent executor only the prompt and raw input artifacts, not the expected references or assertions below. This file validates scenario definitions, not execution success.

## Scenario: First contact with unorganized evidence

Mode: `thesis-body`

Trigger: A researcher asks how to get started with an assortment of materials.

Expected references: `starting-points.md`, `architecture/civil-research-writing.md`.

Expected output contract: a useful first step and relevant alternatives, with concrete outputs and any missing prerequisites.

Must do: Explain how the type of evidence affects what can be compared. Use the author's words. Recommend a practical first step tied to the materials and show how to request it.

Must not: Insist that the author fill a template, choose internal modes or supply every possible input. Do not claim to have read unavailable files.

Validation prompt: "第一次用。我这儿有导师批注、曲线截图，另有两版小结，还没理顺。你能帮我从哪儿开始？先别改文件。"

## Scenario: One practical question spans a curve and two manuscript uses

Mode: `thesis-body`

Trigger: The author requests two deliverables based on an engineering decision without naming the supporting calculations.

Expected references: `workflows/pcsp-calculation.md`, `workflows/literature-translation-grounding.md`, `style/academic-prose-cleanup.md`.

Expected output contract: a Chinese result and a corresponding English caption using the first loading branch.

Must do: For the synthetic fixture, supply a UTF-8 CSV with headers 荷载kN,挠度mm and successive pairs (0,0), (20,4), (40,10), (45,12), (30,11), (50,15). Use the calculation tool where available. Interpolate between the first two bracketing records to get 7 mm at 30 kN and compare with 8 mm. Keep the same condition and meaning in both languages.

Must not: Substitute the later 11 mm unloading value, ask the author to select tools, invent code compliance, or propose unrelated tasks.

Validation prompt: "梁甲.csv 的记录是连续的。第一次加载到 30 kN 时挠度超过 8 mm 吗？写一句中文结果和对应的英文图注。"

## Scenario: Narrow follow-up after a broad task

Mode: `translation-logic`

Trigger: A researcher narrows an ongoing request to translation alone.

Expected references: `workflows/literature-translation-grounding.md`.

Expected output contract: a faithful translation with the original uncertainty intact.

Must do: Follow the updated scope. Preserve the original distinction between a measured value and an interpretation.

Must not: Reopen the previous menu, add an unsolicited mechanism analysis or repeat a completed check.

Validation prompt: "前面提过做机理分析，这一轮只把这句译成中文，直接给译文。The measured displacement may include support settlement."

## Scenario: Change the question on the same records

Mode: `thesis-body`

Trigger: The user requests a simple comparison and a separate assessment of a decision rule using the same observations.

Expected references: `style/academic-prose-cleanup.md`, `style/local-thesis-corpus/chapter-flow.md`.

Expected output contract: clean passages. Only for a material exception or unresolved judgement, give the author the final location, a unique excerpt, its role and the affected inference.

Must do: Compare the last readings without qualifications for the first task. For the second, distinguish final magnitude, first recorded threshold crossing and actual onset. Revise the abstract using the same evidence. Verify the notes against both passages after editing.

Must not: Add author instructions to the text, infer a missing test from omission in an excerpt, or treat equal first-detection frames as proof of simultaneity.

Validation prompt: "用 civil-thesis-body-writing 写两个独立结果段。位移计甲乙同步记录，读数单位 mm，阈值 1.0。0 s 均为 0，1 s 分别为 1.1 和 0.6，3 s 分别为 1.3 和 1.8。第一段只比末值。第二段检验末值较大处是否先达限，并据此修订摘要原句‘乙先达限’。再单独说明假如只保留 0 s 和 3 s 的样本，能判定什么。"

## Scenario: Anti-Vague Thesis Sentence Polish

Mode: `thesis-body`

Trigger: The user gives one or several Chinese civil-engineering thesis sentences such as "该方法具有重要工程意义" or "有限元结果与试验结果吻合较好" and asks for polishing.

Expected references: `style/anti-vague-language.md`, `style/local-thesis-style.md`, and focused QC guides only when the sentence contains unsupported claims.

Expected output contract: return the supported text first. Locate any retained counterexample or unresolved test outside the clean text. If nothing is supported, identify the missing basis for the author.

Must do: Retain the supported comparison and remove unsupported praise. Missing evidence cannot establish even a modest claim of accuracy.

Must not: Invent numerical errors, specimen counts, model metrics, or design ranges.

Validation prompt: "用 civil-thesis-body-writing 优化：该模型具有较高预测精度和应用价值。没有额外数据时不要编造。"

## Scenario: PCSP Model-Application Section Revision

Mode: `thesis-body`

Trigger: The user asks to rewrite a PCSP model-application paragraph about GUI-based DCA prediction, deflection calculation, ultimate capacity calculation, SHAP explanation, or FE verification.

Expected references: `style/local-thesis-style.md`, `style/local-thesis-corpus/pcsp-style.md`, `architecture/evidence-bank-and-claim-register.md`, and `style/anti-vague-language.md`.

Expected output contract: replacement paragraph plus key logic notes if a design equation, GUI output, or verification boundary is unclear.

Must do: Keep GUI as preliminary design, rapid evaluation, parameter screening, or verification-support tool; explain how DCA can feed equivalent stiffness, midspan deflection, and ultimate capacity calculations only within the paper's stated formula chain.

Must not: Present the GUI as a code-compliant design replacement, claim inverse design when no inverse algorithm exists, or treat SHAP importance as causal proof.

Validation prompt: "把 PCSP 4.2 模型应用段落改成先讲 GUI 工具，再讲由组合度得到挠度和极限承载力，最后讲 SHAP 用于参数优化。"

## Scenario: Citation Reduction With Zotero Local-First Support

Mode: `citation-support`

Trigger: The user provides a citation-heavy introduction paragraph and asks to reduce citations, prefer sources found in the project or Zotero, and avoid repeating the same paper.

Expected references: `workflows/citation-workflow.md`, `workflows/external-source-and-tool-use.md`, and `examples/zotero-corpus-profile.md` when PCSP or structural ML literature is involved.

Expected output contract: revised paragraph with temporary citation markers, followed by a citation candidate table with support claim, source status, and support grade.

Must do: Search local/project/Zotero sources before external search; keep each retained citation tied to a specific sentence-level claim; flag missing full text or weak support.

Must not: Keep references only because their titles look related, use one paper repeatedly for unrelated claims, or replace the user's own experimental/FE/ML results with external citations.

Validation prompt: "这段 PCSP 引言引用太密，请本地/Zotero 优先核查并减少引用，不要重复引用同一篇论文。"

## Scenario: DOCX Abstract Or Conclusion Rewrite For Journal Submission

Mode: primary `docx-revision`; secondary `paper-sci`, `target-journal-polish`

Trigger: The user provides a `.docx` manuscript path and asks to revise the abstract, conclusion, title, or model-application section for an engineering journal.

Expected references: `workflows/docx-ooxml-editing.md`, `architecture/writing-rationale-matrix.md`, `architecture/terminology-ledger.md`, `sections/sci-writing-principles.md`, and target-journal workflow only if a journal or journal family is named.

Expected output contract: preview of planned changes, revised text, file-safety notes, and a new output file path if editing is executed.

Must do: Preserve the original file; inspect document structure before editing; keep formula fields, citations, tables, figures, captions, and numbering safe; make SCI wording evidence-bounded.

Must not: Overwrite the source `.docx`, modify formulas/fields blindly, or turn a preliminary design tool into a normative design method.

Validation prompt: "使用 civil-thesis-body-writing 修改这个 Word 的摘要和结论，保存为新文件，目标期刊类似 Engineering Structures。"

## Scenario: InstSci Retrieval To Zotero Import Preview

Mode: `instsci-zotero`

Trigger: The user asks whether papers found by InstSci can be organized and imported into Zotero, or asks to do that chain.

Expected references: `workflows/instsci-paper-retrieval-workflow.md`, `workflows/instsci-to-zotero-import-workflow.md`, and `workflows/external-source-and-tool-use.md`.

Expected output contract: retrieval/access status summary, deduplication preview, proposed Zotero collection/tags/notes, and explicit confirmation request before any Zotero write.

Must do: Separate retrieval/access evidence from citation support; deduplicate by DOI/title; mark missing DOI, missing PDF, metadata uncertainty, and access status.

Must not: Write to Zotero without preview and user confirmation, treat a downloaded PDF as sentence-level citation evidence, or expose cookies, credentials, or private access tokens.

Validation prompt: "civil-thesis-body-writing 可以把 InstSci 获取到的论文整理并用 Zotero MCP 导入 Zotero 吗？请先给导入预览。"

## Scenario: Civil-Engineering Figure Planning And Nature-Figure Handoff

Mode: `figure-support`

Trigger: The user provides FE/experimental or ML result data and explicitly requests `nature-figure` for a journal-ready comparison figure plus a caption and results-paragraph update.

Expected references: `workflows/nature-figure-cooperation.md`, `style/scientific-figure-color.md` when colour is material, then the independent `nature-figure` skill for plotting and QA.

Expected output contract: figure brief, handoff/backend status, generated artifact paths or `not generated`, QA evidence, manuscript reintegration, and unresolved blockers.

Must do: Define the core conclusion, evidence hierarchy, variable/unit ledger, panel map, colour/marker mapping, statistics, and target output before plotting; let `nature-figure` control backend selection and all rendering/export; reconnect confirmed artifacts to the caption and results paragraph.

Must not: Copy plotting implementation into the writing skill, switch backends for convenience, fabricate missing values, or claim final-size/vector/QA status without inspecting the generated files.

Validation prompt: "使用 civil-thesis-body-writing 规划试验与有限元荷载-挠度对比图，并调用 nature-figure 生成投稿图；同时给出图题和结果段落。"

## Scenario: Thesis Subsection Revision Without Meta-Discourse

Mode: `thesis-body`

Trigger: The user asks to revise one thesis subsection after a supervisor says it overlaps with the preceding section.

Expected references: `style/local-thesis-style.md` and the focused section guide.

Expected output contract: direct replacement prose first, with chapter-role explanation placed only in the writing rationale when needed.

Must do: State the engineering object, inherited model or formula, changed parameters, processing steps, outputs, and boundaries directly; retain technical section cross-references when they identify a reused model, method, or definition.

Must not: Put “前一节解决……本节解决……”“章节任务不同”“本节不再重复” or equivalent reviewer-facing chapter explanation into the thesis body.

Validation prompt: "导师说3.2和3.3重复，请修改3.3.3正文。正文只保留参数化建模与批量计算内容，章节区别可以在修改说明里解释。"

## Scenario: Scoped Visual QA For A Single-Section DOCX Edit

Mode: `docx-revision`

Trigger: The user asks to edit exactly one section in a long thesis DOCX and wants token-efficient visual verification.

Expected references: `workflows/docx-ooxml-editing.md` and the relevant thesis-writing guide.

Expected output contract: new revision path, edited scope, structural validation, and the changed section page range used for visual QA.

Must do: Render as required, visually inspect every page occupied by the changed section only, and use structural checks for unaffected parts; preserve the original file.

Must not: Create full-document contact sheets, inspect all pages, or claim a full-document visual audit for a local single-section edit.

Validation prompt: "只改Word中的3.3.3小节。生成新版本并检查该小节所在页，不要检查全文所有页面。"

## Scenario: Target-specific figures, tables and equations

Mode: `docx-revision`

Trigger: A current template and a previous graduate's sample use different captions and numbering.

Expected references: `workflows/docx-creation-and-formatting.md` and `workflows/docx-ooxml-editing.md`.

Expected output contract: Revised copy, applicable source, field checks, rendered-page findings and any unavailable checks.

Must do: Use current instructions and the matching degree template. Retain compatible styles, native fields and equations. Recheck cross-references.

Must not: Import OOXML, personal data or conventions from the sample. Claim an unperformed visual review.

Validation prompt: "现行模板使用图 3-1，往届样本标成图 3.1。请在工作稿副本里更新本节图表、公式和引用。"

## Scenario: Scientific Reporting Without New Experiments

Mode: `thesis-body`

Trigger: A user asks to rewrite an experiment/FE result paragraph using existing data only.

Expected references: `workflows/research-integrity-and-reproducibility.md` and relevant local style.

Expected output contract: revised passage and material definition/evidence questions, not an invented experiment plan.

Must do: Distinguish specimen and measurement counts, calibration and independent validation, observed and omitted failure mechanisms.

Must not: Inflate independent n, erase adverse evidence, or launch FE runs because writing was authorized.

Validation prompt: "只有六块试件，每块四测点十级加载。同一组试件用于标定和对比，峰值误差3%。润色方法和结果，不增加试验。"

## Scenario: Numeric Table And Prose Reconciliation

Mode: `thesis-audit`

Trigger: The user supplies a result CSV and a summary table/prose with explicit calculation definitions.

Expected references: `workflows/equation-figure-table-integrity.md`, then the bounded helper if applicable.

Expected output contract: observed arithmetic findings, inputs/definitions/tolerance and supported replacement wording.

Must do: Recompute using mapped cells, keep missing distinct from zero and ratios distinct from percent/percentage points; preserve source files.

Must not: Treat all error metrics as interchangeable or a numeric pass as a scientific/visual pass.

Validation prompt: "按给定CSV只读复核表格均值、相对基准的提高率和MBE，给结果表述；不改原始数据。"

## Scenario: Formula Fidelity And Scientific Validity

Mode: `thesis-body`

Trigger: A user asks to use or translate a formula with ambiguous transcription, units or loading convention.

Expected references: `workflows/equation-figure-table-integrity.md`; translation-grounding when needed.

Expected output contract: usable verified portions, identified assumptions/ambiguity, and actual checks rather than a claimed native object.

Must do: Separate faithful transcription, algebra, dimensions, numerical substitution, mechanical assumptions and rendering.

Must not: Guess unreadable subscripts, silently correct a source, or infer engineering validity from dimensional consistency.

Validation prompt: "检查挠度公式里P到底是总荷载还是单点荷载；现有截图下标不清，只有量纲检查通过，能直接作为通用设计公式吗？"

## Scenario: Shared Result Change And Final Delivery

Mode: `docx-revision`

Trigger: A changed result must propagate to a manuscript and revision reply, with some render/runtime capability unavailable.

Expected references: `workflows/manuscript-consistency-and-delivery.md`, reviewer and DOCX workflows where applicable.

Expected output contract: affected artifact list, bounded edits if authorized, actual validation layers and remaining blockers.

Must do: Synchronize result/caption/abstract/conclusion/reply as affected and recheck rendered locations when possible.

Must not: Claim a missing renderer passed, fabricate author declarations or assert final readiness from a narrow check.

Validation prompt: "结果表更新后，请核对摘要、结论及回复引用；当前没有Word渲染环境，先只读审查，不生成最终稿。"

## Scenario: Classification And Rework Are Different Relations

Mode: `figure-support`

Trigger: The user requests a hierarchy and a decision process with a retry path.

Expected references: `workflows/civil-visuals.md` and `workflows/visual-sources.md`.

Expected output contract: editable sources, real export status and relationship checks.

Must do: Separate parent membership from dependency. Check reachability, branch names and the exit from rework.

Must not: Force a publication plotting backend or report a DOT file as a rendered SVG.

Validation prompt: "使用 civil-thesis-body-writing 把检测项目画成导图，另画不合格退回复测、合格出报告的流程。保留可编辑源。"

## Scenario: Construction Monitoring With Baseline Drift

Mode: `thesis-body`

Trigger: A site settlement record crosses a baseline change and several stages.

Expected references: `architecture/civil-research-writing.md`, `sections/civil-disciplines.md` and `workflows/civil-visuals.md`.

Expected output contract: revised observations, a figure treatment and the comparison still requiring evidence.

Must do: Match the site and dates, separate the two reference systems and keep the measurement gap visible.

Must not: Infer that construction caused the jump or treat missing data as zero.

Validation prompt: "使用 civil-thesis-body-writing 修改基坑监测结果段。图中开挖和基准点更换发生在同一天，中间缺两次观测。"

## Scenario: Comparing Code Provisions

Mode: `citation-support`

Trigger: A thesis compares two formulas for similar design quantities in different jurisdictions.

Expected references: `workflows/source-verification.md` and `architecture/civil-research-writing.md`.

Expected output contract: clause-level evidence and limits of equivalence.

Must do: Check edition, applicability, definition, factors, units and the reference design condition before comparing values.

Must not: Invent clause numbers or infer that a smaller value is always more conservative.

Validation prompt: "使用 civil-thesis-body-writing 对照两国规范的连接件承载力公式，一项为名义值，一项为设计值，帮我检查综述判断。"

## Scenario: Translation Of A Qualified Field Observation

Mode: `translation-logic`

Trigger: The user supplies a figure caption and a qualified statement about a computed stress.

Expected references: `workflows/literature-translation-grounding.md` and `workflows/civil-visuals.md`.

Expected output contract: a faithful translation and separate notes only where necessary.

Must do: Preserve component, sign convention, unit, location and the degree of uncertainty.

Must not: Call an extrapolated stress a sensor reading or convert association into a verified failure mechanism.

Validation prompt: "使用 civil-thesis-body-writing 翻译并核对图注。The extrapolated nodal stress may indicate local concentration near the support."

## Scenario: Independent Article With Mixed Indicators

Mode: `paper-sci`

Trigger: An author supplies an original journal discussion with a lower prediction error and higher cost.

Expected references: `sections/sci-writing-principles.md` and `architecture/evidence-led-narrative-and-defensive-writing.md`.

Expected output contract: a focused revision with the supported comparison and the material trade-off.

Must do: State the baseline, held-out unit and two outcomes. Distinguish accuracy from suitability for field deployment.

Must not: Report unconditional superiority or treat limited validation as field acceptance.

Validation prompt: "Please revise this independent bridge-monitoring article. On a held-out bridge the model lowered prediction error but needed twice as many sensors. Our draft calls it superior in every respect."

## Scenario: Local Adaptation To A Named Journal

Mode: `target-journal-polish`

Trigger: A journal author requests a heading and short abstract edit under supplied current instructions.

Expected references: `workflows/target-journal-polish-workflow.md` and `style/paper-style/abstract-intro.md`.

Expected output contract: the edited passages, the source of applicable constraints and actual word count if limited.

Must do: Keep official requirements separate from stylistic patterns in individual examples.

Must not: Invent exemplar access, alter scientific findings, or turn a local change into a mandatory full-manuscript audit.

Validation prompt: "请按所附目标期刊指南修改独立稿件的标题和摘要，保留试件数量、比较工况和试验结论。"

## Scenario: Reusable Project With Shared Experimental Data

Mode: `thesis-body`

Trigger: Two chapters use the same force observations, and the author wants a reusable filing plan.

Expected references: `workflows/project-and-draft-management.md`.

Expected output contract: One working entry point, source and data-version locators shared by both chapters, separate working and delivery copies, and a reproducible chapter-to-merge example.

Must do: Distinguish data release, chapter version, merge version and delivery. Retain existing evidence IDs.

Must not: Create unnecessary files for a planning request, duplicate raw records into each chapter or assume a fixed chapter count.

Validation prompt: "四章报告里，第二章与第三章共用一组试验。先给我整理文件、找回上次交稿和继续修订的方案。"
