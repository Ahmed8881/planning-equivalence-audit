"""Small hand-written instances, three per reference domain.

They are kept tiny so that every reachable state can be enumerated. Two rules
shaped them: at least two objects of every type an action uses (so that mixing
objects up is visible), and start states a real problem could have.
Goals are only used by the experiment that gives the metric more problems.
"""


def _problem(domain, number, objects, init, goal):
    return (f"(define (problem {domain}-small{number}) (:domain {domain}) "
            f"(:objects {objects}) (:init {init}) (:goal (and {goal})))")


_RAW = {
    "blocks": [
        ("a b c - block",
         "(ontable a) (ontable b) (on c a) (clear c) (clear b) (handempty)",
         "(on a b) (on b c)"),
        ("a b c - block",
         "(ontable a) (on b a) (on c b) (clear c) (handempty)",
         "(on a c) (ontable b)"),
        ("a b c d - block",
         "(ontable a) (on b a) (clear b) (ontable c) (holding d) (clear c)",
         "(on d c) (on a d)"),
    ],
    "depot": [
        ("d0 - depot s0 - distributor t0 - truck p0 p1 - pallet c0 - crate h0 h1 - hoist",
         "(at p0 d0) (at p1 s0) (at t0 s0) (at h0 d0) (at h1 s0) (available h0) (available h1)"
         " (at c0 d0) (on c0 p0) (clear c0) (clear p1)",
         "(on c0 p1)"),
        ("d0 - depot s0 - distributor t0 - truck p0 p1 - pallet c0 c1 - crate h0 h1 - hoist",
         "(at p0 d0) (at p1 s0) (at t0 d0) (at h0 d0) (at h1 s0) (available h0) (available h1)"
         " (at c0 d0) (on c0 p0) (at c1 d0) (on c1 c0) (clear c1) (clear p1)",
         "(on c0 p1)"),
        ("d0 - depot s0 - distributor t0 t1 - truck p0 p1 - pallet c0 - crate h0 h1 - hoist",
         "(at p0 d0) (at p1 s0) (at t0 d0) (at t1 s0) (at h0 d0) (at h1 s0) (available h0)"
         " (lifting h1 c0) (clear p0) (clear p1)",
         "(on c0 p0)"),
    ],
    "gripper-typed": [
        ("ra rb - room b1 b2 - ball",
         "(at-robby ra) (free left) (free right) (at b1 ra) (at b2 ra)",
         "(at b1 rb) (at b2 rb)"),
        ("ra rb rc - room b1 b2 - ball",
         "(at-robby rb) (free left) (free right) (at b1 ra) (at b2 rc)",
         "(at b1 rc) (at b2 ra)"),
        ("ra rb - room b1 b2 b3 - ball",
         "(at-robby ra) (carry b1 left) (free right) (at b2 ra) (at b3 rb)",
         "(at b1 rb) (at b2 rb) (at b3 ra)"),
    ],
    "heavy-pack": [
        ("i1 i2 i3 - item",
         "(box-empty) (unpacked i1) (unpacked i2) (unpacked i3)"
         " (heavier i1 i2) (heavier i1 i3) (heavier i2 i3)",
         "(packed i1) (packed i2) (packed i3)"),
        ("i1 i2 i3 i4 - item",
         "(box-empty) (unpacked i1) (unpacked i2) (unpacked i3) (unpacked i4)"
         " (heavier i1 i2) (heavier i1 i3) (heavier i1 i4) (heavier i2 i4) (heavier i3 i4)",
         "(packed i1) (packed i2) (packed i4)"),
        ("i1 i2 i3 - item",
         "(packed i1) (nothing-above i1) (unpacked i2) (unpacked i3)"
         " (heavier i1 i2) (heavier i1 i3) (heavier i3 i2)",
         "(packed i2) (packed i3)"),
    ],
    "hiking": [
        ("a b c d - location",
         "(at a) (adjacent a b) (adjacent b a) (adjacent b c) (adjacent c b) (adjacent c d)"
         " (adjacent d c) (adjacent a d) (adjacent d a) (ishill b) (iswater d)"
         " (ontrail a b) (ontrail b c)",
         "(at c)"),
        ("a b c d e - location",
         "(at a) (adjacent a b) (adjacent b a) (adjacent b c) (adjacent c b) (adjacent c d)"
         " (adjacent d c) (adjacent d e) (adjacent e d) (adjacent a e) (adjacent e a)"
         " (ishill c) (ishill d) (iswater e) (ontrail a b) (ontrail b c) (ontrail c d)",
         "(at d)"),
        ("a b c d - location",
         "(at b) (adjacent a b) (adjacent b a) (adjacent b c) (adjacent c b) (adjacent c d)"
         " (adjacent d c) (ishill a) (ishill c) (ontrail b c) (ontrail c d)",
         "(at d)"),
    ],
    "logistics": [
        ("p1 - package t1 t2 - truck a1 - airplane ap1 ap2 - airport l1 l2 - location c1 c2 - city",
         "(in-city ap1 c1) (in-city l1 c1) (in-city ap2 c2) (in-city l2 c2)"
         " (at t1 l1) (at t2 ap2) (at a1 ap2) (at p1 l1)",
         "(at p1 l2)"),
        ("p1 p2 - package t1 - truck a1 - airplane ap1 ap2 - airport l1 - location c1 c2 - city",
         "(in-city ap1 c1) (in-city l1 c1) (in-city ap2 c2)"
         " (at t1 ap1) (at a1 ap1) (at p1 l1) (at p2 ap2)",
         "(at p1 ap2) (at p2 l1)"),
        ("p1 - package t1 t2 - truck a1 a2 - airplane ap1 ap2 - airport l1 - location c1 c2 - city",
         "(in-city ap1 c1) (in-city l1 c1) (in-city ap2 c2)"
         " (at t1 l1) (at t2 ap1) (at a1 ap1) (at a2 ap2) (in p1 a2)",
         "(at p1 l1)"),
    ],
    "miconic": [
        ("f1 f2 f3 - floor p1 p2 - passenger",
         "(above f1 f2) (above f1 f3) (above f2 f3) (lift-at f1)"
         " (origin p1 f2) (destin p1 f3) (origin p2 f3) (destin p2 f1)",
         "(served p1) (served p2)"),
        ("f1 f2 f3 f4 - floor p1 p2 - passenger",
         "(above f1 f2) (above f1 f3) (above f1 f4) (above f2 f3) (above f2 f4) (above f3 f4)"
         " (lift-at f3) (origin p1 f1) (destin p1 f4) (origin p2 f1) (destin p2 f2)",
         "(served p1) (served p2)"),
        ("f1 f2 f3 - floor p1 p2 - passenger",
         "(above f1 f2) (above f1 f3) (above f2 f3) (lift-at f2)"
         " (origin p1 f2) (destin p1 f1) (boarded p2) (origin p2 f1) (destin p2 f3)",
         "(served p1) (served p2)"),
    ],
    "track-building": [
        ("a b c - location",
         "(agent-at a) (train-at a) (forward a b) (forward b c)",
         "(train-at c)"),
        ("a b c d - location",
         "(agent-at d) (train-at a) (has-track b) (forward a b) (forward b c) (forward b d)",
         "(train-at d)"),
        ("a b c - location",
         "(agent-at b) (train-at a) (has-track a) (forward a b) (forward b a) (forward b c)",
         "(train-at c)"),
    ],
    "trapnewspapers": [
        ("h a b - location n1 n2 - paper",
         "(at h) (ishomebase h) (safe h) (safe a) (unpacked n1) (unpacked n2)"
         " (wantspaper a) (wantspaper b)",
         "(satisfied a) (satisfied b)"),
        ("h a b c - location n1 n2 - paper",
         "(at a) (ishomebase h) (safe h) (safe a) (safe b) (unpacked n1) (carrying n2)"
         " (wantspaper b)",
         "(satisfied b)"),
        ("h a b - location n1 n2 n3 - paper",
         "(at h) (ishomebase h) (safe h) (safe a) (safe b) (unpacked n1) (unpacked n2)"
         " (unpacked n3) (wantspaper a) (wantspaper b)",
         "(satisfied a) (satisfied b)"),
    ],
}

SMALL = {domain: [_problem(domain, i + 1, *row) for i, row in enumerate(rows)]
         for domain, rows in _RAW.items()}
