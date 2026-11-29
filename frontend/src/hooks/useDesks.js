import { useCallback, useEffect, useRef, useState } from 'react';
import { getDesks } from '../api/desks';
import { pollResource } from './pollResource';

const empty = { desks: [], loading: true, error: null, lastUpdated: null };

export function useDesks() {
  const [state, setState] = useState(empty);
  const poll = useRef(null);
  useEffect(() => {
    poll.current = pollResource(async lifetime => {
      setState(previous => ({ ...previous, loading: true }));
      try {
        const desks = await getDesks({
          signal: AbortSignal.any([lifetime, AbortSignal.timeout(5000)]),
        });
        if (!lifetime.aborted) setState({ desks, loading: false, error: null, lastUpdated: new Date() });
      } catch (error) {
        if (!lifetime.aborted) setState({ ...empty, loading: false, error: error.message });
      }
    }, 5000);
    return () => { poll.current.stop(); poll.current = null; };
  }, []);
  const refresh = useCallback(() => poll.current?.refresh(), []);
  return { ...state, refresh };
}
