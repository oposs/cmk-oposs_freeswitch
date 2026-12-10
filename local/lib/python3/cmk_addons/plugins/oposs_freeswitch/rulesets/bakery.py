"""Agent bakery rule: deploy and configure the FreeSWITCH agent plugin."""

from cmk.rulesets.v1 import Help, Label, Message, Title
from cmk.rulesets.v1.form_specs import (
    BooleanChoice,
    DefaultValue,
    DictElement,
    Dictionary,
    Float,
    Integer,
    Password,
    String,
    TimeMagnitude,
    TimeSpan,
    validators,
)
from cmk.rulesets.v1.rule_specs import AgentConfig, Topic


def _parameter_form() -> Dictionary:
    return Dictionary(
        help_text=Help(
            "Deploys the agent plugin oposs_freeswitch, which queries FreeSWITCH over "
            "its event socket. Without address, port or password the plugin reads them "
            "from event_socket.conf.xml of FreeSWITCH and falls back to 127.0.0.1, 8021 "
            "and ClueCon."
        ),
        elements={
            "deploy": DictElement(
                required=True,
                parameter_form=BooleanChoice(
                    title=Title("Deploy the FreeSWITCH plugin"),
                    label=Label("Deploy"),
                    prefill=DefaultValue(True),
                ),
            ),
            "host": DictElement(
                parameter_form=String(
                    title=Title("Event socket address"),
                    prefill=DefaultValue("127.0.0.1"),
                    custom_validate=(validators.LengthInRange(min_value=1),),
                ),
            ),
            "port": DictElement(
                parameter_form=Integer(
                    title=Title("Event socket port"),
                    prefill=DefaultValue(8021),
                    custom_validate=(validators.NetworkPort(),),
                ),
            ),
            "password": DictElement(
                parameter_form=Password(
                    title=Title("Event socket password"),
                ),
            ),
            "docker_container": DictElement(
                parameter_form=String(
                    title=Title("Docker container"),
                    help_text=Help(
                        "Run fs_cli in this container with \"docker exec\" instead of "
                        "connecting to the event socket. Only needed when the host cannot "
                        "reach the event socket of the container. A container with host "
                        "networking or a published port 8021 needs no entry."
                    ),
                    custom_validate=(validators.LengthInRange(min_value=1),),
                ),
            ),
            "timeout": DictElement(
                parameter_form=Float(
                    title=Title("Timeout"),
                    unit_symbol="s",
                    prefill=DefaultValue(5.0),
                    custom_validate=(
                        validators.NumberInRange(
                            min_value=0.5,
                            max_value=60.0,
                            error_msg=Message("The timeout must be between 0.5 and 60 seconds."),
                        ),
                    ),
                ),
            ),
            "interval": DictElement(
                parameter_form=TimeSpan(
                    title=Title("Run asynchronously"),
                    help_text=Help(
                        "Run the plugin at most once per interval and cache its output. "
                        "Without this setting it runs at every agent run."
                    ),
                    displayed_magnitudes=[TimeMagnitude.MINUTE, TimeMagnitude.SECOND],
                    prefill=DefaultValue(300.0),
                    custom_validate=(validators.NumberInRange(min_value=60.0),),
                ),
            ),
        },
    )


rule_spec_oposs_freeswitch_bakery = AgentConfig(
    name="oposs_freeswitch",
    title=Title("FreeSWITCH (Linux)"),
    topic=Topic.APPLICATIONS,
    parameter_form=_parameter_form,
)
