import { useCallback, useEffect, useRef, useState } from "react";

export default function usePolling(loader, intervalMs) {
  const [data, setData] = useState(null);
  const [error, setError] = useState(null);
  const [updatedAt, setUpdatedAt] = useState(null);
  const loaderRef = useRef(loader);
  const runRef = useRef(null);
  loaderRef.current = loader;

  useEffect(() => {
    let cancelled = false;
    let timer = null;
    let running = false;
    let again = false;

    async function run() {
      // The next load is only scheduled after this one finishes, so requests never overlap.
      if (cancelled) return;
      if (running) {
        // A reload during a load may follow a change the running request did not see.
        again = true;
        return;
      }
      running = true;
      again = false;
      clearTimeout(timer);
      try {
        const result = await loaderRef.current();
        if (cancelled) return;
        setData(result);
        setError(null);
        setUpdatedAt(new Date());
      } catch (err) {
        // Keep the last data: an old floor plan with a warning beats an empty one.
        if (!cancelled) setError(err);
      } finally {
        running = false;
        if (!cancelled) timer = setTimeout(run, again ? 0 : intervalMs);
      }
    }

    runRef.current = run;
    run();
    return () => {
      cancelled = true;
      clearTimeout(timer);
      runRef.current = null;
    };
  }, [intervalMs]);

  const reload = useCallback(() => {
    if (runRef.current) runRef.current();
  }, []);

  return { data, error, updatedAt, reload };
}
