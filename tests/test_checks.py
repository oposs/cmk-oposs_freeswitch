"""Section parser and the "FreeSWITCH" service on the Checkmk side."""

import copy
import json

import pytest
from agent_plugin import load_agent
from cmk.agent_based.v2 import IgnoreResultsError, Metric, Result, Service, State
from cmk_addons.plugins.oposs_freeswitch.agent_based import oposs_freeswitch as plugin
from fake_freeswitch import FakeEsl

NOW = 1796900000.0


@pytest.fixture(scope="module")
def payload():
    """What the agent plugin sends for the recorded FreeSWITCH answers."""
    agent = load_agent()
    agent.EVENT_SOCKET_CONFS = ()
    server = FakeEsl()
    try:
        config = dict(agent.DEFAULTS, port=server.port)
        client = agent.make_client(config)
        try:
            data = agent.collect(client)
        finally:
            client.close()
    finally:
        server.close()
    data.update(format=1, agent_version="1.2.3")
    return data


def section_of(payload):
    return plugin.parse_oposs_freeswitch([[json.dumps(payload)]])


def params(**changes):
    result = dict(plugin.DEFAULT_PARAMETERS)
    result.update(discovered_profiles=["external", "internal"],
                  discovered_gateways=["gw-backup", "gw-provider"])
    result.update(changes)
    return result


def run_check(section, parameters=None, store=None, now=NOW):
    return list(plugin._check(parameters or params(), section,
                              {} if store is None else store, now))


def results(items):
    return [i for i in items if isinstance(i, Result)]


def metrics(items):
    return {i.name: i.value for i in items if isinstance(i, Metric)}


def summary(items):
    return ", ".join(r.summary for r in results(items) if r.summary)


def worst(items):
    return State.worst(*(r.state for r in results(items)))


def healthy(payload):
    """The recorded payload with a long uptime and only working gateways."""
    data = copy.deepcopy(payload)
    data["status"]["uptime"]["days"] = 3
    del data["gateways"]["gw-backup"]
    return data


# --- parser -------------------------------------------------------------------


def test_parse_ok(payload):
    section = section_of(payload)
    assert section.error is None
    assert section.calls == 2
    assert set(section.profiles) == {"internal", "external"}
    assert section.agent_version == "1.2.3"


@pytest.mark.parametrize("table, error", [
    ([["{nope"]], "agent output is not valid JSON"),
    ([["[1]"]], "agent output is not a JSON object"),
    ([['{"format": 9}']], "unknown agent output format 9, update the agent plugin"),
    ([['{"format": 1, "error": "event socket 127.0.0.1:8021: Connection refused"}']],
     "event socket 127.0.0.1:8021: Connection refused"),
])
def test_parse_errors(table, error):
    assert plugin.parse_oposs_freeswitch(table).error == error


def test_parse_empty():
    assert plugin.parse_oposs_freeswitch([]) is None


# --- discovery ----------------------------------------------------------------


def test_discovery_remembers_profiles_and_gateways(payload):
    assert list(plugin.discover_oposs_freeswitch(section_of(payload))) == [
        Service(parameters={
            "discovered_profiles": ["external", "internal"],
            "discovered_gateways": ["gw-backup", "gw-provider"],
        })
    ]


def test_discovered_parameters_survive_the_ruleset(payload):
    # cmk-update-config passes autocheck parameters through the ruleset and
    # aborts on any key the form does not know (KeyError in the DictGroup
    # transform). Keys the check stores at discovery must be ignored_elements.
    from cmk_addons.plugins.oposs_freeswitch.rulesets import oposs_freeswitch as rulesets

    form = rulesets.rule_spec_oposs_freeswitch.parameter_form()
    (service,) = plugin.discover_oposs_freeswitch(section_of(payload))
    for key in service.parameters:
        assert key in form.ignored_elements, key


def test_discovery_on_error():
    section = plugin.Section(error="boom")
    assert list(plugin.discover_oposs_freeswitch(section)) == [
        Service(parameters={"discovered_profiles": [], "discovered_gateways": []})
    ]


# --- check --------------------------------------------------------------------


def test_check_healthy(payload):
    items = run_check(section_of(healthy(payload)), params(discovered_gateways=["gw-provider"]))
    assert worst(items) is State.OK
    assert summary(items) == (
        "ready, Sessions: 0 of 1000, Calls: 2, Registrations: 8, "
        "Profiles: 2 running, Gateways: 1 of 1 OK"
    )
    values = metrics(items)
    assert values["oposs_freeswitch_uptime"] == pytest.approx(3 * 86400 + 178.662)
    assert values["oposs_freeswitch_sessions"] == 0
    assert values["oposs_freeswitch_sessions_usage"] == 0
    assert values["oposs_freeswitch_sps"] == 0
    assert values["oposs_freeswitch_idle_cpu"] == pytest.approx(68.4667, abs=1e-3)
    assert values["oposs_freeswitch_channels"] == 4
    assert values["oposs_freeswitch_gateway_ping_max"] == pytest.approx(0.00421)
    details = [r.details for r in results(items)]
    assert "Version: 1.11.5 -release-48174155853-4bd5e80854 64bit" in details
    assert ("Profile internal: RUNNING, udp/tcp/tls, registrations 8, calls in 7, "
            "calls out 0, failed calls in 7, failed calls out 0") in details
    assert "Agent plugin version: 1.2.3" in details


def test_check_recent_restart_is_warn(payload):
    items = run_check(section_of(payload))
    uptime = [r for r in results(items) if r.summary.startswith("Uptime")]
    assert uptime[0].state is State.WARN


def test_check_failed_gateway(payload):
    items = run_check(section_of(payload), params(uptime_lower=("no_levels", None)))
    assert worst(items) is State.CRIT
    failed = [r for r in results(items) if r.state is State.CRIT]
    assert [r.summary for r in failed] == [
        "Gateway gw-backup (external): FAIL_WAIT, ping DOWN, retry 27s"]
    assert "Gateways: 1 of 2 OK" in summary(items)


def test_check_gateway_states_follow_rule(payload):
    data = copy.deepcopy(payload)
    data["gateways"]["gw-backup"].update(state="TRYING", status="UP")
    items = run_check(section_of(data), params(uptime_lower=("no_levels", None)))
    assert worst(items) is State.WARN
    items = run_check(section_of(data), params(uptime_lower=("no_levels", None),
                                               state_gateway_transitional=0))
    assert worst(items) is State.OK


def test_check_ping_down_on_registered_gateway(payload):
    data = healthy(payload)
    data["gateways"]["gw-provider"]["status"] = "DOWN"
    items = run_check(section_of(data), params(discovered_gateways=["gw-provider"]))
    assert worst(items) is State.CRIT


def test_check_missing_profile_and_gateway(payload):
    data = healthy(payload)
    del data["profiles"]["external"]
    del data["gateways"]["gw-provider"]
    items = run_check(section_of(data))
    assert worst(items) is State.CRIT
    text = summary(items)
    assert "profile not running: external" in text
    assert "gateways missing: gw-backup, gw-provider" in text
    assert "Gateways: 0 of 0 OK" in text


def test_check_gateway_ping_levels(payload):
    data = healthy(payload)
    items = run_check(section_of(data), params(discovered_gateways=["gw-provider"],
                                               gateway_ping_upper=("fixed", (0.002, 0.1))))
    assert worst(items) is State.WARN
    assert "Gateway gw-provider ping: 4 milliseconds (warn/crit at 2 milliseconds/100 milliseconds)" \
        in summary(items)


def test_check_session_usage_levels(payload):
    data = healthy(payload)
    data["status"]["sessions"]["count"]["active"] = 950
    items = run_check(section_of(data), params(discovered_gateways=["gw-provider"]))
    assert worst(items) is State.CRIT
    assert "Session usage: 95.00% (warn/crit at 80.00%/90.00%)" in summary(items)


def test_check_min_idle_cpu(payload):
    data = healthy(payload)
    data["status"]["idleCPU"] = {"used": 70.0, "allowed": 50.0}
    items = run_check(section_of(data), params(discovered_gateways=["gw-provider"]))
    assert worst(items) is State.CRIT
    assert "Idle CPU below min-idle-cpu 70.00%, new sessions are refused" in summary(items)


def test_check_not_ready(payload):
    data = healthy(payload)
    data["status"]["systemStatus"] = "not ready"
    items = run_check(section_of(data), params(discovered_gateways=["gw-provider"]))
    assert worst(items) is State.CRIT
    assert summary(items).startswith("system status: not ready")


def test_check_agent_error():
    items = run_check(plugin.Section(error="event socket 127.0.0.1:8021: timeout"))
    assert items == [Result(state=State.CRIT, summary="event socket 127.0.0.1:8021: timeout")]


def test_check_without_sofia(payload):
    data = healthy(payload)
    del data["profiles"], data["gateways"]
    data["sofia_error"] = "sofia xmlstatus: unexpected answer: -ERR sofia Command not found!"
    items = run_check(section_of(data))
    assert worst(items) is State.WARN
    assert "Sofia: sofia xmlstatus: unexpected answer" in summary(items)


def test_check_call_rates(payload):
    store = {}
    first = healthy(payload)
    run_check(section_of(first), params(discovered_gateways=["gw-provider"]), store, NOW)
    second = copy.deepcopy(first)
    second["profiles"]["internal"]["calls_in"] += 60
    second["profiles"]["internal"]["failed_calls_in"] += 30
    second["profiles"]["external"]["calls_out"] += 6
    items = run_check(section_of(second),
                      params(discovered_gateways=["gw-provider"],
                             failed_calls_in_rate_upper=("fixed", (0.1, 1.0))),
                      store, NOW + 60)
    values = metrics(items)
    assert values["oposs_freeswitch_calls_in_rate"] == pytest.approx(1.0)
    assert values["oposs_freeswitch_failed_calls_in_rate"] == pytest.approx(0.5)
    assert values["oposs_freeswitch_calls_out_rate"] == pytest.approx(0.1)
    assert values["oposs_freeswitch_failed_calls_out_rate"] == 0
    assert worst(items) is State.WARN


def test_check_call_rates_skip_after_profile_restart(payload):
    store = {}
    first = healthy(payload)
    first["profiles"]["internal"]["calls_in"] = 100
    run_check(section_of(first), params(discovered_gateways=["gw-provider"]), store, NOW)
    second = healthy(payload)
    second["profiles"]["internal"]["calls_in"] = 2
    items = run_check(section_of(second), params(discovered_gateways=["gw-provider"]),
                      store, NOW + 60)
    assert "oposs_freeswitch_calls_in_rate" not in metrics(items)
    assert "oposs_freeswitch_calls_out_rate" in metrics(items)


def test_check_entry_point_uses_value_store(payload, monkeypatch):
    store = {}
    monkeypatch.setattr(plugin, "get_value_store", lambda: store)
    items = list(plugin.check_oposs_freeswitch(params(), section_of(payload)))
    assert results(items)
    assert any(key.startswith("profile.internal.") for key in store)


def test_ignore_results_error_is_not_raised(payload):
    # get_rate raises GetRateError (an IgnoreResultsError) on the first run;
    # the check catches it and still reports everything else.
    try:
        run_check(section_of(payload))
    except IgnoreResultsError:  # pragma: no cover
        pytest.fail("first run must not raise")
