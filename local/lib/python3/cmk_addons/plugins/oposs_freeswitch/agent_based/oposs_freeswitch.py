"""FreeSWITCH: section parser and the "FreeSWITCH" service.

The agent plugin prints one JSON line per run:
{"format": 1, "agent_version": ..., "source": ..., "status": {...},
 "calls": n, "channels": n, "registrations": n,
 "profiles": {name: {...}}, "gateways": {name: {...}}}
or {"format": 1, "error": "..."} when it cannot reach FreeSWITCH. Without
mod_sofia it sends "sofia_error" instead of "profiles" and "gateways".
"""

# Create release PR writes the released version here (version_files in
# .github/repo-infra.json)
__version__ = "1.0.0"

import json
import time
from collections.abc import Mapping, MutableMapping, Sequence
from dataclasses import dataclass, field
from typing import Any

from cmk.agent_based.v2 import (
    AgentSection,
    CheckPlugin,
    CheckResult,
    DiscoveryResult,
    GetRateError,
    Metric,
    Result,
    Service,
    State,
    StringTable,
    check_levels,
    get_rate,
    get_value_store,
    render,
)

SECTION_FORMAT = 1

GATEWAY_OK_STATES = frozenset({"REGED", "NOREG"})
GATEWAY_TRANSITIONAL_STATES = frozenset({"UNREGED", "TRYING", "REGISTER", "UNREGISTER"})
# Everything else (FAILED, FAIL_WAIT, EXPIRED, DOWN, TIMEOUT, unknown) is failed.

PROFILE_RATE_COUNTERS = (
    ("calls_in", "calls in"),
    ("calls_out", "calls out"),
    ("failed_calls_in", "failed calls in"),
    ("failed_calls_out", "failed calls out"),
)

DEFAULT_UPTIME_LOWER = ("fixed", (600.0, 0.0))

DEFAULT_PARAMETERS: dict[str, Any] = {
    "uptime_lower": DEFAULT_UPTIME_LOWER,
    "sessions_usage_upper": ("fixed", (80.0, 90.0)),
    "sps_usage_upper": ("fixed", (80.0, 90.0)),
    "idle_cpu_lower": ("fixed", (10.0, 5.0)),
    "calls_upper": ("no_levels", None),
    "channels_upper": ("no_levels", None),
    "registrations_lower": ("no_levels", None),
    "registrations_upper": ("no_levels", None),
    "failed_calls_in_rate_upper": ("no_levels", None),
    "failed_calls_out_rate_upper": ("no_levels", None),
    "gateway_ping_upper": ("fixed", (0.2, 0.5)),
    "state_not_ready": int(State.CRIT),
    "state_profile_missing": int(State.CRIT),
    "state_gateway_failed": int(State.CRIT),
    "state_gateway_transitional": int(State.WARN),
    "state_gateway_ping_down": int(State.CRIT),
    "state_gateway_missing": int(State.CRIT),
}


@dataclass(frozen=True)
class Section:
    error: str | None = None
    agent_version: str | None = None
    source: str | None = None
    status: Mapping[str, Any] = field(default_factory=dict)
    calls: int | None = None
    channels: int | None = None
    registrations: int | None = None
    sofia_error: str | None = None
    profiles: Mapping[str, Mapping[str, Any]] | None = None
    gateways: Mapping[str, Mapping[str, Any]] | None = None


def parse_oposs_freeswitch(string_table: StringTable) -> Section | None:
    lines = [row[0] for row in string_table if row and row[0].strip()]
    if not lines:
        return None
    try:
        data = json.loads(lines[-1])
    except ValueError:
        return Section(error="agent output is not valid JSON")
    if not isinstance(data, dict):
        return Section(error="agent output is not a JSON object")
    if data.get("format") != SECTION_FORMAT:
        return Section(error=f"unknown agent output format {data.get('format')!r}, "
                             "update the agent plugin")
    if data.get("error"):
        return Section(error=str(data["error"]), agent_version=data.get("agent_version"))
    return Section(
        agent_version=data.get("agent_version"),
        source=data.get("source"),
        status=data.get("status") or {},
        calls=_opt_int(data.get("calls")),
        channels=_opt_int(data.get("channels")),
        registrations=_opt_int(data.get("registrations")),
        sofia_error=data.get("sofia_error"),
        profiles=data.get("profiles") if isinstance(data.get("profiles"), dict) else None,
        gateways=data.get("gateways") if isinstance(data.get("gateways"), dict) else None,
    )


def _opt_int(value: Any) -> int | None:
    try:
        return int(value) if value is not None else None
    except (TypeError, ValueError):
        return None


agent_section_oposs_freeswitch = AgentSection(
    name="oposs_freeswitch",
    parse_function=parse_oposs_freeswitch,
)


def discover_oposs_freeswitch(section: Section) -> DiscoveryResult:
    yield Service(
        parameters={
            "discovered_profiles": sorted(section.profiles or ()),
            "discovered_gateways": sorted(section.gateways or ()),
        }
    )


def uptime_seconds(uptime: Mapping[str, Any]) -> float | None:
    if not uptime:
        return None
    try:
        return (
            float(uptime.get("years", 0)) * 365 * 86400
            + float(uptime.get("days", 0)) * 86400
            + float(uptime.get("hours", 0)) * 3600
            + float(uptime.get("minutes", 0)) * 60
            + float(uptime.get("seconds", 0))
            + float(uptime.get("milliseconds", 0)) / 1000.0
        )
    except (TypeError, ValueError):
        return None


def _get(mapping: Mapping[str, Any], *path: str) -> Any:
    for key in path:
        if not isinstance(mapping, Mapping):
            return None
        mapping = mapping.get(key)
    return mapping


def _number(value: Any) -> float | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return float(value)
    return None


def _levels_active(levels: Any) -> bool:
    return isinstance(levels, tuple) and len(levels) == 2 and levels[0] == "fixed"


def check_oposs_freeswitch(params: Mapping[str, Any], section: Section) -> CheckResult:
    yield from _check(params, section, get_value_store(), time.time())


def _check(
    params: Mapping[str, Any],
    section: Section,
    value_store: MutableMapping[str, Any],
    now: float,
) -> CheckResult:
    if section.error:
        yield Result(state=State.CRIT, summary=section.error)
        return

    yield from _check_core(params, section.status)
    yield from _check_counts(params, section)

    if section.sofia_error:
        yield Result(state=State.WARN, summary=f"Sofia: {section.sofia_error}")
        return
    yield from _check_profiles(params, section.profiles or {}, value_store, now)
    yield from _check_gateways(params, section.gateways or {})

    if section.agent_version:
        yield Result(state=State.OK, notice=f"Agent plugin version: {section.agent_version}")


def _check_core(params: Mapping[str, Any], status: Mapping[str, Any]) -> CheckResult:
    system_status = status.get("systemStatus")
    if system_status == "ready":
        yield Result(state=State.OK, summary="ready")
    else:
        yield Result(
            state=State(params["state_not_ready"]),
            summary=f"system status: {system_status or 'unknown'}",
        )
    if version := status.get("version"):
        yield Result(state=State.OK, notice=f"Version: {version}")

    uptime = uptime_seconds(status.get("uptime") or {})
    if uptime is not None:
        yield from check_levels(
            uptime,
            levels_lower=params.get("uptime_lower"),
            metric_name="oposs_freeswitch_uptime",
            label="Uptime",
            render_func=render.timespan,
            notice_only=True,
        )

    active = _number(_get(status, "sessions", "count", "active"))
    limit = _number(_get(status, "sessions", "count", "limit"))
    if active is not None:
        yield from check_levels(
            active,
            metric_name="oposs_freeswitch_sessions",
            label="Sessions",
            render_func=lambda v: f"{v:.0f}" + (f" of {limit:.0f}" if limit else ""),
            boundaries=(0, limit) if limit else None,
        )
        if limit:
            yield from check_levels(
                100.0 * active / limit,
                levels_upper=params.get("sessions_usage_upper"),
                metric_name="oposs_freeswitch_sessions_usage",
                label="Session usage",
                render_func=render.percent,
                boundaries=(0, 100),
                notice_only=True,
            )
    for key, label in (("peak", "Session peak"), ("peak5Min", "Session peak (last 5 min)")):
        value = _number(_get(status, "sessions", "count", key))
        if value is not None:
            yield Result(state=State.OK, notice=f"{label}: {value:.0f}")
    total = _number(_get(status, "sessions", "count", "total"))
    if total is not None:
        yield Result(state=State.OK, notice=f"Sessions since start: {total:.0f}")

    # json_status_function: "current" is the last second, "max" the sps limit
    sps = _number(_get(status, "sessions", "rate", "current"))
    sps_max = _number(_get(status, "sessions", "rate", "max"))
    if sps is not None:
        yield from check_levels(
            sps,
            metric_name="oposs_freeswitch_sps",
            label="Sessions per second",
            render_func=lambda v: f"{v:.0f}/s" + (f" of {sps_max:.0f}/s" if sps_max else ""),
            notice_only=True,
        )
        if sps_max:
            yield from check_levels(
                100.0 * sps / sps_max,
                levels_upper=params.get("sps_usage_upper"),
                metric_name="oposs_freeswitch_sps_usage",
                label="Sessions per second usage",
                render_func=render.percent,
                boundaries=(0, 100),
                notice_only=True,
            )
    for key, label in (("peak", "Sessions per second peak"),
                       ("peak5Min", "Sessions per second peak (last 5 min)")):
        value = _number(_get(status, "sessions", "rate", key))
        if value is not None:
            yield Result(state=State.OK, notice=f"{label}: {value:.0f}/s")

    # json_status_function: "allowed" is the current idle CPU, "used" the
    # configured min-idle-cpu below which FreeSWITCH refuses new sessions.
    idle = _number(_get(status, "idleCPU", "allowed"))
    min_idle = _number(_get(status, "idleCPU", "used"))
    if idle is not None:
        yield from check_levels(
            idle,
            levels_lower=params.get("idle_cpu_lower"),
            metric_name="oposs_freeswitch_idle_cpu",
            label="Idle CPU",
            render_func=render.percent,
            boundaries=(0, 100),
            notice_only=True,
        )
        if min_idle and idle < min_idle:
            yield Result(
                state=State.CRIT,
                summary=f"Idle CPU below min-idle-cpu {render.percent(min_idle)}, "
                        "new sessions are refused",
            )


def _check_counts(params: Mapping[str, Any], section: Section) -> CheckResult:
    if section.calls is not None:
        yield from check_levels(
            section.calls,
            levels_upper=params.get("calls_upper"),
            metric_name="oposs_freeswitch_calls",
            label="Calls",
            render_func=lambda v: f"{v:.0f}",
        )
    if section.channels is not None:
        yield from check_levels(
            section.channels,
            levels_upper=params.get("channels_upper"),
            metric_name="oposs_freeswitch_channels",
            label="Channels",
            render_func=lambda v: f"{v:.0f}",
            notice_only=True,
        )
    if section.registrations is not None:
        yield from check_levels(
            section.registrations,
            levels_upper=params.get("registrations_upper"),
            levels_lower=params.get("registrations_lower"),
            metric_name="oposs_freeswitch_registrations",
            label="Registrations",
            render_func=lambda v: f"{v:.0f}",
        )


def _check_profiles(
    params: Mapping[str, Any],
    profiles: Mapping[str, Mapping[str, Any]],
    value_store: MutableMapping[str, Any],
    now: float,
) -> CheckResult:
    discovered: Sequence[str] = params.get("discovered_profiles") or ()
    missing = [name for name in discovered if name not in profiles]
    not_running = [name for name, p in profiles.items() if p.get("state") != "RUNNING"]
    running = len(profiles) - len(not_running)

    yield Result(state=State.OK, summary=f"Profiles: {running} running")
    if missing:
        yield Result(
            state=State(params["state_profile_missing"]),
            summary=f"profile{'s' if len(missing) > 1 else ''} not running: {', '.join(missing)}",
        )
    for name in not_running:
        yield Result(
            state=State(params["state_profile_missing"]),
            summary=f"profile {name}: {profiles[name].get('state')}",
        )

    for name in sorted(profiles):
        profile = profiles[name]
        parts = [str(profile.get("state", "?"))]
        if transports := profile.get("transports"):
            parts.append("/".join(transports))
        for key, label in (("registrations", "registrations"),) + PROFILE_RATE_COUNTERS:
            if key in profile:
                parts.append(f"{label} {profile[key]}")
        yield Result(state=State.OK, notice=f"Profile {name}: {', '.join(parts)}")

    # Rates over all profiles. Each profile has its own counter so that one
    # profile restarting (counters back to zero) does not break the others.
    rates: dict[str, float] = {}
    for key, _label in PROFILE_RATE_COUNTERS:
        total = 0.0
        complete = True
        for name, profile in profiles.items():
            value = _number(profile.get(key))
            if value is None:
                continue
            try:
                total += get_rate(value_store, f"profile.{name}.{key}", now, value,
                                  raise_overflow=True)
            except GetRateError:
                complete = False
        if complete and profiles:
            rates[key] = total
    for key, label in PROFILE_RATE_COUNTERS:
        if key not in rates:
            continue
        yield from check_levels(
            rates[key],
            levels_upper=params.get(f"{key}_rate_upper"),
            metric_name=f"oposs_freeswitch_{key}_rate",
            label=label[0].upper() + label[1:],
            render_func=lambda v: f"{v:.2f}/s",
            notice_only=True,
        )


def _gateway_state(params: Mapping[str, Any], gw: Mapping[str, Any]) -> State:
    reg_state = gw.get("state")
    if reg_state in GATEWAY_OK_STATES:
        state = State.OK
    elif reg_state in GATEWAY_TRANSITIONAL_STATES:
        state = State(params["state_gateway_transitional"])
    else:
        state = State(params["state_gateway_failed"])
    if gw.get("status") == "DOWN":
        state = State.worst(state, State(params["state_gateway_ping_down"]))
    return state


def _check_gateways(params: Mapping[str, Any], gateways: Mapping[str, Mapping[str, Any]]) -> CheckResult:
    discovered: Sequence[str] = params.get("discovered_gateways") or ()
    missing = [name for name in discovered if name not in gateways]
    if not gateways and not discovered:
        return

    states = {name: _gateway_state(params, gw) for name, gw in gateways.items()}
    good = sum(1 for s in states.values() if s is State.OK)
    yield Result(state=State.OK, summary=f"Gateways: {good} of {len(gateways)} OK")
    if missing:
        yield Result(
            state=State(params["state_gateway_missing"]),
            summary=f"gateway{'s' if len(missing) > 1 else ''} missing: {', '.join(missing)}",
        )

    ping_levels = params.get("gateway_ping_upper")
    max_ping: float | None = None
    for name in sorted(gateways):
        gw = gateways[name]
        text = f"Gateway {name} ({gw.get('profile', '?')}): {gw.get('state', '?')}, " \
               f"ping {gw.get('status', '?')}"
        if gw.get("retry"):
            text += f", retry {gw['retry']}"
        state = states[name]
        if state is State.OK:
            details = [text]
            if "uptime" in gw:
                details.append(f"up {render.timespan(float(gw['uptime']))}")
            for key, _label in PROFILE_RATE_COUNTERS:
                if key in gw:
                    details.append(f"{key.replace('_', ' ')} {gw[key]}")
            yield Result(state=State.OK, notice=", ".join(details))
        else:
            yield Result(state=state, summary=text)

        ping = _number(gw.get("ping_time"))
        if ping is not None and gw.get("ping_freq"):
            max_ping = ping if max_ping is None else max(max_ping, ping)
            if _levels_active(ping_levels):
                yield from check_levels(
                    ping,
                    levels_upper=ping_levels,
                    label=f"Gateway {name} ping",
                    render_func=render.timespan,
                    notice_only=True,
                )
    if max_ping is not None:
        yield Metric("oposs_freeswitch_gateway_ping_max", max_ping)


check_plugin_oposs_freeswitch = CheckPlugin(
    name="oposs_freeswitch",
    service_name="FreeSWITCH",
    sections=["oposs_freeswitch"],
    discovery_function=discover_oposs_freeswitch,
    check_function=check_oposs_freeswitch,
    check_ruleset_name="oposs_freeswitch",
    check_default_parameters=DEFAULT_PARAMETERS,
)
