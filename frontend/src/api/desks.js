import { isValidHeight } from '../utils/height.js';

// signal is optional: the hook passes an AbortController's signal so it can
// stop a request when the user leaves the page. Callers may omit the options.
export async function getJson(path, { signal, ...requestOptions } = {}) {
  let response;
  try {
    response = await fetch(path, { credentials: 'same-origin', ...requestOptions, signal });
  } catch (error) {
    if (error.name === 'AbortError') throw error;
    throw new Error('Cannot connect to the Python backend. Check that it is running.');
  }

  if (response.status === 204) return null;
  let body;
  try {
    body = await response.json();
  } catch (error) {
    // Cancellation can happen while the response body is still being read.
    if (error.name === 'AbortError') throw error;
    throw new Error(`Backend returned an invalid response (HTTP ${response.status}).`);
  }

  // Fetch resolves on HTTP errors too; FastAPI puts the reason in detail.
  if (!response.ok) {
    if (response.status === 401 && typeof window !== 'undefined' && !['/api/login', '/api/me'].includes(path)) {
      window.dispatchEvent(new Event('session-expired'));
    }
    let detail = typeof body?.detail === 'string' ? body.detail : `HTTP ${response.status}`;
    // show the field errors returned by the backend
    if (Array.isArray(body?.detail)) {
      detail = body.detail.map(error => `${error.loc.slice(1).join('.')}: ${error.msg}`).join('; ');
    }
    throw Object.assign(new Error(`Backend request failed: ${detail}`), { status: response.status });
  }

  return body;
}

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
export async function requestDeskHeight(deskId, target) {
  if (!isValidHeight(target)) {
    throw new Error('Enter a number between 680 and 1320 mm.');
  }
  let result;
  try {
    result = await getJson(`/api/desks/${encodeURIComponent(deskId)}/height`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ target_position_mm: target }),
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

export function sendJson(path, method, data) {
  const options = { method, signal: AbortSignal.timeout(10000) };
  if (data !== undefined) {
    options.headers = { 'Content-Type': 'application/json' };
    options.body = JSON.stringify(data);
  }
  return getJson(path, options);
}

export async function moveDesk(deskId, height) {
  const result = await requestDeskHeight(deskId, height);
  if (result.error || result.status !== 'accepted') {
    throw new Error(result.error || 'Movement could not be confirmed. Check the desk before another request.');
  }
  return ['Desk accepted the request for ' + height + ' mm.', result.follow_up_error].filter(Boolean).join(' ');
}
