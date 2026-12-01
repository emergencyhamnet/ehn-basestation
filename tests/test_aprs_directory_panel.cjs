const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const test = require("node:test");
const vm = require("node:vm");

const source = fs.readFileSync(path.join(__dirname, "..", "ui", "static", "workbench-preview.js"), "utf8");
const bootstrap = source.lastIndexOf('document.querySelectorAll(".nav-item").forEach((button) => {');
assert.ok(bootstrap > 0);

function context() {
  const result = vm.createContext({});
  vm.runInContext(source.slice(0, bootstrap), result);
  vm.runInContext(`
    liveState.directory = {is_preview:false, users:[
      {user:{user_id:"alice",display_name:"Alice Example",status:"active"},
       identity:{display_name:"alice-1234"}, profile:{aprs:{revision:2,
         messages:[{input:"CHECK IN",response:"Saved notification",recipient1:"bob",cooldown:0}],positions:[]}},
       endpoints:[
         {endpoint_id:"alice-aprs",network:"APRS",native_address:"W1ABC",metadata:{note:"keep"}},
         {endpoint_id:"alice-aprs-9",network:"APRS",native_address:"W1ABC-9",enabled:true},
         {endpoint_id:"alice-sms",network:"SMS",native_address:"+15555550123"}
       ]},
      {user:{user_id:"bob",display_name:"Bob Example"},identity:{display_name:"bob-5678"},endpoints:[]}
    ]};
    liveState.directoryUi.selectedUserId = "alice";
  `, result);
  return result;
}

test("directory details show saved endpoint settings and expandable read-only APRS rules", () => {
  const ctx = context();
  vm.runInContext(`
    Object.assign(liveState.directory.users[0].endpoints[0], {
      enabled:false,verified:true,priority:0,capability_tags:"direct,<radio>",trust_level:"local",replication_class:"TRUSTED_STATION"
    });
    liveState.directory.users[0].profile.aprs.positions.push({
      type:"movement",distance:50,baseline:"explicit",baseline_latitude:0,baseline_longitude:-74,
      response:"Position alert",recipient1:"deleted",cooldown:0
    });
    getAprsSettingsPreviewDraft("alice").messages[0].input="UNSAVED";
  `, ctx);
  const screen = vm.runInContext('getScreenContent("directory")', ctx);
  assert.match(screen.body, /id="directoryDetailsScroll"[^>]+aria-label="Selected user details"/);
  assert.match(screen.body, /priority 0/);
  assert.match(screen.body, /Enabled for outbound<\/span><strong>No/);
  assert.match(screen.body, /Verified locally<\/span><strong>Yes/);
  assert.match(screen.body, /direct,&lt;radio&gt;/);
  assert.match(screen.body, /data-edit-aprs-settings="alice-aprs"/);
  assert.match(screen.body, /W1ABC-9|\+15555550123/);
  assert.match(screen.body, /<details id="directoryAprsRules"[^>]*>/);
  assert.equal((screen.body.match(/id="directoryAprsRules"/g) || []).length, 1);
  assert.match(screen.body, /Saved notification|CHECK IN/);
  assert.match(screen.body, /Baseline latitude \(WGS84\)<\/span><strong>0/);
  assert.match(screen.body, /Unavailable directory user: deleted/);
  assert.match(screen.body, /bob-5678 - Bob Example \(bob\)/);
  assert.doesNotMatch(screen.body, /UNSAVED|data-aprs-preview-field|id="aprsUserSettingsPreview"/);
  const html = fs.readFileSync(path.join(__dirname, "..", "ui", "static", "workbench-preview.html"), "utf8");
  assert.doesNotMatch(html, /data-screen="aprsDirectory"/);
  assert.match(html, /data-screen="directory"/);
});

test("Directory details and editor use the same canonical EHN Identity", () => {
  const ctx = context();
  vm.runInContext('liveState.directory.users[0].profile.identity={primary_identity_label:"stale-label"}', ctx);
  const details = vm.runInContext("buildDirectoryRecordSections(getSelectedDirectoryUser())", ctx);
  vm.runInContext('liveState.directoryUi.formMode="edit"', ctx);
  const editor = vm.runInContext("buildDirectoryEditor(getSelectedDirectoryUser())", ctx);
  assert.match(details, /EHN Identity<\/span><strong>alice-1234/);
  assert.match(details, /Display Name<\/span><strong>Alice Example/);
  assert.match(editor, /EHN Identity<input name="primary_identity_label" value="alice-1234"/);
  assert.match(editor, /Display Name<input name="display_name" value="Alice Example"/);
});

test("Meshtastic node and peer previews label the EHN Identity consistently", () => {
  const ctx = context();
  const markup = vm.runInContext(`
    liveState.meshtasticGateway={details:{observed_nodes:[{node_id:"!123",long_name:"Radio"}]}};
    liveState.meshtasticDirectoryPeers=[{node_id:"!123",identity_label:"alice-1234",display_name:"Alice Example"}];
    let markup="";
    appendMeshtasticDetailSections({
      querySelectorAll:()=>[], querySelector:()=>null,
      insertAdjacentHTML:(where, html)=>{markup+=html}
    });
    markup;
  `, ctx);
  assert.equal((markup.match(/<th>EHN Identity<\/th>/g) || []).length, 2);
  assert.doesNotMatch(markup, /<th>Identity Label<\/th>/);
  assert.match(markup, /alice-1234/);
});

test("Basestation overview displays all gateway connections and read-only boot states", () => {
  const ctx = context();
  vm.runInContext(`
    liveState.apiAvailable=true;
    liveState.meshcoreGateway={connected:true,status:"connected"};
    liveState.meshtasticGateway={available:true,gateway:{connected:true,status:"connected"}};
    liveState.aprsRfGateway={enabled:true,connected:true,packet_count:2};
    liveState.smsGateway={gateway:{status:"connected_idle",phone_link_state:"connected"}};
    liveState.basestationProcesses={processes:[
      {id:"workbench",status:"running",control_available:false},
      {id:"helper",status:"running_unmanaged",control_available:false},
      {id:"stopped",status:"stopped",control_available:true}
    ],services:{items:[
      {unit:"ehn-aprs-gateway.service",scope:"user",load_state:"loaded",active_state:"active",sub_state:"running",boot_state:"disabled"},
      {unit:"missing.service",scope:"user",load_state:"not-found"}
    ]}};
  `, ctx);
  const body = vm.runInContext("buildBasestationScreen().body", ctx);
  assert.match(body, /Gateway Connections/);
  assert.match(body, /Meshtastic<\/span><strong>connected/);
  assert.match(body, /APRS RF<\/span><strong>connected/);
  assert.match(body, /ehn-aprs-gateway\.service/);
  assert.match(body, /<td>disabled<\/td>/);
  assert.doesNotMatch(body, /missing\.service|Gateway Registrations/);
  assert.match(body, /Running<\/span><strong>2/);
  assert.match(body, /Controllable<\/span><strong>1/);
});

test("Basestation overview shows unknown and unavailable rather than stale gateway status", () => {
  const ctx = context();
  vm.runInContext(`
    liveState.apiAvailable=true;
    liveState.meshtasticGateway={available:true,gateway:{connected:true}};
    liveState.meshtasticRefreshError="offline";
    liveState.aprsRfGateway={enabled:true,connected:true};
    liveState.aprsRfRefreshError="offline";
  `, ctx);
  const body = vm.runInContext("buildBasestationScreen().body", ctx);
  assert.match(body, /Meshtastic<\/span><strong>unavailable/);
  assert.match(body, /APRS RF<\/span><strong>unavailable/);
  assert.match(body, /MeshCore<\/span><strong>unknown/);
  assert.match(body, /Meshtastic process mode is unavailable/);
});

test("Basestation overview shows the standalone Meshtastic mode and inbox warnings", () => {
  const ctx = context();
  vm.runInContext(`
    liveState.apiAvailable=true;
    liveState.basestationProcesses={meshtastic_mode:"standalone"};
    liveState.meshtasticGateway={available:true,gateway:{connected:true,status:"connected",inbox:{low_storage:true}}};
  `, ctx);
  const body = vm.runInContext("buildBasestationScreen().body", ctx);
  assert.match(body, /Meshtastic uses a separate gateway process/);
  assert.match(body, /inbox storage low/);
});

test("APRS rules stay accessible without an endpoint but an empty profile does not add APRS to other users", () => {
  const ctx = context();
  vm.runInContext(`
    liveState.directory.users[0].endpoints = liveState.directory.users[0].endpoints.filter(endpoint=>endpoint.network!=="APRS");
    liveState.directory.users[1].profile={aprs:{messages:[],positions:[]}};
  `, ctx);
  assert.match(vm.runInContext("buildDirectoryRecordSections(liveState.directory.users[0])", ctx), /id="directoryAprsRules"/);
  assert.doesNotMatch(vm.runInContext("buildDirectoryRecordSections(liveState.directory.users[1])", ctx), /id="directoryAprsRules"/);
});

function directoryScrollContext() {
  const ctx = context();
  vm.runInContext(`
    liveState.activeScreen="directory";liveState.directoryUi.formMode="view";
    const elements={};
    const document={activeElement:null,getElementById:id=>elements[id] || null,querySelectorAll:()=>[]};
    function replacePane(id) {
      const summary={focus(){document.activeElement=this;}};
      const rules={open:false,querySelector:selector=>selector==="summary"?summary:null};
      elements.directoryDetailsScroll={scrollTop:0,getAttribute:()=>id,
        querySelector:selector=>selector==="#directoryAprsRules"?rules:null,
        focus(){document.activeElement=this;}};
      return rules;
    }
    for (const id of ["workspaceEyebrow","workspaceTitle","workspaceIntro","workspaceActions"]) elements[id]={};
    elements.workspaceBody={set innerHTML(value){document.activeElement=null;replacePane(liveState.directoryUi.selectedUserId);}};
    renderRailDetails=()=>{};updateRailSummary=()=>{};updateEventStrip=()=>{};attachScreenHandlers=()=>{};
    const rules=replacePane("alice");rules.open=true;
    elements.directoryDetailsScroll.scrollTop=180;
    rules.querySelector("summary").focus();
    fetchJson=async path=>path==="/api/directory"?liveState.directory:{};
  `, ctx);
  return ctx;
}

test("automatic refresh preserves selected user's scroll, expanded rules and keyboard focus", async () => {
  const ctx = directoryScrollContext();
  await vm.runInContext("loadLiveState()", ctx);
  assert.equal(vm.runInContext("elements.directoryDetailsScroll.scrollTop", ctx), 180);
  assert.equal(vm.runInContext('elements.directoryDetailsScroll.querySelector("#directoryAprsRules").open', ctx), true);
  assert.equal(vm.runInContext('document.activeElement === elements.directoryDetailsScroll.querySelector("#directoryAprsRules").querySelector("summary")', ctx), true);
});

test("selecting a different user starts at the top without carrying expanded rules", () => {
  const ctx = directoryScrollContext();
  vm.runInContext('liveState.directoryUi.selectedUserId="bob";renderScreen("directory")', ctx);
  assert.equal(vm.runInContext("elements.directoryDetailsScroll.scrollTop", ctx), 0);
  assert.equal(vm.runInContext('elements.directoryDetailsScroll.querySelector("#directoryAprsRules").open', ctx), false);
});

test("full APRS editor uses Directory mode and selected user's endpoint only", () => {
  const ctx = context();
  vm.runInContext('liveState.directoryUi.formMode="aprs";liveState.directoryUi.aprsEndpointId="alice-aprs-9"', ctx);
  const screen = vm.runInContext('getScreenContent("directory")', ctx);
  assert.equal(screen.eyebrow, "Directory");
  assert.equal(screen.bodyClass, "workspace-stack");
  assert.match(screen.body, /W1ABC-9/);
  assert.match(screen.body, /Saved notification/);
  assert.match(screen.body, /1\. APRS Identity|2\. Message Rules|3\. Position Rules/);
  assert.match(screen.actions, /Back to user details/);
  assert.doesNotMatch(screen.body, /User Directory|Personal/);
});

test("user editor offers automation events without explanatory message", () => {
  const ctx = context();
  vm.runInContext('liveState.directoryUi.formMode="edit"', ctx);
  const existing = vm.runInContext("buildDirectoryEditor(getSelectedDirectoryUser())", ctx);
  assert.doesNotMatch(existing, /Message and position rules have a separate editor|An APRS callsign-SSID is required/);
  assert.match(existing, /type="button" id="directoryOpenAprsButton"/);
  vm.runInContext('liveState.directoryUi.selectedUserId="bob"', ctx);
  const noEndpoint = vm.runInContext("buildDirectoryEditor(getSelectedDirectoryUser())", ctx);
  assert.match(noEndpoint, /id="directoryOpenAprsButton"/);
  assert.match(noEndpoint, /name="endpoint_address_APRS"/);
  assert.doesNotMatch(noEndpoint, /data-aprs-preview-field/);
});

test("permanent delete shortcut appears only for rejected saved users", () => {
  const ctx = context();
  vm.runInContext('liveState.directoryUi.formMode="edit"', ctx);
  assert.doesNotMatch(vm.runInContext("buildDirectoryEditor(getSelectedDirectoryUser())", ctx), /id="deleteRejectedDirectoryButton"/);
  vm.runInContext('liveState.directory.users[0].user.status="rejected"', ctx);
  assert.match(vm.runInContext("buildDirectoryEditor(getSelectedDirectoryUser())", ctx), /id="deleteRejectedDirectoryButton"/);
  vm.runInContext('liveState.directory.is_preview=true', ctx);
  assert.match(vm.runInContext("buildDirectoryEditor(getSelectedDirectoryUser())", ctx), /id="deleteRejectedDirectoryButton" disabled/);
  vm.runInContext('liveState.directoryUi.formMode="add"', ctx);
  assert.doesNotMatch(vm.runInContext("buildDirectoryEditor(getSelectedDirectoryUser())", ctx), /id="deleteRejectedDirectoryButton"/);
});

test("preview records and deleted endpoints cannot open a live settings editor", () => {
  const ctx = context();
  vm.runInContext('liveState.directoryUi.formMode="aprs";liveState.directoryUi.aprsEndpointId="missing"', ctx);
  assert.match(vm.runInContext("buildDirectoryScreen().body", ctx), /endpoint is unavailable/);
  vm.runInContext('liveState.directoryUi.aprsEndpointId="alice-aprs";liveState.directory.is_preview=true', ctx);
  assert.match(vm.runInContext("buildDirectoryScreen().body", ctx), /endpoint is unavailable/);
  assert.match(vm.runInContext("buildDirectoryRecordSections(getSelectedDirectoryUser())", ctx), /data-edit-aprs-settings="alice-aprs" disabled/);
});

test("normal directory handler opens full editor with selected endpoint and Back returns to user", () => {
  const ctx = context();
  vm.runInContext(`
    const handlers = {};
    const document = {
      getElementById: id => id === "backFromAprsSettingsButton"
        ? {addEventListener:(event,callback)=>{handlers.back=callback;}} : null,
      querySelectorAll: selector => selector === "[data-edit-aprs-settings]"
        ? [{getAttribute:()=>"alice-aprs-9",addEventListener:(event,callback)=>{handlers.open=callback;}}] : [],
    };
    let rendered;
    renderScreen = screen => { rendered = screen; };
    attachScreenHandlers("directory");
    handlers.open();
  `, ctx);
  assert.equal(vm.runInContext("liveState.directoryUi.formMode", ctx), "aprs");
  assert.equal(vm.runInContext("liveState.directoryUi.aprsEndpointId", ctx), "alice-aprs-9");
  vm.runInContext('attachScreenHandlers("directory");handlers.back()', ctx);
  assert.equal(vm.runInContext("liveState.directoryUi.formMode", ctx), "view");
  assert.equal(vm.runInContext("liveState.directoryUi.selectedUserId", ctx), "alice");
});

test("drafts hydrate saved revision and preserve unsaved edits separately per EHN user", () => {
  const ctx = context();
  vm.runInContext('getAprsSettingsPreviewDraft("alice").messages[0].input="UNSAVED";liveState.directory.users[0].profile.aprs.revision=3', ctx);
  assert.equal(vm.runInContext('getAprsSettingsPreviewDraft("alice").revision', ctx), 2);
  assert.equal(vm.runInContext('getAprsSettingsPreviewDraft("alice").messages[0].input', ctx), "UNSAVED");
  assert.equal(vm.runInContext('liveState.directory.users[0].profile.aprs.messages[0].input', ctx), "CHECK IN");
  assert.equal(vm.runInContext('getAprsSettingsPreviewDraft("bob").messages.length', ctx), 0);
});

test("multiple message and position rules each offer up to three canonical EHN recipients", () => {
  const ctx = context();
  vm.runInContext(`
    liveState.directoryUi.formMode="aprs";liveState.directoryUi.aprsEndpointId="alice-aprs";
    getAprsSettingsPreviewDraft("alice").messages.push({});
    getAprsSettingsPreviewDraft("alice").positions.push({type:"proximity"});
  `, ctx);
  const body = vm.runInContext("buildDirectoryScreen().body", ctx);
  assert.match(body, /Message entry 2/);
  assert.match(body, /Position entry 1/);
  assert.equal((body.match(/No recipient selected/g) || []).length, 9);
  assert.match(body, /value="bob" selected/);
  assert.match(body, /Save APRS user settings/);
  assert.match(body, /Enable rule - execution not implemented/);
});

test("position conditions show relevant fields and retain coordinate zero", () => {
  const ctx = context();
  const body = vm.runInContext('buildAprsPositionPreviewFields({type:"proximity",latitude:0,longitude:0}, "positions:0")', ctx);
  assert.match(body, /Center latitude/);
  assert.match(body, /value="0"/);
  assert.doesNotMatch(body, /Movement baseline|Not-observed timeout/);
  assert.match(vm.runInContext('buildAprsPositionPreviewFields({type:"movement",baseline:"explicit"}, "positions:0")', ctx), /Baseline latitude/);
  assert.doesNotMatch(vm.runInContext('buildAprsPositionPreviewFields({type:"not_observed"}, "positions:0")', ctx), /latitude|radius/);
});

test("save payload drops irrelevant fields, keeps revision and forces execution off", () => {
  const ctx = context();
  const payload = JSON.parse(vm.runInContext(`JSON.stringify(aprsSettingsSavePayload({
    revision:3,messages:[],positions:[{type:"not_observed",timeout:60,latitude:42,distance:100,
    response:"Report",recipient1:"bob",cooldown:0}]
  }))`, ctx));
  assert.equal(payload.revision, 3);
  assert.equal(payload.execution_enabled, false);
  assert.equal(payload.positions[0].cooldown, 0);
  assert.equal(payload.positions[0].latitude, undefined);
});

test("deleted recipients remain visible and text is HTML escaped", () => {
  const ctx = context();
  const body = vm.runInContext('buildAprsPreviewResponse({recipient1:"deleted",response:"<script>bad</script>"}, "messages:0")', ctx);
  assert.match(body, /Unavailable directory user: deleted/);
  assert.doesNotMatch(body, /<script>/);
});

test("reload uses only canonical directory API and reports failures without dropping drafts", async () => {
  const ctx = context();
  vm.runInContext('let requested;fetchJson=async path=>{requested=path;return {users:[],is_preview:false};}', ctx);
  await vm.runInContext("refreshAprsDirectory()", ctx);
  assert.equal(vm.runInContext("requested", ctx), "/api/directory");
  vm.runInContext('fetchJson=async()=>{throw new Error("offline");}', ctx);
  await vm.runInContext("refreshAprsDirectory()", ctx);
  assert.equal(vm.runInContext("liveState.directoryRefreshError", ctx), "offline");
});

test("general directory editing preserves unshown endpoints and metadata when opened from APRS", async () => {
  const ctx = context();
  vm.runInContext(`
    liveState.directoryUi.formMode="edit";liveState.directoryUi.aprsEndpointId="alice-aprs";
    const values={display_name:"Alice",endpoint_id_APRS:"alice-aprs",endpoint_address_APRS:"W1ABC-7",
      endpoint_id_SMS:"alice-sms",endpoint_address_SMS:"+15555550123"};
    class FormData {get(name){return values[name]??null;}}
    let submit;
    const form={addEventListener:(event,callback)=>{if(event==="submit")submit=callback;}};
    const document={getElementById:id=>id==="directoryEditorForm"?form:null,querySelectorAll:()=>[]};
    let saved;
    saveDirectoryUser=async payload=>{saved=payload;return {};};
    loadLiveState=async()=>{};
    attachScreenHandlers("directory");
  `, ctx);
  await vm.runInContext("submit({preventDefault(){}})", ctx);
  const endpoints = JSON.parse(vm.runInContext("JSON.stringify(saved.endpoints)", ctx));
  assert.equal(endpoints.length, 3);
  assert.deepEqual(endpoints.find(row => row.endpoint_id === "alice-aprs").metadata, { note: "keep" });
  assert.equal(endpoints.find(row => row.endpoint_id === "alice-aprs-9").enabled, true);
});

function automationFormContext() {
  const ctx = context();
  vm.runInContext(`
    liveState.activeScreen="directory";liveState.directoryUi.formMode="edit";
    const values={display_name:"Changed name",endpoint_id_APRS:"alice-aprs-9",endpoint_address_APRS:"w1abc-09"};
    class FormData {get(name){return values[name]??null;}}
    let submit, openAutomation, focused=false, saved, rendered;
    const status={}, saveStatus={}, saveButton={disabled:false}, disabledControl={disabled:true};
    const form={addEventListener:(event,callback)=>{if(event==="submit")submit=callback;},
      querySelectorAll:()=>[saveButton,disabledControl],
      reportValidity:()=>true,elements:{namedItem:()=>({focus:()=>{focused=true;}})}};
    const document={getElementById:id=>id==="directoryEditorForm"
      ?form
      :id==="directoryAutomationStatus"?status
      :id==="directorySaveStatus"?saveStatus
      :id==="directoryOpenAprsButton"?{addEventListener:(event,callback)=>{openAutomation=callback;}}:null,querySelectorAll:()=>[]};
    renderScreen=screen=>{rendered=screen;};
    saveDirectoryUser=async payload=>{
      saved=payload;
      const entry=JSON.parse(JSON.stringify(liveState.directory.users[0]));
      entry.user.display_name=payload.user.display_name;
      return {entry,message:"Saved"};
    };
    fetchJson=async()=>liveState.directory;
    attachScreenHandlers("directory");
    const automationSubmit={preventDefault(){}};
  `, ctx);
  return ctx;
}

test("Directory blocks verification until an EHN Identity is assigned", async () => {
  const ctx = automationFormContext();
  vm.runInContext(`
    liveState.directory.users[0].user.user_id="user-0123456789ab";
    liveState.directory.users[0].user.retention_class="FIELD_OBSERVED";
    liveState.directoryUi.selectedUserId="user-0123456789ab";
    values.primary_identity_label="user-0123456789ab";
    values.endpoint_verified_APRS="on";
  `, ctx);
  await vm.runInContext("submit(automationSubmit)", ctx);
  assert.equal(vm.runInContext("saved", ctx), undefined);
  assert.match(vm.runInContext("saveStatus.textContent", ctx), /Assign an EHN Identity/);
  vm.runInContext('values.primary_identity_label="alice-1234"', ctx);
  await vm.runInContext("submit(automationSubmit)", ctx);
  assert.equal(vm.runInContext("saved.identity.display_name", ctx), "alice-1234");
  assert.equal(vm.runInContext("saved.endpoints[0].verified", ctx), true);
});

test("save shows pending feedback, prevents duplicate saves, and renders success without waiting for refresh", async () => {
  const ctx = automationFormContext();
  vm.runInContext(`
    let finishSave, finishRefresh, calls=0;
    saveDirectoryUser=()=>{calls++;return new Promise(resolve=>{finishSave=resolve;});};
    fetchJson=()=>new Promise(resolve=>{finishRefresh=resolve;});
    let saving=submit(automationSubmit);
    submit(automationSubmit);
  `, ctx);
  assert.equal(vm.runInContext("calls", ctx), 1);
  assert.equal(vm.runInContext("saveStatus.textContent", ctx), "Saving user...");
  assert.equal(vm.runInContext("saveButton.disabled", ctx), true);
  vm.runInContext('finishSave({entry:liveState.directory.users[0],message:"Saved"})', ctx);
  await new Promise(resolve => setImmediate(resolve));
  assert.equal(vm.runInContext("rendered", ctx), "directory");
  assert.equal(vm.runInContext("liveState.directoryUi.formMode", ctx), "view");
  assert.equal(vm.runInContext("liveState.directoryUi.message", ctx), "Saved");
  assert.match(vm.runInContext("buildDirectoryScreen().body", ctx), /role="status">Saved/);
  vm.runInContext("finishRefresh(liveState.directory)", ctx);
  await vm.runInContext("saving", ctx);
  assert.equal(vm.runInContext("saveButton.disabled", ctx), false);
  assert.equal(vm.runInContext("disabledControl.disabled", ctx), true);
});

test("save failure preserves edits and displays an actionable error", async () => {
  const ctx = automationFormContext();
  vm.runInContext('saveDirectoryUser=async()=>{throw new Error("Cannot save");}', ctx);
  await vm.runInContext("submit(automationSubmit)", ctx);
  assert.equal(vm.runInContext("saveStatus.textContent", ctx), "Cannot save");
  assert.equal(vm.runInContext("saveButton.disabled", ctx), false);
  assert.equal(vm.runInContext("values.display_name", ctx), "Changed name");
  assert.equal(vm.runInContext("rendered", ctx), undefined);
});

test("directory refresh failure warns after save and does not erase the saved entry", async () => {
  const ctx = automationFormContext();
  vm.runInContext('fetchJson=async()=>{throw new Error("offline");}', ctx);
  await vm.runInContext("submit(automationSubmit)", ctx);
  assert.match(vm.runInContext("liveState.directoryUi.message", ctx), /Saved.*Refresh warning: offline/);
  assert.equal(vm.runInContext("liveState.directory.users[0].user.display_name", ctx), "Changed name");
});

test("a save refresh cannot rerender a newly opened editor", async () => {
  const ctx = automationFormContext();
  vm.runInContext('let finishRefresh;fetchJson=()=>new Promise(resolve=>{finishRefresh=resolve;});let saving=submit(automationSubmit);', ctx);
  await new Promise(resolve => setImmediate(resolve));
  vm.runInContext('rendered=undefined;liveState.directoryUi.formMode="edit";finishRefresh(liveState.directory)', ctx);
  await vm.runInContext("saving", ctx);
  assert.equal(vm.runInContext("rendered", ctx), undefined);
  assert.equal(vm.runInContext("liveState.directoryUi.formMode", ctx), "edit");
});

test("an older Workbench refresh cannot overwrite the saved directory entry", async () => {
  const ctx = automationFormContext();
  vm.runInContext(`
    const oldDirectory=JSON.parse(JSON.stringify(liveState.directory));
    let finishOther;
    const otherRequests=new Promise(resolve=>{finishOther=resolve;});
    fetchJson=path=>path==="/api/directory"?Promise.resolve(oldDirectory):otherRequests;
    updateEventStrip=()=>{};updateRailSummary=()=>{};
    let oldRefresh=refreshLiveState();
    fetchJson=async()=>liveState.directory;
  `, ctx);
  await vm.runInContext("submit(automationSubmit)", ctx);
  vm.runInContext("finishOther({})", ctx);
  await vm.runInContext("oldRefresh", ctx);
  assert.equal(vm.runInContext("liveState.directory.users[0].user.display_name", ctx), "Changed name");
});

test("saving after navigation updates data without taking over the new editor", async () => {
  const ctx = automationFormContext();
  vm.runInContext(`
    let finishSave;
    saveDirectoryUser=()=>new Promise(resolve=>{finishSave=resolve;});
    let saving=submit(automationSubmit);
    liveState.directoryUi.selectedUserId="bob";
    liveState.directoryUi.formMode="edit";
    document.getElementById=id=>null;
    const entry=JSON.parse(JSON.stringify(liveState.directory.users[0]));
    entry.user.display_name="Saved Alice";
    finishSave({entry,message:"Saved"});
  `, ctx);
  await vm.runInContext("saving", ctx);
  assert.equal(vm.runInContext("liveState.directory.users[0].user.display_name", ctx), "Saved Alice");
  assert.equal(vm.runInContext("liveState.directoryUi.selectedUserId", ctx), "bob");
  assert.equal(vm.runInContext("liveState.directoryUi.formMode", ctx), "edit");
  assert.equal(vm.runInContext("rendered", ctx), undefined);
});

test("rejected-user delete shortcut uses the existing confirmed permanent delete", async () => {
  const ctx = context();
  vm.runInContext(`
    liveState.directory.users[0].user.status="rejected";
    let shortcut, question, deleted;
    const document={getElementById:id=>id==="deleteRejectedDirectoryButton"
      ? {addEventListener:(event,callback)=>{shortcut=callback;}} : null,querySelectorAll:()=>[]};
    const window={confirm:message=>{question=message;return true;}};
    deleteDirectoryUser=async id=>{deleted=id;return {message:"Deleted"};};
    fetchJson=async()=>liveState.directory;
    renderScreen=()=>{};
    attachScreenHandlers("directory");
  `, ctx);
  await vm.runInContext("shortcut()", ctx);
  assert.match(vm.runInContext("question", ctx), /Permanently delete Alice Example.*endpoints.*cannot be undone/);
  assert.equal(vm.runInContext("deleted", ctx), "alice");
  assert.equal(vm.runInContext("liveState.directoryUi.message", ctx), "Deleted");
  assert.equal(vm.runInContext('liveState.directory.users.some(entry=>entry.user.user_id==="alice")', ctx), false);
});

test("cancelled or failed deletion keeps the editor and its unsaved fields", async () => {
  const ctx = context();
  vm.runInContext(`
    liveState.activeScreen="directory";liveState.directoryUi.formMode="edit";
    let shortcut, confirmed=false, calls=0, rendered;
    const status={}, editor={querySelectorAll:()=>[],addEventListener:()=>{}};
    const deleteButton={textContent:"Delete User",addEventListener:(event,callback)=>{shortcut=callback;}};
    const document={getElementById:id=>id==="deleteRejectedDirectoryButton"?deleteButton
      :id==="directoryEditorForm"?editor:id==="directorySaveStatus"?status:null,querySelectorAll:()=>[]};
    const window={confirm:()=>confirmed};
    deleteDirectoryUser=async()=>{calls++;throw new Error("Delete failed");};
    renderScreen=()=>{rendered=true;};
    attachScreenHandlers("directory");
  `, ctx);
  await vm.runInContext("shortcut()", ctx);
  assert.equal(vm.runInContext("calls", ctx), 0);
  vm.runInContext("confirmed=true", ctx);
  await vm.runInContext("shortcut()", ctx);
  assert.equal(vm.runInContext("status.textContent", ctx), "Delete failed");
  assert.equal(vm.runInContext("liveState.directoryUi.formMode", ctx), "edit");
  assert.equal(vm.runInContext("rendered", ctx), undefined);
  assert.equal(vm.runInContext("deleteButton.disabled", ctx), undefined);
});

test("Edit Automation Events saves user edits and opens the same editor with normalized APRS address", async () => {
  const ctx = automationFormContext();
  await vm.runInContext("openAutomation(automationSubmit)", ctx);
  assert.equal(vm.runInContext("saved.user.display_name", ctx), "Changed name");
  assert.equal(vm.runInContext("saved.endpoints.length", ctx), 3);
  assert.equal(vm.runInContext("liveState.directoryUi.formMode", ctx), "aprs");
  assert.equal(vm.runInContext("liveState.directoryUi.aprsEndpointId", ctx), "alice-aprs-9");
  assert.equal(vm.runInContext("rendered", ctx), "directory");
});

test("automation button requires APRS address without saving or losing user edits", async () => {
  const ctx = automationFormContext();
  vm.runInContext('values.endpoint_address_APRS=""', ctx);
  await vm.runInContext("openAutomation(automationSubmit)", ctx);
  assert.equal(vm.runInContext("saved", ctx), undefined);
  assert.equal(vm.runInContext("focused", ctx), true);
  assert.match(vm.runInContext("status.textContent", ctx), /Enter an APRS callsign-SSID/);
  assert.equal(vm.runInContext("liveState.directoryUi.formMode", ctx), "edit");
});

test("failed user save does not open automation editor or rerender away unsaved fields", async () => {
  const ctx = automationFormContext();
  vm.runInContext('saveDirectoryUser=async()=>{throw new Error("Cannot save");}', ctx);
  await vm.runInContext("openAutomation(automationSubmit)", ctx);
  assert.equal(vm.runInContext("rendered", ctx), undefined);
  assert.equal(vm.runInContext("status.textContent", ctx), "Cannot save");
  assert.equal(vm.runInContext("values.display_name", ctx), "Changed name");
  assert.equal(vm.runInContext("liveState.directoryUi.formMode", ctx), "edit");
});

function editorContext() {
  const ctx = context();
  vm.runInContext(`
    liveState.activeScreen="directory";liveState.directoryUi.formMode="aprs";
    liveState.directoryUi.aprsEndpointId="alice-aprs";
    const handlers={};
    const document={getElementById:id=>({querySelectorAll:()=>[],
      addEventListener:(event,callback)=>{handlers[id]=callback;}})};
    let renders=0;
    renderDirectoryAprsEditor=()=>{renders+=1;};
    attachScreenHandlers("directory");
  `, ctx);
  return ctx;
}

test("saving uses persistent API, keeps disabled execution and refreshes saved revision", async () => {
  const ctx = editorContext();
  vm.runInContext(`
    let request;
    fetchJson=async(path,options)=>{
      request={path,payload:JSON.parse(options.body)};
      const entry=JSON.parse(JSON.stringify(liveState.directory.users[0]));
      entry.profile.aprs={...request.payload.settings,revision:3};
      return {ok:true,entry,message:"Saved with execution disabled"};
    };
  `, ctx);
  await vm.runInContext('handlers.saveAprsSettingsButton()', ctx);
  assert.equal(vm.runInContext("request.path", ctx), "/api/directory/aprs-settings");
  assert.equal(vm.runInContext("request.payload.settings.execution_enabled", ctx), false);
  assert.equal(vm.runInContext('getAprsSettingsPreviewDraft("alice").revision', ctx), 3);
  assert.equal(vm.runInContext('getAprsSettingsPreviewDraft("alice").pending', ctx), false);
});

test("failed saves retain drafts; discard reloads saved rules", async () => {
  const ctx = editorContext();
  vm.runInContext('getAprsSettingsPreviewDraft("alice").messages[0].input="DRAFT";fetchJson=async()=>{throw new Error("Conflict");}', ctx);
  await vm.runInContext('handlers.saveAprsSettingsButton()', ctx);
  assert.equal(vm.runInContext('getAprsSettingsPreviewDraft("alice").messages[0].input', ctx), "DRAFT");
  assert.equal(vm.runInContext('getAprsSettingsPreviewDraft("alice").status', ctx), "Conflict");
  vm.runInContext('fetchJson=async()=>liveState.directory', ctx);
  await vm.runInContext('handlers.discardAprsSettingsButton()', ctx);
  assert.equal(vm.runInContext('getAprsSettingsPreviewDraft("alice").messages[0].input', ctx), "CHECK IN");
});

test("an async save finishing after Back does not replace the compact view", async () => {
  const ctx = editorContext();
  vm.runInContext('let finish;fetchJson=()=>new Promise(resolve=>{finish=resolve;});let saving=handlers.saveAprsSettingsButton()', ctx);
  vm.runInContext('liveState.directoryUi.formMode="view";finish({ok:true,entry:liveState.directory.users[0],message:"Saved"})', ctx);
  await vm.runInContext("saving", ctx);
  assert.equal(vm.runInContext("renders", ctx), 1);
});

function composerContext(fieldId) {
  const ctx = context();
  vm.runInContext(`
    liveState.activeScreen="aprsGateway";
    liveState.aprsComposer={addressee:"N0CALL-7",body:"Draft message"};
    let renders=0, disableComposer=false;
    const elements={};
    const document={
      activeElement:null,
      getElementById:id=>elements[id] || null,
      querySelectorAll:()=>[],
    };
    const window={scrollX:0,scrollY:240,scrollTo(x,y){this.scrollX=x;this.scrollY=y;}};
    function replaceFields() {
      for (const [id,value] of [
        ["aprsSendRecipient",liveState.aprsComposer.addressee],
        ["aprsSendMessage",liveState.aprsComposer.body],
      ]) {
        elements[id]={
          id,value,disabled:disableComposer,selectionStart:0,selectionEnd:0,
          selectionDirection:"none",scrollTop:0,scrollLeft:0,
          closest:()=>elements.aprsSendForm,
          focus(){document.activeElement=this;},
          setSelectionRange(start,end,direction){
            this.selectionStart=start;this.selectionEnd=end;this.selectionDirection=direction;
          },
        };
      }
    }
    for (const id of ["workspaceEyebrow","workspaceTitle","workspaceIntro","workspaceActions","aprsSendForm"]) elements[id]={};
    elements.workspaceBody={
      set innerHTML(value){renders+=1;document.activeElement=null;replaceFields();},
    };
    getScreenContent=()=>({bodyClass:"workspace-stack",body:"updated panel",actions:""});
    renderRailDetails=()=>{};
    updateRailSummary=()=>{};
    updateEventStrip=()=>{};
    attachScreenHandlers=()=>{};
    fetchJson=async()=>({users:[],is_preview:false});
    replaceFields();
  `, ctx);
  vm.runInContext(`
    const originalField=elements[${JSON.stringify(fieldId)}];
    originalField.focus();
    originalField.setSelectionRange(2,5,"backward");
    originalField.scrollTop=20;
    originalField.scrollLeft=8;
  `, ctx);
  return ctx;
}

test("APRS workbench shows serial transport and TNC-submission diagnostics", () => {
  const ctx = context();
  vm.runInContext(`
    liveState.aprsRfGateway = {
      enabled:true, connected:true, status:"connected", api_version:1,
      transport:"serial", station_callsign:"N0ZZ", ssid:10, station_address:"N0ZZ-10",
      frequency_mhz:144.39, packet_count:3, valid_ax25_frames:2, invalid_ax25_frames:1,
      decode_errors:1, position_count:0, events:[], directed_messages:[],
      outbound_messages:[], message_tx_enabled:true, auto_ack_enabled:true,
      kiss_transport:{
        status:"connected", endpoint:"COM17", hardware_description:"kv4p HT",
        frames_received:4, frames_transmitted:1, reconnect_attempts:2
      }
    };
  `, ctx);
  const screen = vm.runInContext("buildAprsGatewayScreen()", ctx);
  assert.match(screen.body, /USB Serial KISS/);
  assert.match(screen.body, /COM17/);
  assert.match(screen.body, /KISS RX \/ TX/);
  assert.match(screen.body, /Submitted to TNC/);
});

test("APRS workbench shows durable per-recipient delivery states even when the gateway is offline", () => {
  const ctx = context();
  vm.runInContext(`
    liveState.aprsRfGateway = {
      enabled:true, connected:false, status:"unavailable", api_error:"Gateway offline",
      ehn_routing_enabled:false,
      ehn_outbound_deliveries:["queued","submitting","submitted","acked","rejected","no_ack","failed","cancelled","uncertain"].map((state,index)=>({
        delivery_id:"delivery-"+index, sender_user_id:"sender", target_user_id:"recipient-"+index,
        addressee:"W1ABC-7", conversation_scope:index ? "group" : "single",
        message_text:"<hello>", state, detail:"<detail>"
      }))
    };
  `, ctx);
  const screen = vm.runInContext("buildAprsGatewayScreen()", ctx);
  for (const text of [
    "Gateway offline", "Routing off", "Queued", "Submitting to gateway", "Submitted · awaiting outcome",
    "ACK received", "Rejected by recipient", "No ACK after retries", "Failed", "Cancelled", "Submission uncertain",
    "recipient-8", "Direct", "Group", "&lt;hello&gt;", "&lt;detail&gt;", "not that the message was read",
  ]) assert.ok(screen.body.includes(text), text);
  assert.doesNotMatch(screen.body, /<hello>|<detail>/);
});

test("APRS workbench shows escaped inbound forwarding outcomes", () => {
  const ctx = context();
  vm.runInContext(`
    liveState.aprsRfGateway = {
      enabled:true, accepted_messages:[{
        sender_endpoint:"W1ABC", addressee:"N0ZZ-10", message_text:"@user hello",
        inbound_id:"one", routing_state:"blocked", routing_detail:"<sender disabled>"
      }]
    };
  `, ctx);
  const body = vm.runInContext("buildAprsGatewayScreen().body", ctx);
  assert.match(body, /EHN forwarding/);
  assert.match(body, /blocked · &lt;sender disabled&gt;/);
  assert.doesNotMatch(body, /<sender disabled>/);
});

test("APRS workbench distinguishes empty delivery records from a database error", () => {
  const ctx = context();
  vm.runInContext('liveState.aprsRfGateway={enabled:false}', ctx);
  assert.match(vm.runInContext("buildAprsGatewayScreen().body", ctx), /EHN delivery records are unavailable from this Basestation/);
  vm.runInContext('liveState.aprsRfGateway={enabled:false,ehn_outbound_deliveries:[]}', ctx);
  assert.match(vm.runInContext("buildAprsGatewayScreen().body", ctx), /No EHN-to-APRS delivery records retained/);
  vm.runInContext('liveState.aprsRfGateway.ehn_outbound_deliveries_error="<disk error>"', ctx);
  const body = vm.runInContext("buildAprsGatewayScreen().body", ctx);
  assert.match(body, /Could not load EHN delivery records: &lt;disk error&gt;/);
  assert.doesNotMatch(body, /No EHN-to-APRS delivery records retained/);
});

test("routing control confirms, updates state and warns about held deliveries", async () => {
  const ctx = context();
  vm.runInContext(`
    liveState.activeScreen="aprsGateway";
    liveState.aprsRfGateway={enabled:true,ehn_routing_available:true,ehn_routing_enabled:false,ehn_outbound_deliveries:[]};
    let callback, request, confirmation;
    const routingButton={addEventListener:(_,fn)=>{callback=fn;}};
    const document={getElementById:id=>id==="aprsRoutingButton"?routingButton:null,querySelectorAll:()=>[]};
    const window={confirm:message=>{confirmation=message;return true;}};
    fetchJson=async(path,options)=>{request={path,body:JSON.parse(options.body)};return {ok:true,enabled:request.body.enabled};};
    renderScreen=()=>{};refreshAprsRfGateway=async()=>{};
    attachScreenHandlers("aprsGateway");
  `, ctx);
  assert.match(vm.runInContext("buildAprsGatewayScreen().body", ctx), /Enable routing/);
  await vm.runInContext("callback()", ctx);
  assert.equal(vm.runInContext("request.path", ctx), "/api/gateways/aprs-rf/routing");
  assert.equal(vm.runInContext("request.body.enabled", ctx), true);
  assert.match(vm.runInContext("confirmation", ctx), /may transmit/);
  assert.equal(vm.runInContext("liveState.aprsRfGateway.ehn_routing_enabled", ctx), true);
  await vm.runInContext("callback()", ctx);
  assert.equal(vm.runInContext("request.body.enabled", ctx), false);
  assert.match(vm.runInContext("confirmation", ctx), /will be held/);
  assert.equal(vm.runInContext("liveState.aprsRfGateway.ehn_routing_enabled", ctx), false);
});

test("routing control surfaces failures and ignores cancelled confirmation", async () => {
  const ctx = context();
  vm.runInContext(`
    liveState.activeScreen="aprsGateway";
    liveState.aprsRfGateway={enabled:true,ehn_routing_available:true,ehn_routing_enabled:false};
    let callback, calls=0, confirm=false;
    const document={getElementById:id=>id==="aprsRoutingButton"?{addEventListener:(_,fn)=>{callback=fn;}}:null,querySelectorAll:()=>[]};
    const window={confirm:()=>confirm};
    fetchJson=async()=>{calls++;throw new Error("Cannot save");};
    renderScreen=()=>{};refreshAprsRfGateway=async()=>{};
    attachScreenHandlers("aprsGateway");
  `, ctx);
  await vm.runInContext("callback()", ctx);
  assert.equal(vm.runInContext("calls", ctx), 0);
  vm.runInContext("confirm=true", ctx);
  await vm.runInContext("callback()", ctx);
  assert.equal(vm.runInContext("calls", ctx), 1);
  assert.equal(vm.runInContext("liveState.aprsRfGateway.ehn_routing_enabled", ctx), false);
  assert.match(vm.runInContext("buildAprsGatewayScreen().body", ctx), /Cannot save/);
});

test("a stale APRS refresh cannot overwrite the newly changed routing setting", async () => {
  const ctx = context();
  vm.runInContext(`
    liveState.activeScreen="aprsGateway";
    liveState.aprsRfGateway={enabled:true,ehn_routing_available:true,ehn_routing_enabled:false};
    let callback, finishRefresh;
    const document={getElementById:id=>id==="aprsRoutingButton"?{addEventListener:(_,fn)=>{callback=fn;}}:null,querySelectorAll:()=>[]};
    const window={confirm:()=>true};
    fetchJson=async(path)=>path.endsWith("/routing")?{enabled:true}:new Promise(resolve=>{finishRefresh=resolve;});
    renderScreen=()=>{};updateRailSummary=()=>{};
    attachScreenHandlers("aprsGateway");
    const refresh=refreshAprsRfGateway();
  `, ctx);
  await vm.runInContext("callback()", ctx);
  vm.runInContext('finishRefresh({enabled:true,ehn_routing_available:true,ehn_routing_enabled:false})', ctx);
  await vm.runInContext("refresh", ctx);
  assert.equal(vm.runInContext("liveState.aprsRfGateway.ehn_routing_enabled", ctx), true);
});

test("automatic APRS refresh preserves delivery table scroll and focus", async () => {
  const ctx = composerContext("aprsSendMessage");
  vm.runInContext(`
    function replaceDeliveryPane() {
      elements.aprsDeliveryScroll={scrollTop:0,scrollLeft:0,
        focus(){document.activeElement=this;}};
    }
    replaceDeliveryPane();
    elements.aprsDeliveryScroll.scrollTop=150;
    elements.aprsDeliveryScroll.scrollLeft=40;
    elements.aprsDeliveryScroll.focus();
    elements.workspaceBody={set innerHTML(value){renders+=1;document.activeElement=null;replaceFields();replaceDeliveryPane();}};
  `, ctx);
  await vm.runInContext("refreshAprsRfGateway()", ctx);
  assert.equal(vm.runInContext("elements.aprsDeliveryScroll.scrollTop", ctx), 150);
  assert.equal(vm.runInContext("elements.aprsDeliveryScroll.scrollLeft", ctx), 40);
  assert.equal(vm.runInContext("document.activeElement === elements.aprsDeliveryScroll", ctx), true);
  assert.equal(vm.runInContext("window.scrollY", ctx), 240);
});

for (const [fieldId, refresh] of [
  ["aprsSendRecipient", "loadLiveState()"],
  ["aprsSendMessage", "refreshAprsRfGateway()"],
]) {
  test(`${refresh} preserves APRS ${fieldId} focus, draft and selection while updating data`, async () => {
    const ctx = composerContext(fieldId);
    await vm.runInContext(refresh, ctx);
    const result = JSON.parse(vm.runInContext(`JSON.stringify({
      renders, id:document.activeElement?.id,
      value:elements[${JSON.stringify(fieldId)}].value,
      start:document.activeElement?.selectionStart,end:document.activeElement?.selectionEnd,
      direction:document.activeElement?.selectionDirection,
      scrollTop:document.activeElement?.scrollTop,scrollLeft:document.activeElement?.scrollLeft,
      pageScroll:window.scrollY,
    })`, ctx));
    assert.deepEqual(result, {
      renders: 1, id: fieldId,
      value: fieldId === "aprsSendRecipient" ? "N0CALL-7" : "Draft message",
      start: 2, end: 5, direction: "backward", scrollTop: 20, scrollLeft: 8, pageScroll: 240,
    });
  });
}

test("APRS refresh still disables the focused composer when transmit becomes unavailable", async () => {
  const ctx = composerContext("aprsSendMessage");
  vm.runInContext("disableComposer=true", ctx);
  await vm.runInContext("refreshAprsRfGateway()", ctx);
  assert.equal(vm.runInContext("elements.aprsSendMessage.disabled", ctx), true);
  assert.equal(vm.runInContext("document.activeElement", ctx), null);
});

test("pending Directory user offers separate approval or an eligible merge", async () => {
  for (const [choice, confirmed, expectedLink] of [["0", true, null], ["1", true, "existing"], ["1", false, undefined], [null, true, undefined]]) {
    const ctx = context();
    ctx.choice = choice;
    ctx.confirmed = confirmed;
    vm.runInContext(`
      liveState.directory.users = [
        {user:{user_id:"pending",display_name:"W1ABC",status:"pending"},identity:{status:"pending"},
         endpoints:[{network:"APRS",native_address:"W1ABC-7",enabled:false}]},
        {user:{user_id:"existing",display_name:"W1ABC",status:"active"},identity:{status:"active"},
         endpoints:[{network:"SMS",native_address:"+15555550123"}]},
        {user:{user_id:"other",display_name:"W1ABC",status:"active"},identity:{status:"active"},
         endpoints:[{network:"APRS",native_address:"W1ABC-12"}]}
      ];
      liveState.directoryUi.selectedUserId = "pending";
      let callback, submitted, submittedUrl;
      const button = {
        dataset:{directoryRegistrationAction:"approve",network:"APRS",address:"W1ABC-7"},
        textContent:"Approve", addEventListener:(_, fn)=>{callback=fn;},
      };
      const document = {
        getElementById:()=>null,
        querySelectorAll: selector => selector === "[data-directory-registration-action]" ? [button] : [],
      };
      const window={prompt:()=>choice,confirm:()=>confirmed};
      fetchJson=async (url,options)=>{submittedUrl=url;submitted=JSON.parse(options.body);};
      loadLiveState=async()=>{};
      renderScreen=()=>{};
      attachScreenHandlers("directory");
    `, ctx);
    await vm.runInContext("callback()", ctx);
    assert.equal(vm.runInContext("submitted !== undefined", ctx), expectedLink !== undefined);
    if (expectedLink !== undefined) {
      const submitted = JSON.parse(vm.runInContext("JSON.stringify(submitted)", ctx));
      assert.equal(submitted.address, "W1ABC-7");
      assert.equal(submitted.network, "APRS");
      assert.equal(submitted.action, "approve");
      assert.equal(submitted.link_user_id || null, expectedLink);
      assert.equal(vm.runInContext("submittedUrl", ctx), "/api/directory/aprs-registration");
    }
  }
});

test("generic Directory registration posts to the generic endpoint", async () => {
  const ctx = context();
  vm.runInContext(`
    liveState.directory.registration_requests=[{network:"SMS",address:"+15550001",status:"pending",user_id:"alice"}];
    let callback, submittedUrl, submitted;
    const button={dataset:{directoryRegistrationAction:"approve",network:"SMS",address:"+15550001"},
      textContent:"Approve",addEventListener:(_,fn)=>{callback=fn;}};
    const document={getElementById:()=>null,
      querySelectorAll:selector=>selector==="[data-directory-registration-action]"?[button]:[]};
    const window={confirm:()=>true};
    fetchJson=async(url,options)=>{submittedUrl=url;submitted=JSON.parse(options.body);};
    loadLiveState=async()=>{};
    renderScreen=()=>{};
    attachScreenHandlers("directory");
  `, ctx);
  await vm.runInContext("callback()", ctx);
  assert.equal(vm.runInContext("submittedUrl", ctx), "/api/directory/registration");
  assert.equal(vm.runInContext("submitted.network", ctx), "SMS");
});

test("pending APRS users show Directory review controls", () => {
  const ctx = context();
  vm.runInContext(`
    liveState.directory.users[0].user.status="pending";
    liveState.directory.registration_requests=[{network:"APRS",address:"W1ABC-7",status:"pending",user_id:"alice"}];
    liveState.directoryUi.selectedUserId="alice";
  `, ctx);
  const screen = vm.runInContext('buildDirectoryScreen()', ctx);
  assert.match(screen.body, /Pending/);
  assert.match(screen.body, /data-directory-registration-action="approve"/);
  assert.match(screen.body, /data-directory-registration-action="reject"/);
  assert.equal(vm.runInContext('localEndpointState(getSelectedDirectoryUser(), {enabled:false})', ctx), "Disabled");
});
