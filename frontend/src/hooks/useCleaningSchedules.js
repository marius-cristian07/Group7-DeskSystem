import { useState } from 'react';
import { useSavedResource } from './useSavedResource';

export function useCleaningSchedules() {
  const [revision, setRevision] = useState(0);
  const [offset, setOffset] = useState(0);
  const path = '/api/cleaning-schedules';
  const settings = useSavedResource(path + '/settings', revision, 5000);
  const schedules = useSavedResource(path, revision, 5000);
  const current = useSavedResource('/api/cleaning-schedules/runs?active=true', revision, 5000);
  const history = useSavedResource(path + '/runs?active=false&limit=20&offset=' + offset, revision, 5000);
  const data = settings.data && schedules.data ? {
    ...settings.data, schedules: schedules.data,
  } : null;
  return { data, error: settings.error || schedules.error,
    loading: !data && !settings.error && !schedules.error,
    current, history, offset, setOffset, refresh: () => setRevision(value => value + 1) };
}
