'use strict';
const app = require('nodejs-mobile-reborn');

app.on('name', (name) => {
  app.send('greeting', `Hello ${name}, this is Node.js ${process.version}`);
  process.exit(42);
});
