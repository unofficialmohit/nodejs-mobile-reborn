'use strict';
const { parentPort, workerData, threadId } = require('node:worker_threads');

console.log('A worker can write to the log');
parentPort.on('message', (number) => {
  parentPort.postMessage({ result: number * workerData.factor, threadId });
});
