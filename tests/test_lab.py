import hashlib
import json
from pathlib import Path
import runpy
import tempfile
import unittest
from unittest.mock import patch


SCRIPT = Path(__file__).resolve().parents[1]/'scripts/lab.py'


class Lab(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.api = runpy.run_path(str(SCRIPT))['run'].__globals__
        self.api.update(ROOT=self.root,STOP=self.root/'STOP')
        job = self.root/'deliver/jobs'/self.api['ID']
        job.mkdir(parents=True)
        self.job = job
        base,head = 'a'*40,'b'*40
        spec = self.api['brief'](self.root/'source',base)
        (job/'brief.json').write_text(json.dumps(spec))
        (job/'handoff.md').write_text(head)
        digest = self.api['sha'](job/'brief.json')
        bound = dict(head=head,brief=digest)
        self.history = []
        def add(kind,**data):
            self.history.append(dict(kind=kind,data=data))
        add('admit',mode='supervised',brief=digest)
        add('lease',writer='manual',base=base,head=base,generation=1)
        add('candidate',**bound,generation=1,writer='manual',files=2)
        add('red',**bound,outcome='pass',proofs=[dict(test='tests/sum.sh',outcome='pass',before=1,after=0)])
        add('secrets',**bound,outcome='pass',findings=0)
        checks = []
        for c in spec['checks']:
            add('check',**bound,name=c['name'],outcome='pass',exit=0,controls='pass')
            checks.append(dict(check=c['name'],kind=c['kind'],passed=1,runs=1,outcome='pass',controls='pass',
                               command_sha256=hashlib.sha256(c['cmd'].encode()).hexdigest()))
        add('reservations')
        add('ask',step='review',role='reviewer')
        add('review',**bound,role='reviewer',model='fixture',sandbox='synthetic',verdict='approve',blocking=[])
        add('packet',**bound,sha256=self.api['sha'](job/'handoff.md'))
        add('hold',step='confirm')
        add('confirm',**bound,deployed=head,outcome='pass',symptom='pass',detail=dict(target=dict(branch='main',tip=head,commit=head)))
        add('close')
        self.packet = dict(job=spec['id'],mode='supervised',brief=digest,candidate=head,gaps=[],red='pass',secrets='pass',
                           requirements=[dict(id='sum',outcome='pass',evidence=checks)])

    def verify(self):
        (self.job/'journal.jsonl').write_text(''.join(json.dumps(e)+'\n' for e in self.history))
        (self.job/'acceptance.json').write_text(json.dumps(self.packet))
        return self.api['result'](self.root)

    def test_confirm_reservation_is_not_a_second_review(self):
        self.assertEqual(self.verify()['candidate'],'b'*40)
        self.history[11]['data']['step']='review'
        with self.assertRaises(ValueError):
            self.verify()

    def test_wrong_head_or_duplicate_event(self):
        for event in self.history:
            if event['data'].get('head')=='b'*40:
                with self.subTest(kind=event['kind']),patch.dict(event['data'],head='c'*40),self.assertRaises(ValueError):
                    self.verify()
        self.history.insert(9,self.history[9])
        with self.assertRaises(ValueError):
            self.verify()

    def test_controls_proof_review_and_confirmation_are_mandatory(self):
        for data,change in [(self.history[3]['data']['proofs'][0],dict(before=0)),
                            (self.history[6]['data'],dict(controls='fail')),
                            (self.history[9]['data'],dict(verdict='changes')),
                            (self.history[12]['data'],dict(symptom='skip')),
                            (self.packet,dict(gaps=['missing'])),
                            (self.packet['requirements'][0]['evidence'][0],dict(command_sha256='wrong'))]:
            with self.subTest(change=change),patch.dict(data,change),self.assertRaises(ValueError):
                self.verify()

    def test_malformed_review_evidence(self):
        for change in (dict(blocking=None),dict(blocking=False),dict(sandbox='   '),dict(model='\n'),dict(model=7)):
            with self.subTest(change=change),patch.dict(self.history[9]['data'],change),self.assertRaises(ValueError):
                self.verify()

    def test_caller_store_stop_prevents_admission(self):
        (self.root/'stop').touch()
        with patch.dict('os.environ',BRIDLES_DELIVER=str(self.root)),self.assertRaises(ValueError):
            self.api['unlocked'](self.root/'new')

    def test_incomplete_or_changed_handoff(self):
        self.history.pop()
        with self.assertRaises(ValueError):
            self.verify()
        self.history.append(dict(kind='close',data={}))
        (self.job/'handoff.md').write_text('edited '+'b'*40)
        with self.assertRaises(ValueError):
            self.verify()

    def test_no_reentry_or_implicit_execution(self):
        self.verify()
        with patch('shutil.which',return_value='/bin/hkai'),patch('subprocess.run') as call:
            with self.assertRaises(SystemExit):
                self.api['run'](['run','--synthetic'])
            self.api['STOP'].touch()
            with self.assertRaises(ValueError):
                self.api['rehearse'](self.root/'new')
            self.assertFalse((self.root/'new').exists())
            call.assert_not_called()
