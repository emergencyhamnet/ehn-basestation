# APRS Radio Gateway Development Plan

Agreed direction: 2026-11-01. This is a plan, not a claim of installed software,
hardware qualification, or completed RF tests.

## Goal And Boundary

Prove reliable bidirectional APRS user messaging over VHF before integrating EHN.
Develop on Windows, then reproduce the validated modem and gateway behavior on the Pi.
No APRS-IS connection or basestation-to-basestation messaging is planned.

The intended path is:

```text
EHN user routing and content policy
    -> APRS message adapter
    -> local KISS interface
    -> software TNC/modem
    -> USB audio and automatic PTT interface
    -> VHF radio
```

Dire Wolf is the proposed software TNC; confirm its Windows installation and compatibility
with the actual interface before committing to it. A local KISS connection, whether serial
or loopback TCP, is an internal modem interface, not APRS-IS or the RF bearer.

The earlier uncommitted APRS-IS position-reader prototype is outside this plan. Leave it
untouched pending a separate decision; do not enable it as part of these tests.

## Stage 1: Windows Modem Setup

The APRS-K1 PRO USB-C/Kenwood K1 cable is expected on November 2. Before RF transmission:

- Confirm the exact radio model, K1 pin compatibility, local APRS frequency/channel plan,
  station-control requirements, and authorized operating identity.
- Install Dire Wolf from its official distribution and record the version.
- Identify the cable's Windows recording/playback devices and actual PTT mechanism.
  Do not assume its advertised auto-PTT is equivalent to software-controlled PTT.
- Configure audio levels, disable audio enhancements/notification sounds on the selected
  output, and determine key-up delay and release behavior using controlled tests.
- Select a simple APRS messaging client or local KISS test interface. A generic terminal
  alone does not construct AX.25/APRS messages, message IDs, or acknowledgements.

Use two operator-authorized test identities. `N0CALL-10` and `N0CALL-12` are
placeholders, not authorized operating callsigns. SSID syntax uses a hyphen, not a slash;
distinct SSIDs do not confer licensing authority.

Exit gate: repeatable device selection, modem startup, clean shutdown, and confirmed PTT
behavior. Do not proceed with uncontrolled keying or uncertain audio routing.

## kv4p HT USB KISS Acceptance

Use distinct authorized callsign-SSIDs for the EHN gateway and separate receiving station.
Configure kv4p frequency, squelch, channel bandwidth, and persisted transmit permission
with the official application before this test. Keep automatic digipeating and APRS-IS
forwarding off. Record the installed firmware version; the Phase 2 implementation is based
on the v2.0.0.1 source.

1. Cold-power the kv4p, verify its stored frequency, and confirm the serial/KISS port is
   usable without the Android app or internet access.
2. Select Serial KISS in the gateway, discover the device, save its hardware identifier,
   and verify KISS connected/KISS RX diagnostics.
3. Decode a controlled packet from the test station; verify its source SSID is preserved.
4. Send a numbered message to the test station; independently verify the complete source and
   addressee SSIDs at Dire Wolf/PinPoint.
5. Confirm the numbered message receives an ACK, the retry scheduler stops, and duplicate
   incoming observations are not delivered twice to EHN.
6. Test an unnumbered message and ACK behavior according to existing EHN policy.
7. Repeat numbered and unnumbered registration requests and verify the existing pending
   registration/approval behavior is unchanged.
8. Unplug and replug USB, reset/power-cycle the ESP32, and change the enumerated serial
   port. Confirm the saved hardware ID reconnects without replaying queued outbound frames.
9. Verify a successful gateway write is reported only as `sent_to_modem`/submitted to TNC,
   not as RF delivery or APRS acknowledgement.
10. Confirm the independent Dire Wolf TCP KISS setup still receives and transmits unchanged.
11. Verify cold power-up restores the frequency and enters operational receive without
    any Android host command.
12. Only after these pass may kv4p vendor commands be investigated for firmware/radio
    telemetry or management. Verify each command against the installed firmware source;
    do not move vendor state into the generic KISS transport.

Do not claim hardware qualification from serial-open, process, KISS-write, or unit-test
results. These require live RF, an independent receiver, and controlled channel conditions.

## Stage 2: Receive And Observe

Listen to local APRS traffic without forwarding or transmitting it.

- Confirm successful packet decoding over several sessions; record session duration,
  valid packet counts, decode errors where observable, audio settings, and signal conditions.
- Separate actual APRS message bodies from beacons, position comments, telemetry,
  acknowledgements, and protocol metadata.
- Use known local/test sources where possible. Absence of decoded packets alone does not
  identify whether traffic, audio routing, levels, or RF reception is the problem.
- Start collecting a small, manually reviewed set of representative text examples for
  offline content-filter tests.

Exit gate: repeatable reception of known packets. Ambient traffic alone cannot establish
packet-loss rate because the number of packets actually transmitted is unknown.

## Stage 3: Operator-Composed Transmit Tests

Transmit only deliberately reviewed, simple, non-sensitive test messages from the test client.
No automatic forwarding of received traffic and no EHN user ingress at this stage.

- Confirm another station receives and displays the intended source, addressee, and body.
- Confirm automatic PTT keys in time for the packet and releases cleanly after transmission.
- Inspect the on-air message and message ID using the receiving station, not just the
  sending application's success indication.
- Record failures and tune levels/timing conservatively; do not repeatedly flood the channel.

Exit gate: repeatable, independently received messages with correct addressing and clean PTT.
Software acceptance and audio output are not proof of RF reception.

## Stage 4: Two-Station End-To-End Messaging

Use two independent radio/modem endpoints with authorized callsign-SSIDs.
Keep radios sufficiently separated or use appropriate controlled RF test arrangements.

Before running, agree the message count, observation windows, and airtime budget.
A proposed initial acceptance run is ten short messages in each direction, spaced
appropriately; retain the results rather than increasing traffic until a test appears to pass.

Verify:

- Exact source, destination, and content in both directions.
- Correlated APRS message acknowledgements and bounded retries on missing acknowledgements.
- Duplicate suppression at the receiving client.
- Explicit distinction between local acceptance, remote acknowledgement, and unknown outcome.
- Recovery after restarting a client/modem and reconnecting the USB interface.
- No unplanned beacons, digipeating, internet gating, or background transmissions.

Exit gate: every test message has a reconciled outcome. Investigate loss, corruption,
uncertain outcomes, or unexpected retransmissions before integrating EHN.

## Stage 5: Content Gate And EHN Integration

First review the shared EHN ham-plaintext policy and define testable rules and reason codes.
The existing printable-ASCII gate is necessary but does not detect all ciphertext, encoded
content, covert meaning, or sensitive information.

Place enforcement after EHN has rendered the final user-visible RF message, including its
sender attribution, and before handing it to the modem. Use the shared policy rather than
creating unrelated APRS-only rules. Independently validate APRS framing, addresses, message
length, IDs, and acknowledgement syntax.

Before allowing any automatic or ordinary EHN-user transmission:

- Implement and test the reviewed content gate.
- Block or hold content that fails or cannot be evaluated; return an explicit explanation.
- Audit the decision and reason without unnecessarily copying message bodies into logs.
- Apply the gate to every EHN-originated RF text path, including queued retries, replies,
  and generated notices. Protocol acknowledgements must use validated protocol syntax,
  not arbitrary user text.
- Confirm sender attribution, callsign ownership, eligible recipients, third-party traffic
  permissions, and station-control policy. Plaintext filtering is not licensing approval.
- Preserve receive-only inspection of rejected inbound content; never automatically
  retransmit it. Apply appropriate policy before any onward relay.

Then connect EHN routing to the proven modem interface and repeat the end-to-end tests.
Message acknowledgements mean protocol-level acknowledgement, not that a human read the text.

## When And How To Develop The Text Filter

Begin fixture collection during Stage 2, and evaluate candidate rules offline or in
non-enforcing shadow mode during Stages 2-4. Shadow mode records what a rule would decide;
it must not grant permission to transmit unreviewed content.

Local ham traffic is useful evidence of vocabulary, abbreviations, short status messages,
and public identifiers. It is not automatically lawful, readable, safe, or representative
of EHN messages. Do not automatically learn a whitelist from whatever is received.

Build the evaluation set from:

1. A small, sanitized, manually labelled sample of local APRS message text.
2. Synthetic EHN examples covering ordinary requests, supplies, status, addresses, and
   sender headers, including non-licensed users entering through non-radio EHN endpoints.
3. Deliberately invalid examples: opaque encoded blobs, control characters, framing
   injection attempts, oversized text, and restricted content classes.
4. Legitimate edge cases such as short acknowledgements, acronyms, numbers, and callsigns.

Keep observations local and bounded. Remove callsigns, precise locations, phone numbers,
and other identifying details from reusable fixtures; retain syntax using synthetic values.
Do not commit raw traffic logs or upload them to third-party training services.

Measure false acceptance and false rejection on reviewed cases, including a separate
evaluation set not used to tune rules. Agree pass criteria before enabling enforcement.
A deterministic, explainable gate is the initial preference; machine-learning training is
not a prerequisite and cannot guarantee semantic or legal compliance.

## Stage 6: Pi Qualification

Repeat the modem and two-station acceptance on the Pi before moving operational use:

- Verify Linux USB audio support and the cable's actual auto-PTT behavior.
- Use stable device identification; reproduce the known-good audio and timing settings.
- Verify service startup/shutdown, reboot, USB disconnect/reconnect, and visible errors.
- Keep local modem interfaces restricted to the host and preserve one audio-device owner.
- Repeat bidirectional message, acknowledgement, retry, duplicate, and content-policy tests.

Exit gate: measured Windows behavior reproduced on the Pi, with documented configuration
and recovery procedures. Windows success alone does not qualify the Pi audio/PTT path.

## Immediate Next Action

Install and inspect the proposed Windows modem, choose the manual messaging client,
and prepare a minimal receive configuration. Review actual cable/radio behavior after
arrival before proceeding to controlled transmit tests. Do not build further gateway
features until these foundational tests and the content-policy boundary are reviewed.
