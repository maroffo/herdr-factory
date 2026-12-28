"""GitHub shadow discovery. No model calls, writes or checkout."""
import hashlib
import json
import re
import subprocess


PR_FIELDS = '''
  author { __typename login } isDraft headRefOid baseRefOid mergeable reviewDecision
  headRepository { id } headRefName baseRefName
  reviewRequests(first:50) { pageInfo { hasNextPage } nodes { id requestedReviewer { __typename ... on User { login } } } }
  reviews(first:50) { pageInfo { hasNextPage } nodes { author { login } commit { oid } state } }
  reviewThreads(first:50) { pageInfo { hasNextPage } nodes { isResolved } }
  commits(last:1) { nodes { commit { oid statusCheckRollup { state } } } }
'''
ISSUE_FIELDS = '''
  updatedAt assignees(first:1) { totalCount }
  blockedBy(first:25) { totalCount nodes { state } }
  closedByPullRequestsReferences(first:1) { totalCount }
'''


def text_digest(data):
    return hashlib.sha256(json.dumps([data['title'],data['body'] or '']).encode()).hexdigest()


def fetch(repo, connection, before_request=None, bind_inputs=False):
    owner, name = repo.split('/')
    fields = PR_FIELDS if connection == 'pullRequests' else ISSUE_FIELDS
    if bind_inputs:
        fields += ' title body updatedAt '
    query = '''query($owner:String!, $name:String!, $after:String) {
      repository(owner:$owner, name:$name) { id nameWithOwner
        %s(first:25, after:$after, states:OPEN, orderBy:{field:CREATED_AT,direction:ASC}) {
          totalCount pageInfo { hasNextPage endCursor } nodes { id number %s }
        }
      }
    }''' % (connection, fields)
    return pages(query, ['-f','owner='+owner,'-f','name='+name], ('repository',), connection, repo, before_request)


def pages(query, variables, path, connection, repo=None, before_request=None):
    cursor = expected = repo_id = None
    nodes = {}
    while True:
        args = ['gh','api','graphql','--hostname','github.com','-f','query='+query,*variables]
        if cursor:
            args += ['-f','after='+cursor]
        if before_request:
            before_request()
        p = subprocess.run(args,capture_output=True,text=True,timeout=20)
        if p.returncode:
            raise ValueError('GitHub query failed')
        page = json.loads(p.stdout)
        if page.get('errors'):
            raise ValueError('Partial response')
        repository = page['data']
        for field in path:
            repository = repository[field]
        if not repository['id'] or (repo and repository['nameWithOwner'].lower() != repo.lower()):
            raise ValueError('Repository changed')
        chunk = repository[connection]
        if repo_id is None:
            repo_id, expected = repository['id'], chunk['totalCount']
        if repo_id != repository['id'] or expected != chunk['totalCount']:
            raise ValueError('Inventory changed')
        before = len(nodes)
        for item in chunk['nodes']:
            if not item['id']:
                raise ValueError('Missing node identity')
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
    stable = not reasons and not partial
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
                stable=stable, mergeable=pr['mergeable'], review_decision=pr['reviewDecision'],
                request_ids=[] if owned else sorted(n['id'] for n in requests['nodes']
                    if n.get('id') and (n.get('requestedReviewer') or {}).get('__typename')=='User'
                    and n['requestedReviewer'].get('login','').lower()==user),
                e2e='UNVERIFIED', decision='HOLD' if reasons else 'PROPOSE_REVIEW', reasons=reasons)


def classify_issue(issue):
    reasons = []
    blocked = issue.get('blockedBy')
    if not blocked or blocked['totalCount'] != len(blocked['nodes']) or any(
            n['state'] != 'CLOSED' for n in blocked['nodes']):
        reasons.append('open blocker or incomplete dependency coverage')
    if issue['assignees']['totalCount'] != 0:
        reasons.append('assigned or unknown owner')
    if issue['closedByPullRequestsReferences']['totalCount'] != 0:
        reasons.append('closing PR or incomplete linkage')
    return dict(view='backlog', id=issue['id'], number=issue['number'], updated=issue['updatedAt'],
                decision='HOLD' if reasons else 'OBSERVE',
                reasons=reasons or ['triage needed: ownership, scope, dependencies and E2E criteria'])


def classify_repo(identity, repo, prs, issues, view, user):
    # Branch names alone are not identities: ignore fork branches and self edges.
    heads = {}
    for pr in prs:
        if (pr.get('headRepository') or {}).get('id') == identity and pr.get('headRefName'):
            heads.setdefault(pr['headRefName'], []).append(pr['number'])
    items = []
    for pr in prs:
        row = classify_pr(pr,user.lower())
        if not row or view not in ('scan', row['view']):
            continue
        parents = sorted(n for n in heads.get(pr.get('baseRefName'), []) if n != pr['number'])
        row['possible_parents'] = parents
        if parents and row['view'] == 'prs':
            row['reasons'].append('check stacked base: ' + ', '.join(f'#{n}' for n in parents))
        items.append(row)
    items.extend(map(classify_issue,issues))
    return [dict(row,repo=repo,repository_id=identity) for row in items]


def scan_repo(repo, view, user, identity=None, *, before_request=None, bind_inputs=False):
    prs, issues = [], []
    if view != 'backlog':
        found, prs = fetch(repo,'pullRequests',before_request,bind_inputs)
        if identity and identity != found:
            raise ValueError('Repository changed')
        identity = found
    if view in ('scan','backlog'):
        found, issues = fetch(repo,'issues',before_request,bind_inputs)
        if identity and identity != found:
            raise ValueError('Repository changed')
        identity = found
    items = classify_repo(identity,repo,prs,issues,view,user)
    if bind_inputs:
        sources = {node['id']:node for node in prs+issues}
        for item in items:
            node = sources[item['id']]
            item.update(text_digest=text_digest(node), text_updated=node['updatedAt'])
    return identity, items


def scan_org(owner, view, user):
    query = '''query($owner:String!, $after:String) {
      organization(login:$owner) { id repositories(first:50, after:$after, isArchived:false,
        orderBy:{field:NAME,direction:ASC}) {
        totalCount pageInfo { hasNextPage endCursor } nodes { id nameWithOwner }
      } }
    }'''
    identity, repos = pages(query,['-f','owner='+owner],('organization',),'repositories')
    if len(repos) > 30:
        raise ValueError('Organization exceeds scan budget')
    items = []
    for repo in repos:
        name = repo['nameWithOwner']
        if name.split('/')[0].lower() != owner.lower():
            raise ValueError('Organization mismatch')
        items.extend(scan_repo(name,view,user,repo['id'])[1])
    return identity, items, {'visible_repositories':len(repos)}


def scan_project(owner, number, view, user):
    fragments = ''
    if view != 'backlog':
        fragments += ' ... on PullRequest { ' + PR_FIELDS + ' }'
    if view in ('scan','backlog'):
        fragments += ' ... on Issue { ' + ISSUE_FIELDS + ' }'
    query = '''query($owner:String!, $number:Int!, $after:String) {
      organization(login:$owner) { projectV2(number:$number) { id items(first:25, after:$after) {
        totalCount pageInfo { hasNextPage endCursor }
        nodes { id isArchived content { __typename
          ... on PullRequest { id number state repository { id nameWithOwner isArchived } }
          ... on Issue { id number state repository { id nameWithOwner isArchived } }
          %s
        } }
      } } }
    }''' % fragments
    identity, entries = pages(query,['-f','owner='+owner,'-F','number='+number],
                              ('organization','projectV2'),'items')
    groups, seen = {}, {}
    for entry in entries:
        if entry['isArchived'] is True:
            continue
        if entry['isArchived'] is not False:
            raise ValueError('Project item visibility unknown')
        node = entry['content']
        if not node:
            raise ValueError('Project item inaccessible')
        kind = node['__typename']
        if kind == 'DraftIssue':
            continue
        if kind not in ('PullRequest','Issue') or not node['id'] or not node['repository']['id']:
            raise ValueError('Unknown project content')
        if seen.setdefault(node['id'],node) != node:
            raise ValueError('Project content changed')
    for node in seen.values():
        repo = node['repository']
        if node['state'] != 'OPEN' or repo['isArchived']:
            continue
        prs, issues = groups.setdefault((repo['id'],repo['nameWithOwner']), ([],[]))
        if node['__typename'] == 'PullRequest' and view != 'backlog':
            prs.append(node)
        elif node['__typename'] == 'Issue' and view in ('scan','backlog'):
            issues.append(node)
    items = []
    for (rid, name), (prs, issues) in groups.items():
        items.extend(classify_repo(rid,name,prs,issues,view,user))
    return identity, items, {'project_items':len(entries),'dependency_scope':'visible project items only'}


def scan(repo, view, user):
    if not re.fullmatch(r'[A-Za-z0-9-]+',user):
        raise ValueError('Invalid login')
    report = dict(mode='shadow',repo=repo,user=user)
    if re.fullmatch(r'[A-Za-z0-9-]+/[A-Za-z0-9_.-]+',repo):
        report['repository_id'], items = scan_repo(repo,view,user)
    elif re.fullmatch(r'org:[A-Za-z0-9-]+',repo):
        report['organization_id'], items, report['coverage'] = scan_org(repo[4:],view,user)
    elif re.fullmatch(r'project:[A-Za-z0-9-]+/[1-9][0-9]*',repo):
        owner,number = repo[8:].split('/')
        report['project_id'], items, report['coverage'] = scan_project(owner,number,view,user)
    else:
        raise ValueError('Invalid scope')
    report['items'] = sorted(items,key=lambda r:(r['repo'],r['view'],r['number']))
    return report


def run(args):
    try:
        report = scan(args.repo,args.command,args.user)
    except (ValueError, KeyError, TypeError, IndexError, AttributeError, OSError, subprocess.TimeoutExpired):
        raise SystemExit('HOLD: no reliable snapshot. Check scope, gh permissions, pagination and the 30-repository org limit.')
    if args.json:
        print(json.dumps(report,sort_keys=True))
        return
    coverage = report.get('coverage',{})
    scope = ''
    if 'project_items' in coverage:
        scope = f" · {coverage['project_items']} project entries (project-only dependencies)"
    if 'visible_repositories' in coverage:
        scope = f" · {coverage['visible_repositories']} visible repositories"
    print(f"SHADOW · {args.repo} · @{args.user}{scope} · {len(report['items'])} items · no writes")
    for r in report['items']:
        detail = ''
        if 'head' in r:
            detail = f" · {r['head'][:8]} · CI {r['ci']} · threads {r['unresolved']}{'+' if r['partial_threads'] else ''} · E2E {r['e2e']}"
        print(f"{r['view']} {r['repo']}#{r['number']} · {r['decision']}{detail} · {'; '.join(r['reasons'])}")
