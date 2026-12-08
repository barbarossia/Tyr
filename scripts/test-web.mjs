import { spawn } from 'node:child_process';
import { fileURLToPath } from 'node:url';
import path from 'node:path';

const root = fileURLToPath(new URL('../', import.meta.url));
const web = path.join(root, 'web');
const angularCli = path.join(root, 'node_modules', '@angular', 'cli', 'bin', 'ng.js');
const requested = process.argv.slice(2).filter((arg) => !arg.startsWith('-'));
const projects = requested.length > 0 ? requested : ['shell', 'assistant', 'catalog'];

for (const project of projects) {
  const status = await new Promise((resolve, reject) => {
    const child = spawn(process.execPath, [angularCli, 'test', project, '--watch=false'], {
      cwd: web,
      stdio: 'inherit',
    });
    child.once('error', reject);
    child.once('exit', (code, signal) => {
      if (signal) {
        reject(new Error(`Angular test for ${project} stopped by ${signal}.`));
      } else {
        resolve(code ?? 1);
      }
    });
  });

  if (status !== 0) {
    process.exitCode = Number(status);
    break;
  }
}
