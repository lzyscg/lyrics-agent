const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

const Navigation = require("../static/navigation.js");
const CaseTrace = require("../static/case-trace.js");
const appSource = fs.readFileSync(path.join(__dirname, "..", "static", "app.js"), "utf8");

function button(turnId) {
  return {
    dataset: { turnOpen: turnId },
    isConnected: true,
    focus() { this.focused = true; },
  };
}

function createHarness() {
  let activeElement = null;
  const turnButtons = [];
  const timeline = {
    set innerHTML(value) {
      turnButtons.splice(0, turnButtons.length);
      for (const match of value.matchAll(/data-turn-open="([^"]+)"/g)) turnButtons.push(button(match[1]));
    },
  };
  const drawerClose = button("drawer-close");
  const drawerSummary = button("drawer-summary");
  const drawerDetails = { open: false };
  let drawer;
  for (const focusable of [drawerClose, drawerSummary]) {
    focusable.focus = function focus(options) {
      this.focused = true;
      this.focusOptions = options;
      activeElement = this;
      if (drawer) drawer.scrollTop = 0;
    };
  }
  drawer = {
    hidden: true,
    scrollTop: 0,
    set innerHTML(value) { this.value = value; drawerDetails.open = false; },
    querySelector(selector) {
      if (selector === "button" || selector === '[data-drawer-control="close"]') return drawerClose;
      if (selector === ".thinking-details") return drawerDetails;
      if (selector === '[data-drawer-control="thinking"]') return drawerSummary;
      return null;
    },
    querySelectorAll() { return [drawerClose, drawerSummary]; },
    replaceChildren() { this.value = ""; },
  };
  const heading = button("case-heading");
  const links = { querySelectorAll() { return []; } };
  const board = { focus() { this.focused = true; } };
  const location = { pathname: "/cases/case-a", search: "?tab=process" };
  const elements = new Map([
    ["#timeline", timeline], ["#turnDrawer", drawer], ["#links", links],
    ["#caseTaskTitle", heading], ["#laneBoard", board],
  ]);
  const sandbox = {
    Navigation,
    CaseTrace,
    URL,
    URLSearchParams,
    ModelConfig: { roles: ["supervisor", "generator", "reviewer"] },
    location,
    history: {
      state: {},
      replaceState(_state, _title, href) {
        const next = new URL(href, "http://localhost");
        location.pathname = next.pathname;
        location.search = next.search;
      },
    },
    requestAnimationFrame() {},
    document: {
      get activeElement() { return activeElement; },
      querySelector(selector) { return elements.get(selector) || null; },
      querySelectorAll(selector) {
        if (selector === "[data-turn-open]") return [...turnButtons];
        return [];
      },
      getElementById() { return null; },
      createElementNS() { return { setAttribute() {} }; },
      addEventListener() {},
    },
  };
  sandbox.globalThis = sandbox;
  const bootFailureHandler = /\nboot\(\)\.catch\([\s\S]*?\n\}\);\s*$/;
  assert.match(appSource, bootFailureHandler);
  vm.runInNewContext(
    appSource.replace(bootFailureHandler, "\nglobalThis.__drawerHarness = { state, renderTimeline, openTurnDrawer, closeTurnDrawer, handleDrawerKeydown };\n"),
    sandbox,
    { filename: "static/app.js" },
  );
  return {
    drawer,
    drawerClose,
    drawerSummary,
    drawerDetails,
    heading,
    location,
    turnButtons,
    hooks: sandbox.__drawerHarness,
  };
}

function event(eventId, eventType, turnId, payload = {}) {
  return { event_id: eventId, event_type: eventType, turn_id: turnId, payload, created_at: "2026-07-29T08:00:00Z" };
}

test("closing after an SSE-style timeline redraw focuses the replacement turn button", () => {
  const harness = createHarness();
  const { state, renderTimeline, openTurnDrawer, closeTurnDrawer } = harness.hooks;
  state.caseId = "case-a";
  state.route = Navigation.parse(harness.location.pathname, harness.location.search);
  state.events = [
    event(1, "turn_started", "turn-a", { role: "supervisor", session_id: "case-a__supervisor" }),
    event(2, "message_completed", "turn-a", { final_output: "SEND_GENERATOR" }),
  ];

  renderTimeline();
  const original = harness.turnButtons[0];
  openTurnDrawer("turn-a", original);
  assert.equal(harness.location.search, "?tab=process&turn=turn-a");

  state.events.push(event(3, "thinking_delta", "turn-a", { text: "new diagnostic" }));
  renderTimeline();
  const replacement = harness.turnButtons[0];
  assert.notEqual(replacement, original);
  original.isConnected = false;

  closeTurnDrawer();
  assert.equal(replacement.focused, true);
  assert.equal(harness.location.search, "?tab=process");
  assert.equal(state.route.caseId, "case-a");
});

test("an open drawer refreshes live evidence without losing Thinking, focus, or scroll", () => {
  const harness = createHarness();
  const { state, renderTimeline, openTurnDrawer } = harness.hooks;
  state.caseId = "case-a";
  state.route = Navigation.parse(harness.location.pathname, harness.location.search);
  state.events = [
    event(1, "turn_started", "turn-a", { role: "generator", session_id: "case-a__generator" }),
    event(2, "thinking_delta", "turn-a", { text: "first diagnostic" }),
  ];
  renderTimeline();
  openTurnDrawer("turn-a", harness.turnButtons[0]);
  harness.drawerDetails.open = true;
  harness.drawerClose.focus();
  harness.drawer.scrollTop = 187;

  state.events.push(event(3, "thinking_delta", "turn-a", { text: " + live diagnostic" }));
  state.events.push(event(4, "message_completed", "turn-a", { final_output: "歌词完成" }));
  renderTimeline();

  assert.match(harness.drawer.value, /first diagnostic \+ live diagnostic/);
  assert.match(harness.drawer.value, /歌词完成/);
  assert.equal(harness.drawerDetails.open, true);
  assert.equal(harness.drawer.scrollTop, 187);
  assert.equal(harness.drawerClose.focused, true);
  assert.equal(harness.drawerClose.focusOptions?.preventScroll, true);
  assert.equal(harness.drawer.hidden, false);
  assert.equal(harness.location.search, "?tab=process&turn=turn-a");
});

test("drawer traps Tab focus and Escape closes back to the triggering turn", () => {
  const harness = createHarness();
  const { state, renderTimeline, openTurnDrawer, handleDrawerKeydown } = harness.hooks;
  state.caseId = "case-a";
  state.route = Navigation.parse(harness.location.pathname, harness.location.search);
  state.events = [
    event(1, "turn_started", "turn-a", { role: "supervisor", session_id: "case-a__supervisor" }),
    event(2, "message_completed", "turn-a", { final_output: "SEND_GENERATOR" }),
  ];
  renderTimeline();
  const trigger = harness.turnButtons[0];
  openTurnDrawer("turn-a", trigger);

  harness.drawerSummary.focus();
  let prevented = false;
  handleDrawerKeydown({ key: "Tab", shiftKey: false, preventDefault() { prevented = true; } });
  assert.equal(prevented, true);
  assert.equal(harness.drawerClose.focused, true);

  prevented = false;
  handleDrawerKeydown({ key: "Escape", preventDefault() { prevented = true; } });
  assert.equal(prevented, true);
  assert.equal(harness.drawer.hidden, true);
  assert.equal(trigger.focused, true);
  assert.equal(harness.location.search, "?tab=process");
});
