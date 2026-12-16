"""Web page of the simulation.

Run from the repo root:  uv run solara run src/mas_project/app.py
"""
import mimetypes

import solara
from matplotlib.figure import Figure
from mesa.visualization import SolaraViz, solara_viz
from mesa.visualization.utils import update_counter

from mas_project.model import LoadBalancingModel
from mas_project.tasks import ops

# Windows may serve .mjs files as plain text; browsers then refuse to load them
mimetypes.add_type("application/javascript", ".mjs")


def grid_layout(n: int) -> list[dict]:
    """Panel sizes (1 row = 30 px + 10 px gap): short Summary on the left with Agents right under it,
    chart and Events on the right. Mesa's default gives every panel the same height, leaving a gap."""
    if n != 4:
        return default_grid_layout(n)
    #       Summary              Queues                Agents                Events
    boxes = [(0, 0, 4), (6, 0, 8), (0, 4, 16), (6, 8, 12)]
    return [{"i": i, "x": x, "y": y, "w": 6, "h": h, "moved": False} for i, (x, y, h) in enumerate(boxes)]


default_grid_layout = solara_viz.make_initial_grid_layout
solara_viz.make_initial_grid_layout = grid_layout  # SolaraViz has no layout parameter, so we replace its default


@solara.component
def Summary(model):
    update_counter.get()
    done = sum(len(w.done) for w in [*model.processors, *model.helpers])
    state = "running" if model.running else "finished"
    overload_reports = sum(1 for _, _, text in model.events if text.startswith("OVERLOADED"))
    over_limit = sum(p.queued_ops > p.limit for p in model.processors)
    active = sum(h in model.agents for h in model.helpers)
    solara.Markdown(f"**Step {model.steps}** ({state}): {done} of {len(model.workload)} tasks done  \n"
                    f"**Overloaded processors (OVERLOAD sent):** {overload_reports}  \n"
                    f"**Processors over their limit now:** {over_limit}  \n"
                    f"**Helpers created:** {len(model.helpers)} ({active} still working)  \n"
                    f"**Messages sent:** {model.messages}" + (" (pulls from the shared queue count as request + reply)" if model.strategy == "queue" else ""))


@solara.component
def Queues(model):
    """Work at each processor and helper next to its limit; red when over the limit.
    In step 1 it shows what the Distributor just assigned (read by the processors in step 2),
    so the overloads are visible before anyone starts working."""
    update_counter.get()
    first_step = model.steps == 1 and bool(model.distributor.assigned)
    helpers = [h for h in model.helpers if h in model.agents]
    workers = [*model.processors, *helpers]
    limits = [p.limit for p in model.processors] + [h.max_ops for h in helpers]
    if first_step:
        values = [ops(model.distributor.assigned[p.unique_id]) for p in model.processors]
        title, label = "Step 1: work assigned by the Distributor, before anyone keeps or reports it", "assigned"
    else:
        values = [w.queued_ops for w in workers]
        title, label = "Work waiting in each queue", "queued"
    fig = Figure(figsize=(7, 0.9 + 0.35 * len(workers)), layout="constrained")
    fig.suptitle(title, x=0.01, ha="left", fontsize=9)
    ax = fig.subplots()
    names = [w.name for w in workers]
    ax.barh(names, limits, color="#e3e6ea", label="limit")
    colors = ["#d62728" if v > limit else "#257de0" for v, limit in zip(values, limits)]
    bars = ax.barh(names, values, height=0.5, color=colors, label=label)
    ax.bar_label(bars, labels=[f"{v}/{limit} op" for v, limit in zip(values, limits)], padding=3, fontsize=8)
    if "#d62728" in colors:
        ax.barh([names[0]], [0], color="#d62728", label="over the limit")
    ax.set_xlim(0, max([*limits, *values]) * 1.2)
    ax.invert_yaxis()
    ax.set_xlabel("operations")
    ax.spines[["top", "right"]].set_visible(False)
    ax.legend(frameon=False, loc="lower left", bbox_to_anchor=(0, 1), ncols=3, fontsize=8)
    with solara.Column(style={"max-height": "290px", "overflow-y": "auto", "overflow-x": "hidden"}):  # many helpers: scroll, do not grow
        solara.FigureMatplotlib(fig)


@solara.component
def Agents(model):
    """Every agent in one panel: a row per processor (red = over the limit), then the Distributor,
    the Dispatcher and every helper ever created, also the ones that already removed themselves."""
    update_counter.get()
    red = ' style="color:#d62728;font-weight:600"'
    shared = model.strategy == "queue"
    rows = ""
    for p in model.processors:
        got = model.distributor.assigned.get(p.unique_id, [])
        helpers = [h for h in model.helpers if h.assists == p.unique_id]
        working = sum(h in model.agents for h in helpers)
        rows += (f"<tr><td>{p.name}</td><td>{p.capacity}</td><td>{p.limit}</td>"
                 f"<td{red if ops(got) > p.limit else ''}>{'shared queue' if shared else f'{ops(got)} op ({len(got)})'}</td>"
                 f"<td{red if p.excess_ops else ''}>{f'{p.excess_ops} op' if p.excess_ops else '-'}</td>"
                 f"<td>{len(helpers)}{f' ({working} active)' if working else ''}</td>"
                 f"<td{red if p.queued_ops > p.limit else ''}>{p.queued_ops} op ({len(p.queue)})</td>"
                 f"<td>{ops(p.done)} op ({len(p.done)})</td></tr>")
    others = [(model.distributor.name, model.distributor.status()), (model.dispatcher.name, model.dispatcher.status())]
    for h in model.helpers:
        state = "working" if h in model.agents else "finished, removed"
        others.append((h.name, f"helps Processor {h.assists}, {state}; {h.capacity} op/step, "
                               f"done {len(h.done)} tasks ({ops(h.done)} of {h.max_ops} op)"))
    other_rows = "".join(f"<tr><td>{name}</td><td class='l'>{text}</td></tr>" for name, text in others)
    style = ("<style>.dash{border-collapse:collapse;font-size:12px;width:100%;margin-bottom:14px}"
             ".dash th,.dash td{border-bottom:1px solid #8886;padding:4px 5px;text-align:right;white-space:nowrap}"
             ".dash th:first-child,.dash td:first-child,.dash .l{text-align:left}.dash th{font-weight:600}</style>")
    head = ("<tr><th>Processor</th><th>speed</th><th>limit</th><th>at start</th><th>excess</th>"
            "<th>helpers</th><th>queue</th><th>done</th></tr>")
    solara.Markdown(f"### Agents ({len(model.processors) + len(others)})\n"
                    "speed in op/step · (n) = number of tasks · excess = sent to the Dispatcher as OVERLOAD")
    with solara.Column(style={"max-height": "560px", "overflow": "auto"}):
        solara.HTML(tag="div", unsafe_innerHTML=f"{style}<table class='dash'>{head}{rows}</table>"
                                                f"<table class='dash'><tr><th>Agent</th><th class='l'>Status</th></tr>{other_rows}</table>")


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
    # only with cfp_helpers: at most one helper per processor at the same time, each with half the speed of the processor it helps
    "limited_helpers": {"type": "Checkbox", "label": "Limited helpers (half power, max below)", "value": False},
    "limited_max_helpers": slider("Max helpers", 10, 1, 50),
    "seed": slider("Seed", 7, 1, 50),
}

page = SolaraViz(LoadBalancingModel(seed=7, n_tasks=40), components=[Summary, Queues, Agents, Events],
                 model_params=params, name="Multi-agent load balancing", play_interval=500)
