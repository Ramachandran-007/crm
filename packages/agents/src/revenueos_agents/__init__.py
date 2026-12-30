"""The model side of the agents: port, mock adapter, prompts, context and the activity ``call_model`` (S04 package A6).

Design: ``docs/architecture/S04_PLANNER_DESIGN.md`` sections 4, 5.4 and 9.1; ``adr-014-planner-details-s04.md``. Only
``apps/workers`` (the agent worker) imports this package. There is no adapter for a real provider and no switch for one
(D-62).
"""

from __future__ import annotations

from .call_model import CALL_FAULT_POINTS, RESULT_NOT_STORED, CallModel, FaultHook
from .mock import (
    MOCK_MODEL_ID,
    MOCK_REQUEST_LOG_ENV,
    MOCK_SCRIPT_ENV,
    SCRIPTS,
    MockModelAdapter,
    MockSettingError,
)
from .port import ModelAgentAdapter, ModelAnswer, ModelRequest
from .prompts import PROMPTS, Prompt, prompt_hashes

__all__ = [
    "CALL_FAULT_POINTS",
    "MOCK_MODEL_ID",
    "MOCK_REQUEST_LOG_ENV",
    "MOCK_SCRIPT_ENV",
    "PROMPTS",
    "RESULT_NOT_STORED",
    "SCRIPTS",
    "CallModel",
    "FaultHook",
    "MockModelAdapter",
    "MockSettingError",
    "ModelAgentAdapter",
    "ModelAnswer",
    "ModelRequest",
    "Prompt",
    "prompt_hashes",
]
