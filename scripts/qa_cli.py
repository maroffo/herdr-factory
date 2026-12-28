"""Local factory CLI journeys with a synthetic GitHub transport. No credentials or network."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile


CASES = [dict(id='scan', kind='success', expected='one-open-issue'),
         dict(id='partial', kind='failure', expected='hold-no-snapshot')]


def exercise(files):
    issue = dict(id='I1', number=7, updatedAt='2026-01-01T00:00:00Z',
                 blockedBy=dict(totalCount=0,nodes=[]),assignees=dict(totalCount=0),
                 closedByPullRequestsReferences=dict(totalCount=0))
    data = dict(data=dict(repository=dict(id='R1',nameWithOwner='demo/app',issues=dict(
        totalCount=1, nodes=[issue], pageInfo=dict(hasNextPage=False,endCursor=None)))))
    results = {}
    with tempfile.TemporaryDirectory() as work:
        root = Path(work)
        for name, blob in files.items():
            (root/name).write_bytes(blob)
        gh = root/'gh'
        gh.write_text('#!/bin/sh\n[ "$1" = api ] && [ "$2" = graphql ] || exit 2\ncat "$HOME/response.json"\n')
        gh.chmod(0o700)
        for case in CASES:
            if case['id']=='partial':
                data['errors']=[{'type':'FORBIDDEN'}]
            (root/'response.json').write_text(json.dumps(data))
            p = subprocess.run([sys.executable,'-I','-B',str(root/'factory'),'backlog','demo/app','--json'],
                               cwd=work,env={'HOME':work,'PATH':work+':/usr/bin:/bin'},
                               text=True,capture_output=True,timeout=10)
            if case['id']=='scan':
                rows = json.loads(p.stdout)['items'] if p.returncode==0 else []
                good = len(rows)==1 and rows[0]['decision']=='OBSERVE' and rows[0]['number']==7 and rows[0]['repo']=='demo/app'
                results['scan'] = 'one-open-issue' if good else 'unexpected-inventory'
            else:
                held = p.returncode!=0 and not p.stdout and p.stderr.startswith('HOLD:')
                results['partial'] = 'hold-no-snapshot' if held else 'partial-not-rejected'
    return results


if __name__ == '__main__':
    base = Path(__file__).resolve().parent
    observed = exercise({name:(base/name).read_bytes() for name in ('factory','discovery.py')})
    print(json.dumps(observed,sort_keys=True))
    sys.exit(0 if observed == {case['id']:case['expected'] for case in CASES} else 1)
