# Research integrity and reproducibility

Load for substantial methods/results work, evidence audits, or interpretation of experiment, FE, analytical, ML, or statistical results. Use the relevant subsections, not a compulsory experiment checklist. A wording-only edit does not authorize new analyses or changes to the research design.

## Evidence states and lineage

Reuse the [evidence bank](../architecture/evidence-bank-and-claim-register.md). Do not create a second competing ledger. For major work add the fields needed to distinguish:

- source identity/version, actual locator, and read coverage;
- raw measurement, processed data, calculated metric, plotted value, and manuscript claim;
- planned, author-reported, independently checked, disputed, or unavailable evidence;
- supplied uncertainty/conditions and the checks actually performed.

A parser pass or author statement is not independent verification. A valid checksum establishes file identity, not scientific truth. Distinguish source facts, author interpretation, assistant inference, and untested hypotheses. Preserve contradictions between text, data, figures, and supplements until resolved; record both locations rather than silently selecting the convenient value.

For numeric and object checks also use [equation-figure-table-integrity.md](equation-figure-table-integrity.md). For literature translated during discussion use [literature-translation-grounding.md](literature-translation-grounding.md).

## Literature and standards

Use [citation support](citation-workflow.md) for evidence attached to claims. Check [source versions](source-verification.md) before comparing provisions. Keep the jurisdiction, edition, design situation and exceptions visible. Separate empirical fits, idealizations, code prescriptions and original proposals. Compare characteristic, nominal or design quantities only after reconciling their basis, factors and units. Preserve separate results where equivalence is unproven.

## Field observations and cases

Match site geometry, construction stage, clock and reference system. Check control points, sensor position and orientation, precision, calibration, gaps, drift corrections and resampling. Mark changes of datum. Keep measured values distinct from spatial interpolation and simulation. Test competing explanations before attributing a change to construction or a mitigation measure.

## Experimental reporting

Extract available specimen IDs, geometry, material batches/properties, fabrication/curing, setup, instrumentation/calibration, loading/control protocol, acquisition and processing, repetitions, exclusions, observations and response definitions. Missing records remain missing; do not backfill typical equipment, rates, strengths or standards.

Define the independent unit. Several gauges, load steps, images or readings on one specimen are not independent specimens. Explain repeated/nested observations when used for inference. Distinguish observed failure, an inferred mechanism, and a mechanism not measured. Do not select a photo/curve that silently conceals a material contrary result.

Report stiffness using its actual interval and calculation rule; distinguish initial/secant/tangent stiffness, peak/ultimate load, ductility, slip and strain. Preserve instrumentation/sign conventions and loading-stage definitions. Keep an author's documented exclusion separate from a post-hoc filtering proposal.

Check what connects the values. For example, the same load may occur twice in a cycle. Identify the branch from the loading sequence or a labelled point before describing recovery or degradation. Establish the reference for each normalized value independently. When the available extract supports only a comparison of readings, use that comparison. If the question depends on a missing link, name the specific consequence. In an audit, distinguish a condition absent from the extract from a condition absent from the study.

## FE and analytical modelling

Report the supplied solver/version, unit system, geometry/idealizations, element/formulation, constitutive inputs, reinforcement/connector representation, contact/interface, boundary/load, mesh, solution controls and postprocessing relevant to the claim. Do not infer undocumented default settings as facts.

Keep these evidence levels separate:

| Evidence | Supports | Does not alone establish |
|---|---|---|
| Solver convergence | Specified numerical criteria met in the recorded run | Mesh independence, experimental agreement, physical failure validity |
| Mesh comparison | Sensitivity to the tested meshes and response indicator | All mesh/element choices or all parameter regimes are safe |
| Parameter calibration | Fit to identified calibration evidence | Independent validation on that same evidence |
| Held-out physical comparison | Agreement for tested objects, indicators and conditions | Universal mechanism capture or code compliance |
| Parameter bounds/couplings | Sampling domain and imposed relation | Physical exclusion of anchorage, interface or other failure |

Check load accounting, symmetry factors, support/load locations and unit conventions before interpreting capacity/stiffness. Report discrepancy definitions and relevant comparisons of curves, peaks, deformation or failure patterns; peak agreement alone need not validate the whole response.

For PCSP, distinguish inner/outer wythe properties, insulation participation, connector action, slip and assumed interfaces. State the actual definition and reference states of degree of composite action (DCA); stiffness-based and capacity-based DCA are not interchangeable. Do not assert excluded failure modes cannot occur simply because the model omitted them.

New FE runs, model changes or analytical recalibration require an authorized analysis task. Use an available specialist such as `abaqus-module-build` only within that task; writing permission alone is not solver permission.

## Machine learning and surrogate models

- Identify data origin, physical/FE sample unit, response, features and units, coverage, filtering, missing-value treatment, split/group IDs, preprocessing, models, tuning, baseline, metrics and available code/configuration.
- Split at the unit required by the scientific claim. Repeated measurements, companion reference states, variants from a shared base geometry, or related PCSP parameter groups may not be independent. Decide grouping from provenance, not a universal random-split rule.
- Fit scalers, imputation, feature selection and other learned preprocessing only on the appropriate training folds. Distinguish validation for tuning/selection from untouched test evaluation. Reusing test information for model/checkpoint selection invalidates a claim of untouched testing.
- State fold/seed/run counts, aggregation level, held-out conditions and variability when supplied. Do not invent runs, confidence intervals, software versions or benchmark results. Label best-run versus mean performance correctly.
- Compare methods on matched data, target definitions, splits, tuning/evaluation conditions and relevant budgets. A literature number under a different protocol is contextual, not a controlled head-to-head comparison.
- Define MAE/RMSE/MBE/MAPE and normalization. Signed bias is not absolute error; MAPE is undefined at zero true response unless a documented alternative is used; R-squared is not generally bounded below by zero. Do not confuse a fraction with a percentage point.
- For [model comparisons and SHAP interpretation](../style/local-thesis-corpus/ml-style.md), distinguish the sign of a contribution relative to the baseline from its trend across input levels. Feature importance measures model attribution. Inferring a physical mechanism requires separate evidence, especially when inputs are correlated.
- Surrogate accuracy within sampled conditions does not establish out-of-domain accuracy, normative resistance, interface safety or deployment readiness. State specific material boundaries where they affect interpretation, without adding stock warnings to every paragraph.

## Statistics, units and uncertainty

Use inferential statistics only when relevant to the study/design or requested analysis. Deterministic parameter sweeps do not automatically require p values, biological-replicate language, or invented measurement noise.

Where applicable identify response, independent unit, pairing/nesting, sample/run counts, inclusion/exclusion, missingness, center/spread, test/model, assumptions, multiplicity, effect estimate/interval and software. SD, SE, CI, prediction intervals and min-max ranges are different. Explain what error bars summarize; a seed/fold spread is not automatically specimen uncertainty or a population CI.

Do not call a result statistically significant from its direction or a small error alone. A non-significant test is not proof of equivalence, and p values do not prove a mechanism. Do not silently pick a favorable test, denominator, subset or outlier removal after seeing the result.

Overlapping error bars alone establish neither a significant difference nor statistical indistinguishability/equivalence. The interval type, dependence and actual comparison method matter. Do not import an automatic wording rule based only on visual overlap.

Keep units attached through calculations where possible, record conversions, and round reported uncertainty and values consistently with their meaning. Distinguish measured uncertainty, FE discrepancy, prediction error and variability across runs. For needed calculations use available `uncertainty-and-units`, `statistical-analysis`, `scikit-learn` or `shap` workflows; missing inputs or runtime remain explicit. These companions are not required for ordinary writing.

## Decision and delivery

Separate confirmed errors, reporting ambiguities, evidence gaps and hypotheses. In an audit, show the check, input location, result, consequence and remedy. In manuscript prose, state the finding and any uncertainty that changes its interpretation. Keep requests for files or checks in editorial notes unless the task asks for them. An unusual distribution alone does not establish fabrication. A missing definition calls for clarification.

Before delivery reconcile key claims against supplied evidence and retain material adverse findings. When outputs change, use [manuscript-consistency-and-delivery.md](manuscript-consistency-and-delivery.md). When reporting an audit, distinguish scientific, numeric, structural and visual checks. Unavailable checks are not passes.
