import io
import runpy
import sys
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

main = runpy.run_path(str(Path(__file__).resolve().parents[1] / 'scripts/factory'))['main']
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
        self.assertIn('remote/t3',self.call('start','--no-tab','--on','remote','--cwd','/repo b','--',task))
        self.assertEqual(self.actions[0][-2:], ('factory-orchestrator',task))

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
