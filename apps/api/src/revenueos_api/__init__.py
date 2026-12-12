"""Revenue OS S01 API (ROS-002, ROS-003, ROS-005, ROS-006, ROS-007).

Run command (H-SEC-1): ``revenueos-api``. Design: ``docs/architecture/API_DESIGN.md``.

Documented entry points for tests:

* ``revenueos_api.tokens.verify_synthetic_token(token, *, now, config=None)`` (H-SEC-7), with
  ``revenueos_api.tokens.MAX_SKEW_SECONDS`` (60) and ``MAX_LIFETIME_SECONDS`` (900);
* ``revenueos_api.profile_safety.assert_profile_safety`` (S01-ratified §1.1 + Q-65 (ADR-Q6) + §8.2);
* fault hook module ``revenueos_api.fault_inject`` (H-SEC-8; imported only when
  ``REVENUEOS_ENV=test`` and ``REVENUEOS_FAULT_INJECT`` is set).

This ``__init__`` imports nothing, so importing a submodule never pulls in FastAPI or the
fault hook as a side effect.
"""

__version__ = "0.1.0"
