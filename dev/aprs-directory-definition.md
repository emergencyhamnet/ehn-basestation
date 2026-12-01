# APRS Local Directory Definition

**Status:** Proposed design for operator review. The APRS Gateway is a separate radio/protocol
service; the Basestation remains authoritative for EHN identities, directory records, routing,
and policy. This document does not authorize RF transmission or implement the service,
storage, commands, position rules, or APIs.

## 1. Purpose and boundaries

The Basestation owns the canonical EHN directory and main database. APRS callsigns are
network identities/endpoints that may be associated with an EHN identity; they are not a
separate population of permanently registered APRS users.

- Hearing ordinary APRS traffic does not create an EHN user, directory record, or trusted
  identity. The gateway applies its receive/filter policy before publishing activity to the
  Basestation.
- The Basestation APRS panel presents gateway-accepted observed activity separately from
  messages the gateway identifies as addressed directly to the configured EHN APRS address.
- Only a valid message addressed to that gateway address enters EHN inbound-user candidate
  resolution. The Basestation matches the sender's normalized APRS identity against its
  directory and applies the matched identity's status, permissions, and requested-action
  policy. An unmatched sender is handled as an inbound candidate under the existing
  Basestation policy, not trusted or authorized by being heard.
- A directory match associates a network identity with an EHN identity; it does not
  cryptographically authenticate the RF sender. Registration, identity linking, command
  authorization, and position monitoring/rules remain separate operator-controlled concepts.
- Position and message data are observations, not proof of presence, reachability, delivery,
  safety, or distress.
- APRS-IS observations remain distinct from RF observations. This design is for the local RF
  directory and does not add APRS-IS-to-RF forwarding.
- Directory storage and status display do not themselves transmit. APRS RF messaging and
  operator-composed test transmission follow the staged radio validation plan; transmission
  controls are separate from modem process start/stop.

## 2. APRS Gateway ownership and UI

APRS radio/protocol operation is a separate gateway service, following the integration model
used by other external gateways. The APRS Gateway owns its radio/modem connection, APRS
configuration, packet decoding, and receive filtering. Its runtime and API operate
independently of its optional setup UI. The Basestation connects through a defined API/adapter,
owns the canonical EHN directory and inbound-message policy, and consumes gateway status,
settings, accepted observations, and EHN-addressed messages. Radio/modem settings are not
duplicated as Basestation-owned configuration.

The target data flow is:

```text
Radio and USB audio interface
  <-> Dire Wolf (or another selected audio modem/KISS TNC)
  <-> APRS Gateway runtime, protocol decoder, and receive filters
  <-> APRS Gateway API <-> Basestation gateway adapter
                         <-> Basestation APRS panel and inbound-message router
                         <-> Basestation main directory/database
```

Keep the basestation boundary as standard and transport-independent as practical. Prefer the
existing basestation `GatewayAdapter` contract and gateway registry for integration. The
standalone service should publish a documented, versioned, conventional API for gateway
status and paginated/cursored inbound events; HTTP/JSON with an OpenAPI description is the
initial proposal. The basestation adapter is only a client/translation layer: it maps that
contract into the existing generic gateway interface. Add or change shared basestation
contracts only when the change is reusable across gateway types; do not introduce APRS-only
behavior into the generic core.

All RF/APRS protocol behavior stays in the APRS Gateway service: audio and modem handling,
KISS/AX.25 parsing, packet classification, decoding, and receive filtering. The Basestation
does not parse raw RF/APRS frames. The gateway publishes accepted observations and a distinct
stream of valid messages addressed to its configured EHN address. The Basestation owns
directory identity matching, candidate-user resolution, authorization, routing, and
authoritative EHN records in its main database. It may keep bounded message/observation
history needed by its existing directory and event model; it must not maintain a second
gateway configuration or raw-protocol implementation.

### Directory-owned registration impact review

**Local trial update, 2026-11-21; RF validation pending.** The Directory has
a shared endpoint resolver, registration service, transport-keyed request storage
and generic approval API. The service uses the shared classifier and accepts
direct requests only; APRS uses it and submits replies through a registered RF
adapter and the common directed-send interface. The RF adapter is explicitly
non-routable and permits only system replies; it consumes directed messages through
the durable API callback rather than exposing them to the normal message router.
Other transports are not enabled for automatic registration. The current standalone APRS
Gateway is already separate from the Directory: it publishes directed messages and
provides generic message-send and protocol-ACK operations. The APRS-specific
`APRSRegistration` coordinator runs inside the Basestation Directory, not inside
the standalone radio service.

The intended shared flow is:

1. A transport gateway validates native traffic and emits a normalized directed
   message with its network, native sender, receive time and correlation/receipt
   evidence. It does not query the Directory or decide who is registered.
2. The Basestation common ingress classifier recognizes the whole-message
   `register` token and delegates to a Directory-owned registration service.
3. The Directory resolves the endpoint, enforces eligibility and ambiguity rules,
   updates appropriate presence, and, when automatic requests are enabled for that
   transport, creates or reopens a pending user for operator review. It records
   decisions and produces reply intent; a new request is not automatic approval.
4. The core submits the reply through the gateway adapter. The gateway enforces
   native format, transmission switches and rate limits and reports the result.
   Receipt ACK, registration decision, transport submission and delivery are
   distinct outcomes.

Initial scope is APRS enabled through the existing opt-in behavior. Preserve its
exact callsign-SSID matching, pending/rejected retry, manual approval and limited
operator-selected merge, current replies, deduplication, notice recovery and RF
safeguards. Ordinary heard traffic must not become a user. Other transports must
not acquire automatic pending-user creation or changed replies merely because the
common service exists. The APRS trial currently checks the local Directory only and
its presence update does not dispatch waiting messages; preserve both behaviors
unless a later decision explicitly changes them.

| Component | Current state and impact |
|---|---|
| APRS RF | Its RF adapter consumes a bounded activity stream, durably accepts directed messages and requests ACKs only after acceptance. Registration uses the shared classifier and Directory service. Bidirectional EHN routing is independently opt-in and requires eligible Directory endpoints. The separate APRS-IS adapter is receive-only and is not the RF service. |
| Directory | Generalize request/decision persistence, operator controls and audit without deleting existing APRS history or users. Migrate pending, rejected, approved, queued, sending and uncertain states safely; avoid replaying uncertain sends. Preserve atomic approval/merge and conflict handling. The current APRS endpoint normalization and callsign-based merge must remain transport-specific policy, not assumptions applied to other networks. |
| Core | Shared `message_policy` recognizes `register`. The Directory registration service checks it for explicitly enabled transports; APRS carries receipt identity and timestamps through its durable callback. The normal router's existing registration behavior for other transports remains unchanged. |
| SMS/RCS | The Workbench currently queues `registered` or `unknown user` after lookup when a usable return phone number exists. Keep that behavior while automatic requests are disabled. Name-only RCS evidence is not a verified number and may not provide a reply destination. |
| MeshCore | Direct messages enter the shared classifier; private-channel group messages take a different fanout path. `register` does not currently have a general automatic radio reply. Do not treat group traffic or an unresolved/partial sender key as a safe registration request. |
| Meshtastic | Text ingress uses the shared classifier, including configured group-channel traffic, but there is no general registration reply path. Do not assume a group message is a direct, authenticated request or that a node ID proves a human identity. |

The present `GatewayAdapter` is a small Python interface, not a fully uniform
durable event/acknowledgement contract: Meshtastic drains events, SMS receives
phone pushes and MeshCore polls its runtime. Adapt these deliberately rather than
assuming every adapter already provides equivalent cursor, replay, identity or
delivery semantics. Gateway buffering is currently bounded, so durable acceptance
cannot recover messages lost before the Basestation receives them.

Implementation must preserve the live Directory, replication metadata, audit history,
pending requests and reply states across restart and migration, including requests
arriving during migration. The existing `aprs_registrations` table, inbound receipt
and observed-reply state must be reconciled without duplicate requests or duplicate
RF replies. An APRS ACK confirms durable receipt, not Directory approval; crash
recovery must also account for the fact that receipt and Directory state currently
live in separate stores. Fresh APRS registrations are marked as queued in the same
transaction as their durable receipt. On restart, queued work is recovered even
when the observation is no longer fresh; a Directory receipt records each decision
transactionally so an interrupted retry cannot repeat a decision after approval or
resend an already handled observed reply. Queued work is retained until processed.
This recovery has focused simulated-interruption tests; it does not recover traffic
lost before the gateway delivers it to the Basestation.
Main Directory synchronization and cross-station conflict
resolution are not yet implemented and must not be implied by this change.
Existing presence timestamps may be ISO strings or Unix seconds from a mesh
gateway. Registration compares either format; an unparseable prior timestamp is
logged and preserved without blocking the registration reply.

The local Basestation was updated after the old writer was stopped and fresh
Directory, delivery and authority backups passed integrity checks. The APRS Gateway
and modem were not restarted. Live registration messages still require operator
testing.

The in-progress storage migration copies legacy APRS request rows once into
`registration_requests`, preserving their request and notice fields. The old table
is retained as a historical snapshot and is not updated after migration. Do not run
old and new Basestation processes against the same Directory concurrently or roll
back to the old code against a migrated live database: it would read stale request
state. Stop the old writer before migration, and plan any rollback around reconciling
newer Directory and delivery data rather than blindly restoring a backup.

Before enabling any additional transport, decide its stable endpoint and reply
capability, naming and merge policy, eligible direct-message scope, deduplication
identity, abuse/rate limits, authority-unavailable behavior and approval policy.
Test known, unknown, ambiguous, disabled, rejected/retry, duplicate, restart and
concurrent cases per transport; include migration tests against copies of existing
databases and verify protocol ACK and uncertain-send behavior. Do not enable a
transport just because its adapter implements the common interface.

The APRS Gateway UI is the configuration surface for:

- Audio input device selection and selected-device availability.
- Modem mode and supported baud rate (initially 1200-baud AFSK, subject to modem validation).
- KISS endpoint/listener configuration and connection health.
- APRS station callsign and SSID.
- Station position (latitude/longitude), coordinate validation, and position source.
- Configured receive frequency as station metadata. With the current analog radio/audio
  connection, frequency selection and confirmation remain manual unless a supported radio
  control interface is later added.
- Receiver state, packet/decode counts, last receive time, configuration validation, and
  modem lifecycle state.

### Initial setup and status screen

The first APRS Gateway UI should be a small, standalone **Setup and Status** screen, using the
MeshCore gateway panel as a visual reference for a clear status summary, refresh action, and
grouped operational details. Reuse the simple status-card/table approach, not the basestation
Workbench as the APRS UI host or owner. The current MeshCore panel is an operations view, not
a gateway configuration editor; do not assume it already provides an APRS-ready configuration
pattern or move APRS controls into the basestation.

Keep the initial screen focused on:

- **Modem status and controls:** Dire Wolf process state/PID, KISS listener reachability,
  configuration-applied state, recent log location, and start/stop controls for the process
  launched by the gateway. Packet/decode counts appear when the APRS receiver is attached.
- **APRS station address and position:** callsign, SSID, latitude, and longitude. Explain
  that callsign plus SSID is the address the gateway uses in APRS packets; it is not an EHN
  account, login, or identity-verification status. Validate the address and coordinate ranges.
- **Modem configuration:** Dire Wolf executable path, audio input, supported modem profile,
  and KISS port. Save writes gateway-owned configuration; starting Dire Wolf applies it.
  Changes made while running are marked pending until the operator restarts the process.
- **Radio setup:** configured frequency as operator-entered metadata, with manual checks for
  radio tuning and VOX/PTT path. Do not present these as remotely measured device state.
- **Actions:** refresh status, validate/save configuration, start/stop the managed Dire Wolf
  process, and report errors and exit status explicitly.

Configuration is persisted and applied by the APRS Gateway service itself. A browser save
must not write basestation environment settings or a basestation-owned APRS endpoint. The
standalone gateway may serve its own UI and configuration API; keep administration loopback-
only initially. EHN directory management and message resolution remain in the Basestation;
they are not later screens in the gateway UI.

In the initial setup UI, saving persists gateway-owned settings and generates the matching
Dire Wolf configuration. Start/stop controls manage only a Dire Wolf child process launched
by the gateway; they do not send APRS packets. KISS reachability and process state are reported
separately. The standalone service reads KISS frames without writing to the connection and
reports bounded packet/decode counters and cursored in-memory activity through its versioned
API. Durable event storage and Basestation routing remain separate follow-on work.

The UI may manage software-modem configuration and service lifecycle where supported. It must
distinguish settings the gateway can apply from facts it cannot observe or control. For the
current analog radio, VOX/PTT state, selected radio frequency, and actual RF transmit
capability are manual operator checks; KISS does not report them. The radio validation plan
defines staged operator-composed and EHN messaging transmission separately from these modem
controls.

Gateway configuration persists in gateway-owned storage, separate from the Basestation's EHN
directory and delivery database. APRS identities associated with EHN users, inbound candidate
resolution, and EHN message state remain in the Basestation's canonical stores and follow its
existing synchronization rules. Gateway configuration changes are made through the APRS
Gateway UI or its secured local administration interface; do not add an unauthenticated
Basestation endpoint that edits gateway-owned radio settings. Define operator authentication
and network access for the gateway UI/API before remote administration; loopback-only is the
safe initial default on this development host.

The existing in-process RF/KISS receiver and its basestation environment settings are a
working prototype, not the target ownership boundary. A future implementation should migrate
the receive path and APRS settings into the separate APRS Gateway service and replace direct
Basestation-owned receiver configuration with the gateway API/adapter. The Basestation APRS
panel remains an operator surface for gateway status/key settings, accepted observations, and
EHN-addressed messages; it must not depend on the setup UI being open. The Basestation keeps
directory matching and inbound processing. Until migration is implemented, the current
prototype behavior remains unchanged.

This proposal's directory and receiver scope is RF/KISS. The existing APRS-IS receive-only
path remains separate and its observations must not be merged with RF observations. Whether
APRS-IS reception and its configuration should also move into the standalone APRS Gateway is
an open scope decision; do not silently migrate or combine the two paths.

## 3. Directory screens

### Initial Basestation panel checkpoint: 2026-11-10

APRS settings now live within the existing **Directory**, backed by the canonical
`GET /api/directory` records, alongside the other gateways. There is no separate APRS
Directory tab. The selected user's details appear in an independently scrollable, read-only
pane. Gateway endpoint cards show configured addresses, enabled/verified flags, priority,
capabilities, trust and replication settings. Expand **APRS automation** to inspect saved
message and position rules, including their conditions and recipients; the rules remain
inactive and belong to the user rather than each endpoint. Automatic refresh preserves the
pane's scroll position and expanded state for the selected user.

Select a user in **Directory**, then choose **Edit Automation Events** on its APRS endpoint card
to open a full-width rule editor within Directory. **Back to user details** returns to the
same selected user without discarding drafts. The existing user editor manages the APRS
endpoint association; rules apply to the EHN user and are shared across its APRS endpoints.
Preview users cannot open the live rule editor. Radio configuration and observed activity
remain in the APRS Gateway screen.

In **Edit selected**, **Edit Automation Events** is also available at the end of the
APRS endpoint section. Enter a callsign-SSID and choose this button to save the current
user form, then open the same rule editor directly. Save failures keep the form open
with its edits and an error message. Automation rules still save independently.

**Save User** shows progress and the result without waiting for unrelated Workbench
refreshes. Editing a rejected user also offers **Delete User**, using the same
confirmed permanent deletion as **Delete selected**; this is not a recoverable trash.

General heard activity and EHN-directed messages remain in the **APRS Gateway** screen,
separate from the directory list. There is no automatic registration, command authorization,
position monitoring, geofence evaluation, or notification-rule activation in this increment.
The remaining screen/detail/rule proposals below are not all implemented.

**Edit Automation Events** opens the persistent rule editor with three sections:
existing APRS/EHN identity settings, multiple message entries, and multiple position entries.
Each entry requires a fixed outgoing EHN message and one to three distinct canonical EHN
recipients. Message entries require an incoming phrase; position entries reveal inputs
appropriate to the selected event type. Add/remove controls and edited values remain drafts
until **Save APRS user settings** succeeds. **Discard edits / reload saved settings** reloads
the canonical data. Unsaved drafts survive polling and switching between users, but not a
page reload. Numerical thresholds and recipients start unset; an explicit cooldown is required.
Zero cooldown is accepted. Position geometry requires finite WGS84 coordinates, positive
thresholds/times (optional geofence dwell may be blank or zero), at least two observations where applicable, and an exit radius larger than
the entry radius. Input messages are printable APRS text up to 67 characters; output messages
are bounded to 1024 characters and checked with the shared ham-plaintext policy. This storage
limit is not permission or a guarantee of later delivery over any particular transport.

Settings are stored in `aprs_user_settings` within the active canonical EHN directory database,
and returned as `profile.aprs` by `GET /api/directory`. `POST /api/directory/aprs-settings` takes
`{"user_id": "...", "settings": {"revision": 0, "messages": [], "positions": [],
"execution_enabled": false}}`. Rules use the editor's named condition fields plus `response`,
`recipient1`, optional `recipient2`/`recipient3`, and `cooldown`; message rules add `input`,
position rules add `type`. Empty rule lists remove that rule type.

Saves atomically validate current recipient IDs and the APRS endpoint association, increment
the settings revision and the existing user's replication metadata, and audit counts/revision
without copying message text into the audit log. Stale revisions return HTTP 409 without
overwriting data; validation failures return HTTP 400. General user edits preserve APRS rules;
deleting/resetting users removes their settings. APRS settings accompany canonical directory
read/export projections, but this increment does not implement gateway or interstation
synchronization of rules.

**Execution stays disabled**, including on the server: saves requesting activation are
rejected. This increment does not synchronize subscriptions, authorize senders, evaluate rules,
queue notifications, or transmit. Normal EHN destination/content policy and final rendered
delivery limits must be rechecked when execution is implemented.

Run the focused JavaScript checks from the repository root:

```powershell
node --test .\tests\test_aprs_directory_panel.cjs
python -m unittest tests.test_aprs_settings tests.test_directory_store -q
```

### Observed APRS Activity

This panel view shows recent activity accepted by the APRS Gateway's receive/filter policy.
The gateway may classify other received traffic as filtered; ordinary station beacons and
filtered traffic do not create EHN directory records or inbound-user candidates. Activity
rows are observations, not registered stations, EHN users, or proof of identity.

| Column | Meaning |
|---|---|
| Callsign-SSID | Normalized station address, including a nonzero SSID |
| Classification | Gateway packet category and receive/filter disposition |
| First observed | Earliest observation retained by the gateway |
| Last observed | Most recent receiver observation; label as “last observed,” not “online” |
| Traffic | Gateway-reported packet counts by supported category |
| Last packet | Packet category and receiver-observed time |
| Last position | Latest valid coordinates and position time, if any |
| Source | RF receiver identity and configured receive frequency |

This is a bounded activity browser, not a station directory. It may show gateway-accepted
observations without creating persistent per-callsign records in the Basestation. Filters
should include callsign search, packet category, disposition, and last-observed time. Retention
of the gateway's raw/accepted observation history is configured at the gateway; the
Basestation retains only the bounded projection needed for its panel and EHN message handling.

### EHN-Directed Messages

Show messages that the gateway has validated as addressed directly to the configured EHN APRS
address in a separate panel/list from general observed activity. The gateway filters irrelevant
traffic and publishes this stream separately; do not infer EHN relevance from a position,
beacon, third-party encapsulation, or message addressed to another station. Each message enters
the Basestation's existing inbound candidate and identity-resolution flow, then follows
directory status, authorization, and requested-action policy. Show the resolution/result
(matched identity, unknown candidate, rejected, or routed) without presenting an APRS address
match as RF authentication. The Basestation owns the resulting EHN user/message state; the
gateway owns packet reception and protocol-level classification.

### EHN-Associated Stations

The EHN directory remains the Basestation's existing canonical directory. APRS addresses are
network identities/endpoints attached to EHN identities or inbound candidates through the
existing operator/reconciliation policy. Do not create a permanent directory row for every
station heard. Recent gateway observations belong in the activity panel; a directly addressed
message may create or update an inbound candidate only through the normal Basestation
inbound-message flow.

### Station Detail

Selecting a row opens a detail view with:

1. **Identity and registration** — normalized address, registration state, station category,
   independent registration/authorization/monitoring state, interaction state, optional EHN
   user link, and operator notes.
2. **Last observed** — last packet time, receiver, frequency, packet categories/counts, and
   path evidence. Path content is evidence only; it does not by itself prove a direct RF path.
3. **Position** — last valid position, embedded APRS timestamp (if present), separate
   receiver-observed timestamp, format/quality, symbol, and supported motion fields.
4. **Status and telemetry** — last supported status/Mic-E/weather/telemetry values, with
   unsupported or uninterpreted values clearly identified.
5. **Messages** — only messages actually heard, with source, addressee, message ID, received
   time, and independent ACK/command/response states when those features exist.
6. **Events and rules** — triggered, suppressed, or operator-reviewed events and their
   evidence. Silence is never presented as proof of a failure or emergency.
7. **Raw observations** — bounded recent packet history, decoder warnings, and replay/live
   source marking, subject to the configured retention policy.

### Registered Stations

This is an operator-managed collection, not a subset of observed stations: an operator may
create a record by entering a callsign-SSID before it has ever been heard. Each row makes the
distinction between configured registration, observed activity, EHN interaction, optional
EHN identity association, command authorization, and position monitoring visible.
Registration, command authorization, identity linking, and position-rule activation are
separate controls; enabling one does not enable any other.

## 4. Directory and message data

The Basestation's existing directory and main database are authoritative for EHN users,
identities, endpoints, routing and synchronization. An APRS callsign-SSID is represented as an
APRS network identity/endpoint on an EHN directory identity when matched or operator-managed;
do not create a separate registered-APRS-user database or a persistent station row merely
because a beacon was heard. Normalize callsigns consistently for lookup while preserving the
wire address for display/diagnostics; bare `CALL` and `CALL-0` should share a lookup key unless
an explicit product decision says otherwise.

The gateway filters and classifies received traffic. The Basestation panel may show bounded
gateway-accepted observations, but ordinary RF activity does not create an EHN user or
candidate. A valid message addressed exactly to the gateway's configured EHN callsign-SSID is
published on a distinct EHN-directed message stream. The Basestation passes those messages
through its existing inbound candidate, directory matching, authorization, and requested-action
flow. A sender identity match associates the message with an EHN identity but does not
authenticate the RF transmitter. Unknown senders follow existing inbound candidate policy.

Persist only the APRS endpoint association and message/observation state needed by the
Basestation's existing directory, routing, audit, and operator-panel behavior. Gateway
protocol configuration and raw KISS/APRS decoding remain gateway-owned. Any bounded activity
or message history persisted by the Basestation must use its existing data ownership,
synchronization, audit, and retention conventions; do not mirror every heard station into the
directory. Preserve receiver-observed UTC separately from any timestamp embedded in a packet.
Deduplicate message processing so a retransmission cannot execute an action twice.

Position monitoring and rules, if added, attach to an operator-managed EHN identity and start
disabled. The Basestation stores the operator's rule/authorization choices; the gateway
supplies decoded observations and does not independently create users, authorize commands, or
decide EHN actions. A rule match creates a local operator-visible event and, when configured,
may queue a fixed EHN notification to selected directory users as defined in Section 5.
Position, message, and rule history must have explicit retention and privacy policies before
durable storage is implemented.

## 5. Position options

Position monitoring is available only when an operator explicitly enables it for a matched or
operator-managed EHN identity. Hearing a station does not create an EHN user or monitoring
record. Neither receiving an EHN-directed message nor linking an APRS endpoint automatically
enables position monitoring. Position observations from other stations may appear in the
gateway-filtered activity view but must not create EHN directory records, rule events, or
outbound actions.

### Position display

- Show the latest valid position and its receiver-observed time.
- Show embedded APRS time separately; never substitute it for receiver time.
- Include format and available quality/ambiguity metadata.
- Mark stale positions with age and “last reported position”; never imply that the station
  remains there now.
- Display latitude/longitude in decimal degrees and optionally link to a map. Do not require
  a map for initial delivery.

### Operator-configurable rule types

Position rules begin disabled. When an enabled rule's condition is met, the Basestation
records a local Workbench event and sends the rule's configured fixed notification through
normal EHN routing to its selected EHN user recipient(s). This is an EHN message, not an APRS
RF reply or position beacon. The rule configuration includes the outgoing text and one to
three EHN directory recipients, selected with the same Basestation directory user selector used
for Section 6 phrase rules. Validate and display recipients consistently across both rule
types. Use the bounded-text, recipient validation, delivery tracking, and content-policy
safeguards in Section 6. Show the triggering station, rule, observed position/time, and
per-recipient notification status in the APRS panel. Failed or suppressed notifications remain
visible as rule events; a position report never implies successful delivery.

Position rules do not require an APRS message ACK. The Basestation owns the active geofence/
position subscriptions because it owns the EHN directory and rule configuration. It publishes
the current normalized APRS endpoint set for enabled position rules to the APRS Gateway.
For each decoded position report, the gateway matches the source callsign-SSID against that
active set and forwards matching observations to the Basestation's position-event stream.
The gateway does not receive geofence geometry or evaluate entry/exit rules; the Basestation
evaluates each matched report against its configured rules, records any resulting event, and
queues the configured EHN notification.

Subscription updates must be versioned and reconciled so the gateway can report which
Basestation subscription snapshot it has applied. On disconnect or stale subscription state,
the gateway reports the error and must not silently claim complete geofence coverage. A
position from a non-subscribed station may still appear in the gateway's general accepted
activity view, but it does not enter the Basestation geofence evaluator.

| Rule | Operator settings | Safeguards |
|---|---|---|
| Geofence entry/exit | Center, radius, entry/exit selection, optional dwell time | Initial position establishes state only; hysteresis or repeat observations prevent GPS-jitter alerts |
| Proximity to point | Center, arrival radius, departure radius | Separate arrival/departure thresholds; require a recent, valid position |
| Significant movement | Distance threshold and chosen baseline | Measure from last alert or explicit baseline, not just the preceding beacon |
| Stationary for duration | Duration, movement radius, minimum observations | Require enough valid samples; silence alone does not establish stationary state |
| Starts moving | Minimum displacement and observations; optional prior stationary rule | Require an established prior state and suppress jitter |
| Not observed recently | Timeout since receiver observation | Phrase event as “not observed recently”; do not infer stopped, missing, or emergency |

For geofence/proximity rules, center and radii are explicitly entered in WGS84 decimal
degrees/meters. No site radius, dwell time, movement threshold, or inactivity timeout should
be invented as a universal default. The operator sets them for each station/rule. A preview
may show the configured geometry before enabling it.

Each rule stores enabled state, creation/update actor and time, last evaluation, prior state,
cooldown/suppression reason, and the observation that triggered a transition. The first valid
observation establishes a baseline and does not trigger an entry, exit, arrival, departure, or
movement event.

#### Position matching performance

The active subscription set contains normalized APRS endpoints for identities with at least
one enabled position rule. The gateway must match each decoded report against an indexed or
hash-based endpoint set, not scan all Basestation users or geofences. The Basestation then
evaluates only the enabled rules associated with the matching identity. Subscription updates
must replace/reconcile the active set without blocking packet reception.

Initial performance acceptance target (a test goal, not a configured product cap):

- 500 active APRS position subscriptions.
- 10 decoded position reports per second sustained for 15 minutes.
- 95th-percentile time from report receipt by the gateway to completed Basestation rule
  evaluation below 1 second.
- No lost reports or duplicate rule notifications during the sustained test; queue depth and
  processing latency remain bounded and return to baseline after the test.

If this target is not met, measure gateway matching, API delivery, Basestation rule evaluation,
and notification queuing separately before increasing limits or weakening delivery guarantees.

## 6. APRS phrase-triggered EHN notifications

This feature maps a short incoming APRS message body to a fixed outgoing EHN message. The
outgoing message is delivered through normal EHN routing to one or more EHN directory users
selected by the operator, with a maximum of three recipients per rule in the initial release.
It is not an APRS RF reply and does not transmit over the radio.
These are operator-configured notification rules, not a standardized APRS command vocabulary
or a distress protocol.

An operator creates a rule with:

- One bounded, printable incoming trigger phrase, validated against the APRS message-body
  limit supported by the gateway.
- One bounded outgoing text message, which may be a sentence and is validated against EHN
  content policy and the applicable routed-delivery limits.
- One to three explicit EHN user recipients selected with the Basestation directory user
  selector. Three recipients is the per-rule maximum for both phrase and position notifications
  in the initial release; the limit may be raised later based on operator need and load testing.
- An enabled/disabled state and auditable creator/updater, timestamps, and delivery outcomes.

When the gateway publishes a valid message addressed exactly to the configured EHN APRS
address, the Basestation resolves the sender's APRS endpoint to an EHN identity and evaluates
only rules that are enabled and authorized for that matched identity. Compare the complete
message body after APRS protocol metadata is removed, trimming surrounding whitespace and
ignoring case. Do not match substrings, aliases, wildcards, or parameters. An exact match
queues the configured outgoing text to each selected EHN recipient through ordinary EHN
routing/policy. The outgoing text is fixed configuration: do not interpolate untrusted
incoming message content or execute arbitrary user-supplied actions.

Rules and recipient lists start disabled/empty and require explicit operator configuration.
Only messages addressed to this gateway qualify; overheard messages, other addressees,
malformed packets, and gateway-filtered traffic cannot trigger a rule. Unknown senders do not
trigger automatic notifications until the Basestation's candidate/identity policy explicitly
allows and authorizes them. An APRS callsign match is not authentication; operators should
consider spoofing risk before authorizing a sender to trigger messages to EHN users.

Apply inbound deduplication so a repeated APRS message ID cannot queue duplicate notifications.
Enforce rate limits/cooldowns and the Basestation's normal content and destination policies.
Persist each trigger decision and per-recipient delivery outcome in the Basestation's message
state so the panel can distinguish matched, suppressed, queued, delivered, and failed states.

For a valid, numbered APRS message addressed directly to the configured gateway address, send
the APRS protocol ACK after the Basestation confirms durable acceptance of the inbound message
and its deduplication key. The gateway/Basestation API therefore needs an explicit durable-
acceptance result before the gateway transmits the ACK. A valid addressed message may be
accepted for processing even if its sender is not yet matched to an EHN identity; candidate
handling and any notification rule decision remain separate. Do not ACK malformed, filtered,
or non-addressed traffic, and do not invent an ACK for an unnumbered APRS message. A duplicate
numbered retransmission may be re-ACKed according to APRS protocol behavior, but must not
re-run its rule or queue another notification. An APRS ACK confirms protocol-level receipt
only; it does not mean an EHN notification was matched, queued, delivered, or read.

## 7. APRS Gateway UI, Basestation panel, and audit

The standalone APRS Gateway setup UI configures radio/modem operation and gateway receive
filters. It may be closed while the independently managed runtime continues operating. The
Basestation APRS panel remains an operational view and includes:

- Gateway connection/process health and key gateway-reported APRS settings.
- **Observed APRS Activity** from gateway-accepted observations, separate from EHN message
  handling and without creating a directory record for every heard callsign.
- **EHN-Directed Messages** published separately by the gateway after its address/filter
  checks, with Basestation candidate/identity resolution and action outcome.
- Position subscriptions for enabled Basestation geofence/monitoring rules are synchronized
  to the gateway. The gateway matches incoming position reports to the active APRS endpoint
  set and forwards matching observations; the Basestation evaluates its own geofence rules.
- APRS ACK status for numbered, directly addressed messages, shown separately from EHN
  notification and delivery state.
- Later, separately approved operator transmit controls and message/ACK state, routed through
  the gateway API and Basestation's existing policy.

The Basestation owns canonical EHN records, APRS identity-to-EHN matching, inbound candidate
resolution, requested-action authorization/routing, and any EHN message state in its main
database. The gateway owns radio/protocol configuration, packet decoding, receive filters, matching
position sources to the synchronized active subscription set, and APRS protocol ACK
transmission after durable acceptance. The Basestation owns that subscription set and
geofence evaluation. Any persisted gateway-originated event/observation in the Basestation is
a bounded operational/message projection, not a duplicate APRS station directory or APRS
parser.

Changes to Basestation directory links, candidate promotion, or EHN authorization follow
existing Basestation audit/synchronization rules. Gateway radio/filter configuration changes
are audited by the gateway. APRS callsigns and received packets are unauthenticated and may be
spoofed, stale, duplicated, or incomplete; display that limitation.

The gateway UI/API needs a documented operator access model. Start with loopback-only
administration on this development host; any remote control requires authenticated access
before deployment. The basestation-to-gateway API should use a separate service contract and
appropriate local-network protections. Do not assume the current unauthenticated basestation
Workbench is suitable for gateway administration. Keep that service API conventional and
documented so integration does not require APRS-specific additions to the basestation core.

## 8. Data ownership and implementation stages

Current implemented receive slice: the standalone gateway classifies standard RF text
messages addressed to its configured callsign/SSID and exposes `directed_messages` separately
within cursored activity pages. The Basestation panel resolves senders against its existing
local directory APRS endpoints and displays matched, unknown, or ambiguous associations
without creating directory users or authorizing actions. APRS endpoint saves normalize case
and SSID 0; nonzero SSIDs remain distinct. Other addressees, malformed messages, ACK/reject
controls, and third-party messages do not enter this stream. The Basestation now polls in the
background and commits accepted message text/metadata and observation outcomes to its existing
delivery database before advancing its cursor. Approved retention is seven days; numbered
retransmissions use a 24-hour sender/addressee/ID window and different-text ID reuse is a
conflict. Identical unnumbered messages use a five-minute window. No duplicate executes an
action. The panel shows durable history and duplicate/conflict counts. Gateway buffering
remains bounded/in-memory, so this does not guarantee recovery of traffic received while the
Basestation is offline. Candidate processing, gateway acceptance feedback/outbox,
subscription synchronization, ACK/TX, and rules remain pending.

The Basestation's main directory and existing synchronization model remain authoritative for
EHN users, identities, and APRS endpoints. Reuse the existing identity/endpoint structures
where possible; add only the Basestation-owned fields or operational history needed for APRS
identity matching, panel presentation, and later-approved features. Do not create a durable
gateway-owned station directory or persist a user for every heard callsign. The gateway owns
radio configuration, protocol state, filtering, and packet decoding; the API exposes accepted
observations and a distinct stream of valid EHN-addressed messages.

Implement incrementally, with each implementation phase separately approved:

1. **Review this definition:** settle the gateway API/event contract, gateway-side receive
   filtering, APRS endpoint normalization, panel views, and Basestation candidate/matching
   behavior. Confirm which accepted observations need bounded persistence in the Basestation.
2. **Separate APRS Gateway runtime:** move the existing KISS receiver and APRS-specific
   decoding/filtering into an independently managed gateway runtime; keep the setup UI
   optional and independent of runtime operation. Expose status, key settings, accepted
   observations, EHN-addressed messages, versioned position-subscription updates, and durable
   inbound-message acceptance results through a documented versioned API. Replace
   Basestation-owned receiver settings and direct KISS ownership with an API adapter. Keep
   EHN directory matching and processing in the Basestation.
3. **Directory and panel integration:** represent APRS addresses as EHN identity endpoints
   under existing Basestation directory/synchronization rules. Show gateway-accepted activity
   separately from EHN-addressed messages. Only the latter enter inbound candidate resolution;
   hearing ordinary traffic never creates directory users. Synchronize active APRS endpoints
   for enabled position rules to the gateway; let the gateway select matching position reports
   while the Basestation evaluates geofence rules. Add minimal persistent metadata or bounded
   history only where needed for the planned UI/features.
4. **Message transaction foundation:** integrate addressed messages with Basestation message
   state and replay protection. No RF ACK or send yet.
5. **TX/ACK design and bench validation:** separate approval required; protocol fixtures,
   durable-before-ACK state machine, operator TX control, kill switch, rate limits, and
   controlled dummy-load/PTT tests before any on-air activity.
6. **Notification and position rules:** separately enable phrase-triggered and
   position-condition-triggered, fixed-text EHN notifications to selected directory users.
   The Basestation evaluates rules for authorized EHN identities and queues notifications
   through ordinary EHN routing; no automatic cross-network forwarding beyond the selected
   EHN recipients.
7. **Additional packet classes:** add Mic-E, weather, telemetry, or bulletin support only with
   verified formats and local packet fixtures.

## 9. Decisions requested before implementation

1. APRS Gateway ownership: separate runtime/configuration; Basestation owns EHN directory,
   identity matching, and inbound-message policy. Proposal: yes.
2. Should the runtime migration include APRS-IS as well as RF/KISS, or should APRS-IS remain a
   separate source initially?
3. Which audio devices, modem modes/speeds, KISS options, and lifecycle actions should the
   gateway setup UI support initially? Proposal: only settings Dire Wolf can safely apply/report.
4. Which received packet classes should the gateway accept for the general activity view, and
   which exact conditions qualify a message for the EHN-addressed stream?
5. Should bare `CALL` and explicit `CALL-0` resolve to the same APRS endpoint? Proposal: yes.
6. What APRS identity matching, candidate promotion, and endpoint verification policy should
   apply in the Basestation directory? A match is not RF authentication.
7. What maximum lengths should apply to incoming trigger phrases and outgoing EHN text? They
   must respect APRS message limits and EHN content/delivery limits. Phrase and position rules
   target at most three explicitly selected EHN users in the initial release. Proposal:
   exact whole-message matching and operator-enabled fixed text only.
8. What raw packet and addressed-message content retention policy applies to the bounded panel
   history and Basestation message records?
9. Is loopback-only administration for the separate APRS Gateway UI acceptable initially?
   Proposal: loopback-only on this development host; authenticated remote administration must
   be designed before exposing its controls on a network.
10. Which local event details and per-recipient notification outcomes should the APRS panel
   show when a position rule fires?

### Integration and identity tests required

- The APRS Gateway runtime operates independently of the optional setup UI and Basestation.
  Restarting the Basestation does not restart Dire Wolf or erase gateway configuration.
- The Basestation adapter consumes the documented gateway API and does not read/write
  gateway-owned radio configuration or duplicate gateway controls.
- The APRS service API has a versioned schema and standard status/event pagination; generic
  gateway consumers can use it without depending on APRS implementation modules.
- Basestation position-subscription snapshots are versioned, acknowledged, and reconciled by
  the gateway; stale/disconnected subscription state is reported explicitly.
- The gateway forwards a position report for a subscribed APRS endpoint, does not forward it
  into the geofence path for an unsubscribed endpoint, and never evaluates Basestation-owned
  geofence geometry itself.
- Basestation integration removes its in-process APRS KISS receiver/parser. EHN directory
  matching, inbound candidate resolution, and EHN message state remain in Basestation stores.
- The APRS Gateway UI persists and validates its own callsign/SSID, position, audio/modem and
  KISS settings; unsupported radio frequency/PTT control is represented as manual, not as a
  successful device write.
- The standalone setup/status screen reports modem/API failures explicitly, applies only valid
  settings, and does not change basestation configuration. Status never presents manually
  entered frequency or VOX/PTT checks as measured device state.
- The gateway service reconnects to Dire Wolf after a modem restart and reports disconnected,
  configuration errors, and RX-only state without success-shaped fallbacks.
- Gateway receive filters publish accepted observations to the activity view and publish only
  valid messages addressed to the configured EHN APRS address on the separate EHN stream.
- Ordinary beacons and other non-addressed packets never create Basestation directory users
  or inbound candidates.
- A valid gateway-addressed message enters Basestation candidate and identity resolution;
  exact APRS endpoint matches associate it with the intended EHN identity, while unknown
  senders follow existing inbound candidate policy.
- Address matching does not mark an APRS endpoint as cryptographically verified or authorize
  actions that the matched EHN identity is not permitted to perform.
- Gateway status and key radio settings are available in the Basestation APRS panel while the
  setup UI is closed; the panel does not depend on the setup UI process.
- Gateway-accepted activity and EHN-addressed messages appear separately, and gateway filter
  decisions are not bypassed by the Basestation panel.
- Trigger-rule tests verify exact whole-message matching after trimming/case normalization,
  bounded text validation, selected EHN recipients, per-identity authorization, per-rule
  enable state, cooldown/rate limits, and rejection of substrings or arbitrary parameters.
- Adding or editing a notification rule does not enable it; no notification is queued for
  unmatched, unauthorized, gateway-filtered, or replayed messages.
- A matching message or position rule queues the configured fixed text through normal EHN
  routing to no more than three selected recipients and records each recipient's delivery
  outcome independently.
- Position matching performance tests exercise 500 active subscriptions and 10 decoded
  reports/second for 15 minutes; p95 report-to-rule-evaluation latency stays under 1 second,
  with no lost reports or duplicate rule notifications and bounded queue recovery.
- A matched enabled position rule records a local Workbench event and queues its configured
  fixed notification through normal EHN routing to each selected recipient; it never creates
  an APRS RF reply or position beacon.
- A heard-but-unaddressed APRS callsign does not create an APRS user, EHN user, or directory
  endpoint.
- Duplicate/replayed addressed messages cannot execute an EHN action twice.
- A valid numbered direct APRS message is ACKed only after durable Basestation acceptance;
  malformed, filtered, non-addressed, and unnumbered messages do not receive an ACK.
- Re-ACKing a duplicate numbered message does not repeat its notification or EHN action, and
  APRS ACK state is distinct from EHN notification delivery state.

This directory proposal alone does not authorize implementation of the APRS directory,
command execution, ACK behavior, or RF transmission. Those remain governed by the separately
reviewed implementation and radio validation stages.
