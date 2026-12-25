// Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
//
// Proprietary and confidential. Licensed under the EduBotics End-User
// Licence Agreement; see LICENSE at the repository root.

// „Hochladen" (owner decision D4, the mockup's confirmUpload, spec §E2, N7):
// the dialog asks the robot what Hugging Face holds (`hubstate`) and says it
// before anything is written.
//   - no dataset there yet: „„…“ hochladen?" and the visibility the new repo
//     gets (the recorded choice, else public: `new_repo_private`), sent as
//     `expected_hub_sha: null` — the robot refuses if one appeared meanwhile;
//   - one there: both versions side by side, „Ersetzen und hochladen" sending
//     the head the dialog showed; a NEWER hub copy says what is lost; on a
//     conflict „Beide behalten" comes first and is the default (§E10);
//   - Hugging Face could not be asked: the dialog says so, and the upload decides
//     at upload time (no `expected_hub_sha` key at all);
//   - the question itself failed: nobody knows who would see it. Nothing is
//     uploaded on a guess, it can be asked again. (The robot is the wall: its
//     upload makes no dataset public that its record calls private.)
//
// „Not there yet" is a FACT of the reply, never the absence of one (V2-2): the
// robot answers a never-uploaded dataset with `hub: null` and its decision
// `local`; `hub: null` with any other decision (not asked, unreachable — and
// then `changed` when the copy here has changes of its own) means it could not
// ask. See `hubKnowledge`.

import React, { useState } from 'react';
import Dialog from './Dialog';
import ConflictChoices from './ConflictChoices';
import PrivateHere, { privateTakesAtStake } from './PrivateHere';
import useHubState from './useHubState';
import Icon from '../../icons/Icon';
import { releasePointerFocus } from '../../Record/ActionBar';
import COPY from '../../../features/editDataset/datenCopy';
import { keepBothTip } from '../../../features/editDataset/model/cardModel';
import {
  fill, fmtDate, fmtKnown, fmtTime, knownNumber, plural,
} from '../../../features/editDataset/model/format';

// An unknown count or duration is „–", never 0 (T2-5).
const eps = (n) => (knownNumber(n) === null ? '–' : plural(n, COPY.count.episodeOne, COPY.count.episodeMany));
const dur = (s) => fmtKnown(s, (v) => fmtTime(v, false));

/**
 * What one `hubstate` reply (§J.4.4) proves about Hugging Face:
 *   'present'  a dataset is there (`hub.exists`);
 *   'absent'   nothing is there yet — an empty repo (`hub.exists` false), or
 *              `hub: null` with the robot's decision `local` (the token's own
 *              namespace listed and the repo not in it);
 *   'unknown'  the reply did not arrive, or the robot could not ask (`hub: null`
 *              with `unknown`, or `changed` decided without the hub).
 */
export function hubKnowledge(status, data) {
  if (status !== 'ready' || !data || typeof data !== 'object') return 'unknown';
  const hub = data.hub;
  if (hub && typeof hub === 'object') return hub.exists ? 'present' : 'absent';
  return data.sync && data.sync.state === 'local' ? 'absent' : 'unknown';
}

export default function UploadCompareDialog({
  card, fetchHubState, onUpload, onKeepBoth, onPull, onClose,
}) {
  const { status, data, again } = useHubState(fetchHubState, card.id);
  const name = (card.local && card.local.display_name) || card.name;
  const hub = data && data.hub;
  const local = (data && data.local) || {};
  const syncState = (data && data.sync && data.sync.state) || (card.sync && card.sync.state);
  const privateNew = !!(data && data.new_repo_private);
  const knowledge = hubKnowledge(status, data);
  const atStake = privateTakesAtStake(data && data.private_here, hub);
  const [agreed, setAgreed] = useState(false);
  const mayGo = atStake.length === 0 || agreed;
  const yes = atStake.length > 0 && agreed ? { publish_private: data.meta_digest } : {};
  const notice = atStake.length > 0
    ? <PrivateHere takes={atStake} total={Number(local.total_episodes) || atStake.length + 1} agreed={agreed} onAgree={setAgreed} /> : null;
  const run = (fn) => (e) => { releasePointerFocus(e); fn(); };

  if (status === 'loading') {
    return (
      <Dialog focusKey={status} title={fill(COPY.upload.newTitle, { name })} icon="cloudUpload" iconTone="accent" onClose={onClose}>
        <p className="dat-small"><Icon name="loading" size={14} className="animate-spin" /> {COPY.upload.checking}</p>
        <div className="dat-acts">
          <button type="button" className="dat-btn" data-autofocus onClick={run(onClose)}>{COPY.tool.cancel}</button>
        </div>
      </Dialog>
    );
  }

  if (status === 'error') {
    return (
      <Dialog focusKey={status} title={fill(COPY.upload.newTitle, { name })} icon="cloudUpload" iconTone="accent" onClose={onClose}>
        <p>{COPY.fetch.unreachable}</p>
        <div className="dat-acts">
          <button type="button" className="dat-btn" onClick={run(onClose)}>{COPY.tool.cancel}</button>
          <button type="button" className="dat-btn dat-btn-primary" data-autofocus onClick={run(again)}>{COPY.player.retry}</button>
        </div>
      </Dialog>
    );
  }

  // Not on Hugging Face yet (or it could not be asked): one plain confirm.
  if (knowledge !== 'present') {
    const unknown = knowledge === 'unknown';
    // An empty repo that already exists keeps its own visibility (create_repo
    // never changes it, §E2 step 2); a new one gets the recorded choice (N7).
    const willBePrivate = hub && typeof hub.private === 'boolean' ? hub.private : privateNew;
    return (
      <Dialog focusKey={status} title={fill(COPY.upload.newTitle, { name })} icon="cloudUpload" iconTone="accent" onClose={onClose}>
        {unknown && data && data.sync && data.sync.reason !== 'not_asked' ? <p>{COPY.fetch.unreachable}</p> : null}
        {unknown ? null : (
          <p data-visibility={willBePrivate ? 'private' : 'public'}>
            {willBePrivate ? COPY.upload.visibilityPrivate : COPY.upload.visibilityPublic}
          </p>
        )}
        {notice}
        <div className="dat-acts">
          <button type="button" className="dat-btn" data-autofocus onClick={run(onClose)}>{COPY.tool.cancel}</button>
          <button
            type="button"
            className="dat-btn dat-btn-primary"
            disabled={!mayGo}
            onClick={run(() => onUpload(unknown
              ? { private: privateNew }
              : { expected_hub_sha: null, private: privateNew, ...yes }))}
          >
            <Icon name="cloudUpload" size={16} />
            {COPY.upload.newButton}
          </button>
        </div>
      </Dialog>
    );
  }

  const head = hub.head || null;
  const conflict = syncState === 'conflict';
  return (
    <Dialog focusKey={status} title={COPY.upload.compareTitle} icon="cloudUpload" iconTone="accent" onClose={onClose} wide={conflict}>
      <div className="dat-cmp">
        <div>
          <small><Icon name="cloud" size={14} />{COPY.upload.onHub}</small>
          <b>{eps(hub.total_episodes)}</b>
          <span>{fill(COPY.upload.onHubMeta, { dur: dur(hub.duration_s), date: fmtDate(hub.last_modified) })}</span>
        </div>
        <div className="dat-now">
          <small><Icon name="hardDrive" size={14} />{COPY.upload.here}</small>
          <b>{eps(local.total_episodes)}</b>
          <span>{fill(COPY.upload.hereMeta, { dur: dur(local.duration_s), date: fmtDate(local.modified_at) })}</span>
        </div>
      </div>
      {conflict ? (
        <>
          <p>{COPY.banner.conflict}</p>
          {notice}
          <ConflictChoices
            inDialog
            onlyLoad={!mayGo}
            tip={keepBothTip(card)}
            onKeepBoth={() => onKeepBoth(head, yes)}
            onLoadOnline={() => onPull(head)}
            onUploadHere={() => onUpload({ expected_hub_sha: head, private: privateNew, ...yes })}
          />
          <div className="dat-acts">
            <button type="button" className="dat-btn" onClick={run(onClose)}>{COPY.tool.cancel}</button>
          </div>
        </>
      ) : (
        <>
          <p>{COPY.upload.replaces}</p>
          {syncState === 'newer' ? (
            <p style={{ color: 'var(--danger-ink)' }}><b>{COPY.upload.attention}</b> {COPY.upload.newerLoses}</p>
          ) : null}
          {notice}
          <div className="dat-acts">
            <button type="button" className="dat-btn" data-autofocus onClick={run(onClose)}>{COPY.tool.cancel}</button>
            <button
              type="button"
              className="dat-btn dat-btn-primary"
              disabled={!mayGo}
              onClick={run(() => onUpload({ expected_hub_sha: head, private: privateNew, ...yes }))}
            >
              {COPY.upload.replaceButton}
            </button>
          </div>
        </>
      )}
    </Dialog>
  );
}
