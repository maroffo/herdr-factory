import io
import runpy
import sys
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch, Mock

main = runpy.run_path(str(Path(__file__).resolve().parents[1] / 'scripts/factory'))['main']
candidates = runpy.run_path(str(Path(__file__).resolve().parents[1] / 'scripts/factory-tabs'))['candidates']
root = dict(address='remote/t1', state='live', name='repo-kpi-orch', status='done',
            template='factory-orchestrator', turn=1, agent='pi', cwd='/repo', created_ms=100)
child = dict(root, address='remote/t2', parent='remote/t1', template='factory-writer', name='kpi-writer')


class FactoryTest(unittest.TestCase):
    def setUp(self):
        self.rows = [root, child]
        self.actions = []

    def hc(self, op, *args):
        if op == 'ls':
            return {'terminals': self.rows}
        if op == 'get':
            row = next(r for r in self.rows if r['address'] == args[0])
            return dict(row, status={'state':row['status']})
        self.actions.append((op, *args))
        return {'address':'t3'}

    def call(self, *args):
        out = io.StringIO()
        with patch.dict(main.__globals__, hc=self.hc), patch.object(sys, 'argv', ['factory', *args]), redirect_stdout(out):
            main()
        return out.getvalue()

    def test_bridles_whitelists_status_fields_only(self):
        data = '{"jobs":[{"id":"demo","state":"blocked","goal":"private"}],"waiting_events":0}'
        with patch('subprocess.run',return_value=Mock(stdout=data)) as run:
            output = self.call('bridles','--json')
            self.assertEqual(run.call_args.args[0],['hkai','deliver','status','--json'])
        self.assertIn('UNVERIFIED',output)
        self.assertIn('demo',output)
        self.assertNotIn('private',output)
        self.assertFalse(self.actions)

    def test_bridles_missing_no_fallback(self):
        with patch('subprocess.run',side_effect=FileNotFoundError), self.assertRaisesRegex(SystemExit,'HOLD'):
            self.call('bridles')
        self.assertFalse(self.actions)

    def test_select_only_orchestrator(self):
        self.assertIn('remote/t1', self.call('inspect','kpi'))
        self.rows.append(dict(root,address='other/t1'))
        with self.assertRaises(SystemExit):
            self.call('inspect','kpi')

    def test_no_duplicate(self):
        with self.assertRaises(SystemExit):
            self.call('start','--on','remote','--cwd','/repo','task')
        self.assertFalse(self.actions)

    def test_remote_task_literal(self):
        task = 'a "quote"; $(false)\n--name ignored'
        with patch.dict(main.__globals__, check=Mock(), startup=Mock(return_value='working')):
            self.assertIn('remote/t3',self.call('start','--no-tab','--on','remote','--cwd','/repo b','--',task))
        self.assertIn('factory.tabs=off', self.actions[0])
        self.assertEqual(self.actions[0][-2:], ('factory-orchestrator',task))

    def test_provider_failure_prevents_launch(self):
        with patch('subprocess.run',return_value=Mock(returncode=0,stdout='anthropic ready\ngoogle ready\n')) as probe:
            with self.assertRaisesRegex(SystemExit,'openai-codex'):
                self.call('start','--on','remote','--cwd','/other','task')
            self.assertEqual(probe.call_args.args[0][1:4],['exec','--on','remote'])
        self.assertFalse(self.actions)

    def test_startup(self):
        startup = main.__globals__['startup']
        with patch('time.sleep'), patch.dict(main.__globals__,hc=self.hc):
            self.assertIn('turn ended',startup(root['address'],root['name']))
            self.rows = [dict(root,status='working')]
            self.assertIn('working',startup(root['address'],root['name']))
            for change in (dict(status='blocked'),dict(status='error'),dict(state='finished')):
                self.rows = [dict(root,**change)]
                with self.assertRaises(SystemExit):
                    startup(root['address'],root['name'])

    def test_desktop_filter(self):
        hidden = dict(child,where='inherited / parent tab')
        grandchild = dict(child,address='remote/t3',parent=child['address'])
        rows = [root, hidden, grandchild, dict(child,address='remote/t4',template=None),
                dict(root,address='other/t1'),dict(child,address='remote/t5',state='finished')]
        self.assertEqual(list(candidates(rows,{},set())),[])
        self.assertEqual(list(candidates(rows,{'remote/t1':'root'},set())),[root])
        self.assertEqual(list(candidates(rows,{'remote/t1':'all'},{'remote/t1'})),[hidden,grandchild])
        self.assertFalse(list(candidates(rows,{'remote/t1':'all'},{'remote/t1','remote/t2','remote/t3'})))

    def test_resume_and_pause(self):
        flags = ['--turn','1','--created','100']
        self.call('resume',*flags,'kpi','continue')
        self.assertEqual(self.actions.pop(), ('send','remote/t1','Follow-up: continue'))
        self.rows = [dict(root,status='working')]
        with self.assertRaises(SystemExit):
            self.call('resume',*flags,'kpi','continue')
        self.call('pause',*flags,'kpi')
        self.assertEqual(self.actions,[('interrupt','remote/t1')])

    def test_resume_race(self):
        for change in (dict(turn=2), dict(created_ms=101), dict(status='blocked')):
            self.rows = [root]
            def race(op, *args):
                result = self.hc(op, *args)
                if op == 'get':
                    self.rows = [dict(root, **change)]
                return result
            with patch.dict(main.__globals__, hc=race), patch.object(sys, 'argv', [
                    'factory','resume','kpi','go','--turn','1','--created','100']):
                with self.assertRaises(SystemExit):
                    main()
            self.assertFalse(self.actions)

    def test_stop_guards(self):
        flags = ['stop','kpi','--turn','1','--confirm','remote/t1','--created']
        with self.assertRaises(SystemExit):
            self.call(*flags,'100')
        self.rows = [root]
        with self.assertRaises(SystemExit):
            self.call(*flags,'99')
        self.assertFalse(self.actions)
        self.call(*flags,'100')
        self.assertEqual(self.actions,[('kill','remote/t1')])
