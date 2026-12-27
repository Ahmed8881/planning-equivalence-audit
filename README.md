# How far can the plan-based equivalence test for generated planning domains be trusted?

When a language model writes a planning domain, a common way to grade it is *heuristic domain equivalence* (Oswald et al., 2024): take two small problems, compute the 100 best plans in the reference domain and in the generated one, and approve the generated domain if every plan of one is valid in the other. Passing is known to be necessary, not sufficient. **How often does the test approve a domain that behaves differently, and why?**

## Answer

I compared each approved domain with its reference state by state on small problems.

| Approved by the test | Outputs approved | Behave differently | 95% interval |
|---|---|---|---|
| As released | 1,694 | 951 (56%) | 31 to 79% |
| After fixing one bug in how validity is read | 903 | 245 (27%) | 2 to 63% |

The shares describe this release. The intervals are wide because outputs for the same action tend to fail together, and there are only 29 actions. The 27% in particular could be far lower or higher with other actions.

**In this release, most wrong approvals come from a bug in the pipeline, not from the metric.** The pipeline decides whether a plan is valid from the exit code of the VAL validator. When a plan has an argument of the wrong type, VAL prints "Bad plan description!" but still exits with 0, the code for success. So if a model lists the parameters in another order, or gives one a wider type, its plans are never really checked. 791 of the 1,694 approvals depend on this, and 706 of the 951 wrong ones (74%, 40 to 99%). One example is a lift that boards passengers from any floor. The other 85 of the 791 behave correctly once their parameters are put back in order, so a plain fix would reject them too. If parameters are put in order first and the fixed test is run after that, it catches 627 of the 951 (66%, 36 to 91%).

**What remains is mostly one blind spot.** The test can only see actions that appear in its plans. In the hiking domain, no plan among the 200 reference plans ever climbs a hill, so nothing about `climb` is tested. The models never wrote it correctly in 372 graded outputs, and 169 of those were approved. `climb`, `walk` in the same domain and `deliver` in the newspaper domain (which mostly forgets to update a fact no action reads) make up 238 of the 245. Without those three actions, 7 of 665 approvals are wrong (1%).

**On planted mistakes, the fixed test misses about one in five.** I made every possible single edit to the nine reference domains; 445 of 544 really change behaviour. The test approves 20.9% of them (12 to 31%). Random walks with the same number of checks do about as well: 21.5% (15 to 28%), 0.6 points more (95% interval for the difference: 9 fewer to 8 more). The test is good at catching missing preconditions (1 of 73 missed) and weak on extra effects (64 of 154 missed).

![Left: approved outputs split by true behaviour. Right: share of planted mistakes approved, by type.](results/figure.png)

The third bar puts parameters in the reference order before running the fixed test. More correct outputs pass (743 instead of 658), but so do more wrong ones (324 instead of 245).

**More problems help more than more plans.** Going from 100 to 1,000 plans lowers misses from 20.9% to 19.8%. Adding three small problems lowers them to 10.8% (7 to 15%). Those three problems are my own and are also used to decide what counts as wrong, so that gain is probably flattering.

## Run it

```
python -m venv .venv
.venv/Scripts/python -m pip install -r requirements.txt     # Linux and macOS: .venv/bin/python
.venv/Scripts/python run.py --workers 4
.venv/Scripts/python -m pytest -q
```

`run.py` downloads the released data (about 55 MB, pinned commit), recomputes everything and writes `results/`. From an empty cache it took 32 minutes with 4 processes on a 12-thread Windows laptop that was also doing other work. The stored results come from a repeat run that reused those plans, so `seconds` in `summary.json` is much smaller. No GPU and no language model are needed. Python 3.12 on Windows is the only setup tested.

`verify_val.py` is optional. It compiles the real VAL at the commit the pipeline pins (`pip install ziglang==0.17.1` supplies the compiler) and checks my validator against it.

## How it works

- `pddl.py` reads STRIPS domains with types and simulates them.
- `equiv.py` is the exact checker. It explores every state both domains can reach and stops at the first step that is allowed, or has a result, in only one of them. That gives a shortest counterexample. Steps that change nothing are ignored, and a candidate that only lists its parameters in another order is not called wrong.
- `metric.py` is the test itself, using the same planner (K* 1.6.0) and settings as the release, with the exit-code behaviour on or off.
- `mutants.py` makes the single edits. `run.py` ties it together. `instances.py` holds three small problems per domain that I wrote; the checker uses these and the paper's two.
- `results/released.json` has a counterexample for every output called wrong.

Two checks on the method. With the exit-code behaviour on, my version gives the released label for 9,589 of 9,596 graded outputs, including all 1,694 approvals; with it off, 791 approvals fail. The real VAL agreed with my validator on all 700 plan checks from a sample of 150 approved and 150 rejected outputs, and confirmed all 202 counterexamples.

Intervals resample whole actions, because mistakes in the same action are alike. Resampling the 247 distinct approved outputs instead gives narrower ones: 40 to 75% as released and 14 to 53% after the fix. Some wrong outputs repeat dozens of times and correct ones repeat more, so counting each distinct output once gives higher shares: 82% as released and 75% after the fix.

## What this does not show

- "Same" means no difference on five small problems, not a proof. For 12 approvals the two largest problems were cut off at 50,000 states.
- The differences do not depend on my three problems: 944 of the 951 (and 238 of the 245) also show on the paper's own two.
- For 122 of the 951, all in logistics, I found no difference except in which step names are allowed, such as unloading a plane with `unload-truck`. That search was cut off at 50,000 states. For another 7 (hiking `walk`) a complete search of the five problems found only such differences. Leaving out all 129 gives 822 of 1,694 (49%), and 238 of 903 (26%) after the fix.
- "Different" is stricter than the paper's own aim, which is about plans for given goals. By that aim, on the paper's own two problems, at least 669 of the 1,694 approvals (39%) and 153 of the 903 (17%) are wrong. For 214 and 34 more the search was too large to settle.
- The outputs are from StarCoder and Llama 2. Newer models may make other mistakes, and the shares here depend on which actions this benchmark happens to repeat.
- Each output replaces one action in a correct domain. Whole generated domains are not covered.
- I looked only at this release. I did not check whether later work that uses the metric has the same bug.
- I did not re-run the paper's experiments or its comparison of models.

## Related work

- Oswald, Srinivas, Kokel, Lee, Katz, Sohrabi (2024), [Large Language Models as Planning Domain Generators](https://arxiv.org/abs/2405.06650). Defines the metric and releases the data audited here ([code and data](https://github.com/IBM/NL2PDDL), MIT licence). It notes that false positives are possible.
- Oswald et al. (2026), [Model Space Reasoning as Search in Feedback Space for Planning Domain Generation](https://arxiv.org/abs/2604.08712). Uses a graded version of the metric.
- Tantakoun, Muise, Zhu (2026), [Benchmarking LLM Pipelines for Natural Language to Automated Planning Models](https://icaps26.icaps-conference.org/files/workshops/lm4plan/6_Benchmarking_LLM_Pipelines_f.pdf). Recommends the metric for future work.
- Mahdavi, Aoki, Tang, Cao (2024), [Leveraging Environment Interaction for Automated PDDL Translation and Planning with Large Language Models](https://arxiv.org/abs/2407.12979). The idea behind the random-walk baseline.
- Shrinah, Long, Eder (2021), [D-VAL](https://arxiv.org/abs/2104.14602). Proves two domains equivalent for any set of objects with an SMT solver, a stronger guarantee than mine.
- Zuo, Velez, Li, Littman, Bach (2024), [Planetarium](https://arxiv.org/abs/2407.03321). Equivalence checking for generated problems rather than domains.

A few web searches (on false positives of this metric, on checking domain equivalence, and on mutation testing of planning domains) did not turn up an earlier measurement of its false-approval rate. That is not a full literature review.

## Next question

If the test problems were chosen so that every action, and every precondition of it, matters in at least one plan, how few problems would be enough to catch nearly all of these mistakes?
