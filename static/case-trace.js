(function exposeCaseTrace(root, factory) {
  const api = factory();
  if (typeof module === "object" && module.exports) {
    module.exports = api;
  } else {
    root.CaseTrace = api;
  }
})(typeof globalThis === "object" ? globalThis : this, function createCaseTrace() {
  const agentRoles = new Set(["supervisor", "generator", "reviewer"]);
  const terminalEvents = new Set(["turn_terminal", "contract_invalid", "semantic_output_invalid"]);
  const missing = "未记录";

  function isAgentRole(value) {
    return agentRoles.has(value);
  }

  function isSensitiveKey(key) {
    const normalized = String(key).toLowerCase().replace(/[_-]/g, "");
    return ["apikey", "token", "secret", "password", "authorization"].includes(normalized);
  }

  function redactJson(value) {
    if (Array.isArray(value)) return value.map(redactJson);
    if (value && typeof value === "object") {
      return Object.fromEntries(Object.entries(value).map(([key, item]) => [
        key,
        isSensitiveKey(key) ? "[REDACTED]" : redactJson(item),
      ]));
    }
    return value;
  }

  function redactText(text) {
    return text.replace(
      /(^|[^A-Za-z0-9_-])((?:"|')?(?:api[_-]?key|token|secret|password|authorization)(?:"|')?\s*[:=]\s*)(?:(?:bearer|basic)\s+)?(?:"(?:\\.|[^"])*"|'(?:\\.|[^'])*'|[^\s,;}\]]+)/gim,
      "$1$2[REDACTED]",
    );
  }

  function redact(text) {
    const source = String(text || "");
    const trimmed = source.trim();
    if (trimmed.startsWith("{") || trimmed.startsWith("[")) {
      try {
        return JSON.stringify(redactJson(JSON.parse(trimmed)));
      } catch (error) {
        // Fall through to serialized-text redaction for malformed JSON logs.
      }
    }
    return redactText(source);
  }

  function latestSourceTurn(turns, role) {
    for (let index = turns.length - 1; index >= 0; index -= 1) {
      const turn = turns[index];
      if (turn.role === role) return turn;
    }
    return null;
  }

  function makeTurn(event, payload, inbound) {
    return {
      id: event.turn_id,
      role: payload.role,
      status: event.status || "queued",
      version: event.content_version || 0,
      createdAt: event.created_at || null,
      sessionId: payload.session_id || null,
      systemPrompt: null,
      taskPrompt: null,
      skill: null,
      model: null,
      thinking: "",
      stream: "",
      finalOutput: null,
      partial: null,
      normalized: null,
      adapter: null,
      error: null,
      inbound: inbound || null,
      outbound: null,
      humanIntervention: null,
      firstEventId: event.event_id,
      terminal: false,
    };
  }

  function buildTurns(events) {
    const turns = [];
    const turnMap = new Map();
    const pendingRoutes = { supervisor: [], generator: [], reviewer: [] };
    const pendingHumanInterventions = { supervisor: [], generator: [], reviewer: [] };

    for (const event of events || []) {
      const payload = event.payload || {};
      if (event.event_type === "manual_continue") {
        if (!isAgentRole(payload.target) || typeof payload.instruction !== "string") continue;
        pendingHumanInterventions[payload.target].push({
          target: payload.target,
          instruction: payload.instruction,
          parentTurnId: payload.parent_turn_id || null,
          eventId: event.event_id,
          createdAt: event.created_at || null,
        });
        continue;
      }
      if (event.event_type === "route") {
        const source = payload.source;
        const target = payload.target;
        if (!isAgentRole(target)) continue;
        const sourceTurn = isAgentRole(source) ? latestSourceTurn(turns, source) : null;
        if (sourceTurn && sourceTurn.terminal) continue;
        const route = {
          source,
          target,
          kind: payload.kind || "normal",
          message: payload.message || null,
          eventId: event.event_id,
          createdAt: event.created_at || null,
        };
        pendingRoutes[target].push(route);
        if (sourceTurn) sourceTurn.outbound = route;
        continue;
      }

      if (event.event_type === "turn_queued" || event.event_type === "turn_started") {
        if (!event.turn_id || !isAgentRole(payload.role)) continue;
        let turn = turnMap.get(event.turn_id);
        if (!turn) {
          turn = makeTurn(event, payload, pendingRoutes[payload.role].shift());
          turn.humanIntervention = pendingHumanInterventions[payload.role].shift() || null;
          turnMap.set(event.turn_id, turn);
          turns.push(turn);
        }
        turn.status = event.status || turn.status;
        turn.sessionId = payload.session_id || turn.sessionId;
        turn.version = event.content_version || turn.version;
        continue;
      }

      const turn = turnMap.get(event.turn_id);
      if (!turn) continue;
      if (event.content_version) turn.version = event.content_version;

      if (event.event_type === "actual_model_input") {
        turn.systemPrompt = payload.system_prompt || null;
        turn.taskPrompt = payload.task_prompt || null;
        turn.skill = payload.skill || null;
        turn.model = payload.model || null;
        turn.sessionId = payload.session_id || turn.sessionId;
      } else if (event.event_type === "thinking_delta") {
        turn.thinking += payload.text || "";
      } else if (event.event_type === "text_delta") {
        turn.stream += payload.text || "";
      } else if (event.event_type === "message_completed") {
        turn.finalOutput = payload.final_output || null;
        turn.sessionId = payload.session_id || turn.sessionId;
        turn.status = "completed";
      } else if (event.event_type === "business_output_normalized") {
        turn.normalized = payload.result ?? null;
        turn.adapter = payload.adapter || null;
      } else if (terminalEvents.has(event.event_type)) {
        turn.error = payload.error || payload.reason || payload.attempt_status || "未形成 completed 输出";
        turn.partial = payload.raw_final || payload.partial || null;
        turn.status = event.status || "failed";
        turn.terminal = true;
        turn.outbound = null;
      }
    }
    return turns;
  }

  function routeLinks(turns) {
    const links = [];
    for (const source of turns || []) {
      if (!source.outbound || source.terminal) continue;
      const target = turns.find(turn => (
        turn.inbound
        && turn.inbound.eventId === source.outbound.eventId
        && turn.role === source.outbound.target
      ));
      if (!target) continue;
      links.push({
        sourceTurnId: source.id,
        targetTurnId: target.id,
        sourceRole: source.role,
        targetRole: target.role,
        kind: source.outbound.kind || "normal",
        eventId: source.outbound.eventId,
      });
    }
    return links;
  }

  function evidence(turn) {
    const modelInput = [turn?.systemPrompt, turn?.taskPrompt]
      .filter(value => typeof value === "string" && value.trim())
      .map(redact)
      .join("\n\n");
    return {
      businessInput: turn?.humanIntervention?.instruction || turn?.inbound?.message || missing,
      modelInput: modelInput || missing,
      thinking: turn?.thinking || missing,
      finalOutput: turn?.finalOutput || turn?.partial || missing,
      normalized: turn?.normalized ?? null,
    };
  }

  return { buildTurns, routeLinks, evidence, redact };
});
