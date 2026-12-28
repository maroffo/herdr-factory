import json
import os
from pathlib import Path
import runpy
import subprocess
import tempfile
import unittest
from unittest.mock import Mock, patch


SCRIPT = Path(__file__).resolve().parents[1]/'scripts/trial.py'
KEY = 'a'*24
BASE = 'b'*40
BEFORE = "const [a,b]=JSON.parse(require('fs').readFileSync(0,'utf8')); console.log(a-b);\n"
AFTER = BEFORE.replace('a-b','a+b')


class Trial(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root=Path(temp.name)
        self.api=runpy.run_path(str(SCRIPT))['trial'].__globals__
        self.loops=self.api['loops']
        self.api.update(STATE=self.root,POLICY=self.root/'loops.json')
        self.loops.update(policy=Mock(return_value={'host':'test'}),current=Mock(),check_stop=Mock(),
                          grant_for=lambda key:self.root/'grant.json',patch_path=lambda subject:self.root/'patch.json')
        self.loops['save'].__globals__['STATE']=self.root
        self.api['worker'].update(base_current=Mock(),sources=Mock(return_value={'total.js':BEFORE}))
        self.save=self.api['save']
        self.digest=self.api['digest']
        self.job=dict(key=KEY,repo='owner/demo',subject='I1',action='plan',status='DRAFT',number=1)
        self.grant=dict(job_sha256=self.digest(self.job),repo='owner/demo',subject='I1',base=BASE,files=['total.js'])
        diff=self.api['worker']['render']({'total.js':BEFORE},json.dumps({'total.js':AFTER}),dict)
        self.receipt=dict(key=KEY,subject='I1',status='PATCH_DRAFT',grant=self.grant,patch=diff,audit='synthetic',replacements={'total.js':AFTER})
        self.spec=dict(image='sha256:'+'1'*64,patch_sha256=self.digest(self.receipt),entry='total.js',cases=[
            dict(stdin='[2,3]',before='-1\n',after='5\n'),dict(stdin='[8,0]',before='8\n',after='8\n')])
        self.save(self.root/(KEY+'.job'),self.job)
        self.save(self.root/'grant.json',self.grant)
        self.save(self.root/'patch.json',self.receipt)
        (self.root/'trials').mkdir()
        self.profile=self.root/'trials'/(KEY+'.json')
        self.save(self.profile,self.spec)
        self.result=self.root/(KEY+'.trial')
        self.real=self.api['execute'],self.api['check_image']
        self.api.update(execute=Mock(side_effect=[b'-1\n',b'8\n',b'5\n',b'8\n']),check_image=Mock())

    def trial(self):
        return self.api['trial'](KEY,self.digest(self.spec))

    def test_paired_runs_and_replay_hold(self):
        self.assertEqual(self.trial(),'TRIAL_PASSED')
        self.assertEqual([bool(c.args[2]) for c in self.api['execute'].call_args_list],[False,False,True,True])
        with self.assertRaises(ValueError):
            self.trial()
        self.assertEqual(self.api['execute'].call_count,4)
        self.assertNotIn(BEFORE,self.result.read_text())

    def test_output_mismatch_fails(self):
        self.api['execute'].side_effect=[b'wrong']
        self.assertEqual(self.trial(),'TRIAL_FAILED')
        self.assertEqual(self.api['execute'].call_count,1)

    def test_expected_regression_and_control_required(self):
        self.spec['cases'][1]['after']='bad'
        self.save(self.profile,self.spec)
        with self.assertRaises(ValueError):
            self.trial()
        self.api['execute'].assert_not_called()

    def test_altered_patch_or_audit_invalidates_profile(self):
        self.save(self.root/'patch.json',dict(self.receipt,audit='revised'))
        with self.assertRaises(ValueError):
            self.trial()
        self.api['execute'].assert_not_called()

    def test_digest_matched_extra_file_never_executes(self):
        self.receipt['patch']+='--- /dev/null\n+++ b/extra.js\n@@ -0,0 +1 @@\n+extra\n'
        self.spec['patch_sha256']=self.digest(self.receipt)
        self.save(self.root/'patch.json',self.receipt)
        self.save(self.profile,self.spec)
        with self.assertRaises(ValueError):
            self.trial()
        self.api['execute'].assert_not_called()

    def test_digest_matched_extra_replacement_never_executes(self):
        self.receipt['replacements']['extra.js']='out of scope\n'
        self.spec['patch_sha256']=self.digest(self.receipt)
        self.save(self.root/'patch.json',self.receipt)
        self.save(self.profile,self.spec)
        with self.assertRaises(ValueError):
            self.trial()
        self.api['execute'].assert_not_called()

    def test_timeout_never_replays(self):
        self.api['execute'].side_effect=subprocess.TimeoutExpired('docker',15)
        with self.assertRaises(subprocess.TimeoutExpired):
            self.trial()
        self.assertEqual(self.api['load'](self.result)['status'],'TRIAL_PENDING')
        with self.assertRaises(ValueError):
            self.trial()
        self.api['execute'].assert_called_once()

    def test_grant_removed_before_next_case(self):
        def revoke(*args):
            (self.root/'grant.json').unlink()
            return b'-1\n'
        self.api['execute'].side_effect=revoke
        with self.assertRaises(FileNotFoundError):
            self.trial()
        self.api['execute'].assert_called_once()

    def test_offline_preflight_only(self):
        self.trial()
        brief=dict(repo='https://github.com/owner/demo',issue='#1',base=BASE)
        path=self.root/'trials'/(KEY+'.brief.json')
        with patch.object(subprocess,'run',return_value=Mock(returncode=1)) as call:
            wrong=dict(brief,issue='#2')
            self.save(path,wrong)
            with self.assertRaises(ValueError):
                self.api['preflight'](KEY,self.digest(wrong))
            call.assert_not_called()
            self.save(path,brief)
            self.assertEqual(self.api['preflight'](KEY,self.digest(brief)),'BRIDLES_HOLD')
            self.assertEqual(call.call_args.args[0][:3],['hkai','deliver','preflight'])
            self.assertEqual(len(call.call_args.args[0]),4)

    @unittest.skipUnless(os.environ.get('FACTORY_TEST_TRIAL_IMAGE'),'opt-in local Docker integration')
    def test_real_disposable_containers(self):
        self.api['execute'],self.api['check_image']=self.real
        self.spec['image']=os.environ['FACTORY_TEST_TRIAL_IMAGE']
        self.save(self.profile,self.spec)
        self.assertEqual(self.trial(),'TRIAL_PASSED')
        self.assertEqual(len(self.api['load'](self.result)['observations']),4)
