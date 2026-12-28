"""Private Node CLI differential trials. No checkout, delivery or remote mutations."""
import argparse
import fcntl
import hashlib
import io
import json
import os
import selectors
import time
from pathlib import Path
import re
import runpy
import secrets
import subprocess
import sys
import tarfile
import tempfile


loops = runpy.run_path(str(Path(__file__).with_name('loops.py')))
require, load, save = (loops[k] for k in ('require','load','save'))
STATE, POLICY, worker = (loops[k] for k in ('STATE','POLICY','worker'))


def digest(value):
    return hashlib.sha256(loops['encoded'](value)).hexdigest()


def inputs(key):
    job = load(STATE/(key+'.job'))
    receipt = load(loops['patch_path'](job['subject']))
    grant = load(loops['grant_for'](key))
    require(receipt['status']=='PATCH_DRAFT' and receipt['key']==job['key']==key and
            receipt['subject']==job['subject'] and grant==receipt['grant'])
    worker['validate'](grant,job,digest(job))
    return job,receipt


def validate(spec,receipt):
    require(set(spec)=={'patch_sha256','image','entry','cases'})
    require(spec['patch_sha256']==digest(receipt) and re.fullmatch('sha256:[a-f0-9]{64}',spec['image']))
    require(spec['entry'] in receipt['grant']['files'] and spec['entry'].endswith(('.js','.cjs','.mjs')))
    cases = spec['cases']
    require(isinstance(cases,list) and 2<=len(cases)<=8)
    for case in cases:
        require(set(case)=={'stdin','before','after'} and all(isinstance(s,str) and len(s.encode())<=4096 for s in case.values()))
    require(len({c['stdin'] for c in cases})==len(cases))
    require({c['before']==c['after'] for c in cases}=={True,False})


def archive(files,patch,stdin):
    # Only ordinary files from the validated grant, plus two reserved dot files.
    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer,mode='w') as stream:
        for name,value in {**files,'.input':stdin,'.change':patch}.items():
            info = tarfile.TarInfo(name)
            raw = value.encode()
            info.size = len(raw)
            stream.addfile(info,io.BytesIO(raw))
    return buffer.getvalue()


DOCKER = ['docker','--host=unix:///var/run/docker.sock']


def docker(*args):
    return subprocess.run([*DOCKER,*args],input=b'',capture_output=True,check=True,timeout=15).stdout


# Apply only in the candidate container. No files are copied back to the host.
SCRIPT = '''set -eu
/usr/bin/tar -xf -
if [ -s .change ]; then
  /usr/bin/git apply --no-index --check .change
  /usr/bin/git apply --no-index .change
fi
rm .change
exec /usr/local/bin/node "$1" <.input
'''


def execute(spec,files,patch,stdin,name,guard):
    payload = archive(files,patch,stdin)
    created = docker('create','--name',name,'--pull=never','--network=none','--read-only',
        '--user=65534:65534','--cap-drop=ALL','--security-opt=no-new-privileges',
        '--pids-limit=32','--memory=256m','--memory-swap=256m','--cpus=1','--log-driver=none',
        '--tmpfs=/work:rw,noexec,nosuid,nodev,size=16m,mode=1777','--workdir=/work',
        '--ulimit=fsize=1048576:1048576','--env=HOME=/work','--entrypoint=/bin/sh','-i',
        spec['image'],'-c',SCRIPT,'trial',spec['entry']).decode().strip()
    require(re.fullmatch('[a-f0-9]{64}',created))
    try:
        # Bound attached output even if the program never stops writing.
        with tempfile.TemporaryFile() as incoming:
            incoming.write(payload)
            incoming.seek(0)
            guard()
            with subprocess.Popen([*DOCKER,'start','-ai',created],stdin=incoming,stdout=subprocess.PIPE,
                                  stderr=subprocess.DEVNULL) as proc:
                deadline = time.monotonic()+15
                out = bytearray()
                try:
                    with selectors.DefaultSelector() as selector:
                        selector.register(proc.stdout,selectors.EVENT_READ)
                        while True:
                            require(selector.select(max(0,deadline-time.monotonic())))
                            chunk = os.read(proc.stdout.fileno(),4097)
                            if not chunk:
                                break
                            out.extend(chunk)
                            require(len(out)<=4096)
                    require(proc.wait(timeout=max(0,deadline-time.monotonic()))==0)
                finally:
                    if proc.poll() is None:
                        proc.kill()
        require(docker('inspect','--format','{{.State.Status}}:{{.State.ExitCode}}:{{.State.OOMKilled}}',created).strip()==b'exited:0:false')
        return bytes(out)
    finally:
        docker('rm','-f',created)


def check_image(image):
    info, = json.loads(docker('image','inspect',image))
    require(info['Id']==image and not info['Config'].get('Volumes') and not info['Config'].get('Healthcheck'))


def trial(key,expected):
    job,receipt = inputs(key)
    grant = receipt['grant']
    profile = POLICY.parent/'trials'/(key+'.json')
    spec = load(profile)
    validate(spec,receipt)
    require(digest(spec)==expected)
    policy = loops['policy']()
    result = STATE/(key+'.trial')
    require(not result.is_symlink() and not result.exists())
    def guard():
        loops['check_stop']()
        require(loops['policy']()==policy and inputs(key)==(job,receipt) and load(profile)==spec)
    def fresh():
        guard()
        loops['current'](job,policy)
        worker['base_current'](loops['github'],grant)
        guard()
    fresh()
    check_image(spec['image'])
    files = worker['sources'](loops['github'],grant)
    require(set(files)==set(grant['files']))
    # Never execute opaque receipt diff bytes. Rebuild the only permitted diff from
    # pinned base blobs and validated, in-scope writer replacements.
    patch = worker['render'](files,json.dumps(receipt.get('replacements')),loops['unique'])
    require(patch==receipt['patch'])
    fresh()
    record = dict(key=key,status='TRIAL_PENDING',profile=expected,base=grant['base'],patch_sha256=digest(receipt),
                  prefix='factory-trial-'+secrets.token_hex(10),observations=[])
    save(result,record)
    for phase in ('before','after'):
        for index,case in enumerate(spec['cases']):
            guard()
            output = execute(spec,files,patch if phase=='after' else '',case['stdin'],
                             f"{record['prefix']}-{phase}-{index}",guard)
            ok = output==case[phase].encode()
            record['observations'].append(dict(phase=phase,index=index,matched=ok,stdout_sha256=hashlib.sha256(output).hexdigest()))
            if not ok:
                save(result,dict(record,status='TRIAL_FAILED'))
                return 'TRIAL_FAILED'
    fresh()
    save(result,dict(record,status='TRIAL_PASSED'))
    return 'TRIAL_PASSED'


def preflight(key,expected):
    # This is an offline draft check only. No signatures, admission, handoff or fallback.
    job,receipt = inputs(key)
    result = load(STATE/(key+'.trial'))
    require(result['status']=='TRIAL_PASSED' and result['key']==key and result['patch_sha256']==digest(receipt))
    profile = POLICY.parent/'trials'/(key+'.json')
    require(result['profile']==digest(load(profile)))
    brief = load(POLICY.parent/'trials'/(key+'.brief.json'))
    require(digest(brief)==expected and brief['repo']=='https://github.com/'+job['repo'] and
            brief['base']==receipt['grant']['base'] and brief['issue']=='#'+str(job['number']))
    p = loops['policy']()
    loops['current'](job,p)
    worker['base_current'](loops['github'],receipt['grant'])
    with tempfile.TemporaryDirectory() as work:
        path = Path(work)/'brief.json'
        path.write_bytes(loops['encoded'](brief))
        require(loops['policy']()==p and inputs(key)==(job,receipt))
        require(result['profile']==digest(load(profile)) and load(POLICY.parent/'trials'/(key+'.brief.json'))==brief)
        loops['check_stop']()
        run = subprocess.run(['hkai','deliver','preflight',str(path)],cwd=work,capture_output=True,timeout=30)
    return 'OFFLINE_DRAFT_CHECKED' if run.returncode==0 else 'BRIDLES_HOLD'


def run(argv):
    parser = argparse.ArgumentParser(prog='factory trial')
    parser.add_argument('action',choices=['plan','run','preflight','status'])
    parser.add_argument('key')
    parser.add_argument('--digest')
    args = parser.parse_args(argv)
    key = args.key
    try:
        require(re.fullmatch('[a-f0-9]{24}',key))
        if args.action=='status':
            record = load(STATE/(key+'.trial'))
            print(record['status'],'· local trial only · not delivery approval')
            return
        if args.action=='plan':
            job,receipt = inputs(key)
            print('Private patch:',job['repo'],job['number'],receipt['grant']['base'])
            print('patch_sha256:',digest(receipt))
            for suffix in ('.json','.brief.json'):
                path = POLICY.parent/'trials'/(key+suffix)
                if path.exists():
                    print(path.name,digest(load(path)))
            return
        require(args.digest and re.fullmatch('[a-f0-9]{64}',args.digest))
        with (STATE/'scheduler.lock').open('a') as lock:
            fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
            outcome = (trial if args.action=='run' else preflight)(key,args.digest)
        print(outcome,'· not delivery approval')
        if outcome in ('TRIAL_FAILED','BRIDLES_HOLD'):
            raise SystemExit(1)
    except loops['ERRORS']:
        sys.exit('HOLD: verify controller, scope, profile, freshness, local runtime and pending trial. No fallback.')
