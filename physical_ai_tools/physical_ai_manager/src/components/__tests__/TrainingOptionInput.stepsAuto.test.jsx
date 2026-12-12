// Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
//
// Proprietary and confidential. Licensed under the EduBotics End-User
// Licence Agreement; see LICENSE at the repository root.

// D2 (data-pipeline review, owner 2026-12-11): while the student has not
// changed „Schritte", the training length follows the dataset's size. The
// form says so instead of showing a number the cloud will not use, the start
// asks the API for it (`steps_auto`) and still carries the explicit fallback,
// so an older API that ignores the key trains exactly what it trained before.

import React from 'react';
import { fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { configureStore } from '@reduxjs/toolkit';
import { Provider } from 'react-redux';
import { beforeEach, describe, expect, test, vi } from 'vitest';
import toast from 'react-hot-toast';
import trainingReducer, {
  setDefaultTrainingInfo,
  setSteps,
  setStepsAuto,
} from '../../features/training/trainingSlice';
import { signedOut } from '../../features/session/sessionActions';
import authReducer, { setQuota, setSession } from '../../features/auth/authSlice';
import TrainingOptionInput, {
  STEPS_AUTO_DE,
  STEPS_INVALID_DE,
  STEPS_MAX,
  explicitStepsOk,
} from '../TrainingOptionInput';
import TrainingControlPanel from '../TrainingControlPanel';
import * as api from '../../services/cloudTrainingApi';

vi.mock('react-hot-toast', () => ({ default: { success: vi.fn(), error: vi.fn() } }));
vi.mock('../../services/cloudTrainingApi', async (importOriginal) => {
  const real = await importOriginal();
  return {
    newRequestId: real.newRequestId,
    startCloudTraining: vi.fn(() => Promise.resolve({ training_id: 9, reserved_hours: 3, replay: false })),
    getQuota: vi.fn(() => Promise.resolve({})),
  };
});

const fresh = () => trainingReducer(undefined, { type: '@@init' });

beforeEach(() => {
  vi.clearAllMocks();
});

describe('the steps in the training slice', () => {
  test('a fresh form is automatic, with the old 50 000 as the fallback', () => {
    expect(fresh().trainingInfo.stepsAuto).toBe(true);
    expect(fresh().trainingInfo.steps).toBe(50000);
  });

  test('a number the student types is explicit; „automatisch" and „Standardwerte" bring the fallback back', () => {
    let state = trainingReducer(fresh(), setSteps(12000));
    expect(state.trainingInfo).toMatchObject({ steps: 12000, stepsAuto: false });
    expect(trainingReducer(state, setStepsAuto()).trainingInfo).toMatchObject({ steps: 50000, stepsAuto: true });
    expect(trainingReducer(state, setDefaultTrainingInfo()).trainingInfo).toMatchObject({ steps: 50000, stepsAuto: true });
    state = trainingReducer(state, signedOut());
    expect(state.trainingInfo).toMatchObject({ steps: 50000, stepsAuto: true });
  });
});

function mountOptions() {
  const store = configureStore({ reducer: { training: trainingReducer } });
  render(<Provider store={store}><TrainingOptionInput /></Provider>);
  return store;
}

describe('„Schritte" in „Weitere Optionen"', () => {
  test('automatic: no number, the sentence instead', () => {
    mountOptions();
    const input = screen.getByRole('spinbutton', { name: 'Schritte' });
    expect(input).toHaveValue(null);
    expect(input).toHaveAttribute('placeholder', 'automatisch');
    expect(screen.getByText(STEPS_AUTO_DE)).toBeInTheDocument();
    expect(STEPS_AUTO_DE).toBe('automatisch (bis zu 8 Durchläufe durch deine Daten, je nach reservierter Zeit)');
    expect(input).toHaveAccessibleDescription(STEPS_AUTO_DE);
  });

  test('typing a number makes it explicit; emptying the field or „Standardwerte" makes it automatic again', () => {
    const store = mountOptions();
    const input = screen.getByRole('spinbutton', { name: 'Schritte' });
    fireEvent.change(input, { target: { value: '12000' } });
    expect(store.getState().training.trainingInfo).toMatchObject({ steps: 12000, stepsAuto: false });
    expect(input).toHaveValue(12000);
    expect(screen.queryByText(STEPS_AUTO_DE)).toBeNull();
    fireEvent.change(input, { target: { value: '' } });
    expect(store.getState().training.trainingInfo).toMatchObject({ steps: 50000, stepsAuto: true });
    expect(screen.getByText(STEPS_AUTO_DE)).toBeInTheDocument();
    fireEvent.change(input, { target: { value: '3000' } });
    fireEvent.click(screen.getByRole('button', { name: 'Standardwerte' }));
    expect(store.getState().training.trainingInfo).toMatchObject({ steps: 50000, stepsAuto: true });
    expect(input).toHaveValue(null);
  });

  // Verifier finding 2: a value below 1 or no number is no step count (the API
  // refuses steps < 1); the field goes back to automatic instead.
  test.each(['0', '-5', 'abc'])('„%s" makes it automatic again', (value) => {
    const store = mountOptions();
    const input = screen.getByRole('spinbutton', { name: 'Schritte' });
    fireEvent.change(input, { target: { value: '12000' } });
    expect(store.getState().training.trainingInfo.stepsAuto).toBe(false);
    fireEvent.change(input, { target: { value } });
    expect(store.getState().training.trainingInfo).toMatchObject({ steps: 50000, stepsAuto: true });
    expect(screen.getByText(STEPS_AUTO_DE)).toBeInTheDocument();
  });

  // N3: a fraction or more than the API's 500 000 stays in the field as typed (it is
  // refused at „Training starten", below), never silently replaced by „automatisch".
  test.each([['1.5', 1.5], ['600000', 600000]])('„%s" stays as typed', (value, n) => {
    const store = mountOptions();
    fireEvent.change(screen.getByRole('spinbutton', { name: 'Schritte' }), { target: { value } });
    expect(store.getState().training.trainingInfo).toMatchObject({ steps: n, stepsAuto: false });
    expect(screen.queryByText(STEPS_AUTO_DE)).toBeNull();
  });

  test('only a whole number from 1 to the API\'s 500 000 is sent as it is', () => {
    expect(STEPS_MAX).toBe(500000);
    for (const n of [1, 12000, 500000]) expect(explicitStepsOk(n)).toBe(true);
    for (const n of [0, -5, 1.5, 500001, 600000, Number.NaN, '12000', undefined]) expect(explicitStepsOk(n)).toBe(false);
  });
});

function renderPanel(info) {
  const base = fresh();
  const store = configureStore({
    reducer: { training: trainingReducer, auth: authReducer },
    preloadedState: {
      training: { ...base, trainingInfo: { ...base.trainingInfo, datasetRepoId: 'alice/pick', policyType: 'act',
        outputFolderName: 'act-1', ...info } },
    },
  });
  store.dispatch(setSession({ access_token: 'jwt', user: { id: 'u1' } }));
  store.dispatch(setQuota({ account: 'student', hours_free: 5, hours_reserved: 0, hours_spent: 0,
    next_reservation_hours: 3, max_hours_per_training: 3, member_limit_hours: null, member_left_hours: null }));
  render(<Provider store={store}><TrainingControlPanel /></Provider>);
}

async function confirmStart() {
  fireEvent.click(screen.getByRole('button', { name: 'Training starten' }));
  fireEvent.click(within(screen.getByRole('dialog')).getByRole('button', { name: 'Training starten' }));
  await waitFor(() => expect(api.startCloudTraining).toHaveBeenCalledTimes(1));
  return api.startCloudTraining.mock.calls[0][1];
}

describe('the start', () => {
  test('automatic: asks for the dataset-sized steps and still sends the fallback', async () => {
    renderPanel({});
    const args = await confirmStart();
    expect(args.stepsAuto).toBe(true);
    expect(args.trainingParams.steps).toBe(50000);
  });

  test('explicit: the student\'s number and no request for automatic steps', async () => {
    renderPanel({ steps: 12000, stepsAuto: false });
    const args = await confirmStart();
    expect(args.stepsAuto).toBe(false);
    expect(args.trainingParams.steps).toBe(12000);
  });

  test.each([1.5, 600000, 0])('an explicit %s is refused in German and nothing is sent', (steps) => {
    renderPanel({ steps, stepsAuto: false });
    fireEvent.click(screen.getByRole('button', { name: 'Training starten' }));
    expect(toast.error).toHaveBeenCalledWith(STEPS_INVALID_DE);
    expect(screen.queryByRole('dialog')).toBeNull();
    expect(api.startCloudTraining).not.toHaveBeenCalled();
  });

  test('500 000, the API\'s limit, is sent', async () => {
    renderPanel({ steps: 500000, stepsAuto: false });
    const args = await confirmStart();
    expect(args.trainingParams.steps).toBe(500000);
  });

  test('a form without the key (the robot\'s training status, an older saved form) is explicit', async () => {
    renderPanel({ steps: 7000, stepsAuto: undefined });
    const args = await confirmStart();
    expect(args.stepsAuto).toBe(false);
    expect(args.trainingParams.steps).toBe(7000);
  });
});
