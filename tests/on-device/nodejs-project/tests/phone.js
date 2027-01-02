// What only exists in an app: the connection to it, and what the library sets up.
'use strict';
const assert = require('node:assert/strict');
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');
const { promisify } = require('node:util');

const onPhone = ['android', 'ios'].includes(process.platform);
const [, , nodeVersion, libraryVersion, timeZone] = process.argv;

const tests = {
  'Versions of Node.js and of this library'() {
    assert.equal(process.version, nodeVersion);
    assert.equal(process.versions.mobile, libraryVersion);
  },

  async 'The module that talks to the app'() {
    const app = require('nodejs-mobile-reborn');
    assert.deepEqual(Object.keys(app).sort(), ['off', 'on', 'send']);
    assert.equal((await import('nodejs-mobile-reborn')).send, app.send);
    assert.throws(() => app.send('channel', { not: 'text' }), TypeError);
  },

  'Files can be written in the working and temporary directories'() {
    // An iPhone refuses files in the home directory itself, only a simulator allows them.
    const home = process.platform === 'ios' ? [] : [os.homedir()];
    for (const dir of [process.cwd(), os.tmpdir(), ...home]) {
      const file = path.join(dir, `node-test-${process.pid}`);
      fs.writeFileSync(file, 'ok');
      assert.equal(fs.readFileSync(file, 'utf8'), 'ok');
      fs.unlinkSync(file);
    }
  },

  'The time zone is the one of the phone'() {
    const format = { dateStyle: 'short', timeStyle: 'short' };
    for (const date of [new Date(2026, 0, 1, 12), new Date(2026, 6, 1, 12)]) {
      assert.equal(date.toLocaleString('en', format), date.toLocaleString('en', { ...format, timeZone }));
    }
  },

  // Android sends SIGQUIT to an app that hangs, to find out why. If the Node.js
  // thread does not block it, as every other thread does, the app dies instead.
  'Android can ask why the app hangs'() {
    if (process.platform !== 'android') return 'only on Android';
    const status = fs.readFileSync('/proc/thread-self/status', 'utf8');
    const blocked = BigInt(`0x${/^SigBlk:\s*([0-9a-f]+)$/m.exec(status)[1]}`);
    assert.ok(blocked & (1n << 2n), `signal 3 is not in ${blocked.toString(16)}`);
  },

  // Android tells only Java which they are. Without that, 127.0.0.1 is left.
  async 'The DNS servers of the phone are known'() {
    if (process.platform !== 'android') return 'only on Android';
    const { Resolver } = require('node:dns');
    let servers;
    for (let i = 0; i < 30; i++) {
      servers = new Resolver().getServers();
      if (servers[0] !== '127.0.0.1') return;
      await new Promise((resolve) => setTimeout(resolve, 1000)); // not online yet
    }
    assert.fail(`only ${servers}`);
  },

  // Uncaught errors do not go through process.stderr either. Long ones were cut off.
  async 'What Node.js itself writes is in Logcat, too'() {
    if (process.platform !== 'android') return 'only on Android';
    const { execFile } = require('node:child_process');
    const text = `written at ${Date.now()}`.padStart(3000, '.');
    process._rawDebug(text);
    for (let i = 0; i < 50; i++) {
      const { stdout } = await promisify(execFile)('logcat', ['-d', '-s', 'node'], { maxBuffer: Infinity });
      if (stdout.includes(text)) return;
      await new Promise((resolve) => setTimeout(resolve, 100)); // another thread passes it on
    }
    assert.fail('it is not there');
  },
};

module.exports = onPhone ? tests :
  Object.fromEntries(Object.keys(tests).map((name) => [name, () => 'only in an app']));
