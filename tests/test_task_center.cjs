const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const TaskCenter = require("../static/task-center.js");

const root = path.join(__dirname, "..");
const html = fs.readFileSync(path.join(root, "static", "index.html"), "utf8");
const app = fs.readFileSync(path.join(root, "static", "app.js"), "utf8");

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

test("pagination clamps an empty or out-of-range request predictably", () => {
  assert.deepEqual(TaskCenter.paginate([], 99, 20), {
    items: [],
    page: 1,
    pageCount: 1,
    total: 0,
  });
});

test("task page is Case-grain table backed only by the Case summary endpoint", () => {
  assert.match(html, /id="taskStats" class="task-stats" aria-label="任务状态统计"/);
  assert.match(html, /id="taskFilters" class="task-filters" role="search"/);
  assert.match(html, /id="taskTableBody"/);
  assert.match(html, /id="taskPagination" class="pagination" aria-label="生产任务分页"/);
  assert.doesNotMatch(html, /task-rounds|recentList|task-rail/);
  assert.match(app, /TaskCenter\.paginate\(TaskCenter\.apply\(/);
  assert.match(app, /api\("\/api\/cases"\)/);
  assert.doesNotMatch(app, /item\.rounds/);
});
