const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

const root = path.resolve(__dirname, "..");
const read = relativePath => {
  const filePath = path.join(root, relativePath);
  return fs.existsSync(filePath) ? fs.readFileSync(filePath, "utf8") : "";
};
const tokens = read("static/tokens.css");
const styles = read("static/styles.css");
const html = read("static/index.html");
const app = read("static/app.js");
const caseState = read("app/state.py");

function rule(selector) {
  const escaped = selector.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
  const match = styles.match(new RegExp(`(?:^|\\n)\\s*${escaped}(?:\\s*,[^\\{]+)?\\s*\\{([^}]*)\\}`, "s"));
  assert.ok(match, `missing CSS rule for ${selector}`);
  return match[1];
}

function hasDeclaration(selector, property, value) {
  const declaration = `${property}\\s*:\\s*${value}`;
  assert.match(rule(selector), new RegExp(declaration));
}

const approvedSurfaceValues = new Set([
  "var(--color-canvas)",
  "var(--color-surface)",
  "var(--color-surface-muted)",
  "var(--color-surface-input)",
  "var(--surface-status-running)",
  "var(--surface-status-waiting)",
  "var(--surface-status-success)",
  "var(--surface-status-failed)",
  "var(--color-brand)",
  "var(--color-brand-hover)",
  "var(--color-status-running)",
  "var(--color-status-waiting)",
  "var(--color-status-success)",
  "var(--color-status-failed)",
  "transparent",
  "inherit",
  "none",
]);

const approvedRawLogValues = new Set(["#29231D"]);

function surfaceDeclarationViolations(source) {
  const violations = [];
  const withoutComments = source.replace(/\/\*[\s\S]*?\*\//g, "");
  for (const match of withoutComments.matchAll(/(?:^|\n)\s*([^@][^{]+)\{([^{}]*)\}/g)) {
    const selector = match[1].trim();
    for (const rawDeclaration of match[2].split(";")) {
      const declaration = rawDeclaration.trim();
      if (!declaration) continue;
      const colon = declaration.indexOf(":");
      if (colon < 0) {
        if (/background|\\/i.test(declaration)) {
          violations.push({ selector, property: declaration, value: "" });
        }
        continue;
      }
      const rawProperty = declaration.slice(0, colon).trim();
      const value = declaration.slice(colon + 1).trim();
      const property = rawProperty.toLowerCase();
      if (rawProperty.includes("\\")) {
        violations.push({ selector, property: rawProperty, value });
        continue;
      }
      if (property !== "background" && property !== "background-color") {
        if (/background/i.test(rawProperty)) violations.push({ selector, property, value });
        continue;
      }
      const allowed = selector === '.raw-log-viewer[data-theme="dark"]'
        ? approvedRawLogValues.has(value)
        : approvedSurfaceValues.has(value);
      if (!allowed) violations.push({ selector, property, value });
    }
  }
  return violations;
}

function caseStatusValues() {
  const block = caseState.match(/class CaseStatus\(str, Enum\):([\s\S]*?)\n\nclass TurnStatus/);
  assert.ok(block, "CaseStatus enum must exist");
  return [...block[1].matchAll(/^\s+\w+\s*=\s*"([^"]+)"/gm)].map(match => match[1]);
}

function statusPresentation() {
  const bootFailureHandler = /\nboot\(\)\.catch\([\s\S]*?\n\}\);\s*$/;
  assert.match(app, bootFailureHandler);
  const sandbox = {
    ModelConfig: { roles: [] },
    document: { querySelector() { return null; } },
  };
  sandbox.globalThis = sandbox;
  vm.runInNewContext(
    app.replace(bootFailureHandler, "\nglobalThis.__statusPresentation = statusPresentation;\n"),
    sandbox,
    { filename: "static/app.js" },
  );
  return sandbox.__statusPresentation;
}

test("visual tokens match the approved editorial system", () => {
  for (const expected of [
    "--color-canvas: #F4EFE6",
    "--color-surface: #FFFCF7",
    "--color-surface-input: #F5EFE7",
    "--color-ink: #29231D",
    "--color-brand: #B7462F",
    "--color-status-failed: #A44343",
    "--font-serif: \"Noto Serif SC\", \"Songti SC\", serif",
    "--space-4: 16px",
    "--shadow-drawer: -16px 12px 40px rgba(47, 36, 24, 0.14)",
  ]) assert.ok(tokens.includes(expected), `missing token ${expected}`);
});

test("default controls use shared light surfaces and keep dark mode opt-in", () => {
  hasDeclaration(".global-nav", "background", "var\\(--color-surface\\)");
  hasDeclaration("input, textarea, select", "background", "var\\(--color-surface-input\\)");
  hasDeclaration(".panel, .card, .drawer", "background", "var\\(--color-surface\\)");
  hasDeclaration(".evidence-surface", "background", "var\\(--color-surface-input\\)");
  hasDeclaration(".thinking-control", "background", "inherit");
  hasDeclaration('.raw-log-viewer[data-theme="dark"]', "background", "#29231D");
  assert.doesNotMatch(styles, /glassmorphism|backdrop-filter|linear-gradient/i);
  assert.deepEqual(surfaceDeclarationViolations(`${tokens}\n${styles}`), []);
});

test("surface declaration allowlist fails closed for unapproved color syntax", () => {
  const fixtureStyles = `
.approved { background: var(--color-surface); }
.approved-status { background-color: var(--surface-status-running); }
.transparent { background: transparent; }
.inherited { background: inherit; }
.empty { background: none; }
.raw-log-viewer[data-theme="dark"] { background: #29231D; }
.percent-rgb { background: rgb(0% 0% 0%); }
.turn-hsl { background-color: hsl(.5turn 100% 10%); }
.literal-hex { background: #111; }
.unknown-variable { background: var(--unknown-dark); }
.uppercase-property { Background: #111; }
.comment-property { background/**/: #111; }
.escaped-property { b\\61 ckground: #111; }
.RAW-LOG-VIEWER[data-theme="dark"] { background: #29231D; }
.raw-log-viewer/**/[data-theme="dark"] { background: #29231D; }
`;
  assert.deepEqual(
    surfaceDeclarationViolations(fixtureStyles),
    [
      { selector: ".percent-rgb", property: "background", value: "rgb(0% 0% 0%)" },
      { selector: ".turn-hsl", property: "background-color", value: "hsl(.5turn 100% 10%)" },
      { selector: ".literal-hex", property: "background", value: "#111" },
      { selector: ".unknown-variable", property: "background", value: "var(--unknown-dark)" },
      { selector: ".uppercase-property", property: "background", value: "#111" },
      { selector: ".comment-property", property: "background", value: "#111" },
      { selector: ".escaped-property", property: "b\\61 ckground", value: "#111" },
      { selector: ".RAW-LOG-VIEWER[data-theme=\"dark\"]", property: "background", value: "#29231D" },
    ],
  );
});

test("interactive states include visible focus, disabled, loading and error feedback", () => {
  hasDeclaration(":focus-visible", "outline", "2px solid var\\(--color-brand\\)");
  assert.match(rule("button:disabled, input:disabled, select:disabled, textarea:disabled"), /cursor:\s*not-allowed/);
  assert.match(rule(".is-loading"), /cursor:\s*wait/);
  assert.match(rule(".field-error"), /color:\s*var\(--color-status-failed\)/);
  assert.match(rule(".status-badge"), /gap:\s*var\(--space-1\)/);
});

test("shared components expose selected, error and loading states without dark surfaces", () => {
  hasDeclaration(".has-error input, .has-error textarea, .has-error select", "border-color", "var\\(--color-status-failed\\)");
  hasDeclaration('.card[aria-selected="true"]', "border-color", "var\\(--color-brand\\)");
  hasDeclaration(".data-table thead", "background", "var\\(--color-surface-muted\\)");
  hasDeclaration(".data-table tbody tr:hover", "background", "var\\(--color-surface-input\\)");
  hasDeclaration(".drawer.is-loading", "background", "var\\(--color-surface\\)");
});

test("mounted drawer and rendered Thinking use the shared accessible light control", () => {
  assert.match(html, /<aside id="turnDrawer" class="turn-drawer"[^>]*hidden><\/aside>/);
  hasDeclaration("#turnDrawer.turn-drawer", "background", "var\\(--color-surface\\)");
  assert.match(app, /<details class="evidence-surface thinking-control thinking-details"><summary class="thinking-control"[^>]*>/);
  hasDeclaration(".thinking-details > .thinking-control", "min-height", "44px");
  hasDeclaration(".thinking-details > .thinking-control", "background", "var\\(--color-surface-input\\)");
  hasDeclaration(".thinking-details > .thinking-control:hover", "border-color", "var\\(--color-border-strong\\)");
  hasDeclaration(".tag-entry input", "min-height", "44px");
  hasDeclaration(".tag-chip", "min-height", "44px");
  hasDeclaration(".tag-chip", "min-width", "44px");
});

test("manual continue has persistent labels and exposes only supported targets", () => {
  assert.match(html, /<label[^>]*for="continueTarget"[^>]*>[^<]*人工继续目标/);
  assert.match(html, /id="continueTarget"[^>]*aria-describedby="continueTargetHelp"/);
  assert.match(html, /<label[^>]*for="continueInstruction"[^>]*>[^<]*人工补充指令/);
  assert.match(html, /id="continueInstruction"[^>]*aria-describedby="continueInstructionHelp"/);
  assert.match(html, /id="continueTargetHelp"[^>]*>[^<]*审核需新冷审/);
  const target = html.match(/<select id="continueTarget"[\s\S]*?<\/select>/);
  assert.ok(target, "manual continue target select must exist");
  assert.doesNotMatch(target[0], /value="reviewer"/);
});

test("tag removal controls receive an accessible action name", () => {
  assert.match(app, /chip\.setAttribute\("aria-label", `移除标签 \$\{tag\}`\)/);
});

test("rendered task and runtime states include text plus semantic state", () => {
  assert.match(app, /function statusPresentation\(status\)/);
  assert.match(app, /class="task-status"[^>]*aria-hidden="true"/);
  assert.match(app, /class="task-status-label">\$\{status\.label\}<\/span>/);
  assert.match(app, /function setRuntimeStatus\(tone, label\)/);
  assert.match(app, /setRuntimeStatus\("error", "服务检查失败"\)/);
  assert.match(html, /id="runtimeStatus" role="status" aria-live="polite" data-status="pending"/);
  assert.match(html, /id="caseStatusBadge"[^>]*role="status"[^>]*aria-live="polite"/);
  hasDeclaration('#runtimeStatus[data-status="success"]', "color", "var\\(--color-status-success\\)");
  hasDeclaration('#runtimeStatus[data-status="running"]', "color", "var\\(--color-status-running\\)");
  hasDeclaration('#runtimeStatus[data-status="warning"]', "color", "var\\(--color-status-waiting\\)");
  hasDeclaration('#runtimeStatus[data-status="error"]', "color", "var\\(--color-status-failed\\)");
  hasDeclaration('#runtimeStatus[data-status="offline"]', "color", "var\\(--color-status-failed\\)");
  assert.doesNotMatch(
    app.match(/function renderState\(info\)[\s\S]*?\n}\n\nfunction renderCaseTabs/)[0],
    /setRuntimeStatus/,
  );
});

test("review Session text in version controls remains necessary readable text", () => {
  hasDeclaration("#lyricVersionTimeline small", "font", "12px\\/1\\.45 var\\(--font-mono\\)");
});

test("every real CaseStatus has an explicit frontend semantic presentation", () => {
  const expected = {
    created: { tone: "pending", label: "已创建" },
    running: { tone: "running", label: "正在生产" },
    waiting_human: { tone: "warning", label: "等待人工" },
    delivered: { tone: "success", label: "已交付" },
    evaluation_complete: { tone: "success", label: "评估完成" },
    quarantined: { tone: "error", label: "已隔离" },
    cancelled: { tone: "error", label: "已取消" },
    failed: { tone: "error", label: "任务失败" },
  };
  assert.deepEqual(caseStatusValues(), Object.keys(expected));
  const present = statusPresentation();
  for (const [status, presentation] of Object.entries(expected)) {
    assert.deepEqual({ ...present(status) }, presentation, `${status} needs an explicit presentation`);
  }
});

test("shell declares language, skip link and visible page title", () => {
  assert.match(html, /<html lang="zh-CN">/);
  assert.match(html, /<link rel="icon" href="data:image\/svg\+xml,/);
  assert.match(html, /class="skip-link"/);
  assert.match(html, /id="pageTitle"/);
  assert.match(html, /href="\/static\/tokens\.css"[\s\S]*href="\/static\/styles\.css"/);
});

test("shell exposes route announcements, scoped table headers and an accessible drawer", () => {
  assert.match(html, /id="appMain"[^>]*tabindex="-1"/);
  assert.match(html, /id="routeStatus"[^>]*role="status"[^>]*aria-live="polite"/);
  assert.match(html, /id="routeError"[^>]*role="alert"/);
  assert.equal((html.match(/<th scope="col">/g) || []).length, 6);
  assert.match(
    html,
    /id="turnDrawer"[^>]*role="dialog"[^>]*aria-modal="true"[^>]*aria-labelledby="turnDrawerTitle"/,
  );
  assert.match(app, /id="turnDrawerTitle"/);
});

test("a route failure keeps its alert instead of replacing it with a loaded announcement", () => {
  assert.match(
    app,
    /state\.routeLoadToken === loadToken && \$\("#routeError"\)\?\.hidden/,
  );
});

test("narrow layout becomes Case cards while preserving three scrollable lanes and a full drawer", () => {
  const narrow = styles.match(/@media\s*\(max-width:\s*900px\)\s*\{([\s\S]*?)\n\}/);
  assert.ok(narrow, "missing the approved 900px responsive boundary");
  for (const expected of [
    /\.task-table thead\s*\{[^}]*position:\s*absolute/s,
    /\.task-table tr\s*\{[^}]*display:\s*grid/s,
    /\.task-table td::before\s*\{[^}]*content:\s*attr\(data-label\)/s,
    /\.create-layout\s*\{[^}]*grid-template-columns:\s*1fr/s,
    /\.create-steps\s*\{[^}]*display:\s*flex[^}]*overflow-x:\s*auto/s,
    /\.case-header\s*\{[^}]*flex-direction:\s*column/s,
    /\.case-header\s*>\s*div:first-child\s*\{[^}]*width:\s*100%/s,
    /\.case-actions\s*\{[^}]*width:\s*100%[^}]*min-width:\s*0/s,
    /\.case-header \.technical-meta\s*\{[^}]*overflow-wrap:\s*anywhere/s,
    /\.case-tabs\s*\{[^}]*overflow-x:\s*auto/s,
    /\.lane-scroll\s*\{[^}]*overflow-x:\s*auto/s,
    /\.lane-board\s*\{[^}]*min-width:\s*960px/s,
    /#turnDrawer\.turn-drawer\s*\{[^}]*inset:\s*0[^}]*width:\s*100%/s,
  ]) assert.match(narrow[1], expected);
  assert.match(app, /data-label="生产任务"/);
  assert.match(app, /data-label="状态"/);
  assert.match(app, /data-label="风格模板"/);
});

test("lyric and template pages keep semantic content containers", () => {
  assert.match(html, /id="finalDeliveryLyric"[^>]*class="[^"]*lyric-text/);
  assert.match(html, /id="lyricLineDiff"/);
  assert.match(html, /id="templateList"/);
  assert.match(html, /id="templateDetail"/);
});

test("template deep links pass the parsed template ID into the safe detail loader", () => {
  assert.match(app, /renderTemplatePage\(route\.templateId, route, loadToken\)/);
});

test("opening another Case clears its selected lyric version", () => {
  const openCaseBody = app.match(/async function openCase\([\s\S]*?\n}\n\nfunction renderState/);
  assert.ok(openCaseBody, "openCase must exist");
  assert.match(openCaseBody[0], /state\.artifactVersion = null/);
});

test("reduced motion is respected", () => {
  assert.match(styles, /@media\s*\(prefers-reduced-motion:\s*reduce\)\s*\{[\s\S]*transition-duration:\s*0\.01ms/);
});
