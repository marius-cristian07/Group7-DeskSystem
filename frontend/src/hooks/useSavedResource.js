import { useEffect, useState } from 'react';
import { getJson } from '../api/desks';

// Changing the resource cancels in-flight reads. On a service failure the last
// good response stays available, together with the error and observation time.
export function useSavedResource(path, revision = 0, interval = 10000) {
  const [state, setState] = useState({});
  useEffect(() => {
    if (!path) return;
    const controller = new AbortController();
    let timer;
    async function read() {
      try {
        const data = await getJson(path, {
          signal: AbortSignal.any([controller.signal, AbortSignal.timeout(10000)]),
        });
        if (!controller.signal.aborted) setState({ path, data, updated: new Date() });
      } catch (error) {
        if (!controller.signal.aborted) setState(previous => ({
          ...(previous.path === path && ![401, 403].includes(error.status) ? previous : {}),
          path, error: error.message, status: error.status,
        }));
      } finally {
        if (!controller.signal.aborted && interval) timer = setTimeout(read, interval);
      }
    }
    read();
    return () => { controller.abort(); clearTimeout(timer); };
  }, [path, revision, interval]);
  return path && state.path === path ? state : {};
}
