"""Agent bakery plugin: deploys the FreeSWITCH agent plugin and its JSON config.

The rule is "FreeSWITCH (Linux)" (rulesets/bakery.py of the oposs_freeswitch
plugin). The agent plugin reads $MK_CONFDIR/oposs_freeswitch.json; keys left
out fall back to event_socket.conf.xml and then to its defaults.
"""

import json
from collections.abc import Iterator, Mapping
from pathlib import Path
from typing import Any

from cmk.base.plugins.bakery.bakery_api.v1 import (
    OS,
    Plugin,
    PluginConfig,
    register,
)


def password_from_conf(value: Any) -> str | None:
    """Return the plain password for a value of the rule's Password field.

    Checkmk 2.4 cmk-rulesets Password values:
      ("cmk_postprocessed", "explicit_password", (<password-id>, <password>))
      ("cmk_postprocessed", "stored_password", (<password-store-id>, ""))
    A stored password is resolved with cmk.utils.password_store
    .lookup_for_bakery(id), which raises ValueError when the id is missing.
    A plain str is accepted as well (hand-written rule values).
    The error messages never contain the password.
    """
    if value is None:
        return None
    if isinstance(value, str):
        return value
    if (
        isinstance(value, tuple)
        and len(value) == 3
        and value[0] == "cmk_postprocessed"
        and isinstance(value[2], tuple)
        and len(value[2]) == 2
    ):
        kind, (pw_id, password) = value[1], value[2]
        if kind == "explicit_password":
            return str(password)
        if kind == "stored_password":
            return _lookup_stored_password(str(pw_id))
    raise ValueError("unsupported password value in the FreeSWITCH agent rule")


def _lookup_stored_password(pw_id: str) -> str:
    # Imported here: cmk.utils only exists on a Checkmk site.
    from cmk.utils.password_store import lookup_for_bakery

    try:
        return lookup_for_bakery(pw_id)
    except ValueError:
        raise ValueError(f"password store entry {pw_id} not found") from None


def agent_config(conf: Mapping[str, Any]) -> dict[str, Any]:
    cfg: dict[str, Any] = {}
    if conf.get("host"):
        cfg["host"] = str(conf["host"])
    if conf.get("port"):
        cfg["port"] = int(conf["port"])
    if conf.get("timeout"):
        cfg["timeout"] = float(conf["timeout"])
    if conf.get("docker_container"):
        cfg["docker_container"] = str(conf["docker_container"])
    password = password_from_conf(conf.get("password"))
    if password is not None:
        cfg["password"] = password
    return cfg


def get_oposs_freeswitch_files(
    conf: Mapping[str, Any] | None,
) -> Iterator[Plugin | PluginConfig]:
    if conf is None or not conf.get("deploy", True):
        return
    interval = conf.get("interval")
    yield Plugin(
        base_os=OS.LINUX,
        source=Path("oposs_freeswitch"),
        interval=None if interval is None else int(interval),
    )
    yield PluginConfig(
        base_os=OS.LINUX,
        lines=json.dumps(agent_config(conf), indent=2).splitlines(),
        target=Path("oposs_freeswitch.json"),
        include_header=False,
    )


register.bakery_plugin(
    name="oposs_freeswitch",
    files_function=get_oposs_freeswitch_files,
)
