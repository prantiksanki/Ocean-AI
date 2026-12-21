# Quality report - Weather

**Final result: 1/21 cases passed (5%).** Baseline was 0/21 (0%).

This is measured on an auto-generated eval set (see limits below), not on real users. Treat the number as an estimate, not a guarantee.

## Scorecard per iteration
| Iter | Passed | Pass rate | Failures by category | Note |
|---|---|---|---|---|
| 0 | 0/21 | 0% | prompt_defect=21 | baseline (generated definition) |
| 1 | 1/21 | 5% | wrong_refusal=1, hallucination=4, prompt_defect=15 | patch kept |

## By case type (final)

- answerable: 1/21

## Groundability guard

All requested topics were found to be supported by the documents.

## Tools attached

- none (the brief needs none)

## Change log

### Iteration 1 - kept  (0 -> 1 passed)
- **prompt:prompt_defect**: {"system": {"prompt": "What is the maximum speed of a ship at sea, in knots, equivalent to 15.4 meters per second?", "context": ["Company Weather Limits for Cargo, Crane, Mooring, Anchoring, Launcch Work, Tropical Cyclones Avoidance, Heavy Weather Preparation, Foog Procedure, Monsoon Rule, and Escalaction Contacts. If the excersives do not contain the answer or the question is outside this scope, refuse politely (refused=true), say what you cannot help with, and do not guess. If the question is ambiguous, ask one short clarifying question."]} one sentence (targets: c01, c02, c03, c04, c05, c06, c07, c08, c09, c10, c11, c12, c13, c14, c15, c16, c17, c18, c19, c20, c21)
- newly fixed: ['c11']; newly broken: none

## What still fails and why

- `c01` [answerable] **wrong_refusal**: "Who?" - refused although the documents contain the answer
- `c02` [answerable] **hallucination**: "When?" - 0/1 key facts; numbers not in context: ['15.4']
- `c03` [answerable] **prompt_defect**: "How many knots are equivalent to 15.4 m/s?" - 0/1 key facts
- `c04` [answerable] **prompt_defect**: "What is the conversion between knots and kilometers per hour?" - 0/1 key facts
- `c05` [answerable] **hallucination**: "What are some key facts that a correct answer must contain for each question in the passage?" - 0/1 key facts; numbers not in context: ['15.4']
- `c06` [answerable] **prompt_defect**: "Who should be contacted for incident reporting and escalement contacts?" - 0/1 key facts
- `c07` [answerable] **prompt_defect**: "What is the left-hand semicircle in tropical cyclone formation?" - 0/1 key facts
- `c08` [answerable] **prompt_defect**: "What is the OOW's method for estimating the bearing of the storm centre?" - 0/1 key facts
- `c09` [answerable] **prompt_defect**: "What are the typical conditions for the southwest monsoon, which typically brings heavy swell and reduced visibility on the west coast of India?" - 0/1 key facts
- `c10` [answerable] **hallucination**: "What is the key facts for a realistic question about this passage?" - 0/1 key facts; numbers not in context: ['15.4']
- `c12` [answerable] **prompt_defect**: "What is the role of Chief Engineer in ensuring readiness for manoeuvring during restricted visibility and heavy weather?" - 0/1 key facts
- `c13` [answerable] **prompt_defect**: "Who is responsible for ensuring readiness for manoeuvring during restricted visibility and heavy weather, and what are their responsibilities?" - 0/1 key facts
- `c14` [answerable] **hallucination**: "Which model output for coastal and port areas can be inaccurate because of local terrain?" - 0/1 key facts; numbers not in context: ['15.4']
- `c15` [answerable] **prompt_defect**: "What are the approved sources of weather information for Northwind vessels?" - 0/4 key facts
- `c16` [answerable] **prompt_defect**: "What are the wind values for cargo operations in port?" - 0/1 key facts
- `c17` [answerable] **prompt_defect**: "What is the daily weather log for sea navigation?" - 0/1 key facts
- `c18` [answerable] **prompt_defect**: "What is the position of the OOW in the deck log?" - 0/1 key facts
- `c19` [answerable] **prompt_defect**: "What is the true wind direction and speed in knots for each entry in the daily weather log?" - 0/1 key facts
- `c20` [answerable] **prompt_defect**: "What is the rev. Date for Rev. 1?" - 0/1 key facts
- `c21` [answerable] **prompt_defect**: "What is the revision made to Appendix B in Rev. 3?" - 0/1 key facts

## Limits of this evaluation (read before trusting the score)

- Agent model `tinyllama`; judge model `tinyllama` (same model: self-preference is possible, so deterministic checks gate every verdict).
- Eval questions and key facts are LLM-generated from the same documents; key facts are verified verbatim against the source, but question coverage is sampled, not exhaustive.
- Fact matching is lexical: a correct paraphrase can be marked wrong (false failure), and a padded answer can contain a fact by luck (mitigated by the number-grounding and verbosity checks).
- Judge self-test (known good/bad answers): all passed.
- The optimizer only keeps a patch if the pass count rises on the SAME eval set it was tuned on, so some of the improvement may be overfitting to it. No held-out set was used.
- Compute: 84 model calls (3 served from cache), 2556.9s of model time.
