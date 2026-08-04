const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");
const Composer = require("../static/template-composer.js");
const ModelConfig = require("../static/model-config.js");
const Navigation = require("../static/navigation.js");

const root = path.resolve(__dirname, "..");
const appSource = fs.readFileSync(path.join(root, "static/app.js"), "utf8");
const schema = {
  required: ["reference_lyrics"],
  properties: {
    reference_lyrics: { type: "string", title: "对标歌词", maxLength: 1000 },
    golden_line: { type: "string", title: "金句", maxLength: 200 },
  },
};
const catalog = {
  configured_providers: ["deepseek", "opencode"],
  models: [
    { provider: "deepseek", model: "a", model_id: "deepseek/a", configured: true, thinking: true },
    { provider: "opencode", model: "b", model_id: "opencode/b", configured: true, thinking: true },
  ],
  thinking_levels: ["off", "medium", "high"],
  defaults: {
    supervisor: { model: "deepseek/a", thinking: "medium" },
    generator: { model: "opencode/b", thinking: "high" },
    reviewer: { model: "opencode/b", thinking: "high" },
  },
};

class FakeElement {
  constructor(document, id = "") {
    this.document = document;
    this.id = id;
    this.hidden = false;
    this.disabled = false;
    this.value = "";
    this.textContent = "";
    this.dataset = {};
    this.children = [];
    this.classList = {
      values: new Set(),
      toggle: (name, enabled) => enabled ? this.classList.values.add(name) : this.classList.values.delete(name),
    };
  }

  append(...children) { this.children.push(...children); }
  replaceChildren(...children) { this.children = children; }
  setAttribute(name, value) { this[name] = value; }
  focus() { this.document.activeElement = this; }
  querySelector() { return null; }
  querySelectorAll() { return []; }
  set innerHTML(value) { this._innerHTML = value; this.children = []; }
  get innerHTML() { return this._innerHTML || ""; }
}

function makeDocument() {
  const byId = new Map();
  const byName = new Map();
  const document = {
    activeElement: null,
    createElement: () => new FakeElement(document),
    querySelector(selector) {
      if (selector.startsWith("#")) return byId.get(selector.slice(1));
      const match = selector.match(/^\[name="(.+)"\]$/);
      return match ? byName.get(match[1]) : null;
    },
    querySelectorAll(selector) {
      if (selector === "[data-create-step]") return document.steps;
      if (selector === ".create-steps [data-step]") return document.stepButtons;
      return [];
    },
    getElementById(id) { return byId.get(id) || null; },
    steps: [],
    stepButtons: [],
    add(id) {
      const element = new FakeElement(document, id);
      byId.set(id, element);
      return element;
    },
    addNamed(name, value = "") {
      const element = new FakeElement(document);
      element.value = value;
      byName.set(name, element);
      return element;
    },
  };
  for (const id of [
    "createBackBtn", "createNextBtn", "createSubmitBtn", "templateFormError",
    "modelCatalogError", "modelCatalogErrorText", "createSubmitError", "templateFields",
    "templateCatalog", "templateCatalogError", "templateCatalogErrorText", "templateVersion",
    "templateVersionWrap", "maxRepairs", "createConfirmation", "portableModelConfigSummary",
  ]) document.add(id);
  document.querySelector("#maxRepairs").value = "3";
  for (const step of [1, 2, 3, 4]) {
    const section = new FakeElement(document);
    section.dataset.createStep = String(step);
    document.steps.push(section);
    const button = new FakeElement(document);
    button.dataset.step = String(step);
    document.stepButtons.push(button);
  }
  for (const role of ModelConfig.roles) {
    document.add(`${role}Provider`).value = role === "supervisor" ? "deepseek" : "opencode";
    document.add(`${role}Model`).value = role === "supervisor" ? "deepseek/a" : "opencode/b";
    document.add(`${role}Thinking`).value = role === "supervisor" ? "medium" : "high";
  }
  document.addNamed("reference_lyrics");
  document.addNamed("golden_line");
  return document;
}

function loadWizard({ fetchImpl, confirm = () => true } = {}) {
  const document = makeDocument();
  const history = { href: "", pushState(_state, _title, href) { this.href = href; } };
  const source = appSource
    .replace(
      /function navigate\(href, \{ replace = false \} = \{\}\) \{[\s\S]*?\n\}/,
      "function navigate(href) { history.pushState({}, '', href); return Promise.resolve();\n}",
    )
    .replace(
      /boot\(\)\.catch\(error => \{[\s\S]*?\n\}\);\s*$/,
      "globalThis.__wizard = { state, showCreateStep, advanceCreateStep, createTemplateCase, selectTemplate, loadTemplateCatalog, renderNewTaskPage, initModelControls, selectedAgentConfig };",
    );
  const sandbox = {
    ModelConfig,
    TemplateComposer: Composer,
    Navigation,
    document,
    history,
    location: { pathname: "/tasks/new", search: "" },
    window: { confirm },
    fetch: fetchImpl || (async () => ({ ok: true, json: async () => ({}) })),
    setTimeout,
    clearTimeout,
    URL,
    console,
  };
  sandbox.globalThis = sandbox;
  vm.runInNewContext(source, sandbox, { filename: "static/app.js" });
  const wizard = sandbox.__wizard;
  wizard.state.modelCatalog = catalog;
  wizard.state.templateCatalog = [
    { template_id: "mountain-song", status: "active", display_name: "山歌", default_version: "v1", versions: [{ version: "v1", status: "active" }] },
    { template_id: "other", status: "active", display_name: "其他", default_version: "v1", versions: [{ version: "v1", status: "active" }] },
  ];
  wizard.state.selectedTemplate = wizard.state.templateCatalog[0];
  wizard.state.selectedTemplateVersion = { template_version: "v1", recommended_models: catalog.defaults };
  wizard.state.selectedTemplateSchema = schema;
  wizard.state.templateFieldDescriptors = Composer.fieldDescriptors(schema);
  return { wizard, document, history };
}

function response(body) {
  return { ok: true, json: async () => body };
}

test("wizard gates required schema input without posting before the final step", () => {
  const requests = [];
  const { wizard, document } = loadWizard({ fetchImpl: async (url, options = {}) => {
    requests.push([url, options.method || "GET"]);
    return response({});
  } });
  wizard.state.createStep = 2;
  wizard.advanceCreateStep();
  assert.equal(wizard.state.createStep, 2);
  assert.equal(document.querySelector("#templateFormError").hidden, false);
  document.querySelector('[name="reference_lyrics"]').value = "河边洗衣隔岸对歌";
  wizard.advanceCreateStep();
  assert.equal(wizard.state.createStep, 3);
  wizard.advanceCreateStep();
  assert.equal(wizard.state.createStep, 4);
  assert.deepEqual(requests.filter(([url]) => url === "/api/template-cases"), []);
});

test("wizard keeps an Agent validation error visible in the model step", () => {
  const { wizard, document } = loadWizard();
  wizard.state.createStep = 3;
  document.querySelector("#supervisorModel").value = "missing/model";
  wizard.advanceCreateStep();
  assert.equal(wizard.state.createStep, 3);
  assert.equal(document.querySelector("#modelCatalogError").hidden, false);
  assert.equal(document.activeElement, document.querySelector("#modelCatalogError"));
});

test("wizard provider change rebuilds that role model and thinking controls", () => {
  const { wizard, document } = loadWizard();
  wizard.initModelControls(catalog.defaults);
  const provider = document.querySelector("#supervisorProvider");
  provider.value = "opencode";
  provider.onchange();
  assert.equal(document.querySelector("#supervisorModel").value, "opencode/b");
  assert.equal(document.querySelector("#supervisorThinking").value, "off");
});

test("wizard locks portable-package model controls to its effective defaults", () => {
  const { wizard, document } = loadWizard();
  const lockedCatalog = {
    configured_providers: ["opencode"],
    models: [{
      provider: "opencode", model: "deepseek-v4-flash", model_id: "opencode/deepseek-v4-flash",
      configured: true, thinking: true,
    }],
    thinking_levels: ["off", "medium", "high"],
    defaults: Object.fromEntries(ModelConfig.roles.map(role => [
      role, { model: "opencode/deepseek-v4-flash", thinking: "high" },
    ])),
    selection_locked: true,
    portable_config: { key_configured: true, api_key: "must-not-render" },
  };
  wizard.state.modelCatalog = lockedCatalog;

  wizard.initModelControls({
    supervisor: { model: "other/model", thinking: "medium" },
    generator: { model: "other/model", thinking: "medium" },
    reviewer: { model: "other/model", thinking: "medium" },
  });

  for (const role of ModelConfig.roles) {
    assert.equal(document.querySelector(`#${role}Provider`).value, "opencode");
    assert.equal(document.querySelector(`#${role}Model`).value, "opencode/deepseek-v4-flash");
    assert.equal(document.querySelector(`#${role}Thinking`).value, "high");
    assert.equal(document.querySelector(`#${role}Provider`).disabled, true);
    assert.equal(document.querySelector(`#${role}Model`).disabled, true);
    assert.equal(document.querySelector(`#${role}Thinking`).disabled, true);
  }
  assert.equal(
    document.querySelector("#portableModelConfigSummary").textContent,
    "便携包统一配置：OpenCode / deepseek-v4-flash · API 已配置",
  );
  assert.doesNotMatch(document.querySelector("#portableModelConfigSummary").textContent, /Key|must-not-render/);
  assert.deepEqual(wizard.selectedAgentConfig(), lockedCatalog.defaults);
});

test("portable-package summary follows a non-deepseek effective model and payload", () => {
  const { wizard, document } = loadWizard();
  const lockedCatalog = {
    configured_providers: ["opencode"],
    models: [{
      provider: "opencode", model: "qwen3-coder", model_id: "opencode/qwen3-coder",
      configured: true, thinking: true,
    }],
    thinking_levels: ["off", "medium", "high"],
    defaults: Object.fromEntries(ModelConfig.roles.map(role => [
      role, { model: "opencode/qwen3-coder", thinking: "high" },
    ])),
    selection_locked: true,
    portable_config: { provider: "opencode", model: "qwen3-coder", model_id: "opencode/qwen3-coder", key_configured: true },
  };
  wizard.state.modelCatalog = lockedCatalog;

  wizard.initModelControls(catalog.defaults);

  assert.equal(
    document.querySelector("#portableModelConfigSummary").textContent,
    "便携包统一配置：OpenCode / qwen3-coder · API 已配置",
  );
  assert.deepEqual(wizard.selectedAgentConfig(), lockedCatalog.defaults);
});

test("template-case submit omits locked agent config but preserves it for normal mode", async () => {
  const lockedBodies = [];
  const locked = loadWizard({
    fetchImpl: async (_url, options = {}) => {
      if (options.body) lockedBodies.push(JSON.parse(options.body));
      return response({ case_id: "locked-case" });
    },
  });
  locked.wizard.state.modelCatalog = {
    ...catalog,
    selection_locked: true,
    portable_config: { provider: "opencode", model: "b", model_id: "opencode/b", key_configured: true },
  };
  locked.wizard.initModelControls(catalog.defaults);
  locked.wizard.state.createStep = 4;
  locked.wizard.state.createDraft = { rawValues: { reference_lyrics: "便携物料" }, maxRepairs: 3 };
  await locked.wizard.createTemplateCase({ preventDefault() {} });
  assert.equal(lockedBodies.length, 1);
  assert.equal("agent_config" in lockedBodies[0], false);

  const normalBodies = [];
  const normal = loadWizard({
    fetchImpl: async (_url, options = {}) => {
      if (options.body) normalBodies.push(JSON.parse(options.body));
      return response({ case_id: "normal-case" });
    },
  });
  normal.wizard.initModelControls(catalog.defaults);
  normal.wizard.state.createStep = 4;
  normal.wizard.state.createDraft = { rawValues: { reference_lyrics: "普通物料" }, maxRepairs: 3 };
  await normal.wizard.createTemplateCase({ preventDefault() {} });
  assert.deepEqual(Object.keys(normalBodies[0].agent_config), ["supervisor", "generator", "reviewer"]);
});

test("wizard only submits once at step four and keeps the final draft after failure", async () => {
  const requests = [];
  let rejectPost;
  const { wizard, document } = loadWizard({ fetchImpl: (url, options = {}) => {
    requests.push([url, options.method || "GET"]);
    if (url === "/api/template-cases") return new Promise((_resolve, reject) => { rejectPost = reject; });
    return Promise.resolve(response({}));
  } });
  wizard.state.createStep = 4;
  wizard.state.createDraft = { rawValues: { reference_lyrics: "保留的物料" }, maxRepairs: 2 };
  const first = wizard.createTemplateCase({ preventDefault() {} });
  const second = wizard.createTemplateCase({ preventDefault() {} });
  assert.equal(requests.filter(([url]) => url === "/api/template-cases").length, 1);
  await second;
  rejectPost(new Error("network down"));
  await first;
  assert.equal(wizard.state.createStep, 4);
  assert.deepEqual(wizard.state.createDraft.rawValues, { reference_lyrics: "保留的物料" });
  assert.equal(wizard.state.createDraft.maxRepairs, 2);
  assert.equal(document.querySelector("#createSubmitError").hidden, false);
});

test("wizard successful step-four submit navigates to the returned Case process", async () => {
  const { wizard, history } = loadWizard({ fetchImpl: async (url) => {
    assert.equal(url, "/api/template-cases");
    return response({ case_id: "case-created" });
  } });
  wizard.state.createStep = 4;
  wizard.state.createDraft = { rawValues: { reference_lyrics: "提交物料" }, maxRepairs: 3 };
  await wizard.createTemplateCase({ preventDefault() {} });
  assert.equal(history.href, "/cases/case-created?tab=process");
});

test("template switch clears only template input and reselecting it is a no-op", async () => {
  let confirmationCount = 0;
  const { wizard, document } = loadWizard({
    confirm: () => { confirmationCount += 1; return true; },
    fetchImpl: async () => response({
      template_version: "v1", input_schema: schema, recommended_models: catalog.defaults,
    }),
  });
  wizard.state.createDraft = { rawValues: { reference_lyrics: "已有物料" }, maxRepairs: 2 };
  await wizard.selectTemplate("mountain-song");
  assert.deepEqual(wizard.state.createDraft, { rawValues: { reference_lyrics: "已有物料" }, maxRepairs: 2 });
  assert.equal(confirmationCount, 0);
  document.querySelector('[name="reference_lyrics"]').value = "已有物料";
  await wizard.selectTemplate("other");
  assert.equal(Object.keys(wizard.state.createDraft.rawValues).length, 0);
  assert.equal(wizard.state.createDraft.maxRepairs, 2);
  assert.equal(confirmationCount, 1);
});

test("last template choice wins when version requests resolve in reverse order", async () => {
  const deferred = new Map();
  const { wizard, document } = loadWizard({
    fetchImpl: url => new Promise(resolve => deferred.set(url, resolve)),
  });
  wizard.state.selectedTemplate = null;
  wizard.state.selectedTemplateVersion = null;
  wizard.state.selectedTemplateSchema = null;

  const first = wizard.selectTemplate("other");
  const second = wizard.selectTemplate("mountain-song");
  assert.equal(document.querySelector("#createNextBtn").disabled, true);
  assert.equal(document.querySelector("#createSubmitBtn").disabled, true);

  deferred.get("/api/templates/mountain-song/versions/v1")(response({
    template_id: "mountain-song",
    template_version: "v1",
    input_schema: schema,
    recommended_models: catalog.defaults,
  }));
  await second;
  deferred.get("/api/templates/other/versions/v1")(response({
    template_id: "other",
    template_version: "v1",
    input_schema: {
      required: ["other_material"],
      properties: { other_material: { type: "string", title: "其他素材" } },
    },
    recommended_models: catalog.defaults,
  }));
  await first;

  assert.equal(wizard.state.selectedTemplate.template_id, "mountain-song");
  assert.equal(wizard.state.selectedTemplateVersion.template_id, "mountain-song");
  assert.equal(wizard.state.selectedTemplateVersion.template_version, "v1");
  assert.deepEqual(
    Array.from(wizard.state.templateFieldDescriptors, item => item.name),
    ["reference_lyrics", "golden_line"],
  );
});

test("new-task deep link honors an active template and version after catalog load", async () => {
  const requests = [];
  const { wizard } = loadWizard({
    fetchImpl: async url => {
      requests.push(url);
      if (url === "/api/templates?include_development=true") return response([
        {
          template_id: "mountain-song", status: "active", display_name: "山歌",
          default_version: "v1", versions: [{ version: "v1", status: "active" }],
        },
        {
          template_id: "other", status: "active", display_name: "其他",
          default_version: "v1", versions: [{ version: "v1", status: "active" }],
        },
        {
          template_id: "draft-one", status: "draft", display_name: "草稿",
          default_version: "v1", versions: [{ version: "v1", status: "draft" }],
        },
      ]);
      return response({
        template_id: "other",
        template_version: "v1",
        input_schema: schema,
        recommended_models: catalog.defaults,
      });
    },
  });
  wizard.state.templateCatalog = [];
  wizard.state.selectedTemplate = null;
  wizard.state.selectedTemplateVersion = null;
  const route = {
    name: "task-new",
    query: { template: "other", version: "v1" },
  };
  wizard.state.routeLoadToken = 7;
  wizard.state.route = route;

  await wizard.renderNewTaskPage(route, 7);

  assert.equal(wizard.state.selectedTemplate.template_id, "other");
  assert.equal(wizard.state.selectedTemplateVersion.template_version, "v1");
  assert.deepEqual(requests, [
    "/api/templates?include_development=true",
    "/api/templates/other/versions/v1",
  ]);
});

test("new-task deep link safely falls back when template or version is not active", async () => {
  const { wizard } = loadWizard({
    fetchImpl: async url => {
      if (url === "/api/templates?include_development=true") return response([
        {
          template_id: "mountain-song", status: "active", display_name: "山歌",
          default_version: "v1", versions: [{ version: "v1", status: "active" }],
        },
        {
          template_id: "draft-one", status: "draft", display_name: "草稿",
          default_version: "v1", versions: [{ version: "v1", status: "draft" }],
        },
      ]);
      return response({
        template_id: "mountain-song",
        template_version: "v1",
        input_schema: schema,
        recommended_models: catalog.defaults,
      });
    },
  });
  wizard.state.templateCatalog = [];
  wizard.state.selectedTemplate = null;
  wizard.state.selectedTemplateVersion = null;
  const route = {
    name: "task-new",
    query: { template: "draft-one", version: "v9" },
  };
  wizard.state.routeLoadToken = 9;
  wizard.state.route = route;

  await wizard.renderNewTaskPage(route, 9);

  assert.equal(wizard.state.selectedTemplate.template_id, "mountain-song");
  assert.equal(wizard.state.selectedTemplateVersion.template_version, "v1");
});
