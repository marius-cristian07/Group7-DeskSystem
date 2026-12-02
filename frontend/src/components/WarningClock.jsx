import { useEffect, useState } from 'react';
import { warningTiming } from '../utils/warningTiming';

export default function WarningClock({ operation, stale }) {
  const [now, setNow] = useState(Date.now);
  useEffect(() => {
    if (stale) return;
    const timer = setInterval(() => setNow(Date.now()), 500);
    return () => clearInterval(timer);
  }, [stale]);
  return <strong>{stale ? 'Warning status is stale. Countdown unavailable.' : warningTiming(operation, now)}</strong>;
}
