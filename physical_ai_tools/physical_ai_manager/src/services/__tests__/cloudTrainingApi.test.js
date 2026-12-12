// Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
//
// Proprietary and confidential. Licensed under the EduBotics End-User
// Licence Agreement; see LICENSE at the repository root.

// The body of POST /trainings/start. D2 (data-pipeline review, owner
// 2026-12-11): an automatic start adds the top-level `steps_auto: true` and
// keeps `training_params.steps`, which an older API (one that ignores the key)
// trains instead; an explicit start sends exactly what it sent before.

import { startCloudTraining } from '../cloudTrainingApi';

vi.mock('../cloudConfig', () => ({
  CLOUD_API_URL: 'https://api.test.example',
  assertCloudApiConfigured: vi.fn(),
}));

describe('startCloudTraining', () => {
  let originalFetch;
  beforeEach(() => {
    originalFetch = global.fetch;
    global.fetch = vi.fn(async () => ({ ok: true, status: 200, json: async () => ({ training_id: 1 }) }));
  });
  afterEach(() => {
    global.fetch = originalFetch;
  });

  const sentBody = () => JSON.parse(global.fetch.mock.calls[0][1].body);
  const ARGS = { datasetName: 'alice/pick', modelType: 'act', trainingParams: { steps: 50000, seed: 1000 } };

  test('automatic: steps_auto beside the fallback steps', async () => {
    await startCloudTraining('jwt', { ...ARGS, idempotencyKey: 'k', stepsAuto: true });
    expect(global.fetch.mock.calls[0][0]).toBe('https://api.test.example/trainings/start');
    expect(sentBody()).toEqual({ dataset_name: 'alice/pick', model_type: 'act',
      training_params: { steps: 50000, seed: 1000 }, idempotency_key: 'k', steps_auto: true });
  });

  test('explicit: the body of before, without the key', async () => {
    await startCloudTraining('jwt', { ...ARGS, idempotencyKey: 'k', stepsAuto: false });
    expect(sentBody()).toEqual({ dataset_name: 'alice/pick', model_type: 'act',
      training_params: { steps: 50000, seed: 1000 }, idempotency_key: 'k' });
  });
});
