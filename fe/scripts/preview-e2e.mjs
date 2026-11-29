// Launch Vite directly so PowerShell npm.ps1 policy cannot prevent E2E startup.
import { spawn } from 'node:child_process';

let child;
const run = (args) => new Promise((resolve, reject) => {
  child = spawn(process.execPath, ['node_modules/vite/bin/vite.js', ...args], { stdio: 'inherit', windowsHide: true });
  child.on('error', reject);
  child.on('exit', (code) => code === 0 ? resolve() : reject(new Error(`Vite exited with ${code}`)));
});
process.on('SIGTERM', () => { child?.kill(); process.exit(0); });
process.on('SIGINT', () => { child?.kill(); process.exit(0); });
await run(['build']);
await run(['preview', '--host', '127.0.0.1', '--port', '5174', '--strictPort']);
