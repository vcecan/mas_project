"""Runs 3 seeds x 3 strategies x 3 processor counts and writes report/report.html.

Run from the repo root:  uv run python report/make_report.py
"""
import base64
import io
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

from mas_project.dataset import load_documents
from mas_project.model import LoadBalancingModel

OUT = Path(__file__).parent / "report.html"
SEEDS = [1, 7, 21]
PROCESSORS = [3, 6, 10]
TASKS = 40
STRATEGIES = {"random": ("no balancing", "#257de0"), "cfp": ("balancing", "#f47230"),
              "cfp_helpers": ("balancing + helpers", "#00b894")}


def run(docs, n, seed, strategy):
    model = LoadBalancingModel(n_processors=n, n_tasks=TASKS, seed=seed, strategy=strategy, documents=docs)
    peak = 0
    while model.running and model.steps < 500:
        model.step()
        peak = max(peak, *(p.queued_ops / p.limit * 100 for p in model.processors))
    workers = [*model.processors, *model.helpers]
    done = sorted(t.id for w in workers for t in w.done)
    return {"n": n, "seed": seed, "strategy": strategy, "steps": model.steps, "helpers": len(model.helpers),
            "moved": model.dispatcher.redistributed_ops, "helped": model.dispatcher.helper_ops, "peak": peak,
            "ok": done == [t.id for t in model.workload]}


def picture(results, key, ylabel, line=None):
    fig, axes = plt.subplots(1, 3, figsize=(11, 3.4), sharey=True)
    for ax, n in zip(axes, PROCESSORS):
        for i, (s, (label, color)) in enumerate(STRATEGIES.items()):
            values = [next(r[key] for r in results if (r["n"], r["seed"], r["strategy"]) == (n, seed, s)) for seed in SEEDS]
            bars = ax.bar([x + (i - 1) * 0.27 for x in range(3)], values, width=0.25, color=color, label=label)
            ax.bar_label(bars, fmt="%.0f", padding=1, fontsize=8)
        if line:
            ax.axhline(line, color="#555", lw=1, ls="--")
        ax.set_title(f"{n} processors")
        ax.set_xticks(range(3), [f"seed {s}" for s in SEEDS])
        ax.spines[["top", "right"]].set_visible(False)
    axes[0].set_ylabel(ylabel)
    fig.legend(*axes[0].get_legend_handles_labels(), loc="upper center", ncols=3, frameon=False)
    fig.tight_layout(rect=(0, 0, 1, 0.93))
    return to_img(fig)


def helper_picture(results):
    fig, axes = plt.subplots(1, 3, figsize=(11, 3.4), sharey=True)
    for ax, n in zip(axes, PROCESSORS):
        rows = [next(r for r in results if (r["n"], r["seed"], r["strategy"]) == (n, s, "cfp_helpers")) for s in SEEDS]
        moved, helped = [r["moved"] for r in rows], [r["helped"] for r in rows]
        ax.bar(range(3), moved, width=0.5, color="#f47230", edgecolor="white", label="to other processors")
        ax.bar(range(3), helped, width=0.5, bottom=moved, color="#00b894", edgecolor="white", label="to helpers")
        for x, r in enumerate(rows):
            ax.text(x, r["moved"] + r["helped"] + 2, f"{r['helpers']} helpers", ha="center", fontsize=8)
        ax.set_title(f"{n} processors")
        ax.set_xticks(range(3), [f"seed {s}" for s in SEEDS])
        ax.spines[["top", "right"]].set_visible(False)
    axes[0].set_ylabel("operations moved")
    fig.legend(*axes[0].get_legend_handles_labels(), loc="upper center", ncols=2, frameon=False)
    fig.tight_layout(rect=(0, 0, 1, 0.93))
    return to_img(fig)


def to_img(fig):
    buffer = io.BytesIO()
    fig.savefig(buffer, dpi=150)
    plt.close(fig)
    return f'<img src="data:image/png;base64,{base64.b64encode(buffer.getvalue()).decode()}">'


def main():
    docs = load_documents()
    results = [run(docs, n, seed, s) for n in PROCESSORS for seed in SEEDS for s in STRATEGIES]
    rows = "".join(f"<tr><td>{r['n']}<td>{r['seed']}<td>{STRATEGIES[r['strategy']][0]}<td>{r['steps']}<td>{r['peak']:.0f}%"
                   f"<td>{r['moved']}<td>{r['helpers']}<td>{'yes' if r['ok'] else 'NO'}</tr>" for r in results)
    OUT.write_text(f"""<!doctype html><meta charset="utf-8"><meta name="viewport" content="width=device-width">
<title>Load balancing results</title><style>body{{font:15px/1.5 Arial,sans-serif;max-width:1000px;margin:auto;padding:24px;color:#19212d}}
img{{width:100%}}table{{border-collapse:collapse;width:100%;font-size:13px}}th,td{{border-bottom:1px solid #ccc;padding:3px 8px;text-align:right}}
th:nth-child(3),td:nth-child(3){{text-align:left}}h2,tr{{break-after:avoid}}section{{break-inside:avoid}}</style>
<h1>Load balancing results</h1>
<p>{TASKS} tasks in every run. 3 seeds, 3 methods, 3 processor counts: {len(results)} runs.
Tasks done exactly once in {sum(r['ok'] for r in results)} of {len(results)} runs.</p>
<section><h2>1. How long does it take?</h2><p>Fewer steps is better.</p>{picture(results, "steps", "steps")}</section>
<section><h2>2. Does anyone get too much work?</h2><p>Biggest queue left at the end of a step, as % of that processor's limit. Above the 100% line means too much work.</p>{picture(results, "peak", "% of limit", 100)}</section>
<section><h2>3. Where does the extra work go?</h2><p>Only with balancing + helpers.</p>{helper_picture(results)}</section>
<section><h2>All runs</h2><table><tr><th>processors<th>seed<th>method<th>steps<th>biggest queue<th>op moved to processors<th>helpers<th>all done once</tr>{rows}</table></section>""", encoding="utf-8")
    for r in results:
        print(r)


if __name__ == "__main__":
    main()
