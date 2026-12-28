import type { ExtensionAPI, ExtensionCommandContext } from '@earendil-works/pi-coding-agent';
import { homedir } from 'node:os';
import { join } from 'node:path';

const cli = join(homedir(), '.local/bin/factory');
const actions = ['start', 'status', 'inspect', 'open', 'resume', 'pause', 'stop', 'help'];
type Worker = {address:string; name:string; status:string; template:string; turn:number; cwd:string; where?:string; children:string[]; created:number};
type Snapshot = {workers:Worker[]; machines:{name:string; state:string}[]};
const label = (w: Worker) => `${w.address}  ·  ${w.name || w.template}  ·  ${w.status || '?'}`;
const summary = (w: Worker) => `${label(w)}\n${w.template} · turno ${w.turn} · ${w.where || 'senza pannello'}\n${w.cwd}\nFigli attivi: ${w.children.join(', ') || '—'}`;

// Parse only leading options. The remaining task is literal, including quotes and newlines.
function launchArgs(input:string) {
  const args = ['start'];
  while (input.startsWith('--')) {
    if (input.startsWith('-- ')) { input = input.slice(3); break; }
    const m = input.match(/^(--on|--cwd|--name)\s+(?:"([^"]+)"|'([^']+)'|(\S+))(?:\s+|$)/);
    if (!m || args.includes(m[1])) throw Error('Opzioni: --on macchina --cwd /percorso --name nome');
    args.push(m[1], m[2] ?? m[3] ?? m[4]);
    input = input.slice(m[0].length);
  }
  return [...args, '--', input];
}

export default function factory(pi: ExtensionAPI) {
  async function handle(raw:string, ctx:ExtensionCommandContext) {
    if (!ctx.hasUI) throw Error('Usa la CLI factory in modalità non interattiva.');
    const ui = ctx.ui;
    async function exec(command:string, args:string[]) {
      const p = await pi.exec(command, args, {cwd:ctx.cwd, timeout:30000, maxBuffer:1024*1024});
      if (p.killed || p.truncated) throw Error('Esito incerto: controlla /factory status prima di riprovare.');
      if (p.code) throw Error((p.stderr || p.stdout || 'Comando fallito').trim().slice(0,600));
      return p.stdout.trim();
    }
    const snapshot = async ():Promise<Snapshot> => JSON.parse(await exec(cli,['status','--json']));
    try {
      let [action = '', tail = ''] = raw.trim().split(/\s+(.*)/s);
      if (action === 'help') return ui.notify('/factory · start [--on host --cwd /repo] [--name nome] testo · status · inspect/open/resume/pause/stop nome o indirizzo','info');
      if (!action) {
        while (true) {
          const {workers, machines} = await snapshot();
          const entries = workers.map(label);
          const choice = await ui.select(`Factory · locale ${machines.map(m=>` · ${m.name}: ${m.state}`).join('')}`,
            ['Aggiorna', '+ Nuovo incarico', ...entries]);
          if (!choice) return;
          if (choice === 'Aggiorna') continue;
          if (choice === '+ Nuovo incarico') { action = 'start'; break; }
          const worker = workers[entries.indexOf(choice)];
          if (!worker) return;
          const selected = await ui.select(summary(worker), ['inspect','open','resume','pause','stop','Indietro']);
          if (!selected || selected === 'Indietro') continue;
          action = selected;
          tail = worker.address;
          break;
        }
      }
      if (action === 'status') {
        const {workers,machines} = await snapshot();
        return ui.notify([...machines.map(m=>`${m.name}: ${m.state}`), ...workers.map(label),
          workers.length ? 'done = turno terminato, non consegna verificata' : 'Nessun agente visibile'].join('\n'),'info');
      }
      if (!actions.includes(action)) { tail = raw.trim(); action = 'start'; }
      if (action === 'start') {
        let args = launchArgs(tail);
        if (!tail) {
          const hosts = (await snapshot()).machines.filter(m=>m.state==='connected').map(m=>m.name);
          const host = await ui.select('Dove eseguire?', ['Questa macchina', ...hosts]);
          if (!host) return;
          const local = host === 'Questa macchina';
          const cwd = await ui.input('Directory assoluta del progetto',local ? ctx.cwd : '/path/to/repo');
          if (cwd === undefined || (!local && !cwd)) return;
          if (cwd && !cwd.startsWith('/')) throw Error('Usa un percorso assoluto.');
          const name = await ui.input('Nome univoco (invio = automatico)');
          if (name === undefined) return;
          args = ['start', ...(local ? [] : ['--on',host]), '--cwd',cwd || ctx.cwd, ...(name ? ['--name',name] : []), '--',''];
        }
        if (!args.at(-1)?.trim()) {
          const task = await ui.editor('Incarico per il nuovo orchestratore');
          if (!task?.trim()) return;
          args[args.length-1] = task;
        }
        const options = args.slice(1,-2);
        if (!options.includes('--cwd') && !options.includes('--on')) options.push('--cwd',ctx.cwd);
        if (!await ui.confirm('Avvia un nuovo orchestratore?', `${options.join(' ')}\n${args.at(-1)}`)) return;
        return ui.notify(await exec(cli,args),'info');
      }
      const [key, message] = tail.split(/\s+(.*)/s);
      if (!key || (message && action !== 'resume')) throw Error(`Uso: /factory ${action} <nome o indirizzo>`);
      const w:Worker = JSON.parse(await exec(cli,['inspect','--',key]));
      if (action === 'inspect') return ui.notify(summary(w),'info');
      if (action === 'open') {
        const visible = async () => {
          const data = JSON.parse(await exec('herdr-app',['ls']));
          return data.spaces.some((s:any)=>s.tabs.some((t:any)=>t.terminals.some((x:any)=>x.terminal===w.address)));
        };
        if (await visible()) return ui.notify(`Già aperto: ${w.address} · ${w.where || ''}`,'info');
        await exec('herdr-app',['do','terminal.keep','--terminal',w.address,'--place','tab']);
        return ui.notify((await visible() ? 'Tab presente: ' : 'Tab richiesto, non ancora verificato: ')+w.address,'info');
      }
      const args = [action,'--created',String(w.created),'--turn',String(w.turn)];
      let question = 'Interrompere solo il turno corrente? I figli e i job esterni non vengono sospesi.';
      if (action === 'resume') {
        const text = message || await ui.editor('Messaggio per la sessione esistente','Riprendi dal checkpoint, verifica owner e ricevute prima di agire. Mantieni i limiti concordati.');
        if (!text?.trim()) return;
        question = `Inviare alla sessione esistente?\n${text}`;
        args.push('--',w.address,text);
      } else if (action === 'stop') {
        if (w.children.length) throw Error(`Stop bloccato: gestisci prima i figli ${w.children.join(', ')}`);
        question = 'Terminare definitivamente questo processo? Non equivale a una pausa.';
        args.push('--confirm',w.address,w.address);
      } else args.push(w.address);
      if (await ui.confirm(question,summary(w))) ui.notify(await exec(cli,args),'info');
    } catch (e) { ui.notify(e instanceof Error ? e.message : String(e),'error'); }
  }
  pi.registerCommand('factory', {description:'Dashboard Herdr Factory', handler:handle,
    getArgumentCompletions: prefix=>actions.filter(a=>a.startsWith(prefix)).map(value=>({value,label:value}))});
  pi.registerCommand('factory-status',{description:'Stato Herdr Factory',handler:(_,ctx)=>handle('status',ctx)});
}
