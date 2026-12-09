"""Compares the four strategies and saves one graph.

Run from the repo root:  uv run python -m mas_project.experiments
"""
from pathlib import Path
from statistics import mean

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

from mas_project.dataset import load_documents
from mas_project.model import LoadBalancingModel

OUT = Path(__file__).parents[2] / "report" / "strategies.png"
STRATEGIES = {"random": "no balancing", "queue": "shared queue", "cfp": "balancing", "cfp_helpers": "balancing + helpers"}
COLORS = ["#257de0", "#34495e", "#f47230", "#00b894"]
TASKS = [30, 60, 100]
SEEDS = range(1, 31)


def steps_needed(**params) -> int:
    model = LoadBalancingModel(**params)
    while model.running and model.steps < 300:
        model.step()
    return model.steps


def main() -> None:
    docs = load_documents()
    fig, ax = plt.subplots(figsize=(8, 4.5))
    for i, (strategy, label) in enumerate(STRATEGIES.items()):
        means = [mean(steps_needed(seed=s, documents=docs, strategy=strategy, n_tasks=n) for s in SEEDS) for n in TASKS]
        print(strategy, [round(m, 1) for m in means])
        bars = ax.bar([x + (i - 1.5) * 0.2 for x in range(len(TASKS))], means, width=0.19, color=COLORS[i], label=label)
        ax.bar_label(bars, fmt="%.1f", padding=2)
    ax.set_xticks(range(len(TASKS)), [f"{n} tasks" for n in TASKS])
    ax.set_ylabel("steps until finished")
    ax.set_title(f"Average of {len(SEEDS)} runs (fewer steps is better)")
    ax.spines[["top", "right"]].set_visible(False)
    ax.legend(frameon=False)
    fig.tight_layout()
    OUT.parent.mkdir(exist_ok=True)
    fig.savefig(OUT, dpi=150)
    print(f"saved {OUT}")


if __name__ == "__main__":
    main()
