from __future__ import annotations

import importlib
import unittest


VALID_SCHEMA = {
    "$schema": "https://json-schema.org/draft/2020-12/schema",
    "type": "object",
    "additionalProperties": False,
    "properties": {
        "reference_lyrics": {
            "type": "string",
            "minLength": 1,
            "maxLength": 20000,
        },
        "golden_line": {
            "type": "string",
            "maxLength": 200,
        },
        "imagery": {
            "type": "array",
            "items": {"type": "string", "maxLength": 200},
            "maxItems": 32,
        },
        "avoid_terms": {
            "type": "array",
            "items": {"type": "string", "maxLength": 100},
            "maxItems": 64,
        },
        "rhyme": {
            "type": "string",
            "maxLength": 100,
        },
    },
    "required": ["reference_lyrics"],
}


def load_template_schema(testcase: unittest.TestCase):
    try:
        return importlib.import_module("app.template_schema")
    except ModuleNotFoundError:
        testcase.fail("app.template_schema 尚未实现")


class TemplateSchemaTests(unittest.TestCase):
    def test_normalization_revalidates_and_maps_missing_golden_only_after_schema(self):
        module = load_template_schema(self)
        schema = module.RestrictedTemplateSchema.from_dict(VALID_SCHEMA)

        normalized = schema.normalize(
            {
                "reference_lyrics": "  山路遇见晚风  ",
                "golden_line": "   ",
                "imagery": [" 月光 ", "", "月光", "溪水"],
                "avoid_terms": ["俗套", " 俗套 ", "空话"],
                "rhyme": " ang ",
            }
        )

        self.assertEqual(
            normalized.schema_values,
            {
                "reference_lyrics": "山路遇见晚风",
                "imagery": ["月光", "溪水"],
                "avoid_terms": ["俗套", "空话"],
                "rhyme": "ang",
            },
        )
        self.assertIsNone(normalized.golden_line)

    def test_restricted_schema_rejects_refs_patterns_and_extra_input(self):
        module = load_template_schema(self)
        for forbidden in (
            {"$ref": "#/$defs/text"},
            {"type": "string", "pattern": ".*"},
            {"type": "string", "format": "uri"},
        ):
            bad = {**VALID_SCHEMA, "properties": {**VALID_SCHEMA["properties"], "bad": forbidden}}
            with self.subTest(forbidden=forbidden):
                with self.assertRaises(module.TemplateSchemaError):
                    module.RestrictedTemplateSchema.from_dict(bad)

        schema = module.RestrictedTemplateSchema.from_dict(VALID_SCHEMA)
        with self.assertRaises(module.TemplateInputError):
            schema.normalize({"reference_lyrics": "有效物料", "unknown": "不可静默接受"})

    def test_required_and_post_normalization_length_fail_closed(self):
        module = load_template_schema(self)
        schema = module.RestrictedTemplateSchema.from_dict(VALID_SCHEMA)

        with self.assertRaises(module.TemplateInputError):
            schema.normalize({})
        with self.assertRaises(module.TemplateInputError):
            schema.normalize({"reference_lyrics": "   "})
        with self.assertRaises(module.TemplateInputError):
            schema.normalize({"reference_lyrics": "有效物料", "imagery": "月光"})


if __name__ == "__main__":
    unittest.main()
