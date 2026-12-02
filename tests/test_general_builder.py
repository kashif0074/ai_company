import json
import re
import unittest
from unittest.mock import patch

from general import assemble, spec
from general.company3 import (
    ceo_requirements,
    frontend_part,
    plan_data,
    plan_outline,
    run_audits,
    split_goal,
)


class GeneralBuilderTests(unittest.TestCase):
    def test_split_goal_preserves_long_lines_and_boundaries(self):
        goal = 'first line\n' + ('x' * 4200) + '\nlast line'

        chunks = split_goal(goal)

        self.assertEqual(''.join(chunks), goal)
        self.assertTrue(all(len(chunk) <= 3200 for chunk in chunks))

    def test_ceo_reads_entire_request_longer_than_old_limit(self):
        goal = ''.join('Requirement %04d: ' % i + ('detail ' * 8) + '\n' for i in range(1200))
        captured_chunks = []

        def fake_ask(prompt):
            match = re.search(r'Client text, part \d+ of \d+:\n(.*)$', prompt, re.S)
            self.assertIsNotNone(match)
            chunk = match.group(1)
            captured_chunks.append(chunk)
            first_line = chunk.strip().splitlines()[0]
            return json.dumps({'requirements': [{'text': first_line, 'scope': 'page'}]})

        with patch('general.company3.ask', side_effect=fake_ask):
            requirements, unavailable = ceo_requirements(goal, lambda *_: None)

        self.assertEqual(''.join(captured_chunks), goal)
        self.assertGreater(len(goal), 24000)
        self.assertGreater(len(requirements), 1)
        self.assertEqual(unavailable, [])
        self.assertIn('Requirement 0000', requirements[0]['text'])

    def test_requirement_normalization_merges_to_limit(self):
        raw = [
            {'text': 'Requirement %03d: ' % i + ('detail ' * 10), 'scope': 'page'}
            for i in range(100)
        ]

        normalized = spec.normalize_requirements(raw)

        self.assertLessEqual(len(normalized), spec.MAX_REQS)
        self.assertGreater(len(normalized), 0)
        self.assertEqual(normalized[0]['id'], 'R1')

    def test_spec_caps_pages_entities_and_endpoints(self):
        raw = {
            'pages': [{'slug': 'page-%d' % i, 'title': 'Page %d' % i} for i in range(15)],
            'entities': [
                {'name': 'entity_%d' % i, 'fields': [{'name': 'value_%d' % i, 'type': 'text'}]}
                for i in range(14)
            ],
            'custom_endpoints': [
                {'method': 'GET', 'path': '/custom-%d' % i} for i in range(7)
            ],
        }

        normalized = spec.normalize_spec(raw)

        self.assertEqual(len(normalized['pages']), 12)
        self.assertEqual(len(normalized['entities']), 12)
        self.assertEqual(len(normalized['custom_endpoints']), 5)

    def test_spec_adds_message_entity_for_multipage_site_without_entities(self):
        normalized = spec.normalize_spec({
            'pages': [
                {'slug': 'index', 'title': 'Home'},
                {'slug': 'contact', 'title': 'Contact'},
            ],
        })

        self.assertEqual([e['name'] for e in normalized['entities']], ['message'])
        self.assertEqual(normalized['pages'][-1]['uses'], ['message'])

    def test_outline_receives_requirement_text_and_options(self):
        requirement = 'Implement the specialized workflow for visitors.'
        prompts = []

        def fake_ask_json(prompt):
            prompts.append(prompt)
            return {'pages': [{'slug': 'index', 'title': 'Home', 'covers': ['R1']}]}

        with patch('general.company3.ask_json', side_effect=fake_ask_json):
            plan_outline('', [{'id': 'R1', 'text': requirement, 'scope': 'page'}], [])

        self.assertIn(requirement, prompts[0])

    def test_data_planning_prompts_with_pages_and_requirements(self):
        prompts = []

        def fake_ask_json(prompt):
            prompts.append(prompt)
            return {'entities': [], 'uses': {}}

        with patch('general.company3.ask_json', side_effect=fake_ask_json):
            plan_data({'pages': [{'slug': 'index', 'title': 'Portfolio', 'purpose': 'Show creative work'}]},
                      [{'id': 'R1', 'text': 'Display selected artwork.', 'scope': 'page'}])

        self.assertIn('Portfolio', prompts[0])
        self.assertIn('Display selected artwork.', prompts[0])

    def test_detect_options_flags(self):
        self.assertFalse(spec.detect_options([], 'No admin panel please.')['admin_enabled'])
        self.assertTrue(spec.detect_options([], 'Include an admin panel to manage articles.')['admin_enabled'])

        static_opts = spec.detect_options([], 'Use localStorage with no database.')
        self.assertTrue(static_opts['static_mode'])
        self.assertFalse(static_opts['admin_enabled'])

        single_opts = spec.detect_options([], 'Build a single HTML file SPA using Tailwind CSS.')
        self.assertTrue(single_opts['single_file'])
        self.assertTrue(single_opts['static_mode'])
        self.assertFalse(single_opts['bootstrap'])

        boot_opts = spec.detect_options([], 'Use Bootstrap 5 for styling.')
        self.assertTrue(boot_opts['bootstrap'])

        count_opts = spec.detect_options([], 'Create exactly five pages.')
        self.assertEqual(count_opts['page_count'], 5)

    def test_frontend_generation_receives_page_context_and_requirements(self):
        project = spec.normalize_spec({
            'title': 'Field Notes',
            'pages': [{'slug': 'index', 'title': 'Journal', 'purpose': 'Explore field notes',
                       'features': ['Filter notes'], 'covers': ['R1']}],
        }, reqs=[{'id': 'R1', 'text': 'Filter notes by habitat.', 'scope': 'page'}])
        prompts = []

        def fake_ask(prompt):
            prompts.append(prompt)
            return '<section><h1>Field notes</h1><p>Browse observations by habitat.</p></section>'

        with patch('general.company3.ask', side_effect=fake_ask):
            fragment = frontend_part(
                project, project['pages'][0], [('R1', 'Filter notes by habitat.')],
                0, 1, [])

        self.assertIn('<h1>Field notes</h1>', fragment)
        self.assertIn('Filter notes by habitat.', prompts[0])
        self.assertIn('Journal', prompts[0])

    def test_run_audits_marks_unverified_requirements_unchecked(self):
        requirement = {'id': 'R1', 'text': 'The page must support the requested workflow.', 'scope': 'page'}
        project = spec.normalize_spec({
            'pages': [{'slug': 'index', 'title': 'Home', 'covers': ['R1']}],
        }, reqs=[requirement])
        parts = {'index': [{'ids': ['R1'], 'html': '<section>Generated content.</section>'}]}

        with patch('general.company3.audit_part', return_value=[]):
            issues, coverage = run_audits(project, parts, {}, lambda *_: None)

        self.assertEqual(issues, [])
        self.assertEqual(coverage[0]['status'], 'unchecked')

    def test_single_file_html_assembly(self):
        project = spec.normalize_spec({
            'title': 'One Page App',
            'pages': [
                {'slug': 'index', 'title': 'Home', 'covers': ['R1']},
                {'slug': 'about', 'title': 'About', 'covers': []},
            ],
        }, goal='Build a single HTML file SPA with Tailwind CSS.', reqs=[
            {'id': 'R1', 'text': 'Show welcome hero.', 'scope': 'page'},
        ])

        html_doc = assemble.single_html(project, {
            'index': '<section><h1>Welcome</h1></section>',
            'about': '<section><h1>About</h1></section>',
        })

        self.assertIn('<!DOCTYPE html>', html_doc)
        self.assertIn('Welcome', html_doc)
        self.assertIn('About', html_doc)


if __name__ == '__main__':
    unittest.main()
