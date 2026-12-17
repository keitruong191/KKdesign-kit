from pathlib import Path
import re
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
import kkdesign_install as kit

AGENTS = {'kk-reviewer': 'kk_reviewer', 'kk-designer': 'kk_designer'}
# Plugin agents ignore these fields, and `model` would override the user's
# own subagent model choice; the agents inherit it instead.
FORBIDDEN_FIELDS = {'model', 'hooks', 'mcpServers', 'permissionMode', 'isolation'}


def front_matter(path):
    text = path.read_text(encoding='utf-8')
    match = re.match(r'---\n(.*?)\n---\n\n?(.*)\Z', text, re.S)
    if not match:
        raise AssertionError(f'{path} has no front matter')
    fields = {}
    for line in match.group(1).splitlines():
        key, _, value = line.partition(': ')
        fields[key] = value
    return fields, match.group(2)


def toml_or_skip(test, path):
    try:
        import tomllib
    except ImportError:  # Python < 3.11
        test.skipTest('tomllib needs Python 3.11+')
    with path.open('rb') as stream:
        return tomllib.load(stream)


def anchor(heading):
    return re.sub(r'[^a-z0-9 -]', '', heading.lower()).replace(' ', '-')


class ParallelAgentTests(unittest.TestCase):
    def test_claude_agents_are_valid_plugin_agents(self):
        for name in AGENTS:
            fields, body = front_matter(ROOT / 'agents' / f'{name}.md')
            self.assertEqual(fields['name'], name)
            self.assertTrue(fields['description'].startswith('KKdesign-kit '))
            self.assertFalse(FORBIDDEN_FIELDS & set(fields), name)
            self.assertIn('SKILL_DIR', body)
            self.assertIn('## Return', body)

    def test_reviewer_cannot_use_edit_tools(self):
        fields, _ = front_matter(ROOT / 'agents/kk-reviewer.md')
        disallowed = {tool.strip() for tool in fields['disallowedTools'].split(',')}
        self.assertLessEqual({'Edit', 'Write', 'NotebookEdit'}, disallowed)

    def test_designer_is_limited_to_owned_prototype_files(self):
        _, body = front_matter(ROOT / 'agents/kk-designer.md')
        self.assertIn('Owned files only', body)
        self.assertIn('design/prototypes/<taskId>/', body)
        self.assertIn('parallel Figma work is not supported', body)

    def test_codex_templates_match_the_claude_agents(self):
        for name, codex_name in AGENTS.items():
            fields, body = front_matter(ROOT / 'agents' / f'{name}.md')
            data = toml_or_skip(self, ROOT / 'templates/codex-agents' / f'{codex_name}.toml')
            self.assertEqual(data['name'], codex_name)
            self.assertEqual(data['description'], fields['description'])
            self.assertEqual(data['developer_instructions'], body)
            self.assertFalse({'model', 'sandbox_mode', 'approval_policy', 'mcp_servers'} & set(data))

    def test_parallel_guide_links_resolve(self):
        guide = ROOT / 'references/parallel.md'
        for target in re.findall(r'\]\(([^)]+)\)', guide.read_text(encoding='utf-8')):
            path, _, fragment = target.partition('#')
            resolved = (guide.parent / path).resolve()
            self.assertTrue(resolved.is_file(), target)
            if fragment:
                headings = re.findall(r'^#+ (.+)$', resolved.read_text(encoding='utf-8'), re.M)
                self.assertIn(fragment, {anchor(h) for h in headings}, target)

    def test_guides_point_to_the_parallel_guide(self):
        for name in ('commands.md', 'review.md', 'prototype-web.md'):
            text = (ROOT / 'references' / name).read_text(encoding='utf-8')
            self.assertIn('(parallel.md)', text, name)

    def test_agents_and_templates_ship_in_the_package(self):
        files, _ = kit.payload(ROOT)
        for name, codex_name in AGENTS.items():
            self.assertIn(f'agents/{name}.md', files)
            self.assertIn(f'templates/codex-agents/{codex_name}.toml', files)
        self.assertIn('references/parallel.md', files)


if __name__ == '__main__':
    unittest.main()
