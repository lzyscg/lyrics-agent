const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

const Navigation = require("../static/navigation.js");
const CaseTrace = require("../static/case-trace.js");
const appSource = fs.readFileSync(path.join(__dirname, "..", "static", "app.js"), "utf8");

function deferred() {
  let resolve;
  return { promise: new Promise(done => { resolve = done; }), resolve };
}

function response(body) {
  return { ok: true, json: async () => body };
}

function element() {
  return {
    classList: { toggle() {} },
    dataset: {},
    hidden: false,
    innerHTML: "",
    textContent: "",
    querySelector() { return element(); },
    querySelectorAll() { return []; },
    replaceChildren() {},
    getBoundingClientRect() {
      return { width: 100, height: 100, left: 0, right: 100, top: 0, bottom: 100 };
    },
    setAttribute() {},
    appendChild() {},
  };
}

function createHarness() {
  const pages = ["tasks", "task-new", "case", "templates", "template", "not-found"]
    .map(name => ({ dataset: { page: name }, hidden: true }));
  const elements = new Map();
  for (const id of [
    "caseWorkspace", "caseEmptyState", "runtimeStatus", "taskCount", "recentList",
    "taskTitle", "caseTitle", "versionChip", "turnChip", "roundChip", "blockingBanner",
    "continueForm", "versionTabs", "diffView", "finalLyric", "timeline", "links",
    "caseTaskTitle", "caseIdLabel", "caseSummary", "caseStatusBadge",
    "copyFinalLyricBtn", "exportFinalLyricBtn", "artifactActionStatus",
    "finalDeliveryLyric", "lyricVersionTimeline", "lyricVersionBody", "lyricLineDiff",
    "reviewSessionHistory", "frozenLineGate", "caseInputSummary", "caseRuntimeSnapshot",
    "caseAgentSnapshots", "caseSessionHistory", "turnDrawer", "laneBoard",
  ]) elements.set(`#${id}`, element());
  const caseInfo = deferred();
  const caseJournal = deferred();
  const caseBInfo = deferred();
  const caseBJournal = deferred();
  const eventSources = [];
  const location = { pathname: "/cases/case-a", search: "" };
  const sandbox = {
    Navigation,
    CaseTrace,
    URL,
    URLSearchParams,
    ModelConfig: { roles: ["supervisor", "generator", "reviewer"] },
    location,
    history: { pushState() {}, replaceState() {} },
    requestAnimationFrame(callback) { callback(); },
    document: {
      querySelector(selector) {
        if (selector === ".lane-heads") return { offsetHeight: 0 };
        return elements.get(selector) || null;
      },
      querySelectorAll(selector) {
        if (selector === "[data-page]") return pages;
        return [];
      },
      addEventListener() {},
    },
    fetch(url) {
      if (url === "/api/cases/case-a") return caseInfo.promise;
      if (url === "/api/cases/case-a/journal") return caseJournal.promise;
      if (url === "/api/cases/case-b") return caseBInfo.promise;
      if (url === "/api/cases/case-b/journal") return caseBJournal.promise;
      if (url === "/api/cases") return Promise.resolve(response([]));
      throw new Error(`unexpected request: ${url}`);
    },
    EventSource: class FakeEventSource {
      constructor(url) { this.url = url; eventSources.push(this); }
      addEventListener(name, handler) { this[name] = handler; }
      close() { this.closed = true; }
    },
  };
  sandbox.globalThis = sandbox;
  const bootFailureHandler = /\nboot\(\)\.catch\([\s\S]*?\n\}\);\s*$/;
  assert.match(appSource, bootFailureHandler);
  const instrumented = appSource.replace(
    "  } catch (error) {\n    if (!isActiveCaseRoute(route, loadToken)) return;\n    closeCaseStream();",
    "  } catch (error) {\n    globalThis.__caseRenderError = error;\n    if (!isActiveCaseRoute(route, loadToken)) return;\n    closeCaseStream();",
  ).replace(
    bootFailureHandler,
    "\nglobalThis.__appRouteTest = { renderRoute, state };\n",
  );
  vm.runInNewContext(instrumented, sandbox, { filename: "static/app.js" });
  return {
    caseInfo, caseJournal, caseBInfo, caseBJournal, eventSources, location,
    elements, hooks: sandbox.__appRouteTest, sandbox,
  };
}

async function settle() {
  await Promise.resolve();
  await Promise.resolve();
  await Promise.resolve();
}

test("leaving a pending Case route cannot reopen its EventSource", async () => {
  const harness = createHarness();
  const first = harness.hooks.renderRoute();
  harness.location.pathname = "/tasks";
  await harness.hooks.renderRoute();
  harness.caseInfo.resolve(response({ case_id: "case-a", status: "running", lyrics: {} }));
  harness.caseJournal.resolve(response([]));
  await first;
  await settle();
  assert.deepEqual(harness.eventSources, []);
  assert.equal(harness.hooks.state.route.name, "tasks");
  assert.equal(harness.hooks.state.caseId, null);
});

test("a later Case route prevents an older pending Case from opening a stream", async () => {
  const harness = createHarness();
  const first = harness.hooks.renderRoute();
  harness.location.pathname = "/cases/case-b";
  const second = harness.hooks.renderRoute();
  harness.caseInfo.resolve(response({ case_id: "case-a", status: "running", lyrics: {} }));
  harness.caseJournal.resolve(response([]));
  await first;
  await settle();
  assert.deepEqual(harness.eventSources, []);
  assert.equal(harness.hooks.state.route.caseId, "case-b");
  assert.equal(harness.hooks.state.caseInfo, null);
  void second;
});

test("Case stream updates connectivity separately and projects semantic Journal events", async () => {
  const harness = createHarness();
  harness.location.search = "?tab=artifacts";
  const rendered = harness.hooks.renderRoute();
  harness.caseInfo.resolve(response({
    case_id: "case-a",
    status: "running",
    task_title: "实时任务",
    lyrics: {},
    content_version: 0,
    inputs: {},
  }));
  harness.caseJournal.resolve(response([{
    event_id: 1,
    event_type: "lyric_version",
    content_version: 1,
    created_at: "2026-07-29T07:59:00Z",
    payload: { version: 1, lyric: "replayed v1", validation: { pass: true } },
  }]));
  await rendered;
  await settle();

  const stream = harness.eventSources[0];
  assert.ok(
    stream,
    `Case route should open one EventSource; case=${harness.hooks.state.caseId}; error=${harness.sandbox.__caseRenderError?.stack}`,
  );
  assert.equal(harness.hooks.state.caseInfo.lyrics[1], "replayed v1");
  stream.onopen();
  assert.equal(harness.elements.get("#runtimeStatus").textContent, "实时连接正常");
  assert.equal(harness.elements.get("#caseStatusBadge").textContent, "任务正在生产");
  const runtimeStatus = harness.hooks.state.eventSource && harness.hooks.state.eventSource === stream;
  assert.equal(runtimeStatus, true);
  stream.journal({
    data: JSON.stringify({
      event_id: 2,
      event_type: "review_completed",
      content_version: 1,
      created_at: "2026-07-29T08:00:00Z",
      payload: { decision: "REPAIR", scope: "LOCAL" },
    }),
  });
  stream.journal({
    data: JSON.stringify({
      event_id: 3,
      event_type: "lyric_version",
      content_version: 2,
      created_at: "2026-07-29T08:01:00Z",
      payload: { version: 2, lyric: "实时 v2", validation: { pass: true } },
    }),
  });

  assert.equal(harness.hooks.state.route.tab, "artifacts");
  assert.equal(harness.hooks.state.caseInfo.lyrics[1], "replayed v1");
  assert.equal(harness.hooks.state.caseInfo.lyrics[2], "实时 v2");
  assert.equal(harness.hooks.state.caseInfo.review.decision, "REPAIR");

  stream.journal({
    data: JSON.stringify({
      event_id: 4,
      event_type: "turn_started",
      turn_id: "review-live",
      created_at: "2026-07-29T08:02:00Z",
      payload: { role: "reviewer", session_id: "review-session-live" },
    }),
  });
  assert.doesNotMatch(harness.elements.get("#caseSessionHistory").innerHTML, /review-session-live/);
  stream.journal({
    data: JSON.stringify({
      event_id: 5,
      event_type: "actual_model_input",
      turn_id: "review-live",
      content_version: 2,
      created_at: "2026-07-29T08:02:01Z",
      payload: { role: "reviewer", session_id: "review-session-live", task_prompt: "实时冷审输入" },
    }),
  });
  const liveSessionHistory = harness.elements.get("#caseSessionHistory").innerHTML;
  assert.match(liveSessionHistory, /review-session-live/);
  assert.equal((liveSessionHistory.match(/review-session-live/g) || []).length, 1);
  stream.journal({
    data: JSON.stringify({
      event_id: 6,
      event_type: "message_completed",
      turn_id: "review-live",
      content_version: 2,
      created_at: "2026-07-29T08:02:02Z",
      payload: { role: "reviewer", final_output: "通过" },
    }),
  });
  assert.equal(
    (harness.elements.get("#caseSessionHistory").innerHTML.match(/review-session-live/g) || []).length,
    1,
  );

  stream.onerror();
  assert.equal(harness.elements.get("#runtimeStatus").textContent, "实时连接中断");
  assert.equal(harness.elements.get("#caseStatusBadge").textContent, "任务正在生产");

  harness.hooks.state.serviceHealthy = true;
  harness.location.pathname = "/tasks";
  harness.location.search = "";
  await harness.hooks.renderRoute();
  assert.equal(stream.closed, true);
  assert.equal(harness.elements.get("#runtimeStatus").textContent, "服务正常");
});
