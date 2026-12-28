import hashlib
import json
import os
import runpy
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

CLI = Path(__file__).resolve().parents[1] / 'scripts/factory'
DRIVER = '''#!/usr/bin/env python3
import json, sys, os
q=json.load(sys.stdin)
assert 'QA_TEST_PRIVATE' not in os.environ
print(json.dumps(dict(run=q['run'], commit=q['commit'], build=q['build'], target=q['target'],
    cleanup=True, observed={'open':'visible','reject':'denied'})))
'''


class QA(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name).resolve()
        self.repo = self.home/'app'
        self.repo.mkdir()
        self.git('init','-q')
        self.git('commit','--allow-empty','-qm','initial')
        self.driver = self.home/'driver'
        self.profile = self.home/'.config/herdr-factory/qa/demo.json'
        self.profile.parent.mkdir(parents=True)
        self.install(DRIVER)

    def git(self,*args):
        return subprocess.check_output(['git','-c','user.name=Tester','-c','user.email=test@example.invalid',
                                        '-c','commit.gpgsign=false',*args],cwd=self.repo,text=True).strip()

    def install(self, source, runner='playwright'):
        # The candidate is observed by the fixture, never supplied on stdin.
        source = source.replace("q['commit']",repr(self.git('rev-parse','HEAD')))
        source = source.replace("q['build']",repr('sha256:'+'1'*64)).replace("q['target']",repr('isolated-demo'))
        self.driver.write_text(source)
        self.driver.chmod(0o700)
        profile = dict(repo=str(self.repo), runner=runner, target='isolated-demo',
                       commit=self.git('rev-parse','HEAD'), build='sha256:'+'1'*64,
                       driver=str(self.driver),driver_sha256=hashlib.sha256(self.driver.read_bytes()).hexdigest(),
                       journeys=[dict(id='open',kind='success',expected='visible'),
                                 dict(id='reject',kind='failure',expected='denied')])
        self.profile.write_text(json.dumps(profile))
        self.profile.chmod(0o600)

    def qa(self,*args,ok=True):
        p = subprocess.run([sys.executable,'-B',str(CLI),'qa',*args,'--json'],cwd=self.repo,
                           text=True,capture_output=True,env=dict(os.environ,HOME=str(self.home),QA_TEST_PRIVATE='canary'))
        self.assertEqual(p.returncode==0,ok,(p.stdout,p.stderr))
        self.assertNotIn('canary',p.stderr+p.stdout)
        return json.loads(p.stdout)

    def test_plan_run_verify(self):
        self.assertEqual(self.qa('plan')['profile'],'demo')
        receipt = self.qa('run','demo')
        self.assertEqual(receipt['status'],'READY_FOR_REVIEW')
        self.assertEqual(self.qa('verify','demo',receipt['run'])['status'],'READY_FOR_REVIEW')
        self.assertEqual(len(receipt['observed']),2)
        self.git('commit','--allow-empty','-qm','new')
        self.assertEqual(self.qa('verify','demo',receipt['run'],ok=False)['status'],'BLOCKED')

    def test_superseded_receipt(self):
        previous = self.qa('run','demo')['run']
        current = self.qa('run','demo')['run']
        self.assertIn('superseded',self.qa('verify','demo',previous,ok=False)['reason'])
        self.qa('verify','demo',current)

    def test_stale_and_modified_receipts(self):
        receipt = self.qa('run','demo')
        path = self.pending().with_name(receipt['run']+'.json')
        for update in (dict(started=1),dict(build='wrong'),dict(run='different'),
                       dict(observed={'open':'invisible','reject':'denied'}),dict(cleanup=False)):
            path.write_text(json.dumps(dict(receipt,**update)))
            self.qa('verify','demo',receipt['run'],ok=False)

    def test_changed_confirmation_and_dirty_state(self):
        self.qa('run','demo','--plan-hash','wrong',ok=False)
        self.assertFalse(self.pending().exists())
        (self.repo/'file').touch()
        self.git('add','file')
        self.qa('run','demo',ok=False)
        self.assertFalse(self.pending().exists())

    def test_driver_replacement_after_planning(self):
        api = runpy.run_path(str(CLI.with_name('qa.py')))
        plan = api['plan']
        env = plan.__globals__
        env['PROFILES'] = self.profile.parent
        env['candidate'] = lambda: (self.repo,self.git('rev-parse','HEAD'))
        _, driver = plan('demo')
        self.driver.write_text(DRIVER.replace("'visible'","'replacement'").replace("q['commit']", "'x'").replace("q['target']", "'x'").replace("q['build']", "'x'"))
        self.assertEqual(driver('run-id')['observed']['open'],'visible')

    def test_changed_driver_and_wrong_repo(self):
        self.driver.write_text('exit 0')
        self.qa('run','demo',ok=False)
        self.install(DRIVER)
        profile=json.loads(self.profile.read_text())
        profile['repo']=str(self.home)
        self.profile.write_text(json.dumps(profile))
        self.qa('run','demo',ok=False)

    def test_invalid_results_never_pass(self):
        for change in ("commit='wrong'", "build='wrong'", "cleanup=False", "target='other'", "run='other'"):
            with self.subTest(change=change):
                field = change.split('=')[0]
                old = 'cleanup=True' if field=='cleanup' else f"{field}=q['{field}']"
                self.install(DRIVER.replace(old,change))
                self.qa('run','demo',ok=False)
                self.pending().unlink()
        self.install(DRIVER.replace("'reject':'denied'","'reject':'accepted'"))
        self.assertEqual(self.qa('run','demo',ok=False)['status'],'FAILED')
        self.install(DRIVER.replace(",'reject':'denied'",''))
        self.qa('run','demo',ok=False)

    def test_noca_http_is_not_application_success(self):
        def fixture(code, outcome):
            http = "controller_http={'open':[200,200],'reject':[%d]}," % code
            self.install(DRIVER.replace('cleanup=True,', 'cleanup=True,'+http).replace('denied',outcome),'noca-lite')
        fixture(200,'denied')
        run = self.qa('run','demo')['run']
        self.qa('verify','demo',run)
        fixture(200,'accepted')
        self.assertEqual(self.qa('run','demo',ok=False)['status'],'FAILED')
        fixture(503,'denied')
        self.assertEqual(self.qa('run','demo',ok=False)['status'],'BLOCKED')

    def test_no_profile_no_execution(self):
        self.profile.unlink()
        self.qa('plan',ok=False)
        self.qa('run','../demo',ok=False)
        self.qa('run','factory-cli',ok=False)

    def pending(self):
        return self.home/'.local/state/herdr-factory/qa/isolated-demo.pending'

    def test_nonzero_and_empty_output(self):
        for source in (DRIVER+'sys.exit(1)\n','#!/bin/sh\nexit 0\n'):
            self.install(source)
            self.qa('run','demo',ok=False)
            self.assertIn('unresolved',self.qa('run','demo',ok=False)['reason'])
            self.pending().unlink()
