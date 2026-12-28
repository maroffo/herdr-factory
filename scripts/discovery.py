"""One-repository GitHub shadow discovery. No model calls, writes or checkout."""
import json
import re
import subprocess


PR_FIELDS = '''
  author { __typename login } isDraft headRefOid baseRefOid mergeable reviewDecision
  reviewRequests(first:50) { pageInfo { hasNextPage } nodes { requestedReviewer { __typename ... on User { login } } } }
  reviews(first:50) { pageInfo { hasNextPage } nodes { author { login } commit { oid } state } }
  reviewThreads(first:50) { pageInfo { hasNextPage } nodes { isResolved } }
  commits(last:1) { nodes { commit { oid statusCheckRollup { state } } } }
'''
ISSUE_FIELDS = '''
  updatedAt assignees(first:1) { totalCount }
  closedByPullRequestsReferences(first:1) { totalCount }
'''


def fetch(repo, connection):
    owner, name = repo.split('/')
    fields = PR_FIELDS if connection == 'pullRequests' else ISSUE_FIELDS
    query = '''query($owner:String!, $name:String!, $after:String) {
      repository(owner:$owner, name:$name) { id nameWithOwner
        %s(first:25, after:$after, states:OPEN, orderBy:{field:CREATED_AT,direction:ASC}) {
          totalCount pageInfo { hasNextPage endCursor } nodes { id number %s }
        }
      }
    }''' % (connection, fields)
    cursor = expected = repo_id = None
    nodes = {}
    while True:
        args = ['gh','api','graphql','--hostname','github.com','-f','query='+query,
                '-f','owner='+owner,'-f','name='+name]
        if cursor:
            args += ['-f','after='+cursor]
        p = subprocess.run(args,capture_output=True,text=True,timeout=20)
        if p.returncode:
            raise ValueError('GitHub query failed')
        page = json.loads(p.stdout)
        if page.get('errors'):
            raise ValueError('Partial response')
        repository = page['data']['repository']
        if repository['nameWithOwner'].lower() != repo.lower() or not repository['id']:
            raise ValueError('Repository changed')
        chunk = repository[connection]
        if repo_id is None:
            repo_id, expected = repository['id'], chunk['totalCount']
        if repo_id != repository['id'] or expected != chunk['totalCount']:
            raise ValueError('Inventory changed')
        before = len(nodes)
        for item in chunk['nodes']:
            old = nodes.setdefault(item['id'],item)
            if old != item:
                raise ValueError('Revision changed')
        if chunk['pageInfo']['hasNextPage'] is False:
            if len(nodes) != expected:
                raise ValueError('Incomplete inventory')
            return repo_id, list(nodes.values())
        cursor = chunk['pageInfo']['endCursor']
        if not cursor or len(nodes) == before or len(nodes) > expected:
            raise ValueError('Pagination stalled')


def classify_pr(pr, user):
    author = pr.get('author') or {}
    login = author.get('login','').lower()
    owned = ((author.get('__typename') == 'User' and login == user) or
             (author.get('__typename') == 'Bot' and login in ('dependabot','renovate')))
    reasons = []
    view = 'prs' if owned else 'reviews'
    if not owned:
        requests = pr['reviewRequests']
        direct = any(r.get('__typename') == 'User' and r.get('login','').lower() == user
                     for r in (n.get('requestedReviewer') or {} for n in requests['nodes']))
        if not direct:
            if requests['pageInfo']['hasNextPage'] is False:
                return None
            reasons.append('request coverage incomplete')
        if not login:
            reasons.append('unknown author')
        reviews = pr['reviews']
        if reviews['pageInfo']['hasNextPage'] is not False:
            reasons.append('review history incomplete')
        for review in reviews['nodes']:
            reviewer = (review.get('author') or {}).get('login','').lower()
            revision = (review.get('commit') or {}).get('oid')
            if not reviewer or (reviewer == user and not revision):
                reasons.append('review identity or revision unknown')
                break
            if reviewer == user and revision == pr['headRefOid']:
                reasons.append('review already exists on head; verify re-request')
                break
    if pr['isDraft'] is not False:
        reasons.append('draft or unknown readiness')
    threads = pr['reviewThreads']
    unresolved = sum(n['isResolved'] is not True for n in threads['nodes'])
    partial = threads['pageInfo']['hasNextPage'] is not False
    tip = pr['commits']['nodes'][-1]['commit']
    ci = (tip.get('statusCheckRollup') or {}).get('state') or 'UNKNOWN'
    if tip['oid'] != pr['headRefOid'] or not pr['headRefOid'] or not pr['baseRefOid']:
        reasons.append('unstable revision')
    if owned:
        if unresolved or partial:
            reasons.append('open threads or incomplete coverage')
        if pr['mergeable'] != 'MERGEABLE':
            reasons.append('conflict or mergeability unknown')
        if ci != 'SUCCESS':
            reasons.append('CI not green')
        if pr['reviewDecision'] != 'APPROVED':
            reasons.append('approval not confirmed')
        reasons.append('delivery owner and receipts unverified')
    return dict(view=view, id=pr['id'], number=pr['number'], head=pr['headRefOid'],
                base=pr['baseRefOid'], ci=ci, unresolved=unresolved, partial_threads=partial,
                e2e='UNVERIFIED', decision='HOLD' if reasons else 'PROPOSE_REVIEW', reasons=reasons)


def classify_issue(issue):
    reasons = []
    if issue['assignees']['totalCount'] != 0:
        reasons.append('assigned or unknown owner')
    if issue['closedByPullRequestsReferences']['totalCount'] != 0:
        reasons.append('closing PR or incomplete linkage')
    return dict(view='backlog', id=issue['id'], number=issue['number'], updated=issue['updatedAt'],
                decision='HOLD' if reasons else 'OBSERVE',
                reasons=reasons or ['triage needed: ownership, scope, dependencies and E2E criteria'])


def scan(repo, view, user):
    if not re.fullmatch(r'[A-Za-z0-9-]+/[A-Za-z0-9_.-]+',repo) or not re.fullmatch(r'[A-Za-z0-9-]+',user):
        raise ValueError('Invalid repository or login')
    items = []
    repository = None
    if view != 'backlog':
        repository, prs = fetch(repo,'pullRequests')
        for pr in prs:
            row = classify_pr(pr,user.lower())
            if row and view in ('scan',row['view']):
                items.append(row)
    if view in ('scan','backlog'):
        identity, issues = fetch(repo,'issues')
        if repository and repository != identity:
            raise ValueError('Repository changed')
        repository = identity
        items.extend(map(classify_issue,issues))
    return dict(mode='shadow',repo=repo,repository_id=repository,user=user,
                items=sorted(items,key=lambda r:(r['view'],r['number'])))


def run(args):
    try:
        report = scan(args.repo,args.command,args.user)
    except (ValueError, KeyError, TypeError, IndexError, AttributeError, OSError, subprocess.TimeoutExpired):
        raise SystemExit('HOLD: no reliable snapshot. Check OWNER/REPO, gh access, pagination and GitHub availability.')
    if args.json:
        print(json.dumps(report,sort_keys=True))
        return
    print(f"SHADOW · {args.repo} · @{args.user} · {len(report['items'])} items · no writes")
    for r in report['items']:
        detail = ''
        if 'head' in r:
            detail = f" · {r['head'][:8]} · CI {r['ci']} · threads {r['unresolved']}{'+' if r['partial_threads'] else ''} · E2E {r['e2e']}"
        print(f"{r['view']} #{r['number']} · {r['decision']}{detail} · {'; '.join(r['reasons'])}")
