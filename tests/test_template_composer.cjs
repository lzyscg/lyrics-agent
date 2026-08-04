const test = require("node:test");
const assert = require("node:assert/strict");
const Composer = require("../static/template-composer.js");

const schema = {
  required: ["reference_lyrics"],
  properties: {
    reference_lyrics: { type: "string", title: "对标歌词", maxLength: 65536 },
    golden_line: { type: "string", title: "金句", maxLength: 200 },
    imagery: { type: "array", title: "意象", maxItems: 3, items: { type: "string" } },
    avoid_terms: { type: "array", title: "规避词", maxItems: 3, items: { type: "string" } },
    rhyme: { type: "string", title: "韵脚", maxLength: 100 },
  },
};

test("schema descriptors map long strings and arrays to composer controls", () => {
  assert.deepEqual(Composer.fieldDescriptors(schema).map(item => [item.name, item.control, item.required]), [
    ["reference_lyrics", "textarea", true],
    ["golden_line", "text", false],
    ["imagery", "tags", false],
    ["avoid_terms", "tags", false],
    ["rhyme", "text", false],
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

test("confirmation payload keeps the exact template and three Agent snapshot", () => {
  const payload = Composer.templateCasePayload({
    templateId: "mountain-song",
    templateVersion: "v1",
    schema,
    rawValues: {
      reference_lyrics: "参考素材",
      golden_line: "",
      imagery: "月光",
      avoid_terms: "俗套",
      rhyme: "ang",
    },
    maxRepairs: 3,
    agentConfig: {
      supervisor: { model: "deepseek/a", thinking: "medium" },
      generator: { model: "deepseek/b", thinking: "high" },
      reviewer: { model: "deepseek/c", thinking: "high" },
    },
  });
  assert.equal(payload.template_id, "mountain-song");
  assert.equal(payload.template_version, "v1");
  assert.deepEqual(payload.inputs, {
    reference_lyrics: "参考素材",
    imagery: ["月光"],
    avoid_terms: ["俗套"],
    rhyme: "ang",
  });
  assert.deepEqual(Object.keys(payload.agent_config), ["supervisor", "generator", "reviewer"]);
  assert.deepEqual(payload.agent_config, {
    supervisor: { model: "deepseek/a", thinking: "medium" },
    generator: { model: "deepseek/b", thinking: "high" },
    reviewer: { model: "deepseek/c", thinking: "high" },
  });
});
