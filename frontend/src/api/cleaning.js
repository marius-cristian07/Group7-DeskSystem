import { getJson } from './http.js';

const path = '/api/cleaning-schedules';

export function saveCleaningSchedule(id, schedule) {
  // a new schedule has no id yet
  return getJson(id == null ? path : `${path}/${id}`, {
    method: id == null ? 'POST' : 'PUT',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(schedule),
  });
}

export function disableCleaningSchedule(id) {
  // this leaves the current run and its return alone
  return getJson(`${path}/${id}/disable`, { method: 'POST' });
}
