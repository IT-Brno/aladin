// hub/static/server.js: one departure at a time, and a page that does not load is retried.
import fs from 'node:fs';
import vm from 'node:vm';
import path from 'node:path';
import {fileURLToPath} from 'node:url';

const root = path.dirname(path.dirname(fileURLToPath(import.meta.url)));
const src = fs.readFileSync(path.join(root, 'hub/static/server.js'), 'utf8');
let bad = 0;
const check = (what, ok) => { console.log((ok ? 'ok   ' : 'FAIL ') + what); if (!ok) bad++; };
const tick = () => new Promise((r) => setImmediate(r));

const timers = [], toasts = [], visits = [];
const location = {hostname: '127.0.0.1', href: 'http://127.0.0.1:1/?t=x', replace: (u) => visits.push(['replace', u])};
const ctx = {
  location: new Proxy(location, {set(o, k, v) { if (k === 'href') visits.push(['href', v]); o[k] = v; return true; }}),
  sessionStorage: {getItem: () => null, setItem() {}, removeItem() {}},
  setTimeout: (f, ms) => timers.push([f, ms]), addEventListener() {}, console, URL, Promise,
};
ctx.window = ctx;
ctx.toast = (t) => toasts.push(t);
vm.createContext(ctx);
vm.runInContext(src, ctx);

let calls = 0, done;
const io = {state: {config: {gateway_user: 'x'}}, toast: (t) => toasts.push(t),
            api: () => { calls++; return new Promise((r) => { done = r; }); }};
const a = ctx.HubServer.go(io), b = ctx.HubServer.go(io);
await tick();
check('two clicks ask the server once', calls === 1 && a === b);
check('the click is answered at once', toasts[0] === 'Otevírám server…');
done({url: 'https://srv/login?handoff=k'});
await a; await tick();
check('the window leaves', visits.length === 1 && visits[0][0] === 'href');
await ctx.HubServer.go(io);
check('a click during the departure starts nothing', calls === 1 && visits.length === 1);
timers.shift()[0]();
check('a page that did not load is tried once more', visits.length === 2 && visits[1][0] === 'replace');
timers.shift()[0]();
check('then the person is told', /nenačetla/.test(toasts.at(-1)) && ctx.HUB_LEAVING === false);
ctx.HubServer.go(io);
await tick();
check('and may try again', calls === 2);

console.log(bad ? `\n${bad} failed` : '\nall ok');
process.exit(bad ? 1 : 0);
