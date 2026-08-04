(function exposeTemplateComposer(root, factory) {
  const api = factory();
  if (typeof module === "object" && module.exports) {
    module.exports = api;
  } else {
    root.TemplateComposer = api;
  }
})(typeof globalThis === "object" ? globalThis : this, function createTemplateComposer() {
  function fieldDescriptors(schema) {
    const required = new Set(schema?.required || []);
    return Object.entries(schema?.properties || {}).map(([name, property]) => {
      const title = property.title || name;
      if (property.type === "string") {
        return {
          name,
          title,
          required: required.has(name),
          control: property.maxLength > 500 ? "textarea" : "text",
          maxLength: property.maxLength,
          maxItems: undefined,
        };
      }
      if (property.type === "array" && property.items?.type === "string") {
        return {
          name,
          title,
          required: required.has(name),
          control: "tags",
          maxLength: undefined,
          maxItems: property.maxItems,
        };
      }
      throw new Error(`不支持的模板字段：${name}`);
    });
  }

  function normalizeTags(raw, maxItems) {
    const seen = new Set();
    const values = String(raw ?? "")
      .split(/[,，\r\n]+/)
      .map(item => item.trim())
      .filter(Boolean)
      .filter(item => {
        if (seen.has(item)) return false;
        seen.add(item);
        return true;
      });
    if (Number.isFinite(maxItems) && values.length > maxItems) {
      throw new Error(`最多 ${maxItems} 项`);
    }
    return values;
  }

  function serializeInputs(schema, rawValues) {
    const descriptors = fieldDescriptors(schema);
    const inputs = {};
    for (const descriptor of descriptors) {
      const raw = rawValues?.[descriptor.name];
      if (descriptor.control === "tags") {
        const tags = normalizeTags(raw, descriptor.maxItems);
        if (tags.length) inputs[descriptor.name] = tags;
        else if (descriptor.required) throw new Error(`${descriptor.title}为必填`);
        continue;
      }
      const value = String(raw ?? "").trim();
      if (value) inputs[descriptor.name] = value;
      else if (descriptor.required) throw new Error(`${descriptor.title}为必填`);
    }
    return inputs;
  }

  function templateCasePayload({
    templateId,
    templateVersion,
    schema,
    rawValues,
    maxRepairs,
    agentConfig,
  }) {
    return {
      template_id: templateId,
      template_version: templateVersion,
      inputs: serializeInputs(schema, rawValues),
      max_repairs: maxRepairs,
      agent_config: agentConfig,
    };
  }

  return { fieldDescriptors, normalizeTags, serializeInputs, templateCasePayload };
});
