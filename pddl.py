"""A small STRIPS+typing PDDL reader, grounder and simulator.

A state is a Python int used as a bitset over ground facts, so two domains
grounded with the same fact index can be compared state by state.
"""
import itertools
import re
from collections import namedtuple

Action = namedtuple("Action", "name params pre neg add dele")  # params: ((var, type), ...)
Domain = namedtuple("Domain", "name types constants predicates actions")
Problem = namedtuple("Problem", "name objects init goal")


class Unsupported(ValueError):
    pass


def read(text):
    """Parse one s-expression into nested lists of lower-case tokens."""
    tokens = re.findall(r"[()]|[^\s()]+", re.sub(r";[^\n]*", "", text).lower())
    stack = [[]]
    for token in tokens:
        if token == "(":
            stack.append([])
        elif token == ")":
            done = stack.pop()
            stack[-1].append(done)
        else:
            stack[-1].append(token)
    return stack[0][0]


def typed(tokens):
    """['a', 'b', '-', 't', 'c'] -> [('a', 't'), ('b', 't'), ('c', 'object')]"""
    out, waiting, i = [], [], 0
    while i < len(tokens):
        if tokens[i] == "-":
            if not isinstance(tokens[i + 1], str):
                raise Unsupported("either type")
            out += [(name, tokens[i + 1]) for name in waiting]
            waiting = []
            i += 2
        else:
            waiting.append(tokens[i])
            i += 1
    return out + [(name, "object") for name in waiting]


def literals(formula):
    """Return (positive atoms, negated atoms) of a conjunction of literals."""
    pos, neg = [], []
    if not formula:
        return pos, neg
    for part in formula[1:] if formula[0] == "and" else [formula]:
        if not part:
            continue
        target = pos
        if part[0] == "not":
            target, part = neg, part[1]
        if part[0] in ("and", "or", "forall", "exists", "when", "not", "imply", "="):
            raise Unsupported(part[0])
        target.append(tuple(part))
    return pos, neg


def parse_action(expr):
    fields = dict(zip(expr[2::2], expr[3::2]))
    pre, neg = literals(fields.get(":precondition", []))
    add, dele = literals(fields.get(":effect", []))
    return Action(expr[1], tuple(typed(fields[":parameters"])),
                  frozenset(pre), frozenset(neg), frozenset(add), frozenset(dele))


def parse_domain(text):
    expr = read(text)
    parts = {p[0]: p[1:] for p in expr[2:] if p[0] != ":action"}
    predicates = {p[0]: [t for _, t in typed(p[1:])] for p in parts[":predicates"]}
    actions = {p[1]: parse_action(p) for p in expr[2:] if p[0] == ":action"}
    return Domain(expr[1][1], dict(typed(parts.get(":types", []))),
                  typed(parts.get(":constants", [])), predicates, actions)


def parse_problem(text):
    expr = read(text)
    parts = {p[0]: p[1:] for p in expr[2:]}
    goal, neg = literals(parts[":goal"][0])
    if neg:
        raise Unsupported("negative goal")
    return Problem(expr[1][1], typed(parts[":objects"]),
                   frozenset(map(tuple, parts[":init"])), frozenset(goal))


def is_subtype(types, child, parent):
    seen = set()
    while child != parent:
        if parent == "object":
            return True
        if child not in types or child in seen:
            return False
        seen.add(child)
        child = types[child]
    return True


def ground_atom(atom, binding):
    return (atom[0],) + tuple(binding.get(term, term) for term in atom[1:])


class Task:
    """A domain grounded on one problem. Pass the same `facts` dict to share bits."""

    def __init__(self, domain, problem, facts=None):
        self.facts = {} if facts is None else facts
        self.objects = dict(domain.constants + problem.objects)
        self.domain = domain
        self.init = self.mask(problem.init)
        self.goal = self.mask(problem.goal)
        # Facts no action can change are decided now, which keeps the action list short.
        changing = {a[0] for act in domain.actions.values() for a in act.add | act.dele}
        self.ops = {}
        for action in domain.actions.values():
            pools = [[o for o, t in self.objects.items() if is_subtype(domain.types, t, ptype)]
                     for _, ptype in action.params]
            for args in itertools.product(*pools):
                op = self.ground(action, args)
                static_ok = (all(ground_atom(a, self.binding(action, args)) in problem.init
                                 for a in action.pre if a[0] not in changing)
                             and not any(ground_atom(a, self.binding(action, args)) in problem.init
                                         for a in action.neg if a[0] not in changing))
                if static_ok:
                    self.ops[(action.name,) + args] = op

    @staticmethod
    def binding(action, args):
        return {var: arg for (var, _), arg in zip(action.params, args)}

    def mask(self, atoms):
        bits = 0
        for atom in atoms:
            bits |= 1 << self.facts.setdefault(atom, len(self.facts))
        return bits

    def ground(self, action, args):
        b = self.binding(action, args)
        return tuple(self.mask(ground_atom(a, b) for a in atoms)
                     for atoms in (action.pre, action.neg, action.add, action.dele))

    def applicable(self, state):
        return [(name, op) for name, op in self.ops.items()
                if state & op[0] == op[0] and not state & op[1]]

    def successors(self, state):
        """Next state for each applicable step, leaving out steps that change nothing.

        A step such as "move from a to a" cannot matter in any plan, and the planner
        drops such steps too, so a domain is not called different because of them.
        """
        results = ((name, apply(state, op)) for name, op in self.applicable(state))
        return {name: result for name, result in results if result != state}

    def well_typed(self, step):
        """What VAL's type check asks: known action, right arity, right argument types."""
        action = self.domain.actions.get(step[0])
        return (action is not None and len(step) - 1 == len(action.params)
                and all(is_subtype(self.domain.types, self.objects[arg], ptype)
                        for arg, (_, ptype) in zip(step[1:], action.params)))

    def run(self, plan):
        """Return the state after `plan`, or None if some step cannot be applied."""
        state = self.init
        for step in plan:
            op = self.ops.get(step)
            if op is None or state & op[0] != op[0] or state & op[1]:
                return None
            state = apply(state, op)
        return state


def apply(state, op):
    return (state & ~op[3]) | op[2]  # delete first, then add


def action_text(a):
    def conj(pos, neg):
        atoms = [f"({' '.join(p)})" for p in sorted(pos)]
        atoms += [f"(not ({' '.join(p)}))" for p in sorted(neg)]
        return f"(and {' '.join(atoms)})"
    params = " ".join(f"{v} - {t}" for v, t in a.params)
    return (f"(:action {a.name} :parameters ({params}) "
            f":precondition {conj(a.pre, a.neg)} :effect {conj(a.add, a.dele)})")


def domain_text(domain):
    """Write a domain back out as PDDL so the planner can read it."""
    # Parents must exist; list each type with its parent.
    types = " ".join(f"{t} - {p}" for t, p in domain.types.items() if t != "object")
    constants = " ".join(f"{c} - {t}" for c, t in domain.constants)
    predicates = " ".join(
        "(" + " ".join([name] + [f"?a{i} - {t}" for i, t in enumerate(ts)]) + ")"
        for name, ts in domain.predicates.items())
    return (f"(define (domain {domain.name})\n(:requirements :strips :typing :negative-preconditions)\n"
            f"(:types {types})\n" + (f"(:constants {constants})\n" if constants else "")
            + f"(:predicates {predicates})\n"
            + "\n".join(action_text(a) for a in domain.actions.values()) + ")\n")
