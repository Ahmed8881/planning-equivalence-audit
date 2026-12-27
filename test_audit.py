"""Tests for the logic the conclusions rest on. Run: python -m pytest -q"""
import pytest

import metric
import run
from equiv import (check, check_any_order, compare, plan_difference, same_transitions,
                   with_action)
from instances import SMALL
from pddl import (Task, atoms_well_typed, domain_text, is_subtype, parse_action, parse_domain, parse_problem, read)

LIFT = """(define (domain miconic) (:requirements :strips :typing)
 (:types passenger - object floor - object)
 (:predicates (origin ?p - passenger ?f - floor) (destin ?p - passenger ?f - floor)
  (above ?a - floor ?b - floor) (boarded ?p - passenger) (served ?p - passenger)
  (lift-at ?f - floor))
 (:action board :parameters (?f - floor ?p - passenger)
  :precondition (and (lift-at ?f) (origin ?p ?f)) :effect (and (boarded ?p)))
 (:action depart :parameters (?f - floor ?p - passenger)
  :precondition (and (lift-at ?f) (destin ?p ?f) (boarded ?p))
  :effect (and (not (boarded ?p)) (served ?p)))
 (:action up :parameters (?f1 - floor ?f2 - floor)
  :precondition (and (lift-at ?f1) (above ?f1 ?f2))
  :effect (and (lift-at ?f2) (not (lift-at ?f1)))))"""
REF = parse_domain(LIFT)
TEXTS = SMALL["miconic"]
PROBLEMS = [parse_problem(t) for t in TEXTS]


def act(text):
    return parse_action(read(text))


# The kind of output the released data labels as equivalent.
TELEPORT = act("(:action board :parameters (?p - passenger ?f - floor) :precondition (and"
               " (origin ?p ?f) (not (boarded ?p))) :effect (and (boarded ?p) (lift-at ?f)))")
REORDERED = act("(:action board :parameters (?p - passenger ?f - floor) :precondition (and"
                " (lift-at ?f) (origin ?p ?f)) :effect (and (boarded ?p)))")


def test_simulator_deletes_before_adding_and_checks_preconditions():
    task = Task(REF, PROBLEMS[0])
    assert task.run([("up", "f1", "f2"), ("board", "f2", "p1")]) is not None
    assert task.run([("board", "f2", "p1")]) is None
    same = with_action(REF, act("(:action up :parameters (?f1 - floor ?f2 - floor) :precondition"
                                " (lift-at ?f1) :effect (and (lift-at ?f1) (not (lift-at ?f1))))"))
    task = Task(same, PROBLEMS[0])
    assert task.run([("up", "f1", "f2")]) == task.init


def test_type_hierarchy():
    types = {"truck": "vehicle", "vehicle": "object"}
    assert is_subtype(types, "truck", "vehicle") and is_subtype(types, "truck", "object")
    assert not is_subtype(types, "vehicle", "truck")


def test_domain_text_round_trips():
    assert parse_domain(domain_text(REF)).actions == REF.actions


def test_checker_accepts_identical_and_harmless_change():
    assert check(REF, REF, PROBLEMS)["verdict"] == "same"
    harmless = act("(:action depart :parameters (?f - floor ?p - passenger) :precondition (and"
                   " (lift-at ?f) (destin ?p ?f) (boarded ?p)) :effect (and (not (boarded ?p))"
                   " (served ?p) (lift-at ?f)))")
    assert check(REF, with_action(REF, harmless), PROBLEMS)["verdict"] == "same"


def test_counterexample_is_shortest_and_real():
    verdict, trace, _ = compare(REF, with_action(REF, act(
        "(:action depart :parameters (?f - floor ?p - passenger) :precondition (and"
        " (lift-at ?f) (boarded ?p)) :effect (and (not (boarded ?p)) (served ?p)))")), PROBLEMS[0])
    assert verdict == "different" and trace == [
        ("up", "f1", "f2"), ("board", "f2", "p1"), ("depart", "f2", "p1")]
    assert Task(REF, PROBLEMS[0]).run(trace) is None


def test_checker_reports_cap_instead_of_claiming_equivalence():
    # Dropping (boarded ?p) shows only after moving here, so one state is not enough.
    late = act("(:action depart :parameters (?f - floor ?p - passenger) :precondition (and"
               " (lift-at ?f) (destin ?p ?f)) :effect (and (not (boarded ?p)) (served ?p)))")
    assert compare(REF, with_action(REF, late), PROBLEMS[1], cap=1)[0] == "capped"
    assert compare(REF, with_action(REF, late), PROBLEMS[1])[0] == "different"


def test_parameter_order_alone_is_forgiven_but_a_real_error_is_not():
    assert check(REF, with_action(REF, REORDERED), PROBLEMS)["verdict"] == "different"
    assert check_any_order(REF, REORDERED, PROBLEMS)[0]["verdict"] == "same"
    result, _ = check_any_order(REF, TELEPORT, PROBLEMS)
    assert result["verdict"] == "different"


def test_steps_that_change_nothing_do_not_count_as_a_difference():
    # The reference lets a passenger board twice, which has no effect.
    once = act("(:action board :parameters (?f - floor ?p - passenger) :precondition (and"
               " (lift-at ?f) (origin ?p ?f) (not (boarded ?p))) :effect (and (boarded ?p)))")
    assert check(REF, with_action(REF, once), PROBLEMS)["verdict"] == "same"


def test_plan_difference_can_be_smaller_than_state_difference():
    assert plan_difference(REF, with_action(REF, TELEPORT), PROBLEMS[0])[0] == "different"
    # (above ?f ?f) is a wrong fact, but it only enables "up f f", which changes nothing.
    marks = act("(:action board :parameters (?f - floor ?p - passenger) :precondition (and"
                " (lift-at ?f) (origin ?p ?f)) :effect (and (boarded ?p) (above ?f ?f)))")
    marked = with_action(REF, marks)
    assert compare(REF, marked, PROBLEMS[0])[0] == "different"
    assert plan_difference(REF, marked, PROBLEMS[0])[0] == "same"


def test_plan_difference_accepts_steps_that_change_nothing_in_one_domain():
    # Boarding twice is idle in the reference and marks a floor in the candidate. Any plan
    # that does so solves the problem in both domains, so there is no plan difference.
    marks = act("(:action board :parameters (?f - floor ?p - passenger) :precondition (and"
                " (lift-at ?f) (origin ?p ?f)) :effect (and (boarded ?p) (above ?f ?f)))")
    start = parse_problem(TEXTS[0].replace("(:init", "(:init (lift-at f2) (boarded p1)"))
    assert Task(REF, start).run([("board", "f2", "p1")]) == Task(REF, start).init
    assert plan_difference(REF, with_action(REF, marks), start)[0] == "same"


def test_same_transitions_ignores_step_names_only():
    board = REF.actions["board"]
    twice = with_action(REF, board._replace(name="board-again"))
    assert check(REF, twice, PROBLEMS)["verdict"] == "different"
    assert same_transitions(REF, twice, PROBLEMS) == "same"
    assert same_transitions(REF, with_action(REF, TELEPORT), PROBLEMS) == "different"


def test_exit_code_behaviour_hides_type_errors_only():
    task = Task(REF, PROBLEMS[0])
    swapped, illegal = [("board", "p1", "f2")], [("board", "f2", "p1")]
    assert metric.valid(task, swapped, type_errors_pass=True)
    assert not metric.valid(task, swapped, type_errors_pass=False)
    assert not metric.valid(task, illegal, type_errors_pass=True)


def test_rejection_point(monkeypatch):
    good = [("up", "f1", "f2")]
    bad = [("up", "f2", "f1")]
    goal = TEXTS[0].replace("(served p1) (served p2)", "(lift-at f2)")
    plans = {"ref": [good, good, good], "cand": [good, good, bad]}
    monkeypatch.setattr(metric, "top_plans", lambda d, p, k: plans[d[-4:].strip()][:k])
    monkeypatch.setattr(metric, "parse_domain", lambda text: REF)
    metric.task_for.cache_clear()
    assert metric.metric_rejects_at(" ref", "cand", goal) == (3, "NewToOriginal")
    plans["cand"] = [good]
    assert metric.metric_rejects_at(" ref", "cand", goal) == (2, "PlanCount")
    plans["cand"] = plans["ref"]
    assert metric.metric_rejects_at(" ref", "cand", goal)[0] is None


def test_changed_action_is_found_even_if_the_model_answered_about_another_action(monkeypatch):
    monkeypatch.setitem(run.REFS, "miconic", (LIFT, TEXTS))
    row = {"domain": "miconic", "action": "depart", "text": domain_text(with_action(REF, TELEPORT))}
    assert run.changed_action(row).name == "board"


def test_atom_types_are_checked():
    assert atoms_well_typed(REF)
    assert not atoms_well_typed(with_action(REF, act(
        "(:action up :parameters (?f1 - floor ?f2 - passenger) :precondition (lift-at ?f2)"
        " :effect (lift-at ?f1))")))


def test_walks_find_an_obvious_error_and_pass_identical_domains():
    wrong = domain_text(with_action(REF, TELEPORT))
    assert metric.walks_reject_at(LIFT, wrong, TEXTS[0]) is not None
    assert metric.walks_reject_at(LIFT, LIFT, TEXTS[0]) is None


@pytest.mark.parametrize("domain", sorted(SMALL))
def test_small_instances_parse(domain):
    assert len({parse_problem(t).name for t in SMALL[domain]}) == 3
