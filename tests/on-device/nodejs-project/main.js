// The script of the test app, on both platforms. When the app says 'run', the
// tests start, and the app gets each of their steps on the channel 'test'.
'use strict';
const app = require('node-js-mobile-reborn');
const run = require('./run.js');

let next;
app.on('noted', () => next());

// The app writes a step into its log before the next one begins. If Node.js then
// crashes and takes the app with it, the log says which test did that.
const report = (step) => new Promise((resolve) => {
  next = resolve;
  app.send('test', JSON.stringify(step));
});

app.on('run', () => run(report));

app.on('echo', (message) => app.send('echo', message));

// Either way Node.js must stop, and the app must go on.
app.on('end', (how) => {
  if (how === 'error') throw new Error('Thrown on purpose, to test uncaught errors');
  process.exitCode = 42; // the app calls stop() next
});
