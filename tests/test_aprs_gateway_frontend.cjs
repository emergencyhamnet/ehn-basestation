const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const test = require("node:test");
const vm = require("node:vm");

const source = fs.readFileSync(path.join(__dirname, "..", "src", "ehn_aprs_gateway", "web", "app.js"), "utf8");
const bootstrap = source.lastIndexOf('refreshButton.addEventListener("click", refresh)');
assert.ok(bootstrap > 0);

function context() {
  const elements = {};
  const document = {
    getElementById(id) {
      if (!elements[id]) {
        const classes = new Set();
        elements[id] = {
          value: "", checked: false, textContent: "", closest: () => ({}),
          classList: {
            toggle: (name, enabled) => enabled ? classes.add(name) : classes.delete(name),
            contains: (name) => classes.has(name),
          },
        };
      }
      return elements[id];
    },
  };
  const ctx = vm.createContext({document});
  vm.runInContext(source.slice(0, bootstrap), ctx);
  return {ctx, elements};
}

test("beacon label reports the saved enabled state", () => {
  const {ctx, elements} = context();
  vm.runInContext('setStatus({position_beacon_enabled: true})', ctx);
  assert.equal(elements.positionBeaconState.textContent, "Enabled");
  assert.equal(elements.positionBeaconState.classList.contains("panel-state-enabled"), true);
  assert.equal(elements.positionBeaconState.classList.contains("panel-state-manual"), false);
  vm.runInContext('setStatus({position_beacon_enabled: false})', ctx);
  assert.equal(elements.positionBeaconState.textContent, "Disabled");
  assert.equal(elements.positionBeaconState.classList.contains("panel-state-enabled"), false);
  assert.equal(elements.positionBeaconState.classList.contains("panel-state-manual"), true);
});

test("message and ACK indicators independently track saved switches", () => {
  const {ctx, elements} = context();
  for (const message of [false, true]) {
    for (const ack of [false, true]) {
      ctx.message = message;
      ctx.ack = ack;
      vm.runInContext("setStatus({message_tx_enabled: message, auto_ack_enabled: ack})", ctx);
      assert.equal(elements.messageTxState.textContent, `Messages: ${message ? "On" : "Off"}`);
      assert.equal(elements.autoAckState.textContent, `ACKs: ${ack ? "On" : "Off"}`);
      assert.equal(elements.messageTxState.classList.contains("panel-state-enabled"), message);
      assert.equal(elements.autoAckState.classList.contains("panel-state-enabled"), ack);
    }
  }
});

test("enabling the beacon retains the saved comment in the submitted form", () => {
  const {ctx} = context();
  vm.runInContext(`
    setConfig({callsign: "N0ZZ", position_beacon_comment: "Local gateway"});
    positionBeaconEnabled.checked = true;
  `, ctx);
  const payload = vm.runInContext("readForm()", ctx);
  assert.equal(payload.position_beacon_enabled, true);
  assert.equal(payload.position_beacon_comment, "Local gateway");
});
