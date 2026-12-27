"""Exact comparison of two domains on one instance, and parameter alignment."""
import itertools
from collections import deque

from pddl import Action, Task


def compare(reference, candidate, problem, cap=50_000):
    """Walk every state both domains can reach together, breadth first.

    Returns (verdict, trace, reason). Verdicts:
      "same"       every reachable state has the same applicable actions and results
      "different"  trace is a shortest action sequence that shows a difference
      "capped"     no difference found before the state cap
    Both domains are deterministic and start in the same state, so as long as no
    difference has been seen both are in the same state and one state is enough.
    """
    facts = {}
    ref, cand = Task(reference, problem, facts), Task(candidate, problem, facts)
    if ref.ops == cand.ops:
        return "same", None, "identical ground actions"
    parent = {ref.init: None}
    queue = deque([ref.init])
    while queue:
        state = queue.popleft()
        a, b = ref.successors(state), cand.successors(state)
        if a != b:
            trace, s = [], state
            while parent[s]:
                s, step = parent[s]
                trace.append(step)
            trace.reverse()
            step, reason = describe_difference(ref, cand, state, a, b)
            return "different", trace + [step], reason
        for step, nxt in a.items():
            if nxt not in parent:
                if len(parent) >= cap:
                    return "capped", None, f"no difference in {cap} states"
                parent[nxt] = (state, step)
                queue.append(nxt)
    return "same", None, f"{len(parent)} states"


def describe_difference(ref, cand, state, a, b):
    """Pick one step that differs, preferring one the candidate should not allow."""
    step = min((s for s in a.keys() | b.keys() if a.get(s) != b.get(s)),
               key=lambda s: (s in a, s))
    in_ref, in_cand = ref.step(state, step), cand.step(state, step)
    if in_ref is None:
        return step, "allowed only in candidate"
    if in_cand is None:
        return step, "allowed only in reference"
    diff = in_ref ^ in_cand
    return step, "different result: " + ", ".join(
        f"{' '.join(fact)} only in {'candidate' if in_cand >> bit & 1 else 'reference'}"
        for fact, bit in ref.facts.items() if diff >> bit & 1)


def check(reference, candidate, problems, cap=50_000):
    """Compare on every problem; stop at the first difference."""
    capped = False
    for problem in problems:
        verdict, trace, reason = compare(reference, candidate, problem, cap)
        if verdict == "different":
            return {"verdict": "different", "problem": problem.name,
                    "trace": [" ".join(s) for s in trace], "reason": reason}
        capped |= verdict == "capped"
    return {"verdict": "same", "capped": capped}


def same_transitions(reference, candidate, problems, cap=50_000):
    """Do both domains lead from state to state in the same way, ignoring step names?

    Returns "same", "different" or "capped". Unloading a plane with `unload-truck` is a
    difference for `compare`, but not here if `unload-airplane` does the same thing.
    """
    capped = False
    for problem in problems:
        facts = {}
        ref, cand = Task(reference, problem, facts), Task(candidate, problem, facts)
        seen, queue = {ref.init}, deque([ref.init])
        while queue:
            state = queue.popleft()
            reached = set(ref.successors(state).values())
            if reached != set(cand.successors(state).values()):
                return "different"
            new = reached - seen
            if len(seen) + len(new) > cap:
                capped = True
                break
            seen |= new
            queue.extend(new)
    return "capped" if capped else "same"


def edit_distance(ref, cand):
    """Atoms and parameter types that differ, once variables are matched by position."""
    names = {v: f"?{i}" for i, (v, _) in enumerate(ref.params)}
    other = {v: f"?{i}" for i, (v, _) in enumerate(cand.params)}

    def rename(atoms, m):
        return {(a[0],) + tuple(m.get(t, t) for t in a[1:]) for a in atoms}
    return (sum(len(rename(x, names) ^ rename(y, other)) for x, y in zip(ref[2:], cand[2:]))
            + sum(x[1] != y[1] for x, y in zip(ref.params, cand.params)))


def reorderings(ref, cand):
    """Candidate with its parameter list in every order, closest to the reference first."""
    if len(ref.params) != len(cand.params):
        return [cand]
    options = [Action(cand.name, p, *cand[2:]) for p in itertools.permutations(cand.params)]
    return sorted(options, key=lambda a: (edit_distance(ref, a), a.params != cand.params))


def with_action(domain, action):
    return domain._replace(actions={**domain.actions, action.name: action})


def check_any_order(reference, action, problems, cap=50_000):
    """Judge a candidate action, forgiving it for listing parameters in another order.

    Returns (result, action in the order used). The result is "same" if any order
    matches the reference, otherwise the difference for the closest order.
    """
    first = None
    for option in reorderings(reference.actions[action.name], action):
        result = check(reference, with_action(reference, option), problems, cap)
        if result["verdict"] == "same":
            return result, option
        first = first or (result, option)
    return first


def plan_difference(reference, candidate, problem, cap=20_000):
    """Look for a shortest action sequence that solves `problem` in one domain only.

    This is the paper's own notion (do the two plan sets agree?) but over all
    plans, not the best 100. Tracks both states; None means "already failed here".
    Returns ("same" | "different" | "capped", plan, which side it solves).
    """
    facts = {}
    ref, cand = Task(reference, problem, facts), Task(candidate, problem, facts)
    if ref.ops == cand.ops:
        return "same", None, None
    start = (ref.init, cand.init)
    parent, queue, capped = {start: None}, deque([start]), False
    while queue:
        pair = queue.popleft()
        s, t = pair
        wins = (s is not None and s & ref.goal == ref.goal,
                t is not None and t & cand.goal == cand.goal)
        if wins[0] != wins[1]:
            trace, p = [], pair
            while parent[p]:
                p, step = parent[p]
                trace.append(step)
            return "different", trace[::-1], "reference" if wins[0] else "candidate"
        if capped:  # only finish checking what is already queued
            continue
        a = ref.successors(s) if s is not None else {}
        b = cand.successors(t) if t is not None else {}
        for step in sorted(a.keys() | b.keys()):
            # step(), not a.get(): a step that changes nothing in one domain still works there
            nxt = (None if s is None else ref.step(s, step),
                   None if t is None else cand.step(t, step))
            if nxt not in parent:
                if len(parent) >= cap:
                    capped = True
                    break
                parent[nxt] = (pair, step)
                queue.append(nxt)
    return ("capped" if capped else "same"), None, None
