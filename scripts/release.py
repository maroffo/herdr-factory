"""One supervised factory candidate; GitHub owns the queue and deployment gates."""
import argparse
import fcntl
import hashlib
import json
from pathlib import Path
import re
import runpy
import subprocess
import sys
import time


loops = runpy.run_path(str(Path(__file__).with_name('loops.py')))
require, load, save = (loops[k] for k in ('require','load','save'))
STATE = loops['STATE']
GRANTS = loops['POLICY'].parent/'releases'
QUERY = '''query($owner:String!, $name:String!, $branch:String!, $source:String!, $target:String!, $base:String!, $head:GitObjectID!) {
  viewer { login }
  repository(owner:$owner,name:$name) {
    id nameWithOwner isArchived viewerPermission mergeQueue(branch:$target) { id }
    source:ref(qualifiedName:$source) { target { oid } }
    target:ref(qualifiedName:$base) { target { oid } }
    candidate:object(oid:$head) { ... on Commit { oid tree { oid } } }
    pullRequests(headRefName:$branch,first:2) {
      totalCount nodes {
        id number state isDraft author { login } headRepository { id } headRefName headRefOid baseRefName baseRefOid
        isInMergeQueue isMergeQueueEnabled mergeQueueEntry { id } autoMergeRequest { enabledAt }
        reviewDecision mergeable mergeStateStatus reviewRequests(first:1) { totalCount }
        reviewThreads(first:100) { totalCount nodes { isResolved } }
        timelineItems(first:3,itemTypes:[ADDED_TO_MERGE_QUEUE_EVENT,REMOVED_FROM_MERGE_QUEUE_EVENT,MERGED_EVENT]) {
          totalCount nodes { __typename
            ... on AddedToMergeQueueEvent { mergeQueue { id } enqueuer { login } }
            ... on MergedEvent { commit { oid } }
          }
        }
        commits(last:1) { nodes { commit { oid statusCheckRollup { state } } } }
        mergeCommit { oid tree { oid } parents(first:1) { nodes { oid } } }
      }
    }
  }
}'''
OPEN = '''mutation($input:CreatePullRequestInput!) {
  createPullRequest(input:$input) { pullRequest { id number headRefOid baseRefOid } }
}'''
QUEUE = '''mutation($input:EnqueuePullRequestInput!) {
  enqueuePullRequest(input:$input) { mergeQueueEntry { id headCommit { oid } } }
}'''


def api(path,body=None):
    loops['check_stop']()
    args = ['gh','api','--hostname','github.com','--method','GET' if body is None else 'POST',path]
    if body is not None:
        args += ['--input','-']
    reply = subprocess.run(args,input=loops['encoded'](body),capture_output=True,check=True,timeout=30)
    return json.loads(reply.stdout,object_pairs_hook=loops['unique'])


def graphql(query,**variables):
    response = api('graphql',dict(query=query,variables=variables))
    require(not response.get('errors'))
    return response['data']


def digest(data):
    return hashlib.sha256(loops['encoded'](data)).hexdigest()


def authorized(head):
    loops['check_stop']()
    require(re.fullmatch('[a-f0-9]{40}',head))
    p = loops['policy']()
    ticket = load(GRANTS/(head+'.json'))
    rule = p['repositories'][ticket['repo']]
    release = rule['release']
    require(rule['owner']=='factory' and rule['mode']=='autonomous' and ticket['repository_id']==rule['id'])
    require(ticket['head']==head and ticket['base']!=head and re.fullmatch('[a-f0-9]{40}',ticket['base']))
    require(ticket['policy_sha256']==digest(p) and ticket['target']==release['target'])
    now = int(time.time())
    require(type(ticket['issued']) is int and type(ticket['expires']) is int and
            ticket['issued']<=now<ticket['expires']<=ticket['issued']+86400)
    require(type(ticket['score']) is int and 90<ticket['score']<=100 and ticket['blockers']==[])
    for gate,verdict in [('dod','PASS'),('local_ci','PASS'),('functional','PASS'),
                         ('review','APPROVE'),('audit','CONFIRMED_APPROVE')]:
        proof = ticket[gate]
        require(proof['head']==head and proof['base']==ticket['base'] and proof['verdict']==verdict and
                re.fullmatch('[a-f0-9]{64}',proof['sha256']))
        report = load(GRANTS/head/(gate+'.json'))
        require(digest(report)==proof['sha256'] and report['head']==head and report['base']==ticket['base'] and
                report['repository_id']==ticket['repository_id'] and report['gate']==gate and
                report['verdict']==verdict and isinstance(report['evidence'],str) and report['evidence'].strip())
        if gate=='review':
            require(report['score']==ticket['score'] and report['blockers']==[])
        if gate=='audit':
            require(report['review_sha256']==ticket['review']['sha256'])
    return p,ticket


def snapshot(p,ticket):
    owner,name = ticket['repo'].split('/')
    branch = 'factory/'+ticket['head']
    data = graphql(QUERY,owner=owner,name=name,branch=branch,source='refs/heads/'+branch,
                   target=ticket['target'],base='refs/heads/'+ticket['target'],head=ticket['head'])
    r = data['repository']
    require(data['viewer']['login']==p['user'] and r['id']==ticket['repository_id'] and
            r['nameWithOwner']==ticket['repo'] and r['isArchived'] is False and
            r['viewerPermission'] in ('WRITE','MAINTAIN','ADMIN') and r['candidate']['oid']==ticket['head'])
    require(api(f"repos/{ticket['repo']}/branches/{ticket['target']}")['protected'] is True)
    if 'enqueue' in p['repositories'][ticket['repo']]['release']['actions']:
        require(r['mergeQueue']['id'])
    prs = r['pullRequests']
    require(prs['totalCount']==len(prs['nodes'])<=1)
    return r


def queue_history(pr,r,user,merged):
    timeline = pr['timelineItems']
    entries = timeline['nodes']
    expected = ['AddedToMergeQueueEvent'] + (['MergedEvent'] if merged else [])
    require(timeline['totalCount']==len(entries) and [e['__typename'] for e in entries]==expected)
    require(entries[0]['mergeQueue']['id']==r['mergeQueue']['id'] and entries[0]['enqueuer']['login']==user)
    if merged:
        require(entries[1]['commit']['oid']==pr['mergeCommit']['oid'])
    else:
        require(pr['isInMergeQueue'] is True)


def decide(p,ticket,state,r):
    release = p['repositories'][ticket['repo']]['release']
    actions = release['actions']
    head,base = ticket['head'],ticket['base']
    prs = r['pullRequests']['nodes']
    target = r['target']['target']['oid']
    if state['stage']=='NEW':
        require(not prs and r['source']['target']['oid']==head and target==base)
        return 'open',None
    pr, = prs
    require(pr['id']==state['pr'] and pr['number']==state['number'] and pr['author']['login']==p['user'] and
            pr['headRepository']['id']==ticket['repository_id'] and pr['headRefName']=='factory/'+head and
            pr['headRefOid']==head and pr['baseRefName']==ticket['target'] and pr['isDraft'] is False)
    threads = pr['reviewThreads']
    require(threads['totalCount']==len(threads['nodes']))
    unresolved = any(t['isResolved'] is not True for t in threads['nodes'])
    if pr['state']=='MERGED':
        require(state['stage']=='QUEUED' and not unresolved)
        queue_history(pr,r,p['user'],True)
        merge = pr['mergeCommit']
        require(merge['oid']==target and re.fullmatch('[a-f0-9]{40}',target) and
                merge['parents']['nodes']==[{'oid':base}] and merge['tree']['oid']==r['candidate']['tree']['oid'])
        if 'deploy' not in actions:
            return 'MERGED',target
        return 'deploy',target
    require(pr['state']=='OPEN' and r['source']['target']['oid']==head and pr['baseRefOid']==target==base)
    if state['stage']=='QUEUED':
        queue_history(pr,r,p['user'],False)
        require(pr['mergeQueueEntry']['id']==state['entry'])
        return 'WAIT_QUEUE',None
    require(state['stage']=='OPENED' and pr['autoMergeRequest'] is None and pr['isInMergeQueue'] is False)
    if 'enqueue' not in actions:
        return 'PR_ONLY',None
    require(pr['isMergeQueueEnabled'] is True and pr['timelineItems']=={'totalCount':0,'nodes':[]})
    commit, = pr['commits']['nodes']
    require(commit['commit']['oid']==head)
    if (pr['reviewDecision']!='APPROVED' or pr['reviewRequests']['totalCount']!=0 or
            pr['mergeable']!='MERGEABLE' or pr['mergeStateStatus']!='CLEAN' or
            unresolved or
            (commit['commit']['statusCheckRollup'] or {}).get('state')!='SUCCESS'):
        return 'WAIT_GATES',None
    return 'enqueue',pr['id']


def effect(action,subject,ticket,release):
    head = ticket['head']
    if action=='open':
        body = (f"Supervised candidate `{head}` on `{ticket['base']}`.\n\n"
                f"Operator-attested score: {ticket['score']}/100. No confirmed blockers.\n\n" +
                '\n'.join(f"- {gate}: {ticket[gate]['verdict']} · SHA-256 `{ticket[gate]['sha256']}`"
                          for gate in ('dod','local_ci','functional','review','audit')))
        pr = graphql(OPEN,input=dict(repositoryId=ticket['repository_id'],headRepositoryId=ticket['repository_id'],
                     baseRefName=ticket['target'],headRefName='factory/'+head,title='Supervised change '+head[:12],
                     body=body,draft=False,maintainerCanModify=False))['createPullRequest']['pullRequest']
        require(pr['headRefOid']==head and pr['baseRefOid']==ticket['base'] and pr['id'] and pr['number']>0)
        return dict(stage='OPENED',pr=pr['id'],number=pr['number'])
    if action=='enqueue':
        entry = graphql(QUEUE,input=dict(pullRequestId=subject,expectedHeadOid=head))['enqueuePullRequest']['mergeQueueEntry']
        require(entry['id'] and entry['headCommit']['oid']==head)
        return dict(stage='QUEUED',entry=entry['id'])
    require(action=='deploy')
    result = api('repos/'+ticket['repo']+'/deployments',dict(ref=subject,environment=release['environment'],
                 production_environment=release['production'],auto_merge=False,task='deploy'))
    require(result['sha']==subject and result['environment']==release['environment'] and type(result['id']) is int)
    return dict(stage='DEPLOY_REQUESTED',deployment=result['id'],merge=subject)


def deployment(ticket,release,state):
    path = f"repos/{ticket['repo']}/deployments/{state['deployment']}"
    record = api(path)
    require(record['id']==state['deployment'] and record['sha']==state['merge'] and record['environment']==release['environment'])
    statuses = api(path+'/statuses?per_page=1')
    if not statuses or statuses[0]['state'] in ('pending','queued','in_progress'):
        return 'WAIT_DEPLOYMENT'
    require(statuses[0]['state']=='success' and statuses[0]['creator']['id']==release['receiver_id'] and
            statuses[0]['environment']==release['environment'])
    return 'DEPLOYMENT_REPORTED_SUCCESS'


def step(head,expected=None):
    p,ticket = authorized(head)
    require(expected is None or expected==digest(ticket))
    release = p['repositories'][ticket['repo']]['release']
    path = STATE/(head+'.release')
    state = load(path) if path.exists() else dict(stage='NEW',ticket=digest(ticket))
    require(not path.is_symlink() and state['ticket']==digest(ticket) and 'pending' not in state)
    if state['stage']=='DEPLOY_REQUESTED':
        status = deployment(ticket,release,state)
        if status=='DEPLOYMENT_REPORTED_SUCCESS':
            save(path,dict(state,stage=status))
        return status
    if state['stage']=='DEPLOYMENT_REPORTED_SUCCESS':
        return state['stage']
    r = snapshot(p,ticket)
    if state['stage']=='QUEUED':
        try:
            pr, = r['pullRequests']['nodes']
            require(pr['state'] in ('OPEN','MERGED') and pr['id']==state['pr'])
            queue_history(pr,r,p['user'],pr['state']=='MERGED')
            if pr['state']=='OPEN':
                require(pr['mergeQueueEntry']['id']==state['entry'])
        except loops['ERRORS']:
            save(path,dict(state,pending='queue reconciliation'))
            raise
    action,subject = decide(p,ticket,state,r)
    if action not in ('open','enqueue','deploy'):
        return action
    require(action in release['actions'])
    if action=='open':
        # One new release per repository per UTC day. Pending admissions count.
        day = loops['today']()
        for prior in STATE.glob('*.release'):
            record = load(prior)
            require(record['repository_id']!=ticket['repository_id'] or record['day']!=day)
        state.update(day=day,repository_id=ticket['repository_id'])
    require(authorized(head)==(p,ticket))
    save(path,dict(state,pending=action))
    require(authorized(head)==(p,ticket))
    if action=='deploy':
        path_query = f"repos/{ticket['repo']}/deployments?sha={subject}&environment={release['environment']}&per_page=1"
        require(api(path_query)==[])
    # Revalidate remote gates after persisting intent, not just at planning time.
    require(decide(p,ticket,state,snapshot(p,ticket))==(action,subject))
    require(authorized(head)==(p,ticket))
    change = effect(action,subject,ticket,release)
    save(path,dict(state,**change))
    return change['stage']


def run(argv):
    parser = argparse.ArgumentParser(prog='factory release')
    parser.add_argument('command',choices=['policy','plan','status','step','watch'])
    parser.add_argument('head',nargs='?')
    parser.add_argument('--ticket')
    args = parser.parse_args(argv)
    try:
        if args.command=='policy':
            require(args.head is None and args.ticket is None)
            print('Policy SHA-256:',digest(loops['policy']()))
            return
        require(args.head and re.fullmatch('[a-f0-9]{40}',args.head))
        if args.command=='plan':
            p,ticket = authorized(args.head)
            route = p['repositories'][ticket['repo']]['release']
            print(ticket['repo'],args.head,'→',route['target'],'·',', '.join(route['actions']),
                  '·',route['environment'],'(production)' if route['production'] else '(non-production)')
            print('Ticket:',digest(ticket))
            return
        if args.command=='status':
            path = STATE/(args.head+'.release')
            stage = load(path) if path.exists() else {'stage':'NOT_STARTED'}
            print('HOLD: unresolved '+stage['pending'] if 'pending' in stage else stage['stage'],args.head)
            return
        require(args.command in ('step','watch'))
        STATE.mkdir(mode=0o700,parents=True,exist_ok=True)
        with (STATE/(args.head+'.release-lock')).open('a') as lock:
            fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
            while True:
                with (STATE/'scheduler.lock').open('a') as scheduler:
                    fcntl.flock(scheduler,fcntl.LOCK_EX|fcntl.LOCK_NB)
                    status = step(args.head,args.ticket)
                print(status,args.head,flush=True)
                if args.command!='watch' or status in ('MERGED','PR_ONLY','DEPLOYMENT_REPORTED_SUCCESS'):
                    return
                for _ in range(60):
                    loops['check_stop']()
                    time.sleep(1)
    except loops['ERRORS']:
        sys.exit('HOLD: verify controller, private release ticket, GitHub gates and unresolved intents. No fallback.')
