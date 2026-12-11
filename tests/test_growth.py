from __future__ import annotations

import unittest

from soe_growth import build_publish_package, analyze_trends


class GrowthTests(unittest.TestCase):
    def test_metadata_is_bounded_and_evidence_based(self):
        package = build_publish_package(source_title='GTA 6 funny police chase escape', transcript='We need to get away. That was close!', style_tags=['funny','clutch'], source_url='https://example.com/clip', creator='Creator A')
        self.assertLessEqual(len(package['title']), 100)
        self.assertLessEqual(len(package['description']), 5000)
        self.assertLessEqual(len(package['tags']), 15)
        self.assertLessEqual(sum(map(len, package['tags'])) + len(package['tags']) - 1, 500)
        self.assertEqual(len(package['hashtags']), 3)
        self.assertFalse(package['rights_confirmed'])
        self.assertTrue(package['qa']['requires_rights_confirmation'])

    def test_metadata_without_transcript_does_not_invent_a_story(self):
        package = build_publish_package(source_title='GTA 6 gameplay', transcript='')
        self.assertIn('GTA 6 gameplay', package['title'])
        self.assertIn('GTA 6 gameplay', package['description'])

    def test_trend_confidence_uses_creator_diversity_and_sample_size(self):
        items = [{'title':'Funny GTA moment','creator':f'Creator {i}','style_tags':['funny'],'views_per_hour':float(100+i),'url':f'https://example.com/{i}'} for i in range(10)]
        report = analyze_trends(items)
        self.assertEqual(report['topics'][0]['confidence'], 'high')
        self.assertEqual(report['topics'][0]['independent_creators'], 10)

    def test_one_creator_does_not_get_a_high_trend_label(self):
        items = [{'title':'Clutch moment','creator':'same','style_tags':['clutch']} for _ in range(20)]
        self.assertNotEqual(analyze_trends(items)['topics'][0]['confidence'], 'high')


if __name__ == '__main__':
    unittest.main()