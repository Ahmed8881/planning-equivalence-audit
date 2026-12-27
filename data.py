"""Download IBM's released data (pinned commit) and load what the audit needs."""
import json
import re
import urllib.request
from pathlib import Path

from instances import SMALL
from pddl import parse_domain

COMMIT = "31b920d32f9457d3c5152fe727eb7a32664e8973"
BASE = f"https://raw.githubusercontent.com/IBM/NL2PDDL/{COMMIT}/"
ROOT = Path(__file__).parent / "downloads" / "NL2PDDL"
RESULTS = "data/results/Greedy-All.json"
PDDL = "data/pddlData/pddl-problems/"
DOMAINS = ["blocks", "depot", "gripper", "heavypack", "hiking", "logistics", "miconic",
           "trackbuilding", "trapnewspapers"]


def fetch(path):
    target = ROOT / path
    if not target.exists():
        target.parent.mkdir(parents=True, exist_ok=True)
        print("downloading", path, flush=True)
        part = target.with_suffix(".part")
        urllib.request.urlretrieve(BASE + path, part)
        part.replace(target)
    return target.read_text(encoding="utf-8")


def references():
    """domain name -> (domain text, [five problem texts]): the paper's two, then ours."""
    out = {}
    for name in DOMAINS:
        text = fetch(f"{PDDL}{name}.pddl")
        prefix = "instance-" if name == "blocks" else ""
        paper = [fetch(f"{PDDL}{name}/{prefix}{i}.pddl") for i in (1, 2)]
        domain = parse_domain(text)
        out[domain.name] = (text, paper + SMALL[domain.name])
    return out


def released():
    """Every released output that carries a verdict from the metric."""
    rows = []
    for task in json.loads(fetch(RESULTS)):
        for r in task["results"]:
            if r["resultClass"] in ("EqDomain", "DifDomain"):
                rows.append({"domain": task["domain"].lower(), "action": task["action"].lower(),
                             "model": r["model"], "label": r["resultClass"],
                             "reason": r["errorSubclass"], "action_dif": r["actionDif"],
                             "text": re.sub(r"\s+", " ", r["newDomain"])})
    return rows
