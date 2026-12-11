// Copyright 2025 ROBOTIS CO., LTD.
// Modifications copyright 2026 Sven Danil Borodun (EduBotics)
//
// Licensed under the Apache License, Version 2.0 (the "License");
// you may not use this file except in compliance with the License.
// You may obtain a copy of the License at
//
//     http://www.apache.org/licenses/LICENSE-2.0
//
// Unless required by applicable law or agreed to in writing, software
// distributed under the License is distributed on an "AS IS" BASIS,
// WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
// See the License for the specific language governing permissions and
// limitations under the License.
//
// Author: Kiwoong Park

import React from 'react';
import { useSelector, useDispatch } from 'react-redux';
import clsx from 'clsx';
import {
  setSeed,
  setNumWorkers,
  setBatchSize,
  setSteps,
  setStepsAuto,
  setLogFreq,
  setSaveFreq,
  setDefaultTrainingInfo,
} from '../features/training/trainingSlice';

// D2 (data-pipeline review, owner 2026-12-11): an empty „Schritte" field is
// automatic, the cloud sets the steps from the dataset's size (about 8 epochs),
// at most what fits in the hours the start reserves.
export const STEPS_AUTO_DE = 'automatisch (bis zu 8 Durchläufe durch deine Daten, je nach reservierter Zeit)';

// The API's limit (routes/training.py::MAX_STEPS, MAX_TRAINING_STEPS' default). Only a whole
// number from 1 to it is sent as typed; TrainingControlPanel refuses anything else in German
// at „Training starten", where the other fields are checked too.
export const STEPS_MAX = 500000;
export const STEPS_INVALID_DE = 'Bitte gib bei „Schritte“ eine ganze Zahl von 1 bis 500.000 ein oder lass das Feld leer (automatisch).';
export const explicitStepsOk = (n) => Number.isInteger(n) && n >= 1 && n <= STEPS_MAX;

const TrainingOptionInput = () => {
  const dispatch = useDispatch();

  const seed = useSelector((state) => state.training.trainingInfo.seed);
  const numWorkers = useSelector((state) => state.training.trainingInfo.numWorkers);
  const batchSize = useSelector((state) => state.training.trainingInfo.batchSize);
  const steps = useSelector((state) => state.training.trainingInfo.steps);
  const stepsAuto = useSelector((state) => state.training.trainingInfo.stepsAuto === true);
  const logFreq = useSelector((state) => state.training.trainingInfo.logFreq);
  const saveFreq = useSelector((state) => state.training.trainingInfo.saveFreq);
  const policyType = useSelector((state) => state.training.trainingInfo.policyType);
  // For ACT the server picks these three itself (RunPod spec §4.11, owner
  // decisions D4/E3): batch size 8, `num_workers` from the GPU host's cores,
  // LeRobot's save interval fixed for resume. A field the server ignores is
  // not offered. Same rule as the API: `model_type.lower() == "act"`.
  const serverChosen = String(policyType ?? '').toLowerCase() === 'act';

  const isTraining = useSelector((state) => state.training.isTraining);

  const classLabel = clsx('su-trn-opt__label', 'flex-1', 'min-w-0');

  const classPanel = clsx('su-plate', 'su-plate--plate', 'su-trn-card', 'w-full', 'min-w-[250px]', 'relative');

  const classTextInput = clsx('su-field', 'su-trn-opt__input', 'h-10', 'px-3', { 'cursor-not-allowed': isTraining });


  const classResetButton = clsx('su-key', 'su-key--md', 'w-full');

  // An empty field, a value below 1 or no number is automatic (the API refuses steps < 1);
  // anything else stays as typed, and explicitStepsOk decides at „Training starten".
  const onStepsChange = (v) => {
    const n = Number(v);
    dispatch(v === '' || !(n >= 1) ? setStepsAuto() : setSteps(n));
  };

  return (
    <div className={classPanel}>
      <div className="su-trn-card__title">
        Weitere Optionen
      </div>

      <div className={clsx('flex', 'items-center', 'gap-3', 'mb-2.5')}>
        <span className={classLabel}>Seed</span>
        <input
          className={classTextInput}
          type="number"
          step="1"
          min={0}
          max={65535}
          value={seed || ''}
          onChange={(e) => dispatch(setSeed(Number(e.target.value) || 0))}
          disabled={isTraining}
          placeholder="Seed eingeben"
        />
      </div>

      {!serverChosen && (
        <div className={clsx('flex', 'items-center', 'gap-3', 'mb-2.5')}>
          <span className={classLabel}>Worker</span>
          <input
            className={classTextInput}
            type="number"
            step="1"
            min={0}
            max={65535}
            value={numWorkers || ''}
            onChange={(e) => dispatch(setNumWorkers(Number(e.target.value) || 0))}
            disabled={isTraining}
            placeholder="Worker eingeben"
          />
        </div>
      )}

      {!serverChosen && (
        <div className={clsx('flex', 'items-center', 'gap-3', 'mb-2.5')}>
          <span className={classLabel}>Batch-Größe</span>
          <input
            className={classTextInput}
            type="number"
            step="1"
            min={0}
            max={65535}
            value={batchSize || ''}
            onChange={(e) => dispatch(setBatchSize(Number(e.target.value) || 0))}
            disabled={isTraining}
            placeholder="Batch-Größe eingeben"
          />
        </div>
      )}

      <div className={clsx('flex', 'items-center', 'gap-3', stepsAuto ? 'mb-1' : 'mb-2.5')}>
        <span className={classLabel}>Schritte</span>
        <input
          className={classTextInput}
          type="number"
          step="1"
          min={0}
          max={STEPS_MAX}
          value={stepsAuto ? '' : steps || ''}
          onChange={(e) => onStepsChange(e.target.value)}
          disabled={isTraining}
          placeholder="automatisch"
          aria-label="Schritte"
          aria-describedby={stepsAuto ? 'training-steps-auto' : undefined}
        />
      </div>
      {stepsAuto && (
        <p id="training-steps-auto" className={clsx('mb-2.5', 'text-xs', 'text-gray-500', 'text-right')}>
          {STEPS_AUTO_DE}
        </p>
      )}

      <div className={clsx('flex', 'items-center', 'gap-3', 'mb-2.5')}>
        <span className={classLabel}>Log-Intervall</span>
        <input
          className={classTextInput}
          type="number"
          step="1"
          min={0}
          max={65535}
          value={logFreq || ''}
          onChange={(e) => dispatch(setLogFreq(Number(e.target.value) || 0))}
          disabled={isTraining}
          placeholder="Log-Intervall eingeben"
        />
      </div>

      {!serverChosen && (
        <div className={clsx('flex', 'items-center', 'gap-3', 'mb-2.5')}>
          <span className={classLabel}>Speicher-Intervall</span>
          <input
            className={classTextInput}
            type="number"
            step="1"
            min={0}
            max={65535}
            value={saveFreq || ''}
            onChange={(e) => dispatch(setSaveFreq(Number(e.target.value) || 0))}
            disabled={isTraining}
            placeholder="Speicher-Intervall eingeben"
          />
        </div>
      )}

      <div className="mb-2 mt-auto" />
      <button type="button" className={classResetButton} onClick={() => dispatch(setDefaultTrainingInfo())}>
        Standardwerte
      </button>
    </div>
  );
};

export default TrainingOptionInput;
