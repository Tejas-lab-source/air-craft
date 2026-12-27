"""What the routes share, handed to them by FastAPI."""

from pathlib import Path
from typing import Annotated

from fastapi import Depends
from fastapi import Path as InPath
from starlette.requests import HTTPConnection

from aircraft.api.managers import JobManager, RunManager


def _data_folder(connection: HTTPConnection) -> Path:
    folder: Path = connection.app.state.data_folder
    return folder


def _runs(connection: HTTPConnection) -> RunManager:
    runs: RunManager = connection.app.state.runs
    return runs


def _jobs(connection: HTTPConnection) -> JobManager:
    jobs: JobManager = connection.app.state.jobs
    return jobs


DataFolder = Annotated[Path, Depends(_data_folder)]
Runs = Annotated[RunManager, Depends(_runs)]
Jobs = Annotated[JobManager, Depends(_jobs)]
IdInPath = Annotated[str, InPath(pattern=r"^[A-Za-z0-9_-]{1,64}$")]
