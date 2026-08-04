const state = {
  caseId: null,
  caseInfo: null,
  events: [],
  turns: [],
  lyrics: {},
  artifactVersion: null,
  eventSource: null,
  modelCatalog: null,
  templateCatalog: [],
  selectedTemplate: null,
  selectedTemplateVersion: null,
  selectedTemplateSchema: null,
  templateFieldDescriptors: [],
  templateLoadToken: 0,
  templateLoading: false,
  requestedTemplateId: null,
  requestedTemplateVersion: null,
  taskCases: [],
  renderQueued: false,
  route: null,
  drawerTriggerTurnId: null,
  routeLoadToken: 0,
  serviceHealthy: null,
  createStep: 1,
  createDraft: { rawValues: {}, maxRepairs: 3 },
  createSubmitting: false,
};

const roles = ModelConfig.roles;
const roleNames = {
  supervisor: "总控",
  generator: "生成",
  reviewer: "审核",
  hard_gate: "代码硬门",
  delivery: "交付",
};
const $ = selector => document.querySelector(selector);
const esc = value => String(value ?? "").replace(
  /[&<>"]/g,
  char => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" })[char],
);

function statusPresentation(status) {
  return {
    created: { tone: "pending", label: "已创建" },
    delivered: { tone: "success", label: "已交付" },
    completed: { tone: "success", label: "已完成" },
    evaluation_complete: { tone: "success", label: "评估完成" },
    running: { tone: "running", label: "正在生产" },
    queued: { tone: "pending", label: "排队中" },
    waiting_human: { tone: "warning", label: "等待人工" },
    quarantined: { tone: "error", label: "已隔离" },
    failed: { tone: "error", label: "任务失败" },
    cancelled: { tone: "error", label: "已取消" },
    orphaned: { tone: "error", label: "运行中断" },
    incomplete: { tone: "error", label: "结果不完整" },
  }[status] || { tone: "warning", label: "未知状态" };
}

function setRuntimeStatus(tone, label) {
  const element = $("#runtimeStatus");
  element.dataset.status = tone;
  element.textContent = label;
}

function setCaseStatus(status) {
  const element = $("#caseStatusBadge");
  if (!element) return;
  const presentation = statusPresentation(status);
  element.dataset.status = presentation.tone;
  element.textContent = `任务${presentation.label}`;
}

function announceRoute(message, error = "") {
  const status = $("#routeStatus");
  const errorRegion = $("#routeError");
  if (status) status.textContent = message;
  if (!errorRegion) return;
  errorRegion.hidden = !error;
  errorRegion.textContent = error;
}

async function api(url, options = {}) {
  const response = await fetch(url, {
    headers: { "Content-Type": "application/json" },
    ...options,
  });
  if (!response.ok) throw new Error(await response.text());
  return response.json();
}

async function boot() {
  $("#retryModelsBtn").onclick = loadModelCatalog;
  $("#retryTemplatesBtn").onclick = loadTemplateCatalog;
  $("#templateCaseForm").onsubmit = createTemplateCase;
  $("#createNextBtn").onclick = advanceCreateStep;
  $("#createBackBtn").onclick = () => showCreateStep(state.createStep - 1);
  document.querySelectorAll(".create-steps [data-step]").forEach(button => {
    button.onclick = () => {
      const step = Number(button.dataset.step);
      if (step <= state.createStep) showCreateStep(step);
    };
  });
  showCreateStep(1);
  const [healthResult, modelResult, templateResult] = await Promise.allSettled([
    loadHealth(),
    loadModelCatalog(),
    loadTemplateCatalog(),
  ]);
  $("#continueForm").onsubmit = manualContinue;
  $("#stopBtn").onclick = () => act("stop");
  $("#cancelBtn").onclick = () => act("cancel");
  $("#copyFinalLyricBtn").onclick = copyFinalLyric;
  $("#exportFinalLyricBtn").onclick = exportFinalLyric;
  $("#turnDrawer").addEventListener("keydown", handleDrawerKeydown);
  window.addEventListener("resize", scheduleTimelineRender);
  if (healthResult.status === "rejected") {
    state.serviceHealthy = false;
    setRuntimeStatus("error", "服务检查失败");
  }
  if (healthResult.status === "rejected" || modelResult.status === "rejected" || templateResult.status === "rejected") {
    syncStartAvailability();
  }
  window.addEventListener("popstate", renderRoute);
  document.addEventListener("click", event => {
    const drawerButton = event.target.closest("[data-turn-open]");
    if (drawerButton) {
      openTurnDrawer(drawerButton.dataset.turnOpen, drawerButton);
      return;
    }
    const link = event.target.closest("a[data-nav]");
    if (!link || event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
    event.preventDefault();
    const target = new URL(link.href, location.origin);
    navigate(`${target.pathname}${target.search}`);
  });
  await renderRoute();
}

async function loadHealth() {
  const health = await api("/api/health");
  state.serviceHealthy = Boolean(health.ok);
  setRuntimeStatus(health.ok ? "success" : "offline", health.ok ? "服务正常" : "服务不可用");
}

function navigate(href, { replace = false } = {}) {
  history[replace ? "replaceState" : "pushState"]({}, "", href);
  return renderRoute();
}

async function renderRoute() {
  const route = Navigation.parse(location.pathname, location.search);
  const loadToken = ++state.routeLoadToken;
  state.route = route;
  document.querySelectorAll("[data-page]").forEach(page => {
    page.hidden = page.dataset.page !== route.name;
  });
  document.querySelectorAll("a[data-nav]").forEach(link => {
    const target = new URL(link.href, location.origin);
    const targetRoute = Navigation.parse(target.pathname, target.search);
    link.setAttribute("aria-current", targetRoute.name === route.name ? "page" : "false");
  });
  if (route.name !== "case") {
    closeCaseStream();
    closeTurnDrawer({ updateUrl: false, restoreFocus: false });
    state.caseId = null;
    state.caseInfo = null;
    state.events = [];
    state.turns = [];
    state.lyrics = {};
  }
  const titles = {
    tasks: "生产任务",
    "task-new": "新建任务",
    case: "生产过程",
    templates: "模板中心",
    template: "模板详情",
    "not-found": "页面不存在",
  };
  document.title = `${titles[route.name]} · Pi 歌词生产台`;
  announceRoute(`${titles[route.name]}正在加载`);
  let rendering;
  if (route.name === "tasks") rendering = renderTasksPage(route, loadToken);
  else if (route.name === "task-new") rendering = renderNewTaskPage(route, loadToken);
  else if (route.name === "case") rendering = renderCasePage(route, loadToken);
  else if (route.name === "templates") rendering = renderTemplatesPage(route, loadToken);
  else if (route.name === "template") rendering = renderTemplatePage(route.templateId, route, loadToken);
  else rendering = renderNotFoundPage();
  await Promise.resolve(rendering);
  if (state.routeLoadToken === loadToken && $("#routeError")?.hidden) {
    announceRoute(`${titles[route.name]}已加载`);
  }
}

async function renderTasksPage(route, loadToken) {
  try {
    const rendered = await refreshRecent({ route, loadToken });
    if (rendered && isActiveRoute(route, loadToken)) restoreTaskScroll();
  } catch (error) {
    if (isActiveRoute(route, loadToken)) {
      renderTaskError(error);
      announceRoute("", `无法读取生产任务：${error.message}`);
    }
  }
}

async function renderNewTaskPage(route, loadToken) {
  if (!state.modelCatalog) await loadModelCatalog();
  if (!isActiveRoute(route, loadToken)) return;
  if (!state.templateCatalog.length) await loadTemplateCatalog(route.query);
  else await selectPreferredTemplate(route.query);
  if (isActiveRoute(route, loadToken)) showCreateStep(state.createStep);
}

async function renderCasePage(route, loadToken) {
  $("#caseWorkspace").hidden = true;
  $("#caseEmptyState").hidden = true;
  try {
    const loaded = await openCase(route.caseId, { route, loadToken });
    if (!loaded || !isActiveCaseRoute(route, loadToken)) return;
    $("#caseWorkspace").hidden = false;
    $("#caseEmptyState").hidden = true;
    renderCaseTabs(route);
    renderCasePanel(route.tab);
    if (route.turnId) openTurnDrawer(route.turnId, null, { updateUrl: false });
    else closeTurnDrawer({ updateUrl: false, restoreFocus: false });
  } catch (error) {
    if (!isActiveCaseRoute(route, loadToken)) return;
    closeCaseStream();
    state.caseId = null;
    state.caseInfo = null;
    state.events = [];
    state.turns = [];
    $("#caseWorkspace").hidden = true;
    $("#caseEmptyState").hidden = false;
    $("#caseEmptyState").querySelector("p").textContent = "未找到这个生产任务，或它已经不可访问。";
    announceRoute("", "未找到这个生产任务，或它已经不可访问。");
  }
}

function isActiveRoute(route, loadToken) {
  return state.routeLoadToken === loadToken && state.route?.name === route.name;
}

function isActiveCaseRoute(route, loadToken) {
  return isActiveRoute(route, loadToken) && state.route.caseId === route.caseId;
}

async function renderTemplatesPage(route, loadToken) {
  const list = $("#templateList");
  list.textContent = "正在加载安全模板目录…";
  try {
    const catalog = await api("/api/templates?include_development=true");
    if (!isActiveRoute(route, loadToken)) return;
    state.templateCatalog = catalog;
    renderTemplateCatalogPage(route);
  } catch (error) {
    if (!isActiveRoute(route, loadToken)) return;
    list.innerHTML = `<p class="template-page-error">无法读取安全模板目录：${esc(error.message)}。</p>`;
    announceRoute("", `无法读取安全模板目录：${error.message}`);
  }
}

function renderTemplateCatalogPage(route) {
  const query = route.query;
  const search = query.q.trim().toLocaleLowerCase("zh-CN");
  const items = state.templateCatalog.filter(item => (
    (!search || `${item.display_name} ${item.template_id}`.toLocaleLowerCase("zh-CN").includes(search))
    && (!query.status || item.status === query.status)
  ));
  $("#templateCatalogSearch").value = query.q;
  $("#templateCatalogStatus").value = query.status;
  $("#templateCatalogFilters").onsubmit = event => event.preventDefault();
  $("#templateCatalogSearch").oninput = () => updateTemplateCatalogQuery({
    q: $("#templateCatalogSearch").value,
  });
  $("#templateCatalogStatus").onchange = () => updateTemplateCatalogQuery({
    status: $("#templateCatalogStatus").value,
  });
  $("#templateList").innerHTML = items.map(item => {
    const active = item.status === "active";
    const detailHref = Navigation.href({
      name: "template", templateId: item.template_id, query: { tab: "overview", version: "" },
    });
    const status = active ? "可生产" : "开发中，不可生产";
    const reason = active ? item.description : (item.disabled_reason || "尚未完成真实 Pi 验收");
    const createHref = Navigation.href({
      name: "task-new",
      query: { template: item.template_id, version: item.default_version || "" },
    });
    return `<article class="template-card template-card-${esc(item.status)}">
      <div><p class="template-status ${esc(item.status)}">${esc(status)}</p><h2 class="template-name">${esc(item.display_name)}</h2><p>${esc(reason || "暂无说明")}</p><small class="technical-meta">${esc(item.template_id)}${item.development_version ? ` · 开发版本 ${esc(item.development_version)}` : ""}</small></div>
      <div class="template-card-actions"><a data-nav href="${detailHref}">查看安全摘要</a>${active ? `<a data-nav class="primary-action" href="${createHref}">使用此模板新建任务</a>` : '<span class="template-disabled">Draft 不可创建任务</span>'}</div>
    </article>`;
  }).join("") || "<p>没有匹配的模板。</p>";
}

function updateTemplateCatalogQuery(patch) {
  const href = Navigation.href({ name: "templates", query: { ...state.route.query, ...patch } });
  history.replaceState(history.state, "", href);
  state.route = Navigation.parse(location.pathname, location.search);
  renderTemplateCatalogPage(state.route);
}

async function renderTemplatePage(templateId, route, loadToken) {
  const target = $("#templateDetail");
  target.textContent = "正在加载模板安全摘要…";
  let catalog;
  try {
    catalog = await api("/api/templates?include_development=true");
  } catch (error) {
    if (isActiveRoute(route, loadToken)) target.innerHTML = `<p class="template-page-error">无法读取模板目录：${esc(error.message)}。</p>`;
    return;
  }
  if (!isActiveRoute(route, loadToken)) return;
  state.templateCatalog = catalog;
  const item = catalog.find(candidate => candidate.template_id === templateId);
  if (!item) {
    target.innerHTML = '<p>未找到这个模板。</p><a data-nav href="/templates">返回模板中心</a>';
    return;
  }
  if (item.status !== "active") {
    renderDraftTemplateDetail(item);
    return;
  }
  try {
    const detail = await api(`/api/templates/${encodeURIComponent(templateId)}`);
    if (!isActiveRoute(route, loadToken)) return;
    const activeVersions = (detail.versions || []).filter(version => version.status === "active");
    const selectedVersion = activeVersions.some(version => version.version === route.query.version)
      ? route.query.version
      : detail.default_version;
    const version = await api(`/api/templates/${encodeURIComponent(templateId)}/versions/${encodeURIComponent(selectedVersion)}`);
    if (!isActiveRoute(route, loadToken)) return;
    renderActiveTemplateDetail(detail, version, route);
  } catch (error) {
    if (isActiveRoute(route, loadToken)) target.innerHTML = `<p class="template-page-error">无法读取 active 模板摘要：${esc(error.message)}。</p>`;
  }
}

function renderDraftTemplateDetail(item) {
  $("#templateDetail").innerHTML = `<header class="page-header"><div><p class="eyebrow">SAFE DRAFT SUMMARY</p><h1 class="page-title">${esc(item.display_name)}</h1></div><a data-nav href="/templates">返回模板中心</a></header>
    <article class="template-detail-card"><p class="template-status draft">开发中，不可生产</p><p>${esc(item.description || "暂无公开说明")}</p><dl class="definition-list"><dt>开发版本</dt><dd class="technical-meta">${esc(item.development_version || "未记录")}</dd><dt>不可生产原因</dt><dd>${esc(item.disabled_reason || "尚未完成真实 Pi 验收")}</dd></dl><p>Draft 模板不请求 Runtime、Skill 或版本详情。</p></article>`;
}

function renderActiveTemplateDetail(detail, version, route) {
  const schema = version.input_schema || {};
  const properties = Object.entries(schema.properties || {});
  const fixedRules = [
    ["结构", schema.type || "object"],
    ["必填字段", (schema.required || []).join("、") || "无"],
    ["额外字段", schema.additionalProperties === false ? "不允许" : "按 Schema 定义"],
  ];
  const tabs = [
    ["overview", "概览"], ["inputs", "输入与固定规则"], ["skills", "Skill 链"], ["acceptance", "验收"],
  ];
  const selectedTab = route.query.tab;
  const versionOptions = (detail.versions || []).filter(item => item.status === "active")
    .map(item => `<option value="${esc(item.version)}"${item.version === version.template_version ? " selected" : ""}>${esc(item.version)}</option>`).join("");
  const createHref = Navigation.href({
    name: "task-new",
    query: { template: detail.template_id || version.template_id, version: version.template_version },
  });
  $("#templateDetail").innerHTML = `<header class="page-header"><div><p class="eyebrow">ACTIVE TEMPLATE · SAFE DETAIL</p><h1 class="page-title">${esc(detail.display_name)}</h1><p>${esc(detail.description || "暂无公开说明")}</p></div><div><a data-nav href="${createHref}" class="primary-action">使用此模板新建任务</a><a data-nav href="/templates">返回模板中心</a></div></header>
    <label class="template-version">Active 版本<select id="templateDetailVersion">${versionOptions}</select></label>
    <nav class="tabs template-detail-tabs" aria-label="模板详情栏目">${tabs.map(([key, label]) => `<button type="button" data-template-tab="${key}" aria-current="${selectedTab === key ? "page" : "false"}" class="${selectedTab === key ? "active" : ""}">${label}</button>`).join("")}</nav>
    <section data-template-detail-tab="overview"${selectedTab === "overview" ? "" : " hidden"} class="template-detail-card"><h2>概览</h2><dl class="definition-list"><dt>模板 ID</dt><dd class="technical-meta">${esc(version.template_id)}</dd><dt>版本</dt><dd class="technical-meta">${esc(version.template_version)}</dd><dt>Runtime SDK</dt><dd class="technical-meta">${esc(version.template_sdk_version)}</dd><dt>验证器</dt><dd>${version.has_validator ? "已配置" : "未配置"}</dd></dl></section>
    <section data-template-detail-tab="inputs"${selectedTab === "inputs" ? "" : " hidden"} class="template-detail-card"><h2>输入与固定规则</h2><dl class="definition-list">${properties.map(([key, value]) => `<dt>${esc(value.title || key)}</dt><dd>${esc(value.type || "未记录")}${value.maxLength ? `，最多 ${esc(value.maxLength)} 字符` : ""}${value.maxItems ? `，最多 ${esc(value.maxItems)} 项` : ""}</dd>`).join("") || "<dt>输入 Schema</dt><dd>未记录</dd>"}</dl><h3>固定规则</h3><dl class="definition-list">${fixedRules.map(([key, value]) => `<dt>${esc(key)}</dt><dd>${esc(value)}</dd>`).join("")}</dl></section>
    <section data-template-detail-tab="skills"${selectedTab === "skills" ? "" : " hidden"} class="template-detail-card"><h2>Skill 阶段链</h2><ol class="skill-chain">${(version.skill_chain || []).map(item => `<li><b>${esc(item.role)}</b><span>${esc(item.name)}</span><code>${esc(item.sha256)}</code></li>`).join("") || "<li>未记录公开 Skill 阶段。</li>"}</ol></section>
    <section data-template-detail-tab="acceptance"${selectedTab === "acceptance" ? "" : " hidden"} class="template-detail-card"><h2>验收摘要</h2>${renderDefinitionListMarkup(version.acceptance || { status: "未记录" })}</section>`;
  $("#templateDetailVersion").onchange = event => updateTemplateDetailQuery({ version: event.target.value });
  document.querySelectorAll("[data-template-tab]").forEach(button => {
    button.onclick = () => updateTemplateDetailQuery({ tab: button.dataset.templateTab });
  });
}

function updateTemplateDetailQuery(patch) {
  const href = Navigation.href({ name: "template", templateId: state.route.templateId, query: { ...state.route.query, ...patch } });
  navigate(href, { replace: true });
}

function renderNotFoundPage() {
  $("#notFoundPage").innerHTML = '<h1>页面不存在</h1><p>该地址不是歌词生产台的可用页面。</p><a data-nav href="/tasks">返回生产任务</a>';
}

function closeCaseStream() {
  const hadStream = Boolean(state.eventSource);
  if (state.eventSource) state.eventSource.close();
  state.eventSource = null;
  if (hadStream && state.serviceHealthy !== null) {
    setRuntimeStatus(
      state.serviceHealthy ? "success" : "offline",
      state.serviceHealthy ? "服务正常" : "服务不可用",
    );
  }
}

async function loadModelCatalog() {
  const retryButton = $("#retryModelsBtn");
  retryButton.disabled = true;
  retryButton.textContent = "正在加载…";
  try {
    state.modelCatalog = await ModelConfig.loadWithRetry(
      () => api("/api/models"),
      { attempts: 3 },
    );
    initModelControls(state.selectedTemplateVersion?.recommended_models);
    $("#modelCatalogError").hidden = true;
  } catch (error) {
    showModelCatalogError("无法读取 Pi 模型目录，请确认服务已启动后重试");
  } finally {
    retryButton.disabled = false;
    retryButton.textContent = "重新加载模型";
  }
}

function initModelControls(defaults = state.modelCatalog.defaults) {
  const locked = ModelConfig.isSelectionLocked(state.modelCatalog);
  const effectiveDefaults = locked ? state.modelCatalog.defaults : defaults;
  const providers = ModelConfig.providers(state.modelCatalog);
  if (!providers.length) throw new Error("Pi 尚未配置可用的模型提供商");
  for (const role of roles) {
    const providerSelect = $(`#${role}Provider`);
    providerSelect.innerHTML = providers
      .map(provider => `<option value="${esc(provider)}">${esc(provider)}</option>`)
      .join("");
    const roleDefaults = effectiveDefaults[role];
    const defaultProvider = roleDefaults.model.split("/", 1)[0];
    providerSelect.value = providers.includes(defaultProvider) ? defaultProvider : providers[0];
    providerSelect.onchange = () => refreshRoleModels(role);
    $(`#${role}Model`).onchange = () => refreshRoleThinking(role);
    refreshRoleModels(role, roleDefaults.model, roleDefaults.thinking);
    providerSelect.disabled = locked;
    $(`#${role}Model`).disabled = locked;
    $(`#${role}Thinking`).disabled = locked;
  }
  const summary = $("#portableModelConfigSummary");
  summary.hidden = !locked;
  if (locked) {
    const portableConfig = state.modelCatalog?.portable_config || {};
    const [effectiveProvider, ...effectiveModelParts] = effectiveDefaults.supervisor.model.split("/");
    const provider = portableConfig.provider || effectiveProvider;
    const model = portableConfig.model || effectiveModelParts.join("/");
    const providerLabel = provider === "opencode" ? "OpenCode" : provider;
    summary.textContent = `便携包统一配置：${providerLabel} / ${model} · ${portableConfig.key_configured ? "API 已配置" : "API 未配置"}`;
  } else {
    summary.textContent = "";
  }
  syncStartAvailability();
}

function refreshRoleModels(role, preferredModel = "", preferredThinking = "") {
  const provider = $(`#${role}Provider`).value;
  const options = ModelConfig.modelsForProvider(state.modelCatalog, provider);
  if (!options.length) throw new Error(`${provider} 没有可用模型`);
  const modelSelect = $(`#${role}Model`);
  modelSelect.innerHTML = options
    .map(item => `<option value="${esc(item.model_id)}">${esc(item.model)}</option>`)
    .join("");
  modelSelect.value = options.some(item => item.model_id === preferredModel)
    ? preferredModel
    : options[0].model_id;
  modelSelect.disabled = false;
  refreshRoleThinking(role, preferredThinking);
}

function refreshRoleThinking(role, preferredThinking = "") {
  const levels = ModelConfig.thinkingLevelsForModel(
    state.modelCatalog,
    $(`#${role}Model`).value,
  );
  const thinkingSelect = $(`#${role}Thinking`);
  thinkingSelect.innerHTML = levels
    .map(level => `<option value="${esc(level)}">${esc(level)}</option>`)
    .join("");
  thinkingSelect.value = levels.includes(preferredThinking) ? preferredThinking : levels[0];
  thinkingSelect.disabled = false;
}

function showModelCatalogError(message) {
  showModelConfigError(message, { focus: state.createStep === 3 });
  syncStartAvailability();
}

function showModelConfigError(message, { focus = true } = {}) {
  const error = $("#modelCatalogError");
  error.hidden = false;
  $("#modelCatalogErrorText").textContent = message;
  if (focus) {
    error.tabIndex = -1;
    error.focus();
  }
}

function clearModelConfigError() {
  $("#modelCatalogError").hidden = true;
  $("#modelCatalogErrorText").textContent = "";
}

function syncStartAvailability() {
  const ready = Boolean(
    state.modelCatalog
    && state.selectedTemplate
    && state.selectedTemplateVersion
    && state.selectedTemplateSchema
    && !state.templateLoading
    && state.selectedTemplate.template_id === state.requestedTemplateId
    && state.selectedTemplateVersion.template_version === state.requestedTemplateVersion
  );
  $("#createNextBtn").disabled = state.createStep === 1 && !ready;
  $("#createSubmitBtn").disabled = !ready || state.createSubmitting;
}

function selectedAgentConfig() {
  return ModelConfig.agentConfig(Object.fromEntries(roles.map(role => [
    role,
    {
      model: $(`#${role}Model`).value,
      thinking: $(`#${role}Thinking`).value,
    },
  ])));
}

async function loadTemplateCatalog(preferredSelection = null) {
  clearTemplateCatalogError();
  clearTemplateSelection();
  state.templateCatalog = [];
  renderTemplateCatalog();
  try {
    state.templateCatalog = await api("/api/templates?include_development=true");
    renderTemplateCatalog();
    const firstActive = state.templateCatalog.find(item => item.status === "active");
    if (!firstActive) {
      showTemplateCatalogError("当前没有可用的风格模板");
      return;
    }
    const route = Navigation.parse(location.pathname, location.search);
    const preferred = preferredSelection || (route.name === "task-new" ? route.query : null);
    await selectPreferredTemplate(preferred);
  } catch (error) {
    showTemplateCatalogError("无法读取模板目录，请确认服务已启动后重试");
  }
}

async function selectPreferredTemplate(preferred = null) {
  const firstActive = state.templateCatalog.find(item => item.status === "active");
  if (!firstActive) return;
  const requested = state.templateCatalog.find(item => (
    item.template_id === preferred?.template && item.status === "active"
  ));
  const template = requested || firstActive;
  const requestedVersion = template.versions?.find(item => (
    item.version === preferred?.version && item.status === "active"
  ));
  const version = requestedVersion?.version || template.default_version;
  await selectTemplate(template.template_id, version);
}

function renderTemplateCatalog() {
  const catalog = $("#templateCatalog");
  catalog.replaceChildren();
  for (const item of state.templateCatalog) {
    const card = document.createElement("button");
    const enabled = item.status === "active";
    card.type = "button";
    card.className = `template-card ${item.template_id === (state.requestedTemplateId || state.selectedTemplate?.template_id) ? "selected" : ""}`;
    card.disabled = !enabled;
    const title = document.createElement("strong");
    title.textContent = item.display_name;
    const status = document.createElement("span");
    status.className = `template-status ${item.status}`;
    status.textContent = item.status === "active" ? "可用" : "开发中";
    const description = document.createElement("small");
    description.textContent = enabled
      ? item.description
      : `尚未完成真实 Pi 验收，不可生产${item.disabled_reason ? `：${item.disabled_reason}` : ""}`;
    card.append(title, status, description);
    if (enabled) card.onclick = () => selectTemplate(item.template_id);
    catalog.append(card);
  }
}

async function selectTemplate(templateId, preferredVersion = null) {
  const template = state.templateCatalog.find(
    item => item.template_id === templateId && item.status === "active",
  );
  if (!template) return;
  const version = template.versions?.some(item => (
    item.version === preferredVersion && item.status === "active"
  ))
    ? preferredVersion
    : template.default_version;
  if (
    !state.templateLoading
    && template.template_id === state.selectedTemplate?.template_id
    && version === state.selectedTemplateVersion?.template_version
  ) return;
  if (template.template_id !== state.selectedTemplate?.template_id && hasTemplateMaterial()) {
    const confirmed = window.confirm("切换模板会清空当前生产物料，是否继续？");
    if (!confirmed) return;
  }
  clearTemplateFormError();
  clearTemplateFields();
  resetTemplateDependentDraft();
  renderTemplateCatalog();
  await loadTemplateVersion(template.template_id, version);
  showCreateStep(1);
}

async function loadTemplateVersion(templateId, version) {
  const template = state.templateCatalog.find(
    item => item.template_id === templateId && item.status === "active",
  );
  const selectedVersion = template?.versions?.find(
    item => item.version === version && item.status === "active",
  );
  if (!template || !selectedVersion) {
    state.templateLoadToken += 1;
    state.templateLoading = false;
    state.requestedTemplateId = null;
    state.requestedTemplateVersion = null;
    state.selectedTemplateVersion = null;
    state.selectedTemplateSchema = null;
    clearTemplateFields();
    showTemplateFormError("请选择可用的模板版本");
    syncStartAvailability();
    return;
  }
  const changingVersion = state.selectedTemplateVersion?.template_version !== version;
  if (changingVersion && hasTemplateMaterial()) {
    const confirmed = window.confirm("切换模板版本会清空当前生产物料，是否继续？");
    if (!confirmed) {
      renderTemplateVersion(template, state.selectedTemplateVersion.template_version);
      return;
    }
  }
  clearTemplateFormError();
  clearTemplateFields();
  if (changingVersion) resetTemplateDependentDraft();
  const requestToken = ++state.templateLoadToken;
  state.templateLoading = true;
  state.requestedTemplateId = templateId;
  state.requestedTemplateVersion = version;
  state.selectedTemplate = null;
  state.selectedTemplateVersion = null;
  state.selectedTemplateSchema = null;
  renderTemplateCatalog();
  renderTemplateVersion(template, version, { loading: true });
  syncStartAvailability();
  try {
    const detail = await api(`/api/templates/${encodeURIComponent(templateId)}/versions/${encodeURIComponent(version)}`);
    if (
      requestToken !== state.templateLoadToken
      || state.requestedTemplateId !== templateId
      || state.requestedTemplateVersion !== version
    ) return;
    state.selectedTemplate = template;
    state.selectedTemplateVersion = detail;
    state.selectedTemplateSchema = detail.input_schema;
    state.templateLoading = false;
    renderTemplateCatalog();
    renderTemplateVersion(template, version);
    renderTemplateFields(TemplateComposer.fieldDescriptors(detail.input_schema));
    if (state.modelCatalog) initModelControls(detail.recommended_models);
    else syncStartAvailability();
  } catch (error) {
    if (requestToken !== state.templateLoadToken) return;
    state.templateLoading = false;
    clearTemplateFields();
    showTemplateFormError("无法读取模板版本，请重新选择可用模板");
    syncStartAvailability();
  }
}

function renderTemplateVersion(template, selectedVersion, { loading = false } = {}) {
  const wrap = $("#templateVersionWrap");
  const select = $("#templateVersion");
  select.replaceChildren();
  for (const version of template.versions.filter(item => item.status === "active")) {
    const option = document.createElement("option");
    option.value = version.version;
    option.textContent = version.version;
    select.append(option);
  }
  select.value = selectedVersion;
  select.disabled = loading;
  wrap.hidden = false;
  select.onchange = () => loadTemplateVersion(template.template_id, select.value);
}

function clearTemplateSelection() {
  state.templateLoadToken += 1;
  state.templateLoading = false;
  state.requestedTemplateId = null;
  state.requestedTemplateVersion = null;
  state.selectedTemplate = null;
  state.selectedTemplateVersion = null;
  state.selectedTemplateSchema = null;
  resetTemplateDependentDraft();
  clearTemplateFields();
  const wrap = $("#templateVersionWrap");
  const select = $("#templateVersion");
  select.replaceChildren();
  select.disabled = true;
  wrap.hidden = true;
  syncStartAvailability();
}

function clearTemplateFields() {
  state.templateFieldDescriptors = [];
  $("#templateFields").replaceChildren();
}

function resetTemplateDependentDraft() {
  state.createDraft.rawValues = {};
}

function renderTemplateFields(descriptors) {
  state.templateFieldDescriptors = descriptors;
  const fields = $("#templateFields");
  fields.replaceChildren();
  for (const descriptor of descriptors) {
    const label = document.createElement("label");
    label.className = `template-field ${descriptor.required ? "" : "optional"} ${descriptor.control === "textarea" ? "wide" : ""}`;
    const title = document.createElement("span");
    title.textContent = descriptor.title;
    label.append(title);
    if (descriptor.control === "tags") label.append(createTagEntry(descriptor));
    else {
      const control = document.createElement(descriptor.control === "textarea" ? "textarea" : "input");
      control.name = descriptor.name;
      control.maxLength = descriptor.maxLength || 524288;
      if (descriptor.control === "textarea") control.rows = 4;
      else control.type = "text";
      label.append(control);
    }
    fields.append(label);
  }
}

function createTagEntry(descriptor) {
  const entry = document.createElement("div");
  entry.className = "tag-entry";
  entry.dataset.name = descriptor.name;
  entry.dataset.tags = "[]";
  const input = document.createElement("input");
  input.type = "text";
  input.placeholder = "输入后按回车或逗号添加";
  input.onkeydown = event => {
    if (event.key === "Enter" || event.key === "," || event.key === "，") {
      event.preventDefault();
      commitTagInput(entry, input, descriptor);
    }
  };
  input.onblur = () => commitTagInput(entry, input, descriptor);
  entry.append(input);
  return entry;
}

function commitTagInput(entry, input, descriptor) {
  if (!input.value.trim()) return;
  try {
    const tags = TemplateComposer.normalizeTags(
      [...tagValues(entry), input.value].join(","),
      descriptor.maxItems,
    );
    setTagValues(entry, tags, descriptor);
    input.value = "";
    clearTemplateFormError();
  } catch (error) {
    showTemplateFormError(error.message);
  }
}

function tagValues(entry) {
  return JSON.parse(entry.dataset.tags || "[]");
}

function setTagValues(entry, tags, descriptor) {
  entry.dataset.tags = JSON.stringify(tags);
  const input = entry.querySelector("input");
  for (const chip of entry.querySelectorAll(".tag-chip")) chip.remove();
  for (const tag of tags) {
    const chip = document.createElement("button");
    chip.type = "button";
    chip.className = "tag-chip";
    chip.textContent = `${tag} ×`;
    chip.setAttribute("aria-label", `移除标签 ${tag}`);
    chip.onclick = () => {
      setTagValues(entry, tagValues(entry).filter(item => item !== tag), descriptor);
      clearTemplateFormError();
    };
    entry.insertBefore(chip, input);
  }
}

function showTemplateCatalogError(message) {
  $("#templateCatalogErrorText").textContent = message;
  $("#templateCatalogError").hidden = false;
}

function clearTemplateCatalogError() {
  $("#templateCatalogError").hidden = true;
  $("#templateCatalogErrorText").textContent = "";
}

function showTemplateFormError(message) {
  $("#templateFormError").textContent = message;
  $("#templateFormError").hidden = false;
}

function clearTemplateFormError() {
  $("#templateFormError").hidden = true;
  $("#templateFormError").textContent = "";
}

function collectTemplateRawValues() {
  const values = {};
  for (const descriptor of state.templateFieldDescriptors) {
    if (descriptor.control === "tags") {
      const entry = $(`.tag-entry[data-name="${descriptor.name}"]`);
      const pending = entry.querySelector("input").value;
      values[descriptor.name] = [...tagValues(entry), pending].join(",");
    } else {
      values[descriptor.name] = $(`[name="${descriptor.name}"]`).value;
    }
  }
  return values;
}

function hasTemplateMaterial() {
  if (!state.templateFieldDescriptors.length) return false;
  return Object.values(collectTemplateRawValues()).some(value => String(value || "").trim());
}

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
  syncStartAvailability();
}

function validateCreateStep(step) {
  if (step === 1 && !state.selectedTemplateVersion) {
    throw new Error("请选择可生产的模板版本");
  }
  if (step === 2) {
    state.createDraft.rawValues = collectTemplateRawValues();
    TemplateComposer.serializeInputs(state.selectedTemplateSchema, state.createDraft.rawValues);
    state.createDraft.maxRepairs = Number($("#maxRepairs").value);
  }
  if (step === 3) validateAgentConfig();
}

function validateAgentConfig() {
  if (!state.modelCatalog) throw new Error("Pi 模型目录尚未加载完成");
  for (const role of roles) {
    const provider = $(`#${role}Provider`).value;
    const model = $(`#${role}Model`).value;
    const thinking = $(`#${role}Thinking`).value;
    if (!provider || !model || !thinking) throw new Error(`请完成${roleNames[role]} Agent 的模型配置`);
    if (!ModelConfig.modelsForProvider(state.modelCatalog, provider).some(item => item.model_id === model)) {
      throw new Error(`${roleNames[role]} Agent 的提供商与模型组合不可用`);
    }
  }
  return selectedAgentConfig();
}

function advanceCreateStep() {
  clearTemplateFormError();
  if (state.createStep === 3) clearModelConfigError();
  try {
    validateCreateStep(state.createStep);
    if (state.createStep === 3) renderCreateConfirmation();
    showCreateStep(state.createStep + 1);
  } catch (error) {
    if (state.createStep === 3) showModelConfigError(error.message);
    else showTemplateFormError(error.message);
  }
}

function renderCreateConfirmation() {
  const inputs = TemplateComposer.serializeInputs(
    state.selectedTemplateSchema,
    state.createDraft.rawValues,
  );
  const agentConfig = validateAgentConfig();
  const rows = [
    ["风格模板", `${state.selectedTemplate.display_name} · ${state.selectedTemplateVersion.template_version}`],
    ["生产物料", Object.entries(inputs).map(([name, value]) => {
      const title = state.templateFieldDescriptors.find(item => item.name === name)?.title || name;
      return `${title}：${Array.isArray(value) ? value.join("、") : value}`;
    }).join("；")],
    ["最大自动返修轮数", String(state.createDraft.maxRepairs)],
    ...roles.map(role => [
      `${roleNames[role]} Agent`,
      `${agentConfig[role].model} · Thinking ${agentConfig[role].thinking}`,
    ]),
  ];
  const confirmation = $("#createConfirmation");
  confirmation.replaceChildren();
  for (const [label, value] of rows) {
    const term = document.createElement("dt");
    term.textContent = label;
    const description = document.createElement("dd");
    description.textContent = value;
    confirmation.append(term, description);
  }
}

async function createTemplateCase(event) {
  event.preventDefault();
  if (state.createStep !== 4 || state.createSubmitting) return;
  $("#createSubmitError").hidden = true;
  try {
    if (!state.selectedTemplate || !state.selectedTemplateVersion || !state.selectedTemplateSchema) {
      throw new Error("请选择可用的风格模板及版本");
    }
    const agentConfig = validateAgentConfig();
    const payload = TemplateComposer.templateCasePayload({
      templateId: state.selectedTemplate.template_id,
      templateVersion: state.selectedTemplateVersion.template_version,
      schema: state.selectedTemplateSchema,
      rawValues: state.createDraft.rawValues,
      maxRepairs: state.createDraft.maxRepairs,
      agentConfig,
    });
    if (ModelConfig.isSelectionLocked(state.modelCatalog)) delete payload.agent_config;
    state.createSubmitting = true;
    syncStartAvailability();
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
  } catch (error) {
    $("#createSubmitError").textContent = error.message;
    $("#createSubmitError").hidden = false;
  } finally {
    state.createSubmitting = false;
    syncStartAvailability();
  }
}

function resetCreateDraft() {
  state.createStep = 1;
  state.createDraft = { rawValues: {}, maxRepairs: 3 };
  $("#maxRepairs").value = "3";
  clearTemplateSelection();
  $("#createConfirmation").replaceChildren();
  $("#createSubmitError").hidden = true;
}

async function act(name) {
  if (!state.caseId) return;
  try {
    await api(`/api/cases/${state.caseId}/${name}`, { method: "POST" });
    setTimeout(() => openCase(state.caseId), 400);
  } catch (error) {
    alert(error.message);
  }
}

async function manualContinue(event) {
  event.preventDefault();
  if (!state.caseId) return;
  try {
    await api(`/api/cases/${state.caseId}/continue`, {
      method: "POST",
      body: JSON.stringify({
        target: $("#continueTarget").value,
        instruction: $("#continueInstruction").value,
      }),
    });
    $("#continueInstruction").value = "";
    setTimeout(() => openCase(state.caseId), 300);
  } catch (error) {
    alert(error.message);
  }
}

const TASK_PAGE_SIZE = 20;
const taskStatusOptions = [
  ["", "全部状态"],
  ["created", "已创建"],
  ["running", "正在生产"],
  ["waiting_human", "等待人工"],
  ["delivered", "已交付"],
  ["evaluation_complete", "评估完成"],
  ["quarantined", "已隔离"],
  ["cancelled", "已取消"],
  ["failed", "任务失败"],
];

async function refreshRecent({ route = state.route, loadToken = state.routeLoadToken } = {}) {
  const cases = await api("/api/cases");
  if (!isActiveRoute(route, loadToken)) return false;
  state.taskCases = cases;
  if (route.name !== "tasks" || !$("#taskTableBody")) return true;
  renderTaskCatalog(cases, route);
  return true;
}

function renderTaskCatalog(cases, route) {
  let taskRoute = route;
  let result = TaskCenter.paginate(TaskCenter.apply(cases, taskRoute.query), taskRoute.query.page, TASK_PAGE_SIZE);
  if (result.page !== taskRoute.query.page) {
    taskRoute = replaceTaskUrl({ ...taskRoute.query, page: result.page });
    result = TaskCenter.paginate(TaskCenter.apply(cases, taskRoute.query), taskRoute.query.page, TASK_PAGE_SIZE);
  }
  renderTaskStats(TaskCenter.counts(cases));
  syncTaskFilters(cases, taskRoute.query);
  $("#taskTableBody").innerHTML = result.items.map(renderTaskItem).join("")
    || '<tr><td class="task-empty" colspan="6">暂无匹配的生产任务。</td></tr>';
  renderTaskPagination(result, taskRoute.query);
  bindTaskRows();
}

function renderTaskStats(counts) {
  const stats = $("#taskStats");
  stats.innerHTML = [
    ["running", "生产中", counts.running],
    ["attention", "等待处理", counts.attention],
    ["delivered", "已交付", counts.delivered],
    ["failed", "失败或阻断", counts.failed],
  ].map(([name, label, value]) => (`<article class="task-stat" data-status="${name}">
    <span>${label}</span><strong>${value}</strong>
  </article>`)).join("");
}

function syncTaskFilters(cases, query) {
  const templates = [...new Set(cases.map(item => item.template_id).filter(Boolean))]
    .sort((left, right) => left.localeCompare(right, "zh-CN"));
  $("#taskStatusFilter").innerHTML = taskStatusOptions
    .map(([value, label]) => `<option value="${value}">${label}</option>`).join("");
  $("#taskTemplateFilter").innerHTML = ["<option value=\"\">全部模板</option>", ...templates
    .map(templateId => `<option value="${esc(templateId)}">${esc(templateId)}</option>`)].join("");
  $("#taskSort").innerHTML = '<option value="attention">优先处理</option><option value="updated">最近更新</option>';
  $("#taskSearch").value = query.q;
  $("#taskStatusFilter").value = query.status;
  $("#taskTemplateFilter").value = query.template;
  $("#taskSort").value = query.sort;
  const form = $("#taskFilters");
  form.onsubmit = event => event.preventDefault();
  $("#taskSearch").oninput = () => updateTaskQuery({ q: $("#taskSearch").value }, true);
  $("#taskStatusFilter").onchange = () => updateTaskQuery({ status: $("#taskStatusFilter").value }, true);
  $("#taskTemplateFilter").onchange = () => updateTaskQuery({ template: $("#taskTemplateFilter").value }, true);
  $("#taskSort").onchange = () => updateTaskQuery({ sort: $("#taskSort").value }, true);
}

function updateTaskQuery(patch, resetPage) {
  const query = { ...state.route.query, ...patch };
  if (resetPage) query.page = 1;
  const route = replaceTaskUrl(query);
  renderTaskCatalog(state.taskCases, route);
}

function replaceTaskUrl(query) {
  const href = Navigation.href({ name: "tasks", query });
  history.replaceState({ ...(history.state || {}), taskScrollY: window.scrollY }, "", href);
  const route = Navigation.parse(location.pathname, location.search);
  state.route = route;
  return route;
}

function renderTaskPagination(result, query) {
  const pagination = $("#taskPagination");
  const previousDisabled = result.page <= 1 ? " disabled" : "";
  const nextDisabled = result.page >= result.pageCount ? " disabled" : "";
  pagination.innerHTML = `<button type="button" data-task-page="${result.page - 1}"${previousDisabled}>上一页</button>
    <span>第 ${result.page} / ${result.pageCount} 页，共 ${result.total} 个任务</span>
    <button type="button" data-task-page="${result.page + 1}"${nextDisabled}>下一页</button>`;
  pagination.querySelectorAll("button[data-task-page]").forEach(button => {
    button.onclick = () => updateTaskQuery({ page: Number(button.dataset.taskPage) }, false);
  });
}

function renderTaskItem(item) {
  const status = statusPresentation(item.status);
  const title = item.task_title || "未命名歌词任务";
  return `<tr class="task-row task-row-${status.tone}" data-id="${esc(item.case_id)}" tabindex="0" role="link" aria-label="${esc(title)}，${status.label}">
    <td data-label="生产任务"><strong class="task-name">${esc(title)}</strong><span class="task-case">${esc(item.case_id)}</span></td>
    <td data-label="状态"><span class="task-status-wrap" role="status"><i class="task-status" data-status="${status.tone}" aria-hidden="true"></i><span class="task-status-label">${status.label}</span></span></td>
    <td data-label="风格模板">${esc(item.task_style || item.template_id || "未指定模板")}</td>
    <td data-label="当前阶段">${esc(item.phase || item.current_role || "尚未开始")}</td>
    <td data-label="返修">${Number(item.repair_count) || 0} / ${Number(item.max_repairs) || 0}</td>
    <td data-label="更新时间" class="task-updated">${esc(formatTaskUpdatedAt(item.updated_at))}</td>
  </tr>`;
}

function bindTaskRows() {
  document.querySelectorAll(".task-row").forEach(row => {
    const open = () => {
      history.replaceState({ ...(history.state || {}), taskScrollY: window.scrollY }, "", location.href);
      navigate(Navigation.href({ name: "case", caseId: row.dataset.id, tab: "process", turnId: null }));
    };
    row.onclick = open;
    row.onkeydown = event => {
      if (event.key === "Enter" || event.key === " ") {
        event.preventDefault();
        open();
      }
    };
  });
}

function formatTaskUpdatedAt(value) {
  if (!value) return "暂无更新时间";
  const parsed = new Date(value);
  return Number.isNaN(parsed.valueOf()) ? value : parsed.toLocaleString("zh-CN", {
    month: "2-digit", day: "2-digit", hour: "2-digit", minute: "2-digit", hour12: false,
  });
}

function restoreTaskScroll() {
  const top = Number(history.state?.taskScrollY);
  if (!Number.isFinite(top)) return;
  requestAnimationFrame(() => window.scrollTo({ top, behavior: "instant" }));
}

function renderTaskError(error) {
  const body = $("#taskTableBody");
  if (!body) return;
  body.innerHTML = `<tr><td class="task-error" colspan="6">无法读取生产任务：${esc(error.message)}。请检查服务后重试。</td></tr>`;
  $("#taskStats").innerHTML = "";
  $("#taskPagination").innerHTML = '<button id="retryTaskList" type="button">重新加载任务</button>';
  $("#retryTaskList").onclick = () => renderTasksPage(state.route, state.routeLoadToken);
}

async function openCase(
  id,
  { route = state.route, loadToken = state.routeLoadToken } = {},
) {
  state.caseId = id;
  state.events = [];
  state.turns = [];
  state.lyrics = {};
  state.artifactVersion = null;
  closeTurnDrawer({ updateUrl: false, restoreFocus: false });
  closeCaseStream();
  const [info, events] = await Promise.all([
    api(`/api/cases/${id}`),
    api(`/api/cases/${id}/journal`),
  ]);
  if (!isActiveCaseRoute(route, loadToken)) return false;
  state.events = events;
  state.caseInfo = events.reduce(
    (projected, event) => projectCaseInfo(projected, event),
    info,
  );
  renderState(state.caseInfo);
  renderTimeline();
  state.eventSource = new EventSource(
    `/api/cases/${id}/events?after=${events.at(-1)?.event_id || 0}`,
  );
  state.eventSource.onopen = () => {
    if (isActiveCaseRoute(route, loadToken)) setRuntimeStatus("success", "实时连接正常");
  };
  state.eventSource.onerror = () => {
    if (isActiveCaseRoute(route, loadToken)) setRuntimeStatus("offline", "实时连接中断");
  };
  state.eventSource.addEventListener("journal", event => {
    if (!isActiveCaseRoute(route, loadToken)) return;
    const item = JSON.parse(event.data);
    applyJournalEvent(item);
  });
  await refreshRecent({ route, loadToken });
  return isActiveCaseRoute(route, loadToken);
}

function renderState(info) {
  $("#caseTaskTitle").textContent = info.task_title || "未命名歌词任务";
  $("#caseIdLabel").textContent = info.case_id || "未记录";
  $("#caseSummary").textContent = [
    info.task_style || "未指定风格",
    `v${info.content_version || 0}`,
    `${info.turn_count || countTurns()} 个 Agent 轮次`,
    `${info.repair_count || 0} 次返修`,
  ].join(" · ");
  setCaseStatus(info.status);
  document.querySelectorAll(".lane-head").forEach(element => {
    const role = element.dataset.role;
    const active = role === info.current_role;
    element.classList.toggle("running", active);
    element.querySelector(".agent-state").textContent = active ? "运行中" : "等待";
    const modelLabel = ModelConfig.laneLabel(
      info.agent_config?.[role],
      info.agent_config_source,
    );
    const modelElement = element.querySelector(".agent-model");
    modelElement.textContent = modelLabel;
    modelElement.title = modelLabel;
  });
  state.lyrics = info.lyrics || state.lyrics;
  renderBlocking(info);
  renderArtifacts(info);
  renderCaseInfo(info);
}

const CASE_VIEW_EVENT_TYPES = new Set([
  "case_state",
  "lyric_version",
  "review_completed",
  "template_gate_completed",
  "manual_continue",
  "turn_started",
  "actual_model_input",
  "message_completed",
  "turn_terminal",
  "contract_invalid",
  "semantic_output_invalid",
  "runtime_error",
]);

function projectCaseInfo(info, event) {
  const current = info || {};
  const payload = event?.payload || {};
  if (event?.event_type === "case_state") return { ...current, ...payload };
  const projected = { ...current };
  const version = Number(payload.version || event?.content_version || 0);
  if (event?.created_at) projected.updated_at = event.created_at;
  if (event?.event_type === "lyric_version" && version > 0) {
    projected.content_version = version;
    projected.lyrics = { ...(current.lyrics || {}), [version]: payload.lyric };
    projected.hard_validation = payload.validation || current.hard_validation;
  } else if (event?.event_type === "review_completed" && version > 0) {
    projected.content_version = Math.max(Number(current.content_version || 0), version);
    projected.review = { ...payload };
  } else if (event?.event_type === "template_gate_completed") {
    projected.template_gate = { ...payload };
  } else if (event?.event_type === "manual_continue") {
    projected.status = "running";
    projected.phase = "manual_continue";
  } else if (event?.event_type === "turn_started") {
    projected.current_role = payload.role || current.current_role;
  } else if (
    ["message_completed", "turn_terminal", "contract_invalid", "semantic_output_invalid"].includes(event?.event_type)
    && (!payload.role || payload.role === current.current_role)
  ) {
    projected.current_role = null;
  } else if (event?.event_type === "runtime_error") {
    projected.status = "failed";
  }
  return projected;
}

function applyJournalEvent(item) {
  if (!item || state.events.some(existing => existing.event_id === item.event_id)) return;
  state.events.push(item);
  state.caseInfo = projectCaseInfo(state.caseInfo, item);
  if (CASE_VIEW_EVENT_TYPES.has(item.event_type)) renderState(state.caseInfo);
  scheduleTimelineRender();
}

function renderCaseTabs(route) {
  document.querySelectorAll("[data-case-tab]").forEach(link => {
    const tab = link.dataset.caseTab;
    link.href = Navigation.withCaseQuery(route, { tab, turnId: null });
    link.setAttribute("aria-current", route.tab === tab ? "page" : "false");
  });
}

function renderCasePanel(tab) {
  document.querySelectorAll("[data-case-panel]").forEach(panel => {
    panel.hidden = panel.dataset.casePanel !== tab;
  });
}

function renderBlocking(info) {
  const banner = $("#blockingBanner");
  const blocking = info.status === "waiting_human" ? info.blocking : null;
  banner.hidden = !blocking;
  $("#continueForm").classList.toggle("available", Boolean(blocking));
  $("#continueForm").querySelectorAll("input, select, button").forEach(element => {
    element.disabled = !blocking;
  });
  if (!blocking) return;
  const failedChecks = blocking.details?.failed_checks?.length
    ? `未通过：${blocking.details.failed_checks.map(checkName).join("、")}`
    : failedChecksFromState(info);
  const budget = Number.isInteger(blocking.details?.repair_count)
    ? `返修 ${blocking.details.repair_count}/${blocking.details.max_repairs}`
    : `返修 ${info.repair_count}/${info.max_repairs}`;
  $("#blockingReason").textContent = blocking.reason;
  $("#blockingDetails").textContent = [failedChecks, budget, blockingNextStep(blocking.code)]
    .filter(Boolean)
    .join(" · ");
  $("#blockingCode").textContent = blocking.code;
}

function failedChecksFromState(info) {
  const failed = Object.entries(info.hard_validation?.checks || {})
    .filter(([, passed]) => !passed)
    .map(([name]) => checkName(name));
  return failed.length ? `未通过：${failed.join("、")}` : "";
}

function checkName(name) {
  return {
    exactly_16_lines: "必须为16行",
    four_stanzas_of_four: "必须为4段×4行",
    golden_line_only_at_9_and_13: "金句位置",
    no_punctuation: "不得含标点",
    no_non_golden_duplicate: "非金句不得重复",
    no_forbidden_words: "不得含禁用词",
  }[name] || name;
}

function blockingNextStep(code) {
  if (code === "repair_budget_exhausted") return "下一步：人工评估后结束或补充处理指令";
  if (code === "hard_gate_no_safe_scope") return "下一步：人工确认问题行后再继续";
  return "下一步：检查原因并决定是否人工继续";
}

function countTurns() {
  return new Set(
    state.events.filter(event => event.event_type === "turn_started").map(event => event.turn_id),
  ).size;
}

function scheduleTimelineRender() {
  if (state.renderQueued) return;
  state.renderQueued = true;
  requestAnimationFrame(() => {
    state.renderQueued = false;
    renderTimeline();
  });
}

function renderTimeline() {
  if (!state.caseId) return;
  const turns = CaseTrace.buildTurns(state.events);
  state.turns = turns;
  const timeline = $("#timeline");
  if (!turns.length) {
    timeline.innerHTML = '<div class="timeline-empty"><span>01</span><strong>等待首个 Agent 轮次</strong><p>业务输入、thinking 和最终输出会聚合在同一张卡片</p></div>';
    $("#links").innerHTML = $("#links defs")?.outerHTML || "";
    return;
  }
  const blocker = state.caseInfo?.status === "waiting_human"
    ? renderBlockerRow(state.caseInfo.blocking, turns.length)
    : "";
  timeline.innerHTML = turns.map((turn, index) => renderTurnRow(turn, index)).join("") + blocker;
  refreshOpenTurnDrawer();
  requestAnimationFrame(() => drawTurnLinks(turns));
}

function renderBlockerRow(blocking, turnCount) {
  if (!blocking) return "";
  return `<div class="blocker-row">
    <article class="flow-blocker-card">
      <span class="turn-number">${String(turnCount + 1).padStart(2, "0")}</span>
      <div>
        <p class="eyebrow">CODE GATE · 已安全暂停</p>
        <strong>${esc(blocking.reason)}</strong>
        <span>后续 Agent 未被调用，当前产物不会继续流转</span>
      </div>
      <b>${esc(blocking.code)}</b>
    </article>
  </div>`;
}

function renderTurnRow(turn, index) {
  const slots = roles.map(role => {
    if (role !== turn.role) return '<div class="turn-slot"></div>';
    return `<div class="turn-slot">${renderTurnCard(turn, index)}</div>`;
  }).join("");
  return `<div class="turn-row" data-turn="${esc(turn.id)}">${slots}</div>`;
}

function renderTurnCard(turn, index) {
  const conclusion = summarizeTurn(turn);
  const statusName = {
    queued: "排队",
    running: "进行中",
    completed: "已完成",
    failed: "失败",
    incomplete: "不完整",
    orphaned: "未知",
    cancelled: "已取消",
  }[turn.status] || turn.status;
  const outbound = turn.outbound
    ? `<div class="route-out ${esc(turn.outbound.kind || "")}">
        <span>系统路由</span>
        <b>${esc(roleNames[turn.outbound.source] || turn.outbound.source)} → ${esc(roleNames[turn.outbound.target] || turn.outbound.target)}</b>
      </div>`
    : "";
  const humanIntervention = turn.humanIntervention
    ? `<aside class="human-intervention"><b>人工介入</b><span>${esc(turn.humanIntervention.instruction)}</span><small class="technical-meta">HUMAN EVENT #${esc(turn.humanIntervention.eventId)} · 非 Agent 路由</small></aside>`
    : "";
  return `<article class="turn-card ${esc(turn.status)}" id="turn-${esc(turn.id)}">
    <header class="turn-head">
      <span class="turn-number">${String(index + 1).padStart(2, "0")}</span>
      <div class="turn-heading">
        <strong>${esc(roleNames[turn.role])} Agent · 第 ${index + 1} 轮</strong>
        <small>${esc(shortSession(turn.sessionId))}</small>
      </div>
      <span class="state-tag ${esc(turn.status)}">${esc(statusName)}</span>
    </header>
    <div class="turn-body">
      <p class="turn-action">${esc(turnActionTitle(turn))}</p>
      <p class="turn-conclusion">${esc(conclusion)}</p>
      <p class="technical-meta">v${esc(turn.version)} · ${esc(shortSession(turn.sessionId))} · EVENT #${esc(turn.firstEventId)}</p>
      ${turn.error ? `<p class="turn-error">${esc(turn.error)}</p>` : ""}
      ${humanIntervention}
      ${outbound}
      <button class="turn-evidence-link" type="button" data-turn-open="${esc(turn.id)}">查看本轮证据</button>
    </div>
  </article>`;
}

function drawTurnLinks(turns) {
  const svg = $("#links");
  svg.querySelectorAll("path.route-path, text").forEach(node => node.remove());
  const boardBox = $("#laneBoard").getBoundingClientRect();
  const headHeight = document.querySelector(".lane-heads").offsetHeight;
  svg.setAttribute("viewBox", `0 0 ${boardBox.width} ${Math.max(1, boardBox.height - headHeight)}`);

  for (const link of CaseTrace.routeLinks(turns)) {
    const source = document.getElementById(`turn-${link.sourceTurnId}`);
    const target = document.getElementById(`turn-${link.targetTurnId}`);
    drawConnector(source, target, {
      className: link.kind,
      label: link.kind === "repair" ? "打回" : "系统路由",
    });
  }
}

function drawConnector(source, target, { className, label }) {
  if (!source || !target) return;
  const svg = $("#links");
  const boardBox = $("#laneBoard").getBoundingClientRect();
  const headHeight = document.querySelector(".lane-heads").offsetHeight;
  const from = source.getBoundingClientRect();
  const to = target.getBoundingClientRect();
  const x1 = from.left + from.width / 2 - boardBox.left;
  const y1 = from.bottom - boardBox.top - headHeight;
  const x2 = to.left + to.width / 2 - boardBox.left;
  const y2 = to.top - boardBox.top - headHeight;
  const midY = y1 + Math.max(14, (y2 - y1) / 2);
  const path = document.createElementNS("http://www.w3.org/2000/svg", "path");
  path.setAttribute("class", `route-path ${className || ""}`);
  path.setAttribute("d", `M ${x1} ${y1} L ${x1} ${midY} L ${x2} ${midY} L ${x2} ${y2 - 5}`);
  svg.appendChild(path);
  const text = document.createElementNS("http://www.w3.org/2000/svg", "text");
  text.setAttribute("x", String((x1 + x2) / 2));
  text.setAttribute("y", String(midY - 5));
  text.setAttribute("text-anchor", "middle");
  text.textContent = label;
  svg.appendChild(text);
}

function turnActionTitle(turn) {
  return { supervisor: "总控判断与路由", generator: "歌词生成或定点返修", reviewer: "独立审核" }[turn.role] || "Agent 调用";
}

function summarizeTurn(turn) {
  const text = turn.error || turn.finalOutput || turn.stream || turn.partial || "尚未记录结论";
  return text.length > 92 ? `${text.slice(0, 92)}…` : text;
}

function shortSession(sessionId) {
  if (!sessionId) return "Session 待建立";
  return sessionId.length > 34 ? `…${sessionId.slice(-32)}` : sessionId;
}

function openTurnDrawer(turnId, trigger = null, { updateUrl = true } = {}) {
  const turn = state.turns.find(item => item.id === turnId);
  if (!turn) return;
  state.drawerTriggerTurnId = trigger?.dataset.turnOpen || turnId;
  renderTurnDrawer(turn);
  const drawer = $("#turnDrawer");
  drawer.hidden = false;
  drawer.querySelector("button").focus();
  if (updateUrl) {
    const href = Navigation.withCaseQuery(state.route, { turnId });
    history.replaceState(history.state, "", href);
    state.route = Navigation.parse(location.pathname, location.search);
  }
}

function refreshOpenTurnDrawer() {
  const drawer = $("#turnDrawer");
  if (!drawer || drawer.hidden) return;
  const turnId = state.route?.turnId || state.drawerTriggerTurnId;
  const turn = state.turns.find(item => item.id === turnId);
  if (turn) renderTurnDrawer(turn, { preserveState: true });
}

function closeTurnDrawer({ updateUrl = true, restoreFocus = true } = {}) {
  const drawer = $("#turnDrawer");
  const triggerTurnId = state.drawerTriggerTurnId;
  const wasOpen = Boolean(drawer && !drawer.hidden);
  if (drawer && wasOpen) {
    drawer.hidden = true;
    drawer.replaceChildren();
  }
  if (restoreFocus && wasOpen) {
    const trigger = [...document.querySelectorAll("[data-turn-open]")]
      .find(button => button.dataset.turnOpen === triggerTurnId);
    const fallback = $("#caseTaskTitle") || $("#laneBoard");
    (trigger || fallback)?.focus?.();
  }
  state.drawerTriggerTurnId = null;
  if (!wasOpen) return;
  if (updateUrl && state.route?.name === "case") {
    const href = Navigation.withCaseQuery(state.route, { turnId: null });
    history.replaceState(history.state, "", href);
    state.route = Navigation.parse(location.pathname, location.search);
  }
}

function handleDrawerKeydown(event) {
  const drawer = $("#turnDrawer");
  if (!drawer || drawer.hidden) return;
  if (event.key === "Escape") {
    event.preventDefault();
    closeTurnDrawer();
    return;
  }
  if (event.key !== "Tab") return;
  const focusable = [...drawer.querySelectorAll(
    'button:not([disabled]), [href], input:not([disabled]), select:not([disabled]), '
      + 'textarea:not([disabled]), details > summary, [tabindex]:not([tabindex="-1"])',
  )];
  if (!focusable.length) {
    event.preventDefault();
    drawer.focus();
    return;
  }
  const first = focusable[0];
  const last = focusable[focusable.length - 1];
  if (event.shiftKey && document.activeElement === first) {
    event.preventDefault();
    last.focus();
  } else if (!event.shiftKey && document.activeElement === last) {
    event.preventDefault();
    first.focus();
  }
}

function renderTurnDrawer(turn, { preserveState = false } = {}) {
  const drawer = $("#turnDrawer");
  const previousScrollTop = preserveState ? drawer.scrollTop : 0;
  const previousThinkingOpen = preserveState
    ? Boolean(drawer.querySelector(".thinking-details")?.open)
    : false;
  const activeElement = document.activeElement;
  const activeControl = preserveState && activeElement === drawer.querySelector('[data-drawer-control="close"]')
    ? "close"
    : preserveState && activeElement === drawer.querySelector('[data-drawer-control="thinking"]')
      ? "thinking"
      : null;
  const evidence = CaseTrace.evidence(turn);
  const route = turn.inbound || turn.outbound || null;
  const normalized = evidence.normalized === null ? "未记录" : JSON.stringify(evidence.normalized, null, 2);
  drawer.innerHTML = `<header class="drawer-head"><div><p class="technical-meta">${esc(turn.id)} · EVENT #${esc(turn.firstEventId)}</p><h2 id="turnDrawerTitle">${esc(roleNames[turn.role] || turn.role)} Agent · 第 ${esc(state.turns.indexOf(turn) + 1)} 轮</h2></div><button type="button" data-drawer-control="close" aria-label="关闭本轮证据">关闭</button></header>
    ${renderEvidenceSection("实际业务输入", evidence.businessInput)}
    ${renderEvidenceSection("脱敏后的实际模型输入", evidence.modelInput, "technical-meta")}
    <section class="evidence-section"><header><b>实时思考流</b><span>默认折叠</span></header><details class="evidence-surface thinking-control thinking-details"><summary class="thinking-control" data-drawer-control="thinking">展开实时思考片段</summary><pre>${esc(evidence.thinking)}</pre></details></section>
    ${renderEvidenceSection("最终输出", evidence.finalOutput)}
    ${renderEvidenceSection("Middleware 归一化结果", normalized, "technical-meta")}
    <section class="evidence-section"><header><b>路由与运行元数据</b></header><div class="evidence-surface technical-meta"><p>入站：${esc(turn.inbound ? `${turn.inbound.source || "未记录"} → ${turn.role}` : "未记录")}</p><p>出站：${esc(turn.outbound ? `${turn.role} → ${turn.outbound.target || "未记录"}` : "未记录")}</p><p>route：${esc(route?.kind || "未记录")} · Session：${esc(turn.sessionId || "未记录")}</p><p>content_version：v${esc(turn.version)} · 状态：${esc(turn.status)}</p><p>模型：${esc(turn.model || "未记录")} · Skill：${esc(turn.skill || "未记录")}</p></div></section>`;
  const details = drawer.querySelector(".thinking-details");
  if (details) details.open = previousThinkingOpen;
  drawer.querySelector("button").onclick = () => closeTurnDrawer();
  const replacementControl = activeControl
    ? drawer.querySelector(`[data-drawer-control="${activeControl}"]`)
    : null;
  if (replacementControl) {
    try {
      replacementControl.focus({ preventScroll: true });
    } catch {
      replacementControl.focus();
    }
  }
  drawer.scrollTop = previousScrollTop;
}

function renderEvidenceSection(title, value, extraClass = "") {
  return `<section class="evidence-section"><header><b>${esc(title)}</b></header><pre class="evidence-surface ${extraClass}">${esc(value)}</pre></section>`;
}

function renderCaseInfo(info) {
  renderDefinitionList($("#caseInputSummary"), safeBusinessInputs(info.inputs));
  renderDefinitionList($("#caseRuntimeSnapshot"), {
    template: `${info.template_id || "未记录"}/${info.template_version || "未记录"}`,
    template_digest: info.template_digest || "未记录",
    runtime_contract_digest: info.platform_runtime_contract_digest || "未记录",
    created_or_updated: info.updated_at || "未记录",
  }, { technical: true });
  renderAgentSnapshots(info.agent_config, info.agent_config_source);
  renderSessionHistory($("#caseSessionHistory"), reviewerSessionsByVersion(state.events));
}

function renderArtifacts(info) {
  const lyrics = info.lyrics || {};
  const versions = Object.keys(lyrics).map(Number).sort((a, b) => a - b);
  const reviewerSessions = reviewerSessionsByVersion(state.events);
  const reviewEvidence = reviewEvidenceByVersion(state.events);
  const finalLyric = typeof info.final_lyric === "string" ? info.final_lyric : "";
  $("#finalDeliveryLyric").textContent = finalLyric || "尚无最终交付歌词";
  $("#copyFinalLyricBtn").disabled = !finalLyric;
  $("#exportFinalLyricBtn").disabled = !finalLyric;
  $("#artifactActionStatus").textContent = finalLyric ? "最终歌词已可复制或导出 UTF-8 文本。" : "最终歌词尚未交付，复制和导出不可用。";
  $("#lyricVersionTimeline").innerHTML = versions.map(version => (
    `<button type="button" data-v="${version}"><b>v${version}</b><small>${esc(reviewEvidence.get(version)?.createdAt || "版本时间未记录")}</small><small>${esc(reviewerSessions.get(version)?.map(item => item.sessionId).join(" · ") || "审核 Session 未记录")}</small><small>${esc(reviewEvidence.get(version)?.conclusion || "审核结论未记录")}</small></button>`
  )).join("") || "<span>尚无已保存歌词版本。</span>";
  document.querySelectorAll("#lyricVersionTimeline button").forEach(button => {
    button.onclick = () => showVersion(+button.dataset.v);
  });
  const preferred = state.artifactVersion && versions.includes(state.artifactVersion)
    ? state.artifactVersion
    : versions.at(-1);
  if (preferred) showVersion(preferred);
  else {
    $("#lyricVersionBody").textContent = "尚无歌词版本";
    renderDiff(null, null);
  }
  renderSessionHistory($("#reviewSessionHistory"), reviewerSessions);
  renderFrozenLineGate(info);
}

function showVersion(version) {
  state.artifactVersion = version;
  document.querySelectorAll("#lyricVersionTimeline button").forEach(button => {
    button.classList.toggle("active", +button.dataset.v === version);
  });
  $("#lyricVersionBody").textContent = state.lyrics[String(version)] || "未记录该版本的完整歌词。";
  const versions = Object.keys(state.lyrics).map(Number).sort((left, right) => left - right);
  const versionIndex = versions.indexOf(version);
  const previous = versionIndex > 0 ? versions[versionIndex - 1] : null;
  renderDiff(previous ? state.lyrics[String(previous)] : null, state.lyrics[String(version)] || null, previous, version);
}

function lyricLineDiff(before = "", after = "") {
  const lyricLines = value => value.split(/\r?\n/).filter(line => line.trim() !== "");
  const left = lyricLines(before);
  const right = lyricLines(after);
  const length = Math.max(left.length, right.length);
  return Array.from({ length }, (_, index) => ({
    line: index + 1,
    before: left[index] || "",
    after: right[index] || "",
    changed: left[index] !== right[index],
  }));
}

function renderDiff(before, after, beforeVersion = null, afterVersion = null) {
  const target = $("#lyricLineDiff");
  if (typeof before !== "string" || typeof after !== "string" || !beforeVersion || !afterVersion) {
    target.className = "diff empty";
    target.textContent = "尚未记录相邻歌词版本，无法展示行级差异。";
    return;
  }
  target.className = "diff";
  target.innerHTML = lyricLineDiff(before, after).map(item => (
    item.changed
      ? `<div class="diff-row changed"><b>第 ${item.line} 行</b><span><em>修改前</em><del>${esc(item.before || "（空行）")}</del></span><span><em>修改后</em><ins>${esc(item.after || "（空行）")}</ins></span></div>`
      : `<div class="diff-row frozen"><b>第 ${item.line} 行</b><span class="frozen-label">逐字冻结</span><span>${esc(item.after)}</span></div>`
  )).join("");
}

function reviewerSessionsByVersion(events) {
  const eventsByTurn = new Map();
  for (const event of events) {
    if (!event.turn_id) continue;
    const list = eventsByTurn.get(event.turn_id) || [];
    list.push(event);
    eventsByTurn.set(event.turn_id, list);
  }
  const sessions = new Map();
  for (const [eventIndex, event] of events.entries()) {
    if (event.event_type !== "turn_started" || event.payload?.role !== "reviewer") continue;
    const related = eventsByTurn.get(event.turn_id) || [];
    const versionEvent = related.find(item => Number.isInteger(item.content_version));
    const version = versionEvent?.content_version;
    if (!Number.isInteger(version)) continue;
    const entries = sessions.get(version) || [];
    entries.push({
      sessionId: event.payload?.session_id || "未记录",
      createdAt: event.created_at || "未记录",
      turnId: event.turn_id,
      eventId: Number.isInteger(event.event_id) ? event.event_id : eventIndex,
      eventIndex,
    });
    sessions.set(version, entries);
  }
  for (const entries of sessions.values()) {
    entries.sort((left, right) => (
      String(left.createdAt).localeCompare(String(right.createdAt))
      || left.eventId - right.eventId
      || left.eventIndex - right.eventIndex
    ));
  }
  return sessions;
}

function reviewEvidenceByVersion(events) {
  const evidence = new Map();
  for (const event of events || []) {
    const payload = event.payload || {};
    if (event.event_type === "lyric_version") {
      const version = Number(payload.version || event.content_version || 0);
      if (!version) continue;
      evidence.set(version, {
        createdAt: event.created_at || "未记录",
        conclusion: payload.validation?.pass === false ? "代码硬门打回" : "待审核",
      });
    } else if (event.event_type === "review_completed") {
      const version = Number(payload.version || event.content_version || 0);
      if (!version) continue;
      const decision = payload.decision === "APPROVE" ? "审核通过" : payload.decision === "REPAIR" ? "审核打回" : "审核结论未记录";
      evidence.set(version, {
        createdAt: event.created_at || evidence.get(version)?.createdAt || "未记录",
        conclusion: payload.scope ? `${decision} · ${payload.scope}` : decision,
      });
    }
  }
  return evidence;
}

function renderSessionHistory(target, sessions) {
  if (!sessions.size) {
    target.textContent = "Journal 中未记录 reviewer turn_started，无法伪造审核 Session。";
    return;
  }
  target.innerHTML = [...sessions.entries()].sort(([left], [right]) => left - right).flatMap(([version, entries]) => (
    entries.map(item => `<article class="session-record"><b>v${esc(version)}</b><span class="technical-meta">${esc(item.sessionId)}</span><span>${esc(item.createdAt)}</span></article>`)
  )).join("");
}

function renderFrozenLineGate(info) {
  const target = $("#frozenLineGate");
  const review = info.review;
  const gate = info.template_gate;
  const repairScope = info.hard_validation?.repair_scope;
  if (!review && !gate && !info.hard_validation) {
    target.textContent = "尚未记录定点返修或冻结门禁结果。";
    return;
  }
  const affected = Array.isArray(repairScope?.allowed_lines)
    ? repairScope.allowed_lines
    : (Array.isArray(review?.affected_lines) ? review.affected_lines : []);
  const frozen = Array.isArray(repairScope?.locked_lines)
    ? repairScope.locked_lines
    : (affected.length ? Array.from({ length: 16 }, (_, index) => index + 1).filter(line => !affected.includes(line)) : []);
  const failures = Object.entries(info.hard_validation?.checks || {}).filter(([, passed]) => !passed).map(([name]) => checkName(name));
  const scopeResult = repairScope
    ? (repairScope.locked_lines_unchanged === true && repairScope.changed_only_allowed === true ? "通过" : "未通过")
    : "未记录";
  target.innerHTML = `<dl class="definition-list"><dt>审核范围</dt><dd>${esc(review?.scope || "未记录")}</dd><dt>允许返修行</dt><dd>${affected.length ? esc(affected.join("、")) : "未记录"}</dd><dt>逐字冻结行</dt><dd>${frozen.length ? esc(frozen.join("、")) : "未记录"}</dd><dt>冻结范围检查</dt><dd>${scopeResult}</dd><dt>模板门禁</dt><dd>${esc(gate?.status || "未记录")} ${gate?.pass === false ? "（未通过）" : gate?.pass === true ? "（通过）" : ""}</dd><dt>代码硬门</dt><dd>${failures.length ? esc(`未通过：${failures.join("、")}`) : info.hard_validation ? "已记录，未见失败检查" : "未记录"}</dd></dl>`;
}

function renderDefinitionList(target, values, { technical = false } = {}) {
  target.innerHTML = renderDefinitionListMarkup(values, { technical });
}

function renderDefinitionListMarkup(values, { technical = false } = {}) {
  const entries = Object.entries(values || {}).filter(([, value]) => value !== undefined && value !== null);
  if (!entries.length) return "<dt>信息</dt><dd>未记录</dd>";
  return entries.map(([key, value]) => `<dt>${esc(key)}</dt><dd${technical ? ' class="technical-meta"' : ""}>${esc(displayValue(value))}</dd>`).join("");
}

function displayValue(value) {
  return typeof value === "string" ? value : JSON.stringify(value);
}

function safeBusinessInputs(inputs) {
  const unsafe = /(?:secret|token|password|authorization|api[_-]?key|prompt|skill|path)/i;
  function redact(value) {
    if (Array.isArray(value)) return value.map(redact);
    if (!value || typeof value !== "object") return value;
    return Object.fromEntries(Object.entries(value)
      .filter(([key]) => !unsafe.test(key))
      .map(([key, nested]) => [key, redact(nested)]));
  }
  return redact(inputs || {});
}

function renderAgentSnapshots(agentConfig, source) {
  const target = $("#caseAgentSnapshots");
  const entries = Object.entries(agentConfig || {});
  if (!entries.length) {
    target.textContent = "Agent 冻结配置未记录。";
    return;
  }
  target.innerHTML = `<p>创建来源：${esc(source || "未记录")}（只读）</p><div class="agent-snapshot-list">${entries.map(([role, config]) => `<article><b>${esc(roleNames[role] || role)}</b><span class="technical-meta">${esc(config?.model || "未记录")}</span><span>Thinking：${esc(config?.thinking || "未记录")}</span></article>`).join("")}</div>`;
}

function finalLyric() {
  return typeof state.caseInfo?.final_lyric === "string" ? state.caseInfo.final_lyric : "";
}

function setArtifactActionStatus(message) {
  $("#artifactActionStatus").textContent = message;
}

async function copyFinalLyric() {
  const lyric = finalLyric();
  if (!lyric) {
    setArtifactActionStatus("最终歌词尚未交付，无法复制。");
    return;
  }
  try {
    await navigator.clipboard.writeText(lyric);
    setArtifactActionStatus("已复制完整最终歌词。");
  } catch (error) {
    setArtifactActionStatus("复制失败，请检查浏览器剪贴板权限。");
  }
}

function exportFinalLyric() {
  const lyric = finalLyric();
  if (!lyric) {
    setArtifactActionStatus("最终歌词尚未交付，无法导出。");
    return;
  }
  const title = safeFilename(state.caseInfo?.task_title || "歌词任务");
  const caseId = safeFilename(state.caseInfo?.case_id || "case");
  const blob = new Blob([lyric], { type: "text/plain;charset=utf-8" });
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = `${title}-${caseId}-final.txt`;
  link.hidden = true;
  document.body.append(link);
  link.click();
  link.remove();
  URL.revokeObjectURL(url);
  setArtifactActionStatus("已导出 UTF-8 最终歌词文本。");
}

function safeFilename(value) {
  return String(value).replace(/[\\/:*?"<>|\u0000-\u001f]+/g, "-").replace(/\s+/g, " ").trim().slice(0, 80) || "歌词任务";
}

boot().catch(error => {
  setRuntimeStatus("error", `启动错误：${error.message}`);
});
