import { useSavedResource } from './useSavedResource';

export function useGroupOperations() {
  const feed = useSavedResource('/api/group-operations', 0, 1000, 4000);
  const settings = useSavedResource('/api/group-operations/settings', 0, 5000, 4000);
  const valid = Array.isArray(feed.data);
  return {
    operations: valid ? feed.data : [], updated: feed.updated,
    error: feed.error || (feed.updated && !valid ? 'Invalid group operation list.' : null),
    settings: settings.error ? null : settings.data,
  };
}
