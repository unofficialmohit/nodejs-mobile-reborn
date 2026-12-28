'use strict';
const app = require('node-js-mobile-reborn');

app.on('name', (name) => {
  app.send('greeting', `Hello ${name}, this is Node.js ${process.version}`);
  process.exit(42);
});
