import { getJson } from './http';

export function submitReview(resource, id, action, body) {
  return getJson(`/api/${resource}/${encodeURIComponent(id)}/${action}`, {
    method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body),
  });
}
