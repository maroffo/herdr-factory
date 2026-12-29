import type { ExtensionAPI, ExtensionCommandContext } from '@earendil-works/pi-coding-agent';
import { homedir, hostname } from 'node:os';
import { join } from 'node:path';

const cli = join(homedir(), '.local/bin/factory');
const views = ['scan','prs','reviews','backlog'];
const actions = ['start','status','check','inspect','open','resume','pause','stop','help','bridles','qa','loops','trial','lab','release',...views];
const scopeHint = 'OWNER/REPO, org:ORG or project:ORG/NUMBER';
const here = `This machine (${hostname().split('.')[0]})`;
type Worker = {address:string; name:string; status:string; template:string; turn:number; cwd:string; where?:string; children:string[]; created:number};
type Snapshot = {workers:Worker[]; machines:{name:string; state:string}[]};
const label = (w: Worker) => `${w.address}  ·  ${w.name || w.template}  ·  ${w.status || '?'}`;
const summary = (w: Worker) => `${label(w)}\n${w.template} · turn ${w.turn} · ${w.where || 'no pane'}\n${w.cwd}\nLive children: ${w.children.join(', ') || '—'}`;

// Parse only leading options. The remaining task is literal, including quotes and newlines.
function launchArgs(input:string) {
  const args = ['start'];
  while (input.startsWith('--')) {
    if (input.startsWith('-- ')) { input = input.slice(3); break; }
    const m = input.match(/^(--on|--cwd|--name|--tabs)\s+(?:"([^"]+)"|'([^']+)'|(\S+))(?:\s+|$)/);
    if (!m || args.includes(m[1])) throw Error('Options: --on host --cwd /path --name name --tabs all|root|off');
    args.push(m[1], m[2] ?? m[3] ?? m[4]);
    input = input.slice(m[0].length);
  }
  return [...args, '--', input];
}

export default function factory(pi: ExtensionAPI) {
  async function handle(raw:string, ctx:ExtensionCommandContext) {
    if (!ctx.hasUI) throw Error('Use the factory CLI in non-interactive mode.');
    const ui = ctx.ui;
    async function exec(command:string, args:string[]) {
      const p = await pi.exec(command, args, {cwd:ctx.cwd, timeout:args[0]==='lab' ? 1200000 : ['loops','trial','release'].includes(args[0]) ? 600000 : args[0]==='qa' ? 150000 : views.includes(args[0]) ? 120000 : 60000, maxBuffer:1024*1024});
      if ((p.killed || p.truncated) && args[0]==='release') throw Error('Release interrupted. Reconcile the receipt and GitHub before retrying.');
      if ((p.killed || p.truncated) && args[0]==='lab') throw Error('Lab interrupted. Reconcile the private journal before any retry.');
      if ((p.killed || p.truncated) && args[0]==='trial') throw Error('Trial interrupted. Inspect pending receipt and container cleanup before retrying.');
      if ((p.killed || p.truncated) && args[0]==='loops') throw Error('Scheduler interrupted. Check /factory loops status before retrying.');
      if ((p.killed || p.truncated) && args[0]==='qa') throw Error('QA outcome unknown. Check the target and pending intent before retrying.');
      if (args[0]==='qa' && p.code && args.includes('--json') && p.stdout) {
        const result = JSON.parse(p.stdout);
        throw Error(`${result.status}: ${result.reason || `inspect run ${result.run}`}`);
      }
      if (p.killed || p.truncated) throw Error(views.includes(args[0]) ? 'Scan incomplete. Try a narrower view from the CLI.' : 'Unknown outcome. Check /factory status before retrying.');
      if (p.code) throw Error((p.stderr || p.stdout || 'Command failed').trim().slice(0,600));
      return p.stdout.trim();
    }
    const snapshot = async ():Promise<Snapshot> => JSON.parse(await exec(cli,['status','--json']));
    const pickHost = async () => ui.select('Execution host', [here,...(await snapshot()).machines.filter(m=>m.state==='connected').map(m=>m.name)]);
    try {
      let [action = '', tail = ''] = raw.trim().split(/\s+(.*)/s);
      if (action === 'help') return ui.notify('/factory · start [--on host --cwd /repo] [--name name] [--tabs all|root|off] task · check [host] · status · scan/prs/reviews/backlog OWNER/REPO|org:ORG|project:ORG/NUMBER · loops status|tick|approve|patch|stop|go · trial plan|run|status|preflight KEY · release plan|status|step HEAD · lab status|run · bridles · qa plan|run|verify · inspect/open/resume/pause/stop name or address','info');
      if (!action) {
        while (true) {
          const {workers, machines} = await snapshot();
          const entries = workers.map(label);
          const choice = await ui.select(`Factory · ${hostname().split('.')[0]}${machines.map(m=>` · ${m.name}: ${m.state}`).join('')}`,
            ['+ New task', 'GitHub discovery (read-only)', 'QA evidence (local)', 'Automation loops (local)', 'Patch trial (local)', 'Delivery lab (synthetic)', 'Supervised release', 'Bridles status (local)', 'Check providers', 'Refresh', ...entries]);
          if (!choice) return;
          if (choice === 'Refresh') continue;
          if (choice === '+ New task') { action = 'start'; break; }
          if (choice === 'Patch trial (local)') { action = 'trial'; break; }
          if (choice === 'Automation loops (local)') { action = 'loops'; break; }
          if (choice === 'QA evidence (local)') { action = 'qa'; break; }
          if (choice === 'Supervised release') { action = 'release'; break; }
          if (choice === 'Delivery lab (synthetic)') { action = 'lab'; break; }
          if (choice === 'Bridles status (local)') { action = 'bridles'; break; }
          if (choice === 'GitHub discovery (read-only)') {
            const view = await ui.select('Shadow report',views);
            if (!view || !views.includes(view)) continue;
            action = view; break;
          }
          if (choice === 'Check providers') {
            const host = await pickHost();
            if (!host) continue;
            action = 'check'; tail = host === here ? '' : host; break;
          }
          const worker = workers[entries.indexOf(choice)];
          if (!worker) return;
          const selected = await ui.select(summary(worker), ['inspect','open','resume','pause','stop','Back']);
          if (!selected || selected === 'Back') continue;
          action = selected;
          tail = worker.address;
          break;
        }
      }
      if (action === 'trial') {
        const ops = ['plan','run','status','preflight'];
        const [op, supplied, extra] = tail ? tail.split(/\s+/) : [await ui.select('Private patch trial',ops)];
        if (!op) return;
        const key = supplied || await ui.input('Plan key (24 hex characters)');
        if (!key) return;
        if (extra || !ops.includes(op) || !/^[a-f0-9]{24}$/.test(key)) throw Error('Usage: /factory trial plan|run|status|preflight KEY');
        const args = ['trial',op,key];
        if (op==='run' || op==='preflight') {
          const info = await exec(cli,['trial','plan',key]);
          const filename = key+(op==='run'?'.json':'.brief.json');
          const hash = info.split('\n').find(line=>line.startsWith(filename+' '))?.split(' ')[1];
          if (!hash || !/^[a-f0-9]{64}$/.test(hash)) throw Error('Missing private profile: '+filename);
          const question = op==='run' ? 'Execute base and patch in disposable local Docker containers?' : 'Check the unsigned brief with Bridles? No admission or delivery.';
          if (!await ui.confirm('Patch trial',`${info}\n${question}`)) return;
          args.push('--digest',hash);
        }
        return ui.notify(await exec(cli,args),'info');
      }
      if (action === 'loops') {
        const ops = ['status','tick','approve','patch','stop','go'];
        const [op,key,extra] = tail ? tail.split(/\s+/) : [await ui.select('Analysis scheduler on this host',ops)];
        if (!op) return;
        if (!ops.includes(op) || extra || (!['approve','patch'].includes(op) && key)) throw Error('Usage: /factory loops status|tick|approve KEY|patch TOKEN|stop|go');
        const args = ['loops',op];
        let prompt = '';
        if (op==='patch') {
          const report = JSON.parse(await exec(cli,['loops','status','--json']));
          const lines = report.items.filter((r:any)=>r.status==='PATCH_READY' && r.assisted).map((r:any)=>`${r.patch_key} · ${r.repo}#${r.number} · ${r.base} · ${r.files.join(', ')}`);
          if (!lines.length || report.stopped) return ui.notify('No assisted writer grants ready. Check scheduler status.','info');
          const selected = key ? lines.find((s:string)=>s.startsWith(key+' ')) : await ui.select('Generate a private patch',lines);
          if (!selected) return;
          args.push(selected.split(' ')[0]);
          prompt = `${selected}\nSend these files, issue and plan to the writer and audit models? No checkout changes.`;
        }
        if (op==='approve') {
          const report = JSON.parse(await exec(cli,['loops','status','--json']));
          const options = report.items.filter((r:any)=>r.status==='AWAITING_APPROVAL');
          const lines = options.map((r:any)=>`${r.key} · ${r.repo}#${r.number} · ${r.action} · ${r.revision}`);
          if (!lines.length || report.stopped) return ui.notify('No active assisted proposals. Check scheduler status.','info');
          const selected = key ? lines.find((s:string)=>s.startsWith(key+' ')) : await ui.select('Approve one private analysis',lines);
          if (!selected) return;
          args.push(selected.split(' ')[0]);
          prompt = `${selected}\nSend this issue or PR content to the configured analysis and audit models?`;
        }
        if (op==='tick') prompt = 'Scan configured repositories and allow one authorized analysis or private patch generation?';
        if (op==='go') prompt = 'Unlock dispatch on this controller? Configured autonomous actions including granted patch generation may run.';
        if (prompt && !await ui.confirm('Factory loops',prompt)) return;
        const lines = (await exec(cli,args)).split('\n');
        return ui.notify([...lines.slice(0,20),...(lines.length>20?['More: factory loops status in the shell.']:[])].join('\n'),'info');
      }
      if (action === 'qa') {
        const parts = tail ? tail.split(/\s+/) : [];
        const op = parts[0] || await ui.select('QA evidence on this machine', ['plan','run','verify']);
        if (!op) return;
        if (!['plan','run','verify'].includes(op) || parts.length > (op==='verify'?3:2))
          throw Error('Usage: /factory qa plan|run [profile] or /factory qa verify PROFILE RUN_ID');
        const profile = parts[1] || (!tail ? await ui.input('Approved profile (Enter for automatic)') : '');
        if (profile === undefined) return;
        if (profile && !/^[a-zA-Z0-9][a-zA-Z0-9_.-]{0,79}$/.test(profile)) throw Error('Invalid QA profile');
        const spec = JSON.parse(await exec(cli,['qa','plan',...(profile?[profile]:[]),'--json']));
        const overview = `${spec.profile} · ${spec.runner} · ${spec.target}\n${spec.commit}\n${spec.build}\n` +
          spec.journeys.map((j:{id:string;kind:string;expected:string})=>`${j.kind} · ${j.id} → ${j.expected}`).join('\n');
        if (op==='plan') return ui.notify(overview,'info');
        const args = ['qa',op,spec.profile];
        if (op==='run') {
          if (!await ui.confirm('Run this approved QA profile? The driver can change the test target.',overview)) return;
        } else {
          const id = parts[2] || await ui.input('Local QA run ID');
          if (!id) return;
          if (!/^[a-f0-9]{32}$/.test(id)) throw Error('Invalid run ID');
          args.push(id);
        }
        return ui.notify(await exec(cli,[...args,'--plan-hash',spec.plan_hash]),'info');
      }
      if (action === 'release') {
        const ops = ['status','plan','step'];
        const [op,supplied,extra] = tail ? tail.split(/\s+/) : [await ui.select('Supervised release',ops)];
        if (!op) return;
        const head = supplied || await ui.input('Authorized candidate SHA');
        if (!head) return;
        if (!ops.includes(op) || extra || !/^[a-f0-9]{40}$/.test(head)) throw Error('Usage: /factory release plan|status|step HEAD');
        const args = ['release',op,head];
        if (op==='step') {
          const info = await exec(cli,['release','plan',head]);
          const ticket = info.match(/Ticket: ([a-f0-9]{64})$/)?.[1];
          if (!ticket) throw Error('Missing release ticket.');
          if (!await ui.confirm('Allow one live GitHub action?',`${info}\nThis may open a PR, enqueue a merge or request deployment.`)) return;
          args.push('--ticket',ticket);
        }
        return ui.notify(await exec(cli,args),'info');
      }
      if (action === 'lab') {
        const op = tail || 'status';
        if (!['status','run'].includes(op)) throw Error('Usage: /factory lab status|run');
        if (op==='run' && !await ui.confirm('Supervised Bridles lab', 'Run a fixed synthetic repository through local host checks, a paid sandbox reviewer, local fast-forward, confirmation and close? No GitHub publication.')) return;
        return ui.notify(await exec(cli,op==='run'?['lab','run','--synthetic']:['lab','status']),'info');
      }
      if (action === 'bridles') {
        if (tail) throw Error('Usage: /factory bridles (local controller only)');
        return ui.notify(await exec(cli,['bridles']),'info');
      }
      if (views.includes(action)) {
        const repo = tail || await ui.input('GitHub scope (read-only)', scopeHint);
        if (!repo) return;
        if (!/^(?:[\w-]+\/[\w.-]+|org:[a-zA-Z0-9-]+|project:[a-zA-Z0-9-]+\/[1-9]\d*)$/.test(repo)) throw Error(`Expected ${scopeHint}`);
        const lines = (await exec(cli,[action,repo])).split('\n');
        const suffix = lines.length > 16 ? [`… ${lines.length-16} more. Run factory ${action} ${repo} in a shell for all results.`] : [];
        return ui.notify([...lines.slice(0,16),...suffix].join('\n'),'info');
      }
      if (action === 'check') return ui.notify(await exec(cli,['check',...(tail ? ['--on',tail] : [])]),'info');
      if (action === 'status') {
        const {workers,machines} = await snapshot();
        return ui.notify([...machines.map(m=>`${m.name}: ${m.state}`), ...workers.map(label),
          workers.length ? 'done = turn ended, not verified delivery' : 'No visible agents'].join('\n'),'info');
      }
      if (!actions.includes(action)) { tail = raw.trim(); action = 'start'; }
      if (action === 'start') {
        let args = launchArgs(tail);
        if (!tail) {
          const host = await pickHost();
          if (!host) return;
          const local = host === here;
          const cwd = await ui.input('Absolute project directory',local ? ctx.cwd : '/path/to/repo');
          if (cwd === undefined || (!local && !cwd)) return;
          if (cwd && !cwd.startsWith('/')) throw Error('Use an absolute path.');
          const name = await ui.input('Unique name (Enter for automatic)');
          if (name === undefined) return;
          const tabs = await ui.select('Herdr App tabs', ['All factory agents','Orchestrator only','No automatic tabs']);
          if (!tabs) return;
          args = ['start', ...(local ? [] : ['--on',host]), '--cwd',cwd || ctx.cwd, ...(name ? ['--name',name] : []), '--tabs',tabs.startsWith('All')?'all':tabs.startsWith('Orch')?'root':'off','--',''];
        }
        if (!args.at(-1)?.trim()) {
          const task = await ui.editor('Task for the new orchestrator');
          if (!task?.trim()) return;
          args[args.length-1] = task;
        }
        const options = args.slice(1,-2);
        if (!options.includes('--cwd') && !options.includes('--on')) options.push('--cwd',ctx.cwd);
        if (!options.includes('--tabs')) options.push('--tabs','all');
        if (!await ui.confirm('Check providers and start a new orchestrator?', `${options.join(' ')}\n${args.at(-1)}`)) return;
        return ui.notify(await exec(cli,args),'info');
      }
      const [key, message] = tail.split(/\s+(.*)/s);
      if (!key || (message && action !== 'resume')) throw Error(`Usage: /factory ${action} <name or address>`);
      const w:Worker = JSON.parse(await exec(cli,['inspect','--',key]));
      if (action === 'inspect') return ui.notify(summary(w),'info');
      if (action === 'open') {
        const visible = async () => {
          const data = JSON.parse(await exec('herdr-app',['ls']));
          return data.spaces.some((s:any)=>s.tabs.some((t:any)=>t.terminals.some((x:any)=>x.terminal===w.address)));
        };
        if (await visible()) return ui.notify(`Already open: ${w.address} · ${w.where || ''}`,'info');
        await exec('herdr-app',['do','terminal.keep','--terminal',w.address,'--place','tab']);
        return ui.notify((await visible() ? 'Tab visible: ' : 'Tab requested, not yet verified: ')+w.address,'info');
      }
      const args = [action,'--created',String(w.created),'--turn',String(w.turn)];
      let question = 'Interrupt only this turn? Children and external jobs will continue.';
      if (action === 'resume') {
        const text = message || await ui.editor('Message for the existing session','Resume from the checkpoint. Check owners and receipts before acting. Respect the agreed scope.');
        if (!text?.trim()) return;
        question = `Send to the existing session?\n${text}`;
        args.push('--',w.address,text);
      } else if (action === 'stop') {
        if (w.children.length) throw Error(`Stop blocked. Handle live children first: ${w.children.join(', ')}`);
        question = 'Terminate this process permanently? This is not a pause.';
        args.push('--confirm',w.address,w.address);
      } else args.push(w.address);
      if (await ui.confirm(question,summary(w))) ui.notify(await exec(cli,args),'info');
    } catch (e) { ui.notify(e instanceof Error ? e.message : String(e),'error'); }
  }
  pi.registerCommand('factory', {description:'Herdr Factory dashboard', handler:handle,
    getArgumentCompletions: prefix=>actions.filter(a=>a.startsWith(prefix)).map(value=>({value,label:value}))});
  pi.registerCommand('factory-status',{description:'Herdr Factory status',handler:(_,ctx)=>handle('status',ctx)});
}
