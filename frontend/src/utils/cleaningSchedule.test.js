import assert from 'node:assert/strict';
import test from 'node:test';
import { schedulePayload, validateSchedule } from './cleaningSchedule.js';

const limits = { min: 680, max: 1320 };
const schedule = { kind: 'cleaning', name: 'Evening', desk_ids: ['desk-a'], cleaning_height_mm: '1100',
  return_height_mm: '740', start_time: '18:00', end_time: '20:00', timezone: 'Europe/Copenhagen', is_enabled: true };

test('cleaning requires a higher cleaning position and a valid return', () => {
  assert.deepEqual(validateSchedule(schedule, limits), {});
  for (const height of ['1100', '1200', '']) {
    assert.ok(validateSchedule({ ...schedule, return_height_mm: height }, limits).return_height_mm);
  }
  assert.ok(validateSchedule({ ...schedule, end_time: '' }, limits).end_time);
  assert.equal(schedulePayload(schedule).return_height_mm, 740);
});

test('stand-up submits just the standing target and chosen time window', () => {
  const standup = { ...schedule, kind: 'standup', return_height_mm: '' };
  assert.deepEqual(validateSchedule(standup, limits), {});
  assert.equal(schedulePayload(standup).cleaning_height_mm, 1100);
  assert.equal(schedulePayload(standup).end_time, '20:00');
  assert.ok(!('return_height_mm' in schedulePayload(standup)));
  assert.ok(validateSchedule({ ...standup, start_time: '26:00' }, limits).start_time);
});
