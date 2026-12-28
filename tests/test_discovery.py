import json
from pathlib import Path
import runpy
import unittest
from unittest.mock import Mock, patch

api = runpy.run_path(str(Path(__file__).resolve().parents[1] / 'scripts/discovery.py'))
scan = api['scan']
classify = api['classify_pr']


def connection(*nodes, more=False):
    return dict(nodes=list(nodes), pageInfo=dict(hasNextPage=more,endCursor='next'))


def pr(author='other', kind='User', request='User'):
    return dict(id='P1',number=1,author=dict(login=author,__typename=kind),
                isDraft=False, mergeable='MERGEABLE',reviewDecision='APPROVED',
                reviewThreads=connection(), reviews=connection(),headRefOid='abc',baseRefOid='def',
                commits=connection(dict(commit=dict(oid='abc',statusCheckRollup=dict(state='SUCCESS')))),
                reviewRequests=connection(dict(requestedReviewer=dict(__typename=request,login='user'))))


def page(*nodes, total=1, more=False):
    repo = dict(id='R',nameWithOwner='owner/repo',pullRequests=dict(connection(*nodes,more=more),totalCount=total))
    return Mock(returncode=0,stdout=json.dumps(dict(data=dict(repository=repo))))


class Shadow(unittest.TestCase):
    def test_only_direct_requests(self):
        self.assertIsNone(classify(pr(request='Team'),'user'))
        self.assertIsNone(classify(pr(),'different'))
        self.assertEqual(classify(pr(),'user')['decision'],'PROPOSE_REVIEW')
        for update in (dict(isDraft=True),dict(headRefOid='new'),dict(author=None),
                       dict(reviews=connection(dict(author=dict(login='user'),commit=dict(oid='abc')))),
                       dict(reviewRequests=connection(more=True))):
            self.assertEqual(classify(dict(pr(),**update),'user')['decision'],'HOLD')

    def test_unknown_review_revision_holds(self):
        for author, commit in ((dict(login='user'),None),(None,dict(oid='abc'))):
            previous = dict(author=author,commit=commit,state='APPROVED')
            self.assertEqual(classify(dict(pr(),reviews=connection(previous)),'user')['decision'],'HOLD')
        previous = dict(author=dict(login='user'),commit=dict(oid='old'),state='APPROVED')
        self.assertEqual(classify(dict(pr(),reviews=connection(previous)),'user')['decision'],'PROPOSE_REVIEW')

    def test_owned_and_bot_never_merge(self):
        for item in (pr('user'),pr('dependabot','Bot'),pr('renovate','Bot')):
            item['reviewThreads'] = connection(dict(isResolved=False),more=True)
            row = classify(item,'user')
            self.assertEqual((row['view'],row['decision'],row['e2e']),('prs','HOLD','UNVERIFIED'))
            self.assertEqual(row['unresolved'],1)
            self.assertTrue(row['partial_threads'])
        self.assertEqual(classify(pr('dependabot'),'user')['view'],'reviews')

    def test_issue_triage(self):
        issue = dict(id='I',number=3,updatedAt='time',assignees=dict(totalCount=0),
                     blockedBy=dict(totalCount=0,nodes=[]),
                     closedByPullRequestsReferences=dict(totalCount=0))
        self.assertEqual(api['classify_issue'](issue)['decision'],'OBSERVE')
        for blocked in (dict(totalCount=1,nodes=[]),dict(totalCount=1,nodes=[dict(state='OPEN')])):
            self.assertEqual(api['classify_issue'](dict(issue,blockedBy=blocked))['decision'],'HOLD')
        for field in ('assignees','closedByPullRequestsReferences'):
            self.assertEqual(api['classify_issue'](dict(issue,**{field:dict(totalCount=1)}))['decision'],'HOLD')

    def test_branch_dependencies_include_unrequested_base_but_not_fork(self):
        child = dict(pr('user'),baseRefName='topic')
        parent = dict(pr(request='Team'),number=2,id='P2',headRefName='topic',headRepository={'id':'R'})
        fork = dict(parent,number=3,id='P3',headRepository={'id':'FORK'})
        rows = api['classify_repo']('R','owner/repo',[child,parent,fork],[],'prs','user')
        self.assertEqual(len(rows),1)
        self.assertEqual(rows[0]['possible_parents'],[2])
        self.assertEqual(rows[0]['decision'],'HOLD')

    def test_project_pagination_and_duplicate_contents(self):
        repo = dict(id='R',nameWithOwner='owner/repo',isArchived=False)
        item = dict(pr('user'),__typename='PullRequest',repository=repo,state='OPEN')
        def project(entries,more):
            nodes = [dict(id=str(n),isArchived=False,content=node) for n,node in entries]
            project = dict(id='project',items=dict(connection(*nodes,more=more),totalCount=4))
            data = dict(organization=dict(projectV2=project))
            return Mock(stdout=json.dumps(dict(data=data)),returncode=0)
        pages = [project([(1,item),(2,dict(__typename='DraftIssue'))],True),
                 project([(3,item),(4,dict(item,id='P2',state='CLOSED'))],False)]
        with patch('subprocess.run',side_effect=pages):
            result = scan('project:owner/2','scan','user')
        self.assertEqual([x['id'] for x in result['items']],['P1'])
        self.assertEqual(result['coverage']['project_items'],4)

    def test_hidden_project_item_stops(self):
        data = ('project',[dict(isArchived=False,content=None)])
        with patch.dict(scan.__globals__,pages=Mock(return_value=data)), self.assertRaises(ValueError):
            scan('project:owner/1','scan','user')

    def test_organization_fails_on_repository_change_or_budget(self):
        repo = dict(id='old',nameWithOwner='owner/repo')
        with patch.dict(scan.__globals__,pages=Mock(side_effect=[('org',[repo]),('new',[])])), self.assertRaises(ValueError):
            scan('org:owner','prs','user')
        with patch.dict(scan.__globals__,pages=Mock(return_value=('org',[repo]*31))), self.assertRaises(ValueError):
            scan('org:owner','scan','user')

    def test_paginated_read_only_and_deterministic(self):
        a, b = pr(), dict(pr(),id='P2',number=2)
        with patch('subprocess.run',side_effect=[page(b,total=2,more=True),page(a,b,total=2),page(a,b,total=2)]) as gh:
            self.assertEqual(scan('owner/repo','reviews','user'),scan('owner/repo','reviews','user'))
            self.assertIn('after=next',gh.call_args_list[1].args[0])
            for call in gh.call_args_list:
                self.assertEqual(call.args[0][:3],['gh','api','graphql'])
                self.assertNotIn('mutation',' '.join(call.args[0]))

    def test_partial_or_stale_inventory_fails_closed(self):
        for pages in ([page(pr(),total=2)], [page(pr(),total=2,more=True),page(dict(pr(),headRefOid='new'),total=2)],
                      [Mock(returncode=0,stdout='{"errors":[{}]}')], [Mock(returncode=1)]):
            with patch('subprocess.run',side_effect=pages), self.assertRaises(ValueError):
                scan('owner/repo','reviews','user')
