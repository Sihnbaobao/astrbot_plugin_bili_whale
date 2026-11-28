"""读 astrbot_plugin_body_needs 发布的睡眠状态。

睡眠归身体插件管：什么时候困、什么时候睡着、什么时候醒、白天要不要午睡，
都由它决定。刷B站这边只读契约，不自己排“几点该睡”的时间表。

契约（data/plugin_data/astrbot_plugin_body_needs/sleep.json）::

    {
      "current": "<人格 id>",
      "personas": {
        "<人格 id>": {
          "asleep": true,
          "kind": "night" | "nap",
          "since": <unix 秒>,
          "wake_at": <unix 秒，未知时 0>,
          "line": "已经睡下了",
          "updated_at": "2026-11-21T03:00:00+08:00"
        }
      }
    }

wake_at 已经过去就按醒着处理：文件可能是几分钟前的，没人该在醒来后继续装睡。
"""

from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any

BODY_PLUGIN = "astrbot_plugin_body_needs"
SLEEP_CYCLE_PLUGIN = "astrbot_plugin_sleep_cycle"
SLEEP_FILE = Path(BODY_PLUGIN) / "sleep.json"


def _awake() -> dict[str, Any]:
    """返回读不到任何东西时用的中性“醒着”状态。"""
    return {
        "asleep": False,
        "in_bed": False,
        "enabled": False,
        "persona": "",
        "kind": "",
        "since": 0.0,
        "wake_at": 0.0,
        "bed_at": 0.0,
        "bedtime": 0.0,
        "nap_at": 0.0,
        "awake_since": 0.0,
        "busy_until": 0.0,
        "busy_kind": "",
        "care_until": 0.0,
        "care_kind": "",
        "release_until": 0.0,
        "release_kind": "",
        "unavailable_until": 0.0,
        "unavailable_kind": "",
        "line": "",
    }


def normalise(entry: Any, now: float) -> dict[str, Any]:
    """把契约里的一条记录整理成受检的小字典。

    Args:
        entry: sleep.json 或 sleep_snapshot() 里的单个人格对象。
        now: 用来判断醒来时间是否已经过去的 unix 时间戳。

    Returns:
        中性状态的同名字段，其中 asleep 已按 now 重新判定。
    """
    if not isinstance(entry, dict) or entry.get("enabled") is False:
        return _awake()
    try:
        wake_at = max(0.0, float(entry.get("wake_at") or 0.0))
    except (TypeError, ValueError):
        wake_at = 0.0
    asleep = bool(entry.get("asleep")) and (wake_at <= 0.0 or now < wake_at)
    def stamp(key: str) -> float:
        try:
            return max(0.0, float(entry.get(key) or 0.0))
        except (TypeError, ValueError):
            return 0.0

    return {
        "asleep": asleep,
        "in_bed": bool(entry.get("in_bed")) and not asleep,
        "enabled": True,
        "persona": str(entry.get("persona_id") or entry.get("persona") or ""),
        "kind": str(entry.get("kind") or ""),
        "since": float(entry.get("since") or 0.0),
        "wake_at": wake_at if asleep else 0.0,
        "bed_at": stamp("bed_at"),
        "bedtime": stamp("bedtime"),
        "nap_at": stamp("nap_at"),
        "awake_since": stamp("awake_since"),
        "busy_until": stamp("busy_until"),
        "busy_kind": str(entry.get("busy_kind") or ""),
        "care_until": stamp("care_until"),
        "care_kind": str(entry.get("care_kind") or ""),
        "release_until": stamp("release_until"),
        "release_kind": str(entry.get("release_kind") or ""),
        "unavailable_until": max(
            stamp("unavailable_until"),
            stamp("care_until"),
            stamp("release_until"),
            stamp("busy_until"),
        ),
        "unavailable_kind": str(entry.get("unavailable_kind") or ""),
        "line": str(entry.get("line") or ""),
    }


def from_file(persona_id: str = "", now: float | None = None) -> dict[str, Any]:
    """身体插件没加载时，从磁盘读睡眠状态。

    Args:
        persona_id: 要查的人格；空串跟随文件里的 current。
        now: unix 时间戳，默认此刻。

    Returns:
        整理后的状态；文件缺失或损坏时按醒着处理。
    """
    try:
        from astrbot.core.utils.astrbot_path import get_astrbot_plugin_data_path
    except Exception:
        return _awake()
    try:
        path = Path(get_astrbot_plugin_data_path()) / SLEEP_FILE
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return _awake()
    personas = payload.get("personas") if isinstance(payload, dict) else None
    if not isinstance(personas, dict):
        return _awake()
    entry = personas.get(persona_id) if persona_id else None
    if entry is None:
        entry = personas.get(str(payload.get("current") or ""))
    if entry is None and len(personas) == 1:
        entry = next(iter(personas.values()))
    return normalise(entry, time.time() if now is None else now)


def from_cycle_file(persona_id: str = "", now: float | None = None) -> dict[str, Any]:
    """Read the companion sleep contract when the body plugin has none.

    Args:
        persona_id: Persona to look up; empty follows the file's current entry.
        now: Unix timestamp, defaults to the current time.

    Returns:
        The normalised state, or awake when that file is missing too.
    """
    try:
        from astrbot.core.utils.astrbot_path import get_astrbot_plugin_data_path
    except Exception:
        return _awake()
    try:
        path = (
            Path(get_astrbot_plugin_data_path())
            / SLEEP_CYCLE_PLUGIN
            / "sleep.json"
        )
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return _awake()
    personas = payload.get("personas") if isinstance(payload, dict) else None
    if not isinstance(personas, dict):
        return _awake()
    entry = personas.get(persona_id) if persona_id else None
    if entry is None:
        entry = personas.get(str(payload.get("current") or ""))
    if entry is None and len(personas) == 1:
        entry = next(iter(personas.values()))
    return normalise(entry, time.time() if now is None else now)


def _from_plugin(context: Any, name: str, stamp: float) -> dict[str, Any] | None:
    """Ask one running plugin for a fresh snapshot, if it offers one."""
    try:
        star = context.get_registered_star(name)
        plugin = getattr(star, "star_cls", None) if star else None
        getter = getattr(plugin, "sleep_snapshot", None)
        if callable(getter):
            snapshot = getter()
            if isinstance(snapshot, dict):
                return normalise(snapshot, stamp)
    except Exception:
        pass
    return None


def read(
    context: Any = None,
    persona_id: str = "",
    now: float | None = None,
) -> dict[str, Any]:
    """Return the current sleep state, preferring a live snapshot.

    The body plugin is the primary owner of sleep. Until it ships its own
    sleep contract, the small sleep-cycle companion supplies the same fields;
    whichever source says "asleep" wins, so a stale file from one source can
    never mask real sleep from the other.

    Args:
        context: AstrBot context; when given, the running plugins are asked
            first so the answer is never stale.
        persona_id: Persona to look up in the file fallbacks.
        now: Unix timestamp, defaults to the current time.

    Returns:
        The normalised sleep state; awake when every source is absent.
    """
    stamp = time.time() if now is None else now
    candidates: list[dict[str, Any]] = []
    if context is not None:
        for name in (BODY_PLUGIN, SLEEP_CYCLE_PLUGIN):
            snapshot = _from_plugin(context, name, stamp)
            if snapshot is not None:
                candidates.append(snapshot)
    candidates.append(from_file(persona_id, stamp))
    candidates.append(from_cycle_file(persona_id, stamp))
    for candidate in candidates:
        if candidate.get("asleep"):
            return candidate
    for candidate in candidates:
        if candidate.get("enabled"):
            return candidate
    return _awake()


def blocked(plan: dict[str, Any], now: float | None = None) -> tuple[float, str]:
    """Return the current body unavailability window and a label.

    Args:
        plan: Normalised sleep/body state.
        now: Unix timestamp, defaults to the current time.

    Returns:
        (until, label); (0, "") when the body is free.
    """
    stamp = time.time() if now is None else now
    try:
        until = max(
            float(plan.get("unavailable_until") or 0.0),
            float(plan.get("care_until") or 0.0),
            float(plan.get("release_until") or 0.0),
            float(plan.get("busy_until") or 0.0),
        )
    except (TypeError, ValueError):
        until = 0.0
    if until <= stamp:
        return 0.0, ""
    kind = str(plan.get("unavailable_kind") or "")
    if not kind:
        try:
            care = float(plan.get("care_until") or 0.0)
            release = float(plan.get("release_until") or 0.0)
            busy = float(plan.get("busy_until") or 0.0)
        except (TypeError, ValueError):
            care = release = busy = 0.0
        if care >= max(release, busy):
            kind = str(plan.get("care_kind") or "care")
        elif release >= busy:
            kind = str(plan.get("release_kind") or "self")
        else:
            kind = str(plan.get("busy_kind") or "busy")
    label = {
        "shower": "洗澡",
        "self": "自慰",
        "bed": "自慰",
        "toilet": "自慰",
        "care": "照顾身体",
        "busy": "忙别的事",
    }.get(kind, kind)
    return until, label
