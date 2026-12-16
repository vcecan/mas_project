# Multi-agent load balancing (Topic 5)

Random work makes some processors too busy. The agents fix this by sending messages.

- **Distributor**: gives out all tasks at random, once, in step 1.
- **Processor**: keeps the work it can finish in 3 steps and reports the rest.
- **Dispatcher**: asks processors that are not overloaded who has room and moves the extra work there.
- **Helper**: created by the Dispatcher for work no processor has room for, at most `max_helpers` at a time. Takes one task, then reports DONE and waits idle for the next one.

One operation is, for example, encrypting 100 KB. Tasks cost 1 to 8 operations.

## Run

```
uv sync
uv run python -m mas_project.dataset       # once: downloads the books (about 19 MB)
uv run mas-project                         # shows every step and every agent's status
uv run solara run src/mas_project/app.py   # the web page
uv run mas-project --strategy random       # the same work without balancing
uv run python -m mas_project.experiments   # makes report/strategies.png
uv run pytest
```
