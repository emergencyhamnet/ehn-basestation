# APRS Gateway Setup UI

The standalone Setup UI is an APRS Gateway-owned service and configuration surface. It does
not run inside the Basestation Workbench or write Basestation settings.

## Run locally

From the repository root on Windows:

```powershell
.\.venv\Scripts\python.exe -m ehn_aprs_gateway.server
```

Open `http://127.0.0.1:18099`. The UI/API bind only to loopback by default.

For an explicitly trusted private LAN, start the gateway with
`--host 0.0.0.0 --lan-address <Pi-LAN-IPv4>` and browse to
`http://<Pi-LAN-IPv4>:18099/`. This also keeps loopback access available for the
Basestation. The listener binds all IPv4 interfaces; the supplied address and loopback
are accepted as HTTP hosts. The UI has no authentication or TLS, so anyone who can
reach it can change gateway settings and potentially enable radio transmission. Do not
expose it to an untrusted network or the public internet. Update the LAN address if
the Pi's address changes.

The default configuration file is `%USERPROFILE%\.ehn-aprs-gateway\config.json`. Override the
address, port, or file path with:

```powershell
.\.venv\Scripts\python.exe -m ehn_aprs_gateway.server --host 127.0.0.1 --port 18099 --config "$env:LOCALAPPDATA\EHN\APRS\config.json"
```

The installed command is `ehn-aprs-gateway-ui`.

## Setup and status

The UI configures:

- APRS station callsign/SSID, coordinates, and configured radio-frequency metadata.
- A KISS transport: loopback TCP to Dire Wolf (the default) or USB Serial KISS for kv4p
  HT and compatible TNCs. Serial uses 115200 baud, 8 data bits, no parity, one stop bit,
  and no flow control. It reconnects automatically after USB removal, radio reset, or
  COM/tty port re-enumeration when the saved hardware identifier still matches.
- Dire Wolf executable path, audio input/output identifiers, modem profile, and local KISS
  port. Audio output defaults to `null` to preserve the current no-playback setting;
  select the radio interface's playback device when configuring transmit audio.
- 300, 1200, 2400, 4800, 9600, and 19200 baud profiles supported by Dire Wolf. Only the
  1200-baud AFSK profile is validated for this gateway; the other rates require compatible
  radio equipment and have not been tested here.
- VOX/radio-managed PTT or serial COM-port RTS/DTR PTT. Serial modes add the corresponding
  `PTT COMx RTS` or `PTT COMx DTR` directive to Dire Wolf's generated configuration.
- Optional `tx_delay` in 10 ms units (0–255). Blank/null preserves Dire Wolf's default.
  The local two-radio bench test required `TXDELAY 140` (1.4 seconds). This is
  station-specific, not a new default. Saving requires a modem stop/start to apply it.
- Manual checkboxes for radio frequency and the connected audio/PTT path. These are operator
  confirmations, not hardware telemetry.
- An optional fixed-station position beacon, disabled by default, with a configurable interval
  from 5 to 1440 minutes (default 10). Enabling it requires saved coordinates, a configured
  radio frequency, a non-null audio output device, and both manual radio/audio-path checks.
  TCP KISS adds it to the Dire Wolf configuration, starting 30 seconds after launch.
  Serial KISS schedules the same no-path position packet directly through the TNC, also
  starting 30 seconds after enablement. A successful gateway write remains TNC submission,
  not proof of RF reception.
- A position comment (`position_beacon_comment`), defaulting to `EHN APRS Gateway`.
  Up to 43 printable ASCII characters are allowed, excluding quotes and backslashes.
  Saving the comment does not enable the beacon; applying it requires a modem stop/start.

### USB Serial KISS

The serial path is a transport for the existing KISS/AX.25/APRS implementation, not a
second APRS protocol. Firmware v2.0.0.1 uses ordinary port-0 KISS DATA frames at 115200
baud for AX.25 packets. The host does not append an AX.25 FCS. The kv4p firmware performs
AFSK modulation/demodulation, FCS handling, and radio channel access. KISS SETHARDWARE
vendor frames and other unrelated device frames are counted as unsupported and ignored;
partial, multiple, escaped, malformed, and oversized stream frames use the shared KISS
decoder.

Configure the radio frequency externally with the official kv4p app. Its persisted
`TX_ALLOWED` state must be enabled there before unattended serial transmission: a generic
KISS host cannot infer or safely override this Phase 2 safety state. Cold boot restores
the firmware's persisted frequency and radio state.

The status panel distinguishes local serial-write acceptance ("submitted to TNC") from RF
delivery and protocol acknowledgement. It reports connection, hardware description,
received/transmitted KISS frames, valid/invalid AX.25 frames, serial errors, reconnection
attempts, the last received packet, and the last attempted and accepted KISS write. Raw
hexadecimal payload logging is configurable.

Changing the serial port or baud rate replaces only the APRS KISS transport. Other
Basestation and gateway services continue running. Existing APRS registration, message IDs,
ACK/retry scheduling, and duplicate suppression are unchanged; transport reconnect never
replays the in-memory outbound queue.

CAT/Hamlib and CM108/CM119 GPIO are shown as unavailable in the current Windows setup rather
than accepted as configuration the current build may not support. Dire Wolf's Windows build
does not support its Hamlib `RIG` PTT mode. CAT control can be added if the chosen radio
supports it and the gateway uses a compatible Dire Wolf build; the modem executable's
capabilities should be confirmed before enabling that option.

“APRS station address” means the callsign plus SSID used as the gateway's APRS address. It is
not an EHN account, login credential, or assertion that a received radio callsign is verified.

The UI writes a Dire Wolf configuration to the APRS Gateway's own config directory. Start
and stop buttons manage only the Dire Wolf child process launched by this service; they do
not terminate an unrelated Dire Wolf process. Status distinguishes the managed process from
KISS listener reachability, shows the process ID/exit code and log path, and indicates whether
the running process uses the current saved configuration. Saving while Dire Wolf is running
does not change its active configuration; stop and start it to apply changes. Closing the
gateway UI service stops the child process it launched.

Process controls start/stop the modem; they do not compose or send APRS messages. With the
position beacon option disabled, the generated profile has no beacon directive. When enabled,
starting Dire Wolf transmits the configured fixed position after 30 seconds and repeats it at
the selected interval. Serial PTT configuration controls the selected COM-port line when
Dire Wolf transmits; VOX mode leaves keying to the radio/interface. Confirm audio routing,
cable wiring, radio frequency, and PTT behavior in the separate staged radio validation plan
before enabling the beacon. A Serial KISS beacon was observed in the operator's Pi test;
that does not qualify every radio, modem or configuration. The
profile does not add digipeater or IGate directives. The gateway's read-only KISS receiver
connects to the configured loopback endpoint and reports packet/decode counts when receiving.

### Live packet log

Dire Wolf's console output is block-buffered when redirected to `config.direwolf.log`, so that
file can lag by several kilobytes and lose its tail when the process stops. For live monitoring
the generated profile also sets `LOGDIR` to `direwolf-packets` beside the gateway `config.json`
(for example `%USERPROFILE%\.ehn-aprs-gateway\direwolf-packets`). Dire Wolf writes one CSV line per
decoded packet to a daily `YYYY-MM-DD.log` file, including the receive audio level. The
**Live packet log** panel in the gateway UI shows the newest entries every 3 seconds and colours
the level (aim for about 50; under 20 or over 100 is unreliable). Transmitted packets are not
listed. Stray carriage returns inside packet fields display as spaces; the original log is
left unchanged. To follow it from a shell:

```powershell
Get-ChildItem "$env:USERPROFILE\.ehn-aprs-gateway\direwolf-packets\*.log" |
  Sort-Object LastWriteTime | Select-Object -Last 1 | Get-Content -Tail 20 -Wait
```

`LOGDIR` is omitted when the directory path contains spaces or is longer than 79 characters
(Dire Wolf's limit); the panel then reports that no log is available.

The separate **Outgoing traffic** panel shows gateway message attempts, ACK outcomes and
automatic ACK handoffs in a persistent history of up to 2,000 events. The history is
diagnostic only: it is never loaded into the retry queue after restart. A recording error
is shown in the panel and logged; RF processing is not repeated to compensate for it.
Alongside it are locally originated `[nL]` frames found in Dire Wolf's persistent console
log. The frame history includes messages, automatic ACKs and position beacons when Dire Wolf
prints them, survives gateway restarts, and is limited to the last 100 matching lines in the
last 2 MiB of the console file. Dire Wolf buffers its output, so history may be delayed or
lost on exit; frame lines have no reliable timestamps and cannot prove RF emission or remote
receipt. The console file itself is not bounded by the panel's tail limit.
## Windows background operation

Use [manage-services.ps1](windows/manage-services.ps1) to run the Gateway and Basestation
independently of terminals and chat. Install once from the repository root:

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\dev\windows\manage-services.ps1 -Action Install
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\dev\windows\manage-services.ps1 -Action Start
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\dev\windows\manage-services.ps1 -Action Status
```

The script creates two Windows Task Scheduler tasks under `\EHN\`, without boot/sign-in
triggers. They run hidden under the installing user's signed-in account; no password is
stored. The commands override execution policy only for that PowerShell process, not the
machine or user policy. If registration is denied, run the installation from an elevated PowerShell under
that same account. Start tasks manually after signing in. Do not install as a different user:
the gateway uses that account's `%USERPROFILE%\.ehn-aprs-gateway\config.json` and USB audio.
Signing out ends this interactive-user setup; it is not an unattended Windows service.

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\dev\windows\manage-services.ps1 -Action Stop
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\dev\windows\manage-services.ps1 -Action Restart -Service Basestation
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\dev\windows\manage-services.ps1 -Action Start -Service APRS
```

`-Service` accepts `All` (default), `Basestation`, or `APRS`. Starting checks HTTP readiness
and refuses a port already occupied outside the task. Stop existing foreground/chat-launched
instances before the first start. The service tasks have no execution time limit. Their
workers restart failed Python processes after one minute, up to 999 times per worker run;
Task Scheduler is also configured to retry a failed worker up to 999 times. Python failure
recovery is handled by the worker because on-demand task failures did not reliably trigger
Scheduler recovery in live testing. This is process recovery, not detection of
hung servers; use Status and Restart if a running process stops responding.

Each Python run writes timestamped stdout/stderr logs under `var\logs\services`; retain or remove old
logs as needed. The Basestation uses `dev\windows\env\local-station.env` and listens on
`http://127.0.0.1:18098`; the Gateway listens on `http://127.0.0.1:18099`. These are loopback-only
for local operation, not phone/LAN access. The manager also keeps per-service PID/start-time
records there, allowing Stop to terminate the verified Python process tree after ending
the scheduled worker. Do not edit or remove those records while services are running.

Dire Wolf still starts only through its UI controls, not on task startup/recovery. Stopping
or restarting the APRS task with this script first asks its API to stop its managed modem;
if that request fails, the script stops with an error rather than abandoning a running
modem. Do not use Task Scheduler's End button to stop a gateway with an active modem.
An unexpected process/task termination may leave a Dire Wolf child alive; inspect modem/KISS
status before starting it again. No automatic modem restart or RF transmission is enabled.

## Local API

- `GET /api/v1/config` — retrieve saved gateway-owned settings.
- `POST /api/v1/config/validate` — validate submitted settings without saving.
- `POST /api/v1/config` — validate and atomically persist settings.
- `GET /api/v1/status` — versioned (`api_version: 1`) service, Dire Wolf process, KISS
  transport connection, hardware/serial status, packet/frame/decode counters, last
  TNC submission state, and station-configuration status.
- `GET /api/v1/serial-ports` — currently enumerated serial ports with description and stable
  hardware identifier, when available from the host.
- `GET /api/v1/activity?limit=100` — versioned bounded activity response with `positions`,
  `events`, `directed_messages`, `next_cursor`, `has_more`, and `activity_available`. Optional numeric cursors
  continue through the bounded in-memory event history. The receive loop itself decodes
  and classifies frames; transmission occurs only through the separate message/ACK API paths.
- `POST /api/v1/direwolf/start` — start Dire Wolf from the saved gateway configuration.
- `POST /api/v1/direwolf/stop` — stop the Dire Wolf child process managed by this service.
- `GET /api/v1/direwolf/packet-log?limit=50` — newest Dire Wolf `LOGDIR` entries (1–200),
  newest first, with parsed `level_value` and `logging_active`.
- `POST /api/v1/messages` — transmit one operator-composed APRS message (`{"addressee", "text"}`);
  see *Operator message transmission* below. Returns 202 with the outbound record.
- `GET /api/v1/messages` — versioned list of outbound message records held in gateway memory.
- `GET /api/v1/messages/{outbound_id}` — exact lookup in the live sender or bounded
  transmit history. The `source` is `live` or `history`; a null historical `message`
  means no retained record, not proof that no transmission occurred. Historical results
  include `recording_error` for errors observed in the current gateway process.
- `GET /api/v1/transmit-history?limit=100` — persistent gateway message and automatic ACK
  events, newest first (limit 1–200), plus any recording error in the current process.
- `GET /api/v1/direwolf/transmit-log?limit=100` — locally originated Dire Wolf console
  frames (limit 1–200), subject to buffering and the 2 MiB tail limit described above.

### Directed-message classification

Activity events carry `disposition` and `filter_reason`. `directed_messages` is the subset
of that page containing valid RF APRS text messages addressed to the configured callsign/SSID.
Bare callsigns and SSID 0 are equivalent; nonzero SSIDs must match exactly. Other addressees,
malformed text, and APRS ACK/reject controls are filtered from this subset but remain visible
in general activity. Third-party encapsulated messages never qualify.

The initial parser accepts printable ASCII text of 1-67 characters, with an optional
`{` followed by a 1-5 character alphanumeric message ID. Reply-ACK extensions and other
unsupported message formats are not accepted in this first slice. The Basestation panel
shows EHN-Directed Messages separately and keeps up to 500 messages in memory. Gateway
pages still share the bounded 1000-event observation history: this is not a durable inbox,
and slow/offline consumers can miss messages.

The Basestation resolves directed-message senders against APRS endpoints in its existing
local directory, displaying matched identity/user status, unknown sender, or ambiguous
association. Configure APRS endpoints using the existing directory user editor. Saved
addresses are uppercase and omit SSID 0; lookup also supports legacy lowercase and `CALL-0`
records. Multiple matching identities are explicitly ambiguous, not resolved by priority.
Disabled or unverified endpoints can still identify a directory association; this does not
authenticate the RF sender. Routing requires an enabled, eligible endpoint; verification
is a separate operator-set flag. To verify an endpoint, first assign an EHN Identity.
An endpoint may be enabled without being verified. No directory records are created by polling.

### Durable Basestation acceptance

The Basestation background ingest loop polls every two seconds, independently of whether
the panel is open. It stores directed-message text and sender/addressee metadata in the
existing delivery database before advancing its activity cursor. SQLite transactions
serialize acceptance; failed writes leave the cursor unchanged for retry and surface errors
in the service log and panel. Gateway stream IDs distinguish receiver restarts. A restarted
Basestation scans the gateway's retained activity from cursor 0 and consults its durable
observation keys, rather than accepting a repeated observation again.

Approved initial policy:

- Retain accepted messages and observation outcomes for seven days after initial acceptance.
- Numbered key: gateway ID, normalized sender/addressee, and APRS message ID; 24-hour window
  anchored to initial acceptance, not extended by duplicates.
- Identical retransmissions are `duplicate`; different text using that numbered key within
  the window is `conflict`, not newly accepted. The original text is preserved.
- Unnumbered identical sender/addressee/text is suppressed for five minutes.
- After the window, a new observation may reuse an ID or identical unnumbered text.

The live message list exposes `inbound_id`, `acceptance_status` (`accepted`, `duplicate`,
or `conflict`), and `durably_accepted`. The panel's `accepted_messages` projection shows the
latest 100 retained records plus durable duplicate/conflict counts, including after restart
or gateway unavailability. Seven-day expiration runs during background ingestion and history
reads; when the Basestation is stopped, cleanup resumes on its next run. This is local message
receipt state, not directory promotion or replicated delivery ownership.

The gateway still has only a bounded in-memory observation buffer: offline/slow consumers
can lose traffic before it reaches the Basestation. There is no durable gateway outbox,
candidate creation, or routing. Gateway-originated observations report
`acceptance_status: not_implemented`; only a successful Basestation database commit changes
the Basestation projection.
Restart both applications to load this code; an APRS service restart stops its managed
modem, so do this only when the operator is ready to interrupt reception.

### Bidirectional EHN routing trial

The Basestation delivery database has a per-recipient APRS outbound record for
direct and local group routing. Records are keyed by source event and recipient, so replaying
the same event does not create another record; conflicting content is rejected.
Text is checked against APRS framing limits before storage. An experimental dispatcher
can submit these records and persist gateway ACK, rejection, no-ACK, failure, and
cancellation outcomes. It checks recipient eligibility and the shared plaintext policy
before submission. Gateway retry timing and transmit controls remain in effect.

Routing is off by default. `BASESTATION_APRS_RF_ROUTING_ENABLED=1` sets its
initial state and requires `BASESTATION_APRS_RF_ENABLED=1` and the standalone Gateway
API URL. The APRS RF Workbench has an **Enable/Disable routing** button when accessed
locally through a loopback-only Workbench. On a trusted private network,
`BASESTATION_APRS_RF_ROUTING_LAN_CONTROL_ENABLED=1` also enables that button on a
LAN-bound Workbench; there is no authentication, so anyone who can reach it can change
routing. Its last setting is stored in the Basestation
delivery database and overrides the environment's initial state on later restarts.
Disabling routing holds queued work in both directions and prevents new routing submissions;
re-enabling resumes the queue. A submission already handed to the Gateway may continue
its existing retries. This control does not disable operator sends, automatic ACKs,
position beacons, or the Gateway's transmitter.

For APRS-to-EHN, an addressed `@user message` or `& message` from a uniquely matched,
enabled APRS endpoint belonging to an active or observed user is routed using the
existing direct and local-group policies. Unknown, ambiguous, disabled or ineligible
senders are not forwarded. A callsign match does not authenticate the sender. The
accepted-message table shows queued, processing, submitted, partial, blocked, failed
or uncertain forwarding outcomes; submitted means handed to a local delivery path,
not delivered to or read by a person. Group outcomes list each network separately.
An interrupted submission is marked uncertain and is not automatically repeated.
Duplicate and conflicting APRS observations do not initiate another forwarding.
Messages received while routing was enabled and the Basestation was offline can be
processed from the gateway's retained activity. Messages received while routing was
disabled are not forwarded later. The gateway buffer is bounded and may lose messages
while the Basestation is offline.

When enabled,
eligible EHN direct messages and local group fanout can queue individual APRS deliveries.
Meshtastic group forwarding is restricted to the configured group channel and local group.
Oversized or invalid APRS text is rejected, not truncated. The APRS RF Workbench's
EHN to APRS Deliveries panel shows the latest 100 durable per-recipient records,
including their text, state, and details, even when the Gateway is unavailable.
It is separate from the gateway's in-memory transmit history. An ACK confirms APRS
protocol receipt, not that a person read the message; no ACK does not prove non-receipt.
This remains a development trial; outbound delivery record retention is not yet defined.

When enabled for development, a Basestation restart requeues interrupted submissions.
For submissions with a known gateway ID, it first checks the active sender and retained
history: a saved ACK stays acknowledged, an active retry is left alone, and a message
without an active retry can be sent again as a new message. History is bounded and may
be incomplete; a resend can duplicate delivery. A reported history error prevents
automatic resend of that record. Run only one Basestation against a delivery database.

### Operator message transmission

The Basestation APRS message composer retains its draft, focused field, cursor/selection,
and scroll position during automatic data refreshes. Receiver activity and transmit status
continue updating while typing; the composer is still disabled if transmission becomes
unavailable.

### APRS registration trial

Set `BASESTATION_APRS_RF_REGISTRATION_ENABLED=1` in the station environment and
restart only the Basestation (not the gateway or Dire Wolf). The feature defaults
off and requires the standalone APRS Gateway API. Approval requires a loopback Workbench
by default. On a trusted private network, set
`BASESTATION_APRS_RF_REGISTRATION_LAN_APPROVAL_ENABLED=1` to allow approval and
rejection through a LAN-bound Workbench. This provides no authentication: anyone
who can reach the Workbench can make registration decisions. It does not enable
the separate APRS routing control. A fresh `REGISTER` sent directly to the gateway address first checks the
exact sender callsign-SSID in the local Directory. A unique, enabled endpoint with
an active or observed user and identity updates presence and queues
`<display name> observed`; it does not create or change an APRS registration. Existing registration
history, including old approved or revoked decisions, is not used as authorization.
Disabled or ambiguous Directory endpoints are reported as conflicts rather than
treated as unknown. This presence update does not dispatch waiting messages.

An unknown exact callsign-SSID creates a pending local Directory user named for
the base callsign, with a disabled APRS endpoint. A different SSID is not
automatically associated with the same base callsign.
Only a numbered request can receive a protocol ACK, which means stored receipt
only. With gateway message transmission enabled, either kind of request can
receive the separate `Registration pending approval.` message through the normal
gateway transmit path. A retransmission of the same accepted message does not queue
another response. Unnumbered repeated requests are deduplicated for five minutes
and numbered requests for 24 hours.
While a request is pending, a new distinct `REGISTER` queues a "Registration still
pending approval." reply; retransmissions do not. Requests already queued or being
sent are coalesced, and replies remain subject to the normal gateway rate limits.

In **Directory**, select the pending user and approve or reject it. Approval
enables its APRS endpoint. A separate user is the default even when another APRS
SSID shares the base callsign. If an existing eligible user is named for the base
callsign and has no APRS endpoint, the operator may instead merge the pending
APRS endpoint into that user. The merge removes the pending user and its other
details; it does not change the existing user's status or other endpoints.
Approval and subsequent observed replies use the linked Directory user's display name, when
it fits APRS's text restrictions; otherwise the reply says the name is unavailable
over APRS. Duplicate exact endpoints must be resolved first. Rejection retains the
Directory user with rejected status and a disabled endpoint, and sends no automatic
rejection reason. A subsequent distinct `REGISTER` returns that user to pending,
subject to the pending queue limit and deduplication.
Previous operator decisions remain in the audit log. Existing endpoint access is managed
in the Directory, not by revoking an APRS registration. Neither approval nor a directory match
authenticates the RF sender.

The approval notice is separate from pending status. An unsent pending notice
is replaced by the approval notice if approval occurs first. Replies respect the
gateway transmit switch and send limits. The Workbench reports submission, not
RF delivery; use the outbound panel for APRS ACK status. Uncertain replies are
not automatically resubmitted. Pending users remain until an operator decides;
unsent notices are eligible for ten minutes. Forwarding,
cross-network permissions, and rule execution are not enabled in this phase.

For the first test, send `REGISTER` from the handheld and verify the pending
Directory user and pending reply. Expect a receipt ACK only for a numbered request when
automatic ACKs are enabled. Then approve and verify the separate approval reply.
Resend the same numbered message or an unnumbered retransmission within its deduplication
window and check that it does not create another reply. A new approved request queues
an observed reply.

### Message transmit policy

The gateway setting `message_tx_enabled` is the message-transmit kill switch. It is off by
default and requires a callsign and checked frequency. TCP Dire Wolf also requires
non-null audio output and a confirmed PTT/VOX path; Serial KISS relies on the radio's
persisted external `TX_ALLOWED` safety setting. It is enforced by the gateway transport,
not by Dire Wolf, so toggling it does not require a modem restart. The Basestation APRS panel's *Send APRS
Message* form proxies through `POST /api/gateways/aprs-rf/send`, which applies the shared
APRS ham-plaintext gate; the Basestation never writes KISS frames.

Current gateway message policy, including operator-composed and enabled EHN-routed messages:

- The gateway writes one UI frame `SOURCE>APZEHN::ADDRESSEE:text{ID` with **no digipeater
  path** (bench/direct) through the currently connected TCP or serial KISS transport.
- Sends are refused unless the kill switch is on and the selected KISS transport is ready
  (403 when disabled, 409 when the modem/TNC is not ready). TCP additionally requires the
  managed Dire Wolf to be running the saved configuration.
- One new message per 30 seconds (429 with `retry_after_seconds`); retries are exempt.
- Each message gets a 1-5 digit ID and is retried up to 3 times at +30 s, +60 s, and +120 s,
  then marked `no_ack` 120 s after the last attempt.
- A received `ackID` / `rejID` from the addressee to the gateway address ends retries with
  `acked` / `rejected`; the matching event is tagged `outbound_match`.
- Before every retry the kill switch, modem state, and gateway address are re-checked;
  otherwise the message is `cancelled`. KISS write failures are `failed`.
- `sent_to_modem` means the local KISS transport accepted the frame; it does not confirm
  on-air transmission, remote receipt, or APRS acknowledgement.
  The gateway retains a bounded diagnostic transmit history, but does not restore its
  active retry queue on restart.

### Automatic acknowledgements

The independent `auto_ack_enabled` switch is off by default and requires the same radio
checks as operator message transmission. For each fresh numbered observation confirmed as
accepted or duplicate by Basestation's database, Basestation posts its `stream_id` and
`event_id` to the loopback `POST /api/v1/acknowledgements` endpoint. The gateway looks up the
original directed message and sends `ackID` directly to its sender without adding a new
message ID or scheduling retries. This callback is for the trusted local Basestation.

The gateway drops observations older than 60 seconds, sends at most one ACK per two seconds,
and allows another ACK for the same sender and message ID after 15 seconds only on a new
observation. Conflicts, unnumbered messages, and ACKs themselves do not trigger callbacks.
The live directed-messages panel shows the outcome; `sent_to_modem` does not prove that the
remote station heard it. Diagnostic ACK handoffs are recorded in transmit history, but there
is no durable ACK outbox or automatic ACK replay.

## Tests

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -p 'test_aprs*.py' -v
```
