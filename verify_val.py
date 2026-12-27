"""Optional: build the real VAL validator and check its exit codes.

    pip install ziglang==0.17.1        (a C++ compiler that installs with pip)
    python verify_val.py

The released pipeline trusts VAL's exit code. This builds the VAL commit the
pipeline pins and records, on real plans, what VAL prints and what it returns.
It then compares the real binary with the Python validator used in run.py on a
sample of approved and rejected outputs, and asks VAL to confirm every counterexample found.
Needs results/released.json, so run run.py first.
"""
import json
import random
import subprocess
import sys
import tempfile
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import data
from equiv import with_action
from metric import CACHE, top_plans, valid
from pddl import (Task, atoms_well_typed, domain_text, parse_action, parse_domain, parse_problem,
                  read)

HERE = Path(__file__).parent
VAL_COMMIT = "3c7a1f330bdab0ba28a4762bb45c3f06c27fb6d4"
SOURCE = HERE / "downloads" / "VAL"
BUILD = HERE / "downloads" / "valbuild"
BINARY = BUILD / ("Validate.exe" if sys.platform == "win32" else "Validate")


def build(jobs=2):
    if BINARY.exists():
        return
    if not SOURCE.exists():
        subprocess.run(["git", "clone", "-q", "https://github.com/KCL-Planning/VAL",
                        str(SOURCE)], check=True)
        subprocess.run(["git", "-C", str(SOURCE), "checkout", "-q", VAL_COMMIT], check=True)
    BUILD.mkdir(exist_ok=True)
    lib = SOURCE / "libraries" / "VAL"
    listed = (SOURCE / "CMakeLists.txt").read_text().split("LIB_VAL_SOURCE_FILES", 1)[1]
    files = [lib / "src" / line.split("}/", 1)[1].strip(" )")
             for line in listed.split("add_library")[0].splitlines() if ".cpp" in line]
    files.append(SOURCE / "applications" / "Validate" / "src" / "main.cpp")
    compiler = [sys.executable, "-m", "ziglang", "c++", "-std=c++14", "-O1", "-w",
                "-fno-sanitize=undefined", "-fms-extensions", "-DYY_NO_UNISTD_H",
                f"-I{lib / 'include'}", f"-I{lib / 'include' / 'Parser'}"]

    def compile_one(path):
        target = BUILD / (path.stem + ".o")
        if not target.exists():
            subprocess.run([*compiler, "-c", str(path), "-o", str(target)], check=True)
            print("compiled", path.name, flush=True)
        return str(target)
    with ThreadPoolExecutor(jobs) as pool:
        objects = list(pool.map(compile_one, files))
    subprocess.run([*compiler, *objects, "-o", str(BINARY)], check=True)


def run_val(domain, problem_text, plan, raw=False):
    with tempfile.TemporaryDirectory(dir=CACHE) as tmp:
        for name, text in (("domain.pddl", domain), ("problem.pddl", problem_text),
                           ("plan.txt", "".join(f"({' '.join(s)})\n" for s in plan))):
            Path(tmp, name).write_text(text)
        done = subprocess.run([str(BINARY), "domain.pddl", "problem.pddl", "plan.txt"],
                              cwd=tmp, capture_output=True, text=True, timeout=60)
    said = done.stdout
    if raw:
        return done.returncode, said
    said = ("Plan valid" if "Plan valid" in said
            else "Bad plan description" if "Bad plan description" in said
            else "Plan invalid or failed")
    return done.returncode, said


def confirms(row, refs):
    """Does VAL agree that this row's trace separates the two domains?"""
    ref_text, problem_texts = refs[row["domain"]]
    changed = with_action(parse_domain(ref_text), parse_action(read(row["aligned"])))
    truth = row["truth"]
    problem = next(p for p in problem_texts if parse_problem(p).name == truth["problem"])
    plan = [tuple(step.split()) for step in truth["trace"]]
    if truth["reason"].startswith("different result"):
        fact, side = truth["reason"].split(": ", 1)[1].split(", ")[0].split(" only in ")
        problem = problem[:problem.lower().index("(:goal")] + f"(:goal (and ({fact}))))"
        wanted = "Plan valid"
    else:
        side = truth["reason"].rsplit(" ", 1)[1]
        wanted = "Plan executed successfully"
    works = {name: wanted in run_val(text, problem, plan, raw=True)[1]
             for name, text in (("reference", ref_text), ("candidate", domain_text(changed)))}
    return works[side] and sum(works.values()) == 1


def main(sample=150):
    build()
    refs = data.references()
    text, problems = refs["miconic"]
    good = top_plans(text, problems[0])[0]
    swapped = [(s[0], s[2], s[1]) if s[0] == "board" else s for s in good]
    illegal = [s for s in good if s[0] not in ("up", "down")]
    demo = {name: dict(zip(("exit_code", "message"), run_val(text, problems[0], plan)))
            for name, plan in (("valid plan", good), ("board arguments swapped", swapped),
                               ("lift never moves", illegal))}
    print(json.dumps(demo, indent=1))

    graded = {label: {r["text"]: r for r in data.released() if r["label"] == label}
              for label in ("EqDomain", "DifDomain")}
    picks = [row for rows in graded.values()  # rejected ones too: they give invalid plans
             for row in random.Random(0).sample([rows[t] for t in sorted(rows)], sample)]
    seen, disagreements = Counter(), []
    for i, row in enumerate(picks):
        cand_text = row["text"]
        ref_text, problem_texts = refs[row["domain"]]
        for p in problem_texts[:2]:
            plans = top_plans(cand_text, p), top_plans(ref_text, p)
            if None in plans:
                continue
            for against, plan in ((ref_text, plans[0][0]), (cand_text, plans[1][0])):
                code, said = run_val(against, p, plan)
                task = Task(parse_domain(against), parse_problem(p))
                # VAL refuses a domain whose atoms break the declared types, and so does metric.py
                readable = atoms_well_typed(task.domain)
                ours = readable and valid(task, plan, type_errors_pass=True)
                strict = readable and valid(task, plan, type_errors_pass=False)
                seen[f"exit {code}, {said}"] += 1
                if ours != (code == 0) or strict != (said == "Plan valid"):
                    disagreements.append([row["domain"], row["action"], code, said, ours, strict])
        if (i + 1) % 25 == 0:
            print(i + 1, dict(seen), len(disagreements), flush=True)
    wrong = [r for r in json.loads((HERE / "results" / "released.json").read_text())
             if r["label"] == "EqDomain" and r["truth"]["verdict"] == "different"]
    unconfirmed = [r["candidate"] for r in wrong if not confirms(r, refs)]
    out = {"val_commit": VAL_COMMIT, "demo": demo, "outputs_sampled": len(picks),
           "plans_checked": sum(seen.values()), "val_answers": dict(seen),
           "counterexamples_checked": len(wrong), "counterexamples_not_confirmed": unconfirmed,
           "disagreements_with_python_validator": disagreements}
    (HERE / "results" / "val_check.json").write_text(json.dumps(out, indent=1) + "\n")
    print(json.dumps(out, indent=1))


if __name__ == "__main__":
    main()
