const LIVE_REFRESH_MILLIS = 15000;

const DIRECTORY_ENDPOINT_PRESETS = [
  { network: "MESHCORE", placeholder: "public key or node address", defaultPriority: 100, capabilities: "group,direct" },
  { network: "MESHTASTIC", placeholder: "node id or channel address", defaultPriority: 90, capabilities: "group,direct" },
  { network: "SMS", placeholder: "+441234567890", defaultPriority: 80, capabilities: "direct" },
  { network: "APRS", placeholder: "M0ABC-7", defaultPriority: 70, capabilities: "broadcast,direct" },
  { network: "EMAIL", placeholder: "operator@example.org", defaultPriority: 60, capabilities: "direct" },
];

const fallbackScreenContent = {
  directory: {
    eyebrow: "Directory",
    title: "Authority directory and user records",
    intro: "The main EHN database should feel like a user and member console, not a transport debug view.",
    actions: '<button class="button button-secondary" type="button" disabled>Refresh users</button><button class="button" type="button" disabled>Add user</button>',
    bodyClass: "workspace-body",
    body: '<section class="panel roster-panel"><div class="panel-head"><h3>User Directory</h3><span class="panel-meta">preview</span></div><div class="search-pill">Waiting for authority-directory data.</div></section><section class="panel panel-form"><div class="panel-head"><h3>User Details</h3><span class="panel-meta">preview</span></div></section>',
    inspectorPrimary: { title: "Authority View", meta: "Preview", content: '<dl class="inspector-list"><div><dt>Purpose</dt><dd>Review and edit the main EHN database.</dd></div></dl>' },
    inspectorSecondary: { title: "Next Steps", meta: "Directory", content: '<ul class="next-list"><li>Populate the authority DB with real users and gateway endpoints.</li></ul>' },
  },
  messages: {
    eyebrow: "Messages",
    title: "Cross-gateway message activity",
    intro: "Recent activity across MeshCore and SMS gateways, with recently heard users kept visible for operator review.",
    actions: '<button class="button button-secondary" type="button" disabled>Refresh</button>',
    bodyClass: "workspace-body",
    body: '<section class="panel"><div class="panel-head"><h3>Messages</h3><span class="panel-meta">preview</span></div><div class="search-pill">Waiting for gateway message data.</div></section>',
    inspectorPrimary: { title: "Conversation Info", meta: "Preview", content: '<dl class="inspector-list"><div><dt>Mode</dt><dd>Disconnected</dd></div></dl>' },
    inspectorSecondary: { title: "MeshCore Notes", meta: "Preview", content: '<ul class="next-list"><li>Waiting for API connection.</li></ul>' },
  },
  meshcoreGateway: {
    eyebrow: "MeshCore Gateway",
    title: "MeshCore gateway operations",
    intro: "Use a dedicated gateway panel for MeshCore status, private channels, observed nodes, and private-channel test sends.",
    actions: '<button class="button button-secondary" type="button" disabled>Refresh</button>',
    bodyClass: "workspace-stack",
    body: '<section class="panel"><div class="panel-head"><h3>Gateway Status</h3><span class="panel-meta">preview</span></div><div class="search-pill">Waiting for MeshCore gateway data.</div></section>',
    inspectorPrimary: { title: "Gateway Status", meta: "Preview", content: '<dl class="inspector-list"><div><dt>State</dt><dd>Unavailable</dd></div></dl>' },
    inspectorSecondary: { title: "Next Steps", meta: "MeshCore", content: '<ul class="next-list"><li>Connect the MeshCore runtime and refresh this panel.</li></ul>' },
  },
  meshtasticGateway: {
    eyebrow: "Meshtastic Gateway",
    title: "Meshtastic gateway operations",
    intro: "USB serial status and group-channel messaging for the configured Meshtastic node.",
    actions: '<button class="button button-secondary" type="button" disabled>Refresh</button>',
    bodyClass: "workspace-stack",
    body: '<section class="panel"><div class="panel-head"><h3>Gateway Status</h3><span class="panel-meta">preview</span></div><div class="search-pill">Waiting for Meshtastic gateway data.</div></section>',
    inspectorPrimary: { title: "Gateway Status", meta: "Preview", content: '<dl class="inspector-list"><div><dt>State</dt><dd>Unavailable</dd></div></dl>' },
    inspectorSecondary: { title: "Scope", meta: "Meshtastic", content: '<ul class="next-list"><li>Radio provisioning stays in the official Meshtastic client.</li></ul>' },
  },
  aprsGateway: {
    eyebrow: "APRS Gateway",
    title: "APRS receive and station setup",
    intro: "Monitor APRS RF activity, saved messages, and the gateway's transmit status.",
    actions: '<button class="button button-secondary" type="button" id="refreshAprsGatewayButton">Refresh</button>',
    bodyClass: "workspace-stack",
    body: '<section class="panel"><div class="panel-head"><h3>APRS RF Receiver</h3><span class="panel-meta">unavailable</span></div><p class="workspace-intro">Waiting for APRS gateway data.</p></section>',
    inspectorPrimary: { title: "Station Configuration", meta: "APRS", content: '<dl class="inspector-list"><div><dt>Callsign / SSID</dt><dd>Not configured</dd></div><div><dt>Position</dt><dd>Not configured</dd></div></dl>' },
    inspectorSecondary: { title: "Transmit", meta: "Disabled", content: '<ul class="next-list"><li>RF transmit and APRS messaging are not available in this receive-only phase.</li></ul>' },
  },
  smsGateway: {
    eyebrow: "SMS Gateway",
    title: "Android SMS gateway operations",
    intro: "Phone-side SMS and RCS activity should be managed from a dedicated gateway panel, not inferred from shared message history.",
    actions: '<button class="button button-secondary" type="button" disabled>Refresh</button>',
    bodyClass: "workspace-stack",
    body: '<section class="panel"><div class="panel-head"><h3>Gateway Status</h3><span class="panel-meta">preview</span></div><div class="search-pill">Waiting for SMS gateway data.</div></section>',
    inspectorPrimary: { title: "Gateway Status", meta: "Preview", content: '<dl class="inspector-list"><div><dt>State</dt><dd>Unavailable</dd></div></dl>' },
    inspectorSecondary: { title: "Next Steps", meta: "SMS", content: '<ul class="next-list"><li>Connect the Android app and refresh this panel.</li></ul>' },
  },
  basestation: {
    eyebrow: "Basestation",
    title: "Basestation status and management",
    intro: "Station-level health, database state, gateway registrations, and logs belong here.",
    actions: '<button class="button button-secondary" type="button" disabled>Refresh basestation</button>',
    bodyClass: "workspace-single",
    body: '<section class="panel"><div class="panel-head"><h3>Basestation</h3><span class="panel-meta">preview</span></div><div class="search-pill">Waiting for basestation status data.</div></section>',
    inspectorPrimary: { title: "Station", meta: "Preview", content: '<dl class="inspector-list"><div><dt>Status</dt><dd>Disconnected</dd></div></dl>' },
    inspectorSecondary: { title: "Scope", meta: "Basestation", content: '<ul class="next-list"><li>Station config, databases, links, and logs live here.</li></ul>' },
  },
  channels: {
    eyebrow: "Channels",
    title: "Channel configuration",
    intro: "Channels are projected from the Windows-side gateway contract.",
    actions: '<button class="button button-secondary" type="button" disabled>Refresh</button>',
    bodyClass: "workspace-body",
    body: '<section class="panel"><div class="panel-head"><h3>Channel Slots</h3><span class="panel-meta">preview</span></div><div class="search-pill">Waiting for channel data.</div></section>',
    inspectorPrimary: { title: "Channel Info", meta: "Preview", content: '<dl class="inspector-list"><div><dt>Total</dt><dd>0</dd></div></dl>' },
    inspectorSecondary: { title: "Next Steps", meta: "Preview", content: '<ul class="next-list"><li>Channel management is read-only for now.</li></ul>' },
  },
  contacts: {
    eyebrow: "Contacts",
    title: "Observed nodes and contact database",
    intro: "Observed nodes from the basestation gateway link.",
    actions: '<button class="button button-secondary" type="button" disabled>Refresh</button>',
    bodyClass: "workspace-body",
    body: '<section class="panel"><div class="panel-head"><h3>Contacts</h3><span class="panel-meta">preview</span></div><div class="search-pill">Waiting for contact data.</div></section>',
    inspectorPrimary: { title: "Contacts", meta: "Preview", content: '<dl class="inspector-list"><div><dt>Total</dt><dd>0</dd></div></dl>' },
    inspectorSecondary: { title: "Next Steps", meta: "Preview", content: '<ul class="next-list"><li>Observed nodes will appear here when available.</li></ul>' },
  },
  node: {
    eyebrow: "Node",
    title: "Device status and configuration",
    intro: "Review current node metrics and preferences from the MeshCore runtime.",
    actions: '<button class="button button-secondary" type="button" disabled>Refresh</button>',
    bodyClass: "workspace-body",
    body: '<section class="panel"><div class="panel-head"><h3>Status</h3><span class="panel-meta">preview</span></div><div class="search-pill">Waiting for node data.</div></section>',
    inspectorPrimary: { title: "Node Info", meta: "Preview", content: '<dl class="inspector-list"><div><dt>Status</dt><dd>Disconnected</dd></div></dl>' },
    inspectorSecondary: { title: "Next Steps", meta: "Preview", content: '<ul class="next-list"><li>Connect to the runtime to view node state.</li></ul>' },
  },
  diagnostics: {
    eyebrow: "Diagnostics",
    title: "Device and gateway diagnostics",
    intro: "System metrics and debug logs for troubleshooting.",
    actions: '<button class="button button-secondary" type="button" disabled>Refresh</button>',
    bodyClass: "workspace-body",
    body: '<section class="panel"><div class="panel-head"><h3>Diagnostics</h3><span class="panel-meta">preview</span></div><div class="search-pill">Waiting for diagnostics data.</div></section>',
    inspectorPrimary: { title: "Device Info", meta: "Preview", content: '<dl class="inspector-list"><div><dt>Status</dt><dd>Disconnected</dd></div></dl>' },
    inspectorSecondary: { title: "Next Steps", meta: "Preview", content: '<ul class="next-list"><li>Connect to view device diagnostics.</li></ul>' },
  },
};

function buildLocalPreviewDirectoryState() {
  return {
    is_preview: true,
    source: "preview",
    database_path: "memory://preview",
    station_name: "Windows authority preview",
    station_role: "authority",
    user_count: 2,
    promotion_counts: {
      PROMOTED: 1,
      PENDING_AUTHORITY_REVIEW: 1,
    },
    users: [
      {
        user: {
          user_id: "user-8f2c1d73a4be",
          display_name: "Jane Example",
          status: "active",
          home_region: "East Sector",
          is_local_to_station: "False",
          retention_class: "TRUSTED_STATION",
          promotion_status: "PROMOTED",
          created_at: "2026-08-28T10:15:00+00:00",
          updated_at: "2026-09-01T14:22:00+00:00",
        },
        identity: {
          identity_id: "identity-jane-example",
          user_id: "user-8f2c1d73a4be",
          identity_type: "USER",
          display_name: "jane-1234",
          messaging_mode: "BOTH",
          policy_id: "standard-member",
          status: "active",
          created_at: "2026-08-28T10:15:00+00:00",
          updated_at: "2026-09-01T14:22:00+00:00",
        },
        endpoints: [
          {
            endpoint_id: "endpoint-jane-meshcore",
            identity_id: "identity-jane-example",
            network: "MESHCORE",
            native_address: "9af3d182...b6cc77d2",
            verified: "True",
            enabled: "True",
            priority: 100,
            trust_level: "verified",
            replication_class: "TRUSTED_STATION",
            last_verified_at: "2026-08-31T18:10:00+00:00",
            capability_tags: "group,direct",
            updated_at: "2026-09-01T14:15:00+00:00",
          },
          {
            endpoint_id: "endpoint-jane-meshtastic",
            identity_id: "identity-jane-example",
            network: "MESHTASTIC",
            native_address: "!c0ffee12",
            verified: "True",
            enabled: "True",
            priority: 90,
            trust_level: "verified",
            replication_class: "TRUSTED_STATION",
            last_verified_at: "2026-08-31T18:00:00+00:00",
            capability_tags: "group,direct",
            updated_at: "2026-09-01T13:58:00+00:00",
          },
          {
            endpoint_id: "endpoint-jane-aprs",
            identity_id: "identity-jane-example",
            network: "APRS",
            native_address: "M0ABC-7",
            verified: "False",
            enabled: "False",
            priority: 70,
            trust_level: "pending",
            replication_class: "FIELD_OPERATIONAL",
            last_verified_at: "",
            capability_tags: "broadcast,direct",
            updated_at: "2026-08-30T09:02:00+00:00",
          },
        ],
      },
      {
        user: {
          user_id: "user-b1a72d04321e",
          display_name: "Unknown Medic 2",
          status: "active",
          home_region: "Forward Team",
          is_local_to_station: "True",
          retention_class: "FIELD_OPERATIONAL",
          promotion_status: "PENDING_AUTHORITY_REVIEW",
          created_at: "2026-09-01T11:07:00+00:00",
          updated_at: "2026-09-01T11:07:00+00:00",
        },
        identity: {
          identity_id: "identity-unknown-medic-2",
          user_id: "user-b1a72d04321e",
          identity_type: "USER",
          display_name: "medic-2041",
          messaging_mode: "DIRECT",
          policy_id: "",
          status: "active",
          created_at: "2026-09-01T11:07:00+00:00",
          updated_at: "2026-09-01T11:07:00+00:00",
        },
        endpoints: [
          {
            endpoint_id: "endpoint-unknown-medic-2-meshcore",
            identity_id: "identity-unknown-medic-2",
            network: "MESHCORE",
            native_address: "ab12cd34ef56",
            verified: "False",
            enabled: "True",
            priority: 100,
            trust_level: "local",
            replication_class: "FIELD_OPERATIONAL",
            last_verified_at: "",
            capability_tags: "direct",
            updated_at: "2026-09-01T11:07:00+00:00",
          },
        ],
      },
    ],
  };
}

const liveState = {
  activeScreen: "directory",
  apiAvailable: false,
  lastError: null,
  lastLoadedAt: null,
  basestationRefreshPending: false,
  basestationProcesses: null,
  workbenchIdentity: null,
  basestationProcessState: {
    pendingProcessId: null,
    message: "",
    level: "info",
  },
  runtime: null,
  hardware: null,
  hardwareRefreshPending: false,
  node: null,
  contacts: null,
  messages: null,
  meshcoreGateway: null,
  meshcoreAdvertState: { pending: false, level: "info", message: "" },
  meshtasticGateway: null,
  aprsRfGateway: null,
  aprsRfRefreshPending: false,
  aprsRfRefreshError: null,
  aprsSettingsPreviewDrafts: {},
  directoryRefreshError: null,
  meshtasticRecipients: [],
  meshtasticDirectoryPeers: [],
  meshtasticRecipientUserId: "",
  meshtasticRecipientsLoaded: false,
  meshtasticSendMode: "group",
  meshtasticActivityFilter: "messages",
  meshtasticRefreshPending: false,
  meshtasticRefreshError: null,
  meshtasticTelemetryState: { pending: false, level: "info", message: "" },
  smsGateway: null,
  deliveryQueue: null,
  logs: null,
  device: null,
  directory: buildLocalPreviewDirectoryState(),
  directoryUi: {
    selectedUserId: null,
    aprsEndpointId: null,
    formMode: "view",
    message: "",
  },
  sendState: {
    meshcore: {
      pending: false,
      level: "info",
      message: "",
    },
    meshtastic: {
      pending: false,
      level: "info",
      message: "",
    },
    sms: {
      pending: false,
      level: "info",
      message: "",
    },
    aprs: {
      pending: false,
      level: "info",
      message: "",
    },
  },
  smsComposer: {
    toNumber: "",
    body: "",
  },
  meshcoreComposer: {
    channelIndex: "",
    body: "",
  },
  meshtasticComposer: {
    body: "",
  },
  aprsComposer: {
    addressee: "",
    body: "",
  },
  aprsRoutingState: { pending: false, level: "info", message: "", revision: 0 },
  nodeWriteState: {
    pending: false,
    level: "info",
    message: "",
  },
};

function escapeHtml(value) {
  return String(value ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/\"/g, "&quot;")
    .replace(/'/g, "&#39;");
}

function valueOrDefault(value, fallback) {
  return value === undefined || value === null || value === "" ? fallback : value;
}

function normalizeEndpointFlag(value) {
  return value === true || value === "True" || value === "true" || value === 1 || value === "1";
}

function formatIsoShort(value) {
  if (!value) return "-";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return String(value);
  return date.toLocaleString([], {
    year: "numeric",
    month: "short",
    day: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
  });
}

function formatRelativeTime(value) {
  if (!value) return "unavailable";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return String(value);
  const deltaSeconds = Math.round((date.getTime() - Date.now()) / 1000);
  const absSeconds = Math.abs(deltaSeconds);
  if (absSeconds < 60) return deltaSeconds >= 0 ? "in moments" : "moments ago";
  const units = [
    [86400, "day"],
    [3600, "hour"],
    [60, "minute"],
  ];
  for (const [seconds, label] of units) {
    if (absSeconds >= seconds) {
      const amount = Math.round(deltaSeconds / seconds);
      const formatter = new Intl.RelativeTimeFormat(undefined, { numeric: "auto" });
      return formatter.format(amount, label);
    }
  }
  return formatIsoShort(value);
}

function deliveryEndpointStatusText(item) {
  return item?.has_target_endpoint ? "captured" : "missing";
}

function shortModuleName(path) {
  const parts = String(path || "").split(/[/\\]/).filter(Boolean);
  return parts.length ? parts[parts.length - 1] : "unknown";
}

function metricCard(label, value) {
  return `<div class="metric-card"><span class="detail-label">${escapeHtml(label)}</span><strong>${escapeHtml(value ?? "-")}</strong></div>`;
}

function boolText(value) {
  if (value === true || value === 1 || value === "1" || String(value).toLowerCase() === "true") return "Yes";
  if (value === false || value === 0 || value === "0" || String(value).toLowerCase() === "false") return "No";
  return "-";
}

function statusBadge(label, tone = "neutral") {
  return `<span class="tag tag-${escapeHtml(tone || "neutral")}">${escapeHtml(label ?? "-")}</span>`;
}

function summaryRow(label, value) {
  return `<div class="summary-row"><dt>${escapeHtml(label)}</dt><dd>${escapeHtml(value ?? "-")}</dd></div>`;
}

function hasAssignedEhnIdentity(label, userId, retentionClass) {
  const identity = String(label || "").trim();
  const id = String(userId || "").trim();
  const isGenerated = identity === id
    && (String(retentionClass || "").trim().toUpperCase() === "FIELD_OBSERVED" || /^user-[0-9a-f]{12}$/.test(id));
  return Boolean(identity) && !isGenerated;
}

function hasEhnIdentity(entry) {
  return hasAssignedEhnIdentity(entry?.identity?.display_name, entry?.user?.user_id, entry?.user?.retention_class);
}

function directoryIdentityLabel(entry) {
  if (!hasEhnIdentity(entry)) return "No EHN identity assigned";
  return entry?.identity?.display_name || entry?.user?.user_id || "-";
}

function directoryAuthorityState(entry) {
  const promotionStatus = String(entry?.user?.promotion_status || "LOCAL_ONLY").trim();
  const isLocal = entry?.user?.is_local_to_station === true || String(entry?.user?.is_local_to_station).toLowerCase() === "true";
  if (promotionStatus === "PROMOTED" || promotionStatus === "MERGED") return "Central";
  if (promotionStatus === "PENDING_AUTHORITY_REVIEW" && !isLocal) return "Pending Main";
  return "Not submitted";
}

function localEndpointState(entry, endpoint) {
  if (normalizeEndpointFlag(endpoint?.verified)) return "Verified";
  if (normalizeEndpointFlag(endpoint?.enabled)) return "Enabled";
  if (["pending", "rejected"].includes(String(entry?.user?.status || "").toLowerCase())) return "Disabled";
  if (String(entry?.user?.retention_class || "").toUpperCase() === "FIELD_OBSERVED") return "Observed";
  return "Disabled";
}

function directoryLocalState(entry) {
  const status = String(entry?.user?.status || "").toLowerCase();
  if (status === "pending") return "Pending";
  if (status === "rejected") return "Rejected";
  const endpoints = Array.isArray(entry?.endpoints) ? entry.endpoints : [];
  if (!endpoints.length) return String(entry?.user?.status || "").toLowerCase() === "observed" ? "Observed" : "No endpoints";
  const states = endpoints.map((endpoint) => localEndpointState(entry, endpoint));
  if (states.includes("Verified")) return "Verified";
  if (states.includes("Enabled")) return "Enabled";
  if (states.includes("Observed")) return "Observed";
  return "Disabled";
}

function localStateTone(state) {
  if (state === "Verified") return "ok";
  if (state === "Enabled") return "warn";
  return "neutral";
}

function summarizeNetworks(endpoints) {
  if (!Array.isArray(endpoints) || !endpoints.length) return "No endpoints";
  const networks = [...new Set(endpoints.map((endpoint) => String(endpoint?.network || "").trim().toUpperCase()).filter(Boolean))];
  return networks.length ? networks.join(", ") : "No endpoints";
}

function formatGps(lat, lon) {
  const latitude = Number(lat);
  const longitude = Number(lon);
  if (!Number.isFinite(latitude) || !Number.isFinite(longitude) || (latitude === 0 && longitude === 0)) return "-";
  return `${latitude.toFixed(5)}, ${longitude.toFixed(5)}`;
}

function describeGpsMode(prefs) {
  if (!prefs) return "-";
  if (prefs.gps_mode === "not_supported" || prefs.gps_supported === false) return "not supported";
  if (prefs.gps_enabled === true) return prefs.gps_interval_s ? `on · ${prefs.gps_interval_s}s` : "on";
  if (prefs.gps_enabled === false) return "off";
  return prefs.gps_mode || "unknown";
}

function describeAdvertPolicy(value) {
  const policy = Number(value);
  if (policy === 0) return "no location";
  if (policy === 1) return "share location";
  if (Number.isFinite(policy)) return `policy ${policy}`;
  return "-";
}

function basestationProcessTone(process) {
  if (process?.status === "running") return "ok";
  if (process?.status === "running_unmanaged") return "warn";
  if (process?.status === "stopped") return "neutral";
  return "neutral";
}

function basestationProcessActionMarkup() {
  const state = liveState.basestationProcessState || {};
  if (!state.message) return "";
  const tone = state.level === "error" ? "danger" : (state.level === "success" ? "ok" : "neutral");
  return `<div class="search-pill search-pill-${escapeHtml(tone)}">${escapeHtml(state.message)}</div>`;
}

function buildBasestationProcessRows(processes) {
  if (!Array.isArray(processes) || !processes.length) {
    return '<div class="search-pill">No local basestation process data is available yet.</div>';
  }
  return `<div class="table-card"><table class="data-table"><thead><tr><th>Process</th><th>Status</th><th>Scope</th><th>Port</th><th>Control</th><th>Action</th></tr></thead><tbody>${processes.map((process) => {
    const isPending = liveState.basestationProcessState?.pendingProcessId === process.id;
    const canStart = process.control_available && process.status === "stopped";
    const canStop = process.control_available && process.status === "running";
    const actionButton = canStart
      ? `<button class="button" type="button" data-basestation-process-action="start" data-basestation-process-id="${escapeHtml(process.id)}" ${isPending ? "disabled" : ""}>${isPending ? "Starting..." : "Start"}</button>`
      : (canStop
        ? `<button class="button button-secondary" type="button" data-basestation-process-action="stop" data-basestation-process-id="${escapeHtml(process.id)}" ${isPending ? "disabled" : ""}>${isPending ? "Stopping..." : "Stop"}</button>`
        : escapeHtml(process.control_reason || "Observe only"));
    return `<tr><td><strong>${escapeHtml(process.label || process.id)}</strong><div class="table-subtext">${escapeHtml(process.kind || "process")}</div></td><td>${escapeHtml(process.status_label || process.status || "unknown")}</td><td>${escapeHtml(process.host_scope || "local")}<div class="table-subtext">${escapeHtml(process.host || "-")}</div></td><td>${escapeHtml(process.port || "-")}${process.pid ? `<div class="table-subtext">PID ${escapeHtml(String(process.pid))}</div>` : ""}</td><td>${escapeHtml(process.control_available ? "local managed" : "observe only")}</td><td>${actionButton}</td></tr>`;
  }).join("")}</tbody></table></div>`;
}

function buildLocalServiceRows(services) {
  const items = Array.isArray(services?.items) ? services.items.filter((item) => item.load_state !== "not-found") : [];
  const reason = services?.reason ? `<div class="search-pill">${escapeHtml(services.reason)}</div>` : "";
  if (!items.length) return reason || '<div class="search-pill">No known local systemd services found.</div>';
  return `${reason}<div class="table-card"><table class="data-table"><thead><tr><th>Local Service</th><th>Scope</th><th>State</th><th>Boot</th></tr></thead><tbody>${items.map((item) => `<tr><td>${escapeHtml(item.unit)}</td><td>${escapeHtml(item.scope)}</td><td>${escapeHtml(item.active_state)}${item.sub_state ? ` · ${escapeHtml(item.sub_state)}` : ""}</td><td>${escapeHtml(item.boot_state || "unknown")}</td></tr>`).join("")}</tbody></table></div>`;
}

function buildBasestationScreen() {
  if (!liveState.apiAvailable && !liveState.directory) return fallbackScreenContent.basestation;
  const runtime = liveState.runtime || {};
  const directory = liveState.directory || buildLocalPreviewDirectoryState();
  const basestationProcesses = Array.isArray(liveState.basestationProcesses?.processes) ? liveState.basestationProcesses.processes : [];
  const deliveryQueue = liveState.deliveryQueue || { messages: [], route_counts: {}, state_counts: {}, message_count: 0, claimed_message_count: 0, ready_message_count: 0 };
  const logs = Array.isArray(liveState.logs?.lines) ? liveState.logs.lines : (Array.isArray(liveState.logs?.entries) ? liveState.logs.entries : []);
  const logText = logs.slice(0, 20).map((entry) => {
    if (typeof entry === "string") return entry;
    return `${formatIsoShort(entry.timestamp || entry.event_utc)} ${entry.level || "info"} ${entry.message || entry.text || ""}`.trim();
  }).join("\n");
  const routeSummary = Object.entries(deliveryQueue.route_counts || {}).map(([name, count]) => `${name}: ${count}`).join(" · ") || "No delivery routes recorded";
  const stateSummary = Object.entries(deliveryQueue.state_counts || {}).map(([name, count]) => `${name}: ${count}`).join(" · ") || "No delivery states recorded";
  const queueRows = Array.isArray(deliveryQueue.messages) ? deliveryQueue.messages : [];
  const refreshLabel = liveState.basestationRefreshPending ? "Refreshing basestation..." : "Refresh basestation";
  const refreshNote = liveState.basestationRefreshPending
    ? '<div class="search-pill">Refreshing basestation state from the current host and gateway links...</div>'
    : `<div class="search-pill">Last basestation refresh ${escapeHtml(formatRelativeTime(liveState.lastLoadedAt))}.</div>`;
  const runningProcesses = basestationProcesses.filter((process) => ["running", "running_unmanaged"].includes(process?.status)).length;
  const managedProcesses = basestationProcesses.filter((process) => process?.control_available).length;
  const directoryUsers = Array.isArray(directory.users) ? directory.users : [];
  const pendingMainCount = directoryUsers.filter((entry) => directoryAuthorityState(entry) === "Pending Main").length;
  const centralRecordCount = directoryUsers.filter((entry) => directoryAuthorityState(entry) === "Central").length;
  const queueMarkup = queueRows.length
    ? `<div class="table-card"><table class="data-table"><thead><tr><th>Target</th><th>Route</th><th>State</th><th>Endpoint</th><th>Updated</th></tr></thead><tbody>${queueRows.map((item) => `<tr><td>${escapeHtml(item.target_user_id || "-")}</td><td>${escapeHtml(item.selected_route || item.target_endpoint_network || "unassigned")}</td><td>${escapeHtml(item.delivery_state || "unknown")}</td><td>${escapeHtml(deliveryEndpointStatusText(item))}</td><td>${escapeHtml(formatIsoShort(item.updated_at || item.created_at))}</td></tr>`).join("")}</tbody></table></div>`
    : '<div class="search-pill">No delivery records are available in this station view.</div>';

  const body = [
    '<section class="stats-band panel">',
    `<div class="stat-block"><span class="detail-label">Station</span><strong>${escapeHtml(directory.station_name || runtime.host?.hostname || "windows-basestation")}</strong></div>`,
    `<div class="stat-block"><span class="detail-label">Role</span><strong>${escapeHtml(directory.station_role || "field")}</strong></div>`,
    `<div class="stat-block"><span class="detail-label">Directory Users</span><strong>${escapeHtml(String(directory.user_count || 0))}</strong></div>`,
    `<div class="stat-block"><span class="detail-label">Delivery Records</span><strong>${escapeHtml(String(deliveryQueue.message_count || 0))}</strong></div>`,
    '</section>',
    refreshNote,
    '<section class="summary-grid summary-grid-single">',
    '<section class="panel">',
    '<div class="panel-head"><h3>Station And Link</h3><span class="panel-meta">live state</span></div>',
    `<div class="detail-grid detail-grid-wide">${metricCard("Basestation", liveState.apiAvailable ? "Connected" : "Preview")}${metricCard("Session", runtime.service?.ActiveState || "unknown")}${metricCard("Link", runtime.service?.SubState || runtime.interface_mode || "unknown")}${metricCard("Mode", runtime.interface_mode || "-")}${metricCard("Platform", runtime.host?.platform || "-")}${metricCard("Storage Root", runtime.storage_root || "-")}${metricCard("Last Refresh", formatIsoShort(liveState.lastLoadedAt))}</div>`,
    '</section>',
    '<section class="panel">',
    '<div class="panel-head"><h3>Directory And Main Standing</h3><span class="panel-meta">local readiness / Main state</span></div>',
    `<div class="detail-grid detail-grid-wide">${metricCard("Directory Source", directory.source || "-")}${metricCard("Preview Mode", directory.is_preview ? "Yes" : "No")}${metricCard("Pending Main", pendingMainCount)}${metricCard("Central Records", centralRecordCount)}${metricCard("Local Records", directoryUsers.filter((entry) => entry?.user?.is_local_to_station === true || entry?.user?.is_local_to_station === "True").length)}${metricCard("Directory Path", directory.database_path || "-")}</div>`,
    '</section>',
    '<section class="panel">',
    '<div class="panel-head"><h3>Gateway Connections</h3><span class="panel-meta">live gateway status</span></div>',
    `<div class="detail-grid detail-grid-wide">${metricCard("MeshCore", meshcoreGatewayStatusText())}${metricCard("Meshtastic", meshtasticGatewayStatusText())}${metricCard("APRS RF", aprsRfRailStatusText())}${metricCard("SMS", smsGatewayStatusText())}${metricCard("SMS Phone Link", smsGatewayPhoneLinkText())}</div>`,
    '</section>',
    '<section class="panel">',
    '<div class="panel-head"><h3>Local Station Services</h3><span class="panel-meta">read only</span></div>',
    `<p class="message-meta">Known services on this host; external gateways may run elsewhere. ${liveState.basestationProcesses?.meshtastic_mode === "standalone" ? "Meshtastic uses a separate gateway process." : liveState.basestationProcesses?.meshtastic_mode === "embedded" ? "Meshtastic runs within the Basestation process." : "Meshtastic process mode is unavailable."}</p>`,
    buildLocalServiceRows(liveState.basestationProcesses?.services),
    '</section>',
    '<section class="panel">',
    '<div class="panel-head"><h3>Local Basestation Processes</h3><span class="panel-meta">gateways remain observe only</span></div>',
    `<div class="detail-grid detail-grid-wide">${metricCard("Running", runningProcesses)}${metricCard("Controllable", managedProcesses)}${metricCard("Observed Only", Math.max(0, basestationProcesses.length - managedProcesses))}${metricCard("Policy", "Basestation only")}</div>`,
    basestationProcessActionMarkup(),
    buildBasestationProcessRows(basestationProcesses),
    '</section>',
    '<section class="panel">',
    '<div class="panel-head"><h3>Delivery Records</h3><span class="panel-meta">redacted</span></div>',
    queueMarkup,
    '</section>',
    '<section class="panel">',
    `<div class="panel-head"><h3>Recent Logs</h3><span class="panel-meta">${logs.length} entries</span></div><div class="log-viewer"><pre>${escapeHtml(logText || "No log entries available.")}</pre></div>`,
    '</section>',
    '</section>',
  ].join("");

  return {
    eyebrow: "Basestation",
    title: "Basestation status and management",
    intro: "Station link, directory, gateway connections, local services, delivery records, and logs.",
    actions: `<button class="button button-secondary" type="button" id="refreshBasestationButton" ${liveState.basestationRefreshPending ? "disabled" : ""}>${escapeHtml(refreshLabel)}</button>`,
    bodyClass: "workspace-stack",
    body,
    inspectorPrimary: { title: "Station Summary", meta: directory.station_role || "station", content: `<dl class="inspector-list"><div><dt>Station</dt><dd>${escapeHtml(directory.station_name || runtime.host?.hostname || "windows-basestation")}</dd></div><div><dt>Link</dt><dd>${escapeHtml(runtime.service?.SubState || runtime.interface_mode || "-")}</dd></div><div><dt>Directory</dt><dd>${escapeHtml(directory.source || "-")}</dd></div><div><dt>Delivery Records</dt><dd>${escapeHtml(String(deliveryQueue.message_count || 0))}</dd></div><div><dt>Controllable Processes</dt><dd>${escapeHtml(String(managedProcesses))}</dd></div><div><dt>Last Refresh</dt><dd>${escapeHtml(formatIsoShort(liveState.lastLoadedAt))}</dd></div></dl>` },
    inspectorSecondary: { title: "Delivery State", meta: "Redacted", content: `<ul class="next-list"><li>${escapeHtml(routeSummary)}</li><li>${escapeHtml(stateSummary)}</li><li>Endpoint status here only means an address was captured for routing, not that the user is connected or currently reachable.</li><li>Gateway panels stay observe-only here even when the gateway is colocated with this basestation.</li></ul>` },
  };
}
function promotionTone(value) {
  if (value === "PROMOTED" || value === "MERGED") return "ok";
  if (value === "PENDING_AUTHORITY_REVIEW") return "warn";
  if (value === "REJECTED_DUPLICATE") return "danger";
  return "neutral";
}

function pickPrimaryEndpoint(endpoints) {
  if (!Array.isArray(endpoints) || !endpoints.length) return null;
  return [...endpoints].sort((left, right) => Number(right.priority || 0) - Number(left.priority || 0))[0];
}

function splitDisplayName(displayName) {
  const parts = String(displayName || "").trim().split(/\s+/).filter(Boolean);
  return {
    givenName: parts[0] || "",
    familyName: parts.slice(1).join(" "),
  };
}

function formatChannelType(channel) {
  if (!channel || channel.is_empty) return "empty";
  if (Number(channel.index) === 0) return "public";
  const name = String(channel.name || "").toLowerCase();
  if (name.includes("public")) return "public";
  return "private";
}

function messageSendAllowed() {
  const parsed = liveState.runtime?.status?.parsed || {};
  return Boolean(parsed.gateway_tx_allowed || parsed.browser_send_allowed || parsed.helper_tx_allowed || parsed.send_allowed);
}

function composerStatusMarkup() {
  if (!liveState.sendState.message) return '<p class="composer-status"></p>';
  const statusClass = liveState.sendState.level === "error" ? "composer-status composer-status-error" : "composer-status composer-status-success";
  return `<p class="${statusClass}">${escapeHtml(liveState.sendState.message)}</p>`;
}

function gatewayComposerStatusMarkup(state) {
  if (!state || !state.message) return '<p class="composer-status"></p>';
  const statusClass = state.level === "error" ? "composer-status composer-status-error" : "composer-status composer-status-success";
  return `<p class="${statusClass}">${escapeHtml(state.message)}</p>`;
}

function nodeWriteStatusMarkup() {
  if (!liveState.nodeWriteState.message) return '<p class="composer-status"></p>';
  const statusClass = liveState.nodeWriteState.level === "error" ? "composer-status composer-status-error" : "composer-status composer-status-success";
  return `<p class="${statusClass}">${escapeHtml(liveState.nodeWriteState.message)}</p>`;
}

function deriveDirectoryGroups(entry) {
  const source = entry || {};
  const user = source.user || {};
  const identity = source.identity || {};
  const profile = source.profile && typeof source.profile === "object" ? source.profile : {};
  const custom = profile;
  const endpoints = Array.isArray(source.endpoints) ? source.endpoints : [];
  const primaryEndpoint = pickPrimaryEndpoint(endpoints);
  const displayName = String(user.display_name || identity.display_name || custom.personal?.display_name || "").trim();
  const splitName = splitDisplayName(displayName || user.user_id || "");
  const personal = custom.personal || {
    display_name: displayName || user.display_name || identity.display_name || "Unnamed user",
    given_name: splitName.givenName,
    family_name: splitName.familyName,
    email: "",
    phone_primary: "",
    home_region: "",
    home_location_text: "",
    lat: null,
    lon: null,
    member_status: user.status || "",
    general_status: user.status || "",
    last_active_at: user.updated_at || user.created_at || "",
  };
  const identityGroup = {
    ...(custom.identity || {
    identity_type: "USER",
    messaging_mode: "BOTH",
    policy_profile: "",
    routing_notes: "",
    }),
    primary_identity_label: identity.display_name || custom.identity?.primary_identity_label || user.user_id || "",
    rcs_name: custom.identity?.rcs_name || legacyObservedRcsName(source) || "",
  };
  const teams = custom.teams || {
    teams: [],
    roles: [],
    active_group_member: false,
  };
  const presence = custom.presence || {
    current_best_route: primaryEndpoint?.network || "No route",
    last_seen_by_network: Object.fromEntries(endpoints.map((endpoint) => [endpoint.network, endpoint.updated_at || endpoint.last_verified_at || ""])),
    presence_state: primaryEndpoint ? "Configured" : "No current observations",
  };
  const review = custom.review || {
    record_origin: source.source_station || (user.is_local_to_station === "True" ? "field-station" : "windows-authority"),
    replication_class: primaryEndpoint?.replication_class || user.retention_class || "FIELD_OPERATIONAL",
    promotion_status: user.promotion_status || "LOCAL_ONLY",
    conflict_flag: false,
  };
  const notes = custom.notes || {
    operator_notes: "",
  };
  return { personal, identityGroup, teams, presence, review, notes };
}

function legacyObservedRcsName(entry) {
  if (String(entry?.user?.retention_class || "").toUpperCase() !== "FIELD_OBSERVED") return "";
  const sms = (entry?.endpoints || []).filter((endpoint) => String(endpoint.network || "").toUpperCase() === "SMS");
  if (sms.length !== 1) return "";
  const address = String(sms[0].native_address || "").trim();
  const digits = address.replace(/\D/g, "");
  return digits.length >= 7 && /^[+\d(). -]+$/.test(address) ? "" : address;
}

function getDirectoryUsers() {
  return Array.isArray(liveState.directory?.users) ? liveState.directory.users : [];
}

function getSelectedDirectoryUser() {
  const users = getDirectoryUsers();
  if (!users.length) return null;
  const selected = users.find((entry) => entry?.user?.user_id === liveState.directoryUi.selectedUserId);
  if (selected) return selected;
  liveState.directoryUi.selectedUserId = users[0]?.user?.user_id || null;
  return users[0] || null;
}

function recomputeDirectorySummary() {
  const users = getDirectoryUsers();
  const promotionCounts = {};
  users.forEach((entry) => {
    const status = String(entry?.user?.promotion_status || "UNKNOWN");
    promotionCounts[status] = (promotionCounts[status] || 0) + 1;
  });
  if (liveState.directory) {
    liveState.directory.user_count = users.length;
    liveState.directory.promotion_counts = promotionCounts;
  }
}

let directoryRevision = 0;

function upsertDirectoryEntry(entry) {
  if (!entry?.user?.user_id) return;
  directoryRevision += 1;
  if (!liveState.directory) {
    liveState.directory = buildLocalPreviewDirectoryState();
    liveState.directory.is_preview = false;
  }
  const users = Array.isArray(liveState.directory.users) ? [...liveState.directory.users] : [];
  const existingIndex = users.findIndex((candidate) => candidate?.user?.user_id === entry.user.user_id);
  if (existingIndex >= 0) users[existingIndex] = entry;
  else users.unshift(entry);
  liveState.directory.users = users;
  recomputeDirectorySummary();
}

function buildEndpointDraftRows(selectedUser, isAdd) {
  const endpointsByNetwork = new Map(
    (selectedUser?.endpoints || []).map((endpoint) => [String(endpoint.network || "").toUpperCase(), endpoint]),
  );
  const selectedAprsEndpoint = (selectedUser?.endpoints || []).find((endpoint) => (
    endpoint.endpoint_id === liveState.directoryUi.aprsEndpointId
    && String(endpoint.network || "").toUpperCase() === "APRS"
  ));
  if (selectedAprsEndpoint) endpointsByNetwork.set("APRS", selectedAprsEndpoint);
  return DIRECTORY_ENDPOINT_PRESETS.map((preset) => {
    const endpoint = endpointsByNetwork.get(preset.network) || null;
    const legacyRcsName = preset.network === "SMS" ? legacyObservedRcsName(selectedUser) : "";
    return {
      network: preset.network,
      placeholder: preset.placeholder,
      endpointId: endpoint?.endpoint_id || "",
      nativeAddress: legacyRcsName ? "" : endpoint?.native_address || "",
      enabled: endpoint ? normalizeEndpointFlag(endpoint.enabled) : false,
      verified: endpoint ? normalizeEndpointFlag(endpoint.verified) : false,
      priority: endpoint?.priority ?? preset.defaultPriority,
      trustLevel: endpoint?.trust_level || (isAdd ? "draft" : "local"),
      replicationClass: endpoint?.replication_class || "TRUSTED_STATION",
      capabilityTags: endpoint?.capability_tags || preset.capabilities,
    };
  });
}

function buildDirectoryEditor(selectedUser) {
  if (liveState.directoryUi.formMode === "view") return "";
  const isAdd = liveState.directoryUi.formMode === "add";
  const sourceUser = isAdd ? null : selectedUser;
  const groups = deriveDirectoryGroups(sourceUser || {});
  const endpointRows = buildEndpointDraftRows(sourceUser, isAdd);
  return `
    <section class="record-section">
      <div class="panel-head">
        <h4>${isAdd ? "Add New User" : "Edit Selected User"}</h4>
        <span class="panel-meta">directory store</span>
      </div>
      <p class="editor-note">New records stay local; this alpha does not automatically submit them to the authority. Endpoints are disabled for outbound messages until enabled or locally verified.</p>
      <form id="directoryEditorForm" class="form-grid compact-form">
        <div class="record-subgrid">
          <label>Display Name<input name="display_name" value="${escapeHtml(isAdd ? "" : groups.personal.display_name || "")}"></label>
          <label>Given Name<input name="given_name" value="${escapeHtml(isAdd ? "" : groups.personal.given_name || "")}"></label>
          <label>Family Name<input name="family_name" value="${escapeHtml(isAdd ? "" : groups.personal.family_name || "")}"></label>
          <label>Email<input name="email" value="${escapeHtml(isAdd ? "" : groups.personal.email || "")}"></label>
          <label>Phone<input name="phone_primary" value="${escapeHtml(isAdd ? "" : groups.personal.phone_primary || "")}"></label>
          <label>Home Region<input name="home_region" value="${escapeHtml(isAdd ? "" : groups.personal.home_region || "")}"></label>
          <label>Home Location<input name="home_location_text" value="${escapeHtml(isAdd ? "" : groups.personal.home_location_text || "")}"></label>
          <label>Member Status<input name="member_status" value="${escapeHtml(isAdd ? "Pending" : groups.personal.member_status || "")}"></label>
          <label>General Status<input name="general_status" value="${escapeHtml(isAdd ? "active" : groups.personal.general_status || sourceUser?.user?.status || "active")}"></label>
          <label>EHN Identity<input name="primary_identity_label" value="${escapeHtml(isAdd ? "jane-1234" : groups.identityGroup.primary_identity_label || "")}"></label>
          <label>Identity Type<input name="identity_type" value="${escapeHtml(isAdd ? "USER" : groups.identityGroup.identity_type || "USER")}"></label>
          <label>Policy Profile<input name="policy_profile" value="${escapeHtml(isAdd ? "" : groups.identityGroup.policy_profile || "")}"></label>
          <label>Messaging Mode<select name="messaging_mode"><option value="DIRECT" ${!isAdd && groups.identityGroup.messaging_mode === "DIRECT" ? "selected" : ""}>Individual</option><option value="GROUP" ${!isAdd && groups.identityGroup.messaging_mode === "GROUP" ? "selected" : ""}>Group</option><option value="BOTH" ${isAdd || groups.identityGroup.messaging_mode === "BOTH" ? "selected" : ""}>Both</option></select></label>
          <label>Notes<textarea name="operator_notes" rows="4">${escapeHtml(isAdd ? "" : groups.notes.operator_notes || "")}</textarea></label>
        </div>
        <section class="record-section">
          <h4>Gateway Endpoints</h4>
          <p class="panel-meta">For phone-linked users, set the visible RCS sender string only on the SMS row.</p>
          <div class="endpoint-card-grid">
            ${endpointRows.map((endpoint) => `
              <section class="panel endpoint-card">
                <div class="panel-head">
                  <h4>${escapeHtml(endpoint.network)}</h4>
                  <span class="panel-meta">directory row</span>
                </div>
                <div class="record-subgrid">
                  <input type="hidden" name="endpoint_id_${endpoint.network}" value="${escapeHtml(endpoint.endpointId)}">
                  <label>${escapeHtml(endpoint.network)} Address<input name="endpoint_address_${endpoint.network}" placeholder="${escapeHtml(endpoint.placeholder)}" value="${escapeHtml(endpoint.nativeAddress)}"></label>
                  ${endpoint.network === "SMS" ? `<label>RCS Visible Name<input name="rcs_name" value="${escapeHtml(isAdd ? "" : groups.identityGroup.rcs_name || "")}"></label>` : ""}
                  <label>Priority<input name="endpoint_priority_${endpoint.network}" type="number" value="${escapeHtml(String(endpoint.priority))}"></label>
                  <label>Capability Tags<input name="endpoint_capabilities_${endpoint.network}" value="${escapeHtml(endpoint.capabilityTags)}"></label>
                  <label>Trust Level<input name="endpoint_trust_${endpoint.network}" value="${escapeHtml(endpoint.trustLevel)}"></label>
                  <label>Replication Class<input name="endpoint_replication_${endpoint.network}" value="${escapeHtml(endpoint.replicationClass)}"></label>
                  <label><input type="checkbox" name="endpoint_enabled_${endpoint.network}" ${endpoint.enabled ? "checked" : ""}> Enabled for outbound</label>
                  <label><input type="checkbox" name="endpoint_verified_${endpoint.network}" ${endpoint.verified ? "checked" : ""}> Verified locally (also enables)</label>
                </div>
                ${endpoint.network === "APRS" ? `<button class="button button-secondary" type="button" id="directoryOpenAprsButton" ${liveState.directory.is_preview ? "disabled" : ""}>Edit Automation Events</button>
                <p id="directoryAutomationStatus" class="form-status" role="status"></p>` : ""}
              </section>
            `).join("")}
          </div>
        </section>
        <div class="form-actions header-actions">
          <button class="button button-secondary" type="button" id="directoryCancelButton">Cancel</button>
          ${!isAdd && String(sourceUser?.user?.status || "").toLowerCase() === "rejected" ? `<button class="button button-danger" type="button" id="deleteRejectedDirectoryButton" ${liveState.directory.is_preview ? "disabled" : ""}>Delete User</button>` : ""}
          <button class="button" type="submit" id="directorySaveButton">Save User</button>
        </div>
        <p id="directorySaveStatus" class="form-status" role="status" aria-live="polite"></p>
      </form>
    </section>`;
}

function buildDirectoryAprsRules(selectedUser) {
  const settings = selectedUser.profile?.aprs;
  const messages = Array.isArray(settings?.messages) ? settings.messages : [];
  const positions = Array.isArray(settings?.positions) ? settings.positions : [];
  const recipients = (rule) => [rule.recipient1, rule.recipient2, rule.recipient3].filter(Boolean).map((id) => {
    const user = getDirectoryUsers().find((entry) => entry.user?.user_id === id);
    return user ? `${directoryIdentityLabel(user)} - ${user.user?.display_name || "Unnamed user"} (${id})` : `Unavailable directory user: ${id}`;
  }).join(", ");
  const responseDetails = (rule) => [
    metricCard("Outgoing EHN message", rule.response || "-"),
    metricCard("Recipients", recipients(rule) || "-"),
    metricCard("Cooldown (seconds)", valueOrDefault(rule.cooldown, "-")),
  ].join("");
  return `<details id="directoryAprsRules" class="directory-rule-details">
    <summary>APRS automation: ${messages.length} message / ${positions.length} position rules</summary>
    <p class="message-meta">Saved rules are read-only here and remain inactive. Rules belong to the user, not individual APRS endpoints.</p>
    ${messages.map((rule, index) => `<section class="record-section"><h4>Message rule ${index + 1}</h4>
      <div class="detail-grid detail-grid-wide">${metricCard("Incoming APRS message", rule.input || "-")}${responseDetails(rule)}</div></section>`).join("")}
    ${positions.map((rule, index) => {
      const fields = [...(APRS_POSITION_PREVIEW_FIELDS[rule.type] || [])];
      if (rule.type === "movement" && rule.baseline === "explicit") fields.push("baseline_latitude", "baseline_longitude");
      const condition = APRS_POSITION_CONDITIONS.find(([value]) => value === rule.type)?.[1] || rule.type || "-";
      return `<section class="record-section"><h4>Position rule ${index + 1}</h4>
        <div class="detail-grid detail-grid-wide">${metricCard("Position event", condition)}${fields.map((field) => metricCard(APRS_POSITION_FIELD_LABELS[field], valueOrDefault(rule[field], "-"))).join("")}${responseDetails(rule)}</div></section>`;
    }).join("")}
    ${!messages.length && !positions.length ? '<p class="message-meta">No saved automation rules.</p>' : ""}
  </details>`;
}

function buildDirectoryRecordSections(selectedUser) {
  if (!selectedUser) return '<div class="search-pill">No user records available yet.</div>';
  const selectedLocalState = directoryLocalState(selectedUser);
  const selectedHasEhnIdentity = hasEhnIdentity(selectedUser);
  const groups = deriveDirectoryGroups(selectedUser);
  const selectedEndpoints = selectedUser.endpoints || [];
  const primaryEndpoint = pickPrimaryEndpoint(selectedEndpoints);
  const pendingRegistrations = String(selectedUser.user?.status || "").toLowerCase() !== "pending" ? []
    : Array.isArray(liveState.directory.registration_requests)
      ? liveState.directory.registration_requests.filter((request) =>
          request.status === "pending" && request.user_id === selectedUser.user?.user_id)
      : selectedEndpoints.filter((endpoint) => String(endpoint.network || "").toUpperCase() === "APRS")
          .map((endpoint) => ({ network: "APRS", address: endpoint.native_address }));
  const endpointCards = selectedEndpoints.length
    ? selectedEndpoints.map((endpoint) => `
        <section class="panel endpoint-card">
          <div class="panel-head">
            <h4>${escapeHtml(endpoint.network || "Endpoint")}</h4>
            <span class="panel-meta">priority ${escapeHtml(String(valueOrDefault(endpoint.priority, "-")))}</span>
          </div>
          <div class="detail-grid detail-grid-wide">
            ${metricCard("Address", endpoint.native_address || "-")}
            ${metricCard("Local State", localEndpointState(selectedUser, endpoint))}
            ${metricCard("Enabled for outbound", boolText(endpoint.enabled))}
            ${metricCard("Verified locally", boolText(endpoint.verified))}
            ${metricCard("Capability Tags", endpoint.capability_tags || "-")}
            ${metricCard("Trust", endpoint.trust_level || "-")}
            ${metricCard("Replication", endpoint.replication_class || "-")}
            ${metricCard("Last Verified", formatIsoShort(endpoint.last_verified_at))}
          </div>
          ${String(endpoint.network || "").toUpperCase() === "APRS" ? `
            <p class="message-meta">${selectedUser.profile?.aprs?.messages?.length || 0} message rules / ${selectedUser.profile?.aprs?.positions?.length || 0} position rules; execution disabled.</p>
            <button class="button button-secondary" type="button" data-edit-aprs-settings="${escapeHtml(endpoint.endpoint_id)}" ${liveState.directory.is_preview ? "disabled" : ""}>Edit Automation Events</button>` : ""}
        </section>`).join("")
    : '<div class="search-pill">No endpoint rows recorded yet.</div>';
  const lastSeenCards = Object.entries(groups.presence.last_seen_by_network || {}).map(([network, value]) => metricCard(`Last Seen ${network}`, formatIsoShort(value))).join("");
  return `
    ${liveState.directoryUi.message ? `<p id="directoryActionStatus" class="form-status" role="status">${escapeHtml(liveState.directoryUi.message)}</p>` : ""}
    <div class="record-banner">
      ${statusBadge(selectedLocalState, localStateTone(selectedLocalState))}
      ${!selectedHasEhnIdentity ? statusBadge("No EHN identity", "warn") : ""}
      ${directoryAuthorityState(selectedUser) !== "Not submitted" ? statusBadge(directoryAuthorityState(selectedUser), promotionTone(selectedUser.user?.promotion_status)) : ""}
    </div>
    ${!liveState.directory.is_preview ? pendingRegistrations.map((request) => `<section class="record-section">
      <h4>${escapeHtml(request.network)} Registration</h4>
      <p class="message-meta">Review the request for ${escapeHtml(request.address)}. Approval does not authenticate the sender.</p>
      <button class="button" type="button" data-directory-registration-action="approve" data-network="${escapeHtml(request.network)}" data-address="${escapeHtml(request.address)}">Approve</button>
      <button class="button button-secondary" type="button" data-directory-registration-action="reject" data-network="${escapeHtml(request.network)}" data-address="${escapeHtml(request.address)}">Reject</button>
    </section>`).join("") : ""}
    <section class="record-section"><h4>Personal</h4><div class="detail-grid detail-grid-wide">${metricCard("Display Name", groups.personal.display_name)}${metricCard("Given Name", groups.personal.given_name || "-")}${metricCard("Family Name", groups.personal.family_name || "-")}${metricCard("Email", groups.personal.email || "-")}${metricCard("Phone", groups.personal.phone_primary || "-")}${metricCard("Home Region", groups.personal.home_region || "-")}${metricCard("Home Location", groups.personal.home_location_text || "-")}${metricCard("Map Location", formatGps(groups.personal.lat, groups.personal.lon))}${metricCard("Member Status", groups.personal.member_status || "-")}${metricCard("General Status", groups.personal.general_status || "-")}${metricCard("Last Active", formatIsoShort(groups.personal.last_active_at))}${metricCard("Retention", selectedUser.user?.retention_class || "-")}</div></section>
    <section class="record-section"><h4>Identity</h4><div class="detail-grid detail-grid-wide">${metricCard("EHN Identity", directoryIdentityLabel(selectedUser))}${metricCard("Identity Type", groups.identityGroup.identity_type || "-")}${metricCard("Messaging Mode", groups.identityGroup.messaging_mode || "-")}${metricCard("Policy", groups.identityGroup.policy_profile || "Not assigned")}${metricCard("RCS Visible Name", groups.identityGroup.rcs_name || "-")}${metricCard("Routing Notes", groups.identityGroup.routing_notes || "-")}${metricCard("Primary Endpoint", primaryEndpoint?.network || "No endpoint")}</div></section>
    <section class="record-section"><h4>Gateway Endpoints</h4><div class="endpoint-card-grid">${endpointCards}</div>${selectedEndpoints.some((endpoint) => String(endpoint.network || "").toUpperCase() === "APRS") || selectedUser.profile?.aprs?.messages?.length || selectedUser.profile?.aprs?.positions?.length ? buildDirectoryAprsRules(selectedUser) : ""}</section>
    <section class="record-section"><h4>Teams And Roles</h4><div class="detail-grid detail-grid-wide">${metricCard("Teams", (groups.teams.teams || []).join(", ") || "-")}${metricCard("Roles", (groups.teams.roles || []).join(", ") || "-")}${metricCard("Active Group Member", boolText(groups.teams.active_group_member))}${metricCard("User ID", selectedUser.user?.user_id || "-")}</div></section>
    <section class="record-section"><h4>Presence And Activity</h4><div class="detail-grid detail-grid-wide">${metricCard("Current Best Route", groups.presence.current_best_route || "-")}${metricCard("Presence State", groups.presence.presence_state || "-")}${lastSeenCards || metricCard("Last Seen", "-")}</div></section>
    <section class="record-section"><h4>Main Directory</h4><div class="detail-grid detail-grid-wide">${metricCard("Standing", directoryAuthorityState(selectedUser))}${metricCard("Record Origin", groups.review.record_origin || "-")}${metricCard("Replication Class", groups.review.replication_class || "-")}${metricCard("Conflict Flag", boolText(groups.review.conflict_flag))}</div></section>
    <section class="record-section"><h4>Notes</h4><div class="detail-grid detail-grid-wide">${metricCard("Operator Notes", groups.notes.operator_notes || "-")}</div></section>`;
}

function buildDirectoryScreen() {
  if (!liveState.directory) return fallbackScreenContent.directory;
  const users = liveState.directory.users || [];
  if (liveState.directoryUi.formMode === "aprs") {
    return buildDirectoryAprsEditorScreen(users.find((entry) => entry.user?.user_id === liveState.directoryUi.selectedUserId));
  }
  const selectedUser = getSelectedDirectoryUser();
  const deleteDisabled = liveState.directory.is_preview || !selectedUser ? "disabled" : "";
  const detailsContent = liveState.directoryUi.formMode === "view"
    ? `<div id="directoryDetailsScroll" class="directory-details-scroll" role="region" aria-label="Selected user details" tabindex="0" data-user-id="${escapeHtml(selectedUser?.user?.user_id || "")}">${buildDirectoryRecordSections(selectedUser)}</div>`
    : buildDirectoryEditor(selectedUser);
  const detailsTitle = liveState.directoryUi.formMode === "view" ? "User Details" : (liveState.directoryUi.formMode === "add" ? "Add User" : "Edit User");
  const detailsMeta = liveState.directoryUi.formMode === "view" ? (selectedUser ? escapeHtml(selectedUser.user?.user_id || "selected") : "none") : "directory store";
  const primaryEndpoint = pickPrimaryEndpoint(selectedUser?.endpoints || []);
  const unresolvedAprs = liveState.directory.unresolved_aprs_requests || [];
  const mainStatusCounts = {};
  users.forEach((entry) => {
    const status = directoryAuthorityState(entry);
    if (status !== "Not submitted") mainStatusCounts[status] = (mainStatusCounts[status] || 0) + 1;
  });
  return {
    eyebrow: "Directory",
    title: liveState.directory.station_role === "authority" ? "Main database user directory" : "Field station user directory",
    intro: liveState.directory.is_preview ? "This screen is using preview records so you can review the authority layout before loading real user data. When you add records to the database, the same screen will render those rows instead." : "This screen is reading user records from the current basestation SQLite directory store. It separates personal user data, identity behavior, and per-gateway endpoints so the main DB stays understandable to operators.",
    actions: `<button class="button button-secondary" type="button" id="refreshDirectoryButton">Refresh users</button><button class="button button-secondary" type="button" id="editDirectoryButton" ${selectedUser ? "" : "disabled"}>Edit selected</button><button class="button button-danger" type="button" id="deleteDirectoryButton" ${deleteDisabled}>Delete selected</button><button class="button" type="button" id="addDirectoryButton">Add new</button>`,
    bodyClass: "workspace-body",
    body: `<section class="panel roster-panel"><div class="panel-head"><h3>User Directory</h3><span class="panel-meta">${escapeHtml(String(liveState.directory.user_count || 0))} records</span></div><dl class="summary-list summary-list-compact">${summaryRow("Data Source", liveState.directory.source)}${summaryRow("Station", liveState.directory.station_name)}${summaryRow("Station Role", liveState.directory.station_role)}${summaryRow("Database", liveState.directory.database_path)}${summaryRow("Endpoints", summarizeNetworks(selectedUser?.endpoints || []))}</dl>${unresolvedAprs.length ? `<p class="editor-note">Existing APRS requests need Directory review: ${escapeHtml(unresolvedAprs.join(", "))}. Their history was preserved.</p>` : ""}${liveState.directoryUi.message ? `<p class="editor-note">${escapeHtml(liveState.directoryUi.message)}</p>` : ""}${users.map((entry) => { const mainStatus = directoryAuthorityState(entry); const localState = directoryLocalState(entry); return `<div class="thread-item ${selectedUser?.user?.user_id === entry?.user?.user_id ? "thread-item-active" : ""}" data-directory-select="${escapeHtml(entry?.user?.user_id || "")}"><div><strong>${escapeHtml(entry.user?.display_name || "Unnamed user")}</strong><p>${escapeHtml(directoryIdentityLabel(entry))} · ${escapeHtml(summarizeNetworks(entry.endpoints))}</p></div><span>${statusBadge(localState, localStateTone(localState))}${mainStatus !== "Not submitted" ? statusBadge(mainStatus, mainStatus === "Central" ? "ok" : "warn") : ""}</span></div>`; }).join("")}</section><section class="panel panel-form"><div class="panel-head"><h3>${detailsTitle}</h3><span class="panel-meta">${detailsMeta}</span></div>${detailsContent}</section>`,
    inspectorPrimary: { title: "Directory Summary", meta: liveState.directory.is_preview ? "Preview" : "Live", content: `<dl class="inspector-list"><div><dt>Users</dt><dd>${escapeHtml(String(liveState.directory.user_count || 0))}</dd></div><div><dt>Source</dt><dd>${escapeHtml(liveState.directory.source || "-")}</dd></div><div><dt>Role</dt><dd>${escapeHtml(liveState.directory.station_role || "-")}</dd></div><div><dt>Primary Endpoint</dt><dd>${escapeHtml(primaryEndpoint?.network || "No endpoint")}</dd></div></dl>` },
    inspectorSecondary: { title: "Main Directory", meta: "Standing", content: `<ul class="next-list">${Object.keys(mainStatusCounts).length ? Object.entries(mainStatusCounts).map(([name, count]) => `<li>${escapeHtml(name)}: ${escapeHtml(String(count))}</li>`).join("") : '<li>No records pending Main review or held centrally.</li>'}</ul>` },
  };
}

function buildMessagesScreen() {
  if (!liveState.apiAvailable || !liveState.messages) return fallbackScreenContent.messages;
  const interfaceMode = liveState.runtime?.interface_mode || "preview";
  const messageEntries = liveState.messages.messages || [];
  const registeredUsers = Array.isArray(liveState.messages.registered_users) ? liveState.messages.registered_users : (Array.isArray(liveState.messages.active_users) ? liveState.messages.active_users : []);
  const timeline = messageEntries.length ? messageEntries.slice(0, 50).map((entry) => {
    const inbound = entry.direction === "received" || entry.direction === "advert";
    const messageClass = inbound ? "message-row-inbound" : "message-row-outbound";
    const origin = entry.direction === "advert" ? "advert" : (entry.source_label || entry.source_id || entry.recipient_prefix || entry.target_id || entry.message_scope || entry.direction || "event");
    const meta = [entry.network || "event", entry.direction || "unknown", entry.target_id && entry.target_id !== origin ? `to ${entry.target_id}` : entry.message_scope || ""].filter(Boolean).join(" · ");
    return `<article class="message-row ${messageClass}"><p class="message-origin">${escapeHtml(origin)}</p><p class="message-meta">${escapeHtml(meta)}</p><p class="message-body">${escapeHtml(entry.text || entry.detail || "(no text)")}</p><time>${escapeHtml(formatIsoShort(entry.event_utc))}</time></article>`;
  }).join("") : '<article class="message-row message-row-inbound"><p class="message-origin">history</p><p class="message-body">No gateway-linked message activity recorded yet.</p><time>-</time></article>';
  return {
    eyebrow: "Messages",
    title: "Cross-gateway message activity",
    intro: "This overall panel shows recent activity across gateways, while gateway-specific testing stays in the dedicated MeshCore and SMS panels.",
    actions: '<button class="button button-secondary" type="button" id="refreshMessagesButton">Refresh</button>',
    bodyClass: "workspace-body",
    body: `<section class="thread-list panel"><div class="panel-head"><h3>Recently Heard Users</h3><span class="panel-meta">${registeredUsers.length} visible</span></div>${registeredUsers.length ? registeredUsers.map((item, index) => `<div class="thread-item ${index === 0 ? "thread-item-active" : ""}"><div><strong>${escapeHtml(item.label || "Unknown")}</strong><p>${escapeHtml([(item.state || item.detail || item.network || "registered"), item.last_heard_utc ? `last heard ${formatRelativeTime(item.last_heard_utc)}` : ""].filter(Boolean).join(" · "))}</p></div><span>${escapeHtml(item.network || "-")}</span></div>`).join("") : '<div class="thread-item"><div><strong>No users heard yet</strong><p>Resolved presence and messaging identities will appear here.</p></div><span>-</span></div>'}</section><section class="timeline panel"><div class="panel-head"><h3>Messages</h3><span class="panel-meta">${Math.min(liveState.messages.message_count || 0, 50)} recent events</span></div>${timeline}</section>`,
    inspectorPrimary: { title: "Message Feed", meta: interfaceMode, content: `<dl class="inspector-list"><div><dt>Mode</dt><dd>${escapeHtml(interfaceMode)}</dd></div><div><dt>History path</dt><dd>${escapeHtml(liveState.messages.history_meta?.path || "-")}</dd></div><div><dt>Last message event</dt><dd>${escapeHtml(formatRelativeTime(messageEntries[0]?.event_utc))}</dd></div><div><dt>Limit</dt><dd>50 events</dd></div></dl>` },
    inspectorSecondary: { title: "Screen Role", meta: "Overall", content: '<ul class="next-list"><li>Use this screen for cross-gateway awareness.</li><li>Use MeshCore Gateway and SMS Gateway for transport-specific testing and sends.</li></ul>' },
  };
}

function buildMeshcoreGatewayScreen() {
  if (!liveState.apiAvailable || !liveState.meshcoreGateway?.ok) return fallbackScreenContent.meshcoreGateway;
  const gateway = liveState.meshcoreGateway;
  const runtime = liveState.runtime || {};
  const node = liveState.node || {};
  const device = liveState.device || {};
  const prefs = node.prefs || {};
  const logs = Array.isArray(liveState.logs?.lines) ? liveState.logs.lines : (Array.isArray(liveState.logs?.entries) ? liveState.logs.entries : []);
  const privateChannels = Array.isArray(gateway.private_channels) ? gateway.private_channels : [];
  const contacts = Array.isArray(gateway.contacts) ? gateway.contacts : [];
  const history = Array.isArray(gateway.history) ? gateway.history : [];
  const nodeName = String(gateway.node_name || "").trim();
  const advertState = liveState.meshcoreAdvertState;
  const advertSupported = gateway.runtime?.zero_hop_advert_supported === true;
  const advertAllowed = meshcoreGatewayConnected() && meshcoreGatewayTxAllowed() && advertSupported && !advertState.pending;
  const sendAllowed = meshcoreGatewayConnected() && meshcoreGatewayTxAllowed() && privateChannels.length > 0;
  const logText = logs.slice(0, 12).map((entry) => {
    if (typeof entry === "string") return entry;
    return `${formatIsoShort(entry.timestamp || entry.event_utc)} ${entry.level || "info"} ${entry.message || entry.text || ""}`.trim();
  }).join("\n");
  const historyMarkup = history.length
    ? history.slice(0, 12).map((entry) => `<article class="message-row ${entry.direction === "received" ? "message-row-inbound" : "message-row-outbound"}"><p class="message-origin">${escapeHtml(entry.source_label || entry.source_id || entry.recipient_prefix || entry.target_id || entry.message_scope || "event")}</p><p class="message-meta">${escapeHtml([entry.network || "meshcore", entry.direction || "unknown", entry.detail || ""].filter(Boolean).join(" · "))}</p><p class="message-body">${escapeHtml(entry.text || entry.detail || "")}</p><time>${escapeHtml(formatIsoShort(entry.event_utc))}</time></article>`).join("")
    : '<article class="message-row message-row-inbound"><p class="message-origin">history</p><p class="message-body">No MeshCore gateway activity recorded yet.</p><time>-</time></article>';
  return {
    eyebrow: "MeshCore Gateway",
    title: nodeName ? `MeshCore · ${nodeName}` : "MeshCore gateway operations",
    intro: "This panel owns MeshCore gateway operations, including channels, observed contacts and nodes, runtime/device visibility, and limited test sending through private channels.",
    actions: `<button class="button button-secondary" type="button" id="refreshMeshcoreGatewayButton">Refresh MeshCore gateway</button><button class="button button-secondary" type="button" id="meshcoreZeroHopAdvertButton" title="${advertSupported ? "Advertise this node to direct radio neighbors without flooding" : "This gateway does not support zero-hop adverts"}" ${advertAllowed ? "" : "disabled"}>${advertState.pending ? "Sending advert..." : "Advert Zero Hop"}</button>${advertState.message ? `<span class="form-status form-status-${escapeHtml(advertState.level)}" role="status">${escapeHtml(advertState.message)}</span>` : ""}`,
    bodyClass: "workspace-stack",
    body: `<section class="stats-band panel"><div class="stat-block"><span class="detail-label">Gateway</span><strong>${escapeHtml(gateway.gateway_id || "-")}</strong></div><div class="stat-block"><span class="detail-label">Status</span><strong>${escapeHtml(meshcoreGatewayStatusText())}</strong></div><div class="stat-block"><span class="detail-label">Private Channels</span><strong>${escapeHtml(String(gateway.private_channel_count || 0))}</strong></div><div class="stat-block"><span class="detail-label">Observed Contacts</span><strong>${escapeHtml(String(contacts.length))}</strong></div></section><section class="dual-panels"><section class="panel"><div class="panel-head"><h3>Private Channels</h3><span class="panel-meta">${escapeHtml(String(privateChannels.length))} usable</span></div><div class="table-card"><table class="data-table"><thead><tr><th>Idx</th><th>Name</th><th>Type</th><th>Send</th></tr></thead><tbody>${privateChannels.length ? privateChannels.map((channel) => `<tr><td>${escapeHtml(String(channel.index))}</td><td>${escapeHtml(channel.name || "-")}</td><td>${escapeHtml(formatChannelType(channel))}</td><td>${channel.browser_send_allowed ? "allowed" : "runtime"}</td></tr>`).join("") : '<tr><td colspan="4">No private channels are available for basestation send tests.</td></tr>'}</tbody></table></div></section><section class="panel panel-form"><div class="panel-head"><h3>Send To Private Channel</h3><span class="panel-meta">test path</span></div><form id="meshcoreChannelSendForm" class="form-grid compact-form"><label for="meshcoreChannelSelect">Private channel</label><select id="meshcoreChannelSelect" ${sendAllowed ? "" : "disabled"}>${privateChannels.map((channel, index) => `<option value="${escapeHtml(String(channel.index))}" data-channel-name="${escapeHtml(channel.name || "")}" ${index === 0 ? "selected" : ""}>${escapeHtml((channel.name || `channel-${channel.index}`) + ` · slot ${channel.index}`)}</option>`).join("") || '<option value="">No private channels</option>'}</select><label for="meshcoreChannelMessage">Message</label><textarea id="meshcoreChannelMessage" rows="4" placeholder="Write a MeshCore private-channel test message" ${sendAllowed ? "" : "disabled"}></textarea>${gatewayComposerStatusMarkup(liveState.sendState.meshcore)}<div class="composer-actions"><button class="button button-secondary" type="button" id="reloadMeshcoreGatewayButton">Reload</button><button class="button" type="submit" ${sendAllowed && !liveState.sendState.meshcore?.pending ? "" : "disabled"}>${liveState.sendState.meshcore?.pending ? "Sending..." : "Send"}</button></div></form></section></section><section class="summary-grid"><section class="panel"><div class="panel-head"><h3>Observed Contacts And Nodes</h3><span class="panel-meta">${escapeHtml(String(contacts.length))} recent</span></div>${contacts.length ? contacts.slice(0, 8).map((contact) => `<div class="thread-item"><div><strong>${escapeHtml(contact.name || contact.pub_key_short || "Unknown")}</strong><p>${escapeHtml(contact.pub_key_short || contact.pub_key || "")}</p></div><span>${escapeHtml(contact.out_path_len ? `${contact.out_path_len} hops` : "observed")}</span></div>`).join("") : '<div class="thread-item"><div><strong>No contacts</strong><p>Observed nodes will appear here when available.</p></div><span>-</span></div>'}</section><section class="panel"><div class="panel-head"><h3>Runtime And Device</h3><span class="panel-meta">read only</span></div><div class="detail-grid detail-grid-wide">${metricCard("Interface", runtime.interface_mode || gateway.runtime?.transport || "-")}${metricCard("Service", runtime.service?.SubState || runtime.service?.ActiveState || "-")}${metricCard("Endpoint", gateway.runtime?.link_endpoint || gateway.runtime?.runtime_endpoint || "-")}${metricCard("Node Name", prefs.node_name || "-")}${metricCard("Frequency", prefs.freq_mhz ? `${prefs.freq_mhz} MHz` : "-")}${metricCard("TX Power", valueOrDefault(prefs.tx_power_dbm, "-"))}${metricCard("Battery", device.battery?.battery_percent ? `${device.battery.battery_percent}%` : valueOrDefault(device.battery?.voltage_mv, valueOrDefault(device.battery?.battery_mv, "-")))}${metricCard("Contract", device.runtime?.contract_version || "-")}</div></section></section><section class="dual-panels"><section class="panel"><div class="panel-head"><h3>Recent Mesh Activity</h3><span class="panel-meta">${escapeHtml(String(history.length))} recent</span></div>${historyMarkup}</section><section class="panel"><div class="panel-head"><h3>Gateway Log Tail</h3><span class="panel-meta">${escapeHtml(String(logs.length))} entries</span></div><div class="log-viewer"><pre>${escapeHtml(logText || "No log entries available.")}</pre></div></section></section>`,
    inspectorPrimary: { title: "MeshCore Status", meta: gateway.runtime?.transport || "meshcore", content: `<dl class="inspector-list"><div><dt>Connected</dt><dd>${gateway.connected ? "Yes" : "No"}</dd></div><div><dt>Interface Mode</dt><dd>${escapeHtml(gateway.runtime?.interface_mode || "-")}</dd></div><div><dt>Endpoint</dt><dd>${escapeHtml(gateway.runtime?.link_endpoint || gateway.runtime?.runtime_endpoint || "-")}</dd></div><div><dt>Gateway ID</dt><dd>${escapeHtml(gateway.gateway_id || "-")}</dd></div></dl>` },
    inspectorSecondary: { title: "Boundary", meta: "MeshCore", content: '<ul class="next-list"><li>This panel owns gateway integration, channels, contacts, nodes, and debug visibility.</li><li>Actual node configuration should stay in the native MeshCore UI.</li><li>Basestation send is intentionally limited to private channels here.</li></ul>' },
  };
}

function meshtasticGatewayStatusText() {
  if (liveState.meshtasticRefreshError) return "unavailable";
  const response = liveState.meshtasticGateway || {};
  const gateway = response.gateway || {};
  if (response.available === false) return "not enabled";
  if (!response.available) return "checking";
  if (gateway.inbound_error) return "inbound storage error";
  if (gateway.inbox?.low_storage) return `${gateway.status || "connected"} · inbox storage low`;
  if (gateway.inbox?.pending_count) return `${gateway.status || "connected"} · ${gateway.inbox.pending_count} pending`;
  return gateway.status || (gateway.connected ? "connected" : "disconnected");
}

function buildMeshtasticActivityMarkup() {
  const response = liveState.meshtasticGateway || {};
  const events = Array.isArray(response.events) ? response.events.slice().reverse() : [];
  const messagesOnly = liveState.meshtasticActivityFilter !== "all";
  let candidates = events;
  if (messagesOnly) {
    const seenMessageIds = new Set();
    candidates = events.filter((event) => {
      if (!["text_rx", "text_tx"].includes(event.event_type)) return false;
      const messageId = String(event.transport_message_id || event.event_id || "");
      if (!messageId || seenMessageIds.has(messageId)) return false;
      seenMessageIds.add(messageId);
      return true;
    });
  }
  const visibleEvents = candidates.slice(0, 20);
  if (!visibleEvents.length) {
    const emptyMessage = messagesOnly
      ? "No Meshtastic text messages recorded in this session."
      : "No Meshtastic activity recorded in this session.";
    return `<article class="message-row message-row-inbound"><p class="message-origin">Channel ${escapeHtml(String(response.gateway?.group_channel_index ?? 1))}</p><p class="message-body">${emptyMessage}</p><time>-</time></article>`;
  }
  return visibleEvents.map((event) => {
    const inbound = event.direction === "received";
    const isMessage = ["text_rx", "text_tx"].includes(event.event_type);
    const nodeId = inbound ? event.sender_endpoint : response.gateway?.node_id;
    const identity = meshtasticNodeIdentity(nodeId, inbound ? event.sender_display_name : response.gateway?.node_name);
    const subject = identity.identityLabel
      ? `${identity.identityLabel} · ${identity.identityType}`
      : inbound ? "Unresolved Node" : "Local Gateway";
    const senderDetails = [identity.displayName, identity.address].filter(Boolean).join(" · ");
    const destination = inbound ? "" : event.destination_id === "^all"
      ? "to group" : event.destination_id ? `to ${meshtasticNodeLabel(event.destination_id)}` : "";
    const detail = isMessage ? (inbound ? event.message_class : event.status) : event.message_class || event.event_type;
    return `<article class="message-row ${inbound ? "message-row-inbound" : "message-row-outbound"}"><p class="message-origin">${escapeHtml(subject)}</p>${senderDetails ? `<p class="message-meta">${escapeHtml(senderDetails)}</p>` : ""}<p class="message-meta">${escapeHtml([inbound ? "received" : "sent", destination, detail || "", `channel ${event.channel_index ?? "-"}`].filter(Boolean).join(" · "))}</p><p class="message-body">${escapeHtml(event.text || event.detail || "")}</p><time>${escapeHtml(formatIsoShort(event.event_utc))}</time></article>`;
  }).join("");
}

function meshtasticNodeIdentity(nodeId, observedName = null) {
  const address = String(nodeId || "").trim();
  const matches = (value) => String(value || "").trim().toLowerCase() === address.toLowerCase();
  const directoryPeer = address ? liveState.meshtasticDirectoryPeers.find((peer) => matches(peer.node_id)) : null;
  const localUser = address ? (liveState.directory?.users || []).find((entry) =>
    (entry.endpoints || []).some((endpoint) =>
      String(endpoint.network || "").toUpperCase() === "MESHTASTIC" && matches(endpoint.native_address))) : null;
  const radioNode = address ? (liveState.meshtasticGateway?.details?.observed_nodes || []).find((node) => matches(node.node_id)) : null;
  const identityLabel = directoryPeer?.identity_label || localUser?.identity?.display_name || "";
  const identityType = directoryPeer?.identity_type || localUser?.identity?.identity_type;
  return {
    identityLabel,
    identityType: identityLabel ? identityType || "Unknown" : "Observed Node",
    displayName: directoryPeer?.display_name || localUser?.user?.display_name
      || observedName || radioNode?.long_name || radioNode?.short_name || "",
    address,
  };
}

function meshtasticNodeLabel(nodeId, observedName = null) {
  const identity = meshtasticNodeIdentity(nodeId, observedName);
  return [identity.identityLabel || identity.displayName, identity.address].filter(Boolean).join(" · ") || "Unresolved Node";
}

function sizeMeshtasticActivity(activity) {
  if (!activity?.isConnected) return;
  const rows = activity.querySelectorAll(".message-row");
  if (rows.length <= 5) {
    activity.style.maxHeight = "none";
    return;
  }
  const fifth = rows[4].getBoundingClientRect();
  const viewport = activity.getBoundingClientRect();
  activity.style.maxHeight = `${Math.ceil(fifth.bottom - viewport.top + activity.scrollTop)}px`;
}

function appendMeshtasticDetailSections(container) {
  const response = liveState.meshtasticGateway || {};
  const details = response.details || {};
  const runtime = details.runtime || {};
  const device = details.device || {};
  const nodes = Array.isArray(details.observed_nodes) ? details.observed_nodes : [];
  const channels = Array.isArray(details.channels) ? details.channels : [];
  const logs = Array.isArray(details.logs) ? details.logs : [];
  const telemetry = response.telemetry || {};
  const directoryPeers = Array.isArray(liveState.meshtasticDirectoryPeers) ? liveState.meshtasticDirectoryPeers : [];
  const nodeRows = nodes.length
    ? `<div class="table-card"><table class="data-table"><thead><tr><th>EHN Identity</th><th>Identity Type</th><th>Display Name</th><th>Address</th><th>Model</th><th>Last Heard</th><th>SNR</th><th>Hops</th><th>Battery</th></tr></thead><tbody>${nodes.map((node) => {
      const identity = meshtasticNodeIdentity(node.node_id, node.long_name || node.short_name);
      return `<tr><td>${escapeHtml(identity.identityLabel || "Unresolved")}</td><td>${escapeHtml(identity.identityType)}</td><td>${escapeHtml(identity.displayName || "-")}</td><td>${escapeHtml(identity.address || "-")}</td><td>${escapeHtml(node.hardware_model || "-")}</td><td>${escapeHtml(formatRelativeTime(node.last_heard))}</td><td>${node.snr === null || node.snr === undefined ? "-" : `${escapeHtml(String(node.snr))} dB`}</td><td>${escapeHtml(String(node.hops_away ?? "-"))}</td><td>${node.battery_level === null || node.battery_level === undefined ? "-" : `${escapeHtml(String(node.battery_level))}%`}</td></tr>`;
    }).join("")}</tbody></table></div>`
    : '<p class="workspace-intro">No nodes observed during this session yet. Initial NodeDB transfer is disabled to keep serial startup fast.</p>';
  const peerRows = directoryPeers.length
    ? `<div class="table-card"><table class="data-table"><thead><tr><th>EHN Identity</th><th>Identity Type</th><th>Display Name</th><th>Address</th><th>Endpoint</th></tr></thead><tbody>${directoryPeers.map((peer) => {
      const identity = meshtasticNodeIdentity(peer.node_id);
      return `<tr><td>${escapeHtml(identity.identityLabel || "Unresolved")}</td><td>${escapeHtml(identity.identityType)}</td><td>${escapeHtml(identity.displayName || "-")}</td><td>${escapeHtml(identity.address || "-")}</td><td>${escapeHtml(peer.endpoint_id || "-")}</td></tr>`;
    }).join("")}</tbody></table></div>`
    : '<p class="workspace-intro">No active Meshtastic directory peers are configured.</p>';
  const channelRows = channels.length
    ? `<div class="table-card"><table class="data-table"><thead><tr><th>Index</th><th>Name</th><th>Role</th><th>Uplink</th><th>Downlink</th></tr></thead><tbody>${channels.map((channel) => `<tr><td>${escapeHtml(String(channel.index ?? "-"))}</td><td>${escapeHtml(channel.name || "-")}</td><td>${escapeHtml(channel.role || "-")}</td><td>${channel.uplink_enabled === null ? "-" : channel.uplink_enabled ? "yes" : "no"}</td><td>${channel.downlink_enabled === null ? "-" : channel.downlink_enabled ? "yes" : "no"}</td></tr>`).join("")}</tbody></table></div>`
    : '<p class="workspace-intro">Channel details are not available from the node yet.</p>';
  const logText = logs.map((entry) => `${formatIsoShort(entry.event_utc)} ${entry.line || ""}`.trim()).join("\n");
  const activityHeading = Array.from(container.querySelectorAll(".panel-head h3")).find((heading) => heading.textContent === "Recent Messages");
  if (activityHeading) activityHeading.textContent = "Recent Mesh Activity";
  const timeline = container.querySelector(".dual-panels .timeline");
  if (timeline) {
    timeline.id = "meshtasticActivity";
    timeline.tabIndex = 0;
    timeline.setAttribute("aria-label", "Recent mesh activity, up to 20 entries");
    sizeMeshtasticActivity(timeline);
  }
  const activityHeader = timeline?.closest(".panel")?.querySelector(".panel-head");
  if (activityHeader && !activityHeader.querySelector("#meshtasticActivityFilter")) {
    const filter = document.createElement("select");
    filter.id = "meshtasticActivityFilter";
    filter.setAttribute("aria-label", "Recent mesh activity filter");
    filter.innerHTML = '<option value="messages">Messages</option><option value="all">All activity</option>';
    filter.value = liveState.meshtasticActivityFilter;
    filter.addEventListener("change", () => {
      liveState.meshtasticActivityFilter = filter.value;
      const activity = container.querySelector("#meshtasticActivity");
      if (activity) {
        activity.innerHTML = buildMeshtasticActivityMarkup();
        activity.scrollTop = 0;
        sizeMeshtasticActivity(activity);
      }
    });
    activityHeader.append(filter);
  }
  container.insertAdjacentHTML("beforeend", `<section class="panel"><div class="panel-head"><h3>Observed Contacts And Nodes</h3><span class="panel-meta">${escapeHtml(String(details.observed_node_count || 0))} observed · ${escapeHtml(String(directoryPeers.length))} directory</span></div><strong class="detail-label">Directory Peers</strong><div id="meshtasticDirectoryPeers">${peerRows}</div><strong class="detail-label">Observed Nodes</strong><div id="meshtasticObservedNodes">${nodeRows}</div></section><section class="panel"><div class="panel-head"><h3>Runtime And Device</h3><span class="panel-meta">${escapeHtml(runtime.transport || "serial")}</span></div><div id="meshtasticRuntimeDetails" class="detail-grid detail-grid-wide">${metricCard("Serial Port", runtime.serial_port || "-")}${metricCard("Connection", runtime.connected ? "connected" : runtime.status || "disconnected")}${metricCard("Worker", runtime.worker_running ? "running" : "stopped")}${metricCard("Inventory", runtime.node_inventory_mode || "-")}${metricCard("Node ID", device.node_id || "-")}${metricCard("Long Name", device.long_name || "-")}${metricCard("Short Name", device.short_name || "-")}${metricCard("Hardware Model ID", device.hardware_model_id ?? "-")}${metricCard("Firmware", device.firmware_version || "-")}${metricCard("Device State", device.device_state_version ?? "-")}${metricCard("Bluetooth", device.has_bluetooth === undefined ? "-" : device.has_bluetooth ? "yes" : "no")}${metricCard("Wi-Fi", device.has_wifi === undefined ? "-" : device.has_wifi ? "yes" : "no")}</div><strong class="detail-label">Channels</strong><div id="meshtasticChannels">${channelRows}</div></section><section class="panel"><div class="panel-head"><h3>Gateway Log Tail</h3><span class="panel-meta">${escapeHtml(String(logs.length))} recent lines</span></div><div id="meshtasticLogTail" class="log-viewer"><pre>${escapeHtml(logText || "No gateway log lines captured yet.")}</pre></div></section>`);
  const telemetryEnabled = telemetry.enabled === true && Number.isInteger(telemetry.channel_index);
  const telemetrySnapshotCurrent = ["healthy", "degraded"].includes(telemetry.snapshot_status)
    && Array.isArray(telemetry.valid_measurements) && telemetry.valid_measurements.length > 0;
  const telemetryReady = telemetryEnabled && connected && telemetrySnapshotCurrent;
  const lastTelemetry = telemetry.last_result || null;
  const telemetryState = liveState.meshtasticTelemetryState;
  const telemetryMessage = telemetryState.message || (lastTelemetry
    ? `${lastTelemetry.status || "unknown"}: ${lastTelemetry.detail || "RF receipt is not confirmed."}`
    : telemetryState.message || (!telemetryEnabled
      ? "Telemetry publication is disabled or not configured."
      : `Snapshot ${telemetry.snapshot_status || "unavailable"}; ${telemetry.valid_measurements?.length || 0} valid readings; age ${telemetry.snapshot_age_seconds ?? "unknown"} s.`));
  container.insertAdjacentHTML("beforeend", `<section class="panel" id="meshtasticTelemetryPanel"><div class="panel-head"><h3>Station Sensor Telemetry</h3><span class="panel-meta">${telemetryEnabled ? `channel ${escapeHtml(String(telemetry.channel_index))}` : "disabled"}</span></div><p class="workspace-intro">Manual broadcast from the current validated sensor snapshot: environment fields plus station voltages on power channels 1 VBAT, 2 VIN, 3 VOUT, and 4 AUX. No current or battery percentage is sent.</p><div class="composer-actions"><button class="button" type="button" id="publishMeshtasticTelemetryButton" ${!telemetryReady || telemetryState.pending ? "disabled" : ""}>${telemetryState.pending ? "Publishing…" : "Publish current snapshot"}</button></div><p class="form-status form-status-${escapeHtml(telemetryState.level)}" id="meshtasticTelemetryStatus" role="status" aria-live="polite">${escapeHtml(telemetryMessage)}</p><p class="message-meta">Gateway acceptance does not confirm RF reception. Failed or partial sends are not retried automatically.</p></section>`);
}

function buildMeshtasticGatewayScreen() {
  const response = liveState.meshtasticGateway || {};
  if (!response.ok || !response.available) return fallbackScreenContent.meshtasticGateway;
  const gateway = response.gateway || {};
  const recipients = (Array.isArray(liveState.meshtasticRecipients) ? liveState.meshtasticRecipients : []).map((recipient) => ({
    ...recipient,
    display_name: [recipient.identity_label, recipient.display_name].filter(Boolean).join(" · "),
  }));
  const connected = gateway.connected === true;
  const history = buildMeshtasticActivityMarkup();
  const sendState = liveState.sendState.meshtastic;
  const statusMarkup = sendState.message
    ? `<p class="form-status form-status-${escapeHtml(sendState.level)}" role="status">${escapeHtml(sendState.message)}</p>`
    : "";

  return {
    eyebrow: "Meshtastic Gateway",
    title: "Meshtastic gateway",
    intro: "USB serial link and group messaging for the configured field channel.",
    actions: '<button class="button button-secondary" type="button" id="refreshMeshtasticGatewayButton">Refresh</button>',
    bodyClass: "workspace-stack",
    body: `<section class="stats-band panel"><div class="stat-block"><span class="detail-label">Gateway</span><strong>${escapeHtml(gateway.display_name || gateway.gateway_id || "-")}</strong></div><div class="stat-block"><span class="detail-label">Link</span><strong>${escapeHtml(meshtasticGatewayStatusText())}</strong></div><div class="stat-block"><span class="detail-label">Node</span><strong>${escapeHtml([gateway.node_name, gateway.node_id].filter(Boolean).join(" · ") || "waiting for node info")}</strong></div><div class="stat-block"><span class="detail-label">Group Channel</span><strong>${escapeHtml(String(gateway.group_channel_index ?? 1))}</strong></div></section><section class="dual-panels"><section class="panel"><div class="panel-head"><h3>Recent Messages</h3><span class="panel-meta">live events</span></div><div class="timeline">${history}</div></section><section class="panel panel-form"><div class="panel-head"><h3>Send Message</h3><span class="panel-meta">group or directory peer</span></div><form id="meshtasticSendForm" class="form-grid compact-form"><label for="meshtasticSendMode">Destination type</label><select id="meshtasticSendMode" ${connected ? "" : "disabled"}><option value="group">Group channel ${escapeHtml(String(gateway.group_channel_index ?? 1))}</option><option value="direct" ${recipients.length ? "" : "disabled"}>Directory peer</option></select><div id="meshtasticRecipientWrap" ${liveState.meshtasticSendMode === "direct" ? "" : "hidden"}><label for="meshtasticRecipient">Recipient</label><select id="meshtasticRecipient" ${connected && recipients.length ? "" : "disabled"}>${recipients.map((recipient) => `<option value="${escapeHtml(recipient.user_id)}" ${recipient.user_id === liveState.meshtasticRecipientUserId ? "selected" : ""}>${escapeHtml(recipient.display_name)} · ${escapeHtml(recipient.node_id)}</option>`).join("") || '<option value="">No enabled directory peers</option>'}</select></div><label for="meshtasticGroupMessage">Message</label><textarea id="meshtasticGroupMessage" rows="3" maxlength="200" placeholder="Type an ASCII message" ${connected ? "" : "disabled"}>${escapeHtml(liveState.meshtasticComposer.body)}</textarea>${statusMarkup}<div class="composer-actions"><button class="button" type="submit" ${!connected || sendState.pending ? "disabled" : ""}>${sendState.pending ? "Sending" : "Send"}</button></div></form></section></section>`,
    inspectorPrimary: { title: "USB Link", meta: gateway.transport || "serial", content: `<dl class="inspector-list"><div><dt>Port</dt><dd>${escapeHtml(gateway.serial_port || "-")}</dd></div><div><dt>Connection</dt><dd>${connected ? "Connected" : escapeHtml(gateway.status || "Disconnected")}</dd></div><div><dt>Node</dt><dd>${escapeHtml(gateway.node_id || "-")}</dd></div><div><dt>Last Event</dt><dd>${escapeHtml(formatRelativeTime(gateway.last_event_at))}</dd></div></dl>` },
    inspectorSecondary: { title: "Delivery State", meta: "Meshtastic", content: '<ul class="next-list"><li>Send status confirms local acceptance only.</li><li>Radio ACKs and replies appear as separate events.</li><li>Radio provisioning remains in the official Meshtastic client.</li></ul>' },
  };
}

const APRS_POSITION_PREVIEW_FIELDS = {
  geofence: ["latitude", "longitude", "transition", "entry_radius", "exit_radius", "duration"],
  proximity: ["latitude", "longitude", "transition", "entry_radius", "exit_radius"],
  movement: ["distance", "baseline"],
  stationary: ["duration", "distance", "observations"],
  starts_moving: ["distance", "observations"],
  not_observed: ["timeout"],
};

const APRS_POSITION_CONDITIONS = [
  ["geofence", "Geofence entry / exit"], ["proximity", "Proximity to point"],
  ["movement", "Significant movement"], ["stationary", "Stationary for duration"],
  ["starts_moving", "Starts moving"], ["not_observed", "Not observed recently"],
];

const APRS_POSITION_FIELD_LABELS = {
  latitude: "Center latitude (WGS84 decimal degrees)",
  longitude: "Center longitude (WGS84 decimal degrees)",
  entry_radius: "Arrival / entry radius (meters)",
  exit_radius: "Departure / exit radius (meters)",
  duration: "Dwell / stationary duration (seconds)",
  distance: "Movement / stationary radius threshold (meters)",
  observations: "Minimum valid observations",
  timeout: "Not-observed timeout (seconds)",
  transition: "Event direction",
  baseline: "Movement baseline",
  baseline_latitude: "Baseline latitude (WGS84)",
  baseline_longitude: "Baseline longitude (WGS84)",
};

function getAprsSettingsPreviewDraft(userId) {
  if (!liveState.aprsSettingsPreviewDrafts[userId]) {
    const saved = getDirectoryUsers().find((entry) => entry.user?.user_id === userId)?.profile?.aprs;
    liveState.aprsSettingsPreviewDrafts[userId] = {
      messages: JSON.parse(JSON.stringify(saved?.messages || [])),
      positions: JSON.parse(JSON.stringify(saved?.positions || [])),
      revision: saved?.revision || 0,
      pending: false,
      status: "",
      level: "info",
    };
  }
  return liveState.aprsSettingsPreviewDrafts[userId];
}

function buildAprsPreviewResponse(rule, prefix) {
  const options = getDirectoryUsers().map((entry) => ({
    id: entry.user?.user_id || "",
    label: `${directoryIdentityLabel(entry)} - ${entry.user?.display_name || "Unnamed user"}`,
  }));
  return `
    <label>Required outgoing EHN message (max 1024 characters)<textarea rows="3" maxlength="1024" required data-aprs-preview-field="${prefix}:response" placeholder="Fixed message sent when this rule matches">${escapeHtml(rule.response || "")}</textarea></label>
    <div class="record-subgrid">${[1, 2, 3].map((number) => (
      `<label>EHN recipient ${number}${number === 1 ? " (required)" : " (optional)"}<select ${number === 1 ? "required" : ""} data-aprs-preview-field="${prefix}:recipient${number}"><option value="">No recipient selected</option>${options.map(({ id, label }) => (
        `<option value="${escapeHtml(id)}" ${rule[`recipient${number}`] === id ? "selected" : ""}>${escapeHtml(label)}</option>`
      )).join("")}${rule[`recipient${number}`] && !options.some(({ id }) => id === rule[`recipient${number}`]) ? `<option value="${escapeHtml(rule[`recipient${number}`])}" selected>Unavailable directory user: ${escapeHtml(rule[`recipient${number}`])}</option>` : ""}</select></label>`
    )).join("")}</div>
    <label>Cooldown (seconds, required)<input type="number" min="0" step="any" required data-aprs-preview-field="${prefix}:cooldown" value="${escapeHtml(String(rule.cooldown ?? ""))}" placeholder="Operator-defined"></label>`;
}

function aprsSettingsSavePayload(draft) {
  const responseFields = ["response", "recipient1", "recipient2", "recipient3", "cooldown"];
  const pick = (rule, fields) => Object.fromEntries(fields.map((name) => [name, rule[name] ?? ""]));
  return {
    revision: draft.revision,
    execution_enabled: false,
    messages: draft.messages.map((rule) => pick(rule, [...responseFields, "input"])),
    positions: draft.positions.map((rule) => {
      const fields = [...(APRS_POSITION_PREVIEW_FIELDS[rule.type] || [])];
      if (rule.type === "movement" && rule.baseline === "explicit") fields.push("baseline_latitude", "baseline_longitude");
      return pick(rule, [...responseFields, "type", ...fields]);
    }),
  };
}

function buildAprsPositionPreviewFields(rule, prefix) {
  const fields = APRS_POSITION_PREVIEW_FIELDS[rule.type] || [];
  return `<div class="record-subgrid">${fields.map((field) => {
    const attribute = `data-aprs-preview-field="${prefix}:${field}"`;
    if (field === "transition" || field === "baseline") {
      const choices = field === "transition"
        ? [["entry", "Entry / arrival"], ["exit", "Exit / departure"], ["both", "Both"]]
        : [["last_alert", "Last alert position"], ["explicit", "Explicit baseline position"]];
      return `<label>${field === "transition" ? "Event direction" : "Movement baseline"}<select required ${attribute}><option value="">Choose</option>${choices.map(([value, label]) => (
        `<option value="${value}" ${rule[field] === value ? "selected" : ""}>${label}</option>`
      )).join("")}</select></label>`;
    }
    const optionalDwell = rule.type === "geofence" && field === "duration";
    return `<label>${APRS_POSITION_FIELD_LABELS[field]}${optionalDwell ? " (optional; blank means no dwell)" : ""}<input type="number" step="any" ${optionalDwell ? "" : "required"} ${attribute} value="${escapeHtml(String(rule[field] ?? ""))}" placeholder="Operator-defined"></label>`;
  }).join("")}
  ${rule.type === "movement" && rule.baseline === "explicit" ? ["latitude", "longitude"].map((field) => (
    `<label>Baseline ${field} (WGS84)<input type="number" step="any" required data-aprs-preview-field="${prefix}:baseline_${field}" value="${escapeHtml(String(rule[`baseline_${field}`] ?? ""))}"></label>`
  )).join("") : ""}</div>`;
}

function buildAprsUserSettingsPreview(selected) {
  if (!selected) return "";
  const draft = getAprsSettingsPreviewDraft(selected.entry.user.user_id);
  return `
    <section class="panel" id="aprsUserSettingsPreview" aria-label="APRS user settings">
      <div class="panel-head"><h3>APRS User Settings</h3>${statusBadge("Saved rules remain inactive", "warn")}</div>
      <p class="editor-note">Settings are saved in this user's canonical EHN directory record. Edits remain drafts until saved. Rule execution, sender authorization, gateway subscriptions and automatic notifications are not available in this increment.</p>
      ${draft.status ? `<p class="form-status form-status-${escapeHtml(draft.level)}" role="status">${escapeHtml(draft.status)}</p>` : ""}
      <section class="record-section">
        <h4>1. APRS Identity And EHN Settings</h4>
        <dl class="summary-list">${summaryRow("EHN user / identity", `${selected.entry.user.user_id} / ${directoryIdentityLabel(selected.entry)}`)}${summaryRow("APRS username / callsign-SSID", selected.endpoint.native_address)}${summaryRow("Directory status", selected.entry.user.status)}${summaryRow("Rule ownership", "Same canonical EHN user; not a separate APRS directory")}</dl>
        <p class="message-meta">Existing endpoint details are in the user's Directory record. Received observations and radio/modem status remain in APRS Gateway.</p>
      </section>
      <section class="record-section">
        <div class="panel-head"><h4>2. Message Rules</h4><button class="button button-secondary" type="button" data-aprs-preview-add="messages">Add message entry</button></div>
        ${draft.messages.map((rule, index) => {
          const prefix = `messages:${index}`;
          return `<fieldset class="aprs-settings-preview-fields"><legend>Message entry ${index + 1}</legend><div class="form-grid">
            <label>Required incoming APRS message<input required maxlength="67" data-aprs-preview-field="${prefix}:input" value="${escapeHtml(rule.input || "")}" placeholder="For example: CHECK IN"></label>
            ${buildAprsPreviewResponse(rule, prefix)}
            <label><input type="checkbox" disabled> Enable rule - execution not implemented</label>
            <button class="button button-secondary" type="button" data-aprs-preview-remove="${prefix}">Remove message entry</button>
          </div></fieldset>`;
        }).join("")}
        ${draft.messages.length ? "" : '<p class="message-meta">No message rules. Add an entry to configure one.</p>'}
        <p class="message-meta">Each entry matches a whole incoming message after trimming and ignoring case. Only gateway-addressed messages from an explicitly authorized matched EHN identity qualify. Each entry requires fixed response text and one to three distinct EHN recipients. This is not an APRS RF reply.</p>
      </section>
      <section class="record-section">
        <div class="panel-head"><h4>3. Position Rules</h4><button class="button button-secondary" type="button" data-aprs-preview-add="positions">Add position entry</button></div>
        ${draft.positions.map((rule, index) => {
          const prefix = `positions:${index}`;
          return `<fieldset class="aprs-settings-preview-fields"><legend>Position entry ${index + 1}</legend><div class="form-grid">
            <label>Required position event<select required data-aprs-preview-field="${prefix}:type"><option value="">Choose position event</option>${APRS_POSITION_CONDITIONS.map(([value, label]) => `<option value="${value}" ${rule.type === value ? "selected" : ""}>${label}</option>`).join("")}</select></label>
            ${buildAprsPositionPreviewFields(rule, prefix)}
            ${buildAprsPreviewResponse(rule, prefix)}
            <label><input type="checkbox" disabled> Enable rule - execution not implemented</label>
            <button class="button button-secondary" type="button" data-aprs-preview-remove="${prefix}">Remove position entry</button>
          </div></fieldset>`;
        }).join("")}
        ${draft.positions.length ? "" : '<p class="message-meta">No position rules. Add an entry to configure one.</p>'}
        <p class="message-meta">Choose an event to reveal its relevant condition inputs. Each position entry has its own required response text and one to three distinct EHN recipients, just like a message entry. No radius or timing defaults are implied. The first valid report establishes a baseline, not an alert. Only active endpoint subscriptions go to the gateway; condition geometry, evaluation and outgoing EHN text stay in the Basestation.</p>
      </section>
      <div class="form-actions">
        <button class="button button-secondary" type="button" id="discardAprsSettingsButton" ${draft.pending ? "disabled" : ""}>Discard edits / reload saved settings</button>
        <button class="button" type="button" id="saveAprsSettingsButton" ${draft.pending ? "disabled" : ""}>${draft.pending ? "Saving..." : "Save APRS user settings"}</button>
      </div>
    </section>`;
}

function buildDirectoryAprsEditorScreen(entry) {
  const endpoint = (entry?.endpoints || []).find((candidate) => (
    candidate.endpoint_id === liveState.directoryUi.aprsEndpointId
    && String(candidate.network || "").toUpperCase() === "APRS"
  ));
  return {
    eyebrow: "Directory",
    title: `APRS settings - ${entry?.user?.display_name || "User unavailable"}`,
    intro: "Message and position rules for this EHN user. Radio configuration and observed traffic remain in APRS Gateway.",
    actions: '<button class="button button-secondary" type="button" id="backFromAprsSettingsButton">Back to user details</button>',
    bodyClass: "workspace-stack",
    body: endpoint && !liveState.directory.is_preview
      ? buildAprsUserSettingsPreview({ entry, endpoint })
      : '<p class="form-status form-status-error" role="status">The selected saved APRS endpoint is unavailable. Return to user details and reload the directory.</p>',
    inspectorPrimary: { title: "EHN User", content: `<dl class="inspector-list">${summaryRow("Identity", entry ? directoryIdentityLabel(entry) : "-")}${summaryRow("APRS address", endpoint?.native_address || "-")}</dl>` },
    inspectorSecondary: { title: "Rule Execution", content: '<p class="message-meta">Disabled. Saving settings does not activate rules or send messages.</p>' },
  };
}

function renderDirectoryAprsEditor() {
  const focusedId = document.activeElement?.id;
  const previewField = document.activeElement?.getAttribute("data-aprs-preview-field");
  const activeField = document.activeElement;
  const selection = previewField && ["text", "search"].includes(activeField.type)
    ? [activeField.selectionStart, activeField.selectionEnd] : null;
  const pageScroll = [window.scrollX, window.scrollY];
  renderScreen("directory");
  if (previewField) {
    const replacement = Array.from(document.querySelectorAll("[data-aprs-preview-field]"))
      .find((field) => field.getAttribute("data-aprs-preview-field") === previewField);
    replacement?.focus({ preventScroll: true });
    if (selection && replacement) replacement.setSelectionRange(...selection);
  } else if (focusedId) {
    document.getElementById(focusedId)?.focus({ preventScroll: true });
  }
  window.scrollTo(...pageScroll);
}

function buildAprsGatewayScreen() {
  const response = liveState.aprsRfGateway;
  if (!response) {
    const reason = liveState.aprsRfRefreshError || "Loading APRS RF receiver status.";
    return {
      ...fallbackScreenContent.aprsGateway,
      body: `<section class="panel"><div class="panel-head"><h3>APRS RF Receiver</h3><span class="panel-meta">unavailable</span></div><p class="workspace-intro">${escapeHtml(reason)}</p></section>`,
    };
  }

  const connected = response.enabled && response.connected;
  const stateLabel = !response.enabled ? "disabled" : connected ? "connected" : response.status || "disconnected";
  const kissTransport = response.kiss_transport || {};
  const transportName = response.transport === "serial" ? "USB Serial KISS" : "TCP KISS / Dire Wolf";
  const transportDevice = [
    kissTransport.hardware_description || kissTransport.hardware_id,
    kissTransport.endpoint || response.kiss_endpoint,
  ].filter(Boolean).join(" · ") || "Not available";
  const configStatus = [
    ["Callsign configured", response.identity_configured],
    ["Basestation position configured", response.location_configured],
    ["Periodic position beacon configured", response.position_beacon_enabled === true],
  ];
  const positionText = response.location_configured
    ? `${Number(response.latitude).toFixed(5)}, ${Number(response.longitude).toFixed(5)}`
    : "Not configured";
  const events = Array.isArray(response.events) ? response.events.slice(-50).reverse() : [];
  const messages = Array.isArray(response.directed_messages) ? response.directed_messages.slice(-50).reverse() : [];
  const messageRows = messages.length
    ? `<div class="table-card aprs-observations-scroll"><table class="data-table"><thead><tr><th>Received</th><th>Sender</th><th>Addressee</th><th>Text</th><th>Message ID</th><th>EHN Identity</th><th>Outcome</th></tr></thead><tbody>${messages.map((message) => `<tr><td>${escapeHtml(formatIsoShort(message.received_at_utc))}</td><td>${escapeHtml(message.sender_endpoint || message.station_callsign || "-")}</td><td>${escapeHtml(message.addressee || "-")}</td><td>${escapeHtml(message.message_text || "")}</td><td>${escapeHtml(message.message_id || "Unnumbered")}</td><td>${escapeHtml(message.identity_resolution === "matched" ? `${message.sender_display_name} (${message.sender_user_id}) · ${message.directory_user_status}` : message.resolution_detail || message.identity_resolution || "pending")}</td><td>${escapeHtml(message.acceptance_status || "not accepted")} · ACK ${escapeHtml(String(message.ack_status || "not_sent").replaceAll("_", " "))}</td></tr>`).join("")}</tbody></table></div>`
    : `<p class="workspace-intro">${response.directed_messages_available === true ? "No valid messages addressed to this gateway observed during this session." : "Directed-message classification is unavailable from this gateway."}</p>`;
  const eventRows = events.length
    ? `<div class="table-card aprs-observations-scroll" role="region" aria-label="Recent APRS RF observations" tabindex="0"><table class="data-table"><thead><tr><th>Received</th><th>RF station</th><th>Type</th><th>Path</th><th>Position</th><th>Observation</th></tr></thead><tbody>${events.map((event) => {
      const position = event.latitude === undefined || event.longitude === undefined
        ? "-"
        : `${Number(event.latitude).toFixed(5)}, ${Number(event.longitude).toFixed(5)}`;
      const path = Array.isArray(event.path) ? event.path.join(", ") : "-";
      const station = event.rf_source_callsign || event.station_callsign || "-";
      const label = event.event_type === "decode_error"
        ? `Decode error: ${event.error || "invalid frame"}`
        : `${event.disposition || "observed"}: ${event.filter_reason || event.packet_type || "packet"}${event.encapsulated_packet ? " (third-party encapsulated)" : ""}`;
      return `<tr><td>${escapeHtml(formatIsoShort(event.received_at_utc))}</td><td>${escapeHtml(station)}</td><td>${escapeHtml(event.packet_type || event.event_type || "-")}</td><td>${escapeHtml(path)}</td><td>${escapeHtml(position)}</td><td>${escapeHtml(label)}</td></tr>`;
    }).join("")}</tbody></table></div>`
    : `<p class="workspace-intro">${response.activity_available === false
      ? "The gateway API is responding, but its APRS packet consumer is not attached."
      : "No RF packets observed during this session."}</p>`;
  const statusMessageText = response.api_error
    || liveState.aprsRfRefreshError
    || (response.activity_cursor_expired
      ? "The gateway's bounded event history advanced past this Basestation cursor; some observations may be missing."
      : "");
  const statusMessage = statusMessageText
    ? `<p class="composer-status composer-status-error" role="status">${escapeHtml(statusMessageText)}</p>`
    : "";
  const stationAddress = response.station_address || "Not configured";
  const acceptedMessages = Array.isArray(response.accepted_messages) ? response.accepted_messages : [];
  const acceptedRows = response.accepted_messages_error
    ? `<p class="composer-status composer-status-error" role="status">Could not load accepted APRS messages: ${escapeHtml(response.accepted_messages_error)}</p>`
    : acceptedMessages.length
    ? `<div class="table-card aprs-observations-scroll"><table class="data-table"><thead><tr><th>Accepted</th><th>Sender</th><th>Addressee</th><th>Text</th><th>Message ID</th><th>Stored ID</th><th>Duplicates / Conflicts</th><th>EHN forwarding</th></tr></thead><tbody>${acceptedMessages.map((message) => `<tr><td>${escapeHtml(formatIsoShort(message.accepted_at))}</td><td>${escapeHtml(message.sender_endpoint)}</td><td>${escapeHtml(message.addressee)}</td><td>${escapeHtml(message.message_text)}</td><td>${escapeHtml(message.message_id || "Unnumbered")}</td><td>${escapeHtml(message.inbound_id)}</td><td>${escapeHtml(String(message.duplicate_count || 0))} / ${escapeHtml(String(message.conflict_count || 0))}</td><td>${escapeHtml(message.routing_state || "Not routed")}${message.routing_detail ? ` · ${escapeHtml(message.routing_detail)}` : ""}</td></tr>`).join("")}</tbody></table></div>`
    : '<p class="workspace-intro">No durably accepted APRS messages retained.</p>';
  const identitySuffix = response.ssid === 0 ? "SSID 0 (no suffix)" : `SSID -${response.ssid}`;
  const readinessRows = configStatus.map(([label, configured]) => (
    `<div class="summary-row"><dt>${escapeHtml(label)}</dt><dd>${configured ? "Configured" : "Not configured"}</dd></div>`
  )).join("");
  const txEnabled = response.message_tx_enabled === true;
  const txBlockReason = response.api_error
    ? "APRS Gateway API is unavailable."
    : !txEnabled
      ? "Message transmission is off. Enable it in the standalone APRS Gateway UI."
      : response.message_tx_block_reason || "";
  const txReady = !txBlockReason;
  const aprsSendState = liveState.sendState.aprs;
  const aprsSendStatus = aprsSendState.message
    ? `<p class="form-status form-status-${escapeHtml(aprsSendState.level)}" role="status">${escapeHtml(aprsSendState.message)}</p>`
    : "";
  const outboundStatusLabels = {
    sending: "Sending",
    sent_to_modem: "Submitted to TNC · awaiting ACK",
    acked: "ACK received",
    rejected: "Rejected by recipient",
    no_ack: "No ACK after retries",
    failed: "KISS write failed",
    cancelled: "Cancelled",
  };
  const outboundMessages = Array.isArray(response.outbound_messages) ? response.outbound_messages.slice(-50).reverse() : [];
  const outboundRows = outboundMessages.length
    ? `<div class="table-card aprs-observations-scroll"><table class="data-table"><thead><tr><th>Created</th><th>To</th><th>Text</th><th>Message ID</th><th>Attempts</th><th>Status</th></tr></thead><tbody>${outboundMessages.map((message) => {
      const statusText = outboundStatusLabels[message.status] || message.status || "unknown";
      const nextAttempt = message.status === "sent_to_modem" && message.next_attempt_at_utc
        ? ` · next retry ${formatIsoShort(message.next_attempt_at_utc)}`
        : "";
      return `<tr><td>${escapeHtml(formatIsoShort(message.created_at_utc))}</td><td>${escapeHtml(message.addressee || "-")}</td><td>${escapeHtml(message.text || "")}</td><td>${escapeHtml(message.message_id || "-")}</td><td>${escapeHtml(String(message.attempts ?? 0))} / ${escapeHtml(String(message.max_attempts ?? "-"))}</td><td>${escapeHtml(statusText + nextAttempt)}${message.error ? ` · ${escapeHtml(message.error)}` : ""}</td></tr>`;
    }).join("")}</tbody></table></div>`
    : `<p class="workspace-intro">${escapeHtml(response.outbound_messages_error || (response.api_error ? "Gateway transmit history is unavailable." : "No outbound APRS messages since the gateway started."))}</p>`;
  const ehnDeliveries = Array.isArray(response.ehn_outbound_deliveries) ? response.ehn_outbound_deliveries : [];
  const routingState = liveState.aprsRoutingState;
  const routingEnabled = response.ehn_routing_enabled === true;
  const routingAvailable = response.ehn_routing_available === true && typeof response.ehn_routing_enabled === "boolean";
  const routingMessage = routingState.message
    ? `<p class="form-status form-status-${escapeHtml(routingState.level)}" role="status">${escapeHtml(routingState.message)}</p>`
    : "";
  const ehnStatusLabels = {
    queued: "Queued",
    submitting: "Submitting to gateway",
    submitted: "Submitted · awaiting outcome",
    acked: "ACK received",
    rejected: "Rejected by recipient",
    no_ack: "No ACK after retries",
    failed: "Failed",
    cancelled: "Cancelled",
    uncertain: "Submission uncertain",
  };
  const ehnRows = response.ehn_outbound_deliveries_error
    ? `<p class="composer-status composer-status-error" role="status">Could not load EHN delivery records: ${escapeHtml(response.ehn_outbound_deliveries_error)}</p>`
    : !Array.isArray(response.ehn_outbound_deliveries)
      ? '<p class="workspace-intro">EHN delivery records are unavailable from this Basestation.</p>'
      : ehnDeliveries.length
      ? `<div id="aprsDeliveryScroll" class="table-card aprs-observations-scroll" role="region" aria-label="EHN to APRS deliveries" tabindex="0"><table class="data-table"><thead><tr><th>Status</th><th>APRS address</th><th>To user</th><th>Scope</th><th>Text</th><th>Detail</th><th>Updated</th><th>Created</th><th>From user</th><th>Delivery ID</th></tr></thead><tbody>${ehnDeliveries.map((delivery) => `<tr><td>${escapeHtml(ehnStatusLabels[delivery.state] || delivery.state || "Unknown")}</td><td>${escapeHtml(delivery.addressee || "-")}</td><td>${escapeHtml(delivery.target_user_id || "-")}</td><td>${escapeHtml(delivery.conversation_scope === "single" ? "Direct" : delivery.conversation_scope === "group" ? "Group" : delivery.conversation_scope || "Unknown")}</td><td>${escapeHtml(delivery.message_text || "")}</td><td>${escapeHtml(delivery.detail || "-")}</td><td>${escapeHtml(formatIsoShort(delivery.updated_at))}</td><td>${escapeHtml(formatIsoShort(delivery.created_at))}</td><td>${escapeHtml(delivery.sender_user_id || "-")}</td><td>${escapeHtml(delivery.delivery_id || "-")}</td></tr>`).join("")}</tbody></table></div>`
      : '<p class="workspace-intro">No EHN-to-APRS delivery records retained.</p>';
  const composer = liveState.aprsComposer;

  return {
    ...fallbackScreenContent.aprsGateway,
    body: `
      <section class="panel">
        <div class="panel-head"><h3>RF Receiver</h3>${statusBadge(stateLabel, connected ? "ok" : response.enabled ? "warn" : "neutral")}</div>
        ${statusMessage}
        <div class="stats-band">
          ${metricCard("Connection", stateLabel)}
          ${metricCard("Transport", transportName)}
          ${metricCard("Frequency", `${Number(response.frequency_mhz || 0).toFixed(3)} MHz`)}
          ${metricCard("Packets", response.packet_count ?? (response.activity_available === false ? "Unavailable" : 0))}
          ${metricCard("Valid AX.25", response.valid_ax25_frames ?? "Unavailable")}
          ${metricCard("KISS RX / TX", `${kissTransport.frames_received ?? 0} / ${kissTransport.frames_transmitted ?? 0}`)}
          ${metricCard("Reconnects", kissTransport.reconnect_attempts ?? 0)}
          ${metricCard("Decode errors", response.decode_errors ?? (response.activity_available === false ? "Unavailable" : 0))}
          ${metricCard("Stations with positions", response.position_count ?? (response.activity_available === false ? "Unavailable" : 0))}
          ${metricCard("Last packet", formatIsoShort(response.last_packet_at))}
        </div>
        <p class="message-meta">${escapeHtml(transportName)} · ${escapeHtml(transportDevice)}. Received packets are shown here; operator messages are submitted by the APRS Gateway through the selected KISS transport. The Basestation never writes KISS frames. TNC acceptance does not confirm RF delivery or station reachability.</p>
      </section>
      <section class="dual-panels">
        <section class="panel">
          <div class="panel-head"><h3>Station Identity And Position</h3><span class="panel-meta">${response.identity_configured && response.location_configured ? "transmit prerequisites configured" : "configuration incomplete"}</span></div>
          <div class="detail-grid detail-grid-wide">
            ${metricCard("APRS callsign", response.station_callsign || "Not configured")}
            ${metricCard("SSID suffix", identitySuffix)}
            ${metricCard("APRS address", stationAddress)}
            ${metricCard("Basestation position", positionText)}
          </div>
          <p class="message-meta">${response.api_version === 1 ? "Configure radio settings in the standalone APRS Gateway UI." : "Configure in the local station profile, then restart the basestation."} Coordinates use decimal degrees (WGS84); set both latitude and longitude.</p>
        </section>
        <section class="panel">
          <div class="panel-head"><h3>Send APRS Message</h3>${statusBadge(txReady ? "transmit enabled" : "transmit unavailable", txReady ? "ok" : "warn")}</div>
          <dl class="summary-list">${readinessRows}</dl>
          <form id="aprsSendForm" class="form-grid aprs-message-form">
            <label for="aprsSendRecipient">Recipient callsign-SSID<input id="aprsSendRecipient" type="text" maxlength="9" autocomplete="off" spellcheck="false" placeholder="N0CALL-7" value="${escapeHtml(composer.addressee)}" ${txReady ? "" : "disabled"}></label>
            <label for="aprsSendMessage">Message text (max 67 characters)<textarea id="aprsSendMessage" rows="3" maxlength="67" placeholder="Plain ASCII; no { | ~" ${txReady ? "" : "disabled"}>${escapeHtml(composer.body)}</textarea></label>
            ${aprsSendStatus}
            <div class="composer-actions"><button class="button" type="submit" ${!txReady || aprsSendState.pending ? "disabled" : ""}>${aprsSendState.pending ? "Sending" : txReady ? "Transmit message" : "Transmit unavailable"}</button></div>
          </form>
          <p class="message-meta">${escapeHtml(txBlockReason || "Sent direct from the gateway address (no digipeater path). One new message per 30 seconds; retried up to 3 times until an ACK is received.")}</p>
        </section>
      </section>
      <section class="panel">
        <div class="panel-head"><h3>Outbound APRS Messages</h3><span class="panel-meta">Latest ${outboundMessages.length} · gateway memory only</span></div>
        <p class="message-meta">"Submitted to TNC" means the local KISS transport accepted the frame; it does not confirm RF transmission or reception. An ACK confirms protocol receipt, not that a person read the message. History is lost if the gateway restarts.</p>
        ${outboundRows}
      </section>
      <section class="panel">
        <div class="panel-head"><h3>EHN to APRS Deliveries</h3><span class="panel-meta">Routing ${response.ehn_routing_enabled === true ? "enabled" : response.ehn_routing_enabled === false ? "off" : "unknown"} · latest ${ehnDeliveries.length} (max 100)</span></div>
        <button id="aprsRoutingButton" class="button button-secondary" type="button" ${!routingAvailable || routingState.pending ? "disabled" : ""}>${routingState.pending ? "Updating routing…" : routingEnabled ? "Disable routing" : "Enable routing"}</button>
        ${routingMessage}
        ${response.ehn_routing_unavailable_reason ? `<p class="message-meta">${escapeHtml(response.ehn_routing_unavailable_reason)}</p>` : ""}
        <p class="message-meta">Routing works in both directions and is remembered after restart. Disabled routing holds queued deliveries; re-enabling resumes them. Messages already submitted may still be retried by the Gateway. This switch does not control operator messages, automatic ACKs, beacons, or the Gateway transmitter.</p>
        <p class="message-meta">Basestation records persist separately from gateway memory. Group messages have one record per APRS recipient. An ACK indicates protocol receipt, not that the message was read; no ACK does not prove non-receipt. An uncertain submission may be resent after restart and could duplicate delivery.</p>
        ${ehnRows}
      </section>
      <section class="panel">
        <div class="panel-head"><h3>EHN-Directed Messages</h3><span class="panel-meta">Latest ${messages.length} · RF</span></div>
        <p class="message-meta">Only valid messages addressed to the configured gateway. Directory matches do not authenticate RF senders or authorize actions. Accepted/duplicate means durable receipt; conflicts are not accepted. ACK sent to modem does not confirm the sender heard it.</p>
        ${messageRows}
      </section>
      <section class="panel">
        <div class="panel-head"><h3>Durably Accepted APRS Messages</h3><span class="panel-meta">Latest ${acceptedMessages.length} · 7-day retention</span></div>
        ${acceptedRows}
      </section>
      <section class="panel">
        <div class="panel-head"><h3>Observed APRS Activity</h3><span class="panel-meta">Latest ${events.length} · RF</span></div>
        ${eventRows}
      </section>`,
    inspectorPrimary: {
      title: "Station Configuration",
      meta: "Local profile",
      content: `<dl class="inspector-list"><div><dt>APRS address</dt><dd>${escapeHtml(stationAddress)}</dd></div><div><dt>Transport</dt><dd>${escapeHtml(transportName)}</dd></div><div><dt>Device</dt><dd>${escapeHtml(transportDevice)}</dd></div><div><dt>Position</dt><dd>${escapeHtml(positionText)}</dd></div><div><dt>RF frequency</dt><dd>${Number(response.frequency_mhz || 0).toFixed(3)} MHz</dd></div><div><dt>Gateway</dt><dd>${escapeHtml(response.enabled ? "Enabled" : "Disabled")}</dd></div></dl>`,
    },
    inspectorSecondary: {
      title: "Transmit Safety",
      meta: `Operator messages ${txEnabled ? "on" : "off"} · Auto ACK ${response.auto_ack_enabled === true ? "on" : "off"}`,
      content: '<ul class="next-list"><li>The Basestation never writes KISS frames; the APRS Gateway owns the selected TCP or serial KISS transmit path.</li><li>Operator sends and automatic ACKs have separate gateway switches and require a connected modem/TNC. TCP also requires the saved Dire Wolf configuration.</li><li>Automatic ACKs require durable local receipt. Bidirectional EHN routing is separately opt-in; an ACK does not confirm forwarding or delivery.</li><li>Keep local KISS access private; serial TX still relies on the radio’s persisted safety state.</li></ul>',
    },
  };
}

function buildSmsGatewayScreen() {
  if (!liveState.apiAvailable || !liveState.smsGateway?.available) return fallbackScreenContent.smsGateway;
  const gateway = liveState.smsGateway.gateway || {};
  const inbound = Array.isArray(liveState.smsGateway.inbound_events) ? liveState.smsGateway.inbound_events : [];
  const outbound = Array.isArray(liveState.smsGateway.outbound_messages) ? liveState.smsGateway.outbound_messages : [];
  const basestationEvents = Array.isArray(liveState.smsGateway.basestation_events) ? liveState.smsGateway.basestation_events : [];
  const pendingOutbound = Number(gateway.queued_outbound || 0) + Number(gateway.claimed_outbound || 0);
  const statusText = smsGatewayStatusText();
  const phoneLinkText = smsGatewayPhoneLinkText();
  const inboundMarkup = inbound.length
    ? inbound.map((event) => {
      const labels = { sms: "SMS", meshcore: "MeshCore", meshtastic: "Meshtastic" };
      const groupResults = Object.entries(event.group_delivery || {}).map(([network, result]) => {
        const status = result.accepted && network !== "sms" ? "accepted locally" : String(result.status || "unknown").replaceAll("_", " ");
        const count = network === "sms" && result.queued_count != null ? ` (${result.queued_count})` : "";
        const detail = !result.accepted && result.detail ? `: ${result.detail}` : "";
        return `${labels[network] || network}: ${status}${count}${detail}`;
      }).join(" · ");
      return `<article class="message-row message-row-inbound"><p class="message-origin">${escapeHtml(event.sender_label || event.sender_user_id || event.from_number || event.source_endpoint || "unknown sender")}</p><p class="message-meta">${escapeHtml([event.network || "sms", event.target_id ? `to ${event.target_id}` : "inbound"].filter(Boolean).join(" · "))}</p><p class="message-body">${escapeHtml(event.body || event.text || "")}</p>${groupResults ? `<p class="message-meta">${escapeHtml(groupResults)}</p>` : ""}<time>${escapeHtml(formatIsoShort(event.observed_at_utc || event.event_ts_utc))}</time></article>`;
    }).join("")
    : '<article class="message-row message-row-inbound"><p class="message-origin">inbound</p><p class="message-body">No Android-posted SMS or RCS events recorded in this server process yet.</p><time>-</time></article>';
  const outboundRows = outbound.length
    ? outbound.map((item) => `<tr><td>${escapeHtml(item.to_number || "-")}</td><td>${escapeHtml(item.state || "queued")}</td><td>${escapeHtml(item.content_visibility || "redacted")}</td><td>${escapeHtml(formatIsoShort(item.updated_at || item.claimed_at || item.requested_at))}</td></tr>`).join("")
    : '<tr><td colspan="4">No outbound SMS items recorded yet.</td></tr>';
  const basestationMarkup = basestationEvents.length
    ? basestationEvents.slice().reverse().map((event) => `<div class="thread-item"><div><strong>${escapeHtml((event.network || "sms").toUpperCase())} ${escapeHtml(event.status || event.event_type || "event")}</strong><p>${escapeHtml(event.summary || "")}</p></div><span>${escapeHtml(formatIsoShort(event.timestamp))}</span></div>`).join("")
    : '<div class="thread-item"><div><strong>No basestation SMS events</strong><p>No SMS or RCS events have been recorded by the basestation event store in this process yet.</p></div><span>-</span></div>';
  return {
    eyebrow: "SMS Gateway",
    title: "Android SMS gateway operations",
    intro: "This panel is the authoritative place to test the Android SMS edge. It shows raw inbound posts, outbound queue state, and the basestation actions taken for SMS and RCS traffic.",
    actions: `<button class="button button-secondary" type="button" id="refreshSmsGatewayButton">Refresh SMS gateway</button>${liveState.smsRefreshError ? `<span role="alert">${escapeHtml(liveState.smsRefreshError)}</span>` : ""}`,
    bodyClass: "workspace-stack",
    body: `<section class="stats-band panel"><div class="stat-block"><span class="detail-label">Gateway</span><strong>${escapeHtml(gateway.gateway_id || "-")}</strong></div><div class="stat-block"><span class="detail-label">Gateway Status</span><strong>${escapeHtml(statusText)}</strong></div><div class="stat-block"><span class="detail-label">Phone Link</span><strong>${escapeHtml(phoneLinkText)}</strong></div><div class="stat-block"><span class="detail-label">Last Android Seen</span><strong>${escapeHtml(formatRelativeTime(gateway.last_android_seen_at))}</strong></div></section><section class="dual-panels"><section class="panel"><div class="panel-head"><h3>Phone Link And Inbound</h3><span class="panel-meta">live state</span></div><div class="detail-grid detail-grid-wide">${metricCard("Link Status", phoneLinkText)}${metricCard("Gateway State", statusText)}${metricCard("Inbound Seen", String(liveState.smsGateway.inbound_count || 0))}${metricCard("Outbound Pending", String(pendingOutbound))}${metricCard("Last Link Check", formatRelativeTime(gateway.last_link_status_at))}${metricCard("Last Inbound", formatRelativeTime(gateway.last_inbound_received_at))}</div><div class="panel-head"><h3>Raw Inbound From Phone</h3><span class="panel-meta">${escapeHtml(String(inbound.length))} recent</span></div>${inboundMarkup}</section><section class="panel panel-form"><div class="panel-head"><h3>Send Test SMS</h3><span class="panel-meta">queue outbound</span></div><form id="smsSendForm" class="form-grid compact-form"><label for="smsToNumber">To number</label><input id="smsToNumber" type="text" placeholder="+15551234567"><label for="smsBody">Message</label><textarea id="smsBody" rows="4" placeholder="Write an outbound SMS test message"></textarea>${gatewayComposerStatusMarkup(liveState.sendState.sms)}<div class="composer-actions"><button class="button button-secondary" type="button" id="reloadSmsGatewayButton">Reload</button><button class="button" type="submit" ${!liveState.sendState.sms?.pending ? "" : "disabled"}>${liveState.sendState.sms?.pending ? "Queueing..." : "Queue SMS"}</button></div></form></section></section><section class="dual-panels"><section class="panel"><div class="panel-head"><h3>Outbound Queue</h3><span class="panel-meta">${escapeHtml(String(outbound.length))} recent</span></div><div class="table-card"><table class="data-table"><thead><tr><th>To</th><th>State</th><th>Content</th><th>Updated</th></tr></thead><tbody>${outboundRows}</tbody></table></div></section><section class="panel"><div class="panel-head"><h3>Basestation SMS Events</h3><span class="panel-meta">${escapeHtml(String(basestationEvents.length))} recent</span></div>${basestationMarkup}</section></section>`,
    inspectorPrimary: { title: "Gateway Status", meta: gateway.transport || "sms", content: `<dl class="inspector-list"><div><dt>Display Name</dt><dd>${escapeHtml(gateway.display_name || "-")}</dd></div><div><dt>Status</dt><dd>${escapeHtml(statusText)}</dd></div><div><dt>Phone Link</dt><dd>${escapeHtml(phoneLinkText)}</dd></div><div><dt>Queued</dt><dd>${escapeHtml(String(gateway.queued_outbound || 0))}</dd></div><div><dt>Claimed</dt><dd>${escapeHtml(String(gateway.claimed_outbound || 0))}</dd></div><div><dt>Sent</dt><dd>${escapeHtml(String(gateway.sent_outbound || 0))}</dd></div><div><dt>Failed</dt><dd>${escapeHtml(String(gateway.failed_outbound || 0))}</dd></div></dl>` },
    inspectorSecondary: { title: "Test Guidance", meta: "SMS", content: '<ul class="next-list"><li>A phone-posted SMS should appear first under Raw Inbound From Phone.</li><li>The basestation should then record an SMS or RCS event after classification.</li><li>Presence-only `EHN:` tests should usually show raw inbound plus outbound queue activity.</li></ul>' },
  };
}

/*
function buildBasestationScreenLegacy() {
  if (!liveState.apiAvailable && !liveState.directory) return fallbackScreenContent.basestation;
  const runtime = liveState.runtime || {};
  const directory = liveState.directory || buildLocalPreviewDirectoryState();
  const meshGateway = liveState.meshcoreGateway || {};
  const smsGateway = liveState.smsGateway || {};
  const deliveryQueue = liveState.deliveryQueue || { messages: [], route_counts: {}, state_counts: {}, message_count: 0, claimed_message_count: 0, ready_message_count: 0 };
  const logs = Array.isArray(liveState.logs?.lines) ? liveState.logs.lines : (Array.isArray(liveState.logs?.entries) ? liveState.logs.entries : []);
  const logText = logs.slice(0, 20).map((entry) => {
    if (typeof entry === "string") return entry;
    return `${formatIsoShort(entry.timestamp || entry.event_utc)} ${entry.level || "info"} ${entry.message || entry.text || ""}`.trim();
  }).join("\n");
  const routeSummary = Object.entries(deliveryQueue.route_counts || {}).map(([name, count]) => `${name}: ${count}`).join(" · ") || "No delivery routes recorded";
  const stateSummary = Object.entries(deliveryQueue.state_counts || {}).map(([name, count]) => `${name}: ${count}`).join(" · ") || "No delivery states recorded";
  const queueRows = Array.isArray(deliveryQueue.messages) ? deliveryQueue.messages : [];
  const queueMarkup = queueRows.length
    ? `<div class="table-card"><table class="data-table"><thead><tr><th>Target</th><th>Route</th><th>State</th><th>Endpoint</th><th>Updated</th></tr></thead><tbody>${queueRows.map((item) => `<tr><td>${escapeHtml(item.target_user_id || "-")}</td><td>${escapeHtml(item.selected_route || item.target_endpoint_network || "unassigned")}</td><td>${escapeHtml(item.delivery_state || "unknown")}</td><td>${escapeHtml(deliveryEndpointStatusText(item))}</td><td>${escapeHtml(formatIsoShort(item.updated_at || item.created_at))}</td></tr>`).join("")}</tbody></table></div>`
    : '<div class="search-pill">No delivery records are available in this station view.</div>';
  return {
    eyebrow: "Basestation",
    title: "Basestation status and management",
    intro: "This panel owns station-level management: link state, directory storage, gateway registrations, review state, and logs.",
    actions: '<button class="button button-secondary" type="button" id="refreshBasestationButton">Refresh basestation</button>',
    bodyClass: "workspace-stack",
    body: `<section class="stats-band panel"><div class="stat-block"><span class="detail-label">Station</span><strong>${escapeHtml(directory.station_name || runtime.host?.hostname || "windows-basestation")}</strong></div><div class="stat-block"><span class="detail-label">Role</span><strong>${escapeHtml(directory.station_role || "field")}</strong></div><div class="stat-block"><span class="detail-label">Directory Users</span><strong>${escapeHtml(String(directory.user_count || 0))}</strong></div><div class="stat-block"><span class="detail-label">Queued Deliveries</span><strong>${escapeHtml(String(deliveryQueue.message_count || 0))}</strong></div></section><section class="summary-grid"><section class="panel"><div class="panel-head"><h3>Station And Link</h3><span class="panel-meta">live state</span></div><div class="detail-grid detail-grid-wide">${metricCard("Basestation", liveState.apiAvailable ? "Connected" : "Preview")}${metricCard("Session", runtime.service?.ActiveState || "unknown")}${metricCard("Link", runtime.service?.SubState || runtime.interface_mode || "unknown")}${metricCard("Mode", runtime.interface_mode || "-")}${metricCard("Platform", runtime.host?.platform || "-")}${metricCard("Storage Root", runtime.storage_root || "-")}</div></section><section class="panel"><div class="panel-head"><h3>Directory Storage And Review</h3><span class="panel-meta">authority state</span></div><div class="detail-grid detail-grid-wide">${metricCard("Directory Source", directory.source || "-")}${metricCard("Preview Mode", directory.is_preview ? "Yes" : "No")}${metricCard("Pending Review", directory.promotion_counts?.PENDING_AUTHORITY_REVIEW || 0)}${metricCard("Promoted", directory.promotion_counts?.PROMOTED || 0)}${metricCard("Local Records", Array.isArray(directory.users) ? directory.users.filter((entry) => entry?.user?.is_local_to_station === true || entry?.user?.is_local_to_station === "True").length : 0)}${metricCard("Directory Path", directory.database_path || "-")}</div></section><section class="panel"><div class="panel-head"><h3>Gateway Registrations</h3><span class="panel-meta">transport state</span></div><div class="detail-grid detail-grid-wide">${metricCard("MeshCore", meshcoreGatewayStatusText())}${metricCard("SMS", smsGatewayStatusText())}${metricCard("SMS Phone Link", smsGatewayPhoneLinkText())}${metricCard("SMS Pending", String((smsGateway.gateway?.queued_outbound || 0) + (smsGateway.gateway?.claimed_outbound || 0)))}${metricCard("Queued Ready", String(deliveryQueue.ready_message_count || 0))}${metricCard("Last Android Seen", formatRelativeTime(smsGateway.gateway?.last_android_seen_at))}</div></section><section class="panel"><div class="panel-head"><h3>Queued Delivery Overview</h3><span class="panel-meta">redacted</span></div><div class="detail-grid detail-grid-wide">${metricCard("Queue Rows", String(deliveryQueue.message_count || 0))}${metricCard("Claimed", String(deliveryQueue.claimed_message_count || 0))}${metricCard("Endpoint Ready", String(deliveryQueue.ready_message_count || 0))}${metricCard("Routes", routeSummary)}${metricCard("States", stateSummary)}${metricCard("Delivery DB", deliveryQueue.database_path || "-")}</div>${queueMarkup}</section><section class="panel"><div class="panel-head"><h3>Recent Logs</h3><span class="panel-meta">${logs.length} entries</span></div><div class="log-viewer"><pre>${escapeHtml(logText || "No log entries available.")}</pre></div></section></section>`,
    inspectorPrimary: { title: "Station Summary", meta: directory.station_role || "station", content: `<dl class="inspector-list"><div><dt>Station</dt><dd>${escapeHtml(directory.station_name || runtime.host?.hostname || "windows-basestation")}</dd></div><div><dt>Link</dt><dd>${escapeHtml(runtime.service?.SubState || runtime.interface_mode || "-")}</dd></div><div><dt>Directory</dt><dd>${escapeHtml(directory.source || "-")}</dd></div><div><dt>Delivery Records</dt><dd>${escapeHtml(String(deliveryQueue.message_count || 0))}</dd></div></dl>` },
    inspectorSecondary: { title: "Delivery State", meta: "Redacted", content: `<ul class="next-list"><li>${escapeHtml(routeSummary)}</li><li>${escapeHtml(stateSummary)}</li><li>Endpoint status here only means an address was captured for routing, not that the user is connected or currently reachable.</li></ul>` },
  };
}

*/

function buildNodeScreen() {
  if (!liveState.apiAvailable || !liveState.node) return fallbackScreenContent.node;
  const prefs = liveState.node.prefs || {};
  const txPowerDbm = valueOrDefault(prefs.tx_power_dbm, valueOrDefault(prefs.tx_power, ""));
  return {
    eyebrow: "Node",
    title: "Device status and configuration",
    intro: "Node facts are projected from the MeshCore gateway snapshot.",
    actions: '<button class="button button-secondary" type="button" id="refreshNodeButton">Refresh</button>',
    bodyClass: "workspace-body",
    body: `<section class="stats-band panel"><div class="stat-block"><span class="detail-label">Name</span><strong>${escapeHtml(prefs.node_name || prefs.node_long_name || "-")}</strong></div><div class="stat-block"><span class="detail-label">Mode</span><strong>${escapeHtml(liveState.runtime?.interface_mode || "gateway-link")}</strong></div><div class="stat-block"><span class="detail-label">GPS</span><strong>${escapeHtml(describeGpsMode(prefs))}</strong></div><div class="stat-block"><span class="detail-label">Advert</span><strong>${escapeHtml(describeAdvertPolicy(prefs.advert_loc_policy || prefs.advert_loc_poli))}</strong></div></section><section class="dual-panels"><section class="panel"><div class="panel-head"><h3>Radio</h3><span class="panel-meta">projection</span></div><div class="detail-grid detail-grid-wide">${metricCard("Frequency", prefs.freq_mhz ? `${prefs.freq_mhz} MHz` : "-")}${metricCard("Bandwidth", prefs.bw_khz ? `${prefs.bw_khz} kHz` : "-")}${metricCard("SF", valueOrDefault(prefs.sf, "-"))}${metricCard("CR", valueOrDefault(prefs.cr, "-"))}</div></section><section class="panel panel-form"><div class="panel-head"><h3>Write TX Power</h3><span class="panel-meta">live</span></div><form id="nodeTxPowerForm" class="form-grid compact-form"><label>TX Power (dBm)<input id="nodeTxPowerInput" type="number" value="${escapeHtml(String(txPowerDbm))}"></label>${nodeWriteStatusMarkup()}<div class="form-actions"><button class="button" type="submit">Save TX Power</button></div></form></section></section>`,
    inspectorPrimary: { title: "Node Info", meta: "Live", content: `<dl class="inspector-list"><div><dt>Node ID</dt><dd>${escapeHtml(String(liveState.node.node_id || "-"))}</dd></div><div><dt>Channels</dt><dd>${escapeHtml(String((liveState.node.channels || []).filter((channel) => !channel.is_empty).length))}</dd></div></dl>` },
    inspectorSecondary: { title: "Prefs", meta: "Current", content: `<ul class="next-list"><li>Default scope: ${escapeHtml(prefs.default_scope_name || "-")}</li><li>BLE pin: ${escapeHtml(String(valueOrDefault(prefs.ble_pin, "-")))}</li></ul>` },
  };
}

function renderHardwarePanel() {
  const hardware = liveState.hardware;
  const state = document.getElementById("hardwareStatus");
  const readings = document.getElementById("hardwareReadings");
  const freshness = document.getElementById("hardwareFreshness");
  if (!state || !readings || !freshness) return;
  const labels = { healthy: "Live", degraded: "Sensor error", stale: "Stale", unavailable: "Unavailable" };
  state.textContent = labels[hardware?.status] || "Unavailable";
  state.title = hardware?.error || "";
  const rows = Array.isArray(hardware?.measurements) ? hardware.measurements : [];
  readings.innerHTML = rows.map((reading) => {
    const valid = reading.valid === true && typeof reading.value === "number" && Number.isFinite(reading.value);
    const unit = reading.unit === "C" ? "\u00b0C" : reading.unit;
    const value = valid ? `${reading.value.toFixed(reading.unit === "V" ? 3 : 1)} ${unit}` : "Unavailable";
    return `<div><dt>${escapeHtml(reading.label)}</dt><dd title="${escapeHtml(reading.error || "")}">${escapeHtml(value)}</dd></div>`;
  }).join("");
  freshness.textContent = hardware?.sampled_at
    ? `Sample ${formatRelativeTime(hardware.sampled_at)}; interval ${hardware.interval_seconds}s`
    : hardware?.error || "Sampler not available";
}

async function refreshHardware() {
  if (liveState.hardwareRefreshPending) return;
  liveState.hardwareRefreshPending = true;
  try {
    liveState.hardware = await fetchJson("/api/hardware", { signal: AbortSignal.timeout(5000) });
  } catch (error) {
    liveState.hardware = { status: "unavailable", error: "Sensor status unavailable", measurements: [] };
  } finally {
    liveState.hardwareRefreshPending = false;
    renderHardwarePanel();
  }
}

async function refreshBasestationScreen() {
  liveState.basestationRefreshPending = true;
  if (liveState.activeScreen === "basestation") {
    renderScreen("basestation");
  }
  try {
    await Promise.all([loadLiveState(), refreshHardware(), refreshAprsRfGateway()]);
  } finally {
    liveState.basestationRefreshPending = false;
    if (liveState.activeScreen === "basestation") {
      renderScreen("basestation");
    }
  }
}

function buildDiagnosticsScreen() {
  if (!liveState.apiAvailable || !liveState.runtime || !liveState.device) return fallbackScreenContent.diagnostics;
  const runtime = liveState.runtime;
  const status = runtime.status || {};
  const parsed = status.parsed || {};
  const device = liveState.device;
  const logs = Array.isArray(liveState.logs?.lines) ? liveState.logs.lines : (Array.isArray(liveState.logs?.entries) ? liveState.logs.entries : []);
  const logText = logs.slice(0, 20).map((entry) => {
    if (typeof entry === "string") return entry;
    return `${formatIsoShort(entry.timestamp || entry.event_utc)} ${entry.level || "info"} ${entry.message || entry.text || ""}`.trim();
  }).join("\n");
  return {
    eyebrow: "Diagnostics",
    title: "Device and gateway diagnostics",
    intro: "This screen surfaces runtime and device status without inventing transport state that the gateway does not expose.",
    actions: '<button class="button button-secondary" type="button" id="refreshDeviceButton">Refresh status</button>',
    bodyClass: "workspace-stack",
    body: `<section class="stats-band panel"><div class="stat-block"><span class="detail-label">Service</span><strong>${escapeHtml(runtime.service?.ActiveState || "unknown")}</strong></div><div class="stat-block"><span class="detail-label">SubState</span><strong>${escapeHtml(runtime.service?.SubState || "unknown")}</strong></div><div class="stat-block"><span class="detail-label">Interface</span><strong>${escapeHtml(runtime.interface_mode || "-")}</strong></div><div class="stat-block"><span class="detail-label">Bridge Ready</span><strong>${parsed.bridge_ready === true ? "yes" : "no"}</strong></div></section><section class="dual-panels"><section class="panel"><div class="panel-head"><h3>Runtime Status</h3><span class="panel-meta">live</span></div><div class="detail-grid detail-grid-wide">${metricCard("Host", runtime.host?.hostname || "-")}${metricCard("Platform", runtime.host?.platform || "-")}${metricCard("Transport Path", device.runtime?.endpoint || parsed.link_endpoint || status.path || "-")}${metricCard("Contract", device.runtime?.contract_version || "-")}</div></section><section class="panel"><div class="panel-head"><h3>Log Tail</h3><span class="panel-meta">${logs.length} entries</span></div><div class="log-viewer"><pre>${escapeHtml(logText || "No log entries available.")}</pre></div></section></section>`,
    inspectorPrimary: { title: "Live Device Surface", meta: "Windows", content: '<dl class="inspector-list"><div><dt>Available now</dt><dd>Gateway snapshot, observed nodes, inbound events, outbound status, and device metrics when exposed.</dd></div></dl>' },
    inspectorSecondary: { title: "Architecture", meta: "Persistent link", content: '<ul class="next-list"><li>Windows remains the UI host.</li><li>The gateway contributes transport-facing helper data only.</li></ul>' },
  };
}

function getScreenContent(screenName) {
  if (screenName === "directory") return buildDirectoryScreen();
  if (screenName === "messages") return buildMessagesScreen();
  if (screenName === "meshcoreGateway") return buildMeshcoreGatewayScreen();
  if (screenName === "meshtasticGateway") return buildMeshtasticGatewayScreen();
  if (screenName === "aprsGateway") return buildAprsGatewayScreen();
  if (screenName === "smsGateway") return buildSmsGatewayScreen();
  if (screenName === "basestation") return buildBasestationScreen();
  if (screenName === "node") return buildNodeScreen();
  if (screenName === "diagnostics") return buildDiagnosticsScreen();
  return fallbackScreenContent[screenName] || fallbackScreenContent.directory;
}

async function fetchJson(path, options = {}) {
  const response = await fetch(path, { cache: "no-store", ...options });
  const payload = await response.json().catch(() => ({}));
  if (!response.ok) {
    const message = payload.error || payload.message || `${path} returned ${response.status}`;
    throw new Error(message);
  }
  return payload;
}

async function sendDirectedPrivateMessage(recipientPublicKey, text) {
  return fetchJson("/api/messages/directed-private", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ recipient_public_key: recipientPublicKey, text }),
  });
}

async function sendMeshcorePrivateChannelMessage(channelIndex, channelName, text) {
  return fetchJson("/api/gateways/meshcore/private-channel-send", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ channel_index: Number(channelIndex), channel_name: channelName, text }),
  });
}

async function sendMeshtasticGroupMessage(text) {
  return fetchJson("/api/gateways/meshtastic/group-send", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ text }),
  });
}

async function sendMeshtasticDirectMessage(targetUserId, text) {
  return fetchJson("/api/gateways/meshtastic/direct-send", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ target_user_id: targetUserId, text }),
  });
}

async function publishMeshtasticTelemetry() {
  return fetchJson("/api/gateways/meshtastic/telemetry", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: "{}",
  });
}

async function sendSmsGatewayMessage(toNumber, body) {
  return fetchJson("/api/gateways/sms/send", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ to_number: toNumber, body }),
  });
}

async function refreshSmsGateway() {
  try {
    liveState.smsGateway = await fetchJson("/api/gateways/sms");
    liveState.smsRefreshError = null;
  } catch (error) {
    liveState.smsRefreshError = error && error.message ? error.message : String(error);
  }
  if (liveState.activeScreen === "smsGateway") renderScreen("smsGateway");
}

async function refreshAprsRfGateway() {
  if (liveState.aprsRfRefreshPending) return;
  liveState.aprsRfRefreshPending = true;
  const routingRevision = liveState.aprsRoutingState.revision;
  try {
    const response = await fetchJson("/api/gateways/aprs-rf");
    if (routingRevision !== liveState.aprsRoutingState.revision && liveState.aprsRfGateway) {
      response.ehn_routing_enabled = liveState.aprsRfGateway.ehn_routing_enabled;
    }
    liveState.aprsRfGateway = response;
    liveState.aprsRfRefreshError = null;
  } catch (error) {
    liveState.aprsRfRefreshError = error && error.message ? error.message : String(error);
  } finally {
    liveState.aprsRfRefreshPending = false;
  }
  updateRailSummary();
  if (liveState.activeScreen === "aprsGateway") renderScreen("aprsGateway");
}

async function refreshAprsDirectory() {
  const revision = directoryRevision;
  try {
    const directory = await fetchJson("/api/directory");
    if (!Array.isArray(directory?.users) || directory.is_preview !== false) {
      throw new Error("The Basestation did not return a live EHN directory.");
    }
    if (revision !== directoryRevision) return;
    liveState.directory = directory;
    liveState.directoryRefreshError = null;
  } catch (error) {
    if (revision === directoryRevision) liveState.directoryRefreshError = error && error.message ? error.message : String(error);
  }
}

async function refreshMeshtasticGateway() {
  if (liveState.meshtasticRefreshPending) return;
  liveState.meshtasticRefreshPending = true;
  try {
    const includeRecipients = !liveState.meshtasticRecipientsLoaded;
    const requests = [fetchJson("/api/gateways/meshtastic")];
    if (includeRecipients) requests.push(fetchJson("/api/gateways/meshtastic/recipients"));
    const results = await Promise.allSettled(requests);
    const gatewayResult = results[0];
    liveState.meshtasticGateway = settledValue(gatewayResult) || liveState.meshtasticGateway;
    let recipientsError = null;
    if (includeRecipients) {
      const recipientsResult = results[1];
      const recipientsPayload = settledValue(recipientsResult);
      liveState.meshtasticRecipientsLoaded = true;
      if (recipientsPayload && Array.isArray(recipientsPayload.recipients)) {
        liveState.meshtasticRecipients = recipientsPayload.recipients;
        liveState.meshtasticDirectoryPeers = Array.isArray(recipientsPayload.directory_peers)
          ? recipientsPayload.directory_peers
          : recipientsPayload.recipients;
        if (!liveState.meshtasticRecipients.some((recipient) => recipient.user_id === liveState.meshtasticRecipientUserId)) {
          liveState.meshtasticRecipientUserId = liveState.meshtasticRecipients[0]?.user_id || "";
        }
      }
      recipientsError = settledReason(recipientsResult, "/api/gateways/meshtastic/recipients");
    }
    liveState.meshtasticRefreshError = settledReason(gatewayResult, "/api/gateways/meshtastic") || recipientsError;
  } catch (error) {
    liveState.meshtasticRefreshError = error && error.message ? error.message : String(error);
  } finally {
    liveState.meshtasticRefreshPending = false;
  }
  updateRailSummary();
  if (liveState.activeScreen === "meshtasticGateway") {
    if (document.getElementById("meshtasticSendForm")) updateMeshtasticGatewayPanel();
    else renderScreen("meshtasticGateway");
  }
}

function updateMeshtasticGatewayPanel() {
  const form = document.getElementById("meshtasticSendForm");
  if (!form) return;
  const screen = buildMeshtasticGatewayScreen();
  const nextPanel = document.createElement("div");
  nextPanel.innerHTML = screen.body;
  appendMeshtasticDetailSections(nextPanel);

  const currentStats = document.querySelector("#workspaceBody .stats-band");
  const nextStats = nextPanel.querySelector(".stats-band");
  if (currentStats && nextStats) {
    currentStats.querySelectorAll(".stat-block").forEach((block, index) => {
      const nextBlock = nextStats.querySelectorAll(".stat-block")[index];
      const currentValue = block.querySelector("strong");
      const nextValue = nextBlock?.querySelector("strong");
      if (currentValue && nextValue) currentValue.textContent = nextValue.textContent;
    });
  }
  const currentTimeline = document.querySelector("#workspaceBody .dual-panels .timeline");
  const nextTimeline = nextPanel.querySelector(".dual-panels .timeline");
  if (currentTimeline && nextTimeline) {
    const scrollTop = currentTimeline.scrollTop;
    currentTimeline.id = "meshtasticActivity";
    currentTimeline.innerHTML = nextTimeline.innerHTML;
    currentTimeline.scrollTop = scrollTop;
    sizeMeshtasticActivity(currentTimeline);
  }
  for (const sectionId of ["meshtasticDirectoryPeers", "meshtasticObservedNodes", "meshtasticRuntimeDetails", "meshtasticChannels", "meshtasticLogTail", "meshtasticTelemetryPanel"]) {
    const currentSection = document.getElementById(sectionId);
    const nextSection = nextPanel.querySelector(`#${sectionId}`);
    if (currentSection && nextSection) currentSection.innerHTML = nextSection.innerHTML;
  }

  const currentTextarea = form.querySelector("textarea");
  const nextTextarea = nextPanel.querySelector("textarea");
  if (currentTextarea && nextTextarea) {
    currentTextarea.disabled = nextTextarea.disabled;
    currentTextarea.value = liveState.meshtasticComposer.body || "";
  }
  const currentMode = form.querySelector("#meshtasticSendMode");
  const nextMode = nextPanel.querySelector("#meshtasticSendMode");
  if (currentMode && nextMode) currentMode.disabled = nextMode.disabled;
  const currentRecipient = form.querySelector("#meshtasticRecipient");
  const nextRecipient = nextPanel.querySelector("#meshtasticRecipient");
  if (currentRecipient && nextRecipient) currentRecipient.disabled = nextRecipient.disabled;
  const currentButton = form.querySelector("button[type='submit']");
  const nextButton = nextPanel.querySelector("#meshtasticSendForm button[type='submit']");
  if (currentButton && nextButton) {
    currentButton.disabled = nextButton.disabled;
    currentButton.textContent = nextButton.textContent;
  }
  const currentStatus = form.querySelector(".form-status");
  const nextStatus = nextPanel.querySelector(".form-status");
  if (currentStatus && nextStatus) currentStatus.replaceWith(nextStatus.cloneNode(true));
  else if (currentStatus && !nextStatus) currentStatus.remove();
  else if (!currentStatus && nextStatus) form.insertBefore(nextStatus.cloneNode(true), form.querySelector(".composer-actions"));
  attachMeshtasticTelemetryHandler();
}

function attachMeshtasticTelemetryHandler() {
  const button = document.getElementById("publishMeshtasticTelemetryButton");
  if (!button || button.dataset.handlerAttached === "true") return;
  button.dataset.handlerAttached = "true";
  button.addEventListener("click", async () => {
    const channelIndex = liveState.meshtasticGateway?.telemetry?.channel_index;
    if (!Number.isInteger(channelIndex) || liveState.meshtasticGateway?.telemetry?.enabled !== true) return;
    if (!window.confirm(`Broadcast the current station sensor readings on Meshtastic channel ${channelIndex}?`)) return;
    liveState.meshtasticTelemetryState = { pending: true, level: "info", message: "Publishing current sensor snapshot…" };
    updateMeshtasticGatewayPanel();
    try {
      const result = await publishMeshtasticTelemetry();
      liveState.meshtasticTelemetryState = {
        pending: false,
        level: result.accepted ? "success" : "error",
        message: `${result.status || "unknown"}: ${result.detail || "RF receipt is not confirmed."}`,
      };
      await refreshMeshtasticGateway();
    } catch (error) {
      liveState.meshtasticTelemetryState = {
        pending: false,
        level: "error",
        message: error && error.message ? error.message : String(error),
      };
      updateMeshtasticGatewayPanel();
    }
  });
}

async function setNodeTxPower(txPowerDbm) {
  return fetchJson("/api/node/tx-power", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ tx_power_dbm: txPowerDbm }),
  });
}

async function saveDirectoryUser(payload) {
  return fetchJson("/api/directory/user", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
}

async function deleteDirectoryUser(userId) {
  const encodedUserId = encodeURIComponent(userId);
  let response = await fetch(`/api/directory/user/${encodedUserId}/delete`, {
    method: "POST",
    cache: "no-store",
  });
  if (response.status === 404 || response.status === 405) {
    response = await fetch(`/api/directory/user/${encodedUserId}`, {
      method: "DELETE",
      cache: "no-store",
    });
  }
  const payload = await response.json().catch(() => ({}));
  if (!response.ok) {
    throw new Error(payload.error || payload.message || `Delete failed with ${response.status}`);
  }
  return payload;
}

async function controlBasestationProcess(processId, action) {
  return fetchJson("/api/basestation/process-control", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ process_id: processId, action }),
  });
}

function scrollDirectoryEditorIntoView() {
  const form = document.getElementById("directoryEditorForm");
  if (!form) return;
  form.scrollIntoView({ behavior: "auto", block: "start" });
  const firstInput = form.querySelector("input, select, textarea");
  if (firstInput instanceof HTMLElement) firstInput.focus();
}

function meshcoreGatewayTxAllowed() {
  return liveState.meshcoreGateway?.runtime?.gateway_tx_allowed === true;
}

function meshcoreGatewayConnected() {
  return liveState.meshcoreGateway?.connected === true;
}

function meshcoreGatewayStatusText() {
  if (!liveState.meshcoreGateway) return "unknown";
  if (!meshcoreGatewayConnected()) return liveState.meshcoreGateway?.status || "disconnected";
  if (!meshcoreGatewayTxAllowed()) return "connected, writes disabled";
  return liveState.meshcoreGateway?.status || "connected";
}

function meshtasticRailStatusText() {
  if (liveState.meshtasticRefreshError) return "unavailable";
  const response = liveState.meshtasticGateway || {};
  if (response.available === false) return "not enabled";
  if (!response.available) return "checking";
  const gateway = response.gateway || {};
  return gateway.connected ? "connected" : gateway.status || "disconnected";
}

function aprsRfRailStatusText() {
  if (liveState.aprsRfRefreshError) return "unavailable";
  const gateway = liveState.aprsRfGateway;
  if (!gateway) return "checking";
  if (!gateway.enabled) return "disabled";
  if (!gateway.connected) return gateway.status || "disconnected";
  return `connected · ${Number(gateway.packet_count || 0)} packets`;
}

function smsGatewayPhoneLinkText() {
  const gateway = liveState.smsGateway?.gateway || {};
  let state = gateway.phone_link_state;
  if (!state) {
    const lastSeen = gateway.last_android_seen_at ? new Date(gateway.last_android_seen_at) : null;
    if (!lastSeen || Number.isNaN(lastSeen.getTime())) {
      state = "never_seen";
    } else {
      const diffSeconds = Math.max(0, Math.round((Date.now() - lastSeen.getTime()) / 1000));
      if (diffSeconds <= 90) state = "connected";
      else if (diffSeconds <= 300) state = "stale";
      else state = "offline";
    }
  }
  if (state === "connected") return "connected";
  if (state === "stale") return "stale";
  if (state === "offline") return "offline";
  if (state === "never_seen") return "not seen yet";
  return gateway.last_android_seen_at ? "seen" : "unknown";
}

function smsGatewayStatusText() {
  if (liveState.smsRefreshError) return "unavailable";
  const gateway = liveState.smsGateway?.gateway || {};
  let status = gateway.status;
  if (!status || status === "idle") {
    const phoneLinkText = smsGatewayPhoneLinkText();
    const queued = Number(gateway.queued_outbound || 0);
    const claimed = Number(gateway.claimed_outbound || 0);
    const failed = Number(gateway.failed_outbound || 0);
    if (phoneLinkText === "not seen yet") status = queued > 0 ? "waiting_for_phone" : "idle";
    else if ((phoneLinkText === "stale" || phoneLinkText === "offline") && queued > 0) status = "queue_waiting_for_phone";
    else if (phoneLinkText === "stale" || phoneLinkText === "offline") status = "phone_stale";
    else if (claimed > 0) status = "phone_sending";
    else if (queued > 0) status = "queue_pending";
    else if (failed > 0) status = "delivery_failed";
    else if (phoneLinkText === "connected") status = "connected_idle";
  }
  if (status === "waiting_for_phone") return "waiting for phone";
  if (status === "queue_waiting_for_phone") return "queued, waiting for phone";
  if (status === "phone_stale") return "phone stale";
  if (status === "phone_sending") return "phone sending";
  if (status === "queue_pending") return "queue pending";
  if (status === "delivery_failed") return "delivery failed";
  if (status === "connected_idle") return "connected idle";
  return status === "idle" ? "idle" : (status || (liveState.smsGateway?.available ? "ready" : "unknown"));
}

function updateEventStrip() {
  const sourceChip = document.getElementById("eventSourceChip");
  const sessionChip = document.getElementById("eventSessionChip");
  const unreadChip = document.getElementById("eventUnreadChip");
  const syncChip = document.getElementById("eventSyncChip");
  const modeChip = document.getElementById("eventModeChip");
  const processChip = document.getElementById("eventProcessChip");
  const warningChip = document.getElementById("eventWarningChip");
  if (!sourceChip || !sessionChip || !unreadChip || !syncChip || !modeChip || !processChip || !warningChip) return;
  if (!liveState.apiAvailable) {
    sourceChip.textContent = "Preview data";
    sessionChip.textContent = "Session: preview only";
    unreadChip.textContent = "Messages: mock";
    syncChip.textContent = "Last refresh: unavailable";
    modeChip.textContent = "Mode: preview";
    processChip.textContent = "Process: unknown";
    warningChip.textContent = liveState.lastError || "Windows workbench not connected yet";
    return;
  }
  const identity = liveState.workbenchIdentity || {};
  sourceChip.textContent = "Live Windows link";
  sessionChip.textContent = `Session: ${liveState.runtime?.service?.ActiveState || "unknown"}`;
  unreadChip.textContent = `Messages: ${liveState.messages?.message_count || 0}`;
  syncChip.textContent = `Last refresh: ${formatRelativeTime(liveState.lastLoadedAt)}`;
  modeChip.textContent = `Mode: ${liveState.runtime?.interface_mode || "unknown"}`;
  processChip.textContent = `Process: PID ${identity.pid || "?"} @${identity.listen_port || "?"} ${identity.station_role || "unknown"} ${shortModuleName(identity.module_path)}`;
  if (!messageSendAllowed() && liveState.activeScreen === "directory") {
    warningChip.textContent = "Gateway projection is read-only; directory records remain editable";
    return;
  }
  if (meshcoreGatewayConnected() && !meshcoreGatewayTxAllowed()) {
    warningChip.textContent = "Mesh gateway connected, writes disabled";
    return;
  }
  warningChip.textContent = messageSendAllowed() ? "Gateway transmit enabled" : "Gateway panels control transport-specific send";
}

function updateRailSummary() {
  const statusPill = document.getElementById("railStatusPill");
  const basestation = document.getElementById("railBasestationStatus");
  const link = document.getElementById("railLinkStatus");
  const directory = document.getElementById("railDirectoryStatus");
  const mainDb = document.getElementById("railMainDbStatus");
  const meshcore = document.getElementById("railMeshcoreStatus");
  const meshtastic = document.getElementById("railMeshtasticStatus");
  const aprsRf = document.getElementById("railAprsRfStatus");
  const sms = document.getElementById("railSmsStatus");
  if (!statusPill || !basestation || !link || !directory || !mainDb || !meshcore || !meshtastic || !aprsRf || !sms) return;
  if (!liveState.apiAvailable) {
    statusPill.textContent = "Preview only";
    basestation.textContent = "Offline preview";
    link.textContent = "Unavailable";
    directory.textContent = "Preview cache";
    mainDb.textContent = liveState.directory?.database_path || "Not connected";
    meshcore.textContent = "Unknown";
    meshtastic.textContent = "Unknown";
    aprsRf.textContent = aprsRfRailStatusText();
    sms.textContent = "Unknown";
    return;
  }
  statusPill.textContent = liveState.runtime?.service?.active ? "Live linked" : "Degraded";
  basestation.textContent = liveState.runtime?.host?.hostname || liveState.directory?.station_name || "Windows basestation";
  link.textContent = liveState.runtime?.service?.SubState || liveState.runtime?.interface_mode || "unknown";
  directory.textContent = `${liveState.directory?.user_count || 0} users · ${liveState.directory?.source || "unknown source"}`;
  mainDb.textContent = liveState.directory?.database_path || "Not reported";
  meshcore.textContent = meshcoreGatewayStatusText();
  meshtastic.textContent = meshtasticRailStatusText();
  aprsRf.textContent = aprsRfRailStatusText();
  sms.textContent = smsGatewayStatusText();
}

function renderRailDetails(screen) {
  const container = document.getElementById("railDetailStack");
  if (!container || !screen) return;
  container.innerHTML = [screen.inspectorPrimary, screen.inspectorSecondary]
    .filter(Boolean)
    .map((config) => `<section class="inspector-panel"><div class="panel-head"><h3>${escapeHtml(config.title)}</h3>${config.meta ? `<span class="panel-meta">${escapeHtml(config.meta)}</span>` : ""}</div>${config.content}</section>`)
    .join("");
}

function attachScreenHandlers(screenName) {
  if (screenName === "directory" && liveState.directoryUi.formMode === "aprs") {
    document.getElementById("backFromAprsSettingsButton").addEventListener("click", () => {
      liveState.directoryUi.formMode = "view";
      renderScreen("directory");
    });
    const preview = document.getElementById("aprsUserSettingsPreview");
    if (preview) {
      const userId = liveState.directoryUi.selectedUserId;
      const draft = getAprsSettingsPreviewDraft(userId);
      if (draft.pending) preview.querySelectorAll("input,textarea,select,button").forEach((field) => { field.disabled = true; });
      document.getElementById("discardAprsSettingsButton").addEventListener("click", async () => {
        await refreshAprsDirectory();
        if (liveState.directoryRefreshError) {
          draft.status = `Reload failed: ${liveState.directoryRefreshError}`;
          draft.level = "error";
        } else {
          delete liveState.aprsSettingsPreviewDrafts[userId];
        }
        if (liveState.activeScreen === "directory" && liveState.directoryUi.formMode === "aprs" && liveState.directoryUi.selectedUserId === userId) renderDirectoryAprsEditor();
      });
      document.getElementById("saveAprsSettingsButton").addEventListener("click", async () => {
        if (draft.pending) return;
        const invalid = Array.from(preview.querySelectorAll("input,textarea,select")).find((field) => !field.checkValidity());
        if (invalid) {
          invalid.reportValidity();
          return;
        }
        const payload = aprsSettingsSavePayload(draft);
        draft.pending = true;
        draft.status = "Saving APRS settings...";
        draft.level = "info";
        renderDirectoryAprsEditor();
        try {
          const result = await fetchJson("/api/directory/aprs-settings", {
            method: "POST", headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ user_id: userId, settings: payload }),
          });
          if (!result.ok || result.entry?.user?.user_id !== userId || !result.entry?.profile?.aprs) {
            throw new Error("The server did not confirm saved APRS settings.");
          }
          upsertDirectoryEntry(result.entry);
          const saved = result.entry.profile.aprs;
          draft.messages = JSON.parse(JSON.stringify(saved.messages));
          draft.positions = JSON.parse(JSON.stringify(saved.positions));
          draft.revision = saved.revision;
          draft.status = result.message;
          draft.level = "success";
        } catch (error) {
          draft.status = error && error.message ? error.message : String(error);
          draft.level = "error";
        } finally {
          draft.pending = false;
        }
        if (liveState.activeScreen === "directory" && liveState.directoryUi.formMode === "aprs" && liveState.directoryUi.selectedUserId === userId) renderDirectoryAprsEditor();
      });
      preview.querySelectorAll("[data-aprs-preview-field]").forEach((field) => {
        const update = () => {
          const [kind, index, name] = field.getAttribute("data-aprs-preview-field").split(":");
          draft[kind][Number(index)][name] = field.value;
          if (name === "type" || name === "baseline") renderDirectoryAprsEditor();
        };
        field.addEventListener(field.tagName === "SELECT" ? "change" : "input", update);
      });
      preview.querySelectorAll("[data-aprs-preview-add]").forEach((button) => {
        button.addEventListener("click", () => {
          draft[button.getAttribute("data-aprs-preview-add")].push({});
          renderDirectoryAprsEditor();
        });
      });
      preview.querySelectorAll("[data-aprs-preview-remove]").forEach((button) => {
        button.addEventListener("click", () => {
          const [kind, index] = button.getAttribute("data-aprs-preview-remove").split(":");
          draft[kind].splice(Number(index), 1);
          renderDirectoryAprsEditor();
        });
      });
    }
    return;
  }
  if (screenName === "messages") {
    [document.getElementById("refreshMessagesButton")].filter(Boolean).forEach((button) => {
      button.addEventListener("click", () => loadLiveState());
    });
  }
  if (screenName === "aprsGateway") {
    const refreshButton = document.getElementById("refreshAprsGatewayButton");
    if (refreshButton) refreshButton.addEventListener("click", () => refreshAprsRfGateway());
    const routingButton = document.getElementById("aprsRoutingButton");
    if (routingButton) routingButton.addEventListener("click", async () => {
      if (liveState.aprsRoutingState.pending || !liveState.aprsRfGateway) return;
      const enabled = !liveState.aprsRfGateway.ehn_routing_enabled;
      const warning = enabled
        ? "Enable bidirectional APRS routing? Held and future eligible messages may transmit or be forwarded."
        : "Disable bidirectional APRS routing? Queued deliveries will be held. The gateway may continue retrying messages already submitted.";
      if (!window.confirm(warning)) return;
      liveState.aprsRoutingState = { ...liveState.aprsRoutingState, pending: true, level: "info", message: "Updating routing…" };
      renderScreen("aprsGateway");
      try {
        const response = await fetchJson("/api/gateways/aprs-rf/routing", {
          method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ enabled }),
        });
        if (typeof response.enabled !== "boolean") throw new Error("The Basestation returned an invalid routing state.");
        liveState.aprsRfGateway.ehn_routing_enabled = response.enabled;
        liveState.aprsRoutingState = {
          pending: false, level: "success",
          message: response.enabled ? "Routing enabled; held deliveries may resume." : "Routing disabled; queued deliveries are held.",
          revision: liveState.aprsRoutingState.revision + 1,
        };
      } catch (error) {
        liveState.aprsRoutingState = {
          ...liveState.aprsRoutingState, pending: false, level: "error",
          message: error && error.message ? error.message : String(error),
        };
      }
      if (liveState.activeScreen === "aprsGateway") renderScreen("aprsGateway");
      await refreshAprsRfGateway();
    });
    const recipientField = document.getElementById("aprsSendRecipient");
    const messageField = document.getElementById("aprsSendMessage");
    if (recipientField) recipientField.addEventListener("input", () => { liveState.aprsComposer.addressee = recipientField.value; });
    if (messageField) messageField.addEventListener("input", () => { liveState.aprsComposer.body = messageField.value; });
    const form = document.getElementById("aprsSendForm");
    if (form) {
      form.addEventListener("submit", async (event) => {
        event.preventDefault();
        const addressee = recipientField ? recipientField.value.trim().toUpperCase() : "";
        const text = messageField ? messageField.value.trim() : "";
        if (!addressee || !text) {
          liveState.sendState.aprs = { pending: false, level: "error", message: "Recipient and message text are required." };
          renderScreen("aprsGateway");
          return;
        }
        if (!window.confirm(`Transmit APRS message to ${addressee} over RF?\n\n${text}`)) return;
        liveState.sendState.aprs = { pending: true, level: "info", message: `Handing message for ${addressee} to the APRS Gateway...` };
        renderScreen("aprsGateway");
        try {
          const response = await fetchJson("/api/gateways/aprs-rf/send", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ addressee, text }),
          });
          liveState.sendState.aprs = { pending: false, level: "success", message: response.detail || "Message handed to the APRS Gateway." };
          liveState.aprsComposer.body = "";
        } catch (error) {
          liveState.sendState.aprs = { pending: false, level: "error", message: error && error.message ? error.message : String(error) };
        }
        renderScreen("aprsGateway");
        await refreshAprsRfGateway();
      });
    }
  }
  if (screenName === "basestation") {
    const button = document.getElementById("refreshBasestationButton");
    if (button) button.addEventListener("click", () => refreshBasestationScreen());
    document.querySelectorAll("[data-basestation-process-action]").forEach((element) => {
      element.addEventListener("click", async () => {
        const processId = element.getAttribute("data-basestation-process-id") || "";
        const action = element.getAttribute("data-basestation-process-action") || "";
        if (!processId || !action) return;
        liveState.basestationProcessState = {
          pendingProcessId: processId,
          message: `${action === "start" ? "Starting" : "Stopping"} ${processId}...`,
          level: "info",
        };
        renderScreen("basestation");
        try {
          const response = await controlBasestationProcess(processId, action);
          liveState.basestationProcessState = {
            pendingProcessId: null,
            message: response.message || `${processId} ${action} completed.`,
            level: "success",
          };
          await loadLiveState();
          renderScreen("basestation");
        } catch (error) {
          liveState.basestationProcessState = {
            pendingProcessId: null,
            message: error && error.message ? error.message : String(error),
            level: "error",
          };
          renderScreen("basestation");
        }
      });
    });
  }
  if (screenName === "meshcoreGateway") {
    const advertButton = document.getElementById("meshcoreZeroHopAdvertButton");
    if (advertButton) {
      advertButton.addEventListener("click", async () => {
        if (liveState.meshcoreAdvertState.pending || !meshcoreGatewayConnected() || !meshcoreGatewayTxAllowed() || !liveState.meshcoreGateway?.runtime?.zero_hop_advert_supported) return;
        liveState.meshcoreAdvertState = { pending: true, level: "info", message: "Sending zero-hop advert..." };
        renderScreen("meshcoreGateway");
        try {
          const response = await fetchJson("/api/gateways/meshcore/advert-zero-hop", {
            method: "POST", headers: { "Content-Type": "application/json" }, body: "{}",
          });
          liveState.meshcoreAdvertState = { pending: false, level: "success", message: response.message || "Zero-hop advert accepted by the local node." };
        } catch (error) {
          liveState.meshcoreAdvertState = { pending: false, level: "error", message: error?.message || String(error) };
        }
        if (liveState.activeScreen === "meshcoreGateway") renderScreen("meshcoreGateway");
      });
    }
    [document.getElementById("refreshMeshcoreGatewayButton"), document.getElementById("reloadMeshcoreGatewayButton")].filter(Boolean).forEach((button) => {
      button.addEventListener("click", () => loadLiveState());
    });
    const channelField = document.getElementById("meshcoreChannelSelect");
    if (channelField) {
      if (liveState.meshcoreComposer.channelIndex) {
        channelField.value = liveState.meshcoreComposer.channelIndex;
      }
      if (!channelField.value && channelField.options.length) {
        channelField.selectedIndex = 0;
        liveState.meshcoreComposer.channelIndex = channelField.value;
      }
      channelField.addEventListener("change", () => {
        liveState.meshcoreComposer.channelIndex = channelField.value;
      });
    }
    const messageField = document.getElementById("meshcoreChannelMessage");
    if (messageField) {
      messageField.value = liveState.meshcoreComposer.body || "";
      messageField.addEventListener("input", () => {
        liveState.meshcoreComposer.body = messageField.value;
      });
    }
    const form = document.getElementById("meshcoreChannelSendForm");
    if (form) {
      form.addEventListener("submit", async (event) => {
        event.preventDefault();
        if (!meshcoreGatewayTxAllowed()) {
          liveState.sendState.meshcore = { pending: false, level: "error", message: "MeshCore transmit is disabled for this gateway." };
          renderScreen("meshcoreGateway");
          return;
        }
        const channelIndex = channelField ? channelField.value.trim() : "";
        const channelName = channelField && channelField.selectedOptions.length ? channelField.selectedOptions[0].dataset.channelName || "" : "";
        const text = messageField ? messageField.value.trim() : "";
        liveState.meshcoreComposer.channelIndex = channelField ? channelField.value : "";
        liveState.meshcoreComposer.body = messageField ? messageField.value : "";
        if (!channelIndex || !text) {
          liveState.sendState.meshcore = { pending: false, level: "error", message: "Private channel and message text are required." };
          renderScreen("meshcoreGateway");
          return;
        }
        liveState.sendState.meshcore = { pending: true, level: "info", message: "Sending MeshCore private-channel message..." };
        renderScreen("meshcoreGateway");
        try {
          const response = await sendMeshcorePrivateChannelMessage(channelIndex, channelName, text);
          const acceptedMessage = response.message || "MeshCore private-channel message accepted by gateway link.";
          liveState.sendState.meshcore = { pending: false, level: "success", message: `${acceptedMessage} RF delivery is not independently confirmed here.` };
          liveState.meshcoreComposer.channelIndex = channelField ? channelField.value : "";
          liveState.meshcoreComposer.body = "";
          await loadLiveState();
          renderScreen("meshcoreGateway");
        } catch (error) {
          liveState.sendState.meshcore = { pending: false, level: "error", message: error && error.message ? error.message : String(error) };
          renderScreen("meshcoreGateway");
        }
      });
    }
  }
  if (screenName === "meshtasticGateway") {
    attachMeshtasticTelemetryHandler();
    const refreshButton = document.getElementById("refreshMeshtasticGatewayButton");
    if (refreshButton) refreshButton.addEventListener("click", () => refreshMeshtasticGateway());
    const messageField = document.getElementById("meshtasticGroupMessage");
    const modeField = document.getElementById("meshtasticSendMode");
    const recipientField = document.getElementById("meshtasticRecipient");
    const recipientWrap = document.getElementById("meshtasticRecipientWrap");
    if (modeField) {
      modeField.value = liveState.meshtasticSendMode || "group";
      if (recipientWrap) recipientWrap.hidden = modeField.value !== "direct";
      modeField.addEventListener("change", () => {
        liveState.meshtasticSendMode = modeField.value;
        if (recipientWrap) recipientWrap.hidden = modeField.value !== "direct";
      });
    }
    if (recipientField) {
      recipientField.value = liveState.meshtasticRecipientUserId || recipientField.value;
      recipientField.addEventListener("change", () => {
        liveState.meshtasticRecipientUserId = recipientField.value;
      });
    }
    if (messageField) {
      messageField.value = liveState.meshtasticComposer.body || "";
      messageField.addEventListener("input", () => {
        liveState.meshtasticComposer.body = messageField.value;
      });
    }
    const form = document.getElementById("meshtasticSendForm");
    if (form) {
      form.addEventListener("submit", async (event) => {
        event.preventDefault();
        const text = messageField ? messageField.value.trim() : "";
        const sendMode = modeField ? modeField.value : "group";
        const targetUserId = recipientField ? recipientField.value : "";
        liveState.meshtasticComposer.body = messageField ? messageField.value : "";
        if (!text) {
          liveState.sendState.meshtastic = { pending: false, level: "error", message: "Message text is required." };
          renderScreen("meshtasticGateway");
          return;
        }
        liveState.sendState.meshtastic = { pending: true, level: "info", message: sendMode === "direct" ? "Sending direct message..." : "Sending on the configured group channel..." };
        renderScreen("meshtasticGateway");
        try {
          const response = sendMode === "direct"
            ? await sendMeshtasticDirectMessage(targetUserId, text)
            : await sendMeshtasticGroupMessage(text);
          liveState.sendState.meshtastic = {
            pending: false,
            level: "success",
            message: `${response.detail || "Accepted by local gateway."} Check recent events for ACKs or replies.`,
          };
          liveState.meshtasticComposer.body = "";
          await refreshMeshtasticGateway();
        } catch (error) {
          liveState.sendState.meshtastic = {
            pending: false,
            level: "error",
            message: error && error.message ? error.message : String(error),
          };
          renderScreen("meshtasticGateway");
        }
      });
    }
  }
  if (screenName === "channels") {
    const button = document.getElementById("refreshChannelsButton");
    if (button) button.addEventListener("click", () => loadLiveState());
  }
  if (screenName === "contacts") {
    const button = document.getElementById("refreshContactsButton");
    if (button) button.addEventListener("click", () => loadLiveState());
  }
  if (screenName === "node") {
    const refreshButton = document.getElementById("refreshNodeButton");
    if (refreshButton) refreshButton.addEventListener("click", () => loadLiveState());
    const form = document.getElementById("nodeTxPowerForm");
    if (form) {
      form.addEventListener("submit", async (event) => {
        event.preventDefault();
        const input = document.getElementById("nodeTxPowerInput");
        const txPowerDbm = input ? Number(input.value) : NaN;
        if (!Number.isInteger(txPowerDbm)) {
          liveState.nodeWriteState = { pending: false, level: "error", message: "TX power must be an integer dBm value." };
          renderScreen("node");
          return;
        }
        liveState.nodeWriteState = { pending: true, level: "info", message: "Saving TX power..." };
        renderScreen("node");
        try {
          const response = await setNodeTxPower(txPowerDbm);
          liveState.nodeWriteState = { pending: false, level: "success", message: response.message || "TX power updated." };
          await loadLiveState();
          renderScreen("node");
        } catch (error) {
          liveState.nodeWriteState = { pending: false, level: "error", message: error && error.message ? error.message : String(error) };
          renderScreen("node");
        }
      });
    }
  }
  if (screenName === "diagnostics") {
    const button = document.getElementById("refreshDeviceButton");
    if (button) button.addEventListener("click", () => loadLiveState());
  }
  if (screenName === "smsGateway") {
    [document.getElementById("refreshSmsGatewayButton"), document.getElementById("reloadSmsGatewayButton")].filter(Boolean).forEach((button) => {
      button.addEventListener("click", () => refreshSmsGateway());
    });
    const numberField = document.getElementById("smsToNumber");
    if (numberField) {
      numberField.value = liveState.smsComposer.toNumber || "";
      numberField.addEventListener("input", () => {
        liveState.smsComposer.toNumber = numberField.value;
      });
    }
    const bodyField = document.getElementById("smsBody");
    if (bodyField) {
      bodyField.value = liveState.smsComposer.body || "";
      bodyField.addEventListener("input", () => {
        liveState.smsComposer.body = bodyField.value;
      });
    }
    const form = document.getElementById("smsSendForm");
    if (form) {
      form.addEventListener("submit", async (event) => {
        event.preventDefault();
        const toNumber = numberField ? numberField.value.trim() : "";
        const body = bodyField ? bodyField.value.trim() : "";
        liveState.smsComposer.toNumber = numberField ? numberField.value : "";
        liveState.smsComposer.body = bodyField ? bodyField.value : "";
        if (!toNumber || !body) {
          liveState.sendState.sms = { pending: false, level: "error", message: "Destination number and message text are required." };
          renderScreen("smsGateway");
          return;
        }
        liveState.sendState.sms = { pending: true, level: "info", message: "Queueing outbound SMS..." };
        renderScreen("smsGateway");
        try {
          const response = await sendSmsGatewayMessage(toNumber, body);
          liveState.sendState.sms = { pending: false, level: "success", message: response.message || "Outbound SMS queued." };
          liveState.smsComposer.toNumber = "";
          liveState.smsComposer.body = "";
          await refreshSmsGateway();
          renderScreen("smsGateway");
        } catch (error) {
          liveState.sendState.sms = { pending: false, level: "error", message: error && error.message ? error.message : String(error) };
          renderScreen("smsGateway");
        }
      });
    }
  }
  if (screenName === "directory") {
    document.querySelectorAll("[data-directory-registration-action]").forEach((button) => {
      button.addEventListener("click", async () => {
        const { directoryRegistrationAction: action, address, network } = button.dataset;
        const pending = getSelectedDirectoryUser();
        const base = address.split("-")[0].toUpperCase();
        const candidates = network === "APRS" ? getDirectoryUsers().filter((entry) =>
          entry.user?.user_id !== pending?.user?.user_id
          && ["active", "observed"].includes(String(entry.user?.status || "").toLowerCase())
          && ["active", "observed"].includes(String(entry.identity?.status || "").toLowerCase())
          && [entry.user?.user_id, entry.user?.display_name, entry.identity?.display_name]
            .some((value) => String(value || "").toUpperCase() === base)
          && !(entry.endpoints || []).some((endpoint) => String(endpoint.network || "").toUpperCase() === "APRS")
        ) : [];
        let linkUserId;
        if (action === "approve" && candidates.length) {
          const options = candidates.map((entry, index) => `${index + 1}. ${entry.user.display_name} (${entry.user.user_id})`);
          const choice = window.prompt(`Approve ${address} separately, or merge its APRS endpoint into an existing user:\n0. Approve separate user\n${options.join("\n")}`);
          if (choice === null) return;
          if (choice.trim() !== "0") {
            const selected = /^\d+$/.test(choice.trim()) ? candidates[Number(choice) - 1] : null;
            if (!selected) {
              liveState.directoryUi.message = "Choose one of the listed numbers.";
              renderScreen("directory");
              return;
            }
            linkUserId = selected.user.user_id;
            if (!window.confirm(`Merge ${address} into ${selected.user.display_name}? The pending user and its other details will be removed.`)) return;
          } else if (!window.confirm(`Approve ${address} as a separate user?`)) return;
        } else if (!window.confirm(`${button.textContent} ${network} registration for ${address}?`)) return;
        button.disabled = true;
        try {
          const legacy = !Array.isArray(liveState.directory.registration_requests);
          await fetchJson(legacy ? "/api/directory/aprs-registration" : "/api/directory/registration", {
            method: "POST", headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ network, address, action, link_user_id: linkUserId }),
          });
          if (linkUserId) liveState.directoryUi.selectedUserId = linkUserId;
          await loadLiveState();
          liveState.directoryUi.message = `Decision saved for ${address}.`;
        } catch (error) {
          liveState.directoryUi.message = error.message || String(error);
        }
        if (liveState.activeScreen === "directory") renderScreen("directory");
      });
    });
    document.querySelectorAll("[data-edit-aprs-settings]").forEach((button) => {
      button.addEventListener("click", () => {
        liveState.directoryUi.aprsEndpointId = button.getAttribute("data-edit-aprs-settings");
        liveState.directoryUi.formMode = "aprs";
        renderScreen("directory");
        document.getElementById("aprsUserSettingsPreview")?.scrollIntoView({ behavior: "auto", block: "start" });
      });
    });
    const button = document.getElementById("refreshDirectoryButton");
    if (button) button.addEventListener("click", () => loadLiveState());
    const editButton = document.getElementById("editDirectoryButton");
    if (editButton) {
      editButton.addEventListener("click", () => {
        liveState.directoryUi.aprsEndpointId = null;
        liveState.directoryUi.formMode = "edit";
        liveState.directoryUi.message = "";
        renderScreen("directory");
        scrollDirectoryEditorIntoView();
      });
    }
    const addButton = document.getElementById("addDirectoryButton");
    if (addButton) {
      addButton.addEventListener("click", () => {
        liveState.directoryUi.aprsEndpointId = null;
        liveState.directoryUi.formMode = "add";
        liveState.directoryUi.message = "";
        renderScreen("directory");
        scrollDirectoryEditorIntoView();
      });
    }
    const deleteButtons = [document.getElementById("deleteDirectoryButton"), document.getElementById("deleteRejectedDirectoryButton")];
    let deletePending = false;
    deleteButtons.filter(Boolean).forEach((deleteButton) => {
      deleteButton.addEventListener("click", async () => {
        if (deletePending) return;
        const selected = getSelectedDirectoryUser();
        const userId = selected?.user?.user_id || "";
        if (!userId || liveState.directory?.is_preview) {
          liveState.directoryUi.message = "Select a saved basestation user before deleting.";
          renderScreen("directory");
          return;
        }
        const displayName = selected?.user?.display_name || selected?.identity?.display_name || userId;
        if (!window.confirm(`Permanently delete ${displayName} and their endpoints from the basestation directory? This cannot be undone.`)) {
          return;
        }
        deletePending = true;
        const editor = document.getElementById("directoryEditorForm");
        const controls = [...deleteButtons.filter(Boolean), ...Array.from(editor?.querySelectorAll?.("input, textarea, select, button") || [])];
        const disabledStates = controls.map((control) => control.disabled);
        controls.forEach((control) => { control.disabled = true; });
        const saveStatus = document.getElementById("directorySaveStatus");
        if (saveStatus) saveStatus.textContent = `Deleting ${displayName}...`;
        const originalLabel = deleteButton.textContent;
        deleteButton.textContent = "Deleting...";
        try {
          const response = await deleteDirectoryUser(userId);
          directoryRevision += 1;
          liveState.directory.users = getDirectoryUsers().filter((entry) => entry?.user?.user_id !== userId);
          recomputeDirectorySummary();
          if (liveState.directoryUi.selectedUserId === userId) {
            liveState.directoryUi.formMode = "view";
            liveState.directoryUi.selectedUserId = null;
          }
          liveState.directoryUi.message = response.message || "Directory user deleted.";
          if (liveState.activeScreen === "directory" && liveState.directoryUi.formMode === "view") renderScreen("directory");
          const refreshRevision = directoryRevision;
          await refreshAprsDirectory();
          if (refreshRevision === directoryRevision && liveState.directoryRefreshError && liveState.directoryUi.message === (response.message || "Directory user deleted.")) {
            liveState.directoryUi.message = `${response.message || "Directory user deleted."} Refresh warning: ${liveState.directoryRefreshError}`;
          }
          if (liveState.activeScreen === "directory" && liveState.directoryUi.formMode === "view") renderScreen("directory");
        } catch (error) {
          const message = error && error.message ? error.message : String(error);
          if (editor && document.getElementById("directoryEditorForm") === editor && saveStatus) {
            saveStatus.textContent = message;
            saveStatus.className = "form-status form-status-error";
          } else {
            liveState.directoryUi.message = message;
            if (liveState.activeScreen === "directory" && liveState.directoryUi.formMode === "view") renderScreen("directory");
          }
        } finally {
          deletePending = false;
          controls.forEach((control, index) => { control.disabled = disabledStates[index]; });
          deleteButton.textContent = originalLabel;
        }
      });
    });
    document.querySelectorAll("[data-directory-select]").forEach((element) => {
      element.addEventListener("click", () => {
        liveState.directoryUi.selectedUserId = element.getAttribute("data-directory-select");
        liveState.directoryUi.aprsEndpointId = null;
        liveState.directoryUi.formMode = "view";
        liveState.directoryUi.message = "";
        renderScreen("directory");
      });
    });
    const cancelButton = document.getElementById("directoryCancelButton");
    if (cancelButton) {
      cancelButton.addEventListener("click", () => {
        liveState.directoryUi.formMode = "view";
        liveState.directoryUi.message = "Edit cancelled.";
        renderScreen("directory");
      });
    }
    const form = document.getElementById("directoryEditorForm");
    if (form) {
      let savePending = false;
      form.addEventListener("change", (event) => {
        const target = event.target;
        if (!(target instanceof HTMLInputElement)) return;
        const isVerified = target.name.startsWith("endpoint_verified_");
        const isEnabled = target.name.startsWith("endpoint_enabled_");
        if (!isVerified && !isEnabled) return;
        const network = target.name.replace(/^endpoint_(?:verified|enabled)_/, "");
        const enabled = form.elements.namedItem(`endpoint_enabled_${network}`);
        const verified = form.elements.namedItem(`endpoint_verified_${network}`);
        if (!(enabled instanceof HTMLInputElement) || !(verified instanceof HTMLInputElement)) return;
        if (isVerified && verified.checked) enabled.checked = true;
        if (isEnabled && !enabled.checked && verified.checked) enabled.checked = true;
      });
      const submitUser = async (event, openAprs = false) => {
        event.preventDefault();
        if (savePending) return;
        if (openAprs && !form.reportValidity()) return;
        const formData = new FormData(form);
        const automationStatus = document.getElementById("directoryAutomationStatus");
        const saveStatus = document.getElementById("directorySaveStatus");
        if (openAprs && !String(formData.get("endpoint_address_APRS") || "").trim()) {
          automationStatus.textContent = "Enter an APRS callsign-SSID before editing automation events.";
          automationStatus.className = "form-status form-status-error";
          form.elements.namedItem("endpoint_address_APRS").focus();
          return;
        }
        const formMode = liveState.directoryUi.formMode;
        const selected = formMode === "edit" ? getSelectedDirectoryUser() : null;
        const displayName = String(formData.get("display_name") || "").trim() || "Unnamed user";
        const homeRegion = String(formData.get("home_region") || "").trim();
        const generalStatus = String(formData.get("general_status") || "active").trim() || "active";
        const promotionStatus = formMode === "add" ? "LOCAL_ONLY" : (selected?.user?.promotion_status || "LOCAL_ONLY");
        const endpointPayloads = DIRECTORY_ENDPOINT_PRESETS.map((preset) => {
          const network = preset.network;
          const nativeAddress = String(formData.get(`endpoint_address_${network}`) || "").trim();
          if (!nativeAddress) return null;
          const draftEndpointId = String(formData.get(`endpoint_id_${network}`) || "");
          const existingEndpoint = (selected?.endpoints || []).find((endpoint) => (
            draftEndpointId ? endpoint.endpoint_id === draftEndpointId : String(endpoint.network || "").toUpperCase() === network
          ));
          const priority = Number(formData.get(`endpoint_priority_${network}`) || preset.defaultPriority);
          const verified = formData.get(`endpoint_verified_${network}`) !== null;
          const enabled = verified || formData.get(`endpoint_enabled_${network}`) !== null;
          return {
            endpoint_id: String(formData.get(`endpoint_id_${network}`) || existingEndpoint?.endpoint_id || "").trim() || undefined,
            network,
            native_address: nativeAddress,
            verified,
            enabled,
            priority: Number.isFinite(priority) ? priority : preset.defaultPriority,
            trust_level: String(formData.get(`endpoint_trust_${network}`) || existingEndpoint?.trust_level || "draft").trim() || "draft",
            replication_class: String(formData.get(`endpoint_replication_${network}`) || existingEndpoint?.replication_class || "TRUSTED_STATION").trim() || "TRUSTED_STATION",
            last_verified_at: verified ? (existingEndpoint?.last_verified_at || new Date().toISOString()) : "",
            capability_tags: String(formData.get(`endpoint_capabilities_${network}`) || existingEndpoint?.capability_tags || preset.capabilities).trim(),
            metadata: existingEndpoint?.metadata || {},
          };
        }).filter(Boolean);
        if (selected && (liveState.directoryUi.aprsEndpointId || openAprs)) {
          const editedEndpointIds = new Set(DIRECTORY_ENDPOINT_PRESETS.map((preset) => (
            String(formData.get(`endpoint_id_${preset.network}`) || "")
          )));
          endpointPayloads.push(...selected.endpoints.filter((endpoint) => !editedEndpointIds.has(endpoint.endpoint_id)));
        }
        const identityLabel = String(formData.get("primary_identity_label") || "").trim();
        if (endpointPayloads.some((endpoint) => normalizeEndpointFlag(endpoint.verified))
            && !hasAssignedEhnIdentity(identityLabel, selected?.user?.user_id, selected?.user?.retention_class)) {
          if (saveStatus) {
            saveStatus.textContent = "Assign an EHN Identity before verifying an endpoint.";
            saveStatus.className = "form-status form-status-error";
          }
          form.elements.namedItem("primary_identity_label")?.focus();
          return;
        }
        const primaryEndpoint = endpointPayloads[0] || null;
        const profile = {
          personal: {
            display_name: displayName,
            given_name: String(formData.get("given_name") || "").trim(),
            family_name: String(formData.get("family_name") || "").trim(),
            email: String(formData.get("email") || "").trim(),
            phone_primary: String(formData.get("phone_primary") || "").trim(),
            home_region: homeRegion,
            home_location_text: String(formData.get("home_location_text") || "").trim(),
            lat: null,
            lon: null,
            member_status: String(formData.get("member_status") || "").trim(),
            general_status: generalStatus,
            last_active_at: new Date().toISOString(),
          },
          identity: {
            primary_identity_label: identityLabel,
            identity_type: String(formData.get("identity_type") || "USER").trim(),
            messaging_mode: String(formData.get("messaging_mode") || "BOTH").trim(),
            policy_profile: String(formData.get("policy_profile") || "").trim(),
            rcs_name: String(formData.get("rcs_name") || "").trim(),
            routing_notes: formMode === "add" ? "draft authority user" : "edited in browser demo",
          },
          teams: { teams: [], roles: [], active_group_member: false },
          presence: {
            current_best_route: primaryEndpoint?.network || "No route",
            last_seen_by_network: Object.fromEntries(endpointPayloads.map((endpoint) => [endpoint.network, new Date().toISOString()])),
            presence_state: endpointPayloads.length ? "Configured" : "No current observations",
          },
          review: {
            record_origin: liveState.directory?.station_name || "windows-authority",
            replication_class: primaryEndpoint?.replication_class || "FIELD_OPERATIONAL",
            promotion_status: promotionStatus,
            conflict_flag: false,
          },
          notes: {
            operator_notes: String(formData.get("operator_notes") || "").trim(),
          },
        };
        const payload = {
          user: {
            user_id: formMode === "edit" ? selected?.user?.user_id : undefined,
            display_name: displayName,
            status: generalStatus,
            home_region: homeRegion,
            is_local_to_station: formMode === "edit" ? selected?.user?.is_local_to_station : false,
            retention_class: formMode === "edit" ? (selected?.user?.retention_class || "TRUSTED_STATION") : "TRUSTED_STATION",
            promotion_status: promotionStatus,
          },
          identity: {
            identity_id: formMode === "edit" ? selected?.identity?.identity_id : undefined,
            display_name: profile.identity.primary_identity_label,
            identity_type: profile.identity.identity_type,
            messaging_mode: profile.identity.messaging_mode,
            policy_id: profile.identity.policy_profile,
          },
          profile,
          endpoints: endpointPayloads,
        };
        savePending = true;
        const controls = Array.from(form.querySelectorAll?.("input, textarea, select, button") || []);
        const disabledStates = controls.map((control) => control.disabled);
        controls.forEach((control) => { control.disabled = true; });
        if (saveStatus) {
          saveStatus.textContent = "Saving user...";
          saveStatus.className = "form-status";
        }
        try {
          const response = await saveDirectoryUser(payload);
          const savedEntry = response.entry;
          if (!savedEntry?.user?.user_id) {
            throw new Error("User saved, but the server did not confirm the saved user. Reload the directory.");
          }
          upsertDirectoryEntry(savedEntry);
          const currentEditor = liveState.activeScreen === "directory" && document.getElementById("directoryEditorForm") === form;
          if (!currentEditor) return;
          liveState.directoryUi.selectedUserId = savedEntry.user.user_id;
          liveState.directoryUi.message = response.message || "Directory user saved.";
          if (openAprs) {
            const aprsAddress = String(formData.get("endpoint_address_APRS") || "").trim().toUpperCase().replace(/-(\d+)$/, (_, ssid) => (
              Number(ssid) === 0 ? "" : `-${Number(ssid)}`
            ));
            const savedAprsEndpoint = (savedEntry?.endpoints || []).find((endpoint) => (
              String(endpoint.network || "").toUpperCase() === "APRS"
              && endpoint.native_address === aprsAddress
            ));
            if (!savedAprsEndpoint) {
              throw new Error("User saved, but the server did not confirm its APRS endpoint. Reload the directory before editing automation events.");
            }
            liveState.directoryUi.aprsEndpointId = savedAprsEndpoint.endpoint_id;
            liveState.directoryUi.formMode = "aprs";
            renderScreen("directory");
            return;
          }
          liveState.directoryUi.formMode = "view";
          renderScreen("directory");
          document.getElementById("directoryActionStatus")?.scrollIntoView({ behavior: "auto", block: "nearest" });
          const savedUserId = savedEntry.user.user_id;
          const savedMessage = liveState.directoryUi.message;
          const refreshRevision = directoryRevision;
          await refreshAprsDirectory();
          if (refreshRevision === directoryRevision && liveState.directoryRefreshError && liveState.directoryUi.selectedUserId === savedUserId && liveState.directoryUi.message === savedMessage) {
            liveState.directoryUi.message = `${savedMessage} Refresh warning: ${liveState.directoryRefreshError}`;
          }
          if (liveState.activeScreen === "directory" && liveState.directoryUi.formMode === "view" && liveState.directoryUi.selectedUserId === savedUserId) {
            renderScreen("directory");
          }
        } catch (error) {
          const message = error && error.message ? error.message : String(error);
          if (liveState.activeScreen === "directory" && document.getElementById("directoryEditorForm") === form) {
            if (saveStatus) {
              saveStatus.textContent = message;
              saveStatus.className = "form-status form-status-error";
            }
            if (openAprs && automationStatus) {
              automationStatus.textContent = message;
              automationStatus.className = "form-status form-status-error";
            }
          } else {
            liveState.directoryUi.message = message;
            if (liveState.activeScreen === "directory" && liveState.directoryUi.formMode === "view") renderScreen("directory");
          }
        } finally {
          savePending = false;
          controls.forEach((control, index) => { control.disabled = disabledStates[index]; });
        }
      };
      form.addEventListener("submit", submitUser);
      document.getElementById("directoryOpenAprsButton")?.addEventListener("click", (event) => submitUser(event, true));
    }
  }
}

function settledValue(result) {
  return result && result.status === "fulfilled" ? result.value : null;
}

function settledReason(result, label) {
  if (!result || result.status === "fulfilled") return null;
  const reason = result.reason && result.reason.message ? result.reason.message : String(result.reason);
  return `${label}: ${reason}`;
}

let liveStateLoadPromise = null;

function loadLiveState() {
  if (liveStateLoadPromise) return liveStateLoadPromise;
  liveStateLoadPromise = refreshLiveState().finally(() => {
    liveStateLoadPromise = null;
  });
  return liveStateLoadPromise;
}

async function refreshLiveState() {
  const directoryRevisionAtStart = directoryRevision;
  const [runtimeResult, nodeResult, contactsResult, messagesResult, meshcoreGatewayResult, smsGatewayResult, deliveryQueueResult, logsResult, deviceResult, directoryResult, basestationProcessesResult, workbenchIdentityResult, meshtasticGatewayResult] = await Promise.allSettled([
    fetchJson("/api/runtime"),
    fetchJson("/api/node"),
    fetchJson("/api/contacts"),
    fetchJson("/api/messages"),
    fetchJson("/api/gateways/meshcore"),
    fetchJson("/api/gateways/sms"),
    fetchJson("/api/delivery/queue"),
    fetchJson("/api/logs?limit=20"),
    fetchJson("/api/device"),
    fetchJson("/api/directory"),
    fetchJson("/api/basestation/processes"),
    fetchJson("/api/workbench/identity"),
    fetchJson("/api/gateways/meshtastic"),
  ]);

  liveState.runtime = settledValue(runtimeResult);
  liveState.node = settledValue(nodeResult);
  liveState.contacts = settledValue(contactsResult);
  liveState.messages = settledValue(messagesResult);
  liveState.meshcoreGateway = settledValue(meshcoreGatewayResult);
  liveState.smsGateway = settledValue(smsGatewayResult) || liveState.smsGateway;
  liveState.smsRefreshError = settledReason(smsGatewayResult, "/api/gateways/sms");
  liveState.deliveryQueue = settledValue(deliveryQueueResult);
  liveState.logs = settledValue(logsResult);
  liveState.device = settledValue(deviceResult);
  liveState.basestationProcesses = settledValue(basestationProcessesResult);
  liveState.workbenchIdentity = settledValue(workbenchIdentityResult);
  liveState.meshtasticGateway = settledValue(meshtasticGatewayResult);
  liveState.meshtasticRefreshError = settledReason(meshtasticGatewayResult, "/api/gateways/meshtastic");

  const directory = settledValue(directoryResult);
  if (directoryRevisionAtStart === directoryRevision) liveState.directoryRefreshError = settledReason(directoryResult, "/api/directory");
  if (directory && directoryRevisionAtStart === directoryRevision) {
    liveState.directory = directory;
    if (!liveState.directoryUi.selectedUserId && Array.isArray(directory.users) && directory.users.length) {
      liveState.directoryUi.selectedUserId = directory.users[0]?.user?.user_id || null;
    }
  } else if (!liveState.directory) {
    liveState.directory = buildLocalPreviewDirectoryState();
  }

  const errors = [
    settledReason(runtimeResult, "/api/runtime"),
    settledReason(nodeResult, "/api/node"),
    settledReason(contactsResult, "/api/contacts"),
    settledReason(messagesResult, "/api/messages"),
    settledReason(meshcoreGatewayResult, "/api/gateways/meshcore"),
    settledReason(smsGatewayResult, "/api/gateways/sms"),
    settledReason(deliveryQueueResult, "/api/delivery/queue"),
    settledReason(logsResult, "/api/logs"),
    settledReason(deviceResult, "/api/device"),
    settledReason(directoryResult, "/api/directory"),
    settledReason(basestationProcessesResult, "/api/basestation/processes"),
    settledReason(workbenchIdentityResult, "/api/workbench/identity"),
    settledReason(meshtasticGatewayResult, "/api/gateways/meshtastic"),
  ].filter(Boolean);

  liveState.apiAvailable = Boolean(
    liveState.runtime ||
    liveState.node ||
    liveState.contacts ||
    liveState.messages ||
    liveState.meshcoreGateway ||
    liveState.smsGateway ||
    liveState.deliveryQueue ||
    liveState.logs ||
    liveState.device ||
    liveState.basestationProcesses ||
    liveState.workbenchIdentity ||
    directory
  );
  if (liveState.apiAvailable) {
    liveState.lastLoadedAt = new Date().toISOString();
  }
  liveState.lastError = errors.length ? errors.join(" | ") : null;

  updateEventStrip();
  updateRailSummary();
  if (liveState.activeScreen === "directory" && liveState.directoryUi.formMode !== "view") {
    return;
  }
  renderScreen(liveState.activeScreen);
}

function renderScreen(screenName) {
  const activeField = document.activeElement;
  const directoryPane = screenName === "directory" && liveState.activeScreen === "directory"
    && liveState.directoryUi.formMode === "view" ? document.getElementById("directoryDetailsScroll") : null;
  const directoryRules = directoryPane?.querySelector("#directoryAprsRules");
  const directoryPaneState = directoryPane ? {
    userId: directoryPane.getAttribute("data-user-id"),
    scrollTop: directoryPane.scrollTop,
    rulesOpen: Boolean(directoryRules?.open),
    focus: activeField === directoryPane ? "pane" : activeField === directoryRules?.querySelector("summary") ? "rules" : null,
  } : null;
  const composerSelection = screenName === "aprsGateway" && liveState.activeScreen === screenName
    && ["aprsSendRecipient", "aprsSendMessage"].includes(activeField?.id)
    ? {
      id: activeField.id,
      start: activeField.selectionStart, end: activeField.selectionEnd, direction: activeField.selectionDirection,
      scrollTop: activeField.scrollTop, scrollLeft: activeField.scrollLeft,
      pageScroll: [window.scrollX, window.scrollY],
    } : null;
  const deliveryPane = screenName === "aprsGateway" && liveState.activeScreen === screenName
    ? document.getElementById("aprsDeliveryScroll") : null;
  const deliveryPaneState = deliveryPane ? {
    scrollTop: deliveryPane.scrollTop, scrollLeft: deliveryPane.scrollLeft,
    focused: activeField === deliveryPane, pageScroll: [window.scrollX, window.scrollY],
  } : null;
  const routingButtonFocused = screenName === "aprsGateway" && liveState.activeScreen === screenName
    && activeField?.id === "aprsRoutingButton";
  liveState.activeScreen = screenName;
  const screen = getScreenContent(screenName);
  if (!screen) return;
  document.querySelectorAll(".nav-item").forEach((button) => {
    button.classList.toggle("nav-item-active", button.dataset.screen === screenName);
  });
  document.getElementById("workspaceEyebrow").textContent = screen.eyebrow;
  document.getElementById("workspaceTitle").textContent = screen.title;
  document.getElementById("workspaceIntro").textContent = screen.intro;
  document.getElementById("workspaceActions").innerHTML = screen.actions;
  const body = document.getElementById("workspaceBody");
  body.className = screen.bodyClass;
  body.innerHTML = screen.body;
  if (screenName === "meshtasticGateway") appendMeshtasticDetailSections(body);
  renderRailDetails(screen);
  updateRailSummary();
  attachScreenHandlers(screenName);
  if (directoryPaneState) {
    const pane = document.getElementById("directoryDetailsScroll");
    if (pane && pane.getAttribute("data-user-id") === directoryPaneState.userId) {
      const rules = pane.querySelector("#directoryAprsRules");
      if (rules) rules.open = directoryPaneState.rulesOpen;
      pane.scrollTop = directoryPaneState.scrollTop;
      if (directoryPaneState.focus === "pane") pane.focus({ preventScroll: true });
      if (directoryPaneState.focus === "rules") rules?.querySelector("summary")?.focus({ preventScroll: true });
    }
  }
  if (composerSelection) {
    const field = document.getElementById(composerSelection.id);
    if (field && !field.disabled) {
      field.focus({ preventScroll: true });
      field.setSelectionRange(composerSelection.start, composerSelection.end, composerSelection.direction);
      field.scrollTop = composerSelection.scrollTop;
      field.scrollLeft = composerSelection.scrollLeft;
    }
    window.scrollTo(...composerSelection.pageScroll);
  }
  if (deliveryPaneState) {
    const pane = document.getElementById("aprsDeliveryScroll");
    if (pane) {
      pane.scrollTop = deliveryPaneState.scrollTop;
      pane.scrollLeft = deliveryPaneState.scrollLeft;
      if (deliveryPaneState.focused) pane.focus({ preventScroll: true });
    }
    window.scrollTo(...deliveryPaneState.pageScroll);
  }
  if (routingButtonFocused) {
    const button = document.getElementById("aprsRoutingButton");
    if (button && !button.disabled) button.focus({ preventScroll: true });
  }
}

document.querySelectorAll(".nav-item").forEach((button) => {
  button.addEventListener("click", () => {
    renderScreen(button.dataset.screen);
    if (button.dataset.screen === "meshtasticGateway") refreshMeshtasticGateway();
    if (button.dataset.screen === "aprsGateway") refreshAprsRfGateway();
  });
});

renderScreen("messages");
updateEventStrip();
updateRailSummary();
loadLiveState();
refreshHardware();
window.setInterval(() => {
  if (!document.hidden) refreshHardware();
}, 10000);
window.setInterval(() => {
  if (!document.hidden && liveState.activeScreen !== "meshtasticGateway") loadLiveState();
}, LIVE_REFRESH_MILLIS);
window.setInterval(() => {
  if (!document.hidden && liveState.activeScreen === "meshtasticGateway") refreshMeshtasticGateway();
}, 1000);
window.setInterval(() => {
  if (!document.hidden) refreshAprsRfGateway();
}, 5000);
refreshAprsRfGateway();