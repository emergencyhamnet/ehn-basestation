# Local HAT Sensors

The optional hardware sampler runs independently of the basestation and radio gateways. It
reads SHT40 temperature/humidity at I2C address `0x44`, LPS22HH pressure and sensor temperature
at `0x5C`, and ADS1015 single-ended voltage channels at `0x48` on bus 1. It does not drive the
fan, auxiliary output or watchdog, send radio telemetry, or set battery alarms.

## Hardware And Scaling

Use only with a verified matching HAT. The following nominal divider ratios were confirmed
for the reference board; they are not a calibration or permission to connect arbitrary voltages.

| Connector | Signal | ADS1015 channel | Multiplier |
|---|---|---|---|
| J3 pin 1 | Ground | None | None |
| J3 pin 2 | VBAT | AIN3 | 3.5, with 250k source-to-ADC and 100k ADC-to-ground |
| J3 pin 3 | AUX | AIN2 | 2, with 100k / 100k |
| J3 pin 4 | VOUT | AIN1 | 2, with 100k / 100k |
| J3 pin 5 | VIN | AIN0 | 2, with 100k / 100k |

Check ADC input limits, actual resistor values and readings against a meter before relying on
these voltages. The ADC uses the +/-4.096 V range; this does not override its supply-voltage
input limits. SHT40 and pressure-sensor temperatures may reflect enclosure heat rather than
outdoor ambient weather. The pressure sensor's temperature is not Pi CPU temperature.

## Install And Run

Enable I2C1 using the Pi configuration tool and ensure the service user belongs to the `i2c`
group. If group membership changes, a new login is required. Do not run the sampler as root.
Install the dependency for the interpreter used by the service:

```bash
sudo apt install python3-smbus2
```

The supplied service uses system `python3`. For a virtualenv deployment, install
`python -m pip install -e '.[hardware]'` in that environment and change its `ExecStart` to
that environment's interpreter. Do not install into system Python with pip.

From the checkout root, test a single sample before enabling the service:

```bash
PYTHONPATH=src python3 -m ehn_basestation.hardware.collector \
  --snapshot "$PWD/var/hardware/sensors.json" --interval 10 --once
```

For the default checkout at `~/ehn-basestation`:

```bash
mkdir -p ~/.config/systemd/user
cp dev/linux/ehn-hardware-sensors.service ~/.config/systemd/user/
systemctl --user daemon-reload
systemctl --user enable --now ehn-hardware-sensors
systemctl --user status ehn-hardware-sensors --no-pager
```

If the checkout or data root differs, edit the unit's working directory, `PYTHONPATH`, and
snapshot path. The Workbench reads `<instance-root>/hardware/sensors.json`. Sampling interval
is configurable with `--interval`; `--vin-scale`, `--vout-scale`, `--aux-scale` and
`--vbat-scale` support board-specific calibration. Restart the sampler after changing its unit.
Only one sampler may own a snapshot/lock path. Do not run other probes against the sensors
while this service is running; stop it first with `systemctl --user stop ehn-hardware-sensors`.

## Workbench And Failure States

The **Local Sensors** side panel reads `/api/hardware` every ten seconds, independently of
the radio APIs. The backend reads only the sampler's atomic JSON snapshot, never I2C. It
rejects malformed/future snapshots and non-finite values. Failed readings are unavailable;
other sensors continue. Samples older than three intervals (minimum 30 seconds) are stale
and their values are not displayed as current. A stopped or failed sampler therefore cannot
leave indefinitely live-looking readings in the panel. A valid zero remains visible as zero.

The collector requests fresh conversions, checks SHT40 CRCs and LPS22HH identity/data readiness,
and restores the pressure-sensor and ADC configuration after reading. It runs in a separate
process so sensor work is not performed under a gateway connection lock.

## Optional MeshCore Pi-Port Snapshot Export

The normal sampler service does not publish to a radio. For a matching Pi-port runtime only,
the collector can additionally export a compatibility snapshot for the Pi-port's existing
native MeshCore telemetry reader. Add this option to the sampler command only after verifying
the Pi-port runtime is configured to read the same path:

```bash
--meshcore-env-snapshot /tmp/meshcore-pi-telemetry.env
```

The export is atomic and mode `0600`; it contains only a timestamp and valid temperature,
humidity, pressure and VBAT values. It does not include pressure-sensor temperature, VIN,
VOUT or AUX because the Pi-port reader does not map those fields. It is a file bridge to the
native Pi-port runtime, not an additional radio owner or a Meshtastic feature. Omit the option
for standalone USB MeshCore nodes or when the Pi-port is not the active MeshCore gateway.

This flag alone does not permit MeshCore telemetry replies. The native runtime also applies
its base/environment telemetry permission settings; keep them unchanged unless an operator
explicitly authorizes the telemetry behavior and receiving scope. The Pi-port reader rejects
snapshots older than its configured maximum age (60 seconds by default); missing VBAT is
reported by its current battery hook as zero, so do not enable battery telemetry until valid
VBAT production and consumer behavior have been verified. No RF acceptance is implied by
writing the file.

## Optional Meshtastic Telemetry

Meshtastic publication is a separate manual action through the existing basestation serial
broker. It is disabled by default and requires both settings in the private station profile:

```text
BASESTATION_MESHTASTIC_TELEMETRY_ENABLED=1
BASESTATION_MESHTASTIC_TELEMETRY_CHANNEL_INDEX=<operator-approved-channel-index>
```

The first implementation maps temperature/RH/pressure to one environment packet and station
voltages to one power packet (channel 1 VBAT, 2 VIN, 3 VOUT, 4 AUX). No current or state of
charge is invented. Use the Workbench Meshtastic panel's explicit publish button; it reads
only a fresh validated snapshot and does not schedule, backlog or retry publication. The
configured Meshtastic channel, receiving-device rendering and RF policy still require
operator review and controlled acceptance. Gateway acceptance is not proof of RF receipt.

No changes are made to the Pi-port telemetry snapshot or its installed permissions. Meshtastic
has an explicit manual publication path when separately enabled and configured; the optional
MeshCore env-file export is not connected to the stock sampler service. Neither radio path is
enabled by default. Automated periodic publication, calibrated battery alarms, fan/aux controls
and watchdog heartbeat remain future steps. J5 is unwired on the reference installation; do not
assume an active external watchdog-reset path.