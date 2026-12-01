# Current Project Status And APRS Gateways

Status note: 2026-11-30. The repository is an alpha basestation; radio transmission and
end-to-end field delivery still require their own operator and hardware acceptance.

## Current Component Positions

- The basestation owns identity, directory lookup, routing, policy, durable delivery, and audit.
- MeshCore is integrated through the external gateway-link runtime; the standalone USB
  companion service is a separate, optional route.
- Meshtastic USB can use an embedded broker or a separate loopback gateway with a persistent
  inbound inbox. Interrupted forwarding is retried and may duplicate messages. Optional
  hardware telemetry publication remains disabled by default.
- Android SMS/RCS is integrated through the phone gateway app and the Workbench API.
- Station records already have optional latitude/longitude. MeshCore contact advertisements
  and Meshtastic node observations can also include coordinates; these sources are not yet
  unified into a durable, reconciled position history.
- APRS-IS is a separate receive-only position feed. The opt-in standalone APRS RF Gateway
  decodes observations and supports operator messages and protocol ACKs. The Basestation
  owns Directory identities, approval, message policy, and opt-in direct/group routing.
  Ordinary heard observations do not automatically create EHN identities.

## APRS RF Gateway

The local station directory model is documented in
[APRS Local Directory Definition](aprs-directory-definition.md). The
Basestation Workbench keeps APRS endpoint associations in the existing Directory alongside
the other gateways, with compact message/position rule counts on each APRS endpoint card.
**Edit Automation Events** opens the full rule editor within Directory; there is no separate
APRS Directory tab. Its APRS user settings editor saves multiple message and position rules with
required outgoing text and one to three EHN recipients in the same directory database.
Validation, revision conflicts, audit and reload are implemented; execution is forced off.
Ordinary heard traffic remains outside the directory. Authorization, position
rules, and the remaining proposed directory features are not implemented by this panel.
Staged radio testing and transmission are described in the
[APRS radio validation plan](aprs-radio-validation-plan.md). The separate APRS Gateway owns
radio/modem configuration, protocol decoding, filtering and its API. The Basestation owns
directory identity matching, routing/policy and message state. The APRS panel separates
gateway observations from valid messages addressed to the EHN APRS address.

The standalone APRS Gateway Setup UI is documented at
[APRS Gateway Setup UI](aprs-gateway-ui.md). It persists gateway-owned radio/modem settings
and reports Dire Wolf process/KISS listener status; it can start or stop only the Dire Wolf
process it launched. Its versioned API consumes TCP or serial KISS frames, exposes bounded
activity, and provides separately controlled message and ACK transmission. The fixed-position
beacon is opt-in. Sampled Serial KISS messaging and beacon tests have succeeded on the
operator's Pi; this is not broad hardware or unattended-reboot qualification.

The optional legacy receive-only RF observer uses Dire Wolf as the audio modem and a local KISS TCP
connection as its input to the standalone APRS Gateway receiver. Dire Wolf decodes
1200-baud AFSK from the AB13X recording device; the receiver connects only to `127.0.0.1`,
reads KISS frames, and does not send KISS commands or AX.25 frames. The receiver converts
AX.25 UI frames to TNC2, records bounded in-memory packet observations, and extracts
uncompressed position reports. It does not route observed APRS packets as EHN messages.

Enable the connector only after Dire Wolf is configured and running:

```text
BASESTATION_APRS_RF_ENABLED=1
BASESTATION_APRS_RF_KISS_PORT=8001
```

For the API-backed panel, set `BASESTATION_APRS_RF_GATEWAY_URL` to the loopback URL of the
standalone APRS Gateway service. When the URL is unset, the Basestation uses the legacy
in-process read-only KISS receiver. Enable registration, routing, operator transmit and
automatic ACKs separately only after reviewing their controls and safety requirements.
See [APRS Gateway setup](aprs-gateway-ui.md) for the current behavior.

The Workbench health/observation endpoint is `GET /api/gateways/aprs-rf`. Keep the connector
disabled until ready to connect. Dire Wolf's KISS TCP listener may bind to all interfaces;
restrict inbound TCP port 8001 with the host firewall before starting it. Although the
basestation KISS client is read-only, KISS itself supports transmit commands. For receive-only
observation, keep radio VOX disabled (or disconnect the transmit audio path) and use a Dire
Wolf configuration with no PTT, beacon, digipeater, or IGate settings. The current Windows
modem-test sample is intentionally different: it configures RTS PTT on COM7 and is
transmit-capable. Keep the Basestation RF connector disabled during modem testing, and use
only controlled, operator-composed tests.

On the Windows development computer, an earlier audio modem test decoded live APRS weather
packets from the AB13X input with its recording level set to 50/100. The updated sample Dire
Wolf configuration is [direwolf-aprs-rx.conf](windows/direwolf-aprs-rx.conf). It targets the
USB Audio Device input and output, disables AGW, enables KISS on port 8001, and configures RTS PTT on
COM7. This new audio/PTT configuration has not yet been validated. The standalone KISS
receiver is implemented and covered by local fixture tests; a short live test connected and
received RF KISS frames without sending data. The observed live frames were Mic-E reports
(information type `` ` ``), which are retained as packet observations but are not yet decoded
into positions. The first parser supports uncompressed positions, including one-level
third-party encapsulation. Keep `BASESTATION_APRS_RF_ENABLED=0` until the base station Workbench
is deliberately configured.

## APRS-IS Starter

The initial gateway is an opt-in APRS-IS TCP client, disabled unless
`BASESTATION_APRS_ENABLED=1`. It logs in with passcode `-1`, receives position packets, and
does not transmit APRS messages or RF packets. It currently extracts uncompressed APRS
positions (`!`, `=`, `/`, and `@` reports), keeps a bounded in-memory latest-position list
and event history, and exposes both through `GET /api/gateways/aprs`.

Configuration:

```text
BASESTATION_APRS_ENABLED=1
BASESTATION_APRS_GATEWAY_ID=aprs-is-gateway-1
BASESTATION_APRS_DISPLAY_NAME=APRS-IS Gateway
BASESTATION_APRS_SERVER_HOST=rotate.aprs2.net
BASESTATION_APRS_SERVER_PORT=14580
BASESTATION_APRS_CALLSIGN=N0CALL
# Optional APRS-IS filter expression, for example:
BASESTATION_APRS_FILTER=r/42.5/-71.5/50
```

Set a valid station callsign before enabling it. APRS-IS requires an internet connection.
Position records are observations, not verified directory identities; the feed is not passed
through the text-message router. The Workbench is still trusted-LAN software without general
operator authentication, so do not expose its API publicly.

## Remaining Qualification

- Qualify unattended cold-start recovery: a tested Pi cold start brought up services, but
  Meshtastic required intervention and Relay Link needed to be started on the phone.
- Verify fresh post-split Meshtastic direct/group traffic and additional APRS transport paths.
- Keep positions as observations until identity matching, freshness, retention and privacy
  behavior are designed; expand APRS position decoding only with protocol fixtures.
- Test APRS-IS independently if used; no live APRS-IS connection is claimed here.
