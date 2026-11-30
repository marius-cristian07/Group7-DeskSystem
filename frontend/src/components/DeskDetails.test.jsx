// @vitest-environment jsdom
import React, { act } from 'react';
import { createRoot } from 'react-dom/client';
import { afterEach, beforeEach, expect, it, vi } from 'vitest';
import DeskDetails from './DeskDetails';
import { requestDeskHeight } from '../api/desks';

vi.mock('../api/desks', () => ({ requestDeskHeight: vi.fn() }));
vi.mock('./DeskHistory', () => ({ default: () => null }));

const desk = { desk_id: 'desk-a', name: 'Desk A', position_mm: 800, speed_mms: 0,
  status: 'Normal', is_anti_collision: false, last_errors: [] };
let root, container;
beforeEach(() => {
  globalThis.IS_REACT_ACT_ENVIRONMENT = true;
  HTMLDialogElement.prototype.showModal = function () { this.open = true; };
  HTMLDialogElement.prototype.close = function () { this.open = false; };
  container = document.createElement('div');
  document.body.append(container);
  root = createRoot(container);
});
afterEach(() => {
  act(() => root.unmount());
  container.remove();
  vi.clearAllMocks();
});

it('offers explicit collision recovery and returns to ordinary controls after a healthy reading', async () => {
  requestDeskHeight.mockResolvedValue({ status: 'accepted', movement_outcome: 'moving' });
  const collision = { ...desk, status: 'Collision', is_anti_collision: true,
    fault_codes: ['collision', 'status_fault'] };
  act(() => root.render(<DeskDetails deskId="desk-a" desk={collision} />));
  const button = [...container.querySelectorAll('button')].find(b => b.textContent === 'Recover collision');
  expect(button).toBeTruthy();
  expect(container.querySelector('#target-height')).toBeNull();
  await act(async () => button.click());
  expect(requestDeskHeight).toHaveBeenCalledExactlyOnceWith('desk-a', 790, true);
  expect(container.textContent).toContain('Wait for a fresh Normal status');
  act(() => root.render(<DeskDetails deskId="desk-a" desk={{ ...desk, position_mm: 790 }} />));
  expect(container.querySelector('#target-height')).toBeTruthy();
  expect(container.textContent).not.toContain('Recover collision');
});

it('does not offer recovery for overloads and disables it for a reserved desk', () => {
  const collision = { ...desk, status: 'Collision', is_anti_collision: true,
    fault_codes: ['collision', 'status_fault'] };
  act(() => root.render(<DeskDetails deskId="desk-a" desk={{ ...collision,
    fault_codes: [...collision.fault_codes, 'overload_up'] }} />));
  expect(container.textContent).not.toContain('Recover collision');
  act(() => root.render(<DeskDetails deskId="desk-a" desk={collision} unavailable="Reserved by a group operation." />));
  const button = [...container.querySelectorAll('button')].find(b => b.textContent === 'Recover collision');
  expect(button.disabled).toBe(true);
  expect(requestDeskHeight).not.toHaveBeenCalled();
});

it.each([
  ['desk_error', 'Desk fault detected', ['collision']],
  ['unverified', 'Completion could not be verified', []],
])('retains accepted delivery and %s across a live refresh', async (outcome, error, faults) => {
  let finish;
  requestDeskHeight.mockImplementation(() => new Promise(resolve => { finish = resolve; }));
  const render = value => act(() => root.render(<DeskDetails deskId="desk-a" desk={value} />));
  render(desk);
  const input = container.querySelector('#target-height');
  act(() => {
    Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value').set.call(input, '1000');
    input.dispatchEvent(new Event('input', { bubbles: true }));
  });
  act(() => container.querySelector('form').dispatchEvent(new Event('submit', { bubbles: true, cancelable: true })));
  expect(requestDeskHeight).toHaveBeenCalledExactlyOnceWith('desk-a', 1000);
  render({ ...desk, is_anti_collision: true });
  await act(async () => finish({ status: 'accepted', accepted_position_mm: 1000,
    at_target: true, movement_outcome: outcome, error, fault_codes: faults }));
  const alert = container.querySelector('[role=alert]');
  expect(alert?.textContent).toMatch(/accepted/i);
  expect(alert.textContent).toContain(error);
  for (const fault of faults) expect(alert.textContent).toContain(fault);
  expect(container.querySelector('button[type=submit]:enabled')).toBeNull();
});
