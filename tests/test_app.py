import solara

from mas_project import app
from mas_project.model import LoadBalancingModel


def test_queue_panel_renders_with_a_filled_queue(docs):
    model = LoadBalancingModel(seed=1, documents=docs, n_tasks=60)
    for _ in range(4):
        model.step()
    assert model.task_queue  # the panel must have something to show
    _, rc = solara.render(app.TaskQueue(model), handle_error=False)
    rc.close()
