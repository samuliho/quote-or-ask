"""A shop's own rates and machines, one YAML file per shop."""

from __future__ import annotations

from importlib.metadata import entry_points
from pathlib import Path
from typing import Any

import yaml
from pydantic import BaseModel, ConfigDict, Field

from .core import Process


class Strict(BaseModel):
    """A misspelled rate must fail loudly instead of falling back to something else."""

    model_config = ConfigDict(extra="forbid")


class Shop(Strict):
    name: str
    markup: float = Field(ge=0)
    minimum_order: float = Field(ge=0)
    processes: dict[str, dict[str, Any]]

    def config_for(self, process: Process) -> Any:
        return process.config_model.model_validate(self.processes[process.id])


def load_shop(path: Path) -> Shop:
    return Shop.model_validate(yaml.safe_load(path.read_text(encoding="utf-8")))


def installed_processes() -> list[Process]:
    found = entry_points(group="quote_or_ask.processes")
    return [entry.load()() for entry in sorted(found, key=lambda e: e.name)]
