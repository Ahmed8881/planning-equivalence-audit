"""Draw results/figure.png from results/summary.json."""
import json
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

RESULTS = Path(__file__).parent / "results"
INK, GREY, GRID = "#191919", "#666666", "#e4e4e4"
WORDS = {"add add effect": "extra add effect", "add delete effect": "extra delete effect",
         "add precondition": "extra precondition", "drop add effect": "missing add effect",
         "drop delete effect": "missing delete effect", "drop precondition": "missing precondition"}
BLUE, ORANGE = "#257de0", "#f47230"


def main():
    summary = json.loads((RESULTS / "summary.json").read_text())
    s, m = summary["released"], summary["mutants"]
    plt.rcParams.update({"font.size": 10, "text.color": INK, "axes.labelcolor": GREY,
                         "xtick.color": GREY, "ytick.color": INK, "axes.edgecolor": GRID})
    fig, (left, right) = plt.subplots(1, 2, figsize=(11, 4.3), width_ratios=[1.05, 1])

    bars = [("As released", s["wrong_any_order"]["records"]),
            ("Bug fixed: type errors\ncount as failures", s["wrong_among_strict_approved"]["records"]),
            ("Bug fixed, parameters\nput in order first", s["wrong_among_aligned_approved"]["records"])]
    for y, (_, r) in enumerate(bars):
        same = r["n"] - r["hits"]
        left.barh(y, same, color=BLUE, height=0.5, edgecolor="white", linewidth=2)
        left.barh(y, r["hits"], left=same, color=ORANGE, height=0.5, edgecolor="white", linewidth=2)
        left.text(r["n"] + 20, y, f"{100 * r['rate']:.0f}% behave\ndifferently", va="center")
    left.set_yticks(range(len(bars)), [name for name, _ in bars])
    left.invert_yaxis()
    left.set_xlim(0, bars[0][1]["n"] * 1.32)
    left.set_xlabel("released outputs approved by the test")
    left.set_title("LLM outputs labelled equivalent", loc="left", fontsize=11, pad=26)
    handles = [plt.Rectangle((0, 0), 1, 1, color=c) for c in (BLUE, ORANGE)]
    left.legend(handles, ["behaves the same", "behaves differently"], frameon=False, ncols=2,
                loc="lower left", bbox_to_anchor=(0, 0.99), borderaxespad=0, handlelength=1)

    kinds = sorted(m["by_kind"], key=lambda k: -m["by_kind"][k]["metric"]["rate"]) + ["all edits"]
    for y, kind in enumerate(kinds):
        pair = m if kind == "all edits" else m["by_kind"][kind]
        for name, color, shift in (("metric", BLUE, -0.14), ("walks", ORANGE, 0.14)):
            r = pair[name]
            right.plot([100 * r["low"], 100 * r["high"]], [y + shift] * 2, color=color, lw=2)
            right.plot(100 * r["rate"], y + shift, "o", color=color, ms=8, mec="white", mew=1.5,
                       label={"metric": "top-100-plans test", "walks": "random walks"}[name]
                       if y == 0 else None)
    right.set_yticks(range(len(kinds)),
                     [f"{WORDS.get(k, k)} ({(m if k == 'all edits' else m['by_kind'][k])['metric']['n']:.0f})"
                      for k in kinds])
    right.invert_yaxis()
    right.set_xlim(left=0)
    right.set_xlabel("wrong domains approved, % (95% interval)")
    right.set_title("Planted single mistakes, bug fixed", loc="left", fontsize=11, pad=26)
    right.legend(frameon=False, ncols=2, loc="lower left", bbox_to_anchor=(0, 0.99),
                 borderaxespad=0, handlelength=1)
    for ax in (left, right):
        ax.spines[["top", "right", "left"]].set_visible(False)
        ax.tick_params(length=0)
        ax.grid(axis="x", color=GRID, lw=0.8)
        ax.set_axisbelow(True)
    fig.tight_layout(w_pad=3)
    fig.savefig(RESULTS / "figure.png", dpi=160)


if __name__ == "__main__":
    main()
