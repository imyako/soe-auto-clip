from __future__ import annotations

import unittest

from soe_skills import SKILL_NAMES, list_skills, load_skill, skill_context


class SkillLibraryTests(unittest.TestCase):
    def test_all_expected_skills_load(self):
        self.assertGreaterEqual(len(SKILL_NAMES), 10)
        for name in SKILL_NAMES:
            with self.subTest(name=name):
                self.assertTrue(load_skill(name).startswith('# SOE Skill:'))

    def test_skill_context_only_includes_requested_guidance(self):
        context = skill_context(['captions', 'metadata-packager'], max_chars=2000)
        self.assertIn('Caption Designer', context)
        self.assertIn('Metadata Packager', context)
        self.assertNotIn('Discovery Scout', context)
        self.assertLessEqual(len(context), 2000)

    def test_unknown_skill_is_rejected(self):
        with self.assertRaises(ValueError):
            load_skill('not-a-real-skill')

    def test_skill_catalog_is_readable(self):
        catalog = list_skills()
        self.assertEqual(len(catalog), len(SKILL_NAMES))
        self.assertTrue(all(item['path'].startswith('skills/') for item in catalog))


if __name__ == '__main__':
    unittest.main()