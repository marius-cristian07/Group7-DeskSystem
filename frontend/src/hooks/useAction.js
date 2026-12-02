import { useRef, useState } from 'react';

// Forms and desk controls send a mutation only once per deliberate action.
export function useAction() {
  const running = useRef(false);
  const [state, setState] = useState({ busy: false });
  async function perform(task) {
    if (running.current) return;
    running.current = true;
    setState({ busy: true });
    try {
      const message = await task();
      setState({ busy: false, message });
    } catch (error) {
      setState({ busy: false, error: error.message });
    } finally {
      running.current = false;
    }
  }
  return { ...state, perform };
}
