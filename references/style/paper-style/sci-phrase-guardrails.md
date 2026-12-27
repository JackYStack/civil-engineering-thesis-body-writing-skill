# SCI Phrase Guardrails

Use this guide as the final paper-style language and reviewer-risk pass. It is especially useful for SCI manuscripts, target-journal polishing, and Chinese-to-English translation prechecks.

## Reviewer View

A reviewer usually asks five questions:

1. What exact engineering problem is being solved?
2. What evidence proves the method or finding?
3. What is new relative to existing methods or design routes?
4. What are the limits of the dataset, experiment, FE model, formula, or tool?
5. Can another researcher reproduce the main logic?

Polished sentences that cannot answer these questions should be rewritten or moved to `需补充或确认`.

## Forbidden Overclaims

Avoid or downgrade these phrases unless the sentence includes comparison baseline, metric, evidence, and boundary:

- "significantly improves";
- "high accuracy";
- "excellent agreement";
- "robust and reliable";
- "universal method";
- "optimal design";
- "important engineering value";
- "can guide engineering practice";
- "fills the gap";
- "fully explains the mechanism".

Safer replacements include:

- "reduced the prediction error relative to...";
- "captured the initial stiffness and peak-load stages";
- "ranked the tested parameter schemes";
- "supported preliminary screening within...";
- "provided a rapid estimate before detailed FE verification";
- "identified the dominant feature under the trained model".

## Test the inference

Read the claim with its evidence and neighboring sentences. Check whether the comparison uses the same specimen, baseline and loading stage, or explains any change. Restore the physical relation, criterion or observation that lets the reader draw the stated conclusion. Report a trend without assigning a cause when the cause has not been tested. If an exception changes the conclusion, follow the [delivery guidance](../academic-prose-cleanup.md).

## Local Paper Style Quality Check

Check the manuscript at three levels:

- Section level: each section answers a different reader question and does not repeat the same background or method justification.
- Paragraph level: the evidence answers the question the paragraph raises. An engineering interpretation needs a defensible link to the measured or computed response.
- Sentence level: terms, symbols, units and indicators remain stable. Replace vague praise with relevant evidence.

For bilingual or translated manuscripts, check that English wording does not strengthen the original Chinese claim. "Potentially useful for preliminary design" should not become "provides a reliable design method" unless the paper validates that stronger claim.

## Learning From Samples Without Copying

When using local papers, target-journal exemplars, or Zotero full text:

- learn paragraph function, evidence order, section length, and phrase restraint;
- do not copy topic-specific conclusions, author claims, specimen parameters, or paper-specific language;
- record only generalized style rules in the skill;
- keep citation support separate from style learning.

This distinction matters: a sample paper may be a style exemplar without being a valid technical citation for the current claim.

## Final Output Discipline

For SCI polishing, final output should make the revision traceable:

- show the revised paragraph or section;
- mention the main logic adjustment, not every small word change;
- list missing data, formula checks, or citation checks that affect claim strength;
- avoid creating fake certainty for convenience.

If the user asks for direct replacement text only, keep the notes short but still flag any claim that cannot be supported.
