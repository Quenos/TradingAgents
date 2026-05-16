"""LM Studio model startup helpers for local and remote CLI targets."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
from typing import Callable, NamedTuple, Sequence
from urllib.parse import urlparse

LM_STUDIO_MAX_CONTEXT_BY_MODEL: dict[str, int] = {
    "qwen3.5-122b-a10b": 262144,
}


class LMStudioStartupError(RuntimeError):
    """Raised when LM Studio startup model management cannot complete."""


def _load_env_max_context_mapping() -> dict[str, int]:
    """Return optional custom model max-context mappings from the environment."""
    raw = os.getenv("LM_STUDIO_MODEL_MAX_CONTEXTS", "").strip()
    if not raw:
        return {}
    try:
        parsed = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise LMStudioStartupError(
            "LM_STUDIO_MODEL_MAX_CONTEXTS must be a JSON object mapping model IDs "
            "to positive numeric max context lengths."
        ) from exc
    if not isinstance(parsed, dict):
        raise LMStudioStartupError("LM_STUDIO_MODEL_MAX_CONTEXTS must be a JSON object.")
    mapping: dict[str, int] = {}
    for key, value in parsed.items():
        if (
            not isinstance(key, str)
            or isinstance(value, bool)
            or not isinstance(value, int)
            or value <= 0
        ):
            raise LMStudioStartupError(
                "LM_STUDIO_MODEL_MAX_CONTEXTS must map string model IDs to positive integers."
            )
        built_in = LM_STUDIO_MAX_CONTEXT_BY_MODEL.get(key)
        if built_in is not None:
            if value == built_in:
                mapping[key] = built_in
            continue
        mapping[key] = value
    return mapping


def resolve_max_context(model_id: str) -> int:
    """Return the internally known maximum context length for ``model_id``."""
    value = {**_load_env_max_context_mapping(), **LM_STUDIO_MAX_CONTEXT_BY_MODEL}.get(model_id)
    if not isinstance(value, int) or value <= 0:
        raise LMStudioStartupError(
            f"LM Studio max context length is unavailable for model {model_id!r}. "
            "Add a positive numeric max-context mapping via LM_STUDIO_MODEL_MAX_CONTEXTS "
            "before running this model."
        )
    return value


class LMStudioCliTarget(NamedTuple):
    host: str
    port: int | None


def resolve_startup_base_url(base_url: str | None) -> str | None:
    """Return the LM Studio startup URL, honoring env overrides like API clients."""
    return base_url or os.environ.get("LM_STUDIO_BASE_URL")


def resolve_cli_target(base_url: str | None) -> LMStudioCliTarget | None:
    """Return command-specific remote ``lms`` connection flags for base URL."""
    resolved_url = resolve_startup_base_url(base_url)
    if not resolved_url:
        return None
    parsed = urlparse(resolved_url)
    if parsed.scheme not in {"http", "https"} or not parsed.hostname:
        return None
    if parsed.hostname in {"localhost", "127.0.0.1", "::1"} and parsed.port in {None, 1234}:
        return None
    return LMStudioCliTarget(parsed.hostname, parsed.port)


def _command_connection_options(target: LMStudioCliTarget | None = None) -> list[str]:
    if not target:
        return []
    options = ["--host", target.host]
    if target.port is not None:
        options.extend(["--port", str(target.port)])
    return options


def build_unload_command(*, target: LMStudioCliTarget | None = None) -> list[str]:
    return ["lms", "unload", *_command_connection_options(target), "--all"]


def build_load_command(model_id: str, *, identifier: str | None = None, target: LMStudioCliTarget | None = None) -> list[str]:
    context_length = resolve_max_context(model_id)
    command = [
        "lms",
        "load",
        *_command_connection_options(target),
        model_id,
        "--context-length",
        str(context_length),
    ]
    stable_identifier = identifier or model_id
    command.extend(["--identifier", stable_identifier])
    return command


def build_estimate_command(model_id: str, *, identifier: str | None = None, target: LMStudioCliTarget | None = None) -> list[str]:
    command = build_load_command(model_id, identifier=identifier, target=target)
    command.insert(command.index("load") + 1, "--estimate-only")
    return command


def prepare_lm_studio_models(
    model_ids: Sequence[str],
    *,
    runner: Callable[[Sequence[str]], subprocess.CompletedProcess] | None = None,
    base_url: str | None = None,
) -> None:
    """Preflight, unload existing LM Studio models, then load distinct IDs at max context."""
    distinct_model_ids = list(dict.fromkeys(model_ids))
    if not distinct_model_ids:
        return
    if shutil.which("lms") is None:
        raise LMStudioStartupError(
            "LM Studio CLI 'lms' was not found. Install/enable the LM Studio CLI "
            "and ensure it is on PATH before selecting the lmstudio provider."
        )

    target = resolve_cli_target(base_url)
    estimate_cmds = [build_estimate_command(model_id, identifier=model_id, target=target) for model_id in distinct_model_ids]
    load_cmds = [build_load_command(model_id, identifier=model_id, target=target) for model_id in distinct_model_ids]
    run = runner or (lambda cmd: subprocess.run(cmd, capture_output=True, text=True))
    for model_id, estimate_cmd in zip(distinct_model_ids, estimate_cmds):
        estimate = run(estimate_cmd)
        if estimate.returncode != 0:
            stderr = (getattr(estimate, "stderr", "") or "").strip()
            raise LMStudioStartupError(
                f"Failed LM Studio preflight for model {model_id!r} with {' '.join(estimate_cmd)}. {stderr}"
            )

    unload_cmd = build_unload_command(target=target)
    unload = run(unload_cmd)
    if unload.returncode != 0:
        stderr = (getattr(unload, "stderr", "") or "").strip()
        raise LMStudioStartupError(
            f"Failed to unload existing LM Studio models with {' '.join(unload_cmd)}. {stderr}"
        )

    for model_id, load_cmd in zip(distinct_model_ids, load_cmds):
        load = run(load_cmd)
        if load.returncode != 0:
            stderr = (getattr(load, "stderr", "") or "").strip()
            raise LMStudioStartupError(
                f"Failed to load LM Studio model {model_id!r} with {' '.join(load_cmd)}. {stderr}"
            )


def prepare_lm_studio_model(
    model_id: str,
    *,
    identifier: str | None = None,
    runner: Callable[[Sequence[str]], subprocess.CompletedProcess] | None = None,
    base_url: str | None = None,
) -> None:
    """Preflight, unload existing LM Studio models, then load ``model_id`` at max context."""
    if identifier is None:
        prepare_lm_studio_models([model_id], runner=runner, base_url=base_url)
        return
    if shutil.which("lms") is None:
        raise LMStudioStartupError(
            "LM Studio CLI 'lms' was not found. Install/enable the LM Studio CLI "
            "and ensure it is on PATH before selecting the lmstudio provider."
        )
    target = resolve_cli_target(base_url)
    estimate_cmd = build_estimate_command(model_id, identifier=identifier, target=target)
    load_cmd = build_load_command(model_id, identifier=identifier, target=target)
    run = runner or (lambda cmd: subprocess.run(cmd, capture_output=True, text=True))
    estimate = run(estimate_cmd)
    if estimate.returncode != 0:
        stderr = (getattr(estimate, "stderr", "") or "").strip()
        raise LMStudioStartupError(
            f"Failed LM Studio preflight for model {model_id!r} with {' '.join(estimate_cmd)}. {stderr}"
        )
    unload_cmd = build_unload_command(target=target)
    unload = run(unload_cmd)
    if unload.returncode != 0:
        stderr = (getattr(unload, "stderr", "") or "").strip()
        raise LMStudioStartupError(
            f"Failed to unload existing LM Studio models with {' '.join(unload_cmd)}. {stderr}"
        )
    load = run(load_cmd)
    if load.returncode != 0:
        stderr = (getattr(load, "stderr", "") or "").strip()
        raise LMStudioStartupError(
            f"Failed to load LM Studio model {model_id!r} with {' '.join(load_cmd)}. {stderr}"
        )
