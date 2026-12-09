"""Compares the 4 methods (performance) and how they grow with the system (scalability); writes report/report.html.

Run from the repo root:  uv run python report/make_report.py
"""
import base64
import io
import math
import time
from pathlib import Path
from statistics import mean

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

from mas_project.dataset import load_documents
from mas_project.model import LoadBalancingModel

OUT = Path(__file__).parent / "report.html"
SEEDS = [1, 7, 21]
STRATEGIES = {"random": ("no balancing", "#257de0"), "queue": ("shared queue", "#34495e"),
              "cfp": ("balancing", "#f47230"), "cfp_helpers": ("balancing + helpers", "#00b894")}
# performance: 40 tasks, 3 system sizes
PERF_PROCESSORS = [3, 6, 10]
PERF_TASKS = 40
# scalability: grow one thing at a time
SCALE_PROCESSORS = [3, 6, 12, 25, 50]   # with SCALE_FIXED_TASKS tasks
SCALE_FIXED_TASKS = 250
SCALE_TASKS = [40, 100, 250, 500]       # with SCALE_FIXED_PROCESSORS processors
SCALE_FIXED_PROCESSORS = 6


def run(docs, n, tasks, seed, strategy):
    model = LoadBalancingModel(n_processors=n, n_tasks=tasks, seed=seed, strategy=strategy, documents=docs)
    peak = 0
    start = time.perf_counter()
    while model.running and model.steps < 1000:
        model.step()
        peak = max(peak, *(p.queued_ops / p.limit * 100 for p in model.processors))
    seconds = time.perf_counter() - start
    workers = [*model.processors, *model.helpers]
    done = sorted(t.id for w in workers for t in w.done)
    total_ops = sum(t.cost for t in model.workload)
    capacity = sum(p.capacity for p in model.processors)
    processor_ops = sum(t.cost for p in model.processors for t in p.done)
    return {"n": n, "tasks": tasks, "seed": seed, "strategy": strategy, "steps": model.steps,
            "ideal": math.ceil(total_ops / capacity),               # all processors busy every step
            "use": processor_ops / (capacity * model.steps) * 100,  # % of processor time spent working
            "peak": peak, "messages": model.mailbox.sent, "helpers": len(model.helpers),
            "moved": model.dispatcher.redistributed_ops, "helped": model.dispatcher.helper_ops,
            "ms": seconds * 1000, "ok": done == [t.id for t in model.workload]}


def pick(results, **where):
    return [r for r in results if all(r[k] == v for k, v in where.items())]


def bars(results, key, ylabel, line=None, fmt="%.0f"):
    """One panel per system size, one bar per method, mean of the seeds."""
    fig, axes = plt.subplots(1, len(PERF_PROCESSORS), figsize=(11, 3.4), sharey=True)
    for ax, n in zip(axes, PERF_PROCESSORS):
        for i, (s, (label, color)) in enumerate(STRATEGIES.items()):
            value = mean(r[key] for r in pick(results, n=n, strategy=s))
            b = ax.bar(i, value, width=0.7, color=color, label=label)
            ax.bar_label(b, fmt=fmt, padding=2, fontsize=9)
        if line == "ideal":
            ideal = mean(r["ideal"] for r in pick(results, n=n, strategy="random"))
            ax.axhline(ideal, color="#555", lw=1, ls="--")
            ax.text(3.45, ideal, "ideal", va="bottom", ha="right", fontsize=8, color="#555")
        elif line:
            ax.axhline(line, color="#555", lw=1, ls="--")
        ax.set_title(f"{n} processors", pad=12)
        ax.set_xticks([])
        ax.spines[["top", "right"]].set_visible(False)
    axes[0].set_ylabel(ylabel)
    fig.legend(*axes[0].get_legend_handles_labels(), loc="upper center", ncols=4, frameon=False)
    fig.tight_layout(rect=(0, 0, 1, 0.91))
    return to_img(fig)


def lines(results, x_key, xs, fixed, xlabel):
    """Steps, messages and helpers as the system grows; mean of the seeds."""
    fig, axes = plt.subplots(1, 3, figsize=(11, 3.4))
    for ax, (key, title) in zip(axes, [("steps", "steps until finished"), ("messages", "messages sent"),
                                       ("helpers", "helpers created")]):
        for s, (label, color) in STRATEGIES.items():
            ys = [mean(r[key] for r in pick(results, strategy=s, **{x_key: x}, **fixed)) for x in xs]
            ax.plot(xs, ys, color=color, lw=2, marker="o", ms=5, label=label)
        if key == "steps":
            ideal = [mean(r["ideal"] for r in pick(results, strategy="random", **{x_key: x}, **fixed)) for x in xs]
            ax.plot(xs, ideal, color="#555", lw=1, ls="--", label="ideal")
        ax.set_title(title)
        ax.set_xlabel(xlabel)
        ax.set_xticks(xs)
        ax.grid(axis="y", color="#e3e6ea")
        ax.spines[["top", "right"]].set_visible(False)
    fig.legend(*axes[0].get_legend_handles_labels(), loc="upper center", ncols=5, frameon=False)
    fig.tight_layout(rect=(0, 0, 1, 0.9))
    return to_img(fig)


def where_extra_goes(results):
    fig, ax = plt.subplots(figsize=(6, 3.2))
    rows = [pick(results, n=n, strategy="cfp_helpers") for n in PERF_PROCESSORS]
    moved = [mean(r["moved"] for r in rs) for rs in rows]
    helped = [mean(r["helped"] for r in rs) for rs in rows]
    x = range(len(PERF_PROCESSORS))
    ax.bar(x, moved, width=0.5, color="#f47230", edgecolor="white", label="to other processors")
    ax.bar(x, helped, width=0.5, bottom=moved, color="#00b894", edgecolor="white", label="to helpers")
    for i, rs in enumerate(rows):
        ax.text(i, moved[i] + helped[i] + 2, f"{mean(r['helpers'] for r in rs):.1f} helpers", ha="center", fontsize=8)
    ax.set_xticks(x, [f"{n} processors" for n in PERF_PROCESSORS])
    ax.set_ylabel("operations moved")
    ax.spines[["top", "right"]].set_visible(False)
    ax.legend(frameon=False, fontsize=8)
    fig.tight_layout()
    return to_img(fig, 'class="half"')


def to_img(fig, attrs=""):
    buffer = io.BytesIO()
    fig.savefig(buffer, dpi=150)
    plt.close(fig)
    return f'<img {attrs} src="data:image/png;base64,{base64.b64encode(buffer.getvalue()).decode()}">'


def table(results):
    head = ("<tr><th>processors<th>tasks<th>method<th>steps<th>ideal<th>processor use<th>biggest queue"
            "<th>messages<th>helpers<th>time (ms)<th>done once</tr>")
    groups = sorted({(r["n"], r["tasks"], r["strategy"]) for r in results},
                    key=lambda g: (g[1], g[0], list(STRATEGIES).index(g[2])))
    rows = ""
    for n, tasks, s in groups:
        rs = pick(results, n=n, tasks=tasks, strategy=s)
        m = {k: mean(r[k] for r in rs) for k in ("steps", "ideal", "use", "peak", "messages", "helpers", "ms")}
        rows += (f"<tr><td>{n}<td>{tasks}<td>{STRATEGIES[s][0]}<td>{m['steps']:.1f}<td>{m['ideal']:.1f}<td>{m['use']:.0f}%"
                 f"<td>{m['peak']:.0f}%<td>{m['messages']:.0f}<td>{m['helpers']:.1f}<td>{m['ms']:.0f}"
                 f"<td>{'yes' if all(r['ok'] for r in rs) else 'NO'}</tr>")
    return f"<table>{head}{rows}</table>"


def main():
    docs = load_documents()
    configs = {(n, PERF_TASKS) for n in PERF_PROCESSORS}
    configs |= {(n, SCALE_FIXED_TASKS) for n in SCALE_PROCESSORS}
    configs |= {(SCALE_FIXED_PROCESSORS, t) for t in SCALE_TASKS}
    results = [run(docs, n, t, seed, s) for n, t in sorted(configs) for seed in SEEDS for s in STRATEGIES]
    perf = pick(results, tasks=PERF_TASKS)

    OUT.write_text(f"""<!doctype html><meta charset="utf-8"><meta name="viewport" content="width=device-width">
<title>Load balancing results</title><style>body{{font:15px/1.5 Arial,sans-serif;max-width:1000px;margin:auto;padding:24px;color:#19212d}}
img{{width:100%}}img.half{{width:60%}}table{{border-collapse:collapse;width:100%;font-size:12px}}th,td{{border-bottom:1px solid #ccc;padding:2px 6px;text-align:right;white-space:nowrap}}
th:nth-child(3),td:nth-child(3){{text-align:left}}h2,tr{{break-after:avoid}}section{{break-inside:avoid}}ul{{margin-top:0}}</style>
<h1>Load balancing results</h1>
<p>Four methods are compared. Every value is the mean of 3 seeds ({", ".join(map(str, SEEDS))}).
{len(results)} runs in total; every task was done exactly once in {sum(r['ok'] for r in results)} of {len(results)}.</p>
<ul>
<li><b>no balancing</b>: the Distributor's random split is kept; extra work just waits.</li>
<li><b>shared queue</b>: no Dispatcher and no messages; all tasks sit in one queue and every processor takes the next task when it has room.</li>
<li><b>balancing</b>: overloaded processors tell the Dispatcher, which moves the extra work to processors with spare room (Contract Net).</li>
<li><b>balancing + helpers</b>: like balancing, and whatever no processor can take goes to new HelperAgents.</li>
</ul>
<h2>What we see</h2>
<ul>
<li><b>An overloaded processor is not blocked, only late.</b> It keeps working at its own speed, so it does all its tasks,
but it needs more steps than its limit allows (limit = what it can finish in 3 steps).
Example (no balancing, seed 7): a processor with 4 op/step and a limit of 12 op gets 41 op at the start, so it needs about 11 steps instead of 3.
Meanwhile the processors that got little work finish early and wait, and the run ends only when the slowest one is done.
This is why no balancing takes the most steps and keeps processors busy only 31–71% of the time.</li>
<li><b>Shared queue</b> is the fastest method without extra agents: it ends 1–2 steps after the ideal, keeps processors 60–97% busy and needs no messages.
It never overloads anyone, because a processor only takes what fits.</li>
<li><b>Balancing</b> removes the overloads and saves steps when some processors still have spare room (40 tasks: no queue above 100%).
When every processor is full (few processors or many tasks), nobody can answer the CFP, so it behaves exactly like no balancing
(same steps, queues up to 30× the limit).</li>
<li><b>Balancing + helpers</b> always ends in about 6–8 steps, even with 500 tasks, but only because it adds new agents:
282 helpers for 500 tasks on 6 processors. It buys speed with extra resources, so it is not directly comparable with the others.</li>
<li><b>Scalability:</b> messages grow with the number of processors (the Dispatcher sends one CFP to each free processor)
and, with helpers, with the number of tasks. All of it passes through one Dispatcher, which is the bottleneck of the design.
The shared queue has a similar single point (the queue itself), but no messages.</li>
</ul>

<h1>1. Performance</h1>
<p>{PERF_TASKS} tasks, with 3, 6 and 10 processors.</p>
<section><h2>1.1 How long does it take?</h2><p>Steps until every task is done; fewer is better.
The dashed line is the ideal: total work divided by the total speed of the processors, as if none ever waited.
Helpers can beat it because they add speed.</p>{bars(perf, "steps", "steps", "ideal")}</section>
<section><h2>1.2 How busy are the processors?</h2><p>Share of the processors' time spent working (work done ÷ (speed × steps)). Higher means less idle time.</p>
{bars(perf, "use", "% of time working")}</section>
<section><h2>1.3 Does anyone get too much work?</h2><p>Biggest queue at the end of a step, as % of that processor's limit. Above the 100% line means too much work.</p>
{bars(perf, "peak", "% of limit", 100)}</section>
<section><h2>1.4 How much talking does it need?</h2><p>Messages sent between agents during the whole run.</p>
{bars(perf, "messages", "messages")}</section>
<section><h2>1.5 Where does the extra work go?</h2><p>Only with balancing + helpers.</p>
{where_extra_goes(perf)}</section>

<h1>2. Scalability</h1>
<section><h2>2.1 More processors</h2><p>{SCALE_FIXED_TASKS} tasks, with {", ".join(map(str, SCALE_PROCESSORS))} processors. No balancing (blue) and balancing (orange) almost overlap; the lines at 0 overlap too.</p>
{lines(results, "n", SCALE_PROCESSORS, {"tasks": SCALE_FIXED_TASKS}, "processors")}</section>
<section><h2>2.2 More tasks</h2><p>{SCALE_FIXED_PROCESSORS} processors, with {", ".join(map(str, SCALE_TASKS))} tasks. No balancing (blue) is hidden under balancing (orange): with 6 full processors nobody can take extra work.
The shared queue (dark) is on the ideal line.</p>
{lines(results, "tasks", SCALE_TASKS, {"n": SCALE_FIXED_PROCESSORS}, "tasks")}</section>

<h2>All results</h2><p>Mean of the 3 seeds. Time is the real running time, including the real encryption, matrix and statistics work.</p>
{table(results)}""", encoding="utf-8")
    print(f"{len(results)} runs, all tasks done once: {all(r['ok'] for r in results)}; saved {OUT}")
    for n, t in sorted({(r["n"], r["tasks"]) for r in results}, key=lambda g: (g[1], g[0])):
        print(f"{n:>3} proc {t:>3} tasks  ideal {mean(r['ideal'] for r in pick(results, n=n, tasks=t)):5.1f}  " + "  ".join(
            f"{s}: {mean(r['steps'] for r in rs):.1f} st/{mean(r['use'] for r in rs):.0f}%/{mean(r['messages'] for r in rs):.0f} msg/"
            f"{mean(r['helpers'] for r in rs):.0f} h" for s in STRATEGIES for rs in [pick(results, n=n, tasks=t, strategy=s)]))


if __name__ == "__main__":
    main()
