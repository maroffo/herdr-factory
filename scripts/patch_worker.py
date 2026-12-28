"""Generate private patch artifacts. Neither check out nor execute candidate code."""
import base64
import difflib
import hashlib
import json
import re


def require(ok):
    if not ok:
        raise ValueError('invalid writer input')


def validate(grant, job, digest):
    require(set(grant)=={'repo','subject','base','files','job_sha256'})
    require(job['status']=='DRAFT' and job['action']=='plan')
    require(grant['repo']==job['repo'] and grant['subject']==job['subject'] and grant['job_sha256']==digest)
    require(re.fullmatch('[a-f0-9]{40}',grant['base']))
    paths = grant['files']
    require(isinstance(paths,list) and 1<=len(paths)<=6 and len(set(paths))==len(paths))
    for path in paths:
        require(len(path)<=200 and re.fullmatch(r'(?:[A-Za-z0-9_][A-Za-z0-9_.-]*/){0,5}[A-Za-z0-9_][A-Za-z0-9_.-]*',path))


def base_current(get, grant):
    # GitHub's commits collection defaults to the current default branch.
    commits = get('repos/'+grant['repo']+'/commits?per_page=1')
    require(len(commits)==1 and commits[0]['sha']==grant['base'])
    return commits[0]['commit']['tree']['sha']


def text(value):
    require(isinstance(value,str) and 0<len(value.encode())<=16000 and value.endswith('\n'))
    require(all(c in '\t\n' or (ord(c)>=32 and c not in '\x7f\x85\u2028\u2029') for c in value))
    return value


def sources(get,grant):
    root = base_current(get,grant)
    prefix = 'repos/'+grant['repo']+'/git/'
    trees, files = {}, {}
    for path in grant['files']:
        tree = root
        parts = path.split('/')
        for index,name in enumerate(parts):
            require(re.fullmatch('[a-f0-9]{40}',tree))
            if tree not in trees:
                response = get(prefix+'trees/'+tree)
                require(response['sha']==tree and response['truncated'] is False)
                trees[tree] = response['tree']
            entry, = [e for e in trees[tree] if e['path']==name]
            tree = entry['sha']
            if index<len(parts)-1:
                require(entry['type']=='tree' and entry['mode']=='040000')
        require(entry['type']=='blob' and entry['mode'] in ('100644','100755') and 0<entry['size']<=16000)
        require(re.fullmatch('[a-f0-9]{40}',tree))
        blob = get(prefix+'blobs/'+tree)
        require(blob['encoding']=='base64' and blob['sha']==tree)
        raw = base64.b64decode(blob['content'].replace('\n',''),validate=True)
        require(len(raw)==entry['size'] and hashlib.sha1(f'blob {len(raw)}\0'.encode()+raw).hexdigest()==tree)
        files[path] = text(raw.decode())
    require(sum(len(v.encode()) for v in files.values())<=24000)
    return files


def render(files, response, unique):
    # Never accept model-provided diff headers, paths outside scope, or file operations.
    edits = json.loads(response,object_pairs_hook=unique)
    require(isinstance(edits,dict) and edits and edits.keys()<=files.keys())
    lines = []
    for path in sorted(edits):
        old, new = files[path], text(edits[path])
        require(old!=new)
        lines.extend(difflib.unified_diff(old.splitlines(True),new.splitlines(True),'a/'+path,'b/'+path))
    return ''.join(lines)
