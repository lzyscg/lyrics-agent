const test = require("node:test");
const assert = require("node:assert/strict");
const Navigation = require("../static/navigation.js");

test("parses every approved page route", () => {
  assert.deepEqual(Navigation.parse("/tasks", ""), {
    name: "tasks",
    query: { q: "", status: "", template: "", sort: "attention", page: 1 },
  });
  assert.deepEqual(Navigation.parse("/tasks/new", ""), {
    name: "task-new",
    query: { template: "", version: "" },
  });
  assert.deepEqual(
    Navigation.parse("/tasks/new", "?template=mountain-song&version=v2"),
    { name: "task-new", query: { template: "mountain-song", version: "v2" } },
  );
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
    Navigation.parse("/templates/mountain-song", "?tab=skills&version=v2"),
    {
      name: "template",
      templateId: "mountain-song",
      query: { tab: "skills", version: "v2" },
    },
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
  assert.equal(
    Navigation.href({
      name: "task-new",
      query: { template: "mountain-song", version: "v2" },
    }),
    "/tasks/new?template=mountain-song&version=v2",
  );
});

test("returns a local not-found route for malformed and unknown paths", () => {
  assert.deepEqual(Navigation.parse("/unknown", ""), { name: "not-found" });
  assert.deepEqual(Navigation.parse("/cases/%E0%A4%A", ""), { name: "not-found" });
  assert.deepEqual(Navigation.parse("/templates/%E0%A4%A", ""), { name: "not-found" });
  assert.deepEqual(Navigation.parse("/tasks", "?page=0&sort="), {
    name: "tasks",
    query: { q: "", status: "", template: "", sort: "attention", page: 1 },
  });
  assert.deepEqual(Navigation.parse("/cases/case-1", "?tab=invalid"), {
    name: "case", caseId: "case-1", tab: "process", turnId: null,
  });
});

test("round-trips encoded Case and template IDs", () => {
  const caseRoute = { name: "case", caseId: "case/山歌", tab: "info", turnId: null };
  const templateRoute = {
    name: "template",
    templateId: "山歌/v1",
    query: { tab: "acceptance", version: "v1" },
  };
  const caseHref = Navigation.href(caseRoute);
  const templateHref = Navigation.href(templateRoute);
  assert.equal(caseHref, "/cases/case%2F%E5%B1%B1%E6%AD%8C?tab=info");
  assert.equal(templateHref, "/templates/%E5%B1%B1%E6%AD%8C%2Fv1?tab=acceptance&version=v1");
  assert.deepEqual(Navigation.parse("/cases/case%2F%E5%B1%B1%E6%AD%8C", "?tab=info"), caseRoute);
  assert.deepEqual(Navigation.parse("/templates/%E5%B1%B1%E6%AD%8C%2Fv1", "?tab=acceptance&version=v1"), templateRoute);
});
