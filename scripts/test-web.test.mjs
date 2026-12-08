import assert from 'node:assert/strict';
import { spawnSync } from 'node:child_process';
import { fileURLToPath } from 'node:url';
import test from 'node:test';

const root = fileURLToPath(new URL('../', import.meta.url));

test('default test-web command runs implemented suites and reports missing shell specs', () => {
  const result = spawnSync(process.execPath, ['scripts/test-web.mjs'], {
    cwd: root,
    encoding: 'utf8',
  });
  const output = `${result.stdout}\n${result.stderr}`;
  assert.equal(
    result.status,
    0,
    `Expected default test-web command to succeed for implemented remotes.\nOutput:\n${output}`,
  );
  assert.match(output, /shell/i);
  assert.match(output, /assistant/);
  assert.match(output, /catalog/);
  assert.match(output, /8 passed/);
  assert.match(output, /10 passed/);
});
