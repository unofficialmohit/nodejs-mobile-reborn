// require, import, TypeScript and npm packages.
'use strict';
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { pathToFileURL } = require('node:url');
const scratch = require('../lib/scratch.js');

module.exports = {
  'require of a script, a JSON file and a folder above'() {
    assert.equal(require('../lib/value.js'), 42);
    assert.equal(require('../lib/value'), 42);
    assert.deepEqual(require('../lib/data.json'), { answer: 42, list: [1, 2, 3], text: 'héllo 😀' });
    assert.equal(path.basename(__filename), 'modules.js');
    assert.equal(path.basename(__dirname), 'tests');
  },

  'A module runs once and is kept'() {
    const file = require.resolve('../lib/value.js');
    require(file);
    assert.ok(require.cache[file].loaded);
    const scripts = { first: require('../lib/scratch.js'), second: require('../lib/scratch.js') };
    assert.equal(scripts.first, scripts.second);
  },

  'Two modules that require each other'() {
    assert.deepEqual(require('../lib/circle-a.js'), { name: 'a', other: 'b' });
    assert.deepEqual(require('../lib/circle-b.js'), { name: 'b', early: 'a' });
  },

  async 'import of an ES module'() {
    assert.equal((await import('../lib/value.mjs')).default, 42);
    const module = await import('../lib/top-level-await.mjs');
    assert.equal(module.late, 'waited');
    assert.equal(module.here, path.resolve(__dirname, '../lib'));
    assert.equal(module.url, pathToFileURL(path.resolve(__dirname, '../lib/top-level-await.mjs')).href);
  },

  async 'import of a CommonJS module, a JSON file and a data URL'() {
    assert.equal((await import('../lib/value.js')).default, 42);
    assert.equal((await import('../lib/circle-a.js')).name, 'a');
    const { default: data } = await import('../lib/data.json', { with: { type: 'json' } });
    assert.equal(data.answer, 42);
    assert.equal((await import('data:text/javascript,export default 7')).default, 7);
  },

  'require of an ES module'() {
    assert.equal(require('../lib/value.mjs').default, 42);
  },

  // The part of Node.js that runs it is left out. Then an error has to say so.
  async 'TypeScript has to be compiled on the computer'() {
    if (!['android', 'ios'].includes(process.platform)) return 'only on a phone';
    assert.equal(process.features.typescript, false);
    await assert.rejects(import('../lib/value.ts'), { code: 'ERR_UNKNOWN_FILE_EXTENSION' });
    assert.throws(() => require('node:module').stripTypeScriptTypes('let a: number'),
                  { code: 'ERR_NO_TYPESCRIPT' });
  },

  async 'A package in node_modules, with require and with import'() {
    const required = require('greeter');
    assert.deepEqual([required.greet('you'), required.kind], ['Hello you', 'commonjs']);
    const imported = await import('greeter');
    assert.deepEqual([imported.greet('you'), imported.kind], ['Hello you', 'module']);
    assert.equal(require('greeter/package.json').version, '1.2.3');
    assert.throws(() => require('greeter/secret.js'), { code: 'ERR_PACKAGE_PATH_NOT_EXPORTED' });
  },

  // An app can keep scripts that it downloaded in its own folder.
  async 'Scripts that were written while running'() {
    const dir = scratch();
    fs.writeFileSync(path.join(dir, 'plain.js'), 'module.exports = __dirname;');
    fs.writeFileSync(path.join(dir, 'modern.mjs'), 'import { sep } from "node:path"; export { sep };');
    const { createRequire } = require('node:module');
    const requireThere = createRequire(path.join(dir, 'anything.js'));
    assert.equal(requireThere('./plain.js'), fs.realpathSync(dir));
    assert.equal((await import(pathToFileURL(path.join(dir, 'modern.mjs')))).sep, path.sep);
    fs.rmSync(dir, { recursive: true });
  },

  async 'A missing module and a mistake in a script are errors'() {
    assert.throws(() => require('no-such-package'), { code: 'MODULE_NOT_FOUND' });
    await assert.rejects(import('no-such-package'), { code: 'ERR_MODULE_NOT_FOUND' });
    assert.throws(() => require('../lib/syntax-error.js'), SyntaxError);
    await assert.rejects(import('../lib/syntax-error.js'), SyntaxError);
  },

  'Hooks can change what is loaded'() {
    const { registerHooks } = require('node:module');
    const hooks = registerHooks({
      resolve: (name, context, next) => name === 'made-up' ?
        { url: 'made-up:it', format: 'commonjs', shortCircuit: true } : next(name, context),
      load: (url, context, next) => url === 'made-up:it' ?
        { format: 'commonjs', source: 'module.exports = "from a hook"', shortCircuit: true } : next(url, context),
    });
    try {
      assert.equal(require('made-up'), 'from a hook');
    } finally {
      hooks.deregister();
    }
    assert.throws(() => require('made-up-too'), { code: 'MODULE_NOT_FOUND' });
  },

  // This makes an app start faster the next time.
  async 'Compiled scripts are kept in a folder'() {
    const dir = scratch();
    const { Worker } = require('node:worker_threads');
    const worker = new Worker(`
      const { enableCompileCache, flushCompileCache, constants } = require('node:module');
      const { status } = enableCompileCache(require('node:worker_threads').workerData + '/cache');
      require(${JSON.stringify(require.resolve('../lib/value.js'))});
      flushCompileCache();
      require('node:worker_threads').parentPort.postMessage(status === constants.compileCacheStatus.ENABLED);
    `, { eval: true, workerData: dir });
    const [enabled] = await require('node:events').once(worker, 'message');
    assert.equal(enabled, true);
    await worker.terminate();
    assert.ok(fs.readdirSync(path.join(dir, 'cache'), { recursive: true }).length > 1);
    fs.rmSync(dir, { recursive: true });
  },
};
