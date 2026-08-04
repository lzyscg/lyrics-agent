(function exposeNavigation(root, factory) {
  const api = factory();
  if (typeof module === "object" && module.exports) {
    module.exports = api;
  } else {
    root.Navigation = api;
  }
})(typeof globalThis === "object" ? globalThis : this, function createNavigation() {
  function decodeSegment(segment) {
    try {
      return decodeURIComponent(segment);
    } catch (error) {
      return null;
    }
  }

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
    if (pathname === "/tasks/new") {
      return {
        name: "task-new",
        query: {
          template: params.get("template") || "",
          version: params.get("version") || "",
        },
      };
    }
    const caseMatch = pathname.match(/^\/cases\/([^/]+)$/);
    if (caseMatch) {
      const caseId = decodeSegment(caseMatch[1]);
      if (caseId === null) return { name: "not-found" };
      return {
        name: "case",
        caseId,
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
    const templateMatch = pathname.match(/^\/templates\/([^/]+)$/);
    if (templateMatch) {
      const templateId = decodeSegment(templateMatch[1]);
      if (templateId === null) return { name: "not-found" };
      return {
        name: "template",
        templateId,
        query: {
          tab: ["overview", "inputs", "skills", "acceptance"].includes(params.get("tab"))
            ? params.get("tab")
            : "overview",
          version: params.get("version") || "",
        },
      };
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
    if (route.name === "task-new") {
      const params = new URLSearchParams();
      if (route.query?.template) params.set("template", route.query.template);
      if (route.query?.version) params.set("version", route.query.version);
      return `/tasks/new${params.size ? `?${params}` : ""}`;
    }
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
      const params = new URLSearchParams();
      if (route.query?.tab && route.query.tab !== "overview") params.set("tab", route.query.tab);
      if (route.query?.version) params.set("version", route.query.version);
      return `/templates/${encodeURIComponent(route.templateId)}${params.size ? `?${params}` : ""}`;
    }
    return "/tasks";
  }

  function withCaseQuery(route, patch) {
    return href({ ...route, ...patch, name: "case" });
  }

  return { parse, href, withCaseQuery };
});
