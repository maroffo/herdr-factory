import copy
import json
from pathlib import Path
import runpy
import socket
import subprocess
import tempfile
import time
import unittest
from unittest.mock import patch


SCRIPT = Path(__file__).resolve().parents[1]/'scripts/release.py'
HEAD, BASE, MERGE = 'a'*40, 'b'*40, 'c'*40
REPO = 'owner/demo'


class Release(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.dir=Path(temp.name)
        self.api=runpy.run_path(str(SCRIPT))['step'].__globals__
        self.api.update(STATE=self.dir,GRANTS=self.dir)
        self.loops=self.api['loops']['policy'].__globals__
        self.loops.update(STATE=self.dir,POLICY=self.dir/'loops.json',STOP=self.dir/'STOP')
        self.save=self.api['save']
        self.digest=self.api['digest']
        self.rule=dict(id='R',mode='autonomous',owner='factory',actions=[],release=dict(
            writer='supervised',target='main',environment='development',production=False,receiver_id=17,actions=['open','enqueue','deploy']))
        self.policy=dict(host=socket.gethostname().split('.')[0],user='owner',max_jobs_per_day=2,repositories={REPO:self.rule})
        self.save(self.dir/'loops.json',self.policy)
        now=int(time.time())
        self.ticket=dict(repo=REPO,repository_id='R',policy_sha256=self.digest(self.policy),target='main',
                         head=HEAD,base=BASE,score=95,blockers=[],issued=now,expires=now+3600)
        (self.dir/HEAD).mkdir()
        for gate,verdict in [('dod','PASS'),('local_ci','PASS'),('functional','PASS'),('review','APPROVE'),('audit','CONFIRMED_APPROVE')]:
            proof=dict(head=HEAD,base=BASE,verdict=verdict)
            report=dict(proof,repository_id='R',gate=gate,evidence='synthetic')
            if gate=='review': report.update(score=95,blockers=[])
            if gate=='audit': report.update(review_sha256=self.ticket['review']['sha256'])
            self.save(self.dir/HEAD/(gate+'.json'),report)
            self.ticket[gate]=dict(proof,sha256=self.digest(report))
        self.save(self.dir/(HEAD+'.json'),self.ticket)
        self.state=self.dir/(HEAD+'.release')
        self.repo=dict(id='R',nameWithOwner=REPO,isArchived=False,viewerPermission='WRITE',mergeQueue=dict(id='Q'),
                       source=dict(target=dict(oid=HEAD)),target=dict(target=dict(oid=BASE)),
                       candidate=dict(oid=HEAD,tree=dict(oid='tree')),pullRequests=dict(totalCount=0,nodes=[]))
        self.pr=dict(id='PR',number=5,state='OPEN',isDraft=False,author=dict(login='owner'),headRepository=dict(id='R'),
                     headRefName='factory/'+HEAD,headRefOid=HEAD,baseRefName='main',baseRefOid=BASE,
                     isInMergeQueue=False,isMergeQueueEnabled=True,autoMergeRequest=None,reviewDecision='APPROVED',
                     timelineItems=dict(totalCount=0,nodes=[]),mergeable='MERGEABLE',mergeStateStatus='CLEAN',reviewRequests=dict(totalCount=0),
                     reviewThreads=dict(totalCount=0,nodes=[]),commits=dict(nodes=[dict(commit=dict(oid=HEAD,statusCheckRollup=dict(state='SUCCESS')))]))
        self.calls=[]
        self.deployments=[]
        self.statuses=[]
        self.api['api']=self.github

    def github(self,path,body=None):
        if path=='graphql':
            query=body['query']
            if query==self.api['QUERY']:
                return dict(data=dict(viewer=dict(login='owner'),repository=copy.deepcopy(self.repo)))
            self.calls.append(body['variables']['input'])
            if query==self.api['OPEN']:
                self.repo['pullRequests']=dict(totalCount=1,nodes=[self.pr])
                return dict(data=dict(createPullRequest=dict(pullRequest=self.pr)))
            self.assertEqual(query,self.api['QUEUE'])
            self.pr.update(isInMergeQueue=True,mergeQueueEntry=dict(id='E'),timelineItems=dict(totalCount=1,nodes=[
                {'__typename':'AddedToMergeQueueEvent','mergeQueue':{'id':'Q'},'enqueuer':{'login':'owner'}}]))
            return dict(data=dict(enqueuePullRequest=dict(mergeQueueEntry=dict(id='E',headCommit=dict(oid=HEAD)))))
        if path=='repos/owner/demo/branches/main': return dict(protected=True)
        if 'deployments?' in path: return self.deployments
        if path.endswith('/statuses?per_page=1'): return self.statuses
        if path.endswith('/deployments/8'): return self.deployments[0]
        self.assertEqual(path,'repos/owner/demo/deployments')
        self.calls.append(body)
        self.deployments.append(dict(sha=MERGE,environment='development',id=8))
        return self.deployments[0]

    def step(self):
        return self.api['step'](HEAD)

    def merged(self):
        self.assertEqual(self.step(),'OPENED')
        self.assertEqual(self.step(),'QUEUED')
        self.assertEqual(self.step(),'WAIT_QUEUE')
        self.mark_merged()

    def mark_merged(self):
        self.pr['timelineItems']['nodes'].append({'__typename':'MergedEvent','commit':{'oid':MERGE}})
        self.pr['timelineItems']['totalCount']+=1
        self.repo.update(source=None,target=dict(target=dict(oid=MERGE)))
        self.pr.update(state='MERGED',isInMergeQueue=False,mergeCommit=dict(oid=MERGE,tree=dict(oid='tree'),parents=dict(nodes=[dict(oid=BASE)])))

    def test_supervised_to_queue_to_deployment(self):
        self.merged()
        self.assertEqual(self.step(),'DEPLOY_REQUESTED')
        self.assertEqual(self.step(),'WAIT_DEPLOYMENT')
        self.statuses=[dict(state='success',creator=dict(id=19),environment='development')]
        with self.assertRaises(ValueError): self.step()
        self.statuses[0]['creator']['id']=17
        self.assertEqual(self.step(),'DEPLOYMENT_REPORTED_SUCCESS')
        self.assertEqual(len(self.calls),3)
        self.assertEqual(self.calls[0]['headRefName'],'factory/'+HEAD)
        self.assertEqual(self.calls[1],dict(pullRequestId='PR',expectedHeadOid=HEAD))
        self.assertEqual(self.calls[2],dict(ref=MERGE,environment='development',production_environment=False,auto_merge=False,task='deploy'))

    def test_daily_bound_and_policy_revocation(self):
        earlier=self.dir/('e'*40+'.release')
        self.save(earlier,dict(day=self.loops['today'](),repository_id='R'))
        with self.assertRaises(ValueError): self.step()
        self.assertFalse(self.calls)
        earlier.unlink()
        self.step()
        self.rule['release']['environment']='other'
        self.save(self.dir/'loops.json',self.policy)
        with self.assertRaises(ValueError): self.step()
        self.assertEqual(len(self.calls),1)

    def test_no_other_owner_or_shadow(self):
        for k,v in [('owner','bridles'),('owner','external'),('mode','shadow'),('mode','assisted')]:
            with patch.dict(self.rule,{k:v}),self.assertRaises(ValueError):
                self.save(self.dir/'loops.json',self.policy)
                self.step()
        self.assertFalse(self.calls)

    def test_gates(self):
        self.step()
        for changed in [dict(reviewDecision='REVIEW_REQUIRED'),dict(mergeStateStatus='BLOCKED'),dict(mergeable='CONFLICTING'),
                        dict(reviewThreads=dict(totalCount=1,nodes=[dict(isResolved=False)])),dict(reviewRequests=dict(totalCount=1))]:
            with patch.dict(self.pr,changed): self.assertEqual(self.step(),'WAIT_GATES')
        self.pr['commits']['nodes'][0]['commit']['statusCheckRollup']['state']='FAILURE'
        self.assertEqual(self.step(),'WAIT_GATES')
        self.pr['headRefOid']='d'*40
        with self.assertRaises(ValueError): self.step()
        self.assertEqual(len(self.calls),1)

    def test_altered_report_or_untrusted_ticket(self):
        for change in [dict(expires=0),dict(score=90),dict(blockers=['broken']),dict(policy_sha256='wrong')]:
            self.save(self.dir/(HEAD+'.json'),dict(self.ticket,**change))
            with self.assertRaises(ValueError): self.step()
        self.save(self.dir/(HEAD+'.json'),self.ticket)
        self.save(self.dir/HEAD/'functional.json',{})
        with self.assertRaises(ValueError): self.step()
        self.assertFalse(self.calls)

    def test_uncertain_write_does_not_repeat(self):
        original=self.api['effect']
        def lost(*args):
            original(*args)
            raise subprocess.TimeoutExpired('gh',30)
        with patch.dict(self.api,effect=lost),self.assertRaises(subprocess.TimeoutExpired): self.step()
        self.assertEqual(json.loads(self.state.read_text())['pending'],'open')
        with self.assertRaises(ValueError): self.step()
        self.assertEqual(len(self.calls),1)

    def test_stop_after_intent(self):
        def stop(path,data):
            self.save(path,data)
            self.loops['STOP'].touch()
        with patch.dict(self.api,save=stop),self.assertRaises(ValueError): self.step()
        self.assertFalse(self.calls)

    def test_reject_stale_merge_and_existing_deployment(self):
        self.merged()
        with patch.dict(self.pr['mergeCommit'],tree=dict(oid='other')),self.assertRaises(ValueError): self.step()
        with patch.dict(self.pr['mergeCommit'],parents=dict(nodes=[dict(oid='other')])),self.assertRaises(ValueError): self.step()
        self.deployments.append(dict(id=9))
        with self.assertRaises(ValueError): self.step()
        self.assertEqual(len(self.calls),2)

    def test_duplicate_pr_or_missing_queue(self):
        with patch.dict(self.repo,pullRequests=dict(totalCount=1,nodes=[self.pr])),self.assertRaises(ValueError): self.step()
        with patch.dict(self.repo,mergeQueue=None),self.assertRaises(TypeError): self.step()
        self.assertFalse(self.calls)

    def test_policy_with_extra_argument_never_dispatches(self):
        with self.assertRaises(SystemExit): self.api['run'](['policy',HEAD])
        self.assertFalse(self.calls)

    def test_lost_approval_at_intent_blocks_queue(self):
        self.step()
        def changed(path,data):
            self.save(path,data)
            self.pr['reviewDecision']='CHANGES_REQUESTED'
        with patch.dict(self.api,save=changed),self.assertRaises(ValueError): self.step()
        self.assertEqual(len(self.calls),1)

    def test_observed_queue_removal_latches_hold(self):
        self.step()
        self.step()
        self.pr.update(isInMergeQueue=False,mergeQueueEntry=None)
        with self.assertRaises(ValueError): self.step()
        self.mark_merged()
        with self.assertRaises(ValueError): self.step()
        self.assertEqual(len(self.calls),2)

    def test_unobserved_removal_in_timeline_blocks_deploy(self):
        self.merged()
        self.pr['timelineItems']['nodes'].insert(1,{'__typename':'RemovedFromMergeQueueEvent'})
        self.pr['timelineItems']['totalCount']=3
        with self.assertRaises(ValueError): self.step()
        self.assertEqual(len(self.calls),2)

    def test_changed_confirmed_ticket_does_not_open(self):
        with self.assertRaises(ValueError): self.api['step'](HEAD,'0'*64)
        self.assertFalse(self.calls)
