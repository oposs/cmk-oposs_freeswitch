"""Levels rule "FreeSWITCH" for the "FreeSWITCH" service."""

from cmk.rulesets.v1 import Help, Title
from cmk.rulesets.v1.form_specs import (
    DefaultValue,
    DictElement,
    DictGroup,
    Dictionary,
    Float,
    Integer,
    LevelDirection,
    ServiceState,
    SimpleLevels,
    TimeMagnitude,
    TimeSpan,
)
from cmk.rulesets.v1.rule_specs import CheckParameters, HostCondition, Topic

_SERVER = DictGroup(title=Title("Server"))
_CALLS = DictGroup(title=Title("Calls and registrations"))
_SOFIA = DictGroup(title=Title("Sofia profiles and gateways"))


def _count_levels(title: Title, direction: LevelDirection, prefill: tuple[int, int]) -> SimpleLevels:
    return SimpleLevels(
        title=title,
        level_direction=direction,
        form_spec_template=Integer(),
        prefill_fixed_levels=DefaultValue(prefill),
    )


def _percent_levels(title: Title, direction: LevelDirection, prefill: tuple[float, float]) -> SimpleLevels:
    return SimpleLevels(
        title=title,
        level_direction=direction,
        form_spec_template=Float(unit_symbol="%"),
        prefill_fixed_levels=DefaultValue(prefill),
    )


def _rate_levels(title: Title) -> SimpleLevels:
    return SimpleLevels(
        title=title,
        level_direction=LevelDirection.UPPER,
        form_spec_template=Float(unit_symbol="/s"),
        prefill_fixed_levels=DefaultValue((0.1, 1.0)),
    )


def _state(title: Title, help_text: Help, prefill: int) -> ServiceState:
    return ServiceState(title=title, help_text=help_text, prefill=DefaultValue(prefill))


def _parameter_form() -> Dictionary:
    return Dictionary(
        help_text=Help(
            "Levels and states of the FreeSWITCH service. Without a rule the service "
            "is WARN for 10 minutes after a restart, WARN at 80 % and CRIT at 90 % of "
            "the session limits, WARN below 10 % and CRIT below 5 % idle CPU, WARN at "
            "200 ms and CRIT at 500 ms gateway ping time, and CRIT for a failed gateway "
            "or a profile that no longer runs. FreeSWITCH counts every unanswered call "
            "as failed, so failed calls have no default levels."
        ),
        # Discovery stores the profiles and gateways it saw in the autochecks.
        # They are not configurable, but cmk-update-config passes autocheck
        # parameters through this form and aborts on keys it does not know.
        ignored_elements=("discovered_profiles", "discovered_gateways"),
        elements={
            "uptime_lower": DictElement(
                group=_SERVER,
                parameter_form=SimpleLevels(
                    title=Title("Lower levels for the uptime"),
                    help_text=Help("Default: WARN while FreeSWITCH runs for less than 10 minutes."),
                    level_direction=LevelDirection.LOWER,
                    form_spec_template=TimeSpan(
                        displayed_magnitudes=[TimeMagnitude.DAY, TimeMagnitude.HOUR,
                                              TimeMagnitude.MINUTE, TimeMagnitude.SECOND],
                    ),
                    prefill_fixed_levels=DefaultValue((600.0, 0.0)),
                ),
            ),
            "sessions_usage_upper": DictElement(
                group=_SERVER,
                parameter_form=_percent_levels(
                    Title("Upper levels for active sessions in percent of max-sessions"),
                    LevelDirection.UPPER,
                    (80.0, 90.0),
                ),
            ),
            "sps_usage_upper": DictElement(
                group=_SERVER,
                parameter_form=_percent_levels(
                    Title("Upper levels for sessions per second in percent of sessions-per-second"),
                    LevelDirection.UPPER,
                    (80.0, 90.0),
                ),
            ),
            "idle_cpu_lower": DictElement(
                group=_SERVER,
                parameter_form=_percent_levels(
                    Title("Lower levels for the idle CPU"),
                    LevelDirection.LOWER,
                    (10.0, 5.0),
                ),
            ),
            "state_not_ready": DictElement(
                group=_SERVER,
                parameter_form=_state(
                    Title("State when FreeSWITCH is not ready"),
                    Help("FreeSWITCH reports a system status other than ready, for example "
                         "while it starts or shuts down."),
                    ServiceState.CRIT,
                ),
            ),
            "calls_upper": DictElement(
                group=_CALLS,
                parameter_form=_count_levels(
                    Title("Upper levels for calls"), LevelDirection.UPPER, (100, 200),
                ),
            ),
            "channels_upper": DictElement(
                group=_CALLS,
                parameter_form=_count_levels(
                    Title("Upper levels for channels"), LevelDirection.UPPER, (200, 400),
                ),
            ),
            "registrations_lower": DictElement(
                group=_CALLS,
                parameter_form=_count_levels(
                    Title("Lower levels for SIP registrations"), LevelDirection.LOWER, (1, 0),
                ),
            ),
            "registrations_upper": DictElement(
                group=_CALLS,
                parameter_form=_count_levels(
                    Title("Upper levels for SIP registrations"), LevelDirection.UPPER, (1000, 2000),
                ),
            ),
            "failed_calls_in_rate_upper": DictElement(
                group=_CALLS,
                parameter_form=_rate_levels(Title("Upper levels for failed inbound calls per second")),
            ),
            "failed_calls_out_rate_upper": DictElement(
                group=_CALLS,
                parameter_form=_rate_levels(Title("Upper levels for failed outbound calls per second")),
            ),
            "gateway_ping_upper": DictElement(
                group=_SOFIA,
                parameter_form=SimpleLevels(
                    title=Title("Upper levels for the gateway ping time"),
                    help_text=Help("Applies to each gateway with ping enabled."),
                    level_direction=LevelDirection.UPPER,
                    form_spec_template=TimeSpan(
                        displayed_magnitudes=[TimeMagnitude.SECOND, TimeMagnitude.MILLISECOND],
                    ),
                    prefill_fixed_levels=DefaultValue((0.2, 0.5)),
                ),
            ),
            "state_profile_missing": DictElement(
                group=_SOFIA,
                parameter_form=_state(
                    Title("State when a Sofia profile does not run"),
                    Help("A profile seen at service discovery no longer runs. Run a service "
                         "discovery after removing a profile on purpose."),
                    ServiceState.CRIT,
                ),
            ),
            "state_gateway_failed": DictElement(
                group=_SOFIA,
                parameter_form=_state(
                    Title("State when a gateway registration failed"),
                    Help("Registration states FAILED, FAIL_WAIT, EXPIRED, TIMEOUT and DOWN."),
                    ServiceState.CRIT,
                ),
            ),
            "state_gateway_transitional": DictElement(
                group=_SOFIA,
                parameter_form=_state(
                    Title("State when a gateway is registering"),
                    Help("Registration states UNREGED, TRYING, REGISTER and UNREGISTER."),
                    ServiceState.WARN,
                ),
            ),
            "state_gateway_ping_down": DictElement(
                group=_SOFIA,
                parameter_form=_state(
                    Title("State when a gateway does not answer pings"),
                    Help("The gateway has ping enabled and FreeSWITCH marks it DOWN."),
                    ServiceState.CRIT,
                ),
            ),
            "state_gateway_missing": DictElement(
                group=_SOFIA,
                parameter_form=_state(
                    Title("State when a gateway is missing"),
                    Help("A gateway seen at service discovery is gone, usually because its "
                         "profile does not run. Run a service discovery after removing a "
                         "gateway on purpose."),
                    ServiceState.CRIT,
                ),
            ),
        },
    )


rule_spec_oposs_freeswitch = CheckParameters(
    name="oposs_freeswitch",
    title=Title("FreeSWITCH"),
    topic=Topic.APPLICATIONS,
    parameter_form=_parameter_form,
    condition=HostCondition(),
)
