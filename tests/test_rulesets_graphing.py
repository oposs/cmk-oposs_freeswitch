"""The ruleset and the graphing definitions agree with the check."""

import ast
import pathlib

from cmk.graphing.v1.graphs import Graph
from cmk.graphing.v1.metrics import Metric
from cmk.graphing.v1.perfometers import Perfometer
from cmk.rulesets.v1.form_specs import ServiceState, SimpleLevels
from cmk.rulesets.v1.rule_specs import AgentConfig, CheckParameters, HostCondition
from cmk_addons.plugins.oposs_freeswitch.agent_based import oposs_freeswitch as plugin
from cmk_addons.plugins.oposs_freeswitch.graphing import oposs_freeswitch as graphing
from cmk_addons.plugins.oposs_freeswitch.rulesets import bakery as bakery_rules
from cmk_addons.plugins.oposs_freeswitch.rulesets import oposs_freeswitch as rulesets

CHECK_SOURCE = pathlib.Path(plugin.__file__).read_text()


def elements():
    return rulesets.rule_spec_oposs_freeswitch.parameter_form().elements


def test_ruleset_name_matches_check():
    spec = rulesets.rule_spec_oposs_freeswitch
    assert isinstance(spec, CheckParameters)
    assert spec.name == plugin.check_plugin_oposs_freeswitch.check_ruleset_name
    assert isinstance(spec.condition, HostCondition)


def test_ruleset_keys_match_defaults():
    assert set(elements()) == set(plugin.DEFAULT_PARAMETERS)
    assert not any(e.required for e in elements().values())


def test_ruleset_prefills_match_active_defaults():
    for key, default in plugin.DEFAULT_PARAMETERS.items():
        form = elements()[key].parameter_form
        if isinstance(form, SimpleLevels):
            assert default[0] in ("fixed", "no_levels"), key
            if default[0] == "fixed":
                assert form.prefill_fixed_levels.value == default[1], key
        else:
            assert isinstance(form, ServiceState), key
            assert form.prefill.value == default, key


def test_defaults_never_plain_none():
    assert None not in plugin.DEFAULT_PARAMETERS.values()


def _metric_names_in_check():
    names = set()
    for node in ast.walk(ast.parse(CHECK_SOURCE)):
        if isinstance(node, ast.Constant) and isinstance(node.value, str) \
                and node.value.startswith("oposs_freeswitch_"):
            names.add(node.value)
        if isinstance(node, ast.JoinedStr):
            text = "".join(v.value for v in node.values if isinstance(v, ast.Constant))
            if text.startswith("oposs_freeswitch_"):
                names.add(text)
    return names


def test_every_check_metric_is_defined():
    defined = {m.name for m in vars(graphing).values() if isinstance(m, Metric)}
    used = _metric_names_in_check()
    # f"oposs_freeswitch_{key}_rate" expands to the four call rate metrics
    used -= {"oposs_freeswitch__rate", "oposs_freeswitch_"}
    used |= {f"oposs_freeswitch_{key}_rate" for key, _ in plugin.PROFILE_RATE_COUNTERS}
    assert used <= defined
    assert all(name.startswith("oposs_freeswitch_") for name in defined)


def test_graphs_use_defined_metrics_and_prefixed_names():
    defined = {m.name for m in vars(graphing).values() if isinstance(m, Metric)}
    objects = [o for o in vars(graphing).values() if isinstance(o, (Graph, Perfometer))]
    assert objects
    for obj in objects:
        assert obj.name.startswith("oposs_freeswitch")
        lines = list(getattr(obj, "simple_lines", ())) + list(getattr(obj, "segments", ()))
        assert set(lines) <= defined, obj.name


def test_bakery_rule():
    spec = bakery_rules.rule_spec_oposs_freeswitch_bakery
    assert isinstance(spec, AgentConfig)
    assert spec.name == "oposs_freeswitch"
    assert set(spec.parameter_form().elements) == {
        "deploy", "host", "port", "password", "docker_container", "timeout", "interval"}
