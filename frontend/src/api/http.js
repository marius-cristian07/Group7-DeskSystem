const backendUrl = (import.meta.env?.VITE_API_BASE_URL || 'http://127.0.0.1:8080').replace(/\/+$/, '');

// signal is optional: the hook passes an AbortController's signal so it can
// stop a request when the user leaves the page. Callers may omit the options.
export async function getJson(path, { signal, ...requestOptions } = {}) {
  const mutation = requestOptions.method && requestOptions.method !== 'GET';
  const deadline = AbortSignal.timeout(mutation ? 15000 : 8000);
  signal = signal ? AbortSignal.any([signal, deadline]) : deadline;
  let response;
  try {
    response = await fetch(`${backendUrl}${path}`, { ...requestOptions, signal });
  } catch (error) {
    if (error.name === 'TimeoutError') {
      throw new Error(mutation ? 'Request timed out. The change may have taken effect. Refresh to confirm.' : 'Read timed out. Try refreshing.');
    }
    if (error.name === 'AbortError') throw error;
    throw new Error(mutation
      ? 'Lost contact with the backend. The change may have taken effect. Refresh to confirm.'
      : 'Cannot connect to the Python backend. Check that it is running.');
  }

  let body;
  try {
    body = await response.json();
  } catch (error) {
    // Cancellation can happen while the response body is still being read.
    if (error.name === 'TimeoutError') {
      throw new Error(mutation ? 'Request timed out. The change may have taken effect. Refresh to confirm.' : 'Read timed out. Try refreshing.');
    }
    if (error.name === 'AbortError') throw error;
    throw new Error(`Backend returned an invalid response (HTTP ${response.status}).`);
  }

  // Fetch resolves on HTTP errors too; FastAPI puts the reason in detail.
  if (!response.ok) {
    let detail = typeof body?.detail === 'string' ? body.detail : `HTTP ${response.status}`;
    // show the field errors returned by the backend
    if (Array.isArray(body?.detail)) {
      detail = body.detail.map(error => `${error.loc.slice(1).join('.')}: ${error.msg}`).join('; ');
    }
    throw Object.assign(new Error(`Backend request failed: ${detail}`), { status: response.status });
  }

  return body;
}
