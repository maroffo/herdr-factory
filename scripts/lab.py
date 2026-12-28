"""One fixed, synthetic supervised Bridles qualification; never a repository adapter."""
import argparse
import hashlib
import json
import os
import re
from pathlib import Path
import shutil
import subprocess
import sys


ROOT = Path.home()/'.local/state/herdr-factory/delivery-lab-v1'
ID = 'factory-sum-v1'
STOP = ROOT.parent/'loops/STOP'
BASE = 'printf "%s\\n" "$(( $1 - $2 ))"\n'
FIX = BASE.replace(' - ',' + ')
TEST = '''set -eu
actual=$(sh sum.sh 2 3)
if [ "$actual" != 5 ]; then echo "sum regression: got $actual"; exit 1; fi
test "$(sh sum.sh 8 0)" = 8
test "$(sh sum.sh -4 3)" = -1
'''


def require(value):
    if not value:
        raise ValueError('incomplete lab evidence')


def exact_int(value,expected):
    return type(value) is int and value==expected


def brief(repo,base):
    return dict(version=1,id=ID,repo=str(repo),target='main',base=base,
        goal='For two trusted small decimal integer literals (no leading zeros), print their sum and a newline, not their difference. Only internal synthetic inputs; no parsing or validation changes.',
        symptom=dict(text='Adding 2 and 3 returns -1',cmd='sh sum.sh 2 3',expect='-1'),
        done=[dict(id='sum',text='2 + 3 is 5, -4 + 3 is -1, adding zero is unchanged.',checks=['unit','examples'])],
        allowed=['sum.sh','tests/sum.sh'],tests=['tests/*'],risk='low',
        red=[dict(tests=['tests/*'],cmd='sh {file}',expect='sum regression: got -1')],
        checks=[dict(name='unit',kind='test',cmd='sh tests/sum.sh'),
                dict(name='examples',kind='accept',cmd='test "$(sh sum.sh 9 2)" = 11 && test "$(sh sum.sh 9 0)" = 9',
                     known_pass='test "$(sh sum.sh 9 0)" = 9',known_fail='test "$(sh sum.sh 9 0)" = 10')])


def events(job):
    return [json.loads(line) for line in (job/'journal.jsonl').read_text().splitlines()]


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def evidence(job,head,closed=False):
    history = events(job)
    expected = ['admit','lease','candidate','red','secrets','check','check','reservations','ask','review','packet']
    if closed:
        expected += ['hold','confirm','close']
    require([e['kind'] for e in history]==expected and re.fullmatch('[a-f0-9]{40}',head))
    def rows(kind):
        return [event['data'] for event in history if event['kind']==kind]
    lease = rows('lease')[0]
    require(exact_int(lease['generation'],1) and exact_int(rows('candidate')[0]['generation'],1) and lease['writer']=='manual')
    require(lease['base']==lease['head']!=head and re.fullmatch('[a-f0-9]{40}',lease['base']))
    require(rows('candidate')[0]['writer']=='manual' and rows('candidate')[0]['files']==2)
    spec = job/'brief.json'
    definition = brief(job.parents[2]/'source',lease['base'])
    require(json.loads(spec.read_bytes())==definition)
    digest = sha(spec)
    require(rows('admit')[0]['mode']=='supervised' and rows('admit')[0]['brief']==digest)
    for kind in ('candidate','red','secrets','check','review','packet'):
        require(all(row['head']==head and row['brief']==digest for row in rows(kind)))
    red = rows('red')[0]
    proof, = red['proofs']
    require(red['outcome']==proof['outcome']=='pass' and proof['test']=='tests/sum.sh' and
            exact_int(proof['before'],1) and exact_int(proof['after'],0))
    require(rows('secrets')[0]['outcome']=='pass' and exact_int(rows('secrets')[0]['findings'],0))
    checks = rows('check')
    require(sorted(c['name'] for c in checks)==['examples','unit'] and
            all(c['outcome']=='pass' and exact_int(c['exit'],0) for c in checks))
    require(next(c for c in checks if c['name']=='examples')['controls']=='pass')
    review = rows('review')[0]
    require(rows('ask')[0]['step']=='review' and rows('ask')[0]['role']=='reviewer')
    require(all(isinstance(value,str) and value.isprintable() and value.strip()==value and value
                for value in (review['model'],review['sandbox'])))
    require(review['role']=='reviewer' and review['verdict']=='approve' and review['blocking']==[])
    require(rows('packet')[0]['sha256']==sha(job/'handoff.md'))
    packet = json.loads((job/'acceptance.json').read_bytes())
    require(packet['job']==ID and packet['mode']=='supervised' and packet['brief']==digest and
            packet['candidate']==head and packet['gaps']==[] and head in (job/'handoff.md').read_text())
    requirement, = packet['requirements']
    require(requirement['id']=='sum' and requirement['outcome']==packet['red']==packet['secrets']=='pass')
    require(sorted(c['check'] for c in requirement['evidence'])==['examples','unit'] and
            all(c['outcome']=='pass' for c in requirement['evidence']))
    for check in definition['checks']:
        item = next(c for c in requirement['evidence'] if c['check']==check['name'])
        require(item['kind']==check['kind'] and exact_int(item['passed'],1) and exact_int(item['runs'],1) and
                item['command_sha256']==hashlib.sha256(check['cmd'].encode()).hexdigest())
        if check['kind']=='accept':
            require(item['controls']=='pass')
    if closed:
        confirm = rows('confirm')[0]
        require(rows('hold')[0]['step']=='confirm' and confirm['brief']==digest and
                confirm['head']==confirm['deployed']==head and confirm['outcome']==confirm['symptom']=='pass')
        require(confirm['detail']['target']==dict(branch='main',commit=head,tip=head))
        require(not os.path.lexists(job/'work'))
    return history


def result(root):
    job = root/'deliver/jobs'/ID
    history = events(job)
    head = history[2]['data']['head']
    require(evidence(job,head,closed=True)==history)
    return dict(status='QUALIFIED_LOCAL_SYNTHETIC',base=history[1]['data']['base'],candidate=head,
                journal_sha256=sha(job/'journal.jsonl'),acceptance_sha256=sha(job/'acceptance.json'))


def unlocked(root):
    stores = [Path.home()/'.local/share/bridles/deliver',root/'deliver']
    if os.environ.get('BRIDLES_DELIVER'):
        stores.append(Path(os.environ['BRIDLES_DELIVER']))
    for path in [STOP,*(s/'stop' for s in stores),root/'deliver/jobs'/ID/'stop']:
        try:
            path.lstat()
        except FileNotFoundError:
            continue
        raise ValueError('stopped')


def rehearse(root):
    hkai = shutil.which('hkai')
    unlocked(root)
    require(hkai and os.path.isabs(hkai))
    require(not os.environ.get('XDG_CONFIG_HOME') or Path(os.environ['XDG_CONFIG_HOME'])==Path.home()/'.config')
    root.mkdir(mode=0o700,parents=True,exist_ok=False)
    repo, state = root/'source',root/'deliver'
    job = state/'jobs'/ID
    work = job/'work'
    repo.mkdir(mode=0o700)
    env = dict(PATH='/usr/bin:/bin:/usr/sbin:/sbin',HOME=str(Path.home()),
               BRIDLES_DELIVER=str(state),GIT_CONFIG_NOSYSTEM='1',GIT_CONFIG_GLOBAL=os.devnull,
               GIT_TERMINAL_PROMPT='0',GIT_ALLOW_PROTOCOL='file')
    def command(args,cwd,timeout=30):
        unlocked(root)
        return subprocess.run(args,cwd=cwd,env=env,stdin=subprocess.DEVNULL,capture_output=True,
                              check=True,timeout=timeout,text=True).stdout.strip()
    def git(where,*args):
        return command(['/usr/bin/git','-c','core.hooksPath=/dev/null','-c','commit.gpgSign=false',
                        '-c','user.name=Factory Lab','-c','user.email=lab@example.invalid',*args],where)
    def deliver(*args):
        print('Lab:',args[0],flush=True)
        return command([hkai,'deliver',*args],root,600)
    git(repo,'init','--template=','-q','-b','main')
    (repo/'sum.sh').write_text(BASE)
    git(repo,'add','sum.sh')
    git(repo,'commit','-qm','Seed arithmetic regression')
    base = git(repo,'rev-parse','HEAD')
    require(not git(repo,'remote') and command(['/bin/sh','sum.sh','2','3'],repo)=='-1')
    spec = root/'brief.json'
    spec.write_text(json.dumps(brief(repo,base)))
    deliver('run','--job',str(spec))
    require([e['kind'] for e in events(job)]==['admit','lease'] and events(job)[1]['data']['generation']==1)
    require(work.resolve()==work and git(work,'rev-parse','HEAD')==base and not git(work,'status','--porcelain'))
    (work/'sum.sh').write_text(FIX)
    (work/'tests').mkdir()
    (work/'tests/sum.sh').write_text(TEST)
    git(work,'add','sum.sh','tests/sum.sh')
    git(work,'commit','-qm','Add the operands and cover signed and zero cases')
    head = git(work,'rev-parse','HEAD')
    require(git(work,'rev-parse','HEAD^')==base)
    require(git(work,'ls-tree','-r','--name-only',head)=='sum.sh\ntests/sum.sh')
    require(git(work,'show',head+':sum.sh')==FIX.strip() and git(work,'show',head+':tests/sum.sh')==TEST.strip())
    deliver('submit',ID,'--generation','1')
    deliver('run',ID)
    before = evidence(job,head)
    deliver('run',ID)
    require(before==evidence(job,head))
    require(not git(repo,'remote') and not git(repo,'status','--porcelain') and git(repo,'rev-parse','HEAD')==base)
    require(git(work,'rev-parse','HEAD')==head and not git(work,'status','--porcelain'))
    git(repo,'fetch','--no-tags',str(work),head)
    git(repo,'merge','--ff-only',head)
    require(git(repo,'rev-parse','HEAD')==head and command(['/bin/sh','sum.sh','2','3'],repo)=='5')
    command(['/bin/sh','tests/sum.sh'],repo)
    deliver('confirm',ID,'--deployed',head)
    deliver('close',ID)
    require(events(job)[:len(before)]==before)
    return result(root)


def run(argv):
    parser = argparse.ArgumentParser(prog='factory lab')
    parser.add_argument('action',choices=['status','run'],default='status',nargs='?')
    parser.add_argument('--synthetic',action='store_true')
    args = parser.parse_args(argv)
    if (args.action=='run')!=args.synthetic:
        parser.error('run requires --synthetic and may incur reviewer model charges')
    try:
        if args.action=='run':
            record = rehearse(ROOT)
        elif not ROOT.exists():
            print('NOT_RUN: supervised local synthetic lab')
            return
        else:
            record = result(ROOT)
        print(record['status'],record['candidate'],'· historical lab evidence only, not repository authorization')
    except (OSError,ValueError,TypeError,KeyError,IndexError,subprocess.SubprocessError):
        sys.exit('HOLD: inspect the private delivery lab, controller and journal. No automatic replay.')
