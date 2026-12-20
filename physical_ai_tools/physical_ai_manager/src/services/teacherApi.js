import { apiRequest } from './apiClient';

export const listClassrooms = (token) =>
  apiRequest('/teacher/classrooms', 'GET', token);

export const createClassroom = (token, name) =>
  apiRequest('/teacher/classrooms', 'POST', token, { name });

export const getClassroom = (token, classroomId) =>
  apiRequest(`/teacher/classrooms/${classroomId}`, 'GET', token);

export const renameClassroom = (token, classroomId, name) =>
  apiRequest(`/teacher/classrooms/${classroomId}`, 'PATCH', token, { name });

export const deleteClassroom = (token, classroomId) =>
  apiRequest(`/teacher/classrooms/${classroomId}`, 'DELETE', token);

export const createStudent = (token, classroomId, body) =>
  apiRequest(`/teacher/classrooms/${classroomId}/students`, 'POST', token, body);

export const patchStudent = (token, studentId, body) =>
  apiRequest(`/teacher/students/${studentId}`, 'PATCH', token, body);

// `withoutHub`: the teacher's or the admin's explicit „Ohne Hugging Face
// fortfahren" after a 503 `hub_unreachable` (utils/deletionRequest.js::
// runStudentDeletion); adminApi.js sends it the same way.
export const withoutHubQuery = ({ withoutHub = false } = {}) => (withoutHub ? '?proceed_without_hub=true' : '');

export const deleteStudent = (token, studentId, opts) =>
  apiRequest(`/teacher/students/${studentId}${withoutHubQuery(opts)}`, 'DELETE', token);

export const resetStudentPassword = (token, studentId, newPassword) =>
  apiRequest(`/teacher/students/${studentId}/password`, 'POST', token, {
    new_password: newPassword,
  });

// Training hours (credit system v2, spec §8.3): a delta only — `delta > 0`
// assigns from the teacher's free pool hours, `delta < 0` reclaims the
// student's FREE hours (reserved and spent hours never come back). Each change
// carries the client's `request_id`. Answers `{new_amount, pool_available,
// hours_free, hours_reserved, hours_spent}`.
export const changeStudentHours = (token, studentId, { delta, request_id }) =>
  apiRequest(`/teacher/students/${studentId}/credits`, 'POST', token, { delta, request_id });

export const listStudentTrainings = (token, studentId) =>
  apiRequest(`/teacher/students/${studentId}/trainings`, 'GET', token);

// „Training stoppen" (decision 13): the same rules as the student's
// „Abbrechen" — after a GPU trained, the newest ready checkpoint is published.
export const getStudentStopPreview = (token, studentId, trainingId) =>
  apiRequest(
    `/teacher/students/${studentId}/trainings/${trainingId}/stop-preview`,
    'GET',
    token
  );

export const stopStudentTraining = (token, studentId, trainingId) =>
  apiRequest(`/teacher/students/${studentId}/trainings/${trainingId}/stop`, 'POST', token);

function historyQuery({ before, limit } = {}) {
  const params = new URLSearchParams();
  if (before !== null && before !== undefined) params.set('before', String(before));
  if (limit) params.set('limit', String(limit));
  const qs = params.toString();
  return qs ? `?${qs}` : '';
}

// The student's hour history, newest first, paged by `before` (a ledger id);
// the answer also carries the student's refused starts (`refusals`).
export const getStudentCreditHistory = (token, studentId, page) =>
  apiRequest(`/teacher/students/${studentId}/credit-history${historyQuery(page)}`, 'GET', token);

// The teacher's own pool account.
export const getTeacherCreditHistory = (token, page) =>
  apiRequest(`/teacher/credit-history${historyQuery(page)}`, 'GET', token);

// Mid-training checkpoint steps the Modal worker mirrored to the model
// repo (leLab-comparison PR-5a). Teacher-only diagnostics.
export const listStudentInferenceRuns = (token, studentId) =>
  apiRequest(`/teacher/students/${studentId}/inference-runs`, 'GET', token);

export const listTrainingCheckpoints = (token, studentId, trainingId) =>
  apiRequest(
    `/teacher/students/${studentId}/trainings/${trainingId}/checkpoints`,
    'GET',
    token
  );

// ---------- Roboter Studio: a student's programs + „Abgaben" (migration 040) ----------
//
// Decision A3: a teacher sees (a) the programs as they stand and (b) the
// snapshots the student handed in. Read-only, and per STUDENT — every one of
// the four routes sits behind `_assert_student_owned` and is scoped on the
// row's own student column, never on `workflows.classroom_id` (routes/teacher.py).

export const listStudentWorkflows = (token, studentId) =>
  apiRequest(`/teacher/students/${studentId}/workflows`, 'GET', token);

export const getStudentWorkflow = (token, studentId, workflowId) =>
  apiRequest(`/teacher/students/${studentId}/workflows/${workflowId}`, 'GET', token);

export const listStudentSubmissions = (token, studentId) =>
  apiRequest(`/teacher/students/${studentId}/submissions`, 'GET', token);

export const getStudentSubmission = (token, studentId, submissionId) =>
  apiRequest(`/teacher/students/${studentId}/submissions/${submissionId}`, 'GET', token);

// ---------- Daily progress entries ----------

export const listProgressEntries = (
  token,
  classroomId,
  { studentId, workgroupId, scope } = {}
) => {
  const params = new URLSearchParams();
  if (studentId) params.set('student_id', studentId);
  if (workgroupId) params.set('workgroup_id', workgroupId);
  if (scope) params.set('scope', scope);
  const qs = params.toString();
  const suffix = qs ? `?${qs}` : '';
  return apiRequest(
    `/teacher/classrooms/${classroomId}/progress-entries${suffix}`,
    'GET',
    token
  );
};

export const createProgressEntry = (token, classroomId, body) =>
  apiRequest(
    `/teacher/classrooms/${classroomId}/progress-entries`,
    'POST',
    token,
    body
  );

export const patchProgressEntry = (token, entryId, note) =>
  apiRequest(`/teacher/progress-entries/${entryId}`, 'PATCH', token, { note });

export const deleteProgressEntry = (token, entryId) =>
  apiRequest(`/teacher/progress-entries/${entryId}`, 'DELETE', token);

// GDPR Art. 17 (launch plan step 5): the open deletion requests of the students
// in the caller's own classrooms, oldest first:
// [{student_id, username, full_name, classroom_id, classroom_name, requested_at, due_by}].
export const listDeletionRequests = (token) =>
  apiRequest('/teacher/deletion-requests', 'GET', token);

// Carries out an OPEN request: the same answer as deleteStudent; 409 when the
// student withdrew it meanwhile (also while the deletion runs).
export const confirmDeletionRequest = (token, studentId, opts) =>
  apiRequest(
    `/teacher/deletion-requests/${encodeURIComponent(studentId)}/confirm${withoutHubQuery(opts)}`,
    'POST',
    token
  );
