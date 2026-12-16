# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.0.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

### New

### Changed

### Fixed

## 1.0.1 - 2026-12-16

### Changed

- The package title is now "OPOSS FreeSWITCH Monitoring", in line with the other OPOSS packages on the Checkmk Exchange.

### Fixed

- A site update (`omd update`) aborted at "07/13 Autochecks..." with `Migration failed: params={'discovered_profiles': [...], 'discovered_gateways': [...]} for plug-in 'oposs_freeswitch'` on every site with a discovered FreeSWITCH service. Install this version before updating the site.

## 1.0.0 - 2026-12-10

### New

- The plugin is published on the Checkmk Exchange.

### Changed

- First stable release. The plugin is unchanged from 0.1.0 and runs on a production FreeSWITCH 1.11.5.

## 0.1.0 - 2026-12-10

### New

- One service `FreeSWITCH` per host with the system status, uptime, sessions against max-sessions and sessions-per-second, idle CPU, calls, channels, SIP registrations, the Sofia profiles and the gateways.
- The service is WARN for 10 minutes after a restart, WARN at 80 % and CRIT at 90 % of the session limits, WARN below 10 % and CRIT below 5 % idle CPU, WARN at 200 ms and CRIT at 500 ms gateway ping time, and CRIT when a gateway registration fails, a gateway does not answer pings, or a profile or gateway seen at discovery is gone. The rule **FreeSWITCH** changes these and sets levels on calls, channels, registrations and failed calls per second.
- The agent plugin speaks the event socket protocol and reads address, port and password from `event_socket.conf.xml`, so a FreeSWITCH on the host or in a container with host networking needs no configuration. For other containers it runs `fs_cli` with `docker exec`.
- Agent bakery rule **FreeSWITCH (Linux)**.
