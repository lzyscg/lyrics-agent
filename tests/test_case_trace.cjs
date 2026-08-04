const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const CaseTrace = require("../static/case-trace.js");

const root = path.resolve(__dirname, "..");
const html = fs.readFileSync(path.join(root, "static", "index.html"), "utf8");
const app = fs.readFileSync(path.join(root, "static", "app.js"), "utf8");

function event(eventId, eventType, turnId, payload = {}, extra = {}) {
  return {
    event_id: eventId,
    event_type: eventType,
    turn_id: turnId,
    payload,
    content_version: extra.content_version || 0,
    status: extra.status || null,
    created_at: `2026-07-29T08:00:${String(eventId).padStart(2, "0")}Z`,
  };
}

test("builds supervisor to generator to reviewer from real route events", () => {
  const events = [
    event(1, "turn_started", "sup-1", { role: "supervisor", session_id: "case__supervisor" }),
    event(2, "message_completed", "sup-1", { final_output: "SEND_GENERATOR" }),
    event(3, "route", null, { source: "supervisor", target: "generator", kind: "normal", message: "生成" }),
    event(4, "turn_started", "gen-1", { role: "generator", session_id: "case__generator" }),
    event(5, "message_completed", "gen-1", { final_output: "歌词 v1" }, { content_version: 1 }),
    event(6, "route", null, { source: "generator", target: "reviewer", kind: "normal", message: "冷审" }),
    event(7, "turn_started", "rev-1", { role: "reviewer", session_id: "case__review_v1" }),
  ];

  const turns = CaseTrace.buildTurns(events);

  assert.deepEqual(CaseTrace.routeLinks(turns).map(link => [link.sourceRole, link.targetRole]), [
    ["supervisor", "generator"],
    ["generator", "reviewer"],
  ]);
});

test("review repair links directly to generator and a terminal failure has no outgoing link", () => {
  const events = [
    event(1, "turn_started", "rev-1", { role: "reviewer", session_id: "case__review_v1" }),
    event(2, "route", null, { source: "reviewer", target: "generator", kind: "repair", message: "只改 L09" }),
    event(3, "turn_started", "gen-2", { role: "generator", session_id: "case__generator" }),
    event(4, "turn_terminal", "gen-2", { reason: "incomplete" }, { status: "incomplete" }),
  ];

  const turns = CaseTrace.buildTurns(events);

  assert.deepEqual(CaseTrace.routeLinks(turns).map(link => link.kind), ["repair"]);
  assert.equal(turns[1].outbound, null);
});

test("supervisor hard-gate return follows a real route without inventing a generator shortcut", () => {
  const events = [
    event(1, "turn_started", "rev-1", { role: "reviewer" }),
    event(2, "route", null, { source: "reviewer", target: "supervisor", kind: "normal", message: "审核通过" }),
    event(3, "turn_started", "sup-2", { role: "supervisor" }),
    event(4, "route", null, { source: "supervisor", target: "generator", kind: "repair", message: "硬门未通过" }),
    event(5, "turn_started", "gen-2", { role: "generator" }),
  ];

  const turns = CaseTrace.buildTurns(events);

  assert.deepEqual(CaseTrace.routeLinks(turns).map(link => [link.sourceRole, link.targetRole, link.kind]), [
    ["reviewer", "supervisor", "normal"],
    ["supervisor", "generator", "repair"],
  ]);
});

test("invalid, partial, or unconsumed routes do not become normal links", () => {
  const events = [
    event(1, "turn_started", "gen-1", { role: "generator" }),
    event(2, "contract_invalid", "gen-1", { error: "contract error", raw_final: "partial" }),
    event(3, "route", null, { source: "generator", target: "reviewer", kind: "normal", message: "illegal continuation" }),
    event(4, "turn_started", "rev-1", { role: "reviewer" }),
    event(5, "turn_terminal", "rev-1", { reason: "incomplete" }, { status: "incomplete" }),
    event(6, "route", null, { source: "reviewer", target: "supervisor", kind: "normal", message: "unconsumed" }),
  ];

  const turns = CaseTrace.buildTurns(events);

  assert.equal(turns[0].status, "failed");
  assert.equal(turns[0].outbound, null);
  assert.equal(turns[1].status, "incomplete");
  assert.deepEqual(CaseTrace.routeLinks(turns), []);
});

test("a route can only attach to the matching source turn and target role", () => {
  const events = [
    event(1, "turn_started", "sup-1", { role: "supervisor" }),
    event(2, "turn_started", "gen-1", { role: "generator" }),
    event(3, "route", null, { source: "supervisor", target: "reviewer", message: "must not attach to generator" }),
    event(4, "turn_started", "rev-1", { role: "reviewer" }),
  ];

  const turns = CaseTrace.buildTurns(events);

  assert.equal(turns[0].outbound.eventId, 3);
  assert.equal(turns[1].outbound, null);
  assert.equal(turns[2].inbound.eventId, 3);
});

test("evidence exposes actual input, redacted model input, thinking, and final output", () => {
  const turns = CaseTrace.buildTurns([
    event(1, "route", null, { source: "supervisor", target: "generator", message: "写一版" }),
    event(2, "turn_started", "gen-1", { role: "generator", session_id: "case__generator" }),
    event(3, "actual_model_input", "gen-1", {
      role: "generator", system_prompt: "SYSTEM api_key=secret", task_prompt: "TASK Authorization: Bearer token", skill: "shan-song-compose",
    }),
    event(4, "thinking_delta", "gen-1", { text: "思考片段" }),
    event(5, "message_completed", "gen-1", { final_output: "完整歌词" }),
  ]);

  assert.deepEqual(CaseTrace.evidence(turns[0]), {
    businessInput: "写一版",
    modelInput: "SYSTEM api_key=[REDACTED]\n\nTASK Authorization: [REDACTED]",
    thinking: "思考片段",
    finalOutput: "完整歌词",
    normalized: null,
  });
});

test("evidence labels missing values without fabricating them", () => {
  const [turn] = CaseTrace.buildTurns([
    event(1, "turn_started", "sup-1", { role: "supervisor" }),
  ]);

  assert.deepEqual(CaseTrace.evidence(turn), {
    businessInput: "未记录",
    modelInput: "未记录",
    thinking: "未记录",
    finalOutput: "未记录",
    normalized: null,
  });
});

test("manual continue is a human intervention input and never fabricates an Agent route", () => {
  const instruction = "请只检查当前歌词的叙事断点";
  const turns = CaseTrace.buildTurns([
    event(1, "manual_continue", null, {
      target: "reviewer",
      instruction,
      parent_turn_id: "review-old",
    }),
    event(2, "turn_started", "review-manual", {
      role: "reviewer",
      session_id: "cold-review-session",
    }),
    event(3, "actual_model_input", "review-manual", {
      role: "reviewer",
      task_prompt: "系统生成的默认冷审输入",
      session_id: "cold-review-session",
    }),
  ]);

  assert.equal(turns[0].inbound, null);
  assert.deepEqual(CaseTrace.routeLinks(turns), []);
  assert.deepEqual({ ...turns[0].humanIntervention }, {
    target: "reviewer",
    instruction,
    parentTurnId: "review-old",
    eventId: 1,
    createdAt: "2026-07-29T08:00:01Z",
  });
  const evidence = CaseTrace.evidence(turns[0]);
  assert.equal(evidence.businessInput, instruction);
  assert.match(evidence.modelInput, /系统生成的默认冷审输入/);
  assert.doesNotMatch(evidence.modelInput, new RegExp(instruction));
});

test("redacts JSON-shaped model secrets while keeping non-sensitive business text", () => {
  const redactedJson = CaseTrace.redact(JSON.stringify({
    api_key: "secret-json",
    nested: { Token: "token-json", password: "password-json", title: "山歌素材" },
    items: [{ secret: "nested-secret", line: "河边对歌" }],
    authorization: "Bearer authorization-json",
  }));

  for (const secret of ["secret-json", "token-json", "password-json", "nested-secret", "authorization-json"]) {
    assert.doesNotMatch(redactedJson, new RegExp(secret));
  }
  assert.match(redactedJson, /山歌素材/);
  assert.match(redactedJson, /河边对歌/);
  assert.deepEqual(JSON.parse(redactedJson), {
    api_key: "[REDACTED]",
    nested: { Token: "[REDACTED]", password: "[REDACTED]", title: "山歌素材" },
    items: [{ secret: "[REDACTED]", line: "河边对歌" }],
    authorization: "[REDACTED]",
  });

  const redactedText = CaseTrace.redact('api_key="quoted-key" token: \'quoted-token\' password=plain-password Authorization: Bearer bearer-secret 正常业务说明');
  for (const secret of ["quoted-key", "quoted-token", "plain-password", "bearer-secret"]) {
    assert.doesNotMatch(redactedText, new RegExp(secret));
  }
  assert.match(redactedText, /正常业务说明/);
});

test("redacts malformed JSON-like sensitive values without swallowing adjacent fields", () => {
  const malformedApiKey = '{"api_key":broken}';
  const malformedAuthorization = '{"authorization": Bearer leaked-token}';
  const quotedPassword = "password='x'";
  const tokenWithSubject = "token = abc; subject=river";

  for (const [source, secret] of [
    [malformedApiKey, "broken"],
    [malformedAuthorization, "leaked-token"],
    [quotedPassword, "x"],
    [tokenWithSubject, "abc"],
  ]) {
    assert.doesNotMatch(CaseTrace.redact(source), new RegExp(secret));
  }

  assert.match(CaseTrace.redact(malformedApiKey), /"api_key"\s*:\s*\[REDACTED\]}/);
  assert.match(CaseTrace.redact(malformedAuthorization), /"authorization"\s*:\s*\[REDACTED\]}/i);
  assert.match(CaseTrace.redact(tokenWithSubject), /subject=river/);
  assert.equal(CaseTrace.redact("api_key_hint=keep token_count=2"), "api_key_hint=keep token_count=2");
});

test("Case page keeps fixed lanes, panels, and a mounted evidence drawer", () => {
  for (const id of [
    "caseHeader", "caseIdLabel", "caseTaskTitle", "caseSummary", "caseActions",
    "caseProcessPanel", "caseArtifactsPanel", "caseInfoPanel", "turnDrawer",
  ]) assert.match(html, new RegExp(`id="${id}"`));
  assert.match(html, /class="lane-scroll">\s*<div id="laneBoard" class="lane-board">/);
  for (const role of ["supervisor", "generator", "reviewer"]) {
    assert.match(html, new RegExp(`data-role="${role}"`));
  }
  for (const label of ["总控 Agent", "生成 Agent", "审核 Agent"]) assert.match(html, new RegExp(label));
});

test("drawer interaction is exercised in test_app_drawer and route connectors stay Journal-driven", () => {
  assert.match(app, /CaseTrace\.routeLinks\(turns\)/);
});
