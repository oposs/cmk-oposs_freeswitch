# Checkmk FreeSWITCH Plugin

[![CI](https://github.com/oposs/cmk-oposs_freeswitch/actions/workflows/ci.yml/badge.svg)](https://github.com/oposs/cmk-oposs_freeswitch/actions/workflows/ci.yml)
[![Release](https://img.shields.io/github/v/release/oposs/cmk-oposs_freeswitch)](https://github.com/oposs/cmk-oposs_freeswitch/releases/latest)

Monitors FreeSWITCH through its event socket. An agent plugin on the
FreeSWITCH host logs in to the event socket, runs a few read-only API
commands and passes the result to Checkmk. The plugin speaks the event
socket protocol itself and needs only the Python 3 standard library. It
works for FreeSWITCH installed on the host and for FreeSWITCH in a
container.

## Features

- One service, `FreeSWITCH`, per host.
- System status, version and uptime.
- Active sessions against max-sessions, sessions per second against
  sessions-per-second, session peaks, idle CPU against min-idle-cpu.
- Calls, channels and SIP registrations.
- Sofia profiles: state, transports, registrations, inbound and outbound
  calls and failed calls.
- Sofia gateways: registration state, ping state and time, uptime, calls.
- Inbound, outbound and failed calls per second over all profiles.
- Metrics, graphs and a perfometer.
- Agent bakery rule that deploys the plugin and writes its configuration,
  with the password typed in or taken from the Checkmk password store.

## Requirements

- Checkmk 2.4.0 or later. The agent bakery rule needs a Checkmk edition with
  the agent bakery.
- FreeSWITCH with `mod_event_socket` (loaded by default). `mod_sofia` for
  the profile and gateway data.
- Python 3.6 or later on the FreeSWITCH host. No extra packages.

## Download

Get the MKP package `oposs_freeswitch-X.Y.Z.mkp` from the
[GitHub releases page](https://github.com/oposs/cmk-oposs_freeswitch/releases).

## Installation

### MKP package

Through the GUI: **Setup > Extension packages > Upload package**, select
`oposs_freeswitch-X.Y.Z.mkp` and install it.

On the command line, as the site user:

```sh
mkp add oposs_freeswitch-X.Y.Z.mkp
mkp enable oposs_freeswitch X.Y.Z
```

### From source

As the site user, in a checkout of this repository:

```sh
cp -r local/* ~/local/
omd restart apache
```

## Configuration

### Where the plugin finds FreeSWITCH

Without configuration the plugin reads `listen-ip`, `listen-port` and
`password` from the first `event_socket.conf.xml` it finds:

- `/etc/freeswitch/autoload_configs/event_socket.conf.xml`
- `/usr/local/freeswitch/conf/autoload_configs/event_socket.conf.xml`
- `/usr/local/etc/freeswitch/autoload_configs/event_socket.conf.xml`
- `/opt/freeswitch/etc/freeswitch/autoload_configs/event_socket.conf.xml`

Without the file it uses `127.0.0.1`, port `8021` and password `ClueCon`, the
FreeSWITCH defaults. A listen address of `0.0.0.0` or `::` means the
loopback address.

This covers:

- FreeSWITCH installed on the host.
- FreeSWITCH in a container with host networking (`docker run --net=host`)
  or with port 8021 published to the host. Mount the configuration to
  `/etc/freeswitch` on the host, or set address, port and password in the
  agent rule.

For a container whose event socket the host cannot reach, set **Docker
container** in the agent rule. The plugin then runs
`docker exec <container> fs_cli -x <command>`; `fs_cli` in the container
uses its own password. The agent must be allowed to run `docker`, which it
is when it runs as root.

### Agent bakery

1. Create a rule **FreeSWITCH (Linux)** under
   **Setup > Agents > Windows, Linux, Solaris, AIX > Agent rules**.
2. All fields are optional:
   - **Event socket address**, **Event socket port**, **Event socket
     password**: Override the values from `event_socket.conf.xml`.
   - **Docker container**: Use `docker exec` and `fs_cli` instead of the
     event socket.
   - **Timeout**: Default 5 seconds.
   - **Run asynchronously**: Run the plugin at most once per interval (at
     least 60 seconds) and cache its output. Without it the plugin runs at
     every agent run.
3. Bake and deploy the agents.

The rule writes `/etc/check_mk/oposs_freeswitch.json` on the host.

### Manual agent deployment

On the FreeSWITCH host:

```sh
cp oposs_freeswitch /usr/lib/check_mk_agent/plugins/
chmod 755 /usr/lib/check_mk_agent/plugins/oposs_freeswitch
```

Only when the defaults do not fit, write a configuration file:

```sh
install -m 0600 /dev/null /etc/check_mk/oposs_freeswitch.json
cat > /etc/check_mk/oposs_freeswitch.json <<'EOF'
{"host": "127.0.0.1", "port": 8021, "password": "your-password"}
EOF
```

The agent script is in the MKP under `agents/plugins/oposs_freeswitch` (on
the site: `~/local/share/check_mk/agents/plugins/oposs_freeswitch`).

### Configuration file

The plugin reads `$MK_CONFDIR/oposs_freeswitch.json`
(`/etc/check_mk/oposs_freeswitch.json` by default). All keys are optional:

- `host`: Address of the event socket. Default from `event_socket.conf.xml`,
  else `127.0.0.1`.
- `port`: Port of the event socket. Default from `event_socket.conf.xml`,
  else `8021`.
- `password`: Event socket password. Default from `event_socket.conf.xml`,
  else `ClueCon`.
- `timeout`: Seconds to wait for FreeSWITCH. Default `5`.
- `docker_container`: Run `fs_cli` in this container instead of using the
  event socket.
- `docker_cmd`: Docker command. Default `docker`; `podman` works as well.
- `fs_cli`: `fs_cli` in the container. Default `fs_cli`.

The file may hold the password. On each run the plugin removes group and
other permissions from it, as long as the file belongs to the user the agent
runs as.

### Service discovery

Run a service discovery on the host and accept the `FreeSWITCH` service. The
service remembers the Sofia profiles and gateways it found. Run the
discovery again after you add or remove a profile or gateway on purpose.

### Levels

| Condition | State |
|---|---|
| Agent plugin cannot reach FreeSWITCH | CRIT |
| FreeSWITCH not ready | CRIT |
| Uptime below 10 minutes | WARN |
| Active sessions of max-sessions | WARN at 80 %, CRIT at 90 % |
| Sessions per second of sessions-per-second | WARN at 80 %, CRIT at 90 % |
| Idle CPU | WARN below 10 %, CRIT below 5 % |
| Idle CPU below min-idle-cpu (new sessions refused) | CRIT |
| Profile seen at discovery does not run | CRIT |
| Gateway FAILED, FAIL_WAIT, EXPIRED, TIMEOUT or DOWN | CRIT |
| Gateway UNREGED, TRYING, REGISTER or UNREGISTER | WARN |
| Gateway with ping enabled does not answer (ping DOWN) | CRIT |
| Gateway ping time | WARN at 200 ms, CRIT at 500 ms |
| Gateway seen at discovery is gone | CRIT |
| mod_sofia does not answer | WARN |

The rule **FreeSWITCH** under **Setup > Services > Service monitoring rules**
changes these states and levels and sets levels that are off by default:

- Upper levels for calls and channels.
- Lower and upper levels for SIP registrations, for example to alarm when
  the phones lose their registrations.
- Upper levels for failed inbound and outbound calls per second.

FreeSWITCH counts every call that is not answered as failed: busy, no
answer, cancelled, and calls it rejects. SIP scanners on a profile reachable
from the internet add several failed inbound calls per second. A useful level
depends on the traffic of the installation, so failed calls have no default
levels.

## Metrics and graphs

Metrics: uptime, active sessions, session usage, sessions per second and
their usage, idle CPU, calls, channels, registrations, inbound, outbound and
failed calls per second, highest gateway ping time.

Graphs:

- FreeSWITCH sessions and calls.
- FreeSWITCH limits usage: sessions and sessions per second in percent.
- FreeSWITCH Sofia calls: inbound, outbound and failed calls per second.

The perfometer shows the calls.

The call rates come from the counters of the Sofia profiles. After a profile
or FreeSWITCH restart the counters start from zero and the rates are skipped
once.

## Troubleshooting

Run the plugin on the host:

```sh
MK_CONFDIR=/etc/check_mk /usr/lib/check_mk_agent/plugins/oposs_freeswitch
```

It prints `<<<oposs_freeswitch:sep(0)>>>` and one JSON line with either the
data or an error. An error turns the service CRIT with the same text.

- `event socket 127.0.0.1:8021: Connection refused`: Nothing listens there.
  Check `listen-ip` and `listen-port` in `event_socket.conf.xml` and, for a
  container, that the port reaches the host.
- `event socket 127.0.0.1:8021: authentication failed (password wrong)`:
  Set the password in the agent rule or make `event_socket.conf.xml`
  readable for the agent.
- `container freeswitch: ...`: The `docker exec` call failed; the text is
  the error of docker.

## Development

### Unit tests

```sh
pip install -r requirements-dev.txt
taskset -c 0-3 python3 -m pytest
```

The first run fetches the Checkmk 2.4.0 plugin API from GitHub into
`.cmk-api/`, so it needs `git` and network access. The tests run the agent
plugin against a fake event socket that answers with recorded FreeSWITCH
1.11.5 output.

### File structure

```
local/lib/python3/cmk_addons/plugins/oposs_freeswitch/
├── agent_based/oposs_freeswitch.py   # Section parser and check
├── checkman/oposs_freeswitch         # Check manual page
├── graphing/oposs_freeswitch.py      # Metrics, graphs, perfometer
└── rulesets/
    ├── oposs_freeswitch.py           # Levels rule "FreeSWITCH"
    └── bakery.py                     # Agent rule "FreeSWITCH (Linux)"
local/lib/python3/cmk/base/cee/plugins/bakery/oposs_freeswitch.py  # Bakery plugin
local/share/check_mk/agents/plugins/oposs_freeswitch               # Agent plugin
```

## License

GNU General Public License v2.0, see [LICENSE](LICENSE).

## Author

Manuel Oetiker <manuel@oetiker.ch>

## Support

Report problems at
[GitHub Issues](https://github.com/oposs/cmk-oposs_freeswitch/issues).
