import base64
import hashlib
import fcntl
import json
import os
import sys
from pathlib import Path
import runpy
import socket
import subprocess
import tempfile
import unittest
from unittest.mock import Mock, patch


SCRIPT = Path(__file__).resolve().parents[1]/'scripts/loops.py'


def issue(n=1):
    return dict(view='backlog',repo='owner/demo',repository_id='R',id=f'I{n}',number=n,
                updated='2026-12-01T00:00:00Z',decision='OBSERVE')


def pr():
    return dict(view='reviews',repo='owner/demo',repository_id='R',id='PR',number=2,
                stable=True,request_ids=['req'],head='a'*40,base='b'*40,decision='PROPOSE_REVIEW',
                ci='SUCCESS',unresolved=0,mergeable='MERGEABLE',review_decision=None)


class Loops(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.dir=Path(temp.name)
        self.api=runpy.run_path(str(SCRIPT))['tick'].__globals__
        self.items=[issue()]
        self.rule=dict(id='R',mode='autonomous',owner='factory',actions=['plan','review','diagnose'])
        self.policy=dict(host=socket.gethostname().split('.')[0],user='owner',max_jobs_per_day=5,
                         repositories={'owner/demo':self.rule})
        self.file=self.dir/'loops.json'
        self.api['discovery']['scan_repo']=Mock(side_effect=lambda *a,**k:('R',self.items))
        self.api.update(STATE=self.dir,POLICY=self.file,STOP=self.dir/'STOP',
                        github=Mock(return_value=dict(login='owner')),context=Mock(return_value={'facts':'input'}),
                        infer=Mock(return_value='private output'))
        self.persist()

    def persist(self):
        self.file.write_text(json.dumps(self.policy))
        self.file.chmod(0o600)

    def tick(self,key=None):
        return self.api['tick'](key)['items']

    def test_assisted_fresh_only(self):
        self.rule['mode']='assisted'
        self.persist()
        first=self.tick()[0]
        self.assertEqual(first['status'],'AWAITING_APPROVAL')
        self.api['infer'].assert_not_called()
        self.items[0]['updated']='new'
        with self.assertRaises(SystemExit):
            self.tick(first['key'])
        self.api['infer'].assert_not_called()
        approved=self.tick(self.tick()[0]['key'])
        self.assertEqual(approved[0]['status'],'DRAFT')
        self.assertNotIn('private output',json.dumps(approved))
        self.assertEqual([x.args[0] for x in self.api['infer'].call_args_list],['plan','audit'])
        self.assertEqual(len(list(self.dir.glob('*.job'))),1)

    def test_shadow_and_delegation(self):
        self.rule.update(mode='shadow',actions=[])
        self.persist()
        self.assertEqual(self.tick()[0]['status'],'OBSERVE')
        self.rule.update(owner='bridles',mode='autonomous')
        self.persist()
        self.assertEqual(self.tick()[0]['status'],'REFER_TO_OWNER')
        self.rule['actions']=['plan']
        self.persist()
        with self.assertRaises(ValueError):
            self.tick()
        self.api['infer'].assert_not_called()

    def test_wrong_identity_or_controller(self):
        self.rule['id']='other'
        self.persist()
        self.assertEqual(self.tick()[0]['status'],'HOLD')
        self.policy['host']='other-host.invalid'
        self.persist()
        with self.assertRaises(ValueError):
            self.tick()
        self.api['infer'].assert_not_called()

    def test_stop_during_analysis_blocks_audit_and_replay(self):
        def stop(*args):
            self.api['STOP'].touch()
            return 'draft'
        self.api['infer'].side_effect=stop
        self.assertEqual(self.tick()[0]['status'],'PENDING')
        with self.assertRaises(ValueError):
            self.tick()
        self.api['STOP'].unlink()
        self.items[0]['updated']='new'
        self.assertEqual(self.tick()[0]['status'],'PENDING')
        self.assertEqual(self.api['infer'].call_count,1)

    def test_recover_after_crash(self):
        self.api['infer'].side_effect=KeyboardInterrupt
        with self.assertRaises(KeyboardInterrupt):
            self.tick()
        self.assertEqual(self.tick()[0]['status'],'PENDING')
        self.assertEqual(self.api['infer'].call_count,1)

    def test_assisted_body_change_invalidates_key(self):
        self.rule['mode']='assisted'
        self.persist()
        row=dict(pr(),text_digest='initial',text_updated='same-second')
        self.items=[row]
        key=self.tick()[0]['key']
        row['text_digest']='changed'
        with self.assertRaises(SystemExit):
            self.tick(key)
        self.api['infer'].assert_not_called()

    def test_github_stop_and_revision_guard(self):
        api=runpy.run_path(str(SCRIPT))['context'].__globals__
        api['STOP']=self.dir/'STOP'
        data=dict(node_id='PR',state='open',title='test',body='original',updated_at='now',draft=False,
                  head=dict(sha='a'*40),base=dict(sha='b'*40),changed_files=1)
        row=dict(pr(),text_updated='now',text_digest=api['discovery']['text_digest'](data))
        item=dict(repo='owner/demo',number=2,subject='PR',action='review')
        def stop(*args,**kwargs):
            api['STOP'].touch()
            return Mock(stdout=json.dumps(data))
        with patch.object(subprocess,'run',return_value=Mock(stdout=json.dumps(dict(data,body='changed')))) as gh:
            with self.assertRaises(ValueError):
                api['context'](item,row)
            self.assertEqual(gh.call_count,1)
        with patch.object(subprocess,'run',side_effect=stop) as gh:
            with self.assertRaises(ValueError):
                api['context'](item,row)
            self.assertEqual(gh.call_count,1)

    def test_request_removed_before_dispatch(self):
        self.items=[pr()]
        self.api['context'].side_effect=lambda *a:self.items.clear()
        self.assertEqual(self.tick()[0]['status'],'HOLD')
        self.api['infer'].assert_not_called()

    def test_dedup_and_re_request(self):
        self.items=[pr()]
        self.tick()
        self.items[0]['ci']='FAILURE'
        self.tick()
        self.assertEqual(self.api['infer'].call_count,2)
        self.items[0]['request_ids']=['fresh']
        self.tick()
        self.assertEqual(self.api['infer'].call_count,4)
        self.items[0]['request_ids']=[]
        self.assertEqual(self.tick()[0]['status'],'HOLD')

    def test_one_per_sweep_and_budget(self):
        self.items=[issue(),dict(pr(),view='prs',ci='FAILURE')]
        self.policy['max_jobs_per_day']=1
        self.persist()
        self.assertCountEqual([i['status'] for i in self.tick()],['DRAFT','QUEUED'])
        self.assertCountEqual([i['status'] for i in self.tick()],['DRAFT','BUDGET_HOLD'])
        self.assertEqual(self.api['infer'].call_count,2)

    def test_lock(self):
        with (self.dir/'scheduler.lock').open('a') as lock:
            fcntl.flock(lock,fcntl.LOCK_EX)
            with self.assertRaisesRegex(SystemExit,'already active'):
                self.api['run'](['tick'])

    def test_cli_end_to_end_with_fake_github_and_pi(self):
        config=self.dir/'.config/herdr-factory'
        config.mkdir(parents=True)
        self.file.rename(config/'loops.json')
        gh=self.dir/'gh'
        gh.write_text('''#!/usr/bin/env python3
import json,sys
args=sys.argv
if 'graphql' in args:
    assert 'mutation' not in ' '.join(args)
    pr='pullRequests(' in ' '.join(args)
    node=dict(id='I1',number=1,title='demo',body='synthetic',updatedAt='time',blockedBy=dict(totalCount=0,nodes=[]),
              closedByPullRequestsReferences=dict(totalCount=0),assignees=dict(totalCount=0))
    page=dict(totalCount=0 if pr else 1,nodes=[] if pr else [node],pageInfo=dict(hasNextPage=False))
    repo=dict(id='R',nameWithOwner='owner/demo')
    repo['pullRequests' if pr else 'issues']=page
    print(json.dumps(dict(data=dict(repository=repo))))
else:
    assert args[-2]=='GET'
    if args[-1]=='user': print('{"login":"owner"}')
    else:
        assert args[-1]=='repos/owner/demo/issues/1'
        print(json.dumps(dict(node_id='I1',state='open',updated_at='time',assignees=[],title='demo',body='synthetic')))
''')
        gh.chmod(0o700)
        agent=self.dir/'pi'
        agent.write_text('''#!/usr/bin/env python3
import sys,json
assert '--no-tools' in sys.argv
packet=json.load(sys.stdin)
print('private critique' if 'draft' in packet else 'private plan')
''')
        agent.chmod(0o700)
        def cli(*args):
            env=dict(os.environ,HOME=str(self.dir),PATH=str(self.dir)+os.pathsep+os.environ['PATH'])
            return subprocess.check_output([sys.executable,'-B',str(SCRIPT.with_name('factory')),'loops',*args],env=env,text=True)
        result=json.loads(cli('tick','--json'))
        self.assertEqual(result['items'][0]['status'],'DRAFT')
        self.assertNotIn('private plan',cli('status'))
        cli('tick')
        jobs=list(self.dir.rglob('*.job'))
        self.assertEqual(len(jobs),1)
        self.assertEqual(json.loads(jobs[0].read_text())['audit'],'private critique')
        cli('stop')
        self.assertTrue(json.loads(cli('status','--json'))['stopped'])
        cli('go')
        self.assertFalse(json.loads(cli('status','--json'))['stopped'])

    def prepare_writer(self, mode='autonomous'):
        self.rule['mode']=mode
        self.persist()
        first=self.tick()[0]
        if mode=='assisted':
            self.tick(first['key'])
        item=self.tick()[0]
        self.grant=dict(repo='owner/demo',subject='I1',base='a'*40,files=['total.py'],job_sha256=item['job_sha256'])
        self.scope=self.api['grant_for'](item['key'])
        self.scope.parent.mkdir()
        self.api['save'](self.scope,self.grant)
        raw=b'return a - b\n'
        blob=hashlib.sha1(f'blob {len(raw)}\0'.encode()+raw).hexdigest()
        responses={'user':dict(login='owner'),
                   'repos/owner/demo/commits?per_page=1':[dict(sha='a'*40,commit=dict(tree=dict(sha='b'*40)))],
                   'repos/owner/demo/git/trees/'+'b'*40:dict(sha='b'*40,truncated=False,tree=[dict(path='total.py',type='blob',mode='100644',size=len(raw),sha=blob)]),
                   'repos/owner/demo/git/blobs/'+blob:dict(sha=blob,encoding='base64',content=base64.b64encode(raw).decode())}
        self.api['github'].side_effect=responses.__getitem__
        self.api['context'].side_effect=lambda *a:{'facts':'input'}
        self.api['infer'].reset_mock()
        self.api['infer'].side_effect=[json.dumps({'total.py':'return a + b\n'}),'private critique']
        return responses

    def test_autonomous_writer_and_replay(self):
        self.prepare_writer()
        self.assertEqual(self.tick()[0]['status'],'PATCH_DRAFT')
        self.assertEqual(self.tick()[0]['status'],'PATCH_DRAFT')
        self.assertEqual([x.args[0] for x in self.api['infer'].call_args_list],['writer','audit'])
        receipt=self.api['load'](self.api['patch_path']('I1'))
        self.assertEqual(receipt['audit'],'private critique')
        (self.dir/'total.py').write_text('return a - b\n')
        subprocess.run(['git','apply','--check','-'],cwd=self.dir,input=receipt['patch'].encode(),check=True)
        self.items[0]['updated']='changed'
        self.assertEqual(self.tick()[0]['status'],'PRIOR_PATCH_HOLD')

    def test_writer_approval_covers_scope(self):
        self.prepare_writer('assisted')
        ready=self.tick()[0]
        self.assertEqual(ready['status'],'PATCH_READY')
        self.api['save'](self.scope,dict(self.grant,files=['other.py']))
        with self.assertRaises(SystemExit):
            self.api['tick'](patch_key=ready['patch_key'])
        self.api['infer'].assert_not_called()
        self.api['save'](self.scope,self.grant)
        self.assertEqual(self.api['tick'](patch_key=ready['patch_key'])['items'][0]['status'],'PATCH_DRAFT')

    def test_writer_holds_stale_base_or_unsafe_source(self):
        responses=self.prepare_writer()
        head=responses['repos/owner/demo/commits?per_page=1'][0]
        head['sha']='d'*40
        self.assertEqual(self.tick()[0]['status'],'PATCH_HOLD')
        head['sha']='a'*40
        responses['repos/owner/demo/git/trees/'+'b'*40]['tree'][0]['mode']='120000'
        self.assertEqual(self.tick()[0]['status'],'PATCH_HOLD')
        self.api['save'](self.scope,dict(self.grant,files=['../total.py']))
        self.assertEqual(self.tick()[0]['status'],'PATCH_HOLD')
        self.api['infer'].assert_not_called()

    def test_writer_fails_closed_outside_scope(self):
        self.prepare_writer()
        self.api['infer'].side_effect=[json.dumps({'other.py':'unexpected\n'})]
        self.assertEqual(self.tick()[0]['status'],'PATCH_PENDING')
        self.assertEqual(self.tick()[0]['status'],'PATCH_PENDING')
        self.assertEqual(self.api['infer'].call_count,1)

    def test_writer_grant_revocation_at_intent(self):
        self.prepare_writer()
        save=self.api['save']
        def revoke(path,data):
            save(path,data)
            if data.get('status')=='PATCH_PENDING':
                self.scope.unlink()
        self.api['save']=revoke
        self.assertEqual(self.tick()[0]['status'],'PATCH_PENDING')
        self.api['infer'].assert_not_called()

    def test_writer_grant_revocation_during_call(self):
        self.prepare_writer()
        def revoke(*args):
            self.scope.unlink()
            return json.dumps({'total.py':'return a + b\n'})
        self.api['infer'].side_effect=revoke
        self.assertEqual(self.tick()[0]['status'],'PATCH_PENDING')
        self.assertEqual(self.api['infer'].call_count,1)

    def test_writer_budget(self):
        self.policy['max_jobs_per_day']=1
        self.prepare_writer()
        self.assertEqual(self.tick()[0]['status'],'BUDGET_HOLD')
        self.api['infer'].assert_not_called()

    def test_command_is_tool_free(self):
        real=runpy.run_path(str(SCRIPT))['infer']
        with patch.object(subprocess,'run',return_value=Mock(stdout=b'draft')) as call:
            self.assertEqual(real('review',{'body':'untrusted'}),'draft')
            args=call.call_args.args[0]
            self.assertNotIn('untrusted',args)
            for flag in ('--no-tools','--no-mcp','--no-extensions','--no-session','--no-approve'):
                self.assertIn(flag,args)
