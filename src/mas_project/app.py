"""Web page of the simulation.

Run from the repo root:  uv run solara run src/mas_project/app.py
"""
import mimetypes

import solara
from matplotlib.figure import Figure
from mesa.visualization import SolaraViz
from mesa.visualization.utils import update_counter

from mas_project.model import LoadBalancingModel

# Windows may serve .mjs files as plain text; browsers then refuse to load them
mimetypes.add_type("application/javascript", ".mjs")


@solara.component
def Summary(model):
    update_counter.get()
    done = sum(len(w.done) for w in [*model.processors, *model.helpers])
    state = "running" if model.running else "finished"
    solara.Markdown(f"**Step {model.steps}** ({state}): {done} of {len(model.workload)} tasks done  \n"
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
    ax.barh(names, [w.queued_ops for w in workers], height=0.5, color="#257de0", label="queued")
    ax.invert_yaxis()
    ax.set_xlabel("operations")
    ax.spines[["top", "right"]].set_visible(False)
    ax.legend(frameon=False, loc="lower left", bbox_to_anchor=(0, 1), ncols=2)
    solara.FigureMatplotlib(fig)


@solara.component
def Status(model):
    update_counter.get()
    agents = [model.distributor, model.dispatcher, *model.processors, *model.helpers]
    rows = "\n".join(f"| {a.name} | {a.status()} |" for a in agents)
    solara.Markdown(f"### Agents\n| Agent | Status |\n|---|---|\n{rows}")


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
                 "values": ["random", "cfp", "cfp_helpers"]},
    "seed": slider("Seed", 7, 1, 50),
}

page = SolaraViz(LoadBalancingModel(seed=7, n_tasks=40), components=[Summary, Queues, Status, Events],
                 model_params=params, name="Multi-agent load balancing", play_interval=500)
