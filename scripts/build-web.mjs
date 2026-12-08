import { spawn } from 'node:child_process';
import { fileURLToPath } from 'node:url';
import path from 'node:path';

const root = fileURLToPath(new URL('../', import.meta.url));
const web = path.join(root, 'web');
const angularCli = path.join(root, 'node_modules', '@angular', 'cli', 'bin', 'ng.js');
const projects = ['shell', 'assistant', 'catalog'];
const typecheckOnly = process.argv.includes('--typecheck');

for (const project of projects) {
  const args = [angularCli, 'build', project];
  if (typecheckOnly) {
    args.push('--configuration', 'development', '--watch=false');
  }

  const status = await new Promise((resolve, reject) => {
    const child = spawn(process.execPath, args, { cwd: web, stdio: 'inherit' });
    child.once('error', reject);
    child.once('exit', (code, signal) => {
      if (signal) {
        reject(new Error(`Angular build for ${project} stopped by ${signal}.`));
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

if (process.exitCode !== undefined || typecheckOnly) {
  process.exit();
}

const status = await new Promise((resolve, reject) => {
  const child = spawn(process.execPath, [path.join(root, 'scripts', 'assemble_remotes.mjs')], {
    cwd: root,
    stdio: 'inherit',
  });
  child.once('error', reject);
  child.once('exit', (code, signal) => {
    if (signal) {
      reject(new Error(`Remote assembly stopped by ${signal}.`));
    } else {
      resolve(code ?? 1);
    }
  });
});

process.exitCode = Number(status);
