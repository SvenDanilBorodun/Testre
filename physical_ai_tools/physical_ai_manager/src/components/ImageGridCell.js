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

import React, { useEffect, useRef } from 'react';
import clsx from 'clsx';
import { useSelector } from 'react-redux';
import { STREAM_QUALITY } from '../constants/streamConfig';
import useMjpegStream from '../hooks/useMjpegStream';
import { videoStreamUrl } from '../utils/mjpegStream';
import { usePiMode, videoStreamBase } from '../utils/piMode';
import Icon from './icons/Icon';

const classImageGridCell = (topic) =>
  clsx(
    // Sucher: a black tile, radius 6, a dashed add tile (inference.css)
    'su-cell',
    { 'su-cell--empty': !topic },
    'relative',
    'bg-gray-100',
    'rounded-3xl',
    'flex',
    'items-center',
    'justify-center',
    'transition-all',
    'duration-300',
    'w-full',
    {
      'border-2 border-dashed border-gray-300 hover:border-gray-400': !topic,
      'bg-white': topic,
    }
  );

const classImageGridCellButton = clsx(
  'absolute',
  'top-2',
  'right-2',
  'w-8',
  'h-8',
  'bg-black',
  'bg-opacity-50',
  'text-white',
  'rounded-full',
  'flex',
  'items-center',
  'justify-center',
  'hover:bg-opacity-70',
  'z-10'
);

// The Aufnahme stage's tile (spec §3.12): the stage draws its own label, badge
// and fallback text, so a BARE cell is only a dark box the image fills.
const CLASS_BARE_CELL = 'relative w-full h-full overflow-hidden bg-[#111618]';
const CLASS_BARE_IMG = 'absolute inset-0 w-full h-full object-cover';
const CLASS_IMG = 'su-cell__img w-full h-full object-cover rounded-3xl bg-gray-100';

// The left and right cells of the Inferenz grid connect after the centre one.
const SIDE_CELL_DELAY_MS = 300;

export default function ImageGridCell({
  topic,
  aspect,
  idx,
  onClose,
  onPlusClick,
  isActive = true,
  style = {},
  // Aufnahme 2.0: no close button, no plus, no aspect ratio, no rounded frame.
  // The stream (URL, Pi proxy, the reader) is the same.
  bare = false,
  // Optional: called ONCE when the picture has been lost for a while (the
  // reader has been reconnecting for RECONNECT_NOTICE_MS without a frame), so
  // a parent can show its own German fallback. Before 2.41.9 this was the
  // <img>'s `onerror`, which fired at once for a failed request and never for
  // a stream that ended. Undefined (the default) changes nothing.
  onStreamError,
  // Optional: called once when a picture reported lost shows a frame again
  // (the reader reconnected by itself), so the parent can drop its fallback.
  onStreamRecovered,
  // Optional: true while the page knows this camera is delivering (the
  // Aufnahme page's /edubotics/signal_status), so a lost picture gets a fresh
  // backoff instead of waiting out a long one (useMjpegStream's `sourceLive`).
  // Undefined changes nothing.
  sourceLive,
}) {
  const rosHost = useSelector((state) => state.ros.rosHost);
  // Orange Pi: MJPEG rides the same-origin /video proxy instead of :8080.
  const { piMode, piModeResolved } = usePiMode();
  const imgRef = useRef(null);

  // Wait for the Pi-mode marker to resolve before building the stream URL —
  // otherwise the first stream is computed off the default piMode=false and,
  // on a Pi, points at the direct :8080 host port instead of the same-origin
  // /video proxy. Mirrors the rest of the codebase, which gates on
  // piModeResolved.
  const streaming = Boolean(piModeResolved && isActive && topic && topic.trim());
  const streamUrl = streaming
    ? videoStreamUrl(topic, { base: videoStreamBase(rosHost, piMode), quality: STREAM_QUALITY })
    : '';
  // 2.41.9: the stream is read by hooks/useMjpegStream (one connection at a
  // time, reconnecting by itself); the <img> only shows its frames. This
  // replaces the F26 cancel-token effect that appended an <img src=stream>.
  const { lost } = useMjpegStream(streamUrl, imgRef, {
    startDelayMs: idx === 0 || idx === 2 ? SIDE_CELL_DELAY_MS : 0,
    sourceLive,
  });

  // Read by the effect below without re-running it.
  const onStreamErrorRef = useRef(onStreamError);
  const onStreamRecoveredRef = useRef(onStreamRecovered);
  useEffect(() => { onStreamErrorRef.current = onStreamError; }, [onStreamError]);
  useEffect(() => { onStreamRecoveredRef.current = onStreamRecovered; }, [onStreamRecovered]);
  const reportedRef = useRef(false);
  useEffect(() => {
    if (lost && !reportedRef.current) {
      reportedRef.current = true;
      if (typeof onStreamErrorRef.current === 'function') onStreamErrorRef.current();
    } else if (!lost && reportedRef.current) {
      reportedRef.current = false;
      if (typeof onStreamRecoveredRef.current === 'function') onStreamRecoveredRef.current();
    }
  }, [lost]);

  const handleClose = (e) => {
    e.stopPropagation();
    onClose(idx);
  };

  const picture = streamUrl ? (
    <img
      ref={imgRef}
      data-stream={streamUrl}
      alt={topic}
      className={bare ? CLASS_BARE_IMG : CLASS_IMG}
      onClick={(e) => e.stopPropagation()}
    />
  ) : null;

  if (bare) {
    return (
      <div className={CLASS_BARE_CELL} style={style}>
        <div className="absolute inset-0">{picture}</div>
      </div>
    );
  }

  return (
    <div
      className={classImageGridCell(topic)}
      onClick={!topic ? () => onPlusClick(idx) : undefined}
      style={{ cursor: !topic ? 'pointer' : 'default', aspectRatio: aspect, ...style }}
    >
      {topic && topic.trim() !== '' && (
        <button type="button" className={classImageGridCellButton} onClick={handleClose} aria-label="Kamera entfernen" title="Kamera entfernen">
          <Icon name="close" size={20} />
        </button>
      )}
      <div className="w-full h-full flex items-center justify-center">
        {picture}
        {(!topic || !isActive) && <Icon name="plus" size="3.75rem" className="text-gray-400" strokeWidth={1.5} />}
      </div>
    </div>
  );
}
