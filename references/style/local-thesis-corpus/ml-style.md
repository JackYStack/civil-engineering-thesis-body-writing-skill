# Local Thesis Machine Learning Style

Use this file for data-driven, machine-learning, surrogate-model, SHAP, and engineering application sections in civil-engineering theses.

## Section Order

1. Data source and sample composition.
2. Input features, output indicators, and engineering meaning.
3. Data preprocessing, train/test split, and scaling or encoding.
4. Candidate models and hyperparameter strategy.
5. Evaluation metrics and model comparison.
6. Explainability analysis.
7. Engineering application workflow and boundary.

## Data And Feature Writing

- Define each input variable by engineering meaning, unit, and range when available.
- Distinguish specimen/test/FE/analytical/generated samples.
- State whether outputs are directly measured, simulated, calculated, or post-processed.
- Avoid writing `the model learns the law` unless the data coverage and validation support that claim.

## Model Comparison

Report the sample unit, split, tuning procedure, fold variation where available, and the metric used for each target. Distinguish the evidence used to choose a model from the data used to evaluate it.

Compare the same target on the same cases. A lower RMSE and a larger fraction within tolerance can favor different models. If that changes the choice, report both contrasts with the tolerance definition and denominator. If all measures agree, the table can carry the rest. Keep ties at the reported precision. A small mean signed error can still conceal large errors in both directions.

## SHAP Or Explainability

Ask what the reader learns beyond the correlation analysis. A sample correlation describes how two recorded quantities vary together. Mean absolute SHAP values rank contributions to a particular model output. Signed values locate contributions relative to its baseline on the reported output scale. Agreement between rankings provides no independent test of prediction accuracy.

For example, suppose mean SHAP values for three successively higher input levels are −3, −1 and +2 on the same scale. The contribution rises across all three levels. It is negative at the first two and positive at the third. The change of sign alone establishes neither a reversal of trend nor a physical threshold.

In dependence plots, identify the horizontal variable, output scale and any feature encoded by color in each panel. Compare like groups before attributing a difference to an interaction. Use independent observations or mechanics to evaluate a proposed explanation.

## Engineering Application

Start with the decision the user of the model can make. Trace a prediction through any additional inputs and calculations to the response being checked. Distinguish predicted, derived and independently verified quantities. Show what changes if a check fails and how a revised scheme is evaluated. Describe a proposed check as such when no result is available.

## Common Risks

- Treating small-sample model accuracy as general design validity.
- Mixing data-driven prediction with physical causation.
- Reporting metrics without specifying data split and output indicator.
- Calling assisted screening `inverse design` when no true inverse optimization is implemented.
- Writing GUI as a code product rather than an engineering decision workflow.
