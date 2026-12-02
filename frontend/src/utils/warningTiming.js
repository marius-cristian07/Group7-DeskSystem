export function warningTiming(operation, now = Date.now()) {
  const active = operation.state === 'countdown';
  const deadline = Date.parse(active ? operation.warning_deadline : operation.acknowledgement_deadline);
  if (!Number.isFinite(deadline)) return 'Waiting for updated warning status.';
  const remaining = Math.ceil((deadline - now) / 1000);
  if (remaining <= 0) return active ? 'Countdown ended. Waiting for the movement result.' :
    'Pico response deadline passed. Waiting for the movement result.';
  return active ? remaining + ' seconds before movement.' : 'Waiting for the Pico · ' + remaining + ' seconds remaining.';
}
