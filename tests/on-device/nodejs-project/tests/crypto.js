// Hashes, encryption, signatures and random numbers. The expected values come
// from the standards that define each method.
'use strict';
const assert = require('node:assert/strict');
const crypto = require('node:crypto');
const { promisify } = require('node:util');

const hex = (text) => Buffer.from(text.replace(/\s/g, ''), 'hex');

module.exports = {
  'Hashes'() {
    const expected = {
      md5: '900150983cd24fb0d6963f7d28e17f72',
      sha1: 'a9993e364706816aba3e25717850c26c9cd0d89d',
      sha256: 'ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad',
      'sha3-256': '3a985da74fe225b2045c172d6bd390bd855f086e3e9d525b46bfe24511431532',
      sha512: 'ddaf35a193617abacc417349ae20413112e6fa4e89a97ea20a9eeee64b55d39a' +
              '2192992a274fc1a836ba3c23a3feebbd454d4423643ce80e2a9ac94fa54ca49f',
    };
    for (const [name, digest] of Object.entries(expected)) {
      assert.equal(crypto.createHash(name).update('a').update('bc').digest('hex'), digest, name);
      assert.equal(crypto.hash(name, 'abc'), digest, name);
    }
    assert.throws(() => crypto.createHash('no such hash'));
  },

  // RFC 4231, test case 2
  'HMAC'() {
    assert.equal(
      crypto.createHmac('sha256', 'Jefe').update('what do ya want for nothing?').digest('hex'),
      '5bdcc146bf60754e6a042426089575c75a003f089d2739839dec58b964ec3843');
  },

  // RFC 7914, sections 11 and 12, and RFC 5869, test case 1
  async 'Keys from passwords: PBKDF2, scrypt and HKDF'() {
    assert.equal(
      crypto.pbkdf2Sync('passwd', 'salt', 1, 64, 'sha256').toString('hex'),
      '55ac046e56e3089fec1691c22544b605f94185216dde0465e68b9d57c20dacbc' +
      '49ca9cccf179b645991664b39d77ef317c71b845b1e30bd509112041d3a19783');
    const scrypt = '7023bdcb3afd7348461c06cd81fd38ebfda8fbba904f8e3ea9b543f6545da1f2' +
                   'd5432955613f0fcf62d49705242a9af9e61e85dc0d651e40dfcf017b45575887';
    const key = await promisify(crypto.scrypt)(
      'pleaseletmein', 'SodiumChloride', 64, { N: 16384, r: 8, p: 1 });
    assert.equal(key.toString('hex'), scrypt);
    const derived = crypto.hkdfSync('sha256', Buffer.alloc(22, 0x0b), hex('000102030405060708090a0b0c'),
                                    hex('f0f1f2f3f4f5f6f7f8f9'), 42);
    assert.equal(Buffer.from(derived).toString('hex'),
                 '3cb25f25faacd57a90434f64d0362f2a2d2d0a90cf1a5a4c5db02d56ecc4c5bf34007208d5b887185865');
  },

  // FIPS 197, appendix C
  'AES'() {
    const block = hex('00112233445566778899aabbccddeeff');
    const keys = {
      'aes-128-ecb': ['000102030405060708090a0b0c0d0e0f', '69c4e0d86a7b0430d8cdb78070b4c55a'],
      'aes-256-ecb': ['000102030405060708090a0b0c0d0e0f101112131415161718191a1b1c1d1e1f',
                      '8ea2b7ca516745bfeafc49904b496089'],
    };
    for (const [name, [key, expected]] of Object.entries(keys)) {
      const cipher = crypto.createCipheriv(name, hex(key), null).setAutoPadding(false);
      assert.equal(cipher.update(block, null, 'hex') + cipher.final('hex'), expected, name);
    }
    const [key, iv] = [crypto.randomBytes(32), crypto.randomBytes(16)];
    const cipher = crypto.createCipheriv('aes-256-cbc', key, iv);
    const secret = Buffer.concat([cipher.update('héllo '), cipher.update('😀'), cipher.final()]);
    const decipher = crypto.createDecipheriv('aes-256-cbc', key, iv);
    assert.equal(decipher.update(secret, null, 'utf8') + decipher.final('utf8'), 'héllo 😀');
  },

  'Encryption that notices changes: AES-GCM and ChaCha20'() {
    for (const name of ['aes-256-gcm', 'chacha20-poly1305']) {
      const [key, iv, aad] = [crypto.randomBytes(32), crypto.randomBytes(12), Buffer.from('header')];
      const options = { authTagLength: 16 };
      const cipher = crypto.createCipheriv(name, key, iv, options).setAAD(aad);
      const secret = Buffer.concat([cipher.update('message'), cipher.final()]);
      const open = (data) => {
        const decipher = crypto.createDecipheriv(name, key, iv, options).setAAD(aad);
        decipher.setAuthTag(cipher.getAuthTag());
        return Buffer.concat([decipher.update(data), decipher.final()]).toString();
      };
      assert.equal(open(secret), 'message', name);
      secret[0] ^= 1;
      assert.throws(() => open(secret), Error, `${name} accepted changed data`);
    }
  },

  async 'RSA keys: sign, encrypt and export'() {
    const { publicKey, privateKey } =
      await promisify(crypto.generateKeyPair)('rsa', { modulusLength: 2048 });
    const signature = crypto.sign('sha256', Buffer.from('text'), privateKey);
    assert.ok(crypto.verify('sha256', Buffer.from('text'), publicKey, signature));
    assert.ok(!crypto.verify('sha256', Buffer.from('other'), publicKey, signature));
    const secret = crypto.publicEncrypt(publicKey, Buffer.from('small'));
    assert.equal(crypto.privateDecrypt(privateKey, secret).toString(), 'small');
    const pem = privateKey.export({ type: 'pkcs8', format: 'pem', cipher: 'aes-256-cbc', passphrase: 'x' });
    assert.ok(crypto.createPrivateKey({ key: pem, passphrase: 'x' }).equals(privateKey));
  },

  'Elliptic curves: Ed25519, ECDSA, ECDH and X25519'() {
    const text = Buffer.from('text');
    for (const [type, options, hash] of [['ed25519', {}, null],
                                         ['ec', { namedCurve: 'P-256' }, 'sha256']]) {
      const { publicKey, privateKey } = crypto.generateKeyPairSync(type, options);
      const signature = crypto.sign(hash, text, privateKey);
      assert.ok(crypto.verify(hash, text, publicKey, signature), type);
    }
    const [a, b] = [crypto.generateKeyPairSync('x25519'), crypto.generateKeyPairSync('x25519')];
    assert.deepEqual(crypto.diffieHellman({ privateKey: a.privateKey, publicKey: b.publicKey }),
                     crypto.diffieHellman({ privateKey: b.privateKey, publicKey: a.publicKey }));
    const [c, d] = [crypto.createECDH('secp256k1'), crypto.createECDH('secp256k1')];
    c.generateKeys();
    d.generateKeys();
    assert.deepEqual(c.computeSecret(d.getPublicKey()), d.computeSecret(c.getPublicKey()));
  },

  async 'Web Crypto'() {
    const { subtle } = globalThis.crypto;
    const digest = await subtle.digest('SHA-256', Buffer.from('abc'));
    assert.equal(Buffer.from(digest).toString('hex'), crypto.hash('sha256', 'abc'));
    const key = await subtle.generateKey({ name: 'AES-GCM', length: 256 }, true, ['encrypt', 'decrypt']);
    const iv = globalThis.crypto.getRandomValues(new Uint8Array(12));
    const secret = await subtle.encrypt({ name: 'AES-GCM', iv }, key, Buffer.from('abc'));
    const back = await subtle.decrypt({ name: 'AES-GCM', iv }, key, secret);
    assert.equal(Buffer.from(back).toString(), 'abc');
    const pair = await subtle.generateKey({ name: 'ECDSA', namedCurve: 'P-256' }, true, ['sign', 'verify']);
    const how = { name: 'ECDSA', hash: 'SHA-256' };
    const signature = await subtle.sign(how, pair.privateKey, Buffer.from('abc'));
    assert.ok(await subtle.verify(how, pair.publicKey, signature, Buffer.from('abc')));
    assert.equal((await subtle.exportKey('jwk', pair.publicKey)).crv, 'P-256');
  },

  'Random numbers'() {
    assert.notDeepEqual(crypto.randomBytes(32), crypto.randomBytes(32));
    assert.match(crypto.randomUUID(), /^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/);
    const numbers = Array.from({ length: 200 }, () => crypto.randomInt(1, 7));
    assert.deepEqual([...new Set(numbers)].sort(), [1, 2, 3, 4, 5, 6]);
    assert.ok(new Set(Array.from({ length: 100 }, Math.random)).size > 95);
  },

  'Comparing secrets, and certificates'() {
    assert.equal(crypto.timingSafeEqual(Buffer.from('a'), Buffer.from('a')), true);
    assert.equal(crypto.timingSafeEqual(Buffer.from('a'), Buffer.from('b')), false);
    const certificate = new crypto.X509Certificate(require('../lib/certificate.json').certificate);
    assert.equal(certificate.checkHost('localhost'), 'localhost');
    assert.ok(certificate.verify(certificate.publicKey));
  },

  'Diffie-Hellman, prime numbers and Argon2'() {
    const [one, two] = [crypto.getDiffieHellman('modp14'), crypto.getDiffieHellman('modp14')];
    one.generateKeys();
    two.generateKeys();
    assert.deepEqual(one.computeSecret(two.getPublicKey()), two.computeSecret(one.getPublicKey()));
    const prime = crypto.generatePrimeSync(64, { bigint: true });
    assert.equal(crypto.checkPrimeSync(prime), true);
    assert.equal(crypto.checkPrimeSync(prime + 1n), false);
    const how = { message: Buffer.alloc(32, 1), nonce: Buffer.alloc(16, 2), secret: Buffer.alloc(8, 3),
                  associatedData: Buffer.alloc(12, 4), parallelism: 4, tagLength: 32, memory: 32, passes: 3 };
    assert.equal(crypto.argon2Sync('argon2id', how).toString('hex'),
                 '0d640df58d78766c08c037a34a8b53c9d01ef0452d75b65eb52520e96b01e659');
  },

  'Keys that a quantum computer cannot break: ML-KEM and ML-DSA'() {
    const secret = crypto.generateKeyPairSync('ml-kem-768');
    const { sharedKey, ciphertext } = crypto.encapsulate(secret.publicKey);
    assert.deepEqual(crypto.decapsulate(secret.privateKey, ciphertext), sharedKey);
    const signing = crypto.generateKeyPairSync('ml-dsa-65');
    const signature = crypto.sign(null, Buffer.from('abc'), signing.privateKey);
    assert.equal(crypto.verify(null, Buffer.from('abc'), signing.publicKey, signature), true);
    assert.equal(crypto.verify(null, Buffer.from('abd'), signing.publicKey, signature), false);
  },
};
