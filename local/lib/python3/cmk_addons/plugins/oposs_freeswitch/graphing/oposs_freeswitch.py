"""Metrics, graphs and perfometer of the "FreeSWITCH" service."""

from cmk.graphing.v1 import Title
from cmk.graphing.v1.graphs import Graph, MinimalRange
from cmk.graphing.v1.metrics import (
    Color,
    DecimalNotation,
    Metric,
    StrictPrecision,
    TimeNotation,
    Unit,
)
from cmk.graphing.v1.perfometers import Closed, FocusRange, Open, Perfometer

UNIT_COUNT = Unit(DecimalNotation(""), StrictPrecision(0))
UNIT_PER_SECOND = Unit(DecimalNotation("/s"))
UNIT_PERCENT = Unit(DecimalNotation("%"))
UNIT_TIME = Unit(TimeNotation())

metric_oposs_freeswitch_uptime = Metric(
    name="oposs_freeswitch_uptime",
    title=Title("FreeSWITCH uptime"),
    unit=UNIT_TIME,
    color=Color.GREEN,
)
metric_oposs_freeswitch_sessions = Metric(
    name="oposs_freeswitch_sessions",
    title=Title("Active sessions"),
    unit=UNIT_COUNT,
    color=Color.BLUE,
)
metric_oposs_freeswitch_calls = Metric(
    name="oposs_freeswitch_calls",
    title=Title("Calls"),
    unit=UNIT_COUNT,
    color=Color.GREEN,
)
metric_oposs_freeswitch_channels = Metric(
    name="oposs_freeswitch_channels",
    title=Title("Channels"),
    unit=UNIT_COUNT,
    color=Color.ORANGE,
)
metric_oposs_freeswitch_registrations = Metric(
    name="oposs_freeswitch_registrations",
    title=Title("SIP registrations"),
    unit=UNIT_COUNT,
    color=Color.PURPLE,
)
metric_oposs_freeswitch_sessions_usage = Metric(
    name="oposs_freeswitch_sessions_usage",
    title=Title("Session usage"),
    unit=UNIT_PERCENT,
    color=Color.BLUE,
)
metric_oposs_freeswitch_sps_usage = Metric(
    name="oposs_freeswitch_sps_usage",
    title=Title("Sessions per second usage"),
    unit=UNIT_PERCENT,
    color=Color.ORANGE,
)
metric_oposs_freeswitch_sps = Metric(
    name="oposs_freeswitch_sps",
    title=Title("Sessions per second"),
    unit=UNIT_PER_SECOND,
    color=Color.CYAN,
)
metric_oposs_freeswitch_idle_cpu = Metric(
    name="oposs_freeswitch_idle_cpu",
    title=Title("Idle CPU"),
    unit=UNIT_PERCENT,
    color=Color.GREEN,
)
metric_oposs_freeswitch_calls_in_rate = Metric(
    name="oposs_freeswitch_calls_in_rate",
    title=Title("Inbound calls"),
    unit=UNIT_PER_SECOND,
    color=Color.BLUE,
)
metric_oposs_freeswitch_calls_out_rate = Metric(
    name="oposs_freeswitch_calls_out_rate",
    title=Title("Outbound calls"),
    unit=UNIT_PER_SECOND,
    color=Color.GREEN,
)
metric_oposs_freeswitch_failed_calls_in_rate = Metric(
    name="oposs_freeswitch_failed_calls_in_rate",
    title=Title("Failed inbound calls"),
    unit=UNIT_PER_SECOND,
    color=Color.RED,
)
metric_oposs_freeswitch_failed_calls_out_rate = Metric(
    name="oposs_freeswitch_failed_calls_out_rate",
    title=Title("Failed outbound calls"),
    unit=UNIT_PER_SECOND,
    color=Color.ORANGE,
)
metric_oposs_freeswitch_gateway_ping_max = Metric(
    name="oposs_freeswitch_gateway_ping_max",
    title=Title("Highest gateway ping time"),
    unit=UNIT_TIME,
    color=Color.PURPLE,
)

graph_oposs_freeswitch_sessions = Graph(
    name="oposs_freeswitch_sessions",
    title=Title("FreeSWITCH sessions and calls"),
    simple_lines=[
        "oposs_freeswitch_sessions",
        "oposs_freeswitch_channels",
        "oposs_freeswitch_calls",
    ],
    minimal_range=MinimalRange(0, 1),
    optional=["oposs_freeswitch_channels", "oposs_freeswitch_calls"],
)
graph_oposs_freeswitch_usage = Graph(
    name="oposs_freeswitch_usage",
    title=Title("FreeSWITCH limits usage"),
    simple_lines=[
        "oposs_freeswitch_sessions_usage",
        "oposs_freeswitch_sps_usage",
    ],
    minimal_range=MinimalRange(0, 100),
    optional=["oposs_freeswitch_sps_usage"],
)
graph_oposs_freeswitch_call_rates = Graph(
    name="oposs_freeswitch_call_rates",
    title=Title("FreeSWITCH Sofia calls"),
    simple_lines=[
        "oposs_freeswitch_calls_in_rate",
        "oposs_freeswitch_calls_out_rate",
        "oposs_freeswitch_failed_calls_in_rate",
        "oposs_freeswitch_failed_calls_out_rate",
    ],
    minimal_range=MinimalRange(0, 0.1),
)

perfometer_oposs_freeswitch = Perfometer(
    name="oposs_freeswitch",
    focus_range=FocusRange(Closed(0), Open(50)),
    segments=["oposs_freeswitch_calls"],
)
