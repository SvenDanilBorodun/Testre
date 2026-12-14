// Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
//
// Proprietary and confidential. Licensed under the EduBotics End-User
// Licence Agreement; see LICENSE at the repository root.

// „Meine Modelle" without the download onto the robot (spec C, C4-02, RC-11):
// local inference is gone, so a finished model offers no „Herunterladen" and no
// banner asks to start the robot environment for it. „Modell-ID kopieren"
// works without navigator.clipboard (a plain-HTTP origin has none, and a
// browser may refuse the write): the model ID is then selected for the student
// to copy by hand.

import React from 'react';
import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { configureStore } from '@reduxjs/toolkit';
import { Provider } from 'react-redux';
import { afterEach, describe, expect, test, vi } from 'vitest';
import trainingReducer from '../../features/training/trainingSlice';
import MyModels from '../MyModels';

const toast = vi.hoisted(() => Object.assign(vi.fn(), { success: vi.fn(), error: vi.fn() }));
vi.mock('react-hot-toast', () => ({ default: toast }));
vi.mock('../../services/cloudTrainingApi', () => ({ cancelCloudTraining: vi.fn(), continueCloudTraining: vi.fn() }));

const MODEL = 'EduBotics-Solutions/act-omx-pick';
const SELECTED_DE = 'Die Modell-ID ist markiert – kopiere sie mit Strg+C.';

function succeeded() {
  return {
    id: 1,
    status: 'succeeded',
    model_name: MODEL,
    model_type: 'act',
    dataset_name: 'alice/omx_f_pick',
    current_step: 50000,
    total_steps: 50000,
    requested_at: '2026-10-18T10:00:00Z',
    terminated_at: '2026-10-18T12:00:00Z',
    is_mine: true,
  };
}

function renderModels(heartbeatStatus) {
  const store = configureStore({
    reducer: {
      training: trainingReducer,
      auth: (s = { session: { access_token: 't' } }) => s,
      tasks: (s = { heartbeatStatus, taskInfo: {} }) => s,
      ui: (s = { currentPage: 'training' }) => s,
      ros: (s = { rosbridgeUrl: '' }) => s,
    },
  });
  return render(
    <Provider store={store}>
      <MyModels jobs={[succeeded()]} nextReservationHours={3} onContinued={vi.fn()} />
    </Provider>,
  );
}

const clipboardBefore = Object.getOwnPropertyDescriptor(navigator, 'clipboard');

function setClipboard(value) {
  Object.defineProperty(navigator, 'clipboard', { value, configurable: true });
}

afterEach(() => {
  if (clipboardBefore) Object.defineProperty(navigator, 'clipboard', clipboardBefore);
  else delete navigator.clipboard;
  window.getSelection().removeAllRanges();
  vi.clearAllMocks();
});

describe('MyModels offers nothing onto the robot', () => {
  test.each(['connected', 'disconnected'])('no download key with the robot %s', (status) => {
    renderModels(status);
    expect(screen.getByText(MODEL)).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /Herunterladen/ })).toBeNull();
    expect(screen.queryByTitle('Modell auf Roboter herunterladen')).toBeNull();
    expect(screen.queryByTitle('Roboter-Umgebung muss gestartet sein')).toBeNull();
  });

  test('no banner asks to start the robot environment', () => {
    renderModels('disconnected');
    expect(screen.queryByText(/Starte die Roboter-Umgebung/)).toBeNull();
  });

  test('the subtitle says where the models are: trained in the cloud, nothing on the robot', () => {
    renderModels('connected');
    expect(screen.getByText('In der Cloud trainiert')).toBeInTheDocument();
    expect(screen.queryByText(/Lokal/)).toBeNull();
  });
});

describe('„Modell-ID kopieren"', () => {
  test('copies the model ID through the clipboard', async () => {
    const writeText = vi.fn(() => Promise.resolve());
    setClipboard({ writeText });
    renderModels('connected');
    fireEvent.click(screen.getByRole('button', { name: 'Modell-ID kopieren' }));
    expect(writeText).toHaveBeenCalledWith(MODEL);
    await waitFor(() => expect(toast.success).toHaveBeenCalledWith('Modell-ID kopiert'));
  });

  test('without navigator.clipboard it throws nothing and selects the model ID', () => {
    setClipboard(undefined);
    renderModels('connected');
    expect(() => fireEvent.click(screen.getByRole('button', { name: 'Modell-ID kopieren' }))).not.toThrow();
    expect(window.getSelection().toString()).toBe(MODEL);
    expect(toast).toHaveBeenCalledWith(SELECTED_DE);
    expect(toast.success).not.toHaveBeenCalled();
  });

  test('a refused clipboard write selects the model ID', async () => {
    setClipboard({ writeText: vi.fn(() => Promise.reject(new Error('NotAllowedError'))) });
    renderModels('connected');
    fireEvent.click(screen.getByRole('button', { name: 'Modell-ID kopieren' }));
    await waitFor(() => expect(toast).toHaveBeenCalledWith(SELECTED_DE));
    expect(window.getSelection().toString()).toBe(MODEL);
    expect(toast.success).not.toHaveBeenCalled();
  });
});
