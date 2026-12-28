// Servers and clients on the phone itself, and one connection to the internet.
'use strict';
const assert = require('node:assert/strict');
const crypto = require('node:crypto');
const { once } = require('node:events');
const http = require('node:http');
const net = require('node:net');
const { json, text } = require('node:stream/consumers');
const { setTimeout: sleep } = require('node:timers/promises');

const HOST = '127.0.0.1';

function credentials() {
  const { certificate, key } = require('../lib/certificate.json');
  return {
    cert: certificate,
    key: crypto.createPrivateKey({ key, format: 'jwk' }).export({ type: 'pkcs8', format: 'pem' }),
  };
}

// Starts the server, runs the test with its port and stops the server.
async function serving(server, test) {
  server.listen(0, HOST);
  await once(server, 'listening');
  try {
    await test(server.address().port);
  } finally {
    server.close();
    server.closeAllConnections?.();
  }
}

// Tries again for a while, because a phone that has just started may not be
// online yet.
async function patiently(attempt) {
  for (let left = 4; ; left--) {
    try {
      return await attempt();
    } catch (error) {
      if (left === 0) throw error;
      await sleep(3000);
    }
  }
}

module.exports = {
  async 'HTTP server and client'() {
    const server = http.createServer(async (request, response) => {
      const body = await text(request);
      response.setHeader('x-method', request.method);
      response.statusCode = request.url === '/missing' ? 404 : 200;
      response.end(JSON.stringify({ url: request.url, body, type: request.headers['content-type'] }));
    });
    await serving(server, async (port) => {
      const ask = async (path, options, body) => {
        const request = http.request({ host: HOST, port, path, ...options });
        request.end(body);
        const [response] = await once(request, 'response');
        return { status: response.statusCode, headers: response.headers, body: await json(response) };
      };
      const plain = await ask('/a?b=c');
      assert.deepEqual([plain.status, plain.headers['x-method'], plain.body.url], [200, 'GET', '/a?b=c']);
      const posted = await ask('/', { method: 'POST', headers: { 'Content-Type': 'text/x' } }, 'héllo');
      assert.deepEqual(posted.body, { url: '/', body: 'héllo', type: 'text/x' });
      assert.equal((await ask('/missing')).status, 404);
    });
  },

  async 'HTTP connections are used again'() {
    const agent = new http.Agent({ keepAlive: true });
    await serving(http.createServer((request, response) => response.end('ok')), async (port) => {
      const reused = [];
      for (let i = 0; i < 3; i++) {
        const request = http.get({ host: HOST, port, agent });
        const [response] = await once(request, 'response');
        assert.equal(await text(response), 'ok');
        reused.push(request.reusedSocket);
        await sleep(10);
      }
      agent.destroy();
      assert.deepEqual(reused, [false, true, true]);
    });
  },

  async 'fetch sends and receives'() {
    const server = http.createServer(async (request, response) => {
      if (request.url === '/moved') return response.writeHead(302, { location: '/' }).end();
      const { method, headers } = request;
      response.setHeader('content-type', 'application/json');
      response.end(JSON.stringify({ method, type: headers['content-type'], body: await text(request) }));
    });
    await serving(server, async (port) => {
      const url = `http://${HOST}:${port}`;
      const large = 'x'.repeat(500_000);
      const response = await fetch(url, { method: 'POST', body: large });
      assert.deepEqual([response.status, response.ok], [200, true]);
      assert.equal((await response.json()).body, large);
      const moved = await fetch(`${url}/moved`);
      assert.deepEqual([moved.redirected, (await moved.json()).method], [true, 'GET']);
      const form = new FormData();
      form.set('field', 'value');
      form.set('file', new Blob(['content']), 'name.txt');
      const sent = await (await fetch(url, { method: 'PUT', body: form })).json();
      assert.match(sent.type, /^multipart\/form-data; boundary=/);
      assert.match(sent.body, /filename="name\.txt"[^]*content/);
      const answers = await Promise.all(Array.from({ length: 20 }, (_, i) =>
        fetch(url, { method: 'POST', body: `${i}` }).then((answer) => answer.json())));
      assert.deepEqual(answers.map(({ body }) => Number(body)), [...Array(20).keys()]);
    });
  },

  async 'fetch gives up when it should'() {
    let port;
    await serving(http.createServer(() => { /* never answers */ }), async (used) => {
      port = used;
      const url = `http://${HOST}:${port}`;
      await assert.rejects(fetch(url, { signal: AbortSignal.timeout(100) }), { name: 'TimeoutError' });
      const controller = new AbortController();
      setTimeout(() => controller.abort(), 20);
      await assert.rejects(fetch(url, { signal: controller.signal }), { name: 'AbortError' });
    });
    // Nobody listens there any more.
    await assert.rejects(fetch(`http://${HOST}:${port}`),
                         (error) => error instanceof TypeError && error.cause.code === 'ECONNREFUSED');
  },

  async 'HTTPS checks the certificate'() {
    const https = require('node:https');
    const { cert, key } = credentials();
    const server = https.createServer({ cert, key }, (request, response) => response.end('secret'));
    await serving(server, async (port) => {
      const [response] = await once(https.get({ host: HOST, port, ca: cert }), 'response');
      assert.ok(response.socket.authorized);
      assert.match(response.socket.getProtocol(), /^TLSv1\.3$/);
      assert.equal(await text(response), 'secret');
      const [error] = await once(https.get({ host: HOST, port }), 'error');
      assert.match(error.code, /SELF_SIGNED|UNABLE_TO_VERIFY/);
    });
  },

  async 'HTTP/2'() {
    const http2 = require('node:http2');
    const server = http2.createServer((request, response) => {
      response.setHeader('x-path', request.url);
      request.pipe(response);
    });
    await serving(server, async (port) => {
      const client = http2.connect(`http://${HOST}:${port}`);
      const request = client.request({ ':path': '/two', ':method': 'POST' });
      request.end('over http2');
      const [headers] = await once(request, 'response');
      assert.deepEqual([headers[':status'], headers['x-path']], [200, '/two']);
      assert.equal(await text(request), 'over http2');
      client.close();
      await once(client, 'close');
    });
  },

  async 'WebSocket'() {
    // The smallest server that will do: it sends back one short message.
    const server = http.createServer();
    server.on('upgrade', (request, socket) => {
      const accept = crypto.createHash('sha1').update(
        `${request.headers['sec-websocket-key']}258EAFA5-E914-47DA-95CA-C5AB0DC85B11`).digest('base64');
      socket.write('HTTP/1.1 101 Switching Protocols\r\nUpgrade: websocket\r\n' +
                   `Connection: Upgrade\r\nSec-WebSocket-Accept: ${accept}\r\n\r\n`);
      socket.on('error', () => {});
      socket.once('data', (frame) => {
        const length = frame[1] & 0x7f;
        const mask = frame.subarray(2, 6);
        const message = frame.subarray(6, 6 + length).map((byte, i) => byte ^ mask[i % 4]);
        socket.write(Buffer.concat([Buffer.of(0x81, length), message]));
        socket.once('data', () => socket.end(Buffer.of(0x88, 0)));
      });
    });
    await serving(server, async (port) => {
      const socket = new WebSocket(`ws://${HOST}:${port}`);
      await once(socket, 'open');
      socket.send('héllo');
      const [{ data }] = await once(socket, 'message');
      assert.equal(data, 'héllo');
      socket.close();
      await once(socket, 'close');
    });
  },

  async 'TCP'() {
    const server = net.createServer((socket) => socket.pipe(socket));
    await serving(server, async (port) => {
      const socket = net.connect(port, HOST);
      const data = crypto.randomBytes(1_000_000);
      socket.end(data);
      assert.ok(Buffer.concat(await socket.toArray()).equals(data));
    });
    const refused = net.connect(1, HOST);
    const [error] = await once(refused, 'error');
    assert.equal(error.code, 'ECONNREFUSED');
  },

  async 'A local socket file'() {
    const fs = require('node:fs');
    const path = require('node:path');
    // A path to a socket may only have about 100 characters, and those on
    // phones are long.
    const before = process.cwd();
    const dir = require('../lib/scratch.js')();
    process.chdir(dir);
    try {
      const server = net.createServer((socket) => socket.end('local')).listen('socket');
      await once(server, 'listening');
      assert.ok(fs.statSync(path.join(dir, 'socket')).isSocket());
      assert.equal(await text(net.connect('socket')), 'local');
      server.close();
      await once(server, 'close');
    } finally {
      process.chdir(before);
      fs.rmSync(dir, { recursive: true });
    }
  },

  async 'UDP'() {
    const dgram = require('node:dgram');
    const [a, b] = [dgram.createSocket('udp4'), dgram.createSocket('udp4')];
    try {
      b.bind(0, HOST);
      await once(b, 'listening');
      a.send('ping', b.address().port, HOST);
      const [message, from] = await once(b, 'message');
      assert.equal(message.toString(), 'ping');
      b.send('pong', from.port, from.address);
      assert.equal((await once(a, 'message'))[0].toString(), 'pong');
    } finally {
      a.close();
      b.close();
    }
  },

  async 'The name localhost'() {
    const { address } = await require('node:dns').promises.lookup('localhost');
    assert.ok(['127.0.0.1', '::1'].includes(address), address);
    assert.deepEqual([net.isIP('::1'), net.isIP('10.0.0.1'), net.isIP('host')], [6, 4, 0]);
  },

  async 'DNS servers answer'() {
    const { Resolver } = require('node:dns').promises;
    const addresses = await patiently(() =>
      Promise.any(['github.com', 'registry.npmjs.org', 'nodejs.org']
        .map((name) => new Resolver({ timeout: 2000, tries: 2 }).resolve4(name))));
    assert.equal(net.isIP(addresses[0]), 4);
  },

  // One of them being down must not fail a release.
  async 'HTTPS to the internet'() {
    const sites = ['https://nodejs.org/dist/index.json', 'https://registry.npmjs.org/is-number/latest',
                   'https://github.com/robots.txt'];
    await patiently(() => Promise.any(sites.map(async (site) => {
      const response = await fetch(site, { signal: AbortSignal.timeout(8000) });
      assert.ok(response.ok, `${site} answered ${response.status}`);
      assert.ok((await response.text()).length > 100);
    })));
  },

  'Trusted certificates'() {
    const tls = require('node:tls');
    assert.ok(tls.getCACertificates('bundled').length > 50);
    assert.ok(Array.isArray(tls.getCACertificates('system')));
  },

  'Lists of addresses'() {
    const list = new net.BlockList();
    list.addAddress('192.0.2.1');
    list.addSubnet('2001:db8::', 32, 'ipv6');
    assert.equal(list.check('192.0.2.1'), true);
    assert.equal(list.check('192.0.2.2'), false);
    assert.equal(list.check('2001:db8::7', 'ipv6'), true);
    assert.equal(new net.SocketAddress({ address: '::1', port: 80, family: 'ipv6' }).port, 80);
  },
};
