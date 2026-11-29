// @vitest-environment jsdom
import React, { act } from 'react';
import { createRoot } from 'react-dom/client';
import { expect, it, vi } from 'vitest';
import { WarningPanel } from './GroupOperations';
import { acknowledgeWarning } from '../api/groupOperations';
import { splitSegments } from '../utils/historyRules';

vi.mock('../api/groupOperations', () => ({
  acknowledgeWarning: vi.fn(async () => {}), cancelGroup: vi.fn(),
}));

it('only confirms a fresh warning with a visible cancel button in a foreground tab', async () => {
  globalThis.IS_REACT_ACT_ENVIRONMENT = true;
  let intersect;
  vi.stubGlobal('IntersectionObserver', class {
    constructor(handler) { intersect = ratio => handler([{ isIntersecting: ratio > 0, intersectionRatio: ratio }]); }
    observe(node) { expect(node.textContent).toContain('Cancel movement'); }
    disconnect() {}
  });
  const tab = vi.spyOn(document, 'visibilityState', 'get').mockReturnValue('hidden');
  const container = document.createElement('div');
  const root = createRoot(container);
  const feed = { updated: new Date(), operations: [{ operation_id: 'one', state: 'pending_warning',
    desk_ids: ['desk-a'], target_position_mm: 900, cancellable: true }] };
  try {
    await act(() => root.render(<WarningPanel feed={feed} names={{}} />));
    await act(() => intersect(1));
    expect(acknowledgeWarning).not.toHaveBeenCalled();
    tab.mockReturnValue('visible');
    await act(() => intersect(0.2));
    expect(acknowledgeWarning).not.toHaveBeenCalled();
    await act(() => intersect(1));
    expect(acknowledgeWarning).toHaveBeenCalledExactlyOnceWith('one');
    await act(() => root.render(<WarningPanel feed={{ ...feed, error: 'offline' }} names={{}} />));
    await act(() => intersect(1));
    expect(acknowledgeWarning).toHaveBeenCalledTimes(1);
  } finally {
    act(() => root.unmount());
    vi.restoreAllMocks();
    vi.unstubAllGlobals();
  }
});

it('splits plotted lines where no height evidence was collected', () => {
  const points = [0, 50000, 900000].map(t => ({ t, height: 800 }));
  expect(splitSegments(points, 120000)).toEqual([points.slice(0, 2), points.slice(2)]);
});
