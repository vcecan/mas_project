"""Compares the 4 methods (performance), how they grow with the system (scalability) and how much the results
depend on the parameters (sensitivity analysis); writes report/load_balancing_report.html.

Run from the repo root:  uv run python report/make_report.py
"""
import base64
import re
import io
import math
import time
from pathlib import Path
from statistics import mean, stdev

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

from mas_project.dataset import load_documents
from mas_project.model import LoadBalancingModel

OUT = Path(__file__).parent / "load_balancing_report.html"
EXAMPLE = {"n": 6, "tasks": 40, "seed": 7, "strategy": "cfp_helpers"}  # the run worked through in section 0
SEEDS = list(range(1, 31))  # 30 runs per point: enough for a 95% confidence interval
STRATEGIES = {"random": ("no balancing", "#257de0"), "queue": ("shared queue", "#34495e"),
              "cfp": ("balancing", "#f47230"), "cfp_helpers": ("balancing + helpers", "#00b894"),
              "cfp_limited": ("balancing + limited helpers", "#8e44ad")}
# "cfp_limited" = cfp_helpers with limited_helpers=True (the checkbox in the web page)
# performance: 40 tasks, 3 system sizes
PERF_PROCESSORS = [3, 6, 10]
PERF_TASKS = 40
# scalability: grow one thing at a time
SCALE_PROCESSORS = [3, 6, 12, 25, 50]   # with SCALE_FIXED_TASKS tasks
SCALE_FIXED_TASKS = 250
SCALE_TASKS = [40, 100, 250, 500]       # with SCALE_FIXED_PROCESSORS processors
SCALE_FIXED_PROCESSORS = 6
# sensitivity analysis: change one parameter at a time around the defaults, 6 processors, 100 tasks
SENS_BASE = {"n_processors": 6, "n_tasks": 100}
SENS_PARAMS = {"repeat_cfp": [False, True], "cfp_timeout": [2, 3, 4], "deadline_steps": [2, 3, 4],
               "helper_ops": [8, 12, 16], "max_capacity": [6, 10, 14]}
SENS_STRATEGIES = ["cfp", "cfp_helpers"]



def ci(values):
    """Half-width of the 95% confidence interval of the mean (normal approximation)."""
    values = list(values)
    return 1.96 * stdev(values) / math.sqrt(len(values)) if len(values) > 1 else 0.0


def run(docs, n, tasks, seed, strategy, **params):
    if strategy == "cfp_limited":
        params = {**params, "limited_helpers": True}
    model = LoadBalancingModel(n_processors=n, n_tasks=tasks, seed=seed, documents=docs, **params,
                               strategy="cfp_helpers" if strategy == "cfp_limited" else strategy)
    peak = 0
    helper_steps = 0  # steps lived by helpers, summed: the extra resources a method uses
    start = time.perf_counter()
    while model.running and model.steps < 1000:
        model.step()
        peak = max(peak, *(p.queued_ops / p.limit * 100 for p in model.processors))
        helper_steps += sum(h in model.agents for h in model.helpers)
    seconds = time.perf_counter() - start
    workers = [*model.processors, *model.helpers]
    done = sorted(t.id for w in workers for t in w.done)
    total_ops = sum(t.cost for t in model.workload)
    capacity = sum(p.capacity for p in model.processors)
    processor_ops = sum(t.cost for p in model.processors for t in p.done)
    busy = [sum(t.cost for t in p.done) / p.capacity for p in model.processors]  # steps each processor worked
    return {"n": n, "tasks": tasks, "seed": seed, "strategy": strategy, "steps": model.steps,
            "ideal": math.ceil(total_ops / capacity),               # all processors busy every step
            "use": processor_ops / (capacity * model.steps) * 100,  # % of processor time spent working
            "peak": peak, "messages": model.messages, "helpers": len(model.helpers),
            "cost": n * model.steps + helper_steps,              # agent x steps: processors + helpers
            "imbalance": max(busy) / mean(busy),                 # 1 = every processor worked the same time
            "moved": model.dispatcher.redistributed_ops, "helped": model.dispatcher.helper_ops,
            "ms": seconds * 1000, "ok": done == [t.id for t in model.workload]}


def pick(results, **where):
    return [r for r in results if all(r[k] == v for k, v in where.items())]


def bars(results, key, ylabel, line=None, fmt="%.0f"):
    """One panel per system size, one bar per method, mean of the seeds."""
    fig, axes = plt.subplots(1, len(PERF_PROCESSORS), figsize=(11, 3.4), sharey=True)
    for ax, n in zip(axes, PERF_PROCESSORS):
        for i, (s, (label, color)) in enumerate(STRATEGIES.items()):
            values = [r[key] for r in pick(results, n=n, strategy=s)]
            b = ax.bar(i, mean(values), width=0.7, color=color, label=label, yerr=ci(values),
                       error_kw={"elinewidth": 1, "capsize": 3, "ecolor": "#555"})
            ax.bar_label(b, fmt=fmt, padding=2, fontsize=9)
        if line == "ideal":
            ideal = mean(r["ideal"] for r in pick(results, n=n, strategy="random"))
            ax.axhline(ideal, color="#555", lw=1, ls="--")
            ax.text(len(STRATEGIES) - 0.55, ideal, "ideal", va="bottom", ha="right", fontsize=8, color="#555")
        elif line:
            ax.axhline(line, color="#555", lw=1, ls="--")
        ax.set_title(f"{n} processors", pad=12)
        ax.set_xticks([])
        ax.spines[["top", "right"]].set_visible(False)
    axes[0].set_ylabel(ylabel)
    fig.legend(*axes[0].get_legend_handles_labels(), loc="upper center", ncols=5, frameon=False, fontsize=9)
    fig.tight_layout(rect=(0, 0, 1, 0.91))
    return to_img(fig)


def lines(results, x_key, xs, fixed, xlabel):
    """Steps, messages and cost (agent x steps) as the system grows; mean of the seeds with 95% CI."""
    fig, axes = plt.subplots(1, 3, figsize=(11, 3.4))
    for ax, (key, title) in zip(axes, [("steps", "steps until finished"), ("messages", "messages sent"),
                                       ("cost", "cost (agent × steps)")]):
        for s, (label, color) in STRATEGIES.items():
            groups = [[r[key] for r in pick(results, strategy=s, **{x_key: x}, **fixed)] for x in xs]
            ax.errorbar(xs, [mean(g) for g in groups], yerr=[ci(g) for g in groups], color=color, lw=2,
                        marker="o", ms=5, capsize=3, label=label)
        if key == "steps":
            ideal = [mean(r["ideal"] for r in pick(results, strategy="random", **{x_key: x}, **fixed)) for x in xs]
            ax.plot(xs, ideal, color="#555", lw=1, ls="--", label="ideal")
        ax.set_title(title)
        ax.set_xlabel(xlabel)
        ax.set_xticks(xs)
        ax.grid(axis="y", color="#e3e6ea")
        ax.spines[["top", "right"]].set_visible(False)
    fig.legend(*axes[0].get_legend_handles_labels(), loc="upper center", ncols=6, frameon=False, fontsize=8)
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
    head = ("<tr><th>processors<th>tasks<th>method<th>steps (±95% CI)<th>ideal<th>processor use<th>biggest queue"
            "<th>imbalance<th>messages<th>helpers<th>cost<th>time (ms)<th>done once</tr>")
    groups = sorted({(r["n"], r["tasks"], r["strategy"]) for r in results},
                    key=lambda g: (g[1], g[0], list(STRATEGIES).index(g[2])))
    rows = ""
    for n, tasks, s in groups:
        rs = pick(results, n=n, tasks=tasks, strategy=s)
        m = {k: mean(r[k] for r in rs) for k in ("steps", "ideal", "use", "peak", "imbalance", "messages", "helpers",
                                                 "cost", "ms")}
        rows += (f"<tr><td>{n}<td>{tasks}<td>{STRATEGIES[s][0]}<td>{m['steps']:.1f} ±{ci(r['steps'] for r in rs):.1f}"
                 f"<td>{m['ideal']:.1f}<td>{m['use']:.0f}%<td>{m['peak']:.0f}%<td>{m['imbalance']:.2f}"
                 f"<td>{m['messages']:.0f}<td>{m['helpers']:.1f}<td>{m['cost']:.0f}<td>{m['ms']:.0f}"
                 f"<td>{'yes' if all(r['ok'] for r in rs) else 'NO'}</tr>")
    return f"<table>{head}{rows}</table>"


def sensitivity(sens):
    head = "<tr><th>parameter<th>value<th>method<th>steps (±95% CI)<th>messages<th>helpers<th>cost<th>imbalance</tr>"
    rows = ""
    for k, vs in SENS_PARAMS.items():
        for v in vs:
            for s in SENS_STRATEGIES:
                rs = pick(sens, param=k, value=v, strategy=s)
                rows += (f"<tr><td>{k}<td>{v}<td style='text-align:left'>{STRATEGIES[s][0]}"
                         f"<td>{mean(r['steps'] for r in rs):.1f} ±{ci(r['steps'] for r in rs):.1f}"
                         f"<td>{mean(r['messages'] for r in rs):.0f}<td>{mean(r['helpers'] for r in rs):.1f}"
                         f"<td>{mean(r['cost'] for r in rs):.0f}<td>{mean(r['imbalance'] for r in rs):.2f}</tr>")
    return f"<table>{head}{rows}</table>"


def explain(docs, results):
    """Section 0: every metric with its formula, then worked through on one real run."""
    e = EXAMPLE
    model = LoadBalancingModel(n_processors=e["n"], n_tasks=e["tasks"], seed=e["seed"], strategy=e["strategy"], documents=docs)
    alive = {}                      # helper name -> steps it still existed at the end of
    peak = (0, None, None)          # (% of limit, processor, step)
    while model.running and model.steps < 1000:
        model.step()
        for h in model.helpers:
            if h in model.agents:
                alive[h.name] = alive.get(h.name, 0) + 1
        for p in model.processors:
            pct = p.queued_ops / p.limit * 100
            if pct > peak[0]:
                peak = (pct, p.name, model.steps)
    procs = model.processors
    total_ops = sum(t.cost for t in model.workload)
    capacity = sum(p.capacity for p in procs)
    ideal = math.ceil(total_ops / capacity)
    proc_ops = sum(t.cost for p in procs for t in p.done)
    busy = [ops_done / p.capacity for p in procs for ops_done in [sum(t.cost for t in p.done)]]
    helper_steps = sum(alive.values())
    steps = model.steps
    rows = "".join(f"<tr><td>{p.name}<td>{p.capacity}<td>{p.limit}<td>{sum(t.cost for t in p.done)}<td>{b:.2f}</tr>"
                   for p, b in zip(procs, busy))
    hrows = "".join(f"<tr><td>{h.name}<td>Processor {h.assists}<td>{sum(t.cost for t in h.done)}<td>{alive.get(h.name, 0)}</tr>"
                    for h in model.helpers)
    sample = [r["steps"] for r in pick(results, n=e["n"], tasks=e["tasks"], strategy=e["strategy"])]
    m, sd = mean(sample), stdev(sample)
    sample2 = [r["steps"] for r in pick(results, n=e["n"], tasks=e["tasks"], strategy="random")]
    m2, sd2 = mean(sample2), stdev(sample2)
    return f"""<h1>0. How every metric is computed</h1>
<p>All metrics are measured on one run (one seed). Every number in the charts and tables is the <b>mean of {len(SEEDS)} runs</b>
with seeds {SEEDS[0]}–{SEEDS[-1]}; this is why values such as 7.7 steps are fractional even though a single run always takes a whole number of steps.</p>
<table class="crit"><tr><th>Metric<th>Formula (one run)<th>Meaning</tr>
<tr><td>steps<td>the step at which the last task is finished (<code>model.steps</code> when <code>running</code> becomes False)<td>how long the system needs; lower is better</tr>
<tr><td>ideal<td>⌈ total ops ÷ Σ capacity of the processors ⌉<td>steps if no processor were ever idle and no messages were needed; a lower bound without helpers</tr>
<tr><td>processor use<td>ops done by processors ÷ (Σ capacity × steps) × 100%<td>share of the processors' time spent working</tr>
<tr><td>biggest queue<td>max over all steps and processors of (ops waiting in the queue ÷ limit) × 100%, read at the end of each step; limit = capacity × 3<td>above 100% = the processor holds more than it can finish in 3 steps</tr>
<tr><td>imbalance<td>busy<sub>i</sub> = ops done by processor i ÷ its capacity (steps it worked); imbalance = max(busy) ÷ mean(busy)<td>1.00 = every processor worked equally long; 2.00 = the busiest worked twice the average</tr>
<tr><td>messages<td>messages sent through the mailbox + 2 × pulls from the shared queue (request + reply)<td>communication cost</tr>
<tr><td>helpers<td>number of HelperAgents created<td>extra agents the method needed</tr>
<tr><td>cost<td>processors × steps + Σ<sub>helpers</sub> steps the helper existed at the end of<td>resources used, in agent × steps (one agent for one step = 1)</tr>
<tr><td>time (ms)<td>wall-clock time of the run, including the real encryption, matrix and statistics work<td>depends on the computer; only for comparison inside this report</tr>
<tr><td>done once<td>sorted ids of finished tasks == ids of the workload<td>check that no task was lost or done twice</tr>
</table>

<h2>0.1 The 95% confidence interval</h2>
<p>For the {len(SEEDS)} values x<sub>1</sub>…x<sub>n</sub> of a metric: mean x̄ = Σx<sub>i</sub> ÷ n, sample standard deviation
s = √(Σ(x<sub>i</sub> − x̄)² ÷ (n − 1)), and the interval is <b>x̄ ± 1.96 · s ÷ √n</b>
(normal approximation, reasonable for n = {len(SEEDS)}). If the intervals of two methods do not overlap, the difference is not due to chance.</p>
<p>Example, {e['n']} processors, {e['tasks']} tasks, steps of balancing + helpers over the {len(sample)} seeds:
{", ".join(map(str, sample))}.<br>
x̄ = {sum(sample)} ÷ {len(sample)} = {m:.2f}; s = {sd:.2f}; 1.96 × {sd:.2f} ÷ √{len(sample)} = {ci(sample):.2f}
→ <b>{m:.1f} ± {ci(sample):.1f}</b>. For no balancing: {m2:.1f} ± {ci(sample2):.1f} (s = {sd2:.2f}).
The intervals do not overlap, so helpers make the system faster in this configuration.</p>

<h2>0.2 Worked example: one run</h2>
<p>{e['n']} processors, {e['tasks']} tasks, seed {e['seed']}, balancing + helpers. Total work {total_ops} ops; capacities sum to {capacity} op/step.
The run ended after <b>{steps} steps</b>.</p>
<table><tr><th>Processor<th>capacity (op/step)<th>limit (op)<th>ops done<th>busy = ops ÷ capacity (steps)</tr>{rows}</table>
<ul>
<li><b>ideal</b> = ⌈{total_ops} ÷ {capacity}⌉ = ⌈{total_ops / capacity:.2f}⌉ = {ideal} steps.</li>
<li><b>processor use</b> = {proc_ops} ÷ ({capacity} × {steps}) = {proc_ops} ÷ {capacity * steps} = {proc_ops / (capacity * steps) * 100:.0f}%.
The other {total_ops - proc_ops} ops were done by helpers.</li>
<li><b>imbalance</b> = max(busy) ÷ mean(busy) = {max(busy):.2f} ÷ {mean(busy):.2f} = {max(busy) / mean(busy):.2f}.</li>
<li><b>biggest queue</b> = {peak[0]:.0f}% ({peak[1]}, end of step {peak[2]}).</li>
<li><b>messages</b> = {model.messages}; <b>helpers</b> = {len(model.helpers)}.</li>
<li><b>cost</b> = {e['n']} × {steps} + {helper_steps} = {e['n'] * steps + helper_steps} agent × steps, where {helper_steps} is the sum of the last column below
(a helper is counted for every step at whose end it still exists; it removes itself in the step it finishes).</li>
</ul>
<table><tr><th>Helper<th>helps<th>ops done<th>steps counted in cost</tr>{hrows}</table><p><b>Why {steps} steps and not the ideal {ideal}:</b> a message sent in step t is read in step t + 1, so the protocol itself takes time.
Step 1: the Distributor sends the tasks. Step 2: processors read them, keep what fits and send OVERLOAD. Step 3: the Dispatcher sends the CFP.
Step 4: processors answer. Step 5: the Dispatcher awards the extra work and creates helpers. Step 6: they start on it.
The ideal ignores this delay and the fact that tasks cannot be split between agents.</p>
"""


def main():
    docs = load_documents()
    configs = {(n, PERF_TASKS) for n in PERF_PROCESSORS}
    configs |= {(n, SCALE_FIXED_TASKS) for n in SCALE_PROCESSORS}
    configs |= {(SCALE_FIXED_PROCESSORS, t) for t in SCALE_TASKS}
    results = [run(docs, n, t, seed, s) for n, t in sorted(configs) for seed in SEEDS for s in STRATEGIES]
    perf = pick(results, tasks=PERF_TASKS)
    sens = [dict(r, param=k, value=v) for k, vs in SENS_PARAMS.items() for v in vs for s in SENS_STRATEGIES
            for r in [run(docs, SENS_BASE["n_processors"], SENS_BASE["n_tasks"], seed, s, **{k: v}) for seed in SEEDS]]


    def v(key, s, n=SCALE_FIXED_PROCESSORS, t=100):
        return mean(r[key] for r in pick(results, n=n, tasks=t, strategy=s))

    once = pick(sens, param="repeat_cfp", value=False, strategy="cfp")
    again = pick(sens, param="repeat_cfp", value=True, strategy="cfp")

    html = f"""<!doctype html><meta charset="utf-8"><meta name="viewport" content="width=device-width">
<title>Multi-agent load balancing</title><style>body{{font:15px/1.5 Arial,sans-serif;max-width:1000px;margin:auto;padding:24px;color:#19212d}}
img{{width:100%}}img.half{{width:60%}}table{{border-collapse:collapse;width:100%;font-size:12px}}th,td{{border-bottom:1px solid #ccc;padding:2px 6px;text-align:right;white-space:nowrap}}
th:nth-child(3),td:nth-child(3){{text-align:left}}table.crit td,table.crit th{{text-align:left;white-space:normal}}
h2,tr{{break-after:avoid}}section{{break-inside:avoid}}ul{{margin-top:0}}</style>
<h1>Multi-agent load balancing: results</h1>
<p>Five methods are compared. Every value is the mean of {len(SEEDS)} seeds; error bars and ± values are 95% confidence intervals.
{len(results) + len(sens)} runs in total; every task was done exactly once in {sum(r['ok'] for r in results + sens)} of {len(results) + len(sens)}.</p>
<ul>
<li><b>no balancing</b>: the Distributor's random split is kept; extra work just waits.</li>
<li><b>shared queue</b>: no Dispatcher; all tasks sit in one queue and every processor takes the next task when it has room.
In a distributed system every pull is a request and a reply, so each pull counts as 2 messages.</li>
<li><b>balancing</b>: overloaded processors tell the Dispatcher, which moves the extra work to processors with spare room (Contract Net).
If nobody has room, the overloaded processor keeps the work as a backlog. No helpers: this shows what the helpers add.</li>
<li><b>balancing + helpers</b>: <b>the method required by the assignment (Topic 5)</b> and the default of the program.
Like balancing, and whatever no processor can take goes to new HelperAgents
(also when some processors answered but their room was not enough).</li>
<li><b>balancing + limited helpers</b> (checkbox "Limited helpers" in the web page): like balancing + helpers, with two rules.
At most <b>10 helpers</b> may exist at the same time in the whole system,
and every helper works at <b>half the speed of the processor it helps</b> (rounded, at least 1 op/step).
What does not fit stays with the processor, which announces it again, so it goes to a helper as soon as one is free.</li>
</ul>
<p>Optional variant, not in the assignment and off by default (<code>repeat_cfp=True</code>): with <b>balancing</b>, a processor that got its work back as a backlog
announces it again, so the work moves when other processors become free. It appears only in the findings below and in section 3.</p>

<h2>What we see</h2>
<ul>
<li><b>An overloaded processor is not blocked, only late.</b> It keeps working at its own speed, but needs more steps than its limit allows
(limit = what it can finish in 3 steps). Without balancing, the run ends only when the slowest processor is done:
{v('steps', 'random'):.1f} steps for 100 tasks on 6 processors, imbalance {v('imbalance', 'random'):.2f}.</li>
<li><b>Shared queue</b> is the fastest method without extra agents ({v('steps', 'queue'):.1f} steps, imbalance {v('imbalance', 'queue'):.2f}),
because every processor takes work exactly when it has room. It is not free: counting each pull as a request and a reply,
it needs {v('messages', 'queue'):.0f} messages, more than balancing + helpers ({v('messages', 'cfp_helpers'):.0f}).</li>
<li><b>Balancing</b> without helpers needs {v('steps', 'cfp'):.1f} steps. With 100 tasks every processor is full at the start,
so nobody answers the CFP and it behaves like no balancing. This is exactly why the assignment adds HelperAgents. With the optional repeated CFP it would need
{mean(r['steps'] for r in again):.1f} ± {ci(r['steps'] for r in again):.1f} steps instead of {mean(r['steps'] for r in once):.1f} ± {ci(r['steps'] for r in once):.1f}.</li>
<li><b>Balancing + helpers</b> ends in about {v('steps', 'cfp_helpers'):.0f} steps, but only because it adds new agents:
{v('helpers', 'cfp_helpers'):.0f} helpers for 100 tasks on 6 processors. Its cost is {v('cost', 'cfp_helpers'):.0f} agent × steps,
against {v('cost', 'queue'):.0f} for the shared queue: it buys speed with extra resources.</li>
<li><b>Balancing + limited helpers</b> has at most 10 helpers at a time, each at half the speed of its processor: {v('helpers', 'cfp_limited'):.0f} helpers instead of {v('helpers', 'cfp_helpers'):.0f},
{v('steps', 'cfp_limited'):.1f} steps instead of {v('steps', 'cfp_helpers'):.1f}, cost {v('cost', 'cfp_limited'):.0f} instead of {v('cost', 'cfp_helpers'):.0f} agent × steps.</li>
<li><b>Scalability:</b> messages grow with the number of processors (one CFP to each free processor) and, with helpers, with the number of tasks.
All of it passes through one Dispatcher, the bottleneck and single point of failure of the design.
The shared queue has the same weakness in the queue itself.</li>
</ul>

{explain(docs, results)}

<h1>1. Performance</h1>
<p>{PERF_TASKS} tasks, with 3, 6 and 10 processors.</p>
<section><h2>1.1 How long does it take?</h2><p>Steps until every task is done; fewer is better.
The dashed line is the ideal: total work divided by the total speed of the processors, as if none ever waited.
Helpers can beat it because they add speed.</p>{bars(perf, "steps", "steps", "ideal")}</section>
<section><h2>1.2 How busy are the processors?</h2><p>Share of the processors' time spent working (work done ÷ (speed × steps)). Higher means less idle time.</p>
{bars(perf, "use", "% of time working")}</section>
<section><h2>1.3 Does anyone get too much work?</h2><p>Biggest queue at the end of a step, as % of that processor's limit. Above the 100% line means too much work.</p>
{bars(perf, "peak", "% of limit", 100)}</section>
<section><h2>1.4 How much talking does it need?</h2><p>Messages sent between agents during the whole run; for the shared queue, 2 per pull (request + reply).</p>
{bars(perf, "messages", "messages")}</section>
<section><h2>1.5 Where does the extra work go?</h2><p>Only with balancing + helpers.</p>
{where_extra_goes(perf)}</section>

<h1>2. Scalability</h1>
<section><h2>2.1 More processors</h2><p>{SCALE_FIXED_TASKS} tasks, with {", ".join(map(str, SCALE_PROCESSORS))} processors.</p>
{lines(results, "n", SCALE_PROCESSORS, {"tasks": SCALE_FIXED_TASKS}, "processors")}</section>
<section><h2>2.2 More tasks</h2><p>{SCALE_FIXED_PROCESSORS} processors, with {", ".join(map(str, SCALE_TASKS))} tasks.</p>
{lines(results, "tasks", SCALE_TASKS, {"n": SCALE_FIXED_PROCESSORS}, "tasks")}</section>

<h1>3. Sensitivity analysis</h1>
<p>{SENS_BASE["n_processors"]} processors, {SENS_BASE["n_tasks"]} tasks. One parameter changes at a time; the others keep their defaults
(repeat_cfp False, cfp_timeout 2, deadline_steps 3, helper_ops 8, capacities 3–10). If a 10–50% change leaves the result the same,
the conclusion does not depend on that value.</p>
{sensitivity(sens)}

<h2>All results</h2><p>Mean of the {len(SEEDS)} seeds. Time is the real running time, including the real encryption, matrix and statistics work.</p>
{table(results)}"""
    OUT.write_text(html, encoding="utf-8")
    every = results + sens
    print(f"{len(every)} runs, all tasks done once: {all(r['ok'] for r in every)}; saved {OUT}")
    for n, t in sorted({(r["n"], r["tasks"]) for r in results}, key=lambda g: (g[1], g[0])):
        print(f"{n:>3} proc {t:>3} tasks  ideal {mean(r['ideal'] for r in pick(results, n=n, tasks=t)):5.1f}  " + "  ".join(
            f"{s}: {mean(r['steps'] for r in rs):.1f} st/{mean(r['use'] for r in rs):.0f}%/{mean(r['messages'] for r in rs):.0f} msg/"
            f"{mean(r['helpers'] for r in rs):.0f} h" for s in STRATEGIES for rs in [pick(results, n=n, tasks=t, strategy=s)]))


if __name__ == "__main__":
    main()
