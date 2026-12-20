"""Validated JSON incident scenario catalogue loader and query helpers."""

from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field, model_validator

CATALOGUE_PATH = Path(__file__).resolve().parent / "scenarios" / "catalogue.json"

SCENARIO_CATEGORIES: list[str] = [
    "infrastructure_compute",
    "network_connectivity",
    "application_failures",
    "database_degradation",
    "messaging_integrations",
    "data_engineering",
    "scheduled_jobs",
    "deployment_configuration",
    "identity_security",
    "business_process_failures",
    "third_party_dependencies",
    "end_user_experience",
]


class ScenarioFaultSpec(BaseModel):
    target_service: str = Field(..., min_length=2)
    fault_type: str = Field(..., min_length=2)
    default_intensity: float = Field(..., ge=0.0)
    ttl_seconds: int = Field(default=120, ge=5, le=900)


class ScenarioParameterRule(BaseModel):
    name: str
    unit: str
    min_value: float
    max_value: float
    default_value: float

    @model_validator(mode="after")
    def _check_bounds(self) -> ScenarioParameterRule:
        if self.min_value > self.max_value:
            raise ValueError(f"Parameter {self.name} min_value > max_value")
        if not (self.min_value <= self.default_value <= self.max_value):
            raise ValueError(f"Parameter {self.name} default outside [min, max]")
        return self


class ScenarioDefinition(BaseModel):
    scenario_id: str = Field(..., min_length=4, max_length=64)
    name: str = Field(..., min_length=4, max_length=200)
    description: str = Field(..., min_length=10)
    category: str
    severity: Literal["critical", "high", "medium", "low"]
    compound: bool = False
    execution_status: Literal["EXECUTABLE", "DOCUMENTED_ONLY"]
    affected_services: list[str] = Field(..., min_length=1)
    applicable_processes: list[str] = Field(default_factory=list)
    supported_fault_mechanisms: list[ScenarioFaultSpec] = Field(default_factory=list)
    parameters: list[ScenarioParameterRule] = Field(default_factory=list)
    prerequisites: list[str] = Field(default_factory=list)
    expected_telemetry_signatures: list[str] = Field(..., min_length=1)
    expected_service_consequences: list[str] = Field(..., min_length=1)
    expected_business_consequences: list[str] = Field(..., min_length=1)
    ground_truth_root_cause: str = Field(..., min_length=5)
    recovery_conditions: list[str] = Field(..., min_length=1)
    evaluation_assertions: list[str] = Field(..., min_length=1)

    @model_validator(mode="after")
    def _validate_scenario(self) -> ScenarioDefinition:
        if self.category not in SCENARIO_CATEGORIES:
            raise ValueError(f"Unknown category: {self.category}")
        if self.execution_status == "EXECUTABLE" and not self.supported_fault_mechanisms:
            raise ValueError(f"EXECUTABLE scenario {self.scenario_id} needs fault mechanisms")
        if (
            self.compound
            and len(self.supported_fault_mechanisms) > 1
            and self.execution_status != "EXECUTABLE"
        ):
            raise ValueError("Compound fault specs require EXECUTABLE status")
        return self


class ScenarioCatalogue(BaseModel):
    version: str
    scenarios: list[ScenarioDefinition]

    @model_validator(mode="after")
    def _check_uniqueness(self) -> ScenarioCatalogue:
        ids = [s.scenario_id for s in self.scenarios]
        if len(ids) != len(set(ids)):
            raise ValueError("Duplicate scenario_id entries found in catalogue")
        return self


@lru_cache
def load_scenario_catalogue() -> ScenarioCatalogue:
    raw = json.loads(CATALOGUE_PATH.read_text(encoding="utf-8"))
    return ScenarioCatalogue.model_validate(raw)


def get_scenario_by_id(scenario_id: str) -> ScenarioDefinition | None:
    cat = load_scenario_catalogue()
    for sc in cat.scenarios:
        if sc.scenario_id == scenario_id:
            return sc
    return None
