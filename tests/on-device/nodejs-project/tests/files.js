// The file system and paths.
'use strict';
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { pipeline } = require('node:stream/promises');
const { setTimeout: sleep } = require('node:timers/promises');
const scratch = require('../lib/scratch.js');

// Runs the test with an empty folder and removes that folder afterwards.
const inFolder = (test) => async () => {
  const dir = scratch();
  try {
    await test(dir);
  } finally {
    fs.rmSync(dir, { recursive: true, force: true });
  }
};

module.exports = {
  'Write, read, append, copy, rename and delete': inFolder((dir) => {
    const [a, b, c] = ['a', 'b', 'c'].map((name) => path.join(dir, name));
    fs.writeFileSync(a, 'one');
    fs.appendFileSync(a, ' two ✓');
    assert.equal(fs.readFileSync(a, 'utf8'), 'one two ✓');
    fs.copyFileSync(a, b);
    fs.renameSync(b, c);
    assert.deepEqual(fs.readdirSync(dir).sort(), ['a', 'c']);
    assert.ok(fs.readFileSync(c).equals(fs.readFileSync(a)));
    fs.unlinkSync(a);
    assert.equal(fs.existsSync(a), false);
  }),

  'The same with promises and with callbacks': inFolder(async (dir) => {
    const file = path.join(dir, 'file');
    await fs.promises.writeFile(file, 'promise');
    assert.equal(await fs.promises.readFile(file, 'utf8'), 'promise');
    await fs.promises.access(file, fs.constants.R_OK | fs.constants.W_OK);
    const text = await new Promise((resolve, reject) => {
      fs.writeFile(file, 'callback', (error) => {
        if (error) reject(error);
        else fs.readFile(file, 'utf8', (error, text) => (error ? reject(error) : resolve(text)));
      });
    });
    assert.equal(text, 'callback');
  }),

  'Many files at once': inFolder(async (dir) => {
    const names = Array.from({ length: 200 }, (_, i) => path.join(dir, `${i}.txt`));
    await Promise.all(names.map((name) => fs.promises.writeFile(name, name)));
    const texts = await Promise.all(names.map((name) => fs.promises.readFile(name, 'utf8')));
    assert.deepEqual(texts, names);
  }),

  'Folders inside folders': inFolder((dir) => {
    fs.mkdirSync(path.join(dir, 'x/y/z'), { recursive: true });
    fs.writeFileSync(path.join(dir, 'x/y/z/file'), '');
    assert.deepEqual(fs.readdirSync(dir, { recursive: true }).sort(),
                     ['x', 'x/y', 'x/y/z', 'x/y/z/file']);
    const [entry] = fs.readdirSync(dir, { withFileTypes: true });
    assert.deepEqual([entry.name, entry.isDirectory(), entry.isFile()], ['x', true, false]);
    fs.cpSync(path.join(dir, 'x'), path.join(dir, 'copy'), { recursive: true });
    assert.ok(fs.existsSync(path.join(dir, 'copy/y/z/file')));
    assert.deepEqual(fs.globSync('**/file', { cwd: dir }).sort(), ['copy/y/z/file', 'x/y/z/file']);
    assert.throws(() => fs.rmdirSync(path.join(dir, 'x')), { code: 'ENOTEMPTY' });
    fs.rmSync(path.join(dir, 'x'), { recursive: true });
    assert.deepEqual(fs.readdirSync(dir), ['copy']);
  }),

  'Size, dates, permissions and links': inFolder((dir) => {
    const file = path.join(dir, 'file');
    const link = path.join(dir, 'link');
    fs.writeFileSync(file, '12345');
    const stat = fs.statSync(file);
    assert.ok(stat.isFile() && !stat.isDirectory());
    assert.equal(stat.size, 5);
    assert.ok(Math.abs(Date.now() - stat.mtimeMs) < 60_000);
    fs.utimesSync(file, 1000, 2000);
    assert.equal(fs.statSync(file).mtimeMs, 2_000_000);
    fs.chmodSync(file, 0o600);
    assert.equal(fs.statSync(file).mode & 0o777, 0o600);
    fs.symlinkSync('file', link);
    assert.equal(fs.readlinkSync(link), 'file');
    assert.ok(fs.lstatSync(link).isSymbolicLink());
    assert.equal(fs.realpathSync(link), fs.realpathSync(file));
    assert.equal(fs.statSync(path.join(dir, 'none'), { throwIfNoEntry: false }), undefined);
    assert.ok(fs.statfsSync(dir).bavail > 0);
  }),

  'Parts of a file': inFolder(async (dir) => {
    const file = path.join(dir, 'file');
    const fd = fs.openSync(file, 'w+');
    fs.writeSync(fd, '0123456789');
    fs.writeSync(fd, 'xy', 3);
    fs.fsyncSync(fd);
    const part = Buffer.alloc(4);
    assert.equal(fs.readSync(fd, part, 0, 4, 2), 4);
    assert.equal(part.toString(), '2xy5');
    fs.ftruncateSync(fd, 3);
    fs.closeSync(fd);
    assert.equal(fs.readFileSync(file, 'utf8'), '012');
    const handle = await fs.promises.open(file, 'a+');
    await handle.appendFile('\nline 2\n');
    await handle.close();
    const lines = [];
    const again = await fs.promises.open(file);
    for await (const line of again.readLines()) lines.push(line);
    assert.deepEqual(lines, ['012', 'line 2']);
  }),

  'A large file through streams': inFolder(async (dir) => {
    const { createHash, randomBytes } = require('node:crypto');
    const [from, to] = [path.join(dir, 'from'), path.join(dir, 'to')];
    const data = randomBytes(20 * 1024 * 1024);
    fs.writeFileSync(from, data);
    await pipeline(fs.createReadStream(from), fs.createWriteStream(to));
    assert.equal(fs.statSync(to).size, data.length);
    const hash = createHash('sha256');
    await pipeline(fs.createReadStream(to), hash);
    assert.equal(hash.digest('hex'), createHash('sha256').update(data).digest('hex'));
    let part = '';
    for await (const chunk of fs.createReadStream(from, { start: 10, end: 13 })) {
      part += chunk.toString('hex');
    }
    assert.equal(part, data.subarray(10, 14).toString('hex'));
  }),

  'File names in any language': inFolder((dir) => {
    const names = ['with space', '你好.txt', 'emoji 😀'];
    for (const name of names) fs.writeFileSync(path.join(dir, name), name);
    assert.deepEqual(fs.readdirSync(dir).sort(), names.sort());
    for (const name of names) assert.equal(fs.readFileSync(path.join(dir, name), 'utf8'), name);
  }),

  'fs.watch notices a change': inFolder(async (dir) => {
    const controller = new AbortController();
    const changes = [];
    const watcher = fs.watch(dir, { signal: controller.signal },
                             (type, name) => changes.push(`${type} ${name}`));
    try {
      // It can take a moment until the system reports changes.
      for (let i = 0; i < 100 && changes.length === 0; i++) {
        fs.writeFileSync(path.join(dir, `file-${i}`), '');
        await sleep(50);
      }
      assert.ok(changes.length > 0, 'nothing was reported within 5 seconds');
    } finally {
      watcher.close();
    }
  }),

  'Errors say what went wrong': inFolder(async (dir) => {
    const missing = path.join(dir, 'missing');
    assert.throws(() => fs.readFileSync(missing),
                  { code: 'ENOENT', syscall: 'open', path: missing });
    await assert.rejects(fs.promises.readFile(missing), { code: 'ENOENT' });
    assert.throws(() => fs.readFileSync(dir), { code: 'EISDIR' });
    assert.throws(() => fs.mkdirSync(dir), { code: 'EEXIST' });
    const copy = fs.createWriteStream(path.join(dir, 'copy'));
    await assert.rejects(pipeline(fs.createReadStream(missing), copy), { code: 'ENOENT' });
  }),

  'Files of the script can be read'() {
    assert.match(fs.readFileSync(__filename, 'utf8'), /^\/\/ The file system and paths\./);
    assert.ok(fs.readdirSync(__dirname).includes('files.js'));
  },

  'Paths'() {
    assert.equal(path.join('/a/b', '../c', './d.txt'), '/a/c/d.txt');
    assert.equal(path.resolve('/a', 'b', '/c', 'd'), '/c/d');
    assert.equal(path.relative('/a/b/c', '/a/d'), '../../d');
    assert.deepEqual(path.parse('/home/x/file.tar.gz'),
                     { root: '/', dir: '/home/x', base: 'file.tar.gz', ext: '.gz', name: 'file.tar' });
    assert.equal(path.win32.join('a', 'b'), 'a\\b');
    const { fileURLToPath, pathToFileURL } = require('node:url');
    assert.equal(pathToFileURL('/a b/ü').href, 'file:///a%20b/%C3%BC');
    assert.equal(fileURLToPath('file:///a%20b'), '/a b');
  },

  'Copying folders, finding files and reading a folder piece by piece': inFolder(async (dir) => {
    fs.mkdirSync(path.join(dir, 'a/b'), { recursive: true });
    fs.writeFileSync(path.join(dir, 'a/one.txt'), '1');
    fs.writeFileSync(path.join(dir, 'a/b/two.txt'), '2');
    fs.cpSync(path.join(dir, 'a'), path.join(dir, 'copy'), { recursive: true });
    await fs.promises.cp(path.join(dir, 'a'), path.join(dir, 'later'), { recursive: true });
    assert.deepEqual(fs.globSync('**/two.txt', { cwd: dir }).sort(),
                     ['a/b/two.txt', 'copy/b/two.txt', 'later/b/two.txt']);
    const names = [];
    for await (const entry of await fs.promises.opendir(dir)) names.push([entry.name, entry.isDirectory()]);
    assert.deepEqual(names.sort(), [['a', true], ['copy', true], ['later', true]]);
    assert.ok(fs.statfsSync(dir).blocks > 0);
    assert.equal(await (await fs.openAsBlob(path.join(dir, 'a/one.txt'))).text(), '1');
  }),
};
