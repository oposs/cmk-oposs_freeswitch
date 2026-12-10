"""The bakery plugin turns the agent rule into the agent plugin and its config."""

import json
import sys
import types
from pathlib import Path

import pytest
from cmk.base.cee.plugins.bakery import oposs_freeswitch as bakery


def bake(conf):
    artifacts = list(bakery.get_oposs_freeswitch_files(conf))
    plugins = [a for a in artifacts if "source" in a.kwargs]
    configs = [a for a in artifacts if "lines" in a.kwargs]
    assert len(plugins) + len(configs) == len(artifacts)
    return plugins, configs


def config_json(config):
    assert config.kwargs["target"] == Path("oposs_freeswitch.json")
    assert config.kwargs["include_header"] is False
    return json.loads("\n".join(config.kwargs["lines"]))


@pytest.fixture
def password_store(monkeypatch):
    store = {"pw_id": "stored"}

    def lookup_for_bakery(pw_id):
        try:
            return store[pw_id]
        except KeyError:
            raise ValueError(f"Password '{pw_id}' not found")

    utils = types.ModuleType("cmk.utils")
    module = types.ModuleType("cmk.utils.password_store")
    module.lookup_for_bakery = lookup_for_bakery
    utils.password_store = module
    monkeypatch.setitem(sys.modules, "cmk.utils", utils)
    monkeypatch.setitem(sys.modules, "cmk.utils.password_store", module)
    return store


@pytest.mark.parametrize("conf", [None, {"deploy": False}])
def test_disabled_yields_nothing(conf):
    assert list(bakery.get_oposs_freeswitch_files(conf)) == []


def test_minimal_rule_writes_empty_config():
    plugins, configs = bake({"deploy": True})
    assert len(plugins) == 1
    assert plugins[0].kwargs["source"] == Path("oposs_freeswitch")
    assert plugins[0].kwargs["interval"] is None
    assert config_json(configs[0]) == {}


def test_full_rule():
    plugins, configs = bake({
        "deploy": True,
        "host": "127.0.0.2",
        "port": 8022,
        "password": ("cmk_postprocessed", "explicit_password", ("uuid", "s3cret")),
        "docker_container": "freeswitch",
        "timeout": 3.0,
        "interval": 300.0,
    })
    assert plugins[0].kwargs["interval"] == 300
    assert config_json(configs[0]) == {
        "host": "127.0.0.2", "port": 8022, "password": "s3cret",
        "docker_container": "freeswitch", "timeout": 3.0,
    }


def test_stored_password(password_store):
    _, configs = bake({"deploy": True,
                       "password": ("cmk_postprocessed", "stored_password", ("pw_id", ""))})
    assert config_json(configs[0])["password"] == "stored"


def test_stored_password_missing(password_store):
    with pytest.raises(ValueError, match="password store entry gone not found"):
        bake({"deploy": True, "password": ("cmk_postprocessed", "stored_password", ("gone", ""))})


def test_unsupported_password_value():
    with pytest.raises(ValueError, match="unsupported password value"):
        bake({"deploy": True, "password": ("something", "else")})
