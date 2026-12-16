# Multi-agent load balancing (Topic 5)

Random work makes some processors too busy. The agents fix this by sending messages.

- **Distributor**: gives out all tasks at random, once, in step 1.
- **Processor**: keeps the work it can finish in 3 steps and reports the rest.
- **Dispatcher**: asks processors that are not overloaded who has room and moves the extra work there. If nobody has room, the processor keeps the work as a backlog (`BACKLOG`). Optional, off by default and not in the assignment: `repeat_cfp=True` makes it announce the backlog again when others become free.
- **Helper**: created by the Dispatcher for work nobody else can take. Does at most 8 operations, then removes itself.

One operation is, for example, encrypting 100 KB. Tasks cost 1 to 8 operations.

## Run

```
uv sync
uv run python -m mas_project.dataset       # once: downloads the books (about 19 MB)
uv run mas-project                         # shows every step and every agent's status
uv run solara run src/mas_project/app.py   # the web page
uv run mas-project --strategy random       # the same work without balancing
uv run mas-project --limited-helpers        # at most 10 helpers at a time, each with half the power of its processor
uv run python -m mas_project.experiments   # makes report/strategies.png
uv run python report/make_report.py        # report/load_balancing_report.html: 5 methods, 30 seeds, 95% CI, sensitivity analysis (~7 min)
uv run pytest
```
