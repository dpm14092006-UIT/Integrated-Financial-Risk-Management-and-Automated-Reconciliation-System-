from typing import Callable


class PipelineScheduler:
    def __init__(self, task_runner: Callable[[], None]) -> None:
        self._task_runner = task_runner

    def run_daily(self) -> None:
        self._task_runner()
