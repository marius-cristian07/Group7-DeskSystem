import { useEffect, useState } from 'react';
import { getJson } from '../api/http';
import { pollResource } from './pollResource';

// Each path has one outstanding read. A changed path or an unmount cancels it.
export function useSavedResource(path, revision = 0, interval = 10000, timeout = 8000) {
  const [state, setState] = useState({});
  useEffect(() => {
    if (!path) return;
    async function load(lifetime) {
      try {
        const signal = AbortSignal.any([lifetime, AbortSignal.timeout(timeout)]);
        const data = await getJson(path, { signal, cache: 'no-store' });
        if (!lifetime.aborted) setState({ path, data, updated: new Date() });
      } catch (error) {
        if (!lifetime.aborted) setState(previous => ({
          ...(previous.path === path ? previous : {}), path, error: error.message,
        }));
      }
    }
    return pollResource(load, interval).stop;
  }, [path, revision, interval, timeout]);
  return state.path === path ? state : {};
}
