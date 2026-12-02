import assert from 'node:assert/strict';
import test from 'node:test';
import { warningTiming } from './warningTiming.js';

test('a late poll cannot keep showing a positive countdown after the server deadline', () => {
  const deadline = '2026-12-02T15:00:00Z';
  const operation = { state: 'countdown', warning_deadline: deadline, seconds_remaining: 8 };
  assert.match(warningTiming(operation, Date.parse(deadline) - 3200), /4 seconds/);
  assert.match(warningTiming(operation, Date.parse(deadline) + 1), /Countdown ended/);
});
test('a missing or expired Pico acknowledgement displays an explicit status', () => {
  assert.match(warningTiming({ state: 'pending_warning' }), /updated warning status/);
  assert.match(warningTiming({ state: 'pending_warning', acknowledgement_deadline: '2026-12-01T12:00:00Z' },
    Date.parse('2026-12-02T12:00:00Z')), /response deadline passed/);
});
