// Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
//
// Proprietary and confidential. Licensed under the EduBotics End-User
// Licence Agreement; see LICENSE at the repository root.

// The Redux form (`tasks.taskInfo`) -> the TaskInfo wire object of a cloud start
// (spec §6.5, D28, R-5). Pure.
//
// Exactly useRosServiceCaller.sendRecordCommand's mapping, then the overrides.
// The robot echoes this object on /task/status while the run lasts;
// useRosTopicSubscription adopts only a recording into `tasks.taskInfo`, so the
// echo of this inference task changes nothing in the student's Aufnahme form
// (the model's fps never becomes the next recording's).

/**
 * @param {object} form       state.tasks.taskInfo
 * @param {object} overrides  wire keys, e.g. {task_type, policy_path, fps, record_inference_mode}
 * @returns {object} the TaskInfo wire object
 */
export function taskInfoWire(form, overrides = {}) {
  const info = form || {};
  const instructions = Array.isArray(info.taskInstruction) ? info.taskInstruction : [];
  const base = {
    task_name: String(info.taskName || ''),
    task_type: String(info.taskType || ''),
    user_id: String(info.userId || ''),
    task_instruction: instructions.filter((instruction) => instruction.trim() !== ''),
    policy_path: String(info.policyPath || ''),
    record_inference_mode: Boolean(info.recordInferenceMode),
    fps: Number(info.fps) || 0,
    tags: info.tags || [],
    warmup_time_s: Number(info.warmupTime) || 0,
    episode_time_s: Number(info.episodeTime) || 0,
    reset_time_s: Number(info.resetTime) || 0,
    num_episodes: Number(info.numEpisodes) || 0,
    push_to_hub: Boolean(info.pushToHub),
    private_mode: Boolean(info.privateMode),
    use_optimized_save_mode: Boolean(info.useOptimizedSave),
    record_rosbag2: Boolean(info.recordRosBag2),
  };
  return { ...base, ...overrides };
}

export default taskInfoWire;
