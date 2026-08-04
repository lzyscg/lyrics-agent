(function exposeTaskCenter(root, factory) {
  const api = factory();
  if (typeof module === "object" && module.exports) {
    module.exports = api;
  } else {
    root.TaskCenter = api;
  }
})(typeof globalThis === "object" ? globalThis : this, function createTaskCenter() {
  const ATTENTION = new Map([
    ["waiting_human", 0],
    ["quarantined", 1],
    ["failed", 1],
    ["orphaned", 1],
    ["delivered", 2],
    ["evaluation_complete", 2],
    ["cancelled", 3],
    ["running", 4],
    ["created", 5],
  ]);

  function counts(cases) {
    return (cases || []).reduce((total, item) => {
      if (["running", "created"].includes(item.status)) total.running += 1;
      if (item.status === "waiting_human") total.attention += 1;
      if (["delivered", "evaluation_complete"].includes(item.status)) total.delivered += 1;
      if (["quarantined", "failed", "orphaned", "cancelled"].includes(item.status)) total.failed += 1;
      return total;
    }, { running: 0, attention: 0, delivered: 0, failed: 0 });
  }

  function apply(cases, query = {}) {
    const needle = String(query.q || "").trim().toLocaleLowerCase("zh-CN");
    return (cases || [])
      .map((item, index) => ({ item, index }))
      .filter(({ item }) => !needle || `${item.task_title} ${item.case_id}`
        .toLocaleLowerCase("zh-CN").includes(needle))
      .filter(({ item }) => !query.status || item.status === query.status)
      .filter(({ item }) => !query.template || item.template_id === query.template)
      .sort((left, right) => {
        const updatedOrder = String(right.item.updated_at || "")
          .localeCompare(String(left.item.updated_at || ""));
        if (query.sort === "updated") return updatedOrder || left.index - right.index;
        const priority = (ATTENTION.get(left.item.status) ?? 9) - (ATTENTION.get(right.item.status) ?? 9);
        return priority || updatedOrder || left.index - right.index;
      })
      .map(({ item }) => item);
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

  return { counts, apply, paginate };
});
