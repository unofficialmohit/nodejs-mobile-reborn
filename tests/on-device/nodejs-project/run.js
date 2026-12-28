// Runs every test in tests/, one after the other. Each file there is one area
// and exports { 'what it checks': function }. A test fails when it throws, and
// counts as skipped when it returns a text that says why.
//
// main.js calls this inside the test app. On a computer, use tests/run-computer.sh.
// tests/report.py turns the steps into something to read.
'use strict';
const fs = require('node:fs');
const path = require('node:path');
const { inspect } = require('node:util');

const TIME_LIMIT = 60_000; // for one test, in milliseconds
const LONGEST_REPORT = 3500; // in bytes, because Android cuts off longer log entries

function load(area) {
  const file = path.join(__dirname, 'tests', `${area}.js`);
  try {
    return Object.entries(require(file)).map(([name, test]) => ({ area, name, test }));
  } catch (error) {
    return [{ area, name: 'the test file loads', test: () => { throw error; } }];
  }
}

function describe(error) {
  let text = error instanceof Error ? inspect(error, { depth: 3 }) : `Thrown: ${inspect(error)}`;
  while (Buffer.byteLength(JSON.stringify(text)) > LONGEST_REPORT) {
    text = `${text.slice(0, Math.floor(text.length * 0.9))}…`;
  }
  return text;
}

async function runOne(test) {
  let timer;
  let onStray;
  const problem = new Promise((resolve, reject) => {
    timer = setTimeout(() => reject(new Error(`Not finished after ${TIME_LIMIT / 1000} seconds`)),
                       TIME_LIMIT);
    // An error in a callback belongs to the test that is running. It must not
    // end the whole run.
    onStray = reject;
    process.on('uncaughtException', onStray);
  });
  try {
    return await Promise.race([(async () => test())(), problem]);
  } finally {
    clearTimeout(timer);
    process.off('uncaughtException', onStray);
  }
}

async function run(report, only) {
  const areas = fs.readdirSync(path.join(__dirname, 'tests'))
    .map((file) => path.basename(file, '.js'))
    .filter((area) => !only || area === only);
  const tests = areas.sort().flatMap(load);
  const platform = `${process.platform} ${process.arch}`;
  await report({ step: 'begin', node: process.version, platform });
  for (const { area, name, test } of tests) {
    await report({ step: 'start', area, name });
    const began = performance.now();
    const time = () => Math.round(performance.now() - began);
    try {
      const skipped = await runOne(test);
      if (typeof skipped === 'string') await report({ step: 'skip', area, name, reason: skipped });
      else await report({ step: 'pass', area, name, ms: time() });
    } catch (error) {
      await report({ step: 'fail', area, name, ms: time(), error: describe(error) });
    }
  }
  await report({ step: 'end' });
}

module.exports = run;

if (require.main === module) {
  run((event) => console.log(JSON.stringify(event)), process.argv[2]).then(() => process.exit());
}
