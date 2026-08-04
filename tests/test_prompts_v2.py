"""Tests for the Agent Loop v2 additions to app/prompts.py.

Covers the additive progressive-disclosure prompt builders:
- skill_catalog_prompt numbered catalog disclosure
- supervisor_v2_system_prompt / generator_v2_system_prompt / reviewer_v2_system_prompt
- the invariant that v2 system prompts embed ONLY the catalog, never Skill body text
"""

from __future__ import annotations

import unittest

from app.contracts import PROPOSAL_TOOL_NAME
from app.prompts import (
    generator_v2_system_prompt,
    reviewer_v2_system_prompt,
    skill_catalog_prompt,
    supervisor_v2_system_prompt,
)


SKILLS = [
    {
        "name": "shan-song-analysis-generate",
        "description": "对标分析",
        "use_when": "初次生成",
        "order_index": 1,
    },
    {
        "name": "shan-song-event",
        "description": "事件构建",
        "use_when": "初次生成或 Event 重建",
        "order_index": 2,
    },
    {
        "name": "shan-song-compose",
        "description": "歌词生成",
        "use_when": "初次生成或任何影响完整歌词的上游重建",
        "order_index": 3,
    },
]

# A full Skill body that must NEVER be inlined into a system prompt; only the
# catalog (name/description/use_when) may be disclosed.
SKILL_BODY = (
    "这是 Skill 的完整正文，包含逐步工作流与内部组件，绝不应出现在 system prompt 中。"
)


class SkillCatalogPromptTests(unittest.TestCase):
    def test_generates_numbered_list_with_names_and_descriptions(self):
        catalog = skill_catalog_prompt(SKILLS)
        self.assertIn("1. **shan-song-analysis-generate**", catalog)
        self.assertIn("2. **shan-song-event**", catalog)
        self.assertIn("3. **shan-song-compose**", catalog)
        self.assertIn("对标分析", catalog)
        self.assertIn("事件构建", catalog)
        self.assertIn("歌词生成", catalog)

    def test_includes_use_when_suffix(self):
        catalog = skill_catalog_prompt(SKILLS)
        self.assertIn("初次生成时使用。", catalog)
        self.assertIn("初次生成或 Event 重建时使用。", catalog)

    def test_orders_by_order_index(self):
        shuffled = [SKILLS[2], SKILLS[0], SKILLS[1]]
        catalog = skill_catalog_prompt(shuffled)
        analysis = catalog.index("shan-song-analysis-generate")
        event = catalog.index("shan-song-event")
        compose = catalog.index("shan-song-compose")
        self.assertLess(analysis, event)
        self.assertLess(event, compose)

    def test_has_header_disclosure_notice(self):
        catalog = skill_catalog_prompt(SKILLS)
        self.assertIn("## 可用 Skill 目录", catalog)
        self.assertIn("不要一次性加载所有 Skill", catalog)

    def test_does_not_inline_skill_body(self):
        catalog = skill_catalog_prompt(SKILLS)
        self.assertNotIn(SKILL_BODY, catalog)


class SupervisorV2PromptTests(unittest.TestCase):
    def setUp(self):
        self.catalog = skill_catalog_prompt(SKILLS)
        self.prompt = supervisor_v2_system_prompt(self.catalog)

    def test_includes_propose_supervisor_action(self):
        self.assertIn(PROPOSAL_TOOL_NAME, self.prompt)
        self.assertIn("propose_supervisor_action", self.prompt)

    def test_names_sole_adjudicator_role(self):
        self.assertIn("唯一的业务语义裁决者", self.prompt)

    def test_states_tool_is_terminating(self):
        self.assertIn("终结性", self.prompt)

    def test_includes_skill_catalog(self):
        self.assertIn(self.catalog, self.prompt)

    def test_does_not_inline_skill_body(self):
        self.assertNotIn(SKILL_BODY, self.prompt)


class GeneratorV2PromptTests(unittest.TestCase):
    def setUp(self):
        self.catalog = skill_catalog_prompt(SKILLS)
        self.prompt = generator_v2_system_prompt(self.catalog)

    def test_includes_submit_lyric_candidate(self):
        self.assertIn("submit_lyric_candidate", self.prompt)

    def test_lists_available_tools(self):
        for tool in ("read", "save_stage_artifact", "read_stage_artifact"):
            self.assertIn(tool, self.prompt)

    def test_mentions_progressive_loading(self):
        self.assertIn("渐进式 Skill 加载", self.prompt)

    def test_includes_skill_catalog(self):
        self.assertIn(self.catalog, self.prompt)

    def test_does_not_inline_skill_body(self):
        self.assertNotIn(SKILL_BODY, self.prompt)


class ReviewerV2PromptTests(unittest.TestCase):
    def setUp(self):
        self.catalog = skill_catalog_prompt(SKILLS)
        self.prompt = reviewer_v2_system_prompt(self.catalog)

    def test_mentions_cold_review(self):
        self.assertIn("冷审", self.prompt)

    def test_cold_review_means_new_session_per_version(self):
        self.assertIn("全新会话", self.prompt)

    def test_lists_available_tools(self):
        for tool in ("read", "save_stage_artifact", "read_stage_artifact"):
            self.assertIn(tool, self.prompt)

    def test_includes_skill_catalog(self):
        self.assertIn(self.catalog, self.prompt)

    def test_does_not_inline_skill_body(self):
        self.assertNotIn(SKILL_BODY, self.prompt)


class AllV2PromptsIncludeCatalogTests(unittest.TestCase):
    def test_all_prompts_embed_catalog_when_provided(self):
        catalog = skill_catalog_prompt(SKILLS)
        for prompt in (
            supervisor_v2_system_prompt(catalog),
            generator_v2_system_prompt(catalog),
            reviewer_v2_system_prompt(catalog),
        ):
            self.assertIn(catalog, prompt)
            self.assertNotIn(SKILL_BODY, prompt)


if __name__ == "__main__":
    unittest.main()
