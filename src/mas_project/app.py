"""Web page of the simulation.

Run from the repo root:  uv run solara run src/mas_project/app.py
"""
import mimetypes

import solara
from matplotlib.figure import Figure
from mesa.visualization import SolaraViz
from mesa.visualization.utils import update_counter

from mas_project.model import LoadBalancingModel
from mas_project.tasks import ops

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
        start = "nothing yet" if model.strategy != "queue" else "nothing, processors take tasks from the shared queue"
    overload_reports = sum(1 for _, _, text in model.events if text.startswith("OVERLOADED"))
    over_limit = sum(p.queued_ops > p.limit for p in model.processors)
    active = sum(h in model.agents for h in model.helpers)
    solara.Markdown(f"**Step {model.steps}** ({state}): {done} of {len(model.workload)} tasks done  \n"
                    f"**Assigned at start:** {start}  \n"
                    f"**Overloaded processors (OVERLOAD sent):** {overload_reports}  \n"
                    f"**Processors over their limit now:** {over_limit}  \n"
                    f"**Helpers created:** {len(model.helpers)} ({active} still working)  \n"
                    f"**Messages sent:** {model.mailbox.sent}  \n"
                    f"**Distributor:** {model.distributor.status()}  \n"
                    f"**Dispatcher:** {model.dispatcher.status()}")


@solara.component
def Queues(model):
    """Work waiting at each processor and helper, compared with the most it accepts."""
    update_counter.get()
    helpers = [h for h in model.helpers if h in model.agents]
    workers = [*model.processors, *helpers]
    limits = [p.limit for p in model.processors] + [h.max_ops for h in helpers]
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
    with solara.Column(style={"max-height": "400px", "overflow-y": "auto", "overflow-x": "hidden"}):  # many helpers: scroll, do not grow
        solara.FigureMatplotlib(fig)


@solara.component
def Status(model):
    update_counter.get()
    rows = [f"| {a.name} | {a.status()} |" for a in [model.distributor, model.dispatcher, *model.processors]]
    for h in model.helpers:  # every helper ever created, also the ones that already removed themselves
        state = "working" if h in model.agents else "finished, removed"
        rows.append(f"| {h.name} | helps Processor {h.assists}, {state}: {h.status()} |")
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
    "helper_ops": slider("Operations per helper", 8, 8, 20),
    "strategy": {"type": "Select", "label": "Strategy", "value": "cfp_helpers",
                 "values": ["random", "queue", "cfp", "cfp_helpers"]},
    "seed": slider("Seed", 7, 1, 50),
}

page = SolaraViz(LoadBalancingModel(seed=7, n_tasks=40), components=[Summary, Queues, Status, Events],
                 model_params=params, name="Multi-agent load balancing", play_interval=500)
