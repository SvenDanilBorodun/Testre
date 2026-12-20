// Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
//
// Proprietary and confidential. Licensed under the EduBotics End-User
// Licence Agreement; see LICENSE at the repository root.

// The question before a press that takes the arm's torque off: closed, nothing;
// open, the title, the sentence, focus on „Abbrechen", each button its handler.

import React from 'react';
import { fireEvent, render, screen } from '@testing-library/react';
import ArmFallsDialog from '../ArmFallsDialog';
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

  it('every sentence says that the motors switch off and the arm falls', () => {
    for (const text of [copy.LEADER_OFF_DE, copy.LEADER_ON_DE, copy.SCAN_DE, copy.UPDATE_DE, copy.RESET_DE]) {
      expect(text).toMatch(/Motoren werden abgeschaltet/);
      expect(text).toMatch(/fällt/);
    }
  });
});
