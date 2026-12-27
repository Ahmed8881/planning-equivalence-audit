"""Heuristic Domain Equivalence, as described by Oswald et al. (2024).

For each problem: ask K* for the best 100 plans in each domain, require the same
number of plans, and check that every plan of one domain is valid in the other.

`type_errors_pass=True` reproduces the released pipeline. It decides validity
from the exit code of the VAL validator, and VAL exits with 0 (success) when a
plan step has arguments of the wrong type: it prints "Bad plan description!" but
does not count it as an error. So plans that were never checked look valid.
"""
import hashlib
import importlib.util
import json
import os
import random
import subprocess
import sys
import tempfile
from functools import lru_cache
from pathlib import Path

from pddl import Task, atoms_well_typed, parse_domain, parse_problem

CACHE = Path(__file__).parent / "downloads" / "plan_cache"


def top_plans(domain_text, problem_text, k=100):
    """Best k plans from K*, as tuples of steps; None if the planner finds none."""
    key = hashlib.sha256(f"{k}\n{domain_text}\n{problem_text}".encode()).hexdigest()[:32]
    cached = CACHE / f"{key}.json"
    if not cached.exists():
        CACHE.mkdir(parents=True, exist_ok=True)
        partial = CACHE / f"{key}.{os.getpid()}.part"
        partial.write_text(json.dumps(_run_kstar(domain_text, problem_text, k)))
        try:
            partial.replace(cached)  # another worker may be asking for the same plans
        except PermissionError:  # Windows: that worker has just written and opened it
            partial.unlink()
    plans = json.loads(cached.read_text())
    return None if plans is None else [[tuple(s.split()) for s in plan] for plan in plans]


def _run_kstar(domain_text, problem_text, k):
    """Same planner, version and search settings as the released code.

    The planner's own driver cannot apply a time limit on Windows, so the two
    stages (translate, search) are started here and the time limit is ours
    (120 s instead of 30 s, to allow for a slower machine).
    """
    root = Path(importlib.util.find_spec("kstar_planner").origin).parent
    search = next((root / "builds" / "release" / "bin").glob("downward*"))
    with tempfile.TemporaryDirectory(dir=CACHE) as tmp:
        Path(tmp, "domain.pddl").write_text(domain_text)
        Path(tmp, "problem.pddl").write_text(problem_text)
        done = subprocess.run([sys.executable, str(search.parent / "translate" / "translate.py"),
                               "domain.pddl", "problem.pddl"], cwd=tmp, capture_output=True, text=True)
        if done.returncode in (30, 31):  # malformed PDDL
            return None
        if done.returncode:
            raise RuntimeError(f"translator exit {done.returncode}: {done.stdout[-500:]}")
        with open(Path(tmp, "output.sas")) as sas:
            try:
                done = subprocess.run(
                    [str(search), "--search",
                     f"kstar(lmcut(),k={k},dump_plan_files=false,json_file_to_dump=plans.json)"],
                    cwd=tmp, stdin=sas, capture_output=True, text=True, timeout=120)
            except subprocess.TimeoutExpired:
                return None
        if done.returncode in (12, 34):  # no plan, unsupported precondition
            return None
        if done.returncode:
            raise RuntimeError(f"K* exit {done.returncode}: {done.stdout[-500:]}{done.stderr[-500:]}")
        return [p["actions"] for p in json.loads(Path(tmp, "plans.json").read_text())["plans"]]


@lru_cache(maxsize=16)
def task_for(domain_text, problem_text):
    return Task(parse_domain(domain_text), parse_problem(problem_text))


def valid(task, plan, type_errors_pass):
    if not all(task.well_typed(step) for step in plan):
        return type_errors_pass
    state = task.run(plan)
    return state is not None and state & task.goal == task.goal


def metric_rejects_at(ref_text, cand_text, problem_text, k=100, type_errors_pass=False):
    """Smallest number of plans at which the metric rejects on one problem.

    Returns (n, reason), or (None, "EqDomain") if it still approves with k plans.
    Knowing n gives the verdict for every smaller plan budget as well.
    """
    cand_plans = top_plans(cand_text, problem_text, k)
    if cand_plans is None:
        return 1, "NoPlan"
    ref_plans = top_plans(ref_text, problem_text, k)
    ref, cand = task_for(ref_text, problem_text), task_for(cand_text, problem_text)
    failures = []
    if len(ref_plans) != len(cand_plans):
        failures.append((min(len(ref_plans), len(cand_plans)) + 1, "PlanCount"))
    if not atoms_well_typed(cand.domain):  # VAL refuses the domain itself, with an error code
        failures.append((1, "OriginalToNew"))
    for task, plans, reason in ((ref, cand_plans, "NewToOriginal"),
                                (cand, ref_plans, "OriginalToNew")):
        for i, plan in enumerate(plans):
            if not valid(task, plan, type_errors_pass):
                failures.append((i + 1, reason))
                break
    return min(failures) if failures else (None, "EqDomain")


def walks_reject_at(ref_text, cand_text, problem_text, walks=100, seed=0, longest=10):
    """Random-walk testing with the same number of sequence checks as the metric.

    Walk i is drawn in one domain (length uniform on 1..longest) and must be
    executable in the other, in both directions. Returns the smallest number of
    walks at which a difference shows, or None.
    """
    rng = random.Random(seed)
    ref, cand = task_for(ref_text, problem_text), task_for(cand_text, problem_text)
    for i in range(walks):
        for source, target in ((ref, cand), (cand, ref)):
            state, walk = source.init, []
            for _ in range(rng.randint(1, longest)):
                options = list(source.successors(state).items())
                if not options:
                    break
                step, state = rng.choice(options)
                walk.append(step)
            if target.run(walk) is None:
                return i + 1
    return None
