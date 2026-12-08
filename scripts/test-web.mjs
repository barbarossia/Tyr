import { readdirSync } from 'node:fs';
import { spawn } from 'node:child_process';
import { fileURLToPath } from 'node:url';
import path from 'node:path';

const root = fileURLToPath(new URL('../', import.meta.url));
const web = path.join(root, 'web');
const angularCli = path.join(root, 'node_modules', '@angular', 'cli', 'bin', 'ng.js');
const defaultProjects = ['shell', 'assistant', 'catalog'];
const requested = process.argv.slice(2).filter((arg) => !arg.startsWith('-'));

function hasTestFiles(dir) {
  let entries;
  try {
    entries = readdirSync(dir, { withFileTypes: true });
  } catch {
    return false;
  }
  for (const entry of entries) {
    const fullPath = path.join(dir, entry.name);
    if (entry.isDirectory()) {
      if (hasTestFiles(fullPath)) {
        return true;
      }
    } else if (entry.isFile() && /\.(spec|test)\.ts$/.test(entry.name)) {
      return true;
    }
  }
  return false;
}

let projects = requested;
if (projects.length === 0) {
  projects = [];
  for (const project of defaultProjects) {
    const srcDir = path.join(web, 'projects', project, 'src');
    if (hasTestFiles(srcDir)) {
      projects.push(project);
    } else {
      console.log(
        `[test-web] Notice: skipping "${project}" in default run — no spec/test files implemented yet (assigned to H07).`,
      );
    }
  }
  if (projects.length === 0) {
    console.error('[test-web] Error: no web projects contain test files.');
    process.exit(1);
  }
}

for (const project of projects) {
  console.log(`[test-web] Running tests for "${project}"...`);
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
