// Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
//
// Proprietary and confidential. Licensed under the EduBotics End-User
// Licence Agreement; see LICENSE at the repository root.

// Takes recorded with „Privat“ are only here, and the dataset on Hugging Face is
// public (D-20261225-private-never-goes-public). The robot publishes none of them
// by itself; the student either puts them into a dataset of their own or says yes,
// to exactly the content this dialog shows (`publish_private`). Never preselected.

import React from 'react';
import COPY from '../../../features/editDataset/datenCopy';
import { episodeNumbers, fill } from '../../../features/editDataset/model/format';

/** The numbers (from 0) of those takes, when an upload would show them to everybody; else none. */
export function privateTakesAtStake(numbers, hub) {
  return hub && hub.private === false && Array.isArray(numbers) ? numbers : [];
}

export default function PrivateHere({ takes, total, agreed, onAgree }) {
  const U = COPY.upload;
  const one = takes.length === 1;
  return (
    <div data-private-here="">
      <p>
        {[
          U.privateHerePublic,
          fill(one ? U.privateHereOne : U.privateHereMany, { n: takes.length, list: episodeNumbers(takes.map((n) => n + 1), COPY.count) }),
          takes.length < total
            ? (one ? U.privateHereSplitOne : U.privateHereSplitMany)
            : (one ? U.privateHereAllOne : U.privateHereAllMany),
        ].join(' ')}
      </p>
      <label className="dat-ack">
        <input type="checkbox" checked={agreed} onChange={(e) => onAgree(e.target.checked)} />
        <span>{U.publishPrivate}</span>
      </label>
    </div>
  );
}
