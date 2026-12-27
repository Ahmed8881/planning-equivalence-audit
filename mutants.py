"""All single edits of an action: drop or add one precondition, add effect or delete effect."""
import itertools

from pddl import is_subtype

SLOTS = {"precondition": "pre", "add effect": "add", "delete effect": "dele"}


def possible_atoms(domain, action):
    """Every positive atom that fits the action's own parameters by type."""
    for name, slot_types in domain.predicates.items():
        pools = [[v for v, t in action.params if is_subtype(domain.types, t, wanted)]
                 for wanted in slot_types]
        for args in itertools.product(*pools):
            yield (name,) + args


def mutants(domain):
    """Yield (kind of edit, edited atom, changed action)."""
    for action in domain.actions.values():
        for label, field in SLOTS.items():
            present = getattr(action, field)
            for atom in sorted(present):
                yield f"drop {label}", atom, action._replace(**{field: present - {atom}})
            for atom in sorted(set(possible_atoms(domain, action)) - present):
                # Skip contradictions: requiring p and not p, or adding and deleting p.
                clash = {"pre": action.neg, "add": action.dele, "dele": action.add}[field]
                if atom not in clash:
                    yield f"add {label}", atom, action._replace(**{field: present | {atom}})
