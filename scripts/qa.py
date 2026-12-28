"""Local QA evidence, never authority to deliver. Profiles are operator-installed."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import runpy
import signal
import subprocess
import sys
import tempfile
import time
import uuid


HERE = Path(__file__).resolve().parent
PROFILES = Path.home()/'.config/herdr-factory/qa'
STATE = Path.home()/'.local/state/herdr-factory/qa'
TOKEN = re.compile(r'[a-zA-Z0-9][a-zA-Z0-9_.-]{0,79}')
RUNNERS = ('native','playwright','argent','noca-lite')
TTL = 86400


class Blocked(Exception):
    pass


def require(condition, reason):
    if not condition:
        raise Blocked(reason)


def digest(blob):
    return hashlib.sha256(blob).hexdigest()


def encode(data):
    return json.dumps(data,sort_keys=True,allow_nan=False).encode()


def unique(pairs):
    require(len(dict(pairs)) == len(pairs), 'duplicate JSON key')
    return dict(pairs)


def parse(blob):
    require(len(blob) <= 65536, 'oversized JSON')
    return json.loads(blob,object_pairs_hook=unique)


def git(*args):
    return subprocess.check_output(['git',*args],stderr=subprocess.DEVNULL,timeout=10)


def candidate():
    root = Path(os.fsdecode(git('rev-parse','--show-toplevel')).strip()).resolve()
    head = git('rev-parse','--verify','HEAD').decode().strip()
    require(not git('status','--porcelain','--untracked-files=no','--ignore-submodules=none'),
            'tracked changes: test a clean candidate')
    return root, head


def private_file(path):
    info = path.lstat()
    require(path.is_file() and not path.is_symlink() and info.st_uid == os.getuid()
            and not info.st_mode & 0o022, 'expected an owner-controlled regular file')
    return path.read_bytes()


def profile_for(root, name):
    if name:
        require(TOKEN.fullmatch(name), 'invalid profile')
        return name
    if root == HERE.parent:
        return 'factory-cli'
    choices = [p.stem for p in PROFILES.glob('*.json') if TOKEN.fullmatch(p.stem)
               and parse(private_file(p)).get('repo') == str(root)]
    require(len(choices)==1, 'select one approved profile for this checkout')
    return choices[0]


def plan(name):
    root, head = candidate()
    name = profile_for(root,name)
    if name == 'factory-cli':
        require(root == HERE.parent, 'factory-cli is only for the installed factory checkout')
        files = {f:git('cat-file','blob',head+':scripts/'+f) for f in ('factory','discovery.py','qa_cli.py')}
        require(all((HERE/f).read_bytes() == blob for f,blob in files.items()), 'installed CLI differs from candidate')
        suite = runpy.run_path(str(HERE/'qa_cli.py'))
        build = 'sha256:'+digest(encode({k:digest(v) for k,v in files.items()}))
        data = dict(runner='native',target='local-synthetic-github',build=build,journeys=suite['CASES'])
        driver = lambda run: dict(run=run, commit=head, build=build, target=data['target'],
                                  observed=suite['exercise'](files), cleanup=True)
    else:
        data = parse(private_file(PROFILES/(name+'.json')))
        require(set(data)=={'repo','commit','build','target','runner','driver','driver_sha256','journeys'},
                'invalid profile fields')
        require(data['repo']==str(root) and data['commit']==head,'profile does not match this checkout and HEAD')
        require(data['runner'] in RUNNERS and TOKEN.fullmatch(data['target']) and
                re.fullmatch(r'sha256:[a-f0-9]{64}',data['build']), 'invalid runner, target or build digest')
        path = Path(data['driver'])
        require(path.is_absolute() and root not in path.resolve().parents and os.access(path,os.X_OK),
                'untrusted driver location')
        executable = private_file(path)
        require(digest(executable)==data['driver_sha256'], 'changed QA driver')
        driver = lambda run: execute(executable,run,[j['id'] for j in data['journeys']])
    cases = data['journeys']
    require(isinstance(cases,list) and 2 <= len(cases) <= 64 and
            all(set(j)=={'id','kind','expected'} and TOKEN.fullmatch(j['id']) and TOKEN.fullmatch(j['expected']) for j in cases)
            and len({j['id'] for j in cases})==len(cases) and {j['kind'] for j in cases}=={'success','failure'},
            'require unique success and failure journeys')
    result = {k:data[k] for k in ('runner','target','build','journeys')}
    result.update(profile=name,commit=head,plan_hash=digest(encode([name,head,data])))
    return result, driver


def execute(executable, run, ids):
    # Run the verified bytes, never resolve the operator's mutable path again.
    # Do not feed expected outcomes, commit or build to the observing driver.
    with tempfile.TemporaryDirectory() as work, tempfile.TemporaryFile() as output:
        path = Path(work)/'driver'
        path.write_bytes(executable)
        path.chmod(0o500)
        with subprocess.Popen([str(path)],stdin=subprocess.PIPE,stdout=output,stderr=subprocess.DEVNULL,
                              cwd=work,start_new_session=True,env={'HOME':work,'PATH':'/usr/bin:/bin:/usr/local/bin:/opt/homebrew/bin'}) as proc:
            try:
                proc.communicate(encode(dict(run=run,journeys=ids)),timeout=90)
            except subprocess.TimeoutExpired:
                os.killpg(proc.pid,signal.SIGKILL)
                raise Blocked('timeout; reconcile target before retrying')
            require(proc.returncode==0,'driver failed; reconcile target before retrying')
            output.seek(0)
            return parse(output.read(65537))


def evaluate(spec, run, response):
    required = {'run','commit','target','build','cleanup','observed'}
    if spec['runner']=='noca-lite':
        required.add('controller_http')
    require(set(response)==required,'incomplete driver result')
    require(response['run']==run and all(response[k]==spec[k] for k in ('commit','target','build')),
            'wrong run, commit, build or target')
    require(response['cleanup'] is True,'cleanup not confirmed')
    observed = response['observed']
    expected = {j['id']:j['expected'] for j in spec['journeys']}
    require(isinstance(observed,dict) and observed.keys()==expected.keys() and
            all(TOKEN.fullmatch(value) for value in observed.values()), 'missing or malformed observations')
    if spec['runner']=='noca-lite':
        codes = response['controller_http']
        require(isinstance(codes,dict) and codes.keys()==expected.keys() and
                all(isinstance(seq,list) and 1 <= len(seq) <= 64 and
                    all(type(code) is int and 200 <= code < 300 for code in seq)
                    for seq in codes.values()), 'NOCA Lite controller error or missing status evidence')
    return 'READY_FOR_REVIEW' if expected==observed else 'FAILED'


def store(path, content):
    with path.open('xb') as f:
        os.fchmod(f.fileno(),0o600)
        f.write(encode(content))
        f.flush()
        os.fsync(f.fileno())


def collect(spec, driver):
    STATE.mkdir(parents=True,mode=0o700,exist_ok=True)
    run = uuid.uuid4().hex
    pending = STATE/(spec['target']+'.pending')
    started = int(time.time())
    try:
        store(pending,dict(run=run,started=started,**spec))
    except FileExistsError:
        raise Blocked('target busy or unresolved intent; inspect the local .pending file')
    response = driver(run)
    status = evaluate(spec,run,response)
    require(plan(spec['profile'])[0]==spec,'plan or candidate changed during QA')
    receipt = {**spec,**response,'status':status,'started':started,'finished':int(time.time())}
    store(STATE/(run+'.json'),receipt)
    pointer = STATE/(run+'.tmp')
    store(pointer,dict(run=run))
    pointer.replace(STATE/(spec['target']+'.latest'))
    pending.unlink()
    return receipt


def verify(spec, run):
    require(isinstance(run,str) and re.fullmatch('[a-f0-9]{32}',run),'invalid run ID')
    require(not (STATE/(spec['target']+'.pending')).exists(), 'unresolved intent on this target')
    latest = parse(private_file(STATE/(spec['target']+'.latest')))
    require(latest=={'run':run}, 'superseded evidence for this target')
    receipt = parse(private_file(STATE/(run+'.json')))
    fields = {'run','commit','target','build','cleanup','observed'}
    if spec['runner']=='noca-lite':
        fields.add('controller_http')
    require(set(receipt)==set(spec)|fields|{'status','started','finished'} and
            all(receipt[k]==v for k,v in spec.items()),'stale or mismatched plan')
    require(type(receipt['started']) is int and type(receipt['finished']) is int and
            time.time()-TTL <= receipt['started'] <= receipt['finished'] <= time.time(), 'stale or invalid evidence window')
    status = evaluate(spec,run,{k:receipt[k] for k in fields})
    require(receipt['status']==status,'inconsistent result')
    return receipt


def run(argv):
    parser = argparse.ArgumentParser(prog='factory qa')
    parser.add_argument('action',choices=['plan','run','verify'])
    parser.add_argument('profile',nargs='?')
    parser.add_argument('receipt',nargs='?')
    parser.add_argument('--json',action='store_true')
    parser.add_argument('--plan-hash')
    args = parser.parse_args(argv)
    try:
        require(args.action=='plan' or args.profile,'specify a profile')
        require((args.action=='verify')==bool(args.receipt),'verify requires a profile and run ID')
        spec, driver = plan(args.profile)
        require(args.plan_hash is None or args.plan_hash==spec['plan_hash'],'plan changed since confirmation')
        if args.action=='plan':
            result = dict(status='PLANNED',**spec)
        elif args.action=='run':
            result = collect(spec,driver)
        else:
            result = verify(spec,args.receipt)
    except Blocked as error:
        result = dict(status='BLOCKED',reason=str(error))
    except (OSError,ValueError,TypeError,KeyError,AttributeError,subprocess.SubprocessError):
        result = dict(status='BLOCKED',reason='Check Git checkout, profile, driver, pending intent and receipt.')
    if args.json:
        print(json.dumps(result,sort_keys=True))
    elif result['status']=='BLOCKED':
        print('BLOCKED:',result['reason'],file=sys.stderr)
    else:
        print(result['status'],spec['profile'],spec['runner'],spec['target'],spec['commit'],spec['build'])
        for case in spec['journeys']:
            print(case['kind'],case['id'],'expected:',case['expected'],'observed:',result.get('observed',{}).get(case['id'],'-'))
        if result.get('run'):
            print('Run:',result['run'],'· cleanup confirmed · not delivery approval')
    if result['status'] in ('BLOCKED','FAILED'):
        sys.exit(1)
