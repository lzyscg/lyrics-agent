const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

const Navigation = require("../static/navigation.js");
const CaseTrace = require("../static/case-trace.js");
const appSource = fs.readFileSync(path.join(__dirname, "..", "static", "app.js"), "utf8");

function response(body) {
  return { ok: true, json: async () => body };
}

function element() {
  const node = {
    className: "",
    classList: { toggle() {} },
    dataset: {},
    disabled: false,
    hidden: false,
    value: "",
    onclick: null,
    onchange: null,
    querySelector() { return null; },
    querySelectorAll() { return []; },
    append() {},
    click() { this.clicked = true; },
    remove() { this.removed = true; },
  };
  let innerHTML = "";
  let textContent = "";
  Object.defineProperties(node, {
    innerHTML: {
      get() { return innerHTML; },
      set(value) { innerHTML = String(value); textContent = ""; },
    },
    textContent: {
      get() { return textContent; },
      set(value) { textContent = String(value); innerHTML = ""; },
    },
  });
  return node;
}

function createHarness() {
  const elements = new Map();
  for (const id of [
    "finalDeliveryLyric", "copyFinalLyricBtn", "exportFinalLyricBtn", "artifactActionStatus",
    "lyricVersionTimeline", "lyricVersionBody", "lyricLineDiff", "reviewSessionHistory",
    "frozenLineGate", "caseInputSummary", "caseRuntimeSnapshot", "caseAgentSnapshots",
    "caseSessionHistory", "templateDetail", "templateDetailVersion", "templateList",
    "templateCatalogSearch", "templateCatalogStatus", "templateCatalogFilters",
  ]) elements.set(`#${id}`, element());
  const fetchCalls = [];
  const downloads = [];
  const revokedUrls = [];
  const blobs = [];
  const location = { pathname: "/templates/mountain-song", search: "?tab=overview" };
  let fetchResponder = () => { throw new Error("test must provide fetch responder"); };
  class FakeBlob {
    constructor(parts, options) {
      this.parts = parts;
      this.type = options.type;
      blobs.push(this);
    }
  }
  const sandbox = {
    Blob: FakeBlob,
    CaseTrace,
    ModelConfig: { roles: ["supervisor", "generator", "reviewer"] },
    Navigation,
    URL: {
      createObjectURL(blob) { return `blob:task8-${blobs.indexOf(blob)}`; },
      revokeObjectURL(url) { revokedUrls.push(url); },
    },
    URLSearchParams,
    fetch(url) {
      fetchCalls.push(url);
      return Promise.resolve(fetchResponder(url));
    },
    history: { state: {}, pushState() {}, replaceState() {} },
    location,
    navigator: { clipboard: { writeText: async value => { sandbox.copied = value; } } },
    document: {
      body: { append(link) { downloads.push(link); } },
      createElement() { return element(); },
      querySelector(selector) { return elements.get(selector) || null; },
      querySelectorAll() { return []; },
      addEventListener() {},
    },
  };
  sandbox.globalThis = sandbox;
  const bootFailureHandler = /\nboot\(\)\.catch\([\s\S]*?\n\}\);\s*$/;
  assert.match(appSource, bootFailureHandler);
  vm.runInNewContext(
    appSource.replace(bootFailureHandler, `
      globalThis.__artifactsHarness = {
        state, showVersion, renderArtifacts, renderCaseInfo, renderTemplatePage,
        copyFinalLyric, exportFinalLyric, lyricLineDiff,
        projectCaseInfo: typeof projectCaseInfo === "function" ? projectCaseInfo : null,
      };
    `),
    sandbox,
    { filename: "static/app.js" },
  );
  return {
    blobs, downloads, elements, fetchCalls, hooks: sandbox.__artifactsHarness, location,
    revokedUrls, setFetchResponder(responder) { fetchResponder = responder; }, sandbox,
  };
}

function reviewerEvents() {
  return [
    {
      event_id: 10, event_type: "turn_started", turn_id: "review-a", created_at: "2026-07-29T08:00:00Z",
      payload: { role: "reviewer", session_id: "review-session-a" },
    },
    {
      event_id: 11, event_type: "actual_model_input", turn_id: "review-a", content_version: 2,
      created_at: "2026-07-29T08:00:01Z", payload: { role: "reviewer" },
    },
    {
      event_id: 12, event_type: "turn_started", turn_id: "review-b", created_at: "2026-07-29T08:01:00Z",
      payload: { role: "reviewer", session_id: "review-session-b" },
    },
    {
      event_id: 13, event_type: "actual_model_input", turn_id: "review-b", content_version: 2,
      created_at: "2026-07-29T08:01:01Z", payload: { role: "reviewer" },
    },
    {
      event_id: 14, event_type: "review_completed", turn_id: null, content_version: 2,
      created_at: "2026-07-29T08:02:00Z",
      payload: { decision: "REPAIR", scope: "LOCAL", affected_lines: [9] },
    },
  ];
}

test("first lyric version has no previous diff while v2 compares v1 to v2", () => {
  const harness = createHarness();
  const { state, showVersion } = harness.hooks;
  state.lyrics = { 1: "alpha", 2: "beta" };

  showVersion(1);
  assert.equal(harness.elements.get("#lyricLineDiff").textContent, "尚未记录相邻歌词版本，无法展示行级差异。");

  showVersion(2);
  const html = harness.elements.get("#lyricLineDiff").innerHTML;
  assert.match(html, /<del>alpha<\/del>/);
  assert.match(html, /<ins>beta<\/ins>/);
});

test("line diff numbers canonical lyric lines instead of stanza separator blanks", () => {
  const { lyricLineDiff } = createHarness().hooks;
  const before = "第一行\n第二行\n\n第三行\n第四行";
  const after = "第一行\n第二行已改\n\n第三行\n第四行";

  const diff = lyricLineDiff(before, after);

  assert.deepEqual(
    Array.from(diff, item => ({ ...item })),
    [
      { line: 1, before: "第一行", after: "第一行", changed: false },
      { line: 2, before: "第二行", after: "第二行已改", changed: true },
      { line: 3, before: "第三行", after: "第三行", changed: false },
      { line: 4, before: "第四行", after: "第四行", changed: false },
    ],
  );
});

test("same content version retains every real reviewer session in time order", () => {
  const harness = createHarness();
  const { state, renderArtifacts } = harness.hooks;
  state.events = reviewerEvents();
  state.lyrics = { 2: "v2 lyric" };

  renderArtifacts({ lyrics: state.lyrics, final_lyric: "final lyric" });

  const history = harness.elements.get("#reviewSessionHistory").innerHTML;
  assert.match(history, /review-session-a/);
  assert.match(history, /review-session-b/);
  assert.ok(history.indexOf("review-session-a") < history.indexOf("review-session-b"));
  assert.match(harness.elements.get("#lyricVersionTimeline").innerHTML, /review-session-a/);
  assert.match(harness.elements.get("#lyricVersionTimeline").innerHTML, /review-session-b/);
  assert.match(harness.elements.get("#lyricVersionTimeline").innerHTML, /2026-07-29T08:02:00Z/);
  assert.match(harness.elements.get("#lyricVersionTimeline").innerHTML, /审核打回 · LOCAL/);
});

test("Journal semantic events project v1 review v2 and completion before terminal case_state", () => {
  const harness = createHarness();
  const { projectCaseInfo } = harness.hooks;
  let info = {
    case_id: "case-live",
    status: "running",
    content_version: 0,
    lyrics: {},
    review: null,
    final_lyric: null,
  };
  const events = [
    {
      event_id: 1, event_type: "lyric_version", content_version: 1,
      created_at: "2026-07-29T08:00:00Z",
      payload: { version: 1, lyric: "v1 live lyric", validation: { pass: true } },
    },
    {
      event_id: 2, event_type: "review_completed", content_version: 1,
      created_at: "2026-07-29T08:01:00Z",
      payload: { decision: "REPAIR", scope: "LOCAL", affected_lines: [9] },
    },
    {
      event_id: 3, event_type: "lyric_version", content_version: 2,
      created_at: "2026-07-29T08:02:00Z",
      payload: {
        version: 2,
        lyric: "v2 repaired lyric",
        validation: { pass: true, repair_scope: { allowed_lines: [9] } },
      },
    },
    {
      event_id: 4, event_type: "review_completed", content_version: 2,
      created_at: "2026-07-29T08:03:00Z",
      payload: { decision: "APPROVE", scope: "FULL", affected_lines: [] },
    },
    {
      event_id: 5, event_type: "template_gate_completed", content_version: 2,
      created_at: "2026-07-29T08:03:10Z",
      payload: { pass: true, status: "passed" },
    },
  ];

  for (const event of events) info = projectCaseInfo(info, event);

  assert.equal(info.status, "running");
  assert.equal(info.content_version, 2);
  assert.deepEqual({ ...info.lyrics }, { 1: "v1 live lyric", 2: "v2 repaired lyric" });
  assert.equal(info.review.decision, "APPROVE");
  assert.deepEqual({ ...info.hard_validation.repair_scope }, { allowed_lines: [9] });
  assert.deepEqual({ ...info.template_gate }, { pass: true, status: "passed" });
});

test("Case input display redacts nested sensitive keys without dropping non-sensitive material", () => {
  const harness = createHarness();
  const { renderCaseInfo } = harness.hooks;

  renderCaseInfo({
    inputs: {
      reference_lyrics: "保留的对标歌词",
      imagery: ["溪水", { authorization: "Bearer never-show", label: "山梁" }],
      context: { token: "never-show", nested: { skill_path: "/private/skill", scene: "采茶" } },
    },
  });

  const output = harness.elements.get("#caseInputSummary").innerHTML;
  assert.match(output, /保留的对标歌词/);
  assert.match(output, /溪水/);
  assert.match(output, /采茶/);
  assert.doesNotMatch(output, /never-show|\/private\/skill|authorization|skill_path/);
});

test("draft detail stops after catalog while active detail fetches selected safe version", async () => {
  const harness = createHarness();
  const route = { name: "template", templateId: "young", query: { tab: "overview", version: "" } };
  harness.hooks.state.route = route;
  harness.hooks.state.routeLoadToken = 1;
  harness.setFetchResponder(url => {
    assert.equal(url, "/api/templates?include_development=true");
    return response([{ template_id: "young", display_name: "草稿", status: "draft", development_version: "v1" }]);
  });
  await harness.hooks.renderTemplatePage("young", route, 1);
  assert.deepEqual(harness.fetchCalls, ["/api/templates?include_development=true"]);
  assert.match(harness.elements.get("#templateDetail").innerHTML, /Draft 模板不请求 Runtime/);

  harness.fetchCalls.splice(0);
  const activeRoute = { name: "template", templateId: "mountain", query: { tab: "skills", version: "v2" } };
  harness.hooks.state.route = activeRoute;
  harness.setFetchResponder(url => ({
    "/api/templates?include_development=true": response([{ template_id: "mountain", display_name: "山歌", status: "active" }]),
    "/api/templates/mountain": response({ display_name: "山歌", description: "safe", default_version: "v1", versions: [{ version: "v1", status: "active" }, { version: "v2", status: "active" }] }),
    "/api/templates/mountain/versions/v2": response({ template_id: "mountain", template_version: "v2", template_sdk_version: "template-sdk-v1", input_schema: {}, skill_chain: [{ role: "generator", name: "safe-stage", sha256: "abc" }], acceptance: { status: "active" } }),
  }[url]));
  await harness.hooks.renderTemplatePage("mountain", activeRoute, 1);
  assert.deepEqual(harness.fetchCalls, [
    "/api/templates?include_development=true", "/api/templates/mountain", "/api/templates/mountain/versions/v2",
  ]);
  assert.match(harness.elements.get("#templateDetail").innerHTML, /safe-stage/);
});

test("final lyric actions disable without delivery and export only sanitized UTF-8 text", async () => {
  const harness = createHarness();
  const { state, renderArtifacts, copyFinalLyric, exportFinalLyric } = harness.hooks;
  state.lyrics = {};
  renderArtifacts({ lyrics: {}, final_lyric: null });
  assert.equal(harness.elements.get("#copyFinalLyricBtn").disabled, true);
  assert.equal(harness.elements.get("#exportFinalLyricBtn").disabled, true);

  state.caseInfo = { case_id: "case/1", task_title: "歌:词?", final_lyric: "完整\n歌词" };
  renderArtifacts({ lyrics: {}, final_lyric: state.caseInfo.final_lyric });
  await copyFinalLyric();
  exportFinalLyric();
  assert.equal(harness.sandbox.copied, "完整\n歌词");
  assert.equal(harness.blobs[0].type, "text/plain;charset=utf-8");
  assert.deepEqual(Array.from(harness.blobs[0].parts), ["完整\n歌词"]);
  assert.equal(harness.downloads[0].download, "歌-词--case-1-final.txt");
  assert.deepEqual(harness.revokedUrls, ["blob:task8-0"]);
});
