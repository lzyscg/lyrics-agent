# Pi 歌词生产台分层 UI 与视觉系统 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 把当前堆叠在单页中的模板创建、任务列表、三 Agent 泳道和歌词产物重组为可深链接的分层生产台，并落地已经确认的中文编辑工作室视觉系统。

**Architecture:** 保留 FastAPI、Vanilla HTML/CSS/JavaScript 和现有真实 Pi Runtime。FastAPI 只增加安全只读摘要和 SPA 深链接入口；浏览器端增加三个可由 Node 测试的纯逻辑模块，`app.js` 负责路由级视图、API、SSE 与 DOM 协调。页面使用 `/tasks`、`/tasks/new`、`/cases/{case_id}`、`/templates` 和 `/templates/{template_id}`，Agent 轮次证据通过 Case 查询参数控制右侧抽屉。

**Tech Stack:** FastAPI、Python `unittest`、Vanilla HTML/CSS/JavaScript、Node 内置测试运行器、现有 `ModelConfig` / `TemplateComposer`、Playwright 浏览器验收、真实 Pi Case。

## Global Constraints

- 工作分支固定为 `codex/pi-swimlane-lite`，实施起点为已确认视觉规范提交 `f4a4504`。
- 不修改现有 Supervisor Runtime 的路由、Agent 合同、真实 Pi 调用、Session 语义、Case Journal 或代码硬门。
- `app/orchestrator.py` 只允许增加只读 UI DTO 字段和摘要方法；不得改动 `_run_case`、`_call_and_parse`、`_supervisor`、`_generator`、`_reviewer` 或返修流转。
- 默认 `GET /api/templates` 继续只返回 active 模板；draft 只能通过安全目录返回摘要。
- draft 页面不得暴露输入 Schema、推荐模型、Skill / Prompt 正文、Validator、attestation 路径或 Runtime 路径。
- 新建任务只调用 `POST /api/template-cases`，不得回退到旧 `POST /api/cases`。
- 首页任务表必须一行一个 Case；Agent 轮次只在 Case 页面出现。
- 三个 Agent 模型和 Thinking 在 Case 创建时冻结；运行中不可修改。
- Case 页面固定展示总控、生成、审核三个泳道；窄屏只能横向滚动，不得合并为单列。
- 箭头只表示真实 Journal 路由；partial、incomplete、非法合同、错误路由或硬门失败后不得伪造后续流转。
- Thinking 属于本机敏感诊断数据，默认折叠，且与其他证据控件使用相同暖白底色。
- 默认工作流不使用大面积黑底、玻璃拟态、紫粉 AI 渐变或发光效果。
- 页面标题、模板名称、歌词正文可使用宋体；操作、表格、状态使用黑体；技术元数据使用等宽字体。
- 朱砂 `#B7462F` 只用于品牌、主操作和当前焦点，不承担失败状态。
- 正文对比度至少 4.5:1；交互目标至少 44×44px；状态不能只依赖颜色。
- 自动化通过只证明机制正确；最终必须检查真实服务、真实 Case、真实 Journal 和实际浏览器页面。
- 不使用模拟模型输出冒充真实 Pi 验收。
- 每个任务完成测试后单独 Git 提交，保留清晰回滚点。

---

## File Structure

### Backend read models

- `app/orchestrator.py`: 增加 `CaseRuntime.public_summary()`、`updated_at` 和只读 `inputs`；运行方法保持不变。
- `app/case_index.py`: 恢复和索引 UI 所需的 Case 摘要字段，不保存歌词正文。
- `app/template_registry.py`: 输出 active 模板的安全 Skill 链和验收摘要，不输出文件路径或正文。
- `app/server.py`: 提供 SPA 深链接 HTML 和扩展后的安全模板版本摘要。

### Browser pure modules

- `static/navigation.js`: 解析、生成和更新页面 URL；浏览器与 Node 共用。
- `static/task-center.js`: Case 筛选、统计和排序；浏览器与 Node 共用。
- `static/case-trace.js`: 从 Journal 构建轮次、真实路由链接和证据视图模型；浏览器与 Node 共用。

### Browser views

- `static/index.html`: 全局导航和五个路由级页面容器，以及 Case 证据抽屉。
- `static/app.js`: 路由协调、页面加载、模板四步创建、SSE 生命周期和 DOM 渲染。
- `static/template-composer.js`: 保留现有 Schema / payload 纯逻辑。
- `static/model-config.js`: 保留现有三 Agent 模型目录与选择逻辑。
- `static/tokens.css`: 新增颜色、字体、字号、间距、圆角、阴影和动效 Token。
- `static/styles.css`: 重写页面布局和组件状态，所有颜色引用 Token。

### Tests and evidence

- `tests/test_case_index.py`: Case 摘要恢复字段与更新时间。
- `tests/test_server.py`: 摘要隐私、安全模板详情、SPA 深链接和页面区域合同。
- `tests/test_navigation.cjs`: URL 路由、查询参数和深链接。
- `tests/test_task_center.cjs`: Case 统计、筛选和排序。
- `tests/test_case_trace.cjs`: 真实路由、终止流和证据模型。
- `tests/test_ui_visual_contract.cjs`: 视觉 Token、浅色控件和可访问性静态合同。
- `reports/歌词生产台分层UI验收报告.md`: 自动化、截图、真实 Case 和未解决问题。
- `output/playwright/ui-*.png`: 六张真实页面截图。

---

### Task 1: 建立安全的 Case 列表摘要 DTO

**Files:**
- Modify: `app/orchestrator.py:94-139`、`app/orchestrator.py:658-675`、`app/orchestrator.py:1390-1400`
- Modify: `app/case_index.py:68-108`
- Modify: `tests/test_case_index.py:15-113`
- Modify: `tests/test_server.py:42-104`

**Interfaces:**
- Produces `CaseRuntime.public_summary() -> dict[str, Any]`.
- `GET /api/cases` returns summary rows only; it must not return `lyrics`, `final_lyric`, `review`, `hard_validation`, `agent_config`, or full `inputs`.
- Each row contains `case_id`, `task_title`, `status`, `phase`, `template_id`, `template_version`, `task_style`, `content_version`, `repair_count`, `max_repairs`, `turn_count`, `current_role`, `blocking_code`, and `updated_at`.
- `GET /api/cases/{case_id}` continues to return full Case state and adds read-only `inputs` plus `updated_at`.

- [ ] **Step 1: Write failing Case summary tests**

Add to `tests/test_case_index.py`:

```python
def test_reconcile_preserves_task_center_summary_fields(self):
    module = load_index(self)
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory)
        case_id = "case-20260729-summary-test"
        case_dir = root / case_id
        case_dir.mkdir()
        (case_dir / "input.json").write_text(
            json.dumps(
                {
                    "case_id": case_id,
                    "case_kind": "template_production",
                    "creation_schema_version": "template-case-v1",
                    "template_id": "mountain-song",
                    "template_version": "v1",
                    "input": {"reference_lyrics": "参考歌词", "golden_line": "河边等你"},
                },
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )
        (case_dir / "case.snapshot.json").write_text(
            json.dumps(
                {
                    "status": "waiting_human",
                    "phase": "reviewed",
                    "content_version": 2,
                    "repair_count": 1,
                    "max_repairs": 3,
                    "turn_count": 5,
                    "task_title": "河边等你",
                    "task_style": "mountain-song/v1",
                    "template_id": "mountain-song",
                    "template_version": "v1",
                    "current_role": "reviewer",
                    "blocking": {"code": "review_repair"},
                    "updated_at": "2026-07-29T08:00:00+00:00",
                },
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )

        record = module.CaseIndex(root).reconcile()[0]

        self.assertEqual(record["template_id"], "mountain-song")
        self.assertEqual(record["template_version"], "v1")
        self.assertEqual(record["repair_count"], 1)
        self.assertEqual(record["turn_count"], 5)
        self.assertEqual(record["blocking_code"], "review_repair")
        self.assertEqual(record["updated_at"], "2026-07-29T08:00:00+00:00")
        self.assertNotIn("lyrics", record)
```

Add a focused summary test to `tests/test_server.py` by placing a safe record in
`app.state.manager.case_index` and asserting:

```python
def test_case_catalog_is_summary_only(self):
    self.client.app.state.manager.case_index.upsert(
        {
            "case_id": "case-20260729-summary-only",
            "case_kind": "template_production",
            "creation_schema_version": "template-case-v1",
            "task_title": "摘要任务",
            "status": "delivered",
            "phase": "delivered",
            "content_version": 2,
            "template_id": "mountain-song",
            "template_version": "v1",
            "task_style": "mountain-song/v1",
            "repair_count": 1,
            "max_repairs": 3,
            "turn_count": 5,
            "current_role": None,
            "blocking_code": None,
            "updated_at": "2026-07-29T08:00:00+00:00",
        }
    )

    response = self.client.get("/api/cases")

    self.assertEqual(response.status_code, 200)
    row = next(item for item in response.json() if item["case_id"].endswith("summary-only"))
    self.assertEqual(row["task_title"], "摘要任务")
    for private in ("lyrics", "final_lyric", "review", "hard_validation", "agent_config", "inputs"):
        self.assertNotIn(private, row)
```

- [ ] **Step 2: Run the focused tests and verify failure**

Run:

```bash
cd shan-song-skill-iteration/pi-agent-swimlane-lite
.venv/bin/python -m unittest \
  tests.test_case_index.CaseIndexTests.test_reconcile_preserves_task_center_summary_fields \
  tests.test_server.ServerModelSelectionTests.test_case_catalog_is_summary_only -v
```

Expected: FAIL because the index does not preserve the new summary fields and
`CaseRuntime` has no dedicated summary DTO.

- [ ] **Step 3: Implement summary serialization without changing runtime flow**

In `CaseRuntime`, add:

```python
def _updated_at(self) -> str | None:
    return self.journal.events[-1]["created_at"] if self.journal.events else None

def public_summary(self) -> dict:
    blocking = self._blocking_state()
    return {
        "case_id": self.case_id,
        "case_kind": self.case_kind,
        "creation_schema_version": self.creation_schema_version,
        "task_title": self.input.get("golden_line") or "未命名歌词任务",
        "status": self.status.value,
        "phase": self.phase,
        "template_id": self.template_id,
        "template_version": self.template_version,
        "task_style": (
            self.input.get("style")
            or (
                f"{self.template_id}/{self.template_version}"
                if self.template_id and self.template_version
                else "未指定风格"
            )
        ),
        "content_version": self.content_version,
        "repair_count": self.repair_count,
        "max_repairs": self.max_repairs,
        "turn_count": len(
            {
                event["turn_id"]
                for event in self.journal.events
                if event["event_type"] == "turn_started" and event.get("turn_id")
            }
        ),
        "current_role": self.current_role,
        "blocking_code": (blocking or {}).get("code"),
        "updated_at": self._updated_at(),
    }
```

Add these fields to `public_state()`:

```python
"inputs": dict(self.input),
"updated_at": self._updated_at(),
```

Change `CaseManager.recent()` to overlay loaded Case summaries:

```python
def recent(self) -> list[dict]:
    loaded = {
        case_id: case.public_summary()
        for case_id, case in self.cases.items()
    }
    return [
        loaded.get(record["case_id"], record)
        for record in self.case_index.list_records()
    ]
```

In `_state()`, use the durable `case_state` event time for snapshot and index freshness:

```python
event = await case.journal.append(
    "case_state",
    state,
    status=case.status.value,
    durable=True,
)
state["updated_at"] = event["created_at"]
case.journal.write_snapshot(state)
summary = case.public_summary()
summary["updated_at"] = event["created_at"]
self.case_index.upsert(summary)
```

This replaces the current append / snapshot / manual index block; do not append `case_state`
twice.

In `CaseIndex._record_from_case()`, read the new fields from snapshot and metadata.
When `updated_at` is absent, use the snapshot modification time:

```python
from datetime import datetime, timezone

snapshot_path = case_dir / "case.snapshot.json"
snapshot = _read_object(snapshot_path)
updated_at = snapshot.get("updated_at") or datetime.fromtimestamp(
    snapshot_path.stat().st_mtime,
    tz=timezone.utc,
).isoformat()
```

Do not put lyrics, final output, input text, review bodies, model configuration or Journal events
in `case-index.json`.

- [ ] **Step 4: Run focused and full Python tests**

Run:

```bash
.venv/bin/python -m unittest tests.test_case_index tests.test_server -v
.venv/bin/python -m unittest discover -s tests -v
```

Expected: all Python tests pass, and `/api/cases` payload contains one lightweight record per
Case.

- [ ] **Step 5: Commit**

```bash
git add app/orchestrator.py app/case_index.py tests/test_case_index.py tests/test_server.py
git commit -m "收敛生产任务摘要接口"
```

---

### Task 2: 增加 active 模板的安全运行摘要

**Files:**
- Modify: `app/template_registry.py:29-83`、`app/template_registry.py:193-272`
- Modify: `app/server.py:118-141`
- Modify: `tests/test_template_registry.py`
- Modify: `tests/test_server.py:106-190`

**Interfaces:**
- Produces `TemplateVersion.public_runtime_summary() -> dict[str, Any]`.
- Extends active version response with `skill_chain` and `acceptance`.
- `skill_chain` contains role, Skill name and SHA-256 only.
- `acceptance` contains status, template digest, accepted Case IDs and note only.
- No filesystem path, Prompt / Skill body, report path, credential, provider secret or draft detail is returned.

- [ ] **Step 1: Write failing safe-summary tests**

Add to `TemplateApiTests`:

```python
def test_active_template_version_exposes_safe_runtime_summary(self):
    response = self.client.get("/api/templates/mountain-song/versions/v1")

    self.assertEqual(response.status_code, 200)
    body = response.json()
    self.assertEqual(body["template_id"], "mountain-song")
    self.assertTrue(all(set(item) == {"role", "name", "sha256"} for item in body["skill_chain"]))
    self.assertEqual(body["acceptance"]["status"], "active")
    self.assertIn("template_digest", body["acceptance"])
    self.assertNotIn(str(self.root), response.text)
    for forbidden in ("source", "prompt", "attestation_path", "report_path"):
        self.assertNotIn(forbidden, response.text.lower())

def test_draft_template_cannot_request_runtime_summary(self):
    response = self.client.get("/api/templates/young-contemporary/versions/v1")
    self.assertEqual(response.status_code, 404)
```

Update the `build_template()` test helper to write a `skill-sources.json` and an active
attestation with a deterministic digest and safe evidence Case ID.

- [ ] **Step 2: Run the focused tests and verify failure**

Run:

```bash
.venv/bin/python -m unittest \
  tests.test_server.TemplateApiTests.test_active_template_version_exposes_safe_runtime_summary \
  tests.test_server.TemplateApiTests.test_draft_template_cannot_request_runtime_summary -v
```

Expected: FAIL because the active version response has no Skill chain or acceptance summary.

- [ ] **Step 3: Implement the safe serializer**

Add fields to `TemplateVersion`:

```python
skill_chain: tuple[dict[str, str], ...]
acceptance: dict[str, Any] | None
```

Add:

```python
def public_runtime_summary(self) -> dict[str, Any]:
    return {
        "template_id": self.template_id,
        "template_version": self.version,
        "status": self.status,
        "input_schema": self.input_schema.raw,
        "recommended_models": self.manifest["recommended_models"],
        "has_validator": self.manifest.get("validator") is not None,
        "template_sdk_version": self.manifest["template_sdk_version"],
        "skill_chain": [dict(item) for item in self.skill_chain],
        "acceptance": dict(self.acceptance) if self.acceptance else None,
    }
```

During active version loading, normalize Skill sources to:

```python
skill_chain = tuple(
    {
        "role": role,
        "name": str(item["name"]),
        "sha256": str(item["sha256"]),
    }
    for role in ("generator", "reviewer")
    for item in skill_sources.get(role, [])
)
```

Normalize attestation to:

```python
acceptance = {
    "status": str(attestation["status"]),
    "template_digest": str(attestation["template_digest"]),
    "case_ids": sorted(
        value
        for key, value in (attestation.get("evidence") or {}).items()
        if key.endswith("_case_id") and isinstance(value, str)
    ),
    "note": str((attestation.get("evidence") or {}).get("note") or ""),
}
```

Do not include `source`, report paths, role prompt paths, attestation paths or file contents.
Change the server version route to:

```python
return item.public_runtime_summary()
```

- [ ] **Step 4: Run privacy and regression tests**

Run:

```bash
.venv/bin/python -m unittest tests.test_template_registry tests.test_server.TemplateApiTests -v
.venv/bin/python -m unittest discover -s tests -v
```

Expected: active detail includes only safe metadata; draft detail remains 404; all tests pass.

- [ ] **Step 5: Commit**

```bash
git add app/template_registry.py app/server.py tests/test_template_registry.py tests/test_server.py
git commit -m "公开安全的模板运行摘要"
```

---

### Task 3: 建立可深链接的路由与页面壳

**Files:**
- Create: `static/navigation.js`
- Create: `tests/test_navigation.cjs`
- Modify: `app/server.py:82-86`
- Modify: `static/index.html:1-196`
- Modify: `static/app.js:1-57`
- Modify: `tests/test_server.py:42-104`

**Interfaces:**
- Produces browser global/CommonJS export `Navigation`.
- `Navigation.parse(pathname, search) -> Route`.
- `Navigation.href(route) -> string`.
- `Navigation.withCaseQuery(route, patch) -> string`.
- Valid route names: `tasks`, `task-new`, `case`, `templates`, `template`, `not-found`.
- FastAPI returns the same `index.html` for all five user-facing paths.

- [ ] **Step 1: Write failing navigation tests**

Create `tests/test_navigation.cjs`:

```js
const test = require("node:test");
const assert = require("node:assert/strict");
const Navigation = require("../static/navigation.js");

test("parses every approved page route", () => {
  assert.deepEqual(Navigation.parse("/tasks", ""), {
    name: "tasks",
    query: { q: "", status: "", template: "", sort: "attention", page: 1 },
  });
  assert.deepEqual(Navigation.parse("/tasks/new", ""), { name: "task-new" });
  assert.deepEqual(
    Navigation.parse("/cases/case-20260729-demo", "?tab=artifacts&turn=turn-3"),
    {
      name: "case",
      caseId: "case-20260729-demo",
      tab: "artifacts",
      turnId: "turn-3",
    },
  );
  assert.deepEqual(
    Navigation.parse("/templates", "?q=%E5%B1%B1%E6%AD%8C&status=active"),
    { name: "templates", query: { q: "山歌", status: "active" } },
  );
  assert.deepEqual(
    Navigation.parse("/templates/mountain-song", ""),
    { name: "template", templateId: "mountain-song" },
  );
});

test("builds encoded URLs without losing filters", () => {
  assert.equal(
    Navigation.href({
      name: "tasks",
      query: {
        q: "河边",
        status: "waiting_human",
        template: "mountain-song",
        sort: "updated",
        page: 2,
      },
    }),
    "/tasks?q=%E6%B2%B3%E8%BE%B9&status=waiting_human&template=mountain-song&sort=updated&page=2",
  );
  assert.equal(
    Navigation.withCaseQuery(
      { name: "case", caseId: "case-1", tab: "process", turnId: null },
      { turnId: "turn/2" },
    ),
    "/cases/case-1?tab=process&turn=turn%2F2",
  );
});
```

Add server assertions:

```python
def test_spa_routes_return_the_ui_shell(self):
    for path in (
        "/tasks",
        "/tasks/new",
        "/cases/case-demo",
        "/templates",
        "/templates/mountain-song",
    ):
        response = self.client.get(path)
        self.assertEqual(response.status_code, 200)
        self.assertIn('id="appShell"', response.text)
```

- [ ] **Step 2: Run tests and verify failure**

Run:

```bash
node --test tests/test_navigation.cjs
.venv/bin/python -m unittest tests.test_server.ServerModelSelectionTests.test_spa_routes_return_the_ui_shell -v
```

Expected: FAIL because `navigation.js` and SPA routes do not exist.

- [ ] **Step 3: Implement the pure navigation module**

Use the same UMD wrapper as `model-config.js`. Implement:

```js
function parse(pathname, search = "") {
  const params = new URLSearchParams(search);
  if (pathname === "/" || pathname === "/tasks") {
    return {
      name: "tasks",
      query: {
        q: params.get("q") || "",
        status: params.get("status") || "",
        template: params.get("template") || "",
        sort: params.get("sort") || "attention",
        page: Math.max(1, Number.parseInt(params.get("page") || "1", 10) || 1),
      },
    };
  }
  if (pathname === "/tasks/new") return { name: "task-new" };
  const caseMatch = pathname.match(/^\\/cases\\/([^/]+)$/);
  if (caseMatch) {
    return {
      name: "case",
      caseId: decodeURIComponent(caseMatch[1]),
      tab: ["process", "artifacts", "info"].includes(params.get("tab"))
        ? params.get("tab")
        : "process",
      turnId: params.get("turn"),
    };
  }
  if (pathname === "/templates") {
    return {
      name: "templates",
      query: { q: params.get("q") || "", status: params.get("status") || "" },
    };
  }
  const templateMatch = pathname.match(/^\\/templates\\/([^/]+)$/);
  if (templateMatch) {
    return { name: "template", templateId: decodeURIComponent(templateMatch[1]) };
  }
  return { name: "not-found" };
}

function href(route) {
  if (route.name === "tasks") {
    const params = new URLSearchParams();
    for (const key of ["q", "status", "template"]) {
      if (route.query?.[key]) params.set(key, route.query[key]);
    }
    if (route.query?.sort && route.query.sort !== "attention") {
      params.set("sort", route.query.sort);
    }
    if (Number(route.query?.page) > 1) params.set("page", String(route.query.page));
    return `/tasks${params.size ? `?${params}` : ""}`;
  }
  if (route.name === "task-new") return "/tasks/new";
  if (route.name === "case") {
    const params = new URLSearchParams({ tab: route.tab || "process" });
    if (route.turnId) params.set("turn", route.turnId);
    return `/cases/${encodeURIComponent(route.caseId)}?${params}`;
  }
  if (route.name === "templates") {
    const params = new URLSearchParams();
    if (route.query?.q) params.set("q", route.query.q);
    if (route.query?.status) params.set("status", route.query.status);
    return `/templates${params.size ? `?${params}` : ""}`;
  }
  if (route.name === "template") {
    return `/templates/${encodeURIComponent(route.templateId)}`;
  }
  return "/tasks";
}

function withCaseQuery(route, patch) {
  return href({ ...route, ...patch, name: "case" });
}
```

Export `parse`, `href`, and `withCaseQuery`.

- [ ] **Step 4: Add the route-level HTML shell and FastAPI fallbacks**

Replace the current always-visible layout with:

```html
<body>
  <div id="appShell" class="app-shell">
    <a class="skip-link" href="#appMain">跳到主要内容</a>
    <header id="globalNav" class="global-nav">
      <a data-nav class="brand" href="/tasks">Pi 歌词生产台</a>
      <nav aria-label="全局导航">
        <a data-nav href="/tasks">生产任务</a>
        <a data-nav href="/tasks/new">新建任务</a>
        <a data-nav href="/templates">模板中心</a>
      </nav>
      <span id="runtimeStatus" role="status">正在检查服务</span>
    </header>
    <main id="appMain">
      <section id="tasksPage" data-page="tasks" hidden></section>
      <section id="newTaskPage" data-page="task-new" hidden></section>
      <section id="casePage" data-page="case" hidden></section>
      <section id="templatesPage" data-page="templates" hidden></section>
      <section id="templatePage" data-page="template" hidden></section>
      <section id="notFoundPage" data-page="not-found" hidden></section>
    </main>
    <aside id="turnDrawer" class="turn-drawer" hidden></aside>
  </div>
  <script src="/static/model-config.js"></script>
  <script src="/static/template-composer.js"></script>
  <script src="/static/navigation.js"></script>
  <script src="/static/app.js"></script>
</body>
```

Replace the existing single `@app.get("/")` handler with one helper and these route aliases.
Register them after all `/api` routes:

```python
def _index_file() -> FileResponse:
    return FileResponse(LITE_ROOT / "static" / "index.html")

@app.get("/")
@app.get("/tasks")
@app.get("/tasks/new")
@app.get("/cases/{case_id}")
@app.get("/templates")
@app.get("/templates/{template_id}")
async def ui_shell(case_id: str | None = None, template_id: str | None = None):
    return _index_file()
```

Keep these routes separate from every `/api/*` endpoint; do not add a broad catch-all route.

- [ ] **Step 5: Add browser route coordination**

In `app.js`, implement:

```js
function navigate(href, { replace = false } = {}) {
  history[replace ? "replaceState" : "pushState"]({}, "", href);
  return renderRoute();
}

async function renderRoute() {
  const route = Navigation.parse(location.pathname, location.search);
  document.querySelectorAll("[data-page]").forEach(page => {
    page.hidden = page.dataset.page !== route.name;
  });
  if (route.name !== "case" && state.eventSource) {
    state.eventSource.close();
    state.eventSource = null;
  }
  if (route.name === "tasks") return renderTasksPage(route);
  if (route.name === "task-new") return renderNewTaskPage();
  if (route.name === "case") return renderCasePage(route);
  if (route.name === "templates") return renderTemplatesPage(route);
  if (route.name === "template") return renderTemplatePage(route.templateId);
}

window.addEventListener("popstate", renderRoute);
document.addEventListener("click", event => {
  const link = event.target.closest("a[data-nav]");
  if (!link || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
  event.preventDefault();
  navigate(link.href);
});
```

At this task, keep every currently working component by moving the existing `.task-rail` into
`#tasksPage`, the existing `.composer` into `#newTaskPage`, and the existing `.trace` plus
`.delivery` into `#casePage`. `renderTasksPage()` calls the existing `refreshRecent()`;
`renderNewTaskPage()` ensures model and template catalogs are loaded; `renderCasePage(route)`
calls the existing `openCase(route.caseId)`. `renderTemplatesPage(route)` renders the current safe
catalog into `#templatesPage`, and `renderTemplatePage(templateId)` renders the matching catalog
summary into `#templatePage`. Tasks 5–8 replace those migrated regions with the approved final
layouts.

`boot()` loads health and catalogs required by the current route, then calls `renderRoute()`.
Every route sets `document.title` to `<page title> · Pi 歌词生产台`. A 404 Case or template
renders a local empty state with “返回生产任务” or “返回模板中心”; it must not leave stale
content from the previously opened object. The `not-found` view contains a “返回生产任务”
link and no Case mutation controls.

- [ ] **Step 6: Run route tests and all existing JS tests**

Run:

```bash
node --test tests/test_navigation.cjs tests/test_model_config.cjs tests/test_template_composer.cjs
.venv/bin/python -m unittest tests.test_server -v
```

Expected: all tests pass; directly opening or refreshing each approved URL returns the shell.

- [ ] **Step 7: Commit**

```bash
git add app/server.py static/index.html static/app.js static/navigation.js \
  tests/test_navigation.cjs tests/test_server.py
git commit -m "建立歌词生产台页面路由"
```

---

### Task 4: 落地视觉 Token 与浅色基础组件

**Files:**
- Create: `static/tokens.css`
- Create: `tests/test_ui_visual_contract.cjs`
- Modify: `static/index.html:5-10`
- Modify: `static/styles.css:1-674`

**Interfaces:**
- Produces the CSS custom properties defined in the visual Spec.
- Top navigation, form controls, cards, evidence sections and Thinking control default to light surfaces.
- `.raw-log-viewer[data-theme="dark"]` is the only allowed default stylesheet selector with a dark filled technical surface.

- [ ] **Step 1: Write failing visual contract tests**

Create `tests/test_ui_visual_contract.cjs`:

```js
const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");

const root = path.resolve(__dirname, "..");
const tokens = fs.readFileSync(path.join(root, "static/tokens.css"), "utf8");
const styles = fs.readFileSync(path.join(root, "static/styles.css"), "utf8");
const html = fs.readFileSync(path.join(root, "static/index.html"), "utf8");

test("visual tokens match the approved editorial system", () => {
  for (const expected of [
    "--color-canvas: #F4EFE6",
    "--color-surface: #FFFCF7",
    "--color-surface-input: #F5EFE7",
    "--color-ink: #29231D",
    "--color-brand: #B7462F",
    "--color-status-failed: #A44343",
  ]) assert.ok(tokens.includes(expected));
});

test("default controls use shared light surfaces", () => {
  assert.match(styles, /\\.global-nav\\s*\\{[^}]*background:\\s*var\\(--color-surface\\)/s);
  assert.match(styles, /\\.evidence-surface\\s*\\{[^}]*background:\\s*var\\(--color-surface-input\\)/s);
  assert.match(styles, /\\.thinking-control\\s*\\{[^}]*background:\\s*inherit/s);
  assert.doesNotMatch(styles, /glassmorphism|backdrop-filter|linear-gradient/i);
});

test("shell declares language, skip link and visible page title", () => {
  assert.match(html, /<html lang="zh-CN">/);
  assert.match(html, /class="skip-link"/);
  assert.match(html, /id="pageTitle"/);
});
```

- [ ] **Step 2: Run and verify failure**

Run:

```bash
node --test tests/test_ui_visual_contract.cjs
```

Expected: FAIL because `tokens.css` and the new component classes do not exist.

- [ ] **Step 3: Create the approved Token file**

Create `static/tokens.css`:

```css
:root {
  color-scheme: light;
  --color-canvas: #F4EFE6;
  --color-surface: #FFFCF7;
  --color-surface-muted: #F2EBE2;
  --color-surface-input: #F5EFE7;
  --color-border: #D9CFC2;
  --color-border-strong: #BDAF9F;
  --color-ink: #29231D;
  --color-ink-muted: #746A5E;
  --color-brand: #B7462F;
  --color-brand-hover: #9E3927;
  --color-status-running: #416F89;
  --color-status-waiting: #805314;
  --color-status-success: #2F684F;
  --color-status-failed: #A44343;
  --surface-status-running: #E7EFF3;
  --surface-status-waiting: #F7EEDC;
  --surface-status-success: #E7F1EC;
  --surface-status-failed: #F6E8E8;
  --font-sans: "Noto Sans SC", "PingFang SC", sans-serif;
  --font-serif: "Noto Serif SC", "Songti SC", serif;
  --font-mono: "SFMono-Regular", "JetBrains Mono", monospace;
  --space-1: 4px;
  --space-2: 8px;
  --space-3: 12px;
  --space-4: 16px;
  --space-6: 24px;
  --space-8: 32px;
  --radius-sm: 2px;
  --radius-md: 4px;
  --motion-fast: 150ms;
  --motion-base: 220ms;
  --shadow-drawer: -16px 12px 40px rgba(47, 36, 24, 0.14);
}
```

Link `tokens.css` before `styles.css`.

- [ ] **Step 4: Implement base components**

Rewrite the top of `styles.css` so:

```css
* { box-sizing: border-box; }
body {
  margin: 0;
  background: var(--color-canvas);
  color: var(--color-ink);
  font: 14px/1.55 var(--font-sans);
}
button, input, select, textarea { min-height: 44px; font: inherit; }
:focus-visible {
  outline: 2px solid var(--color-brand);
  outline-offset: 2px;
}
.global-nav { background: var(--color-surface); border-bottom: 3px solid var(--color-brand); }
.page-title, .template-name, .lyric-text { font-family: var(--font-serif); }
.technical-meta { font-family: var(--font-mono); }
.panel, .card, .drawer { background: var(--color-surface); border: 1px solid var(--color-border); }
.primary-action { color: #fff; background: var(--color-brand); border-color: var(--color-brand); }
.primary-action:hover { background: var(--color-brand-hover); }
.evidence-surface { background: var(--color-surface-input); border: 1px solid var(--color-border); }
.thinking-control { background: inherit; }
```

Buttons, inputs, selects, tabs, status badges, tables, cards, empty states, skeletons and drawers
must define default, hover, focus-visible, disabled, loading and error states. Use only one subtle
drawer shadow and no shadow on ordinary cards.

- [ ] **Step 5: Run visual contract and existing Node tests**

Run:

```bash
node --test tests/test_ui_visual_contract.cjs tests/test_navigation.cjs \
  tests/test_model_config.cjs tests/test_template_composer.cjs
```

Expected: all Node tests pass.

- [ ] **Step 6: Commit**

```bash
git add static/tokens.css static/styles.css static/index.html tests/test_ui_visual_contract.cjs
git commit -m "落地中文编辑工作台视觉基础"
```

---

### Task 5: 实现一级生产任务中心

**Files:**
- Create: `static/task-center.js`
- Create: `tests/test_task_center.cjs`
- Modify: `static/index.html` 的 `#tasksPage`
- Modify: `static/app.js` 的 `refreshRecent()`、`renderTaskItem()` 和路由渲染
- Modify: `static/styles.css`

**Interfaces:**
- Produces browser global/CommonJS export `TaskCenter`.
- `TaskCenter.counts(cases) -> {running, attention, delivered, failed}`.
- `TaskCenter.apply(cases, query) -> CaseSummary[]`.
- `TaskCenter.paginate(cases, page, pageSize) -> {items, page, pageCount, total}`.
- `query` has `q`, `status`, `template`, `sort`, and `page`.
- The DOM renders one table row per Case; no Agent round list appears on `/tasks`.

- [ ] **Step 1: Write failing task-center tests**

Create `tests/test_task_center.cjs`:

```js
const test = require("node:test");
const assert = require("node:assert/strict");
const TaskCenter = require("../static/task-center.js");

const cases = [
  {
    case_id: "case-1", task_title: "河边等你", status: "running",
    template_id: "mountain-song", updated_at: "2026-07-29T08:00:00Z",
  },
  {
    case_id: "case-2", task_title: "山梁对歌", status: "waiting_human",
    template_id: "mountain-song", updated_at: "2026-07-29T09:00:00Z",
  },
  {
    case_id: "case-3", task_title: "晚风", status: "delivered",
    template_id: "young-contemporary", updated_at: "2026-07-29T10:00:00Z",
  },
  {
    case_id: "case-4", task_title: "损坏任务", status: "quarantined",
    template_id: null, updated_at: "2026-07-29T11:00:00Z",
  },
];

test("counts business task statuses", () => {
  assert.deepEqual(TaskCenter.counts(cases), {
    running: 1, attention: 1, delivered: 1, failed: 1,
  });
});

test("filters by title, status and template", () => {
  assert.deepEqual(
    TaskCenter.apply(cases, {
      q: "山梁", status: "waiting_human", template: "mountain-song", sort: "updated",
    }).map(item => item.case_id),
    ["case-2"],
  );
});

test("attention sort puts human action and failures first", () => {
  assert.deepEqual(
    TaskCenter.apply(cases, { q: "", status: "", template: "", sort: "attention" })
      .map(item => item.case_id),
    ["case-2", "case-4", "case-3", "case-1"],
  );
});

test("paginates without changing Case grain", () => {
  assert.deepEqual(TaskCenter.paginate(cases, 2, 2), {
    items: cases.slice(2, 4),
    page: 2,
    pageCount: 2,
    total: 4,
  });
});
```

- [ ] **Step 2: Run and verify failure**

Run:

```bash
node --test tests/test_task_center.cjs
```

Expected: FAIL because `task-center.js` does not exist.

- [ ] **Step 3: Implement pure filtering and sorting**

Implement a UMD module with:

```js
const ATTENTION = new Map([
  ["waiting_human", 0],
  ["quarantined", 1],
  ["failed", 1],
  ["orphaned", 1],
  ["delivered", 2],
  ["cancelled", 3],
  ["running", 4],
  ["created", 5],
]);

function apply(cases, query) {
  const needle = String(query.q || "").trim().toLocaleLowerCase("zh-CN");
  return cases
    .filter(item => !needle || `${item.task_title} ${item.case_id}`.toLocaleLowerCase("zh-CN").includes(needle))
    .filter(item => !query.status || item.status === query.status)
    .filter(item => !query.template || item.template_id === query.template)
    .sort((left, right) => {
      if (query.sort === "updated") {
        return String(right.updated_at || "").localeCompare(String(left.updated_at || ""));
      }
      const priority = (ATTENTION.get(left.status) ?? 9) - (ATTENTION.get(right.status) ?? 9);
      return priority || String(right.updated_at || "").localeCompare(String(left.updated_at || ""));
    });
}

function paginate(cases, requestedPage, pageSize) {
  const total = cases.length;
  const pageCount = Math.max(1, Math.ceil(total / pageSize));
  const page = Math.max(1, Math.min(pageCount, Number(requestedPage) || 1));
  const start = (page - 1) * pageSize;
  return {
    items: cases.slice(start, start + pageSize),
    page,
    pageCount,
    total,
  };
}
```

`counts()` maps `waiting_human` to attention and `failed` / `quarantined` / `orphaned`
to failed. `paginate()` clamps the requested page to `1..pageCount`, uses a fixed desktop page
size of 20, and never splits or duplicates a Case.

Load `/static/task-center.js` after `navigation.js` and before `app.js`.

- [ ] **Step 4: Build the task-center page**

`#tasksPage` must contain:

```html
<header class="page-header">
  <div><p class="eyebrow">PRODUCTION CASES</p><h1 id="pageTitle" class="page-title">生产任务</h1></div>
  <a data-nav class="primary-action" href="/tasks/new">新建歌词任务</a>
</header>
<section id="taskStats" class="task-stats" aria-label="任务状态统计"></section>
<form id="taskFilters" class="task-filters" role="search">
  <label>搜索任务<input id="taskSearch" name="q" type="search"></label>
  <label>状态<select id="taskStatusFilter" name="status"></select></label>
  <label>模板<select id="taskTemplateFilter" name="template"></select></label>
  <label>排序<select id="taskSort" name="sort"></select></label>
</form>
<div class="task-table-wrap">
  <table class="task-table">
    <thead><tr><th>生产任务</th><th>状态</th><th>风格模板</th><th>当前阶段</th><th>返修</th><th>更新时间</th></tr></thead>
    <tbody id="taskTableBody"></tbody>
  </table>
</div>
<nav id="taskPagination" class="pagination" aria-label="生产任务分页"></nav>
```

`renderTasksPage(route)` fetches `/api/cases`, updates counters and renders one row per
`TaskCenter.paginate(TaskCenter.apply(), route.query.page, 20)` result. Clicking a row calls
`navigate("/cases/<id>?tab=process")`.
Filter changes use `history.replaceState` with `Navigation.href()` and do not fetch the list again.
Changing any search or filter resets `page` to 1; pagination updates only the `page` query.
Returning from a Case restores query state and the previous scroll position from `history.state`.

Remove the old `.task-rounds` second layer from the task center.

- [ ] **Step 5: Run tests**

Run:

```bash
node --test tests/test_task_center.cjs tests/test_navigation.cjs tests/test_ui_visual_contract.cjs
.venv/bin/python -m unittest tests.test_server -v
```

Expected: all tests pass; task rows remain Case-grain only.

- [ ] **Step 6: Commit**

```bash
git add static/task-center.js static/index.html static/app.js static/styles.css \
  tests/test_task_center.cjs
git commit -m "实现分层生产任务中心"
```

---

### Task 6: 把模板创建改为独立四步页面

**Files:**
- Modify: `static/index.html` 的 `#newTaskPage`
- Modify: `static/app.js:39-409`
- Modify: `static/styles.css`
- Modify: `tests/test_server.py`
- Modify: `tests/test_template_composer.cjs`

**Interfaces:**
- Reuses `TemplateComposer.fieldDescriptors()`, `serializeInputs()` and `templateCasePayload()`.
- Reuses `ModelConfig` catalog and three-role contract.
- Creates a Case only from step 4 through `POST /api/template-cases`.
- On success, navigates to `/cases/{case_id}?tab=process`.

- [ ] **Step 1: Write failing four-step HTML and payload tests**

Add to `tests/test_server.py`:

```python
def test_page_exposes_separate_four_step_template_wizard(self):
    response = self.client.get("/tasks/new")
    self.assertEqual(response.status_code, 200)
    for element_id in (
        "createStepTemplate",
        "createStepInputs",
        "createStepModels",
        "createStepConfirm",
        "createNextBtn",
        "createBackBtn",
        "createSubmitBtn",
    ):
        self.assertIn(f'id="{element_id}"', response.text)
    self.assertNotIn("<details class=\"composer", response.text)
```

Extend `tests/test_template_composer.cjs`:

```js
test("confirmation payload keeps the exact template and three Agent snapshot", () => {
  const payload = Composer.templateCasePayload({
    templateId: "mountain-song",
    templateVersion: "v1",
    schema,
    rawValues: { reference_lyrics: "参考素材", golden_line: "", imagery: "月光" },
    maxRepairs: 3,
    agentConfig: {
      supervisor: { model: "deepseek/a", thinking: "medium" },
      generator: { model: "deepseek/b", thinking: "high" },
      reviewer: { model: "deepseek/c", thinking: "high" },
    },
  });
  assert.equal(payload.template_id, "mountain-song");
  assert.equal(payload.template_version, "v1");
  assert.deepEqual(Object.keys(payload.agent_config), ["supervisor", "generator", "reviewer"]);
});
```

- [ ] **Step 2: Run and verify failure**

Run:

```bash
.venv/bin/python -m unittest \
  tests.test_server.ServerModelSelectionTests.test_page_exposes_separate_four_step_template_wizard -v
node --test tests/test_template_composer.cjs
```

Expected: the page contract fails because the composer is still a top-level `<details>` block.

- [ ] **Step 3: Build the four-step markup**

Inside `#newTaskPage`, add:

```html
<nav class="create-steps" aria-label="创建任务步骤">
  <button type="button" data-step="1">01 选择风格模板</button>
  <button type="button" data-step="2">02 填写生产物料</button>
  <button type="button" data-step="3">03 配置 Agent 模型</button>
  <button type="button" data-step="4">04 确认并启动</button>
</nav>
<form id="templateCaseForm" class="create-workspace">
  <section id="createStepTemplate" data-create-step="1">
    <h2>选择风格模板</h2>
    <div id="templateCatalog" class="template-catalog"></div>
    <div id="templateCatalogError" role="alert" hidden>
      <span id="templateCatalogErrorText"></span>
      <button id="retryTemplatesBtn" type="button">重新加载模板</button>
    </div>
    <label id="templateVersionWrap">模板版本<select id="templateVersion"></select></label>
  </section>
  <section id="createStepInputs" data-create-step="2" hidden>
    <h2>填写生产物料</h2>
    <div id="templateFields" class="template-fields"></div>
    <div id="templateFormError" role="alert" hidden></div>
    <label>最大自动返修轮数<select id="maxRepairs"></select></label>
  </section>
  <section id="createStepModels" data-create-step="3" hidden>
    <h2>配置 Agent 模型</h2>
    <fieldset id="agentModelConfig">
      <legend>三 Agent 冻结配置</legend>
      <div id="modelCatalogError" role="alert" hidden>
        <span id="modelCatalogErrorText"></span>
        <button id="retryModelsBtn" type="button">重新加载模型</button>
      </div>
      <article data-role="supervisor">
        <h3>总控 Agent</h3>
        <label>提供商<select id="supervisorProvider"></select></label>
        <label>模型<select id="supervisorModel"></select></label>
        <label>Thinking<select id="supervisorThinking"></select></label>
      </article>
      <article data-role="generator">
        <h3>生成 Agent</h3>
        <label>提供商<select id="generatorProvider"></select></label>
        <label>模型<select id="generatorModel"></select></label>
        <label>Thinking<select id="generatorThinking"></select></label>
      </article>
      <article data-role="reviewer">
        <h3>审核 Agent</h3>
        <label>提供商<select id="reviewerProvider"></select></label>
        <label>模型<select id="reviewerModel"></select></label>
        <label>Thinking<select id="reviewerThinking"></select></label>
      </article>
    </fieldset>
  </section>
  <section id="createStepConfirm" data-create-step="4" hidden>
    <h2>确认并启动</h2>
    <dl id="createConfirmation"></dl>
  </section>
  <footer class="create-actions">
    <button id="createBackBtn" type="button">上一步</button>
    <button id="createNextBtn" type="button">下一步</button>
    <button id="createSubmitBtn" class="primary-action" type="submit" hidden>
      创建 Case 并开始真实生产
    </button>
  </footer>
</form>
```

Keep existing template, Schema field and model control IDs so the established loaders continue
to work.

- [ ] **Step 4: Implement step gating and confirmation**

Add state:

```js
state.createStep = 1;
state.createDraft = { rawValues: {}, maxRepairs: 3 };
```

Add:

```js
function showCreateStep(step) {
  state.createStep = Math.max(1, Math.min(4, step));
  document.querySelectorAll("[data-create-step]").forEach(section => {
    section.hidden = Number(section.dataset.createStep) !== state.createStep;
  });
  $("#createBackBtn").hidden = state.createStep === 1;
  $("#createNextBtn").hidden = state.createStep === 4;
  $("#createSubmitBtn").hidden = state.createStep !== 4;
  document.querySelectorAll(".create-steps [data-step]").forEach(button => {
    const value = Number(button.dataset.step);
    button.classList.toggle("current", value === state.createStep);
    button.classList.toggle("complete", value < state.createStep);
    button.setAttribute("aria-current", value === state.createStep ? "step" : "false");
  });
}

function validateCreateStep(step) {
  if (step === 1 && !state.selectedTemplateVersion) throw new Error("请选择可生产的模板版本");
  if (step === 2) {
    state.createDraft.rawValues = collectTemplateRawValues();
    TemplateComposer.serializeInputs(state.selectedTemplateSchema, state.createDraft.rawValues);
  }
  if (step === 3) selectedAgentConfig();
}
```

Before entering step 4, render a read-only confirmation of template, non-empty inputs,
`max_repairs` and all three Agent model / Thinking values. `createTemplateCase()` may run only
when `state.createStep === 4`; otherwise prevent submission.

If the template changes after material entry, show a native confirmation dialog, clear only
template-dependent fields after confirmation, and remain on step 1.

- [ ] **Step 5: Preserve failure state and redirect on success**

On POST failure, remain on step 4 and preserve all draft values. On success:

```js
const created = await api("/api/template-cases", {
  method: "POST",
  body: JSON.stringify(payload),
});
resetCreateDraft();
navigate(Navigation.href({
  name: "case",
  caseId: created.case_id,
  tab: "process",
  turnId: null,
}));
```

No code path may call `POST /api/cases`.

- [ ] **Step 6: Run focused and full tests**

Run:

```bash
node --test tests/test_template_composer.cjs tests/test_model_config.cjs \
  tests/test_navigation.cjs tests/test_ui_visual_contract.cjs
.venv/bin/python -m unittest tests.test_server -v
```

Expected: tests pass; step 4 is the only submit point.

- [ ] **Step 7: Commit**

```bash
git add static/index.html static/app.js static/styles.css \
  tests/test_server.py tests/test_template_composer.cjs
git commit -m "拆分模板任务四步创建页"
```

---

### Task 7: 重建三泳道轮次卡片和证据抽屉

**Files:**
- Create: `static/case-trace.js`
- Create: `tests/test_case_trace.cjs`
- Modify: `static/index.html` 的 `#casePage` 和 `#turnDrawer`
- Modify: `static/app.js:482-811`
- Modify: `static/styles.css`

**Interfaces:**
- Produces browser global/CommonJS export `CaseTrace`.
- `CaseTrace.buildTurns(events) -> Turn[]`.
- `CaseTrace.routeLinks(turns) -> RouteLink[]`.
- `CaseTrace.evidence(turn) -> EvidenceViewModel`.
- Case process route is `/cases/{case_id}?tab=process`.
- Drawer route is `/cases/{case_id}?tab=process&turn={turn_id}`.

- [ ] **Step 1: Write failing Journal-to-UI tests**

Create `tests/test_case_trace.cjs`:

```js
const test = require("node:test");
const assert = require("node:assert/strict");
const CaseTrace = require("../static/case-trace.js");

function event(event_id, event_type, turn_id, payload = {}, extra = {}) {
  return {
    event_id, event_type, turn_id, payload,
    content_version: extra.content_version || 0,
    status: extra.status || null,
    created_at: `2026-07-29T08:00:${String(event_id).padStart(2, "0")}Z`,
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

test("evidence exposes input, redacted model input, thinking and final output", () => {
  const turns = CaseTrace.buildTurns([
    event(1, "route", null, { source: "supervisor", target: "generator", message: "写一版" }),
    event(2, "turn_started", "gen-1", { role: "generator", session_id: "case__generator" }),
    event(3, "actual_model_input", "gen-1", {
      role: "generator", system_prompt: "SYSTEM", task_prompt: "TASK", skill: "shan-song-compose",
    }),
    event(4, "thinking_delta", "gen-1", { text: "思考片段" }),
    event(5, "message_completed", "gen-1", { final_output: "完整歌词" }),
  ]);
  assert.deepEqual(CaseTrace.evidence(turns[0]), {
    businessInput: "写一版",
    modelInput: "SYSTEM\\n\\nTASK",
    thinking: "思考片段",
    finalOutput: "完整歌词",
    normalized: null,
  });
});
```

- [ ] **Step 2: Run and verify failure**

Run:

```bash
node --test tests/test_case_trace.cjs
```

Expected: FAIL because `case-trace.js` does not exist.

- [ ] **Step 3: Extract deterministic trace construction**

Move and harden the current `buildTurns()` into a UMD module. Each route gets its
`eventId`; a subsequent `turn_started` consumes only a pending route whose target equals the
turn role. `routeLinks()` must match `turn.outbound.eventId` to the next turn's
`turn.inbound.eventId`:

```js
function routeLinks(turns) {
  const links = [];
  for (const source of turns) {
    if (!source.outbound) continue;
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
```

`turn_terminal`, `contract_invalid` and `semantic_output_invalid` set a terminal status and
never synthesize an outbound route.

Load `/static/case-trace.js` after `task-center.js` and before `app.js`.

Add `turns: []`, `route: null`, and `drawerTrigger: null` to the top-level browser state.
`renderRoute()` assigns the parsed route to `state.route` before rendering a page.

- [ ] **Step 4: Build the Case page structure**

`#casePage` must contain:

```html
<header id="caseHeader" class="case-header">
  <div>
    <p id="caseIdLabel" class="technical-meta"></p>
    <h1 id="caseTaskTitle" class="page-title"></h1>
    <p id="caseSummary"></p>
  </div>
  <div id="caseActions" class="case-actions"></div>
</header>
<aside id="blockingBanner" class="blocking-banner" hidden>
  <strong id="blockingReason"></strong>
  <span id="blockingDetails"></span>
  <code id="blockingCode"></code>
</aside>
<nav class="case-tabs" aria-label="Case 栏目">
  <a data-nav data-case-tab="process">生产过程</a>
  <a data-nav data-case-tab="artifacts">歌词产物</a>
  <a data-nav data-case-tab="info">Case 信息</a>
</nav>
<section id="caseProcessPanel" data-case-panel="process">
  <div class="lane-scroll">
    <div id="laneBoard" class="lane-board">
      <div class="lane-heads">
        <div class="lane-head" data-role="supervisor">总控 Agent</div>
        <div class="lane-head" data-role="generator">生成 Agent</div>
        <div class="lane-head" data-role="reviewer">审核 Agent</div>
      </div>
      <div id="timeline" class="timeline"></div>
      <svg id="links" aria-hidden="true"></svg>
    </div>
  </div>
</section>
<section id="caseArtifactsPanel" data-case-panel="artifacts" hidden>
  <article id="finalDeliveryLyric" class="lyric-text"></article>
  <nav id="lyricVersionTimeline" aria-label="歌词版本"></nav>
  <article id="lyricVersionBody" class="lyric-text"></article>
  <div id="lyricLineDiff"></div>
  <div id="reviewSessionHistory"></div>
  <div id="frozenLineGate"></div>
</section>
<section id="caseInfoPanel" data-case-panel="info" hidden>
  <dl id="caseInputSummary"></dl>
  <dl id="caseRuntimeSnapshot"></dl>
  <div id="caseAgentSnapshots"></div>
  <div id="caseSessionHistory"></div>
</section>
```

The process panel uses one `.turn-row` per call and one `.turn-card` in the matching role
column. Cards show only status, version, Session, action title, conclusion summary and evidence
link. Do not put the full prompt or full output inside the card.

- [ ] **Step 5: Implement the unified evidence drawer**

`CaseTrace.evidence()` returns actual inbound message, concatenated redacted model input,
Thinking, final output and normalized result. Render all evidence blocks with one class:

```html
<section class="evidence-section">
  <header><b>实时思考流</b><span>默认折叠</span></header>
  <details class="evidence-surface thinking-control">
    <summary>展开实时思考片段</summary>
    <pre></pre>
  </details>
</section>
```

Business input, model input, Thinking and final output all use `.evidence-surface`. The model
input uses `.technical-meta`; it does not use a dark background.

Opening a card:

```js
function openTurnDrawer(turnId) {
  const turn = state.turns.find(item => item.id === turnId);
  if (!turn) return;
  renderTurnDrawer(turn);
  $("#turnDrawer").hidden = false;
  $("#turnDrawer").querySelector("button").focus();
  const href = Navigation.withCaseQuery(state.route, { turnId });
  history.replaceState(history.state, "", href);
  state.route = Navigation.parse(location.pathname, location.search);
}
```

Closing restores focus to the triggering card and removes only `turn` from the URL. Refreshing
the deep link reopens the same drawer after the Journal loads.

- [ ] **Step 6: Draw only real route links**

Replace the sequential `drawTurnLinks(turns)` loop with:

```js
for (const link of CaseTrace.routeLinks(turns)) {
  const source = document.getElementById(`turn-${link.sourceTurnId}`);
  const target = document.getElementById(`turn-${link.targetTurnId}`);
  drawConnector(source, target, {
    className: link.kind,
    label: link.kind === "repair" ? "打回" : "系统路由",
  });
}
```

If a route event has no matching target turn, show the outbound route in the source card but do
not draw an arrow to a nonexistent card.

- [ ] **Step 7: Preserve SSE and Case controls**

`renderCasePage(route)` fetches full state and Journal, opens one EventSource, then renders the
selected tab. `closeCaseStream()` closes it when navigating to another Case or page. SSE
reconnection uses the current last event ID and must not close an open evidence drawer or reset
the current tab.

Stop, cancel and manual continue remain Case-page actions. They must never appear in the global
navigation or task center.

- [ ] **Step 8: Run trace and regression tests**

Run:

```bash
node --test tests/test_case_trace.cjs tests/test_navigation.cjs \
  tests/test_task_center.cjs tests/test_ui_visual_contract.cjs
.venv/bin/python -m unittest discover -s tests -v
```

Expected: all tests pass; trace links are driven by route event identity, not visual adjacency.

- [ ] **Step 9: Commit**

```bash
git add static/case-trace.js static/index.html static/app.js static/styles.css \
  tests/test_case_trace.cjs
git commit -m "重建真实消息泳道与证据抽屉"
```

---

### Task 8: 完成歌词产物、Case 信息和模板页面

**Files:**
- Modify: `static/index.html` 的 `#caseArtifactsPanel`、`#caseInfoPanel`、`#templatesPage`、`#templatePage`
- Modify: `static/app.js:816-856` 和模板渲染函数
- Modify: `static/styles.css`
- Modify: `tests/test_server.py`
- Modify: `tests/test_ui_visual_contract.cjs`

**Interfaces:**
- `/cases/{case_id}?tab=artifacts` shows final lyric, versions, full selected lyric, line diff,
  review Session history, frozen-line gate result, copy and UTF-8 text export；最终交付歌词
  必须完整展示。
- `/cases/{case_id}?tab=info` shows inputs, frozen template/model/runtime snapshots and Session history.
- `/templates` uses the safe development catalog.
- `/templates/{template_id}` uses active detail APIs or safe draft summary only.

- [ ] **Step 1: Write failing page-region and privacy tests**

Add server page assertions:

```python
def test_page_shell_has_case_artifact_info_and_template_regions(self):
    response = self.client.get("/")
    for element_id in (
        "finalDeliveryLyric",
        "copyFinalLyricBtn",
        "exportFinalLyricBtn",
        "lyricVersionTimeline",
        "lyricVersionBody",
        "lyricLineDiff",
        "reviewSessionHistory",
        "frozenLineGate",
        "caseInputSummary",
        "caseRuntimeSnapshot",
        "templateList",
        "templateDetail",
    ):
        self.assertIn(f'id="{element_id}"', response.text)
```

Extend `tests/test_ui_visual_contract.cjs`:

```js
test("lyric and template pages keep semantic content containers", () => {
  assert.match(html, /id="finalDeliveryLyric"[^>]*class="[^"]*lyric-text/);
  assert.match(html, /id="lyricLineDiff"/);
  assert.match(html, /id="templateList"/);
  assert.match(html, /id="templateDetail"/);
});
```

- [ ] **Step 2: Run and verify failure**

Run:

```bash
.venv/bin/python -m unittest \
  tests.test_server.ServerModelSelectionTests.test_page_shell_has_case_artifact_info_and_template_regions -v
node --test tests/test_ui_visual_contract.cjs
```

Expected: FAIL because the route-level content regions are incomplete.

- [ ] **Step 3: Implement the歌词产物 tab**

Render in this order:

1. final delivery lyric;
2. version timeline;
3. complete selected version;
4. adjacent version line diff;
5. reviewer Session history;
6. frozen-line gate result.
7. copy and UTF-8 `.txt` export actions for the final delivered lyric.

Use a line-preserving diff:

```js
function lyricLineDiff(before = "", after = "") {
  const left = before.split(/\n/);
  const right = after.split(/\n/);
  const length = Math.max(left.length, right.length);
  return Array.from({ length }, (_, index) => ({
    line: index + 1,
    before: left[index] || "",
    after: right[index] || "",
    changed: left[index] !== right[index],
  }));
}
```

Changed lines render explicit `修改前` and `修改后`. Unchanged lines render one line with
`逐字冻结`. Do not color an entire lyric block red or green. Reviewer Session history is
derived from reviewer `turn_started` events grouped by `content_version`; every version shows
its own Session ID.

Copy uses `navigator.clipboard.writeText(state.caseInfo.final_lyric)`. Export creates a
`text/plain;charset=utf-8` Blob, downloads
`<sanitized-task-title>-<case-id>-final.txt`, and is disabled until `final_lyric` exists.

- [ ] **Step 4: Implement Case 信息**

Render only read-only sections:

```js
renderDefinitionList($("#caseInputSummary"), state.caseInfo.inputs || {});
renderDefinitionList($("#caseRuntimeSnapshot"), {
  template: `${state.caseInfo.template_id}/${state.caseInfo.template_version}`,
  template_digest: state.caseInfo.template_digest,
  runtime_contract_digest: state.caseInfo.platform_runtime_contract_digest,
});
renderAgentSnapshots(state.caseInfo.agent_config, state.caseInfo.agent_config_source);
renderSessionHistory(state.events);
```

No control in this tab may mutate template version, model or Thinking.

- [ ] **Step 5: Implement模板中心 and模板详情**

`renderTemplatesPage()` calls `/api/templates?include_development=true`, renders a name search,
an active / draft status filter, active and draft cards, and provides “使用此模板新建任务”
only for active templates. Search and status filter are stored in a URL such as
`/templates?q=山歌&status=active`; refresh restores them.

`renderTemplatePage(templateId)`:

- locates the safe catalog row first;
- for draft, renders only display name, description, status, development version and disabled
  reason;
- for active, fetches `/api/templates/{id}`, renders an active-version selector, and fetches
  the selected version summary;
- renders overview, input Schema, fixed structural summary from public description and Schema,
  `skill_chain`, and `acceptance`;
- presents overview, input and fixed rules, Skill chain, and acceptance as four tabs;
- never renders Prompt / Skill body or paths;
- never exposes an activation or editing control.

- [ ] **Step 6: Run all automated tests**

Run:

```bash
node --test tests/*.cjs
.venv/bin/python -m unittest discover -s tests -v
```

Expected: all tests pass.

- [ ] **Step 7: Commit**

```bash
git add static/index.html static/app.js static/styles.css \
  tests/test_server.py tests/test_ui_visual_contract.cjs
git commit -m "补齐歌词产物与模板详情页"
```

---

### Task 9: 响应式、可访问性与完整真实验收

**Files:**
- Modify: `static/index.html`
- Modify: `static/app.js`
- Modify: `static/styles.css`
- Modify: `README.md`
- Create: `reports/歌词生产台分层UI验收报告.md`
- Create: `output/playwright/ui-task-center.png`
- Create: `output/playwright/ui-new-task.png`
- Create: `output/playwright/ui-case-swimlane.png`
- Create: `output/playwright/ui-turn-evidence-drawer.png`
- Create: `output/playwright/ui-lyrics-artifacts.png`
- Create: `output/playwright/ui-template-center.png`

**Interfaces:**
- Desktop is the primary operating mode.
- At narrow width, task table becomes Case cards, wizard steps become top progress, lanes
  remain three columns in a horizontal scroll container, and drawer becomes full screen.
- The acceptance report distinguishes automated mechanism evidence, browser evidence and
  real-Pi content evidence.

- [ ] **Step 1: Add accessible state and responsive CSS**

Add:

```css
.skip-link {
  position: fixed;
  left: var(--space-4);
  top: -80px;
  z-index: 100;
}
.skip-link:focus { top: var(--space-4); }
@media (max-width: 900px) {
  .task-table thead { position: absolute; clip: rect(0 0 0 0); }
  .task-table tr { display: grid; border: 1px solid var(--color-border); }
  .create-layout { grid-template-columns: 1fr; }
  .create-steps { display: flex; overflow-x: auto; }
  .lane-scroll { overflow-x: auto; }
  .lane-board { min-width: 960px; }
  .turn-drawer { position: fixed; inset: 0; width: 100%; }
}
@media (prefers-reduced-motion: reduce) {
  *, *::before, *::after {
    scroll-behavior: auto !important;
    transition-duration: 0.01ms !important;
    animation-duration: 0.01ms !important;
  }
}
```

Add live regions for loading and errors, `aria-current` for navigation and tabs, accessible names
for icon buttons, proper table headings and focus trapping / restoration for the drawer.

- [ ] **Step 2: Run the complete automated mechanism suite**

Run:

```bash
.venv/bin/python -m py_compile app/*.py
.venv/bin/python -m unittest discover -s tests -v
node --test tests/*.cjs
git diff --check
```

Expected: Python compile succeeds; every Python and Node test passes; no whitespace errors.

- [ ] **Step 3: Audit the protected implementation boundary**

Run:

```bash
git diff f4a4504 -- app/orchestrator.py
git diff --name-only f4a4504 -- \
  app/pi_stream.py app/prompts.py app/state.py app/validator.py app/template_gate.py \
  templates/mountain-song/versions/v1/skills \
  templates/mountain-song/versions/v1/prompts
```

Expected:

- `app/orchestrator.py` changes are limited to `public_state`, `public_summary`, `_state` index
  serialization and `recent`;
- the second command prints nothing;
- no Supervisor routing, Pi call, Session or gate code changed.

- [ ] **Step 4: Start and inspect the real service**

Run:

```bash
PI_SWIMLANE_PORT=8791 ./start.command
```

In another terminal:

```bash
curl -fsS http://127.0.0.1:8791/api/health
curl -fsS http://127.0.0.1:8791/api/models
curl -fsS 'http://127.0.0.1:8791/api/templates?include_development=true'
curl -fsS http://127.0.0.1:8791/api/cases
```

Expected: health returns `ok: true`; model catalog identifies configured real Pi providers;
template catalog shows active mountain-song and safe draft summaries; Case list has no full
lyrics or secrets.

- [ ] **Step 5: Run browser acceptance against real persisted data**

Use the `playwright` skill against `http://127.0.0.1:8791` and verify:

1. `/tasks` has one row per Case and no Agent rounds;
2. search, status and template filters update the URL and survive refresh;
3. `/tasks/new` has four steps, five template-defined fields and operable three-Agent model
   selects;
4. draft template is visible but cannot be selected;
5. `/cases/{real_case}?tab=process` shows fixed three lanes and only real route arrows;
6. clicking a turn opens `?turn={turn_id}`, keeps the swimlane visible and shows unified light
   evidence surfaces;
7. Thinking is collapsed by default;
8. `/cases/{real_case}?tab=artifacts` shows complete lyrics, line diff and review Session
   changes;
9. `/cases/{real_case}?tab=info` shows frozen inputs, template, model and Session information;
10. `/templates` and `/templates/mountain-song` expose only safe read-only data;
11. 390px viewport preserves three horizontally scrollable lanes and uses a full-screen drawer;
12. keyboard navigation can reach global navigation, filters, tabs, cards, drawer and close
    control with visible focus.

Save the six named screenshots from the real service. Do not use the brainstorming mock page or
mocked API responses for these screenshots.

- [ ] **Step 6: Create and monitor one real normal template Case**

From `/tasks/new`, select the active mountain-song version, provide a real reference lyric, keep
optional fields intentionally visible in the confirmation, select an actually configured Pi
DeepSeek provider/model for all three Agents, and submit.

Verify from the UI and Journal:

- Case contains the frozen template and Agent model snapshot;
- supervisor and generator keep their Case Sessions;
- each lyric version gets a new reviewer Session;
- initial generator output routes to reviewer, not supervisor;
- reviewer approval routes to supervisor before delivery;
- the Case either reaches delivered or stops fail-closed with a visible real reason.

Do not edit Journal files or inject completion events.

- [ ] **Step 7: Re-run the real NEG-PH009-L4 regression**

Run:

```bash
.venv/bin/python scripts/run_real_neg_ph009_l4.py
```

Expected: the script uses real Pi, produces a new reviewer cold Session and preserves the
targeted-repair evidence. A model-quality failure is recorded honestly; it is not converted into
a mechanism pass.

- [ ] **Step 8: Write the acceptance report**

Create `reports/歌词生产台分层UI验收报告.md` with this exact structure:

```markdown
# 歌词生产台分层 UI 验收报告

## 1. 验收版本
- Git commit:
- Pi version:
- Provider / model:
- Template / version:

## 2. 自动化机制测试
- Python:
- Node:
- 结果:

## 3. 页面截图
- 生产任务中心:
- 新建四步任务:
- 三 Agent 泳道:
- 轮次证据抽屉:
- 歌词产物与行级差异:
- 模板中心:

## 4. 正常真实 Pi Case
- Case ID:
- Agent 关键输入和输出:
- 返修前完整歌词:
- 返修后完整歌词:
- 最终完整歌词:
- Session 变化:
- 路由:

## 5. NEG-PH009-L4
- Case ID:
- 问题行:
- 冻结行检查:
- 新审核 Session:
- 真实生成返修:
- 结果:

## 6. 安全与隐私检查
- draft 暴露检查:
- 模型输入脱敏:
- 默认 Thinking 折叠:
- loopback:

## 7. 未解决问题
- 问题:
- 影响:
- 后续建议:
```

Embed the six screenshots with relative Markdown paths. Include full lyrics, not abbreviated
snippets.

- [ ] **Step 9: Update README and run final verification**

Update README routes and startup instructions, then run:

```bash
.venv/bin/python -m py_compile app/*.py
.venv/bin/python -m unittest discover -s tests -v
node --test tests/*.cjs
git diff --check
git status --short
```

Expected: all tests pass, report and screenshots are present, and only this task's intended files
are uncommitted.

- [ ] **Step 10: Commit**

```bash
git add static/index.html static/app.js static/styles.css README.md \
  reports/歌词生产台分层UI验收报告.md output/playwright/ui-*.png
git commit -m "完成分层生产台真实验收"
```

---

## Final Completion Gate

Before calling the UI complete:

1. `git log --oneline f4a4504..HEAD` shows one scoped commit per task.
2. Python and Node suites pass from a clean process.
3. Real service is reachable at `127.0.0.1:8791`.
4. Browser screenshots come from that real service, not the design companion.
5. At least one newly created real template Case is inspected to terminal state.
6. `NEG-PH009-L4` runs with real Pi and a fresh reviewer Session.
7. The report includes full before / after / final lyrics and Session changes.
8. Any model-quality failure remains listed under unresolved issues.
9. `git diff f4a4504` contains no changes to protected Runtime, Prompt, Skill or gate execution
   files beyond the explicitly allowed read-only Case DTO methods.
10. The worktree is clean after the final commit.
