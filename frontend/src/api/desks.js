import { getJson } from './http.js';
export { getJson } from './http.js';

/**
 * The Python backend is the only API used by the frontend. Its list endpoint
 * returns Desk[] directly; the single-desk endpoint returns one Desk.
 *
 * @typedef {{time_s: number, errorCode: number}} DeskError
 * @typedef {{desk_id: string, name: string, position_mm: number,
 *   speed_mms: number, status: string, is_anti_collision: boolean,
 *   last_errors: DeskError[]}} Desk
 */

import { isValidHeight } from '../utils/height.js';

/** Fetch the current list (an empty array is a valid result). @returns {Promise<Desk[]>} */
export async function getDesks(options) {
  const desks = await getJson('/api/desks', options);
  if (!Array.isArray(desks)) throw new Error('Backend returned an invalid desk list.');
  return desks;
}

/** Fetch one desk by ID for a detail view. @returns {Promise<Desk>} */
export function getDesk(deskId, options) {
  // Keep special characters in the ID from changing the URL path.
  return getJson(`/api/desks/${encodeURIComponent(deskId)}`, options);
}

/** Check that the backend responds; this does not check the simulator or database.
 * @returns {Promise<{status: string}>} */
export function getHealth(options) {
  return getJson('/api/health', options);
}

/** Send once: transport errors can happen after the desk accepted the command. */
export async function requestDeskHeight(deskId, target, recoverCollision = false) {
  if (!isValidHeight(target)) {
    throw new Error('Enter a number between 680 and 1320 mm.');
  }
  let result;
  try {
    result = await getJson(`/api/desks/${encodeURIComponent(deskId)}/height`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ target_position_mm: target, ...(recoverCollision ? { recover_collision: true } : {}) }),
    });
  } catch (error) {
    if (error.status && error.status < 500) throw error;
    throw new Error(`${error.message} Acceptance could not be confirmed. Check the desk height before sending a request.`);
  }
  if (!['accepted', 'failed', 'unknown'].includes(result?.status)) {
    throw new Error('Acceptance could not be confirmed. Check the desk height before sending a request.');
  }
  return result;
}
