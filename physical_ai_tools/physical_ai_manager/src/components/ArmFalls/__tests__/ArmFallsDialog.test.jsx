// Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
//
// Proprietary and confidential. Licensed under the EduBotics End-User
// Licence Agreement; see LICENSE at the repository root.

// The question before a press that takes the arm's torque off: closed, nothing;
// open, the title, the sentence, focus on „Abbrechen", each button its handler.

import React from 'react';
import { fireEvent, render, screen } from '@testing-library/react';
import ArmFallsDialog, { armContainerRunning, armMayFall } from '../ArmFallsDialog';
import * as copy from '../armFallsCopy';

describe('ArmFallsDialog', () => {
  it('closed: nothing', () => {
    render(<ArmFallsDialog open={false} title="T" text="X" confirmLabel="Los" onCancel={() => {}} onConfirm={() => {}} />);
    expect(screen.queryByRole('alertdialog')).toBeNull();
  });

  it('open: the title, the sentence, focus on „Abbrechen", each button its handler', () => {
    const onCancel = vi.fn();
    const onConfirm = vi.fn();
    render(<ArmFallsDialog open title={copy.SCAN_TITLE_DE} text={copy.SCAN_DE}
      confirmLabel={copy.SCAN_ANYWAY_DE} onCancel={onCancel} onConfirm={onConfirm} />);
    const dialog = screen.getByRole('alertdialog');
    expect(dialog).toHaveAccessibleName(copy.SCAN_TITLE_DE);
    expect(dialog).toHaveAccessibleDescription(copy.SCAN_DE);
    expect(screen.getByRole('button', { name: copy.ARM_FALLS_CANCEL_DE })).toHaveFocus();
    fireEvent.click(screen.getByRole('button', { name: copy.ARM_FALLS_CANCEL_DE }));
    expect(onCancel).toHaveBeenCalledTimes(1);
    expect(onConfirm).not.toHaveBeenCalled();
    fireEvent.click(screen.getByRole('button', { name: copy.SCAN_ANYWAY_DE }));
    expect(onConfirm).toHaveBeenCalledTimes(1);
  });

  // The WAI-ARIA modal dialog pattern, as the Daten dialogs have it (RV2P-5):
  // Escape is „Abbrechen", Tab and Shift+Tab stay inside, focus returns to the
  // button that opened it.
  it('Escape is „Abbrechen"', () => {
    const onCancel = vi.fn();
    const onConfirm = vi.fn();
    render(<ArmFallsDialog open title="T" text="X" confirmLabel="Los" onCancel={onCancel} onConfirm={onConfirm} />);
    fireEvent.keyDown(screen.getByRole('button', { name: copy.ARM_FALLS_CANCEL_DE }), { key: 'Escape' });
    expect(onCancel).toHaveBeenCalledTimes(1);
    expect(onConfirm).not.toHaveBeenCalled();
  });

  it('Tab and Shift+Tab stay on its two buttons', () => {
    render(<ArmFallsDialog open title="T" text="X" confirmLabel="Los" onCancel={() => {}} onConfirm={() => {}} />);
    const cancel = screen.getByRole('button', { name: copy.ARM_FALLS_CANCEL_DE });
    const go = screen.getByRole('button', { name: 'Los' });
    go.focus();
    fireEvent.keyDown(go, { key: 'Tab' });
    expect(cancel).toHaveFocus();
    fireEvent.keyDown(cancel, { key: 'Tab', shiftKey: true });
    expect(go).toHaveFocus();
  });

  // A click on the panel's text moves the browser's focus to the nearest
  // focusable ancestor: the box itself, which therefore holds focus
  // (tabIndex -1, as the Daten dialog's box), so Escape still reaches it and
  // Tab from it stays inside (FVM-7).
  it('the box holds focus, and from it Escape is „Abbrechen" and Tab stays inside', () => {
    const onCancel = vi.fn();
    render(<ArmFallsDialog open title="T" text="X" confirmLabel="Los" onCancel={onCancel} onConfirm={() => {}} />);
    const dialog = screen.getByRole('alertdialog');
    const cancel = screen.getByRole('button', { name: copy.ARM_FALLS_CANCEL_DE });
    const go = screen.getByRole('button', { name: 'Los' });
    dialog.focus();
    expect(dialog).toHaveFocus();
    fireEvent.keyDown(dialog, { key: 'Tab' });
    expect(cancel).toHaveFocus();
    dialog.focus();
    fireEvent.keyDown(dialog, { key: 'Tab', shiftKey: true });
    expect(go).toHaveFocus();
    dialog.focus();
    fireEvent.keyDown(dialog, { key: 'Escape' });
    expect(onCancel).toHaveBeenCalledTimes(1);
  });

  it('focus returns to the opener when it closes', () => {
    function Opener() {
      const [open, setOpen] = React.useState(false);
      return (
        <>
          <button type="button" onClick={() => setOpen(true)}>Öffnen</button>
          <ArmFallsDialog open={open} title="T" text="X" confirmLabel="Los"
            onCancel={() => setOpen(false)} onConfirm={() => setOpen(false)} />
        </>
      );
    }
    render(<Opener />);
    const opener = screen.getByRole('button', { name: 'Öffnen' });
    opener.focus();
    fireEvent.click(opener);
    expect(screen.getByRole('button', { name: copy.ARM_FALLS_CANCEL_DE })).toHaveFocus();
    fireEvent.keyDown(screen.getByRole('button', { name: copy.ARM_FALLS_CANCEL_DE }), { key: 'Escape' });
    expect(screen.queryByRole('alertdialog')).toBeNull();
    expect(opener).toHaveFocus();
  });

  it('a disabled confirm runs nothing', () => {
    const onConfirm = vi.fn();
    render(<ArmFallsDialog open confirmDisabled title="T" text="X" confirmLabel="Los"
      onCancel={() => {}} onConfirm={onConfirm} />);
    expect(screen.getByRole('button', { name: 'Los' })).toBeDisabled();
    fireEvent.click(screen.getByRole('button', { name: 'Los' }));
    expect(onConfirm).not.toHaveBeenCalled();
  });

  it('every sentence says that the motors switch off and the arm falls, and where the hand is not', () => {
    for (const text of [copy.LEADER_OFF_DE, copy.LEADER_ON_DE, copy.SCAN_DE, copy.UPDATE_DE, copy.RESET_DE,
      copy.START_DE]) {
      expect(text).toMatch(/Motoren werden abgeschaltet/);
      expect(text).toMatch(/fällt/);
      expect(text).toMatch(/keine Hand darunter/);
    }
  });

  it('the arm container decides, not the whole tier', () => {
    expect(armContainerRunning({ robot_tier_up: false, container_status: { open_manipulator: 'running' } })).toBe(true);
    expect(armContainerRunning({ robot_tier_up: true, container_status: {} })).toBe(true);
    expect(armContainerRunning({ robot_tier_up: false, container_status: { open_manipulator: 'exited' } })).toBe(false);
    expect(armContainerRunning(null)).toBe(false);
  });

  it('on a Windows PC it is the arm itself, unknown counting as under power; elsewhere the container', () => {
    const TIER = { robot_tier_up: true, container_status: { open_manipulator: 'running' } };
    const at = (torqued, code = 'ok') => ({ ...TIER, host_kind: 'windows', arm: { torqued, follower: { code } } });
    expect([true, null, undefined, 'ja'].map((torqued) => armMayFall(at(torqued)))).toEqual([true, true, true, true]);
    expect(armMayFall(at(false))).toBe(false);
    expect(['no_board', 'not_built', 'something_new', undefined].map((code) => armMayFall(at(null, code)))).toEqual([false, false, true, true]);
    expect(armMayFall({ host_kind: 'windows' })).toBe(true);
    expect(armMayFall({ ...TIER, host_kind: 'pi', arm: { torqued: false } })).toBe(true);
    expect(armMayFall({ ...TIER, robot_tier_up: false, container_status: {} })).toBe(false);
    expect(armMayFall(null)).toBe(false);
  });
});
