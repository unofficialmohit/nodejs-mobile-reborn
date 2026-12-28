// Gives a test an empty folder of its own.
'use strict';
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');

module.exports = () => fs.mkdtempSync(path.join(os.tmpdir(), 'node-test-'));
