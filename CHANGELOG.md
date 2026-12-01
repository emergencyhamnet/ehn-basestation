# Changelog

## 0.1.0 Alpha 3 - candidate

Changes since [0.1.0 Alpha 2](https://github.com/emergencyhamnet/ehn-basestation/releases/tag/v0.1.0-alpha2).
This release is not yet published.

### Added

- Standalone APRS RF Gateway with TCP and serial KISS transports, a setup UI, packet
  monitoring, operator-composed messages, configurable automatic ACKs, message retries,
  transmit history, and an optional fixed-position beacon.
- Experimental, opt-in routing of APRS direct and local group messages between eligible
  Directory endpoints and other EHN networks. The Workbench shows inbound forwarding
  outcomes and per-recipient APRS delivery records.
- Opt-in APRS registration requests with manual Directory approval, endpoint enablement,
  and separate pending and approval replies.
- Optional standalone Meshtastic gateway with a persistent inbound inbox. Embedded
  Meshtastic remains the default; the separate gateway requires explicit configuration.
- Read-only Workbench overview of gateway connections and known local service and boot
  states. Windows background service-management helpers and Pi service setup guidance
  are also available.
- Optional independent Pi HAT sensor sampler and Workbench sensor display, with separately
  configured telemetry options.

### Changed

- Directory and gateway previews use consistent EHN Identity labels. Verifying an endpoint
  now requires an assigned EHN Identity; enabling an endpoint does not require verification.
- Improved APRS, gateway, Pi installation and operator documentation. The default Pi
  installer continues to use embedded Meshtastic and does not install the optional APRS
  or standalone Meshtastic services.
- The base Python package now requires pyserial. The existing Relay Link 0.2.1 Android
  ZIP from Alpha 2 is intended for reuse; no new Android release is included.

### Known limitations

- This is trusted-LAN alpha software. The Workbench has no operator login or TLS and must
  not be exposed to the Internet. Enabling LAN controls permits anyone with access to
  operate them.
- APRS routing, registration, operator transmission and automatic ACKs require separate
  opt-in controls. An APRS ACK confirms protocol receipt, not onward delivery or human
  receipt. Gateway activity buffering is bounded and may lose messages while the
  Basestation is offline.
- Uncertain standalone Meshtastic inbound forwarding is retried and can produce duplicates.
  Persistence depends on available storage. APRS outbound recovery can also resend a
  message when prior delivery is uncertain; interrupted APRS inbound forwarding is marked
  uncertain rather than automatically repeated.
- After a cold start on the tested Pi, the Meshtastic service started but its node did not
  reconnect automatically. The gateway reported a serial-port lock held by its own process;
  the initial cause remains unconfirmed. The node and gateway were restarted to recover.
- Start the Relay Link app after a Pi restart in the tested setup. The operator reported
  queued messages forwarding after the phone link returned; this is not a guarantee of
  delivery in every outage.
- Sampled APRS direct and group forwarding has passed operator testing, but not every
  transport or radio configuration has been qualified. Fully unattended cold-start recovery
  and fresh post-split Meshtastic direct/group RF tests remain outstanding.
- Use a complete source checkout or bundle for the Workbench; the Python wheel alone does
  not contain its static UI. No flashable Pi image or Main Directory database is included.
