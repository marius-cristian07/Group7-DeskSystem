// One in-flight read per mounted resource. Manual and timer refreshes share it.
export function pollResource(read, interval) {
  const controller = new AbortController();
  let pending;
  async function refresh() {
    if (controller.signal.aborted) return;
    if (!pending) {
      pending = Promise.resolve().then(() => {
        if (!controller.signal.aborted) return read(controller.signal);
      }).finally(() => { pending = undefined; });
    }
    return pending;
  }
  void refresh();
  const timer = setInterval(refresh, interval);
  return {
    refresh,
    stop() {
      controller.abort();
      clearInterval(timer);
    },
  };
}
