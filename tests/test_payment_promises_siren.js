// Run with: node tests/test_payment_promises_siren.js
// One board must never silence an alarm owned by the other.
const assert = require('assert');
const fs = require('fs');
const vm = require('vm');
function gain() {
    return {gain: {value: 1, setValueAtTime() {}, exponentialRampToValueAtTime() {}, cancelScheduledValues() {}}, connect() {}};
}
class Audio {
    constructor() { this.state = 'running'; this.currentTime = 1; this.destination = {}; }
    createGain() { return gain(); }
    createBiquadFilter() { return {frequency: {}, Q: {}, connect() {}}; }
    createOscillator() { return {frequency: {}, detune: {}, connect() {}, start() {}, stop() {}}; }
}
const context = {window: {AudioContext: Audio}, setTimeout() {}, Promise};
vm.runInNewContext(fs.readFileSync('static/tasker_siren.js', 'utf8'), context);
const siren = context.window.AMSTaskerSiren;
siren.start('global'); siren.start('board'); siren.stop('board');
assert(siren.isRunning());
siren.stop('global'); assert(!siren.isRunning());
siren.start('board'); siren.start('global'); siren.stop('global');
assert(siren.isRunning());
siren.stop('board'); assert(!siren.isRunning());
console.log('Shared siren ownership passed');
