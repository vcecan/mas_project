"""Web page of the simulation.

Run from the repo root:  uv run solara run src/mas_project/app.py
"""
import mimetypes

import solara
from matplotlib.figure import Figure
from mesa.visualization import SolaraViz
from mesa.visualization.utils import update_counter

from mas_project.model import LoadBalancingModel
from mas_project.tasks import MAX_TASK_COST, ops

# Windows may serve .mjs files as plain text; browsers then refuse to load them
mimetypes.add_type("application/javascript", ".mjs")


@solara.component
def Summary(model):
    update_counter.get()
    done = sum(len(w.done) for w in [*model.processors, *model.helpers])
    state = "running" if model.running else "finished"
    if model.distributor.assigned:
        start = ", ".join(f"{p.name}: {ops(model.distributor.assigned[p.unique_id])} op (limit {p.limit})"
                          for p in model.processors)
    else:
        start = "nothing yet"
    overload_reports = sum(1 for _, _, text in model.events if text.startswith("OVERLOADED"))
    over_limit = sum(p.queued_ops > p.limit for p in model.processors)
    busy = sum(not h.idle for h in model.helpers)
    solara.Markdown(f"**Step {model.steps}** ({state}): {done} of {len(model.workload)} tasks done  \n"
                    f"**Assigned at start:** {start}  \n"
                    f"**Overloaded processors (OVERLOAD sent):** {overload_reports}  \n"
                    f"**Processors over their limit now:** {over_limit}  \n"
                    f"**Queue:** {len(model.task_queue)} tasks ({ops(model.task_queue)} op)  \n"
                    f"**Helpers:** {busy} busy, {len(model.helpers) - busy} idle, {len(model.helpers)} of {model.max_helpers} used  \n"
                    f"**Messages sent:** {model.mailbox.sent}  \n"
                    f"**Distributor:** {model.distributor.status()}  \n"
                    f"**Dispatcher:** {model.dispatcher.status()}")


@solara.component
def Queues(model):
    """Work waiting at each processor and helper, compared with the most it accepts (a helper: one task, at most 8 op)."""
    update_counter.get()
    workers = [*model.processors, *model.helpers]
    limits = [p.limit for p in model.processors] + [MAX_TASK_COST] * len(model.helpers)  # a helper holds one task
    fig = Figure(figsize=(7, 0.6 + 0.35 * len(workers)), layout="constrained")
    ax = fig.subplots()
    names = [w.name for w in workers]
    ax.barh(names, limits, color="#e3e6ea", label="limit")
    queued = [w.queued_ops for w in workers]
    colors = ["#d62728" if q > limit else "#257de0" for q, limit in zip(queued, limits)]
    ax.barh(names, queued, height=0.5, color=colors, label="queued")
    if "#d62728" in colors:
        ax.barh([names[0]], [0], color="#d62728", label="over the limit")
    ax.invert_yaxis()
    ax.set_xlabel("operations")
    ax.spines[["top", "right"]].set_visible(False)
    ax.legend(frameon=False, loc="lower left", bbox_to_anchor=(0, 1), ncols=3)
    solara.FigureMatplotlib(fig)


@solara.component
def TaskQueue(model):
    """The Dispatcher's queue: how long it was after each step, and what is waiting now."""
    update_counter.get()
    queue = sorted(model.task_queue, key=lambda t: t.cost, reverse=True)
    fig = Figure(figsize=(7, 2), layout="constrained")
    ax = fig.subplots()
    ax.step(range(1, len(model.queue_history) + 1), model.queue_history, where="post", color="#257de0")
    ax.set_xlabel("step")
    ax.set_ylabel("tasks waiting")
    ax.set_ylim(bottom=0)
    ax.spines[["top", "right"]].set_visible(False)
    rows = "\n".join(f"| T{t.id} | {t.kind} | {t.cost} |" for t in queue)
    solara.Markdown(f"### Task queue: {len(queue)} tasks ({ops(queue)} op)")
    solara.FigureMatplotlib(fig)
    with solara.Column(style={"max-height": "300px", "overflow-y": "auto"}):
        solara.Markdown(f"| Task | Kind | Ops |\n|---|---|---|\n{rows}")


@solara.component
def Status(model):
    update_counter.get()
    rows = [f"| {a.name} | {a.status()} |" for a in [model.distributor, model.dispatcher, *model.processors]]
    for h in model.helpers:
        state = f"working on T{h.queue[0].id} ({h.queued_ops} op left)" if h.queue else "idle"
        rows.append(f"| {h.name} | {state}, done {len(h.done)} tasks ({ops(h.done)} op) |")
    with solara.Column(style={"max-height": "400px", "overflow-y": "auto"}):
        solara.Markdown(f"### Agents ({len(rows)})\n| Agent | Status |\n|---|---|\n" + "\n".join(rows))


@solara.component
def Events(model):
    update_counter.get()
    rows = "\n".join(f"| {step} | {name} | {text} |" for step, name, text in reversed(model.events))
    with solara.Column(style={"max-height": "400px", "overflow-y": "auto"}):
        solara.Markdown(f"### Events, newest first\n| Step | Agent | What happened |\n|---|---|---|\n{rows}")


def slider(label, value, low, high):
    return {"type": "SliderInt", "label": label, "value": value, "min": low, "max": high, "step": 1}


params = {
    "n_tasks": slider("Tasks", 40, 10, 100),
    "n_processors": slider("Processors", 6, 2, 10),
    "max_helpers": slider("Max helpers", 3, 0, 20),
    "strategy": {"type": "Select", "label": "Strategy", "value": "cfp_helpers",
                 "values": ["random", "cfp", "cfp_helpers"]},
    "seed": slider("Seed", 7, 1, 50),
}

page = SolaraViz(LoadBalancingModel(seed=7, n_tasks=40), components=[Summary, TaskQueue, Queues, Status, Events],
                 model_params=params, name="Multi-agent load balancing", play_interval=500)
