# Windows x64 Portable Trial Package Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (- [ ]) syntax for tracking.

**Goal:** Build a traceable Windows 10/11 x64 portable trial package that runs the Pi lyric-production console by double-click, uses one shared OpenCode model/API Key for all three Agents, and requires no installed Python, Node.js, Git, or Pi.

**Architecture:** Add a narrow portable boundary around the existing lyric runtime: an environment-backed model override, Windows launcher, release manifest, and reproducible Windows builder. The launcher maps a generic three-field config to OPENCODE_API_KEY, starts only bundled runtimes, and stores private data under LOCALAPPDATA. A clean Windows x64 build and real OpenCode Case are the release authority; macOS checks remain development evidence.

**Tech Stack:** Python 3.12, FastAPI/Uvicorn, vanilla JavaScript, Windows CMD, PowerShell, portable Node.js >=22.19.0, pi-coding-agent 0.81.1, PortableGit/Git Bash, unittest, Node test runner, GitHub Actions Windows runner.

## Global Constraints

- Label every artifact “内部受控试用版”, not unattended production.
- Target Windows 10 Pro 22H2/Windows 11 on Intel/AMD x64 only; no ARM claim.
- All three Agents use provider opencode, model deepseek-v4-flash, and one shared Key.
- Thinking remains supervisor medium, generator high, reviewer high.
- Require no administrator rights and no machine-level Python, Node.js, Git, Pi, provider auth, or PATH.
- Never commit/log a real Key and never pass it in process arguments.
- First release does not accept a custom API Base URL; adding one requires a separately validated provider contract.
- Build a no-Key base archive first; inject the configured archive only on a trusted release machine.
- Store runtime data under %LOCALAPPDATA%\PiSongSwimlaneLite.
- First release exposes only active mountain-song/v1 production.
- Do not change Supervisor Runtime, lyric gates, template rules, or conceal unfinished Agent Loop v2 work.
- Do not claim Windows availability before a clean Windows x64 machine delivers a real OpenCode Case.

## File Map

- app/portable_config.py: validated portable model override and public non-secret view.
- app/config.py and app/orchestrator.py: apply override to Case defaults while preserving role behavior.
- app/provenance.py: Windows-safe data paths and manifest identity without .git.
- app/server.py: portable health plus token-protected drain endpoints.
- static/app.js and static/model-config.js: read-only effective model controls.
- launcher/runtime_env.py: strict data-only runtime.env parser.
- launcher/process_control.py: manifest, singleton, health, start, and safe stop.
- launcher/windows_launcher.py: start/stop/configure entrypoint.
- packaging/windows/: locks, builder, injector, archive audit, and smoke scripts.
- tests/test_portable_config.py, test_portable_runtime.py, test_windows_launcher.py, test_archive_audit.py: mechanism tests.
- reports/windows-portable-trial-acceptance.md: sanitized Windows acceptance.

---

### Task 1: Reconcile Regression Tests with the Current Supervisor-Gated Route

**Files:**
- Modify: tests/test_orchestrator.py
- Modify: tests/test_template_case_runtime.py
- Test: tests/test_orchestrator.py
- Test: tests/test_template_case_runtime.py

**Interfaces:**
- Consumes: current phases initial, generator_candidate_ready, gates_passed/gates_failed, review_completed.
- Produces: scripted fixtures with one Supervisor response per real Supervisor Turn.

- [ ] **Step 1: Reproduce the eight current failures**

    .venv/bin/python -m unittest discover -s tests -q

Expected: 564 tests and the eight already observed failures. Record only test names.

- [ ] **Step 2: Update the one-version delivery fixture**

Use four decisions:

    "supervisor": [
        sup("SEND_GENERATOR", "开始生成"),
        sup("SEND_REVIEWER", "接受候选"),
        sup("SEND_REVIEWER", "门禁通过，送冷审"),
        sup("DELIVER", "审核通过，交付"),
    ]

Assert completed roles:

    [
        "supervisor", "generator", "supervisor",
        "supervisor", "reviewer", "supervisor",
    ]

- [ ] **Step 3: Update gate-repair fixtures**

Use this order for a two-version repair:

    [
        sup("SEND_GENERATOR"),
        sup("SEND_REVIEWER"),
        sup("SEND_GENERATOR"),
        sup("SEND_REVIEWER"),
        sup("SEND_REVIEWER"),
        sup("DELIVER"),
    ]

Replace retired direct hard_gate/template_gate-to-generator assertions with gate-to-supervisor followed by the authorized repair route. Preserve frozen-line, generator persistent Session, and reviewer cold-Session assertions.

- [ ] **Step 4: Update the prompt expectation**

    self.assertIn("## 可用 Skill", generator_call["system_prompt"])
    self.assertIn("可通过受限 read 工具按需加载完整正文", generator_call["system_prompt"])
    self.assertNotIn("当前 Case 实际加载并冻结的 Skill 完整内容", generator_call["system_prompt"])

- [ ] **Step 5: Verify**

    .venv/bin/python -m unittest tests.test_orchestrator tests.test_template_case_runtime -v
    .venv/bin/python -m unittest discover -s tests -q
    node --test tests/*.cjs

Expected: zero Python failures/errors and zero Node failures. If behavior exposes a new defect, diagnose it rather than weaken assertions.

- [ ] **Step 6: Commit**

    git add tests/test_orchestrator.py tests/test_template_case_runtime.py
    git commit -m "test: align regression suite with supervisor-gated routing"

### Task 2: Add the Portable OpenCode Model Override

**Files:**
- Create: app/portable_config.py
- Create: tests/test_portable_config.py
- Modify: app/config.py
- Modify: app/orchestrator.py
- Modify: app/server.py
- Modify: tests/test_core.py
- Modify: tests/test_server.py

**Interfaces:**
- Produces: PortableModelOverride.from_environ(environ) -> PortableModelOverride | None.
- Produces: model_id, selection(base_roles), and public() methods.
- Produces: /api/models fields selection_locked and portable_config.

- [ ] **Step 1: Write failing tests**

    override = PortableModelOverride.from_environ({
        "PI_PORTABLE_MODE": "1",
        "PI_PROVIDER": "opencode",
        "PI_MODEL": "deepseek-v4-flash",
        "OPENCODE_API_KEY": "secret-for-test",
    })
    selected = override.selection(PROFILE.roles)
    self.assertEqual(
        selected["supervisor"],
        {"model": "opencode/deepseek-v4-flash", "thinking": "medium"},
    )
    self.assertEqual(selected["generator"]["thinking"], "high")
    self.assertNotIn("secret-for-test", json.dumps(override.public()))

Also cover absent config, partial config, wrong provider, model containing slash/control characters, and missing Key.

Run:

    .venv/bin/python -m unittest tests.test_portable_config -v

Expected: import failure.

- [ ] **Step 2: Implement the immutable override**

    @dataclass(frozen=True, slots=True)
    class PortableModelOverride:
        provider: str
        model: str
        key_configured: bool

        @property
        def model_id(self) -> str:
            return f"{self.provider}/{self.model}"

        @classmethod
        def from_environ(cls, environ):
            portable = str(environ.get("PI_PORTABLE_MODE", "")).strip()
            provider = str(environ.get("PI_PROVIDER", "")).strip()
            model = str(environ.get("PI_MODEL", "")).strip()
            key = str(environ.get("OPENCODE_API_KEY", "")).strip()
            if not portable and not provider and not model and not key:
                return None
            if portable != "1":
                raise RuntimeError("便携模式标识无效")
            if provider != "opencode":
                raise RuntimeError("便携包只允许 OpenCode 供应商")
            if not model or "/" in model or any(ord(ch) < 32 for ch in model):
                raise RuntimeError("便携包模型配置无效")
            if not key:
                raise RuntimeError("便携包 API Key 未配置")
            return cls(provider=provider, model=model, key_configured=True)

        def selection(self, base_roles):
            return {
                role: {
                    "model": self.model_id,
                    "thinking": base_roles[role].thinking,
                }
                for role in ROLES
            }

        def public(self):
            return {
                "enabled": True,
                "provider": self.provider,
                "model": self.model,
                "model_id": self.model_id,
                "key_configured": self.key_configured,
            }

Portable mode accepts only opencode and requires non-empty OPENCODE_API_KEY. Errors must not include values.

- [ ] **Step 3: Inject it into CaseManager**

Add model_override to CaseManager.__init__. When payload agent_config is absent, use override.selection for legacy and template Case creation. Reject explicit user model selection while portable mode is active. Persist agent_config_source as portable_environment.

- [ ] **Step 4: Filter /api/models**

When portable mode is active, return only the matching configured model:

    {
        "models": [matching_model],
        "configured_providers": ["opencode"],
        "thinking_levels": catalog["thinking_levels"],
        "defaults": effective_three_role_defaults,
        "selection_locked": True,
        "portable_config": override.public(),
    }

Return 503 if the exact model is absent, unconfigured, or lacks thinking support.

- [ ] **Step 5: Verify and commit**

    .venv/bin/python -m unittest tests.test_portable_config tests.test_core tests.test_server tests.test_template_case_runtime -v
    git add app/portable_config.py app/config.py app/orchestrator.py app/server.py tests/test_portable_config.py tests/test_core.py tests/test_server.py
    git commit -m "feat: add portable OpenCode model override"

### Task 3: Lock the Creation UI to the Effective Model

**Files:**
- Modify: static/app.js
- Modify: static/model-config.js
- Modify: static/index.html
- Modify: tests/test_model_config.cjs
- Modify: tests/test_creation_wizard.cjs

**Interfaces:**
- Consumes: selection_locked, portable_config, and defaults from Task 2.
- Produces: read-only provider/model/thinking display while submitting exact effective config.

- [ ] **Step 1: Add a failing locked-catalog test**

Use a catalog containing only opencode/deepseek-v4-flash, locked true, defaults medium/high/high, and key_configured true. Assert all model controls are disabled, summary says “便携包统一配置”, and no Key value appears in DOM.

    node --test tests/test_model_config.cjs tests/test_creation_wizard.cjs

Expected: failure because locking is ignored.

- [ ] **Step 2: Implement locked rendering**

    const locked = state.modelCatalog?.selection_locked === true;
    const effectiveDefaults = locked ? state.modelCatalog.defaults : defaults;

Populate values first, then disable provider/model/thinking controls. Render only:

    便携包统一配置：OpenCode / deepseek-v4-flash · API 已配置

Do not render environment variable names or Key fragments.

- [ ] **Step 3: Verify and commit**

    node --test tests/*.cjs
    git add static/app.js static/model-config.js static/index.html tests/test_model_config.cjs tests/test_creation_wizard.cjs
    git commit -m "feat: lock portable package model controls"

### Task 4: Support Portable Data Paths and Manifest Provenance

**Files:**
- Modify: app/provenance.py
- Modify: app/server.py
- Create: tests/test_portable_runtime.py
- Modify: tests/test_core.py

**Interfaces:**
- Produces: load_release_identity(path) for release_version, git_commit, manifest_sha256.
- Produces: health fields app_id, portable, release_version, git_commit, instance_id.
- Consumes later: Windows launcher health verification.

- [ ] **Step 1: Write failing tests**

    identity = load_release_identity(manifest_path)
    self.assertEqual(identity["git_commit"], "1b55774-test")

Cover malformed manifest, portable startup without .git, POSIX 0700 preservation, Windows write-probe behavior, and secret-free health JSON.

- [ ] **Step 2: Implement release identity**

Portable mode prefers PI_RELEASE_MANIFEST shaped as:

    {
      "schema_version": "pi-song-portable-release-v1",
      "release_version": "0.1.0-internal",
      "git_commit": "full-40-character-commit",
      "files": [{"path": "app/server.py", "sha256": "64-lowercase-hex"}]
    }

Outside portable mode preserve Git provenance. Never ship .git.

- [ ] **Step 3: Make runtime privacy checks OS-aware**

Keep exact POSIX 0700 enforcement. On Windows require an absolute LOCALAPPDATA descendant plus successful read/write/delete probe; do not compare POSIX mode bits.

- [ ] **Step 4: Extend health**

Return app_id pi-song-swimlane-lite, Pi version, commit, portable boolean, release version, and PI_INSTANCE_ID. Never return a Key.

- [ ] **Step 5: Verify and commit**

    .venv/bin/python -m unittest tests.test_portable_runtime tests.test_core tests.test_server -v
    git add app/provenance.py app/server.py tests/test_portable_runtime.py tests/test_core.py
    git commit -m "feat: support portable runtime identity and data paths"

### Task 5: Implement Strict Config, One-Click Lifecycle, and Safe Drain

**Files:**
- Create: launcher/__init__.py
- Create: launcher/runtime_env.py
- Create: launcher/process_control.py
- Create: launcher/windows_launcher.py
- Create: tests/test_windows_launcher.py
- Modify: app/orchestrator.py
- Modify: app/server.py
- Modify: tests/test_server.py
- Create: packaging/windows/requirements-launcher.lock.txt
- Create: 启动生产台.cmd
- Create: 停止生产台.cmd
- Create: 修改模型配置.cmd

**Interfaces:**
- Produces: RuntimeEnv.load(path) and child_environment(base).
- Produces: PortableController.start(), stop(), configure().
- Produces: token-protected POST /api/runtime/drain and /api/runtime/cancel-drain.

- [ ] **Step 1: Write failing dotenv tests**

    config = RuntimeEnv("opencode", "deepseek-v4-flash", "secret-for-test")
    child = config.child_environment({"PATH": "base"})
    self.assertEqual(child["OPENCODE_API_KEY"], "secret-for-test")
    self.assertNotIn("PI_API_KEY", child)
    self.assertEqual(child["PI_PROVIDER"], "opencode")

Cover UTF-8 BOM, comments, duplicates, unknown keys, control characters, command-looking values, and missing Key.

- [ ] **Step 2: Implement strict parsing/configure**

Allow exactly PI_PROVIDER, PI_MODEL, PI_API_KEY. Parse as data without CMD/PowerShell evaluation. Configure uses getpass, blank means preserve old Key, writes a non-logged backup under LOCALAPPDATA config-backup, then uses a flushed temporary file plus atomic replace. Changes take effect only after restart. Never print the Key.

- [ ] **Step 3: Add failing drain tests**

No/mismatched X-Pi-Instance-Token returns 404. Correct token atomically blocks new Case creation and returns running Case IDs. cancel-drain reopens creation if shutdown did not proceed.

- [ ] **Step 4: Implement drain under CaseManager lock**

    async def begin_drain(self):
        async with self._manager_lock:
            self.accepting_cases = False
            return [
                c.case_id for c in self.cases.values()
                if c.status == CaseStatus.RUNNING
            ]

    async def cancel_drain(self):
        async with self._manager_lock:
            self.accepting_cases = True

Both creation methods reject while draining. Compare tokens with secrets.compare_digest and never return token content.

- [ ] **Step 5: Write process-control tests**

Prove: existing valid instance opens without spawn; foreign port is not killed; manifest mismatch blocks; PID create-time/executable/commit mismatch blocks stop; running Case cancels drain without kill; Key never occurs in args, PID record, health request, or log.

- [ ] **Step 6: Implement PortableController**

Child PATH order:

    runtime\python
    runtime\node
    runtime\pi\node_modules\.bin
    runtime\git\bin
    runtime\git\cmd

Set PI_CODING_AGENT_DIR, PI_SWIMLANE_DATA_DIR, PI_RELEASE_MANIFEST, PI_INSTANCE_ID, PI_INSTANCE_TOKEN. Put Key only in env. Store PID, create time, executable, commit, instance ID, and health URL in LOCALAPPDATA run/instance.json. Use bundled psutil to verify before terminate. Stop sequence: drain; if running IDs, cancel and report; otherwise revalidate, terminate, wait, remove record.

- [ ] **Step 7: Add CMD wrappers**

Each wrapper only locates itself and calls bundled Python:

    @echo off
    setlocal
    cd /d "%~dp0"
    "%~dp0runtime\python\python.exe" "%~dp0launcher\windows_launcher.py" start
    if errorlevel 1 pause

Use stop/configure for the other wrappers. No Key parsing in CMD.

- [ ] **Step 8: Verify and commit**

    .venv/bin/python -m unittest tests.test_windows_launcher tests.test_server -v
    .venv/bin/python -m unittest discover -s tests -q
    git add launcher app/orchestrator.py app/server.py tests/test_windows_launcher.py tests/test_server.py packaging/windows/requirements-launcher.lock.txt "启动生产台.cmd" "停止生产台.cmd" "修改模型配置.cmd"
    git commit -m "feat: add one-click Windows portable lifecycle"

### Task 6: Build a Locked No-Key Windows Runtime Archive

**Files:**
- Create: packaging/windows/versions.lock.json
- Create: packaging/windows/python-requirements.lock.txt
- Create: packaging/windows/update-runtime-lock.ps1
- Create: packaging/windows/build-portable.ps1
- Create: config/runtime.env.example
- Modify: .gitignore
- Modify: requirements.txt

**Interfaces:**
- Produces: dist/Pi歌词生产台-Windows-x64-内部试用版-version-commit-base.zip.
- Produces: RELEASE-MANIFEST.json with SHA-256 for every shipped file except itself.

- [ ] **Step 1: Pin Python packages**

Start from:

    fastapi==0.139.2
    uvicorn==0.51.0
    httpx==0.28.1
    pydantic==2.13.4
    starlette==1.3.1
    anyio==4.14.2
    httptools==0.8.0
    websockets==16.1.1
    watchfiles==1.2.0
    PyYAML==6.0.3
    psutil==7.0.0

Add psutil>=7,<8 to requirements.txt for launcher development. Resolve Windows transitive wheels to exact versions/hashes and install with require-hashes and only-binary. Exclude uvloop.

- [ ] **Step 2: Implement the runtime lock updater**

Lock Python 3.12.10 embeddable x64, Node 22.19.0 win-x64, pi-coding-agent 0.81.1 with npm integrity sha512-r6ovAsZOgAqbC/aU6s+/dPnv/sGZBuWyZNvi3pXjpbuX5wvp3XvGkQI7/VLvX2o9XpmpFaPUxKNym1WfkN/P8A==, and an explicitly resolved PortableGit x64 release. The updater writes concrete SHA-256. Normal build rejects missing hashes/marker values and never mutates the lock.

- [ ] **Step 3: Implement build-portable.ps1**

Require Windows x64 and a clean tracked commit. Verify downloads before extraction. Enable import site and private site-packages in embedded Python. Install locked wheels. Expand Node/PortableGit. Install Pi with scripts disabled. Export tracked app files without .git/runtime/.venv/private reports/screenshots. Add an empty runtime.env with provider/model and blank Key. Generate manifest and ZIP. Print only path, size, commit, SHA-256.

- [ ] **Step 4: Add ignore rules**

    dist/
    config/runtime.env
    *-configured.zip
    packaging/windows/.cache/

- [ ] **Step 5: Verify on Windows and commit**

    ./packaging/windows/update-runtime-lock.ps1
    ./packaging/windows/build-portable.ps1 -ReleaseVersion 0.1.0-internal

Verify bundled Python, Node, Pi, and bash version commands. Commit scripts/locks only:

    git add packaging/windows config/runtime.env.example .gitignore requirements.txt
    git commit -m "build: assemble locked Windows portable runtime"

### Task 7: Add Controlled Key Injection and Archive Audit

**Files:**
- Create: packaging/windows/inject_trial_config.py
- Create: packaging/windows/archive_audit.py
- Create: tests/test_archive_audit.py
- Create: packaging/windows/README.md

**Interfaces:**
- Produces: audit_archive(path, configured) -> AuditReport.
- Produces: configured archive from base archive plus a secret file outside Git.

- [ ] **Step 1: Write failing archive tests**

Reject .git, .venv, pi_sessions, events.jsonl, auth.json, api-key, .DS_Store, pycache, absolute/traversal paths, unsafe symlinks, duplicates, manifest mismatch, a Key in base, or a configured Key outside config/runtime.env.

- [ ] **Step 2: Implement the auditor**

    @dataclass(frozen=True, slots=True)
    class AuditReport:
        file_count: int
        total_bytes: int
        archive_sha256: str
        configured: bool

Return counts/digests only. For configured archives, strict-parse runtime.env and report Key presence only through success status.

- [ ] **Step 3: Implement injection**

Accept base/output/secret-file paths; never accept an API Key CLI argument. Flow:

    audit base
    extract to an exact temporary directory
    strict-parse external secret file
    atomically replace config/runtime.env
    regenerate manifest
    zip
    audit configured
    delete exact temporary directory

- [ ] **Step 4: Verify and commit**

    .venv/bin/python -m unittest tests.test_archive_audit -v
    .venv/bin/python packaging/windows/archive_audit.py dist/base.zip --base
    git add packaging/windows/inject_trial_config.py packaging/windows/archive_audit.py packaging/windows/README.md tests/test_archive_audit.py
    git commit -m "build: add safe trial config injection and archive audit"

### Task 8: Add Windows CI, Real OpenCode Smoke, Guide, and Evidence

**Files:**
- Create: .github/workflows/windows-portable.yml
- Create: packaging/windows/smoke-portable.ps1
- Create: 使用说明-Windows.md
- Create: reports/windows-portable-trial-acceptance.md
- Modify: README.md

**Interfaces:**
- Consumes: base archive, injection, and audit.
- Produces: sanitized build artifact and acceptance evidence; never uploads configured ZIP.

- [ ] **Step 1: Add automatic no-Key Windows build**

Use windows-2022 to run full Python/Node tests, build base ZIP, run no-provider smoke, and upload only audited no-Key ZIP/checksum/report.

- [ ] **Step 2: Add protected manual real-provider smoke**

workflow_dispatch uses a protected environment secret OPENCODE_TRIAL_API_KEY. Write it only to a temporary secret file, inject locally, run smoke from a Chinese/space path, and delete configured ZIP/temp/config in an always cleanup. Never upload runtime.env, Case data, sessions, thinking, or configured ZIP.

- [ ] **Step 3: Implement smoke assertions**

Remove system Python/Node/Git/Pi from PATH. Assert health app ID/portable/commit, locked model opencode/deepseek-v4-flash, active mountain-song/v1, singleton PID, safe stop, restart, and preserved Case index.

With provider smoke, create up to three fresh public-fixture Cases until one delivers. Preserve sanitized status/turn/session/gate evidence for every attempt. Fail if none delivers; never edit Case state.

- [ ] **Step 4: Write the production guide**

Primary flow:

    1. 完整解压压缩包
    2. 双击“启动生产台.cmd”
    3. 浏览器打开后新建山歌生产任务

Document waiting-human, API/额度 failures, stop/restart, data location, feedback fields, “仅删除程序” versus double-confirmed “同时删除本机生产数据”, and the “do not forward the package” warning. Never advise disabling antivirus.

- [ ] **Step 5: Run all local gates**

    .venv/bin/python -m py_compile app/*.py launcher/*.py packaging/windows/*.py
    .venv/bin/python -m unittest discover -s tests -q
    node --test tests/*.cjs
    .venv/bin/python scripts/template_cli.py scan
    git diff --check

Expected: all exit 0.

- [ ] **Step 6: Run real Windows x64 acceptance**

On a clean Windows x64 machine with no installed dependencies, run configured smoke with RealProvider. Require one delivered Case, no Key in scanned evidence, correct package SHA-256/commit/Windows/Pi/model/Case/Session evidence, and explicit unresolved Agent Loop v2 limitations.

- [ ] **Step 7: Commit sanitized evidence**

    git add .github/workflows/windows-portable.yml packaging/windows/smoke-portable.ps1 "使用说明-Windows.md" reports/windows-portable-trial-acceptance.md README.md
    git commit -m "docs: verify Windows portable internal trial release"

Never commit configured ZIP, Key, runtime directory, Case journal, sessions, or thinking.

## Final Release Checklist

- [ ] Git status is clean.
- [ ] Full Python and Node suites are green on the release commit.
- [ ] Base/configured archives pass audit in their modes.
- [ ] Configured archive checksum is sent separately.
- [ ] Real Windows x64 acceptance has one delivered Case and preserves failed attempts.
- [ ] Shared Key has an owner, quota/expiry, and revocation procedure.
- [ ] Users receive configured ZIP, checksum, and guide only.
- [ ] Release message says “内部受控试用版” and lists waiting-human/Agent Loop v2 limitations.
