"use strict";

const form = document.getElementById("configForm");
const formMessage = document.getElementById("formMessage");
const loadError = document.getElementById("loadError");
const refreshButton = document.getElementById("refreshButton");
const validateButton = document.getElementById("validateButton");
const saveButton = document.getElementById("saveButton");
const startDirewolfButton = document.getElementById("startDirewolfButton");
const stopDirewolfButton = document.getElementById("stopDirewolfButton");
const pttMode = document.getElementById("pttMode");
const pttSerialPortField = document.getElementById("pttSerialPortField");
const pttSerialPort = document.getElementById("pttSerialPort");
const kissTransport = document.getElementById("kissTransport");
const serialPort = document.getElementById("serialPort");
const serialHardwareId = document.getElementById("serialHardwareId");
const refreshSerialPortsButton = document.getElementById("refreshSerialPortsButton");
const positionBeaconEnabled = document.getElementById("positionBeaconEnabled");
const positionBeaconInterval = document.getElementById("positionBeaconInterval");
let currentTransport = "tcp";

function setMessage(message, level = "info") {
  formMessage.textContent = message;
  formMessage.className = `notice notice-${level}`;
  formMessage.hidden = !message;
}

async function requestJson(path, options = {}) {
  const response = await fetch(path, {
    cache: "no-store",
    ...options,
    headers: {
      ...(options.headers || {}),
    },
  });
  let payload;
  try {
    payload = await response.json();
  } catch {
    throw new Error(`Gateway returned an unreadable response (${response.status}).`);
  }
  if (!response.ok) {
    throw new Error(payload.error || `Gateway request failed (${response.status}).`);
  }
  return payload;
}

function setConfig(config) {
  document.getElementById("callsign").value = config.callsign || "";
  document.getElementById("ssid").value = String(config.ssid ?? 0);
  document.getElementById("latitude").value = config.latitude ?? "";
  document.getElementById("longitude").value = config.longitude ?? "";
  document.getElementById("frequency").value = config.frequency_mhz ?? "";
  document.getElementById("audioDevice").value = config.audio_input_device || "";
  document.getElementById("audioOutputDevice").value = config.audio_output_device || "null";
  document.getElementById("modemProfile").value = config.modem_profile || "1200-afsk";
  document.getElementById("txDelay").value = config.tx_delay ?? "";
  document.getElementById("direwolfExecutable").value = config.direwolf_executable || "";
  document.getElementById("kissHost").value = config.kiss_host || "127.0.0.1";
  document.getElementById("kissPort").value = String(config.kiss_port ?? 8001);
  kissTransport.value = config.kiss_transport || "tcp";
  serialPort.value = config.serial_port || "";
  document.getElementById("serialBaudrate").value = String(config.serial_baudrate ?? 115200);
  serialHardwareId.value = config.serial_hardware_id || "";
  document.getElementById("rawFrameLogging").value = config.raw_frame_logging === true ? "true" : "false";
  document.getElementById("frequencyChecked").checked = config.radio_frequency_checked === true;
  document.getElementById("pttChecked").checked = config.ptt_vox_path_checked === true;
  pttMode.value = config.ptt_mode || "vox";
  pttSerialPort.value = config.ptt_serial_port || "";
  updatePttFields();
  positionBeaconEnabled.checked = config.position_beacon_enabled === true;
  positionBeaconInterval.value = String(config.position_beacon_interval_minutes ?? 10);
  document.getElementById("positionBeaconComment").value = config.position_beacon_comment ?? "EHN APRS Gateway";
  updatePositionBeaconFields();
  document.getElementById("messageTxEnabled").checked = config.message_tx_enabled === true;
  document.getElementById("autoAckEnabled").checked = config.auto_ack_enabled === true;
  updateTransportFields();
}

function updatePttFields() {
  const serialPtt = pttMode.value === "serial_rts" || pttMode.value === "serial_dtr";
  pttSerialPortField.hidden = !serialPtt;
  pttSerialPort.required = serialPtt;
}

function updatePositionBeaconFields() {
  positionBeaconInterval.disabled = !positionBeaconEnabled.checked;
  positionBeaconInterval.required = positionBeaconEnabled.checked;
}

function updateTransportFields() {
  const serial = kissTransport.value === "serial";
  document.getElementById("serialPortField").hidden = !serial;
  document.getElementById("serialBaudrateField").hidden = !serial;
  document.getElementById("serialHardwareField").hidden = !serial;
  document.getElementById("rawFrameLoggingField").hidden = !serial;
  serialPort.required = serial;
  document.getElementById("pttMode").closest("section").hidden = serial;
  refreshSerialPortsButton.hidden = !serial;
  updatePositionBeaconFields();
}

function setEnabledState(id, enabled, label) {
  const element = document.getElementById(id);
  element.textContent = label;
  element.classList.toggle("panel-state-enabled", enabled);
  element.classList.toggle("panel-state-manual", !enabled);
}

function setStatus(status) {
  currentTransport = status.transport || "tcp";
  document.getElementById("serviceStatus").textContent = status.service_status || "Unknown";
  const direwolf = status.direwolf || {};
  const kiss = status.kiss_listener || {};
  const transport = status.kiss_transport || {};
  document.getElementById("direwolfStatus").textContent = direwolf.status || "Unknown";
  document.getElementById("direwolfDetail").textContent =
    direwolf.pid ? `Process ${direwolf.pid}` : (direwolf.executable || "No managed process");
  document.getElementById("kissStatus").textContent = kiss.status || "Unknown";
  document.getElementById("kissDetail").textContent =
    [kiss.endpoint, transport.hardware_description, kiss.detail].filter(Boolean).join(" · ");
  document.getElementById("stationAddress").textContent = status.station_address || "Not configured";
  document.getElementById("identityState").textContent =
    status.station_address_configured ? "Configured" : "Not configured";
  document.getElementById("lastPacket").textContent =
    status.last_packet_at ? new Date(status.last_packet_at).toLocaleString() : "Not available";
  document.getElementById("packetCounts").textContent =
    `Packets: ${status.packet_count ?? "Unavailable"} · Decode errors: ${status.decode_errors ?? "Unavailable"}`;
  document.getElementById("transportCounts").textContent =
    `RX KISS: ${transport.frames_received ?? 0} · TX KISS: ${transport.frames_transmitted ?? 0} · valid AX.25: ${status.valid_ax25_frames ?? 0} · invalid: ${status.invalid_ax25_frames ?? 0} · reconnects: ${transport.reconnect_attempts ?? 0}`;
  document.getElementById("transportTiming").textContent = transport.last_write_attempt_at
    ? `Last TNC submission attempt: ${new Date(transport.last_write_attempt_at).toLocaleString()}${transport.last_write_at ? ` · accepted by local TNC: ${new Date(transport.last_write_at).toLocaleString()}` : " · not accepted"}`
    : "No KISS write attempted.";
  document.getElementById("transportState").textContent =
    `${status.transport || "KISS"}: ${transport.status || kiss.status || "unknown"}`;
  const beaconEnabled = status.position_beacon_enabled === true;
  setEnabledState("positionBeaconState", beaconEnabled, beaconEnabled ? "Enabled" : "Disabled");
  const messageEnabled = status.message_tx_enabled === true;
  const ackEnabled = status.auto_ack_enabled === true;
  setEnabledState("messageTxState", messageEnabled, `Messages: ${messageEnabled ? "On" : "Off"}`);
  setEnabledState("autoAckState", ackEnabled, `ACKs: ${ackEnabled ? "On" : "Off"}`);
  const beacon = status.position_beacon || {};
  if (beacon.enabled) {
    document.getElementById("transportTiming").textContent +=
      ` · Beacon: ${beacon.status || "unknown"}${beacon.next_attempt_at_utc ? ` · next ${new Date(beacon.next_attempt_at_utc).toLocaleTimeString()}` : ""}`;
  }
  const applied = document.getElementById("configAppliedState");
  applied.textContent = direwolf.configuration_applied ? "Running saved configuration" :
    (direwolf.status === "running" ? "Restart required to apply changes" : "Configuration not applied");
  const summary = document.getElementById("processSummary");
  summary.textContent = status.transport === "serial"
    ? `${transport.endpoint || "Serial device"} · ${transport.hardware_description || transport.hardware_id || "USB KISS TNC"} · no RF-delivery confirmation`
    : direwolf.status === "running"
    ? `Managed process ${direwolf.pid} · ${direwolf.executable || "Dire Wolf"} · log: ${direwolf.log_file || "unavailable"}`
    : (direwolf.exit_code === null || direwolf.exit_code === undefined
      ? `Not running · log: ${direwolf.log_file || "unavailable"}`
      : `Stopped with exit code ${direwolf.exit_code} · log: ${direwolf.log_file || "unavailable"}`);
  startDirewolfButton.disabled = status.transport === "serial" || direwolf.status === "running" || status.can_start !== true;
  stopDirewolfButton.disabled = status.transport === "serial" || direwolf.status !== "running";
  updateTransportFields();
}

async function refresh({ clearMessage = true } = {}) {
  refreshButton.disabled = true;
  loadError.hidden = true;
  try {
    const [configPayload, status] = await Promise.all([
      requestJson("/api/v1/config"),
      requestJson("/api/v1/status"),
    ]);
    setConfig(configPayload.config);
    setStatus(status);
    if (clearMessage) setMessage("", "info");
  } catch (error) {
    loadError.textContent = error.message;
    loadError.hidden = false;
  } finally {
    refreshButton.disabled = false;
  }
}

function readForm() {
  const optionalNumber = (id) => {
    const value = document.getElementById(id).value.trim();
    return value === "" ? null : Number(value);
  };
  const beaconInterval = positionBeaconInterval.value.trim();
  return {
    callsign: document.getElementById("callsign").value.trim(),
    ssid: Number(document.getElementById("ssid").value),
    latitude: optionalNumber("latitude"),
    longitude: optionalNumber("longitude"),
    frequency_mhz: optionalNumber("frequency"),
    audio_input_device: document.getElementById("audioDevice").value.trim(),
    audio_output_device: document.getElementById("audioOutputDevice").value.trim(),
    modem_profile: document.getElementById("modemProfile").value,
    tx_delay: optionalNumber("txDelay"),
    kiss_host: document.getElementById("kissHost").value,
    kiss_port: Number(document.getElementById("kissPort").value),
    kiss_transport: kissTransport.value,
    serial_port: serialPort.value.trim(),
    serial_baudrate: Number(document.getElementById("serialBaudrate").value),
    serial_hardware_id: serialHardwareId.value.trim(),
    raw_frame_logging: document.getElementById("rawFrameLogging").value === "true",
    direwolf_executable: document.getElementById("direwolfExecutable").value.trim(),
    radio_frequency_checked: document.getElementById("frequencyChecked").checked,
    ptt_vox_path_checked: document.getElementById("pttChecked").checked,
    ptt_mode: pttMode.value,
    ptt_serial_port: pttSerialPort.value.trim(),
    position_beacon_enabled: positionBeaconEnabled.checked,
    position_beacon_comment: document.getElementById("positionBeaconComment").value,
    position_beacon_interval_minutes:
      beaconInterval === "" && !positionBeaconEnabled.checked ? 10 : Number(beaconInterval),
    message_tx_enabled: document.getElementById("messageTxEnabled").checked,
    auto_ack_enabled: document.getElementById("autoAckEnabled").checked,
  };
}

async function validateSettings() {
  validateButton.disabled = true;
  setMessage("Validating settings…");
  try {
    await requestJson("/api/v1/config/validate", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(readForm()),
    });
    setMessage("Settings are valid. Save them to persist this configuration.", "success");
  } catch (error) {
    setMessage(error.message, "error");
  } finally {
    validateButton.disabled = false;
  }
}

async function refreshSerialPorts() {
  refreshSerialPortsButton.disabled = true;
  try {
    const payload = await requestJson("/api/v1/serial-ports");
    const options = document.getElementById("serialPortOptions");
    options.replaceChildren();
    for (const entry of payload.ports) {
      const option = document.createElement("option");
      option.value = entry.port;
      option.label = `${entry.port} · ${entry.description || entry.hardware_id}`;
      options.appendChild(option);
    }
    const selected = payload.ports.find((entry) => entry.port === serialPort.value);
    if (selected) serialHardwareId.value = selected.hardware_id || serialHardwareId.value;
    document.getElementById("serialPortsSummary").textContent = payload.ports.length
      ? `${payload.ports.length} serial port${payload.ports.length === 1 ? "" : "s"} available.`
      : "No serial ports are currently available.";
  } catch (error) {
    document.getElementById("serialPortsSummary").textContent = error.message;
  } finally {
    refreshSerialPortsButton.disabled = false;
  }
}

async function saveSettings(event) {
  event.preventDefault();
  saveButton.disabled = true;
  setMessage("Saving gateway settings…");
  try {
    const result = await requestJson("/api/v1/config", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(readForm()),
    });
    setConfig(result.config);
    setStatus(result.status);
    setMessage("Gateway settings saved.", "success");
  } catch (error) {
    setMessage(error.message, "error");
  } finally {
    saveButton.disabled = false;
  }
}

async function controlDirewolf(action) {
  const button = action === "start" ? startDirewolfButton : stopDirewolfButton;
  button.disabled = true;
  setMessage(`${action === "start" ? "Starting" : "Stopping"} Dire Wolf…`);
  let actionMessage = "";
  let actionLevel = "success";
  try {
    const result = await requestJson(`/api/v1/direwolf/${action}`, {
      method: "POST",
    });
    setStatus(result.status);
    if (action === "start" && result.status.direwolf.status !== "running") {
      actionMessage = `Dire Wolf exited during startup (code ${result.status.direwolf.exit_code ?? "unknown"}). Check its log.`;
      actionLevel = "error";
    } else {
      actionMessage = `Dire Wolf ${action === "start" ? "started" : "stopped"}.`;
    }
  } catch (error) {
    actionMessage = error.message;
    actionLevel = "error";
  } finally {
    await refresh({ clearMessage: false });
    if (actionMessage) setMessage(actionMessage, actionLevel);
  }
}

function levelClass(level) {
  if (level === null || level === undefined) return "";
  if (level < 20) return "level-low";
  if (level > 100) return "level-high";
  return "level-ok";
}

function packetDetails(entry) {
  if (entry.mode === "kiss") {
    return [
      entry.packet ? `decoded: ${entry.packet}` : "",
      entry.error ? `error: ${entry.error}` : "",
      entry.disposition ? `${entry.disposition}: ${entry.filter_reason || ""}` : "",
      entry.addressee ? `to: ${entry.addressee}` : "",
      entry.message_text ? `message: ${entry.message_text}${entry.message_id ? `{${entry.message_id}` : ""}` : "",
      entry.comment ? `comment: ${entry.comment}` : "",
      entry.raw_frame_hex ? `raw AX.25 hex: ${entry.raw_frame_hex}` : "",
    ].filter(Boolean).join(" · ");
  }
  const parts = [];
  if (entry.error) parts.push(`error: ${entry.error}`);
  if (entry.latitude && entry.longitude) parts.push(`${entry.latitude}, ${entry.longitude}`);
  if (entry.name) parts.push(entry.name);
  if (entry.status) parts.push(entry.status);
  if (entry.telemetry) parts.push(entry.telemetry);
  if (entry.comment) parts.push(entry.comment);
  return parts.join(" · ");
}

function packetTime(entry) {
  if (entry.mode === "kiss") {
    return entry.received_at_utc ? new Date(entry.received_at_utc).toLocaleTimeString() : "";
  }
  const seconds = Number(entry.utime);
  if (Number.isFinite(seconds) && seconds > 0) return new Date(seconds * 1000).toLocaleTimeString();
  return entry.isotime || "";
}

function renderPacketLog(payload) {
  const state = document.getElementById("packetLogState");
  const summary = document.getElementById("packetLogSummary");
  const rows = document.getElementById("packetLogRows");
  const serial = payload.mode === "kiss";
  state.textContent = payload.recording_error ? "Recording error" :
    serial ? "Persistent KISS log" : payload.logging_active
    ? "Logging"
    : (payload.direwolf_status === "running" ? "Restart Dire Wolf to enable logging" : "Dire Wolf stopped");
  summary.textContent = serial
    ? `${payload.file ? `${payload.file} · ` : ""}up to 2,000 receive events retained; newest first${payload.recording_error ? ` · ${payload.recording_error}` : ""}`
    : payload.file
    ? `${payload.file} · updated ${new Date(payload.updated_at_epoch * 1000).toLocaleTimeString()}`
    : `No packet log yet${payload.directory ? ` in ${payload.directory}` : ""}.`;
  rows.replaceChildren();
  if (!payload.entries.length) {
    const row = rows.insertRow();
    const cell = row.insertCell();
    cell.colSpan = 6;
    cell.textContent = "No packets logged yet.";
    return;
  }
  for (const entry of payload.entries) {
    if (serial) entry.mode = "kiss";
    const row = rows.insertRow();
    const cells = serial ? [
      [packetTime(entry), "mono"],
      [entry.station_callsign || "-", "mono"],
      [Array.isArray(entry.path) ? entry.path.join(", ") : "-", "mono"],
      ["-", "mono"],
      [entry.packet_type || entry.event_type || "-", "mono"],
      [packetDetails(entry), ""],
    ] : [
      [packetTime(entry), "mono"],
      [entry.source, "mono"],
      [entry.heard && entry.heard !== entry.source ? entry.heard : "direct", "mono"],
      [entry.level, `mono ${levelClass(entry.level_value)}`],
      [entry.dti, "mono"],
      [packetDetails(entry), ""],
    ];
    for (const [text, className] of cells) {
      const cell = row.insertCell();
      cell.textContent = text || "";
      if (className) cell.className = className;
    }
  }
}

let packetLogTimer = null;

async function refreshPacketLog() {
  try {
    const path = currentTransport === "serial"
      ? "/api/v1/kiss/packet-log?limit=100"
      : "/api/v1/direwolf/packet-log?limit=100";
    renderPacketLog(await requestJson(path));
  } catch (error) {
    document.getElementById("packetLogState").textContent = "Unavailable";
    document.getElementById("packetLogSummary").textContent = error.message;
  }
}

async function refreshTransmitLog() {
  const state = document.getElementById("transmitLogState");
  const summary = document.getElementById("transmitLogSummary");
  try {
    const [log, history] = await Promise.all([
      requestJson("/api/v1/direwolf/transmit-log?limit=100"),
      requestJson("/api/v1/transmit-history?limit=100"),
    ]);
    state.textContent = history.recording_error ? "Recording error" : "Available";
    summary.textContent = (history.recording_error ? `Some gateway events may be missing: ${history.recording_error}. ` : "") + (log.file_exists
      ? `Showing up to 100 recorded frames${log.tail_truncated ? " from the last 2 MiB of the console log" : ""}.`
      : "Dire Wolf has not created a console log yet.");
    const rows = document.getElementById("transmitLogRows");
    rows.replaceChildren();
    for (const entry of log.entries) {
      const cell = rows.insertRow().insertCell();
      cell.className = "mono";
      cell.textContent = entry.frame;
    }
    if (!log.entries.length) rows.insertRow().insertCell().textContent = "No outgoing frames recorded yet.";
    const messageRows = document.getElementById("outgoingMessageRows");
    messageRows.replaceChildren();
    for (const event of history.entries) {
      const message = event.detail;
      const row = messageRows.insertRow();
      const values = [
        new Date(event.recorded_at).toLocaleString(), event.kind,
        message.addressee, event.kind === "auto_ack" ? `ack${message.message_id}` : message.text, message.message_id,
        message.attempts == null ? "" : `${message.attempts} / ${message.max_attempts}`,
        message.error ? `${message.status}: ${message.error}` : message.status,
      ];
      for (const value of values) row.insertCell().textContent = value || "";
    }
    if (!history.entries.length) {
      const cell = messageRows.insertRow().insertCell();
      cell.colSpan = 7;
      cell.textContent = "No gateway events recorded yet.";
    }
  } catch (error) {
    state.textContent = "Unavailable";
    summary.textContent = error.message;
  }
}

function updatePacketLogTimer() {
  if (packetLogTimer !== null) clearInterval(packetLogTimer);
  packetLogTimer = document.getElementById("packetLogAutoRefresh").checked
    ? setInterval(() => { refreshPacketLog(); refreshTransmitLog(); }, 3000)
    : null;
}

refreshButton.addEventListener("click", refresh);
validateButton.addEventListener("click", validateSettings);
startDirewolfButton.addEventListener("click", () => controlDirewolf("start"));
stopDirewolfButton.addEventListener("click", () => controlDirewolf("stop"));
pttMode.addEventListener("change", updatePttFields);
kissTransport.addEventListener("change", updateTransportFields);
refreshSerialPortsButton.addEventListener("click", refreshSerialPorts);
positionBeaconEnabled.addEventListener("change", updatePositionBeaconFields);
form.addEventListener("submit", saveSettings);
document.getElementById("packetLogRefreshButton").addEventListener("click", () => { refreshPacketLog(); refreshTransmitLog(); });
document.getElementById("packetLogAutoRefresh").addEventListener("change", updatePacketLogTimer);
refresh();
refreshSerialPorts();
refreshPacketLog();
refreshTransmitLog();
updatePacketLogTimer();
