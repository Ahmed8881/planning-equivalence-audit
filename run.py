"""Reproduce every number: python run.py  (add --workers N to change parallelism)."""
import argparse
import json
import time
from collections import Counter, defaultdict
from multiprocessing import Pool
from pathlib import Path

import numpy as np

import data
import plot
from equiv import check, check_any_order, plan_difference, same_transitions, with_action
from metric import metric_rejects_at, top_plans, walks_reject_at
from mutants import mutants
from pddl import Action, action_text, domain_text, parse_domain, parse_problem

RESULTS = Path(__file__).parent / "results"
PLAN_BUDGETS = [1, 3, 10, 30, 100]
WALK_SEEDS = 5
REFS = {}


def setup():
    REFS.update(data.references())


def context(domain):
    text, problems = REFS[domain]
    return text, parse_domain(text), problems, [parse_problem(p) for p in problems]


def small_first(problems):
    return problems[2:] + problems[:2]


def metric_label(ref_text, cand_text, problems, **kw):
    """Verdict on the paper's two problems with 100 plans."""
    for problem in problems[:2]:
        n, reason = metric_rejects_at(ref_text, cand_text, problem, **kw)
        if n is not None:
            return reason
    return "EqDomain"


# ---------------------------------------------------------------- released outputs

def changed_action(row):
    """The action that the pipeline replaced with the model's output.

    It is found by comparing with the reference: when a model answers with a
    different action name than it was asked for, the pipeline replaces that one.
    """
    ref = parse_domain(REFS[row["domain"]][0]).actions
    actions = parse_domain(row["text"]).actions
    changed = [name for name in actions if actions[name] != ref[name]]
    assert len(changed) <= 1 and actions.keys() == ref.keys()
    return actions[changed[0] if changed else row["action"]]


def distinct_key(row):
    """Same action up to variable names, order of atoms and white space."""
    action = changed_action(row)
    names = {v: f"?v{i}" for i, (v, _) in enumerate(action.params)}

    def rename(atoms):
        return frozenset((a[0],) + tuple(names.get(t, t) for t in a[1:]) for a in atoms)
    clean = Action(action.name, tuple((names[v], t) for v, t in action.params),
                   *map(rename, action[2:]))
    return row["domain"], action_text(clean), row["label"]


def mistakes(ref, cand):
    """Which parts of the action differ, once parameters are matched by position."""
    if len(ref.params) != len(cand.params):
        return ["wrong number of parameters"]
    names = {v: r for (v, _), (r, _) in zip(cand.params, ref.params)}

    def rename(atoms):
        return {(a[0],) + tuple(names.get(t, t) for t in a[1:]) for a in atoms}
    out = []
    for label, field in (("precondition", "pre"), ("negated precondition", "neg"),
                         ("add effect", "add"), ("delete effect", "dele")):
        r, c = getattr(ref, field), rename(getattr(cand, field))
        out += [f"missing {label}"] * bool(r - c) + [f"extra {label}"] * bool(c - r)
    if any(a[1] != b[1] for a, b in zip(ref.params, cand.params)):
        out.append("wrong parameter type")
    return out


def audit_released(item):
    (domain, _, _), rows = item
    ref_text, ref, problem_texts, problems = context(domain)
    text = rows[0]["text"]
    action = changed_action(rows[0])
    truth, aligned = check_any_order(ref, action, small_first(problems))
    strict = check(ref, with_action(ref, action), small_first(problems))
    out = {"domain": domain, "action": action.name, "records": len(rows),
           "models": sorted({r["model"] for r in rows}), "label": rows[0]["label"], "action_dif": rows[0]["action_dif"],
           "canonical": item[0][1],
           "candidate": action_text(action), "aligned": action_text(aligned),
           "reordered": aligned.params != action.params,
           "truth": truth, "truth_as_written": strict,
           "mistakes": mistakes(ref.actions[action.name], aligned),
           "replay_released": metric_label(ref_text, text, problem_texts, type_errors_pass=True),
           "replay_strict": metric_label(ref_text, text, problem_texts)}
    if out["label"] == "EqDomain":
        fixed = with_action(ref, aligned)
        fixed_text = domain_text(fixed)
        out["replay_aligned"] = metric_label(ref_text, fixed_text, problem_texts)
        if out["replay_aligned"] == "EqDomain":
            out["replay_aligned_1000"] = metric_label(ref_text, fixed_text, problem_texts, k=1000)
        out["walks"] = [[walks_reject_at(ref_text, fixed_text, p, seed=s)
                         for p in problem_texts[:2]] for s in range(WALK_SEEDS)]
        out["action_in_reference_plans"] = any(
            step[0] == action.name for p in problem_texts[:2]
            for plan in top_plans(ref_text, p) for step in plan)
        if truth["verdict"] == "different":
            own = check(ref, fixed, problems[:2])
            out["truth_on_paper_problems"] = "capped" if own.get("capped") else own["verdict"]
            out["transitions"] = same_transitions(ref, fixed, small_first(problems))
            shown = [plan_difference(ref, fixed, p) for p in problems[:2]]
            best = next((s for s in shown if s[0] == "different"), None)
            out["plans_differ_on_own_problems"] = (
                "yes" if best else "unknown" if any(s[0] == "capped" for s in shown) else "no")
            if best:
                out["plan"] = [" ".join(s) for s in best[1]]
                out["plan_valid_only_in"] = best[2]
    return out


# ---------------------------------------------------------------- mutants

def audit_mutant(job):
    domain, kind, atom, action = job
    ref_text, ref, problem_texts, problems = context(domain)
    changed = with_action(ref, action)
    truth = check(ref, changed, small_first(problems))
    out = {"domain": domain, "action": action.name, "kind": kind, "atom": " ".join(atom),
           "truth": truth}
    if truth["verdict"] == "same":
        return out
    text = domain_text(changed)
    out["metric"] = [metric_rejects_at(ref_text, text, p) for p in problem_texts]
    out["walks"] = [[walks_reject_at(ref_text, text, p, seed=s) for p in problem_texts]
                    for s in range(WALK_SEEDS)]
    if approved([m[0] for m in out["metric"]], 2, 100):
        out["label_1000"] = metric_label(ref_text, text, problem_texts, k=1000)
        shown = [plan_difference(ref, changed, p)[0] for p in problems[:2]]
        out["plans_differ_on_own_problems"] = (
            "yes" if "different" in shown else "unknown" if "capped" in shown else "no")
    return out


def approved(rejects_at, n_problems, budget):
    return all(n is None or n > budget for n in rejects_at[:n_problems])


# ---------------------------------------------------------------- summary

def rate(rows, clusters, weights=None, draws=2000):
    """Share of True rows with a 95% interval from resampling whole clusters."""
    if not len(rows):
        return None
    weights = np.ones(len(rows)) if weights is None else np.asarray(weights, float)
    ids = {c: i for i, c in enumerate(dict.fromkeys(clusters))}
    hit, total = np.zeros(len(ids)), np.zeros(len(ids))
    for value, cluster, w in zip(rows, clusters, weights):
        hit[ids[cluster]] += w * float(value)
        total[ids[cluster]] += w
    rng = np.random.default_rng(0)
    pick = rng.integers(0, len(ids), (draws, len(ids)))
    sims = hit[pick].sum(1) / total[pick].sum(1)
    low, high = np.percentile(sims, [2.5, 97.5])
    return {"rate": hit.sum() / total.sum(), "low": low, "high": high,
            "hits": hit.sum(), "n": total.sum(), "clusters": len(ids)}


def summarise_released(rows):
    ok = [r for r in rows if r["label"] == "EqDomain"]
    n = [r["records"] for r in ok]
    one_each = list(range(len(ok)))
    by_action = [(r["domain"], r["action"]) for r in ok]
    wrong = [r["truth"]["verdict"] == "different" for r in ok]
    written = [r["truth_as_written"]["verdict"] == "different" for r in ok]
    out = {"approved_records": sum(n), "approved_distinct": len(ok),
           "wrong_any_order": {"records": rate(wrong, one_each, n),
                               "records_by_action": rate(wrong, by_action, n),
                               "distinct": rate(wrong, one_each)},
           "wrong_as_written": {"records": rate(written, one_each, n),
                                "distinct": rate(written, one_each)}}
    counts = lambda key, keep: dict(Counter(  # noqa: E731
        k for r in ok if keep(r) for k in [key(r)] for _ in range(r["records"])))
    is_wrong = lambda r: r["truth"]["verdict"] == "different"  # noqa: E731
    out["replay_released_on_approved"] = counts(lambda r: r["replay_released"], lambda r: True)
    out["replay_strict_on_approved"] = counts(lambda r: r["replay_strict"], lambda r: True)
    out["wrong_by_strict_verdict"] = counts(lambda r: r["replay_strict"], is_wrong)
    out["wrong_by_aligned_verdict"] = counts(lambda r: r["replay_aligned"], is_wrong)
    out["right_by_aligned_verdict"] = counts(lambda r: r["replay_aligned"],
                                             lambda r: not is_wrong(r))
    out["strict_approved_plans_differ_on_own_problems"] = counts(
        lambda r: r["plans_differ_on_own_problems"],
        lambda r: is_wrong(r) and r["replay_strict"] == "EqDomain")
    out["strict_approved_wrong_by_domain_action"] = counts(
        lambda r: f"{r['domain']} {r['action']}",
        lambda r: is_wrong(r) and r["replay_strict"] == "EqDomain")
    out["strict_approved_by_domain_action"] = counts(
        lambda r: f"{r['domain']} {r['action']}", lambda r: r["replay_strict"] == "EqDomain")
    out["wrong_plans_differ_on_own_problems"] = counts(
        lambda r: r["plans_differ_on_own_problems"], is_wrong)
    out["wrong_by_action_in_reference_plans"] = counts(
        lambda r: str(r["action_in_reference_plans"]), is_wrong)
    out["wrong_by_domain_action"] = counts(lambda r: f"{r['domain']} {r['action']}", is_wrong)
    out["capped_but_called_same"] = sum(r["records"] for r in ok if r["truth"].get("capped"))
    for name in ("strict", "aligned"):
        kept = [r for r in ok if r[f"replay_{name}"] == "EqDomain"]
        bad = [is_wrong(r) for r in kept]
        out[f"wrong_among_{name}_approved"] = {
            "records": rate(bad, range(len(kept)), [r["records"] for r in kept]),
            "records_by_action": rate(bad, [(r["domain"], r["action"]) for r in kept],
                                      [r["records"] for r in kept]),
            "distinct": rate(bad, range(len(kept)))}
    labels = defaultdict(set)
    for r in rows:
        labels[r["domain"], r["canonical"]].add(r["label"])
    out["distinct_actions_given_both_labels"] = sum(len(v) > 1 for v in labels.values())
    kept = [r for r in ok if r["replay_aligned"] == "EqDomain"]
    out["aligned_approved_with_1000_plans"] = {
        "records": rate([is_wrong(r) for r in kept if r["replay_aligned_1000"] == "EqDomain"],
                        range(sum(r["replay_aligned_1000"] == "EqDomain" for r in kept)),
                        [r["records"] for r in kept if r["replay_aligned_1000"] == "EqDomain"])}
    bad = [r for r in ok if is_wrong(r)]
    passes = [np.mean([approved(w, 2, 100) for w in r["walks"]]) for r in bad]
    out["wrong_passed_by_walks"] = rate(passes, range(len(bad)), [r["records"] for r in bad])
    for name in ("strict", "aligned"):
        out[f"wrong_caught_by_{name}_metric"] = rate(
            [r[f"replay_{name}"] != "EqDomain" for r in bad],
            [(r["domain"], r["action"]) for r in bad], [r["records"] for r in bad])
        for key in ("truth_on_paper_problems", "transitions"):
            out[f"wrong_among_{name}_approved"][key] = counts(
                lambda r: r[key], lambda r: is_wrong(r) and r[f"replay_{name}"] == "EqDomain")
    for key in ("truth_on_paper_problems", "transitions"):
        out[f"wrong_by_{key}"] = counts(lambda r: r[key], is_wrong)
    out["wrong_passed_by_aligned_metric"] = rate(
        [r["replay_aligned"] == "EqDomain" for r in bad], range(len(bad)),
        [r["records"] for r in bad])
    out["text_difference_zero"] = {
        "wrong": counts(lambda r: str(r["action_dif"] == 0), is_wrong),
        "right": counts(lambda r: str(r["action_dif"] == 0), lambda r: not is_wrong(r))}
    kinds = Counter()
    for r in ok:
        if is_wrong(r):
            for m in r["mistakes"]:
                kinds[m] += r["records"]
    out["mistakes_in_wrong_records"] = dict(kinds.most_common())
    out["rejected_but_same"] = {
        "records": sum(r["records"] for r in rows
                       if r["label"] == "DifDomain" and r["truth"]["verdict"] == "same"),
        "of": sum(r["records"] for r in rows if r["label"] == "DifDomain")}
    out["label_agreement"] = {
        mode: dict(Counter(f"{r['label']} -> {'EqDomain' if r[key] == 'EqDomain' else 'DifDomain'}"
                           for r in rows for _ in range(r["records"])))
        for mode, key in (("released", "replay_released"), ("strict", "replay_strict"))}
    return out


def summarise_mutants(rows):
    bad = [r for r in rows if r["truth"]["verdict"] == "different"]
    cluster = [(r["domain"], r["action"]) for r in bad]
    metric = lambda r, p, k: approved([m[0] for m in r["metric"]], p, k)  # noqa: E731
    walk = lambda r, p, k: np.mean([approved(w, p, k) for w in r["walks"]])  # noqa: E731
    out = {"mutants": len(rows), "really_different": len(bad),
           "metric": rate([metric(r, 2, 100) for r in bad], cluster),
           "walks": rate([walk(r, 2, 100) for r in bad], cluster), "by_kind": {}, "by_domain": {},
           # Same resampled actions for both tests, so this is a paired difference.
           "metric_minus_walks": rate([metric(r, 2, 100) - walk(r, 2, 100) for r in bad], cluster),
           "curve": {}}
    for field in ("kind", "domain"):
        groups = defaultdict(list)
        for r, c in zip(bad, cluster):
            groups[r[field]].append((r, c))
        for name, pairs in sorted(groups.items()):
            some, cl = zip(*pairs)
            out[f"by_{field}"][name] = {"metric": rate([metric(r, 2, 100) for r in some], cl),
                                        "walks": rate([walk(r, 2, 100) for r in some], cl)}
    for p in range(1, 6):
        for k in PLAN_BUDGETS:
            out["curve"][f"{p} problems, {k} plans"] = {
                "metric": rate([metric(r, p, k) for r in bad], cluster),
                "walks": rate([walk(r, p, k) for r in bad], cluster)}
    out["metric_1000"] = rate([metric(r, 2, 100) and r["label_1000"] == "EqDomain" for r in bad],
                              cluster)
    out["approved_plans_differ_on_own_problems"] = dict(Counter(
        r["plans_differ_on_own_problems"] for r in bad if metric(r, 2, 100)))
    return out


def show(r):
    if r is None:  # possible with a small --limit
        return "no cases"
    return (f"{100 * r['rate']:5.1f}% [{100 * r['low']:.1f}, {100 * r['high']:.1f}]"
            f"  ({r['hits']:.0f}/{r['n']:.0f})")


def parallel(pool, work, jobs, label):
    started, out = time.time(), []
    for i, row in enumerate(pool.imap(work, jobs, chunksize=4), 1):
        out.append(row)
        if i % 100 == 0 or i == len(jobs):
            print(f"  {label}: {i}/{len(jobs)}  {time.time() - started:.0f}s", flush=True)
    return out


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--limit", type=int, help="pilot: only the first N jobs of each part")
    args = parser.parse_args()
    started = time.time()
    setup()
    groups = defaultdict(list)
    for row in data.released():
        groups[distinct_key(row)].append(row)
    released_jobs = list(groups.items())[: args.limit]
    mutant_jobs = [(name, *m) for name, (text, _) in REFS.items()
                   for m in mutants(parse_domain(text))][: args.limit]
    print(f"{len(released_jobs)} distinct released outputs, {len(mutant_jobs)} mutants")
    with Pool(args.workers, initializer=setup) as pool:
        released = parallel(pool, audit_released, released_jobs, "released outputs")
        mutated = parallel(pool, audit_mutant, mutant_jobs, "mutants")
    summary = {"released": summarise_released(released), "mutants": summarise_mutants(mutated),
               "seconds": round(time.time() - started)}
    folder = RESULTS if args.limit is None else data.ROOT.parent / "pilot"
    folder.mkdir(exist_ok=True)
    for name, content in (("released", released), ("mutants", mutated)):
        lines = ",\n".join(json.dumps(r) for r in content)
        (folder / f"{name}.json").write_text(f"[\n{lines}\n]\n")
    (folder / "summary.json").write_text(json.dumps(summary, indent=1) + "\n")
    s, m = summary["released"], summary["mutants"]
    print("\nReleased outputs labelled equivalent")
    print("  wrong, any parameter order   ", show(s["wrong_any_order"]["records"]))
    print("  wrong after fixing the bug   ", show(s["wrong_among_strict_approved"]["records"]))
    print("Single-edit mutants approved      metric / random walks")
    for name, r in m["by_kind"].items():
        print(f"  {name:22s}", show(r["metric"]), " / ", show(r["walks"]))
    print(f"  {'all':22s}", show(m["metric"]), " / ", show(m["walks"]))
    print(f"{summary['seconds']} s")
    if args.limit is None:
        plot.main()


if __name__ == "__main__":
    main()
