"""The agent plugin: config, event socket client, docker fallback, parsers."""

import ast
import json
import os
import socket
import stat
import sys

import pytest
from agent_plugin import load_agent
from fake_freeswitch import DATA, FakeEsl, recorded_answers

agent = load_agent()


@pytest.fixture
def esl():
    server = FakeEsl()
    yield server
    server.close()


def write_config(tmp_path, **values):
    path = tmp_path / "oposs_freeswitch.json"
    path.write_text(json.dumps(values))
    return str(path)


def no_event_socket_conf(monkeypatch):
    monkeypatch.setattr(agent, "EVENT_SOCKET_CONFS", ())


# --- whole runs against the fake event socket --------------------------------


def test_run_collects_everything(esl, tmp_path, monkeypatch):
    no_event_socket_conf(monkeypatch)
    out = agent.run(write_config(tmp_path, port=esl.port))
    assert "error" not in out
    assert out["format"] == 1
    assert out["source"] == f"127.0.0.1:{esl.port}"
    assert out["status"]["systemStatus"] == "ready"
    assert (out["calls"], out["channels"], out["registrations"]) == (2, 4, 8)
    assert set(out["profiles"]) == {"internal", "external"}
    internal = out["profiles"]["internal"]
    assert internal["state"] == "RUNNING"
    assert internal["transports"] == ["udp/tcp", "tls"]
    assert internal["registrations"] == 8
    assert internal["failed_calls_in"] == 7
    assert set(out["gateways"]) == {"gw-provider", "gw-backup"}
    provider = out["gateways"]["gw-provider"]
    assert provider["state"] == "REGED"
    assert provider["status"] == "UP"
    assert provider["ping_time"] == pytest.approx(0.00421)
    assert provider["uptime"] == pytest.approx(176.508579)
    assert out["gateways"]["gw-backup"]["retry"] == "27s"
    assert esl.served.wait(5)
    assert esl.commands[0] == "auth ClueCon"
    assert esl.commands[-1] == "exit"


def test_run_wrong_password(esl, tmp_path, monkeypatch):
    no_event_socket_conf(monkeypatch)
    out = agent.run(write_config(tmp_path, port=esl.port, password="wrong"))
    assert out["error"] == f"event socket 127.0.0.1:{esl.port}: authentication failed (password wrong)"


def test_run_connection_refused(tmp_path, monkeypatch):
    no_event_socket_conf(monkeypatch)
    with socket.socket() as unused:
        unused.bind(("127.0.0.1", 0))
        port = unused.getsockname()[1]
    out = agent.run(write_config(tmp_path, port=port))
    assert out["error"].startswith(f"event socket 127.0.0.1:{port}: ")
    assert "refused" in out["error"].lower()


def test_run_without_mod_sofia(tmp_path, monkeypatch):
    no_event_socket_conf(monkeypatch)
    answers = {k: v for k, v in recorded_answers().items() if not k.startswith("sofia")}
    server = FakeEsl(answers=answers)
    try:
        out = agent.run(write_config(tmp_path, port=server.port))
    finally:
        server.close()
    assert "error" not in out
    assert out["sofia_error"] == "sofia xmlstatus: unexpected answer: -ERR sofia Command not found!"
    assert "profiles" not in out


def test_run_bad_config(tmp_path):
    path = tmp_path / "oposs_freeswitch.json"
    path.write_text("{not json")
    out = agent.run(str(path))
    assert out["error"].startswith(f"cannot read config {path}: ")


def test_main_prints_section(esl, tmp_path, monkeypatch, capsys):
    no_event_socket_conf(monkeypatch)
    write_config(tmp_path, port=esl.port)
    monkeypatch.setenv("MK_CONFDIR", str(tmp_path))
    assert agent.main() == 0
    header, payload = capsys.readouterr().out.splitlines()
    assert header == "<<<oposs_freeswitch:sep(0)>>>"
    assert json.loads(payload)["calls"] == 2


# --- configuration -----------------------------------------------------------


def test_config_defaults_when_missing(tmp_path):
    assert agent.load_config(str(tmp_path / "missing.json")) == agent.DEFAULTS


def test_config_tightens_permissions(tmp_path):
    path = write_config(tmp_path, password="secret")
    os.chmod(path, 0o644)
    config = agent.load_config(path)
    assert config["password"] == "secret"
    assert stat.S_IMODE(os.stat(path).st_mode) == 0o600


def test_config_bad_value(tmp_path):
    with pytest.raises(agent.CollectError, match="bad value for port"):
        agent.load_config(write_config(tmp_path, port="eighty"))


def test_event_socket_conf(tmp_path):
    conf = tmp_path / "event_socket.conf.xml"
    conf.write_text(
        '<configuration name="event_socket.conf"><settings>'
        '<param name="listen-ip" value="::"/>'
        '<param name="listen-port" value="8022"/>'
        '<param name="password" value="s3cret"/>'
        "</settings></configuration>"
    )
    found = agent.read_event_socket_conf([str(tmp_path / "missing.xml"), str(conf)])
    assert found == {"host": "::1", "port": 8022, "password": "s3cret"}


def test_resolve_target_order():
    config = dict(agent.DEFAULTS)
    from_file = {"host": "10.0.0.1", "port": 8022, "password": "file"}
    assert agent.resolve_esl_target(config, from_file) == from_file
    config.update(host="10.0.0.2", password="rule")
    assert agent.resolve_esl_target(config, from_file) == {
        "host": "10.0.0.2", "port": 8022, "password": "rule"}
    assert agent.resolve_esl_target(dict(agent.DEFAULTS), {}) == {
        "host": "127.0.0.1", "port": 8021, "password": "ClueCon"}


@pytest.mark.parametrize("listen_ip, expected", [
    ("0.0.0.0", "127.0.0.1"), ("::", "::1"), ("[::]", "::1"),
    ("127.0.0.1", "127.0.0.1"), ("[::1]", "::1"), ("192.0.2.1", "192.0.2.1"),
])
def test_connect_address(listen_ip, expected):
    assert agent.connect_address(listen_ip) == expected


# --- docker fallback ---------------------------------------------------------


@pytest.fixture
def fake_docker(tmp_path):
    """A docker command that answers like 'docker exec <c> fs_cli -x <cmd>'."""
    answers = tmp_path / "answers.json"
    answers.write_text(json.dumps(recorded_answers()))
    script = tmp_path / "docker"
    script.write_text(
        f"#!{sys.executable}\n"
        "import json, sys\n"
        f"answers = json.load(open({str(answers)!r}))\n"
        "args = sys.argv[1:]\n"
        "assert args[:4] == ['exec', 'fs', 'fs_cli', '-x'], args\n"
        "if args[4] not in answers:\n"
        "    sys.stdout.write('-ERR %s Command not found!\\n' % args[4])\n"
        "else:\n"
        "    sys.stdout.write(answers[args[4]])\n"
    )
    script.chmod(0o755)
    return str(script)


def test_run_docker_container(fake_docker, tmp_path):
    out = agent.run(write_config(tmp_path, docker_container="fs", docker_cmd=fake_docker))
    assert "error" not in out
    assert out["source"] == "container fs"
    assert out["registrations"] == 8
    assert out["gateways"]["gw-backup"]["state"] == "FAIL_WAIT"


def test_run_docker_failure(tmp_path):
    script = tmp_path / "docker"
    script.write_text("#!/bin/sh\necho 'Error response from daemon: No such container: fs' >&2\nexit 1\n")
    script.chmod(0o755)
    out = agent.run(write_config(tmp_path, docker_container="fs", docker_cmd=str(script)))
    assert out["error"] == "container fs: Error response from daemon: No such container: fs"


def test_run_docker_missing(tmp_path):
    out = agent.run(write_config(tmp_path, docker_container="fs",
                                 docker_cmd=str(tmp_path / "nodocker")))
    assert out["error"] == f"container fs: command {tmp_path / 'nodocker'} not found"


# --- parsers -----------------------------------------------------------------


def test_parse_status_error():
    with pytest.raises(agent.CollectError, match="status: The command returned an error"):
        agent.parse_status('{"command":"status","status":"error","message":"The command returned an error"}')
    with pytest.raises(agent.CollectError, match="status: unexpected answer: -ERR"):
        agent.parse_status("-ERR No JSON supplied.\n")


@pytest.mark.parametrize("text, expected", [("\n0 total.\n", 0), ("\n17 total.\n", 17), ("-ERR x\n", None)])
def test_parse_count(text, expected):
    assert agent.parse_count(text) == expected


def test_parse_profiles_ignores_aliases():
    profiles = agent.parse_profiles((DATA / "sofia_xmlstatus.xml").read_text())
    assert profiles == {
        "external": {"state": "RUNNING", "in_use": 0, "transports": ["udp/tcp", "tls"]},
        "internal": {"state": "RUNNING", "in_use": 0, "transports": ["udp/tcp", "tls"]},
    }


def test_parse_profiles_with_gateway_retry_text():
    # cmd_xml_status writes " (retry: 12s)" as text after a failed <gateway>
    text = ('<?xml version="1.0" encoding="ISO-8859-1"?>\n<profiles>\n'
            "<profile>\n<name>external</name>\n<type>profile</type>\n<data>x</data>\n"
            "<state>RUNNING (2) (WS)</state>\n</profile>\n"
            "<gateway>\n<name>gw</name>\n<type>gateway</type>\n<data>x</data>\n"
            "<state>FAILED</state>\n</gateway>\n (retry: 12s)\n</profiles>\n")
    assert agent.parse_profiles(text) == {
        "external": {"state": "RUNNING", "in_use": 2, "transports": ["ws"]}}


def test_parse_profile_info_missing():
    assert agent.parse_profile_info("Invalid Profile!\n") == {}


def test_parse_gateways_empty():
    assert agent.parse_gateways('<?xml version="1.0"?>\n<gateways>\n</gateways>\n') == {}


def test_agent_runs_on_old_python_syntax():
    # The plugin must stay importable on Python 3.6: no walrus, no match.
    source = agent.__loader__.get_source(agent.__name__)
    assert ":=" not in source
    assert "\nmatch " not in source
    ast.parse(source, feature_version=(3, 6))


def test_section_is_one_line(esl, tmp_path, monkeypatch, capsys):
    no_event_socket_conf(monkeypatch)
    write_config(tmp_path, port=esl.port)
    monkeypatch.setenv("MK_CONFDIR", str(tmp_path))
    agent.main()
    assert len(capsys.readouterr().out.splitlines()) == 2
