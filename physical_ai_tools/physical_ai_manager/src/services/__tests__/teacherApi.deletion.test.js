// Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
//
// Proprietary and confidential. Licensed under the EduBotics End-User
// Licence Agreement; see LICENSE at the repository root.
//
// The three student-deletion calls carry the teacher's or the admin's explicit
// „Ohne Hugging Face fortfahren“ as `?proceed_without_hub=true` (owner OQ-RV2;
// cloud_training_api/app/routes/teacher.py::delete_student and both
// confirm_deletion_request routes), and nothing without it.

import { confirmDeletionRequest, deleteStudent } from '../teacherApi';
import { confirmAnyDeletionRequest } from '../adminApi';

vi.mock('../cloudConfig', () => ({
  CLOUD_API_URL: 'https://api.test.example',
  assertCloudApiConfigured: vi.fn(),
}));

describe('the student-deletion calls', () => {
  let originalFetch;
  beforeEach(() => {
    originalFetch = global.fetch;
    global.fetch = vi.fn().mockResolvedValue({ ok: true, status: 200, json: async () => ({ ok: true }) });
  });
  afterEach(() => {
    global.fetch = originalFetch;
  });

  const sent = () => global.fetch.mock.calls.map(([url, init]) => [init.method, url]);

  test('send the parameter only when asked', async () => {
    await deleteStudent('jwt', 'stu1');
    await deleteStudent('jwt', 'stu1', { withoutHub: true });
    await confirmDeletionRequest('jwt', 'stu1', { withoutHub: false });
    await confirmDeletionRequest('jwt', 'stu1', { withoutHub: true });
    await confirmAnyDeletionRequest('jwt', 'stu1');
    await confirmAnyDeletionRequest('jwt', 'stu1', { withoutHub: true });
    expect(sent()).toEqual([
      ['DELETE', 'https://api.test.example/teacher/students/stu1'],
      ['DELETE', 'https://api.test.example/teacher/students/stu1?proceed_without_hub=true'],
      ['POST', 'https://api.test.example/teacher/deletion-requests/stu1/confirm'],
      ['POST', 'https://api.test.example/teacher/deletion-requests/stu1/confirm?proceed_without_hub=true'],
      ['POST', 'https://api.test.example/admin/deletion-requests/stu1/confirm'],
      ['POST', 'https://api.test.example/admin/deletion-requests/stu1/confirm?proceed_without_hub=true'],
    ]);
  });
});
