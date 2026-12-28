// Worker threads.
'use strict';
const assert = require('node:assert/strict');
const { once } = require('node:events');
const path = require('node:path');
const { BroadcastChannel, MessageChannel, Worker, isMainThread, threadId } =
  require('node:worker_threads');

// Runs code in a worker and returns the first message it sends.
async function answer(code, options) {
  const worker = new Worker(code, { eval: true, ...options });
  try {
    return (await once(worker, 'message'))[0];
  } finally {
    await worker.terminate();
  }
}

module.exports = {
  async 'A worker from a file answers messages'() {
    assert.ok(isMainThread);
    const worker = new Worker(path.join(__dirname, '../lib/worker.js'), { workerData: { factor: 2 } });
    worker.postMessage(21);
    const [message] = await once(worker, 'message');
    assert.equal(message.result, 42);
    assert.notEqual(message.threadId, threadId);
    assert.equal(await worker.terminate(), 1);
  },

  async 'Several workers at the same time'() {
    const results = await Promise.all([1, 2, 3, 4].map((n) => answer(`
      const { parentPort, workerData } = require('node:worker_threads');
      let sum = 0;
      for (let i = 0; i < 1e5; i++) sum += workerData;
      parentPort.postMessage(sum);`, { workerData: n })));
    assert.deepEqual(results, [1e5, 2e5, 3e5, 4e5]);
  },

  // Android removes some variables behind the back of Node.js.
  async 'A worker gets the environment variables'() {
    process.env.NODE_TEST_WORKER = 'yes';
    const env = await answer(`require('node:worker_threads').parentPort.postMessage({ ...process.env })`);
    delete process.env.NODE_TEST_WORKER;
    assert.equal(env.NODE_TEST_WORKER, 'yes');
    assert.equal(env.HOME, process.env.HOME);
  },

  async 'Memory that threads share'() {
    const shared = new Int32Array(new SharedArrayBuffer(8));
    const worker = new Worker(`
      const { workerData } = require('node:worker_threads');
      Atomics.add(workerData, 0, 5);
      Atomics.store(workerData, 1, 1);
      Atomics.notify(workerData, 1);`, { eval: true, workerData: shared });
    const ended = once(worker, 'exit');
    const woken = Atomics.waitAsync(shared, 1, 0, 20_000);
    assert.ok(['ok', 'not-equal'].includes(await woken.value), 'the worker never answered');
    await ended;
    assert.equal(shared[0], 5);
  },

  async 'An error in a worker does not end the process'() {
    const worker = new Worker('throw new TypeError("on purpose")', { eval: true });
    const [error] = await once(worker, 'error');
    assert.deepEqual([error.name, error.message], ['TypeError', 'on purpose']);
    const exiting = new Worker('process.exit(3)', { eval: true });
    assert.deepEqual(await once(exiting, 'exit'), [3]);
  },

  async 'Endless recursion in a worker is an error'() {
    const name = await answer(`
      const endless = (n) => 1 + endless(n + 1);
      try { endless(0); } catch (error) {
        require('node:worker_threads').parentPort.postMessage(error.name);
      }`);
    assert.equal(name, 'RangeError');
  },

  async 'fetch, crypto and files in a worker'() {
    const server = require('node:http').createServer((request, response) => response.end('hi'));
    server.listen(0, '127.0.0.1');
    await once(server, 'listening');
    try {
      const result = await answer(`
        const { parentPort, workerData } = require('node:worker_threads');
        (async () => {
          const text = await (await fetch('http://127.0.0.1:' + workerData.port)).text();
          const hash = require('node:crypto').hash('sha1', text);
          parentPort.postMessage([text, hash, require('node:fs').existsSync(workerData.file)]);
        })();`, { workerData: { port: server.address().port, file: __filename } });
      assert.deepEqual(result, ['hi', 'c22b5f9178342609428d6f51b2c5af4c0bde6a42', true]);
    } finally {
      server.close();
      server.closeAllConnections();
    }
  },

  async 'Message channels'() {
    const { port1, port2 } = new MessageChannel();
    const bytes = new Uint8Array([1, 2, 3]);
    port1.postMessage({ bytes }, [bytes.buffer]);
    assert.deepEqual((await once(port2, 'message'))[0], { bytes: new Uint8Array([1, 2, 3]) });
    assert.equal(bytes.length, 0);
    port1.close();
    const [a, b] = [new BroadcastChannel('test'), new BroadcastChannel('test')];
    const received = new Promise((resolve) => { b.onmessage = resolve; });
    a.postMessage('to all');
    assert.equal((await received).data, 'to all');
    a.close();
    b.close();
  },

  async 'A worker cleans up when it ends'() {
    const flag = new Int32Array(new SharedArrayBuffer(4));
    const worker = new Worker(`
      process.on('exit', (code) => { require('node:worker_threads').workerData[0] = code; });
      process.exitCode = 5;
    `, { eval: true, workerData: flag });
    assert.deepEqual(await once(worker, 'exit'), [5]);
    assert.equal(flag[0], 5);
  },
};
