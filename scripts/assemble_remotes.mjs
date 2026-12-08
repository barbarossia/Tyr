import { cp, mkdir, readFile, stat, writeFile } from 'node:fs/promises';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const root = fileURLToPath(new URL('../', import.meta.url));
const outputRoot = path.join(root, 'dist', 'angular');
const siteRoot = path.join(root, 'dist', 'site');
const projects = ['shell', 'assistant', 'catalog'];
const isInside = (parent, child) => {
  const relative = path.relative(parent, child);
  return relative !== '' && !relative.startsWith(`..${path.sep}`) && !path.isAbsolute(relative);
};

async function copyReferencedAssets(project, html, outputDirectory, siteDirectory) {
  const references = [
    ...Array.from(
      html.matchAll(/<script\b([^>]*?)\bsrc="([^"]+)"([^>]*)><\/script>/g),
      (match) => ({
        tag: 'script',
        module: /\btype="module"/.test(`${match[1]} ${match[3]}`),
        reference: match[2],
      }),
    ),
    ...Array.from(html.matchAll(/<link\b(?=[^>]*\brel="stylesheet")[^>]*\bhref="([^"]+)"/g), (match) => ({
      tag: 'style',
      reference: match[1],
    })),
  ];

  const tags = [];
  for (const { tag, module, reference } of references) {
    const assetPath = decodeURIComponent(new URL(reference, 'http://local.invalid/').pathname)
      .replace(/^\/+/, '');
    const sourcePath = path.resolve(outputDirectory, assetPath);
    if (!isInside(outputDirectory, sourcePath)) {
      throw new Error(`Unexpected ${project} asset path: ${reference}`);
    }

    const sourceStat = await stat(sourcePath);
    if (!sourceStat.isFile()) {
      throw new Error(`Expected ${project} asset to be a file: ${reference}`);
    }

    const remotePath = path.join(siteDirectory, 'remotes', project, assetPath);
    await mkdir(path.dirname(remotePath), { recursive: true });
    await cp(sourcePath, remotePath);
    const urlPath = `/remotes/${project}/${assetPath.split(path.sep).join('/')}`;
    tags.push(
      tag === 'style'
        ? `<link rel="stylesheet" href="${urlPath}">`
        : `<script src="${urlPath}"${module ? ' type="module"' : ' defer'}></script>`,
    );
  }
  return tags;
}

const shellDirectory = path.join(outputRoot, 'shell', 'browser');
const shellIndexPath = path.join(shellDirectory, 'index.html');
const shellStat = await stat(shellIndexPath).catch(() => null);
if (!shellStat?.isFile()) {
  throw new Error(`Shell build output is missing: ${shellIndexPath}`);
}

await mkdir(siteRoot, { recursive: true });
await cp(shellDirectory, siteRoot, { recursive: true });

const remoteTags = [];
for (const project of projects.slice(1)) {
  const outputDirectory = path.join(outputRoot, project, 'browser');
  const indexPath = path.join(outputDirectory, 'index.html');
  const html = await readFile(indexPath, 'utf8');
  remoteTags.push(...(await copyReferencedAssets(project, html, outputDirectory, siteRoot)));
}

const siteIndexPath = path.join(siteRoot, 'index.html');
const shellHtml = await readFile(siteIndexPath, 'utf8');
if (!shellHtml.includes('</head>')) {
  throw new Error('Shell index.html does not contain a closing head element.');
}

await writeFile(
  siteIndexPath,
  shellHtml.replace('</head>', `  ${remoteTags.join('\n  ')}\n</head>`),
  'utf8',
);
console.log(`Assembled shell and remotes into ${path.relative(root, siteRoot)}.`);
