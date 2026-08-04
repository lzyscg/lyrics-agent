# Template-Driven Composer UI Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Replace the legacy new-case form with a schema-driven template Case composer while preserving the existing three-lane Case viewer and Supervisor Runtime.

**Architecture:** Add a safe development catalog that exposes only draft-template summaries, then render active-template version schemas in the existing collapsible composer. A small browser/Node-shared helper owns schema-to-control mapping and input normalization; `app.js` owns fetches, DOM binding, model defaults, and the `POST /api/template-cases` request.

**Tech Stack:** FastAPI, Python unittest, vanilla HTML/CSS/JavaScript, Node built-in test runner, existing `ModelConfig` module, Playwright CLI smoke check.

## Global Constraints

- Do not modify `app/orchestrator.py`, Supervisor Runtime, Pi invocation, template Skill content, or Case Journal format.
- Preserve default `GET /api/templates` active-only behavior.
- `include_development=true` may expose draft summaries only; it must never expose draft schemas, recommended models, Skill/Prompt paths, validators, attestations, or runtime paths.
- The composer creates only template Cases through `POST /api/template-cases`; it must not fall back to `POST /api/cases`.
- Only `reference_lyrics` is required for `mountain-song/v1`; optional blank values are omitted from `inputs`.
- Existing three swimlanes, existing Case browsing, model snapshot semantics, stop/cancel, and manual recovery remain intact.
- Commit each completed task on `codex/pi-swimlane-lite`.

---

## File Structure

- `app/template_registry.py`: safe public active record and safe draft summary serialization.
- `app/server.py`: query parameter that opts into safe development catalog entries.
- `tests/test_server.py`: API privacy and development-catalog behavior tests.
- `static/template-composer.js`: pure schema/control and tag-normalization helpers, exported for browser and Node tests.
- `tests/test_template_composer.cjs`: Node tests for those pure helpers.
- `static/index.html`: template selector, dynamic-field container, inline error/status regions; retains the existing Agent model fieldset and task workspace.
- `static/styles.css`: template card, dynamic field, tag input, loading/error, and disabled-state styles.
- `static/app.js`: catalog/version loading, dynamic DOM rendering, template-recommended model defaults, form validation, and template Case creation.

---

### Task 1: Add a safe development template catalog

**Files:**
- Modify: `app/template_registry.py:34-89`
- Modify: `app/server.py:111-114`
- Modify: `tests/test_server.py:108-157`

**Interfaces:**
- Produces `TemplateRecord.development_summary() -> dict[str, Any]` with only `template_id`, `display_name`, `description`, `status`, `development_version`, `disabled_reason`, and version/status pairs.
- Extends `TemplateRegistry.public_catalog(include_development: bool = False) -> list[dict[str, Any]]`; active records retain `TemplateRecord.public()`, draft records use `development_summary()` only when opted in.
- Extends `GET /api/templates` with `include_development: bool = False`.

- [ ] **Step 1: Write failing API privacy tests**

Add these assertions to `TemplateApiTests`:

```python
def test_development_catalog_includes_safe_draft_summary_only(self):
    response = self.client.get("/api/templates?include_development=true")
    self.assertEqual(response.status_code, 200)
    by_id = {item["template_id"]: item for item in response.json()}
    draft = by_id["young-contemporary"]
    self.assertEqual(draft["status"], "draft")
    self.assertEqual(draft["development_version"], "v1")
    self.assertEqual(draft["versions"], [{"version": "v1", "status": "draft"}])
    for forbidden in ("input_schema", "recommended_models", "skill", "prompt", "validator"):
        self.assertNotIn(forbidden, response.text)

def test_default_catalog_still_hides_draft_templates(self):
    response = self.client.get("/api/templates")
    self.assertEqual([item["template_id"] for item in response.json()], ["mountain-song"])
```

- [ ] **Step 2: Run the focused tests and verify the new test fails**

Run:

```bash
.venv/bin/python -m unittest tests.test_server.TemplateApiTests -q
```

Expected: the new development-catalog test fails because the endpoint currently filters draft records.

- [ ] **Step 3: Implement summary serialization and opt-in endpoint**

Add to `TemplateRecord`:

```python
def development_summary(self) -> dict[str, Any]:
    return {
        "template_id": self.template_id,
        "display_name": self.display_name,
        "description": self.description,
        "status": self.status,
        "development_version": self.development_version,
        "disabled_reason": self.disabled_reason,
        "versions": [
            {"version": item.version, "status": item.status}
            for item in sorted(self.versions.values(), key=lambda value: value.version)
        ],
    }
```

Change `public_catalog` so draft records are appended only when `include_development` is true, and use `development_summary()` for them. Change the server route to:

```python
@app.get("/api/templates")
async def templates(
    request: Request,
    include_development: bool = False,
):
    return manager(request).template_registry.public_catalog(
        include_development=include_development,
    )
```

- [ ] **Step 4: Run focused tests and full server tests**

Run:

```bash
.venv/bin/python -m unittest tests.test_server.TemplateApiTests -q
.venv/bin/python -m unittest tests.test_server -q
```

Expected: all tests pass; default catalog remains active-only and opted-in draft metadata is safe.

- [ ] **Step 5: Commit**

```bash
git add app/template_registry.py app/server.py tests/test_server.py
git commit -m "开放安全的模板开发目录"
```

### Task 2: Create testable schema and tag-input helpers

**Files:**
- Create: `static/template-composer.js`
- Create: `tests/test_template_composer.cjs`

**Interfaces:**
- Produces browser global/CommonJS export `TemplateComposer`.
- `TemplateComposer.fieldDescriptors(schema)` returns ordered `{name, title, required, control, maxLength, maxItems}` records for supported string and string-array properties.
- `TemplateComposer.normalizeTags(raw, maxItems)` returns trimmed, ordered, duplicate-free strings split by comma, Chinese comma, newline, or Enter-normalized text; throws when `maxItems` is exceeded.
- `TemplateComposer.serializeInputs(schema, rawValues)` returns only declared non-empty values and throws `Error("对标歌词为必填")` for missing required `reference_lyrics`.

- [ ] **Step 1: Write failing Node tests**

Create `tests/test_template_composer.cjs`:

```js
const test = require("node:test");
const assert = require("node:assert/strict");
const Composer = require("../static/template-composer.js");

const schema = {
  required: ["reference_lyrics"],
  properties: {
    reference_lyrics: { type: "string", title: "对标歌词", maxLength: 65536 },
    golden_line: { type: "string", title: "金句", maxLength: 200 },
    imagery: { type: "array", title: "意象", maxItems: 3, items: { type: "string" } },
  },
};

test("schema descriptors map long strings and arrays to composer controls", () => {
  assert.deepEqual(Composer.fieldDescriptors(schema).map(item => [item.name, item.control, item.required]), [
    ["reference_lyrics", "textarea", true],
    ["golden_line", "text", false],
    ["imagery", "tags", false],
  ]);
});

test("tag normalization trims, deduplicates and enforces max items", () => {
  assert.deepEqual(Composer.normalizeTags("月光，河水, 月光\n山梁", 3), ["月光", "河水", "山梁"]);
  assert.throws(() => Composer.normalizeTags("甲,乙,丙,丁", 3), /最多 3 项/);
});

test("serialization omits optional blanks and rejects missing reference lyrics", () => {
  assert.deepEqual(Composer.serializeInputs(schema, {
    reference_lyrics: "参考素材", golden_line: "", imagery: "月光, 月光",
  }), { reference_lyrics: "参考素材", imagery: ["月光"] });
  assert.throws(() => Composer.serializeInputs(schema, { reference_lyrics: "" }), /对标歌词为必填/);
});
```

- [ ] **Step 2: Run the test and verify it fails**

Run:

```bash
node --test tests/test_template_composer.cjs
```

Expected: FAIL because `static/template-composer.js` does not exist.

- [ ] **Step 3: Implement the UMD helper**

Use the same browser/CommonJS wrapper pattern as `static/model-config.js`. `fieldDescriptors` must preserve `Object.entries(schema.properties)` order; select `textarea` for string fields with `maxLength > 500`, `tags` for arrays whose `items.type === "string"`, and `text` for other strings. Reject unsupported schema property types with `Error("不支持的模板字段：<name>")`.

`serializeInputs` must read only keys returned by `fieldDescriptors`, trim strings, call `normalizeTags` for arrays, omit blank optional values, and emit `Error("<title>为必填")` for blank required strings or empty required tag arrays.

- [ ] **Step 4: Run Node helper and existing model tests**

Run:

```bash
node --test tests/test_template_composer.cjs tests/test_model_config.cjs
```

Expected: both suites pass.

- [ ] **Step 5: Commit**

```bash
git add static/template-composer.js tests/test_template_composer.cjs
git commit -m "新增模板表单 Schema 处理器"
```

### Task 3: Replace legacy composer markup and add visual states

**Files:**
- Modify: `static/index.html:25-79`
- Modify: `static/styles.css:70-177`
- Test: `tests/test_server.py:63-69`

**Interfaces:**
- Produces IDs used by Task 4: `templateCatalog`, `templateCatalogError`, `retryTemplatesBtn`, `templateVersionWrap`, `templateVersion`, `templateFields`, `templateFormError`, `templateCaseForm`, `startBtn`.
- Retains all existing model-config IDs: `agentModelConfig`, `retryModelsBtn`, role Provider/Model/Thinking selects.

- [ ] **Step 1: Write the failing page-contract test**

Add to `ServerModelSelectionTests`:

```python
def test_page_exposes_template_driven_composer_regions(self):
    response = self.client.get("/")
    self.assertEqual(response.status_code, 200)
    for marker in (
        'id="templateCatalog"',
        'id="templateFields"',
        'id="templateVersion"',
        'id="templateFormError"',
    ):
        self.assertIn(marker, response.text)
    self.assertNotIn('id="requirements"', response.text)
    self.assertNotIn('id="forbidden"', response.text)
```

- [ ] **Step 2: Run the focused page-contract test and verify it fails**

Run:

```bash
.venv/bin/python -m unittest tests.test_server.ServerModelSelectionTests.test_page_exposes_template_driven_composer_regions -q
```

Expected: FAIL because the legacy composer markup is still present.

- [ ] **Step 3: Replace only the composer body markup**

Replace the legacy preset and fields (`preset`, `reference`, `golden`, `style`, `requirements`, `forbidden`) with:

```html
<div class="composer-step">
  <p class="eyebrow">01 · 选择风格模板</p>
  <div id="templateCatalog" class="template-catalog" aria-live="polite"></div>
  <div id="templateCatalogError" class="template-error" hidden>
    <span id="templateCatalogErrorText"></span>
    <button id="retryTemplatesBtn" type="button">重新加载模板</button>
  </div>
</div>
<label id="templateVersionWrap" hidden>模板版本<select id="templateVersion"></select></label>
<form id="templateCaseForm">
  <div id="templateFields" class="template-fields"></div>
  <div id="templateFormError" class="template-error" hidden role="alert"></div>
  <!-- retain the existing agentModelConfig fieldset and actions -->
</form>
```

Add styles for selected/disabled template cards, `active`/`draft` status chips, form field errors, tag-entry chips, and mobile one-column layout. Use the current gray/blue/green/amber token vocabulary; do not alter the workspace, lane, or artifact CSS rules.

- [ ] **Step 4: Run page-contract and server tests**

Run:

```bash
.venv/bin/python -m unittest tests.test_server.ServerModelSelectionTests -q
git diff --check
```

Expected: all server model-selection tests pass and no whitespace errors exist.

- [ ] **Step 5: Commit**

```bash
git add static/index.html static/styles.css tests/test_server.py
git commit -m "替换旧歌词创建表单"
```

### Task 4: Wire catalog loading, dynamic fields, recommended models, and template Case creation

**Files:**
- Modify: `static/index.html:164-165`
- Modify: `static/app.js:1-195`
- Modify: `static/app.js:243-294`
- Test: `tests/test_template_composer.cjs`

**Interfaces:**
- Consumes `TemplateComposer`, `/api/templates?include_development=true`, `/api/templates/{id}/versions/{version}`, `/api/models`, and `/api/template-cases`.
- Produces `state.templateCatalog`, `state.selectedTemplate`, `state.selectedTemplateVersion`, `loadTemplateCatalog()`, `selectTemplate(templateId)`, `loadTemplateVersion(templateId, version)`, and `createTemplateCase(event)`.

- [ ] **Step 1: Extend the failing Node test with request-shape coverage**

Add this exported pure helper test after Task 2’s tests:

```js
test("template case payload has no legacy fields", () => {
  const payload = Composer.templateCasePayload({
    templateId: "mountain-song",
    templateVersion: "v1",
    schema,
    rawValues: { reference_lyrics: "参考素材", golden_line: "", imagery: "月光" },
    maxRepairs: 3,
    agentConfig: {
      supervisor: { model: "opencode/a", thinking: "medium" },
      generator: { model: "opencode/a", thinking: "high" },
      reviewer: { model: "opencode/a", thinking: "high" },
    },
  });
  assert.deepEqual(payload.inputs, { reference_lyrics: "参考素材", imagery: ["月光"] });
  assert.equal("style" in payload, false);
  assert.equal("requirements" in payload, false);
  assert.equal("forbidden_words" in payload, false);
});
```

- [ ] **Step 2: Run the Node test and verify it fails**

Run:

```bash
node --test tests/test_template_composer.cjs
```

Expected: FAIL because `templateCasePayload` is not exported yet.

- [ ] **Step 3: Add `templateCasePayload` and load the catalog in the browser**

Add `TemplateComposer.templateCasePayload({ templateId, templateVersion, schema, rawValues, maxRepairs, agentConfig })` returning exactly:

```js
{
  template_id: templateId,
  template_version: templateVersion,
  inputs: serializeInputs(schema, rawValues),
  max_repairs: maxRepairs,
  agent_config: agentConfig,
}
```

In `boot()`, replace legacy preset loading with `loadTemplateCatalog()` and bind `templateCaseForm` to `createTemplateCase`. Include `<script src="/static/template-composer.js"></script>` before `app.js` in `index.html`.

`loadTemplateCatalog()` fetches `/api/templates?include_development=true`. It renders active cards as buttons and draft cards as disabled cards. It selects the first active template and calls `loadTemplateVersion(templateId, defaultVersion)`.

`loadTemplateVersion()` fetches the active version endpoint, sets `state.selectedTemplateVersion`, renders `TemplateComposer.fieldDescriptors(input_schema)`, and calls `initModelControls(recommended_models)`. Refactor `initModelControls(defaults = state.modelCatalog.defaults)` so it retains the existing legacy defaults only when no template version is selected.

Tag controls must maintain a `data-tags` array, create removable text chips, and normalize pending text through `TemplateComposer.normalizeTags`. No tags are rendered into `innerHTML` without escaping.

`createTemplateCase()` collects raw field values, calls `TemplateComposer.templateCasePayload`, posts it to `/api/template-cases`, then closes the composer and calls `openCase(created.case_id)`. Any helper or server error must be shown in `templateFormError` without clearing entered fields.

- [ ] **Step 4: Run pure-JS, Python, and syntax checks**

Run:

```bash
node --test tests/test_template_composer.cjs tests/test_model_config.cjs
.venv/bin/python -m unittest tests.test_server -q
.venv/bin/python -m py_compile app/*.py
git diff --check
```

Expected: all commands exit 0.

- [ ] **Step 5: Commit**

```bash
git add static/index.html static/app.js static/template-composer.js tests/test_template_composer.cjs
git commit -m "接通模板驱动歌词创建"
```

### Task 5: Verify the real local UI without running a production Case

**Files:**
- Modify: `output/playwright/template-composer-ui.png` (new verification artifact)

**Interfaces:**
- Consumes the completed local FastAPI app and real `/api/templates`, `/api/models`, and version endpoints.
- Produces a browser screenshot proving the live UI renders the active mountain template, disabled draft summary, five schema fields, and template-recommended model controls.

- [ ] **Step 1: Start the local-only application**

Run:

```bash
PI_SWIMLANE_HOST=127.0.0.1 .venv/bin/python -m uvicorn app.server:app --host 127.0.0.1 --port 8791
```

- [ ] **Step 2: Browser-check composer behavior**

Using Playwright CLI, open `http://127.0.0.1:8791/`, expand “新建歌词生产任务”, and verify:

- 山歌民歌 is selectable;
- 年轻流行 is shown as draft/disabled;
- only 对标歌词、金句、意象、规避词、韵脚 appear;
- 对标歌词 has required indicator;
- empty optional fields do not prevent the button from becoming enabled after template and model data load.

Capture:

```bash
bash /Users/lzy/.codex/skills/playwright/scripts/playwright_cli.sh screenshot --filename output/playwright/template-composer-ui.png --full-page
```

- [ ] **Step 3: Do not submit a real production Case during this UI verification**

The production button should not be pressed in this task. Existing real Pi acceptance evidence remains the authority for runtime behavior.

- [ ] **Step 4: Run the full regression suite**

Run:

```bash
.venv/bin/python -m unittest discover -s tests -q
node --test tests/test_model_config.cjs tests/test_template_composer.cjs
git diff --check
```

Expected: all tests pass and the live UI screenshot is present.

- [ ] **Step 5: Commit**

```bash
git add output/playwright/template-composer-ui.png
git commit -m "验证模板创建界面"
```

## Plan Self-Review

- Spec coverage: Tasks 1–4 cover safe draft display, active-version details, dynamic five-field rendering, model defaults, template-only submission, error behavior, and old-viewer preservation. Task 5 covers live UI verification.
- Placeholder scan: no `TBD`, `TODO`, undefined interface names, or generic testing instructions remain.
- Type consistency: `TemplateComposer` owns all field serialization; `app.js` only consumes its documented methods. Backend default catalog remains active-only; development catalog is explicitly opted in and summary-only.
