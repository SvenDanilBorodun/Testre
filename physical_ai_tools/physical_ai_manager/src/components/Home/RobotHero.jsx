// Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
//
// Proprietary and confidential. Licensed under the EduBotics End-User
// Licence Agreement; see LICENSE at the repository root.
//
// The Start-page hero: the student's ACTUAL robot.
//
// What this replaces: a hand-drawn SVG of a two-finger gantry (matching none
// of the shipped arms) on a `camera-noise` background, under a hardcoded
// „LIVE" pill that rendered identically while the bridge was down. Every part
// of that claimed something the page could not back up.
//
// Two views, both real:
//   * 3D-Modell — the existing `UrdfTwin`, mirroring /joint_states onto the
//     URDF of the detected arm family (omx_f / v1).
//   * Kamera    — the scene camera's MJPEG stream, the same web_video_server
//     URL shape `CameraFeedOverlay` uses, read by hooks/useMjpegStream like
//     every camera picture (2.41.9: it reconnects by itself, and the chip says
//     so while it does).
//
// THREE THINGS HERE ARE LOAD-BEARING:
//
//  1. `UrdfTwin` is imported with React.lazy and mounted ONLY while the bridge
//     is connected. It is a deliberate lazy chunk so three.js (~600 KB) and
//     urdf-loader stay out of the entry bundle that the white-screen CI greps
//     watch across five sites — and Start is the DEFAULT page, so a plain
//     import would pull three.js in for every student on every load.
//
//  2. The camera never starts by itself. Each MJPEG stream costs 5–8 Mbps
//     (measured by audit F26), and thirty students
//     landing on a page that auto-opens a stream is a different product from
//     thirty students landing on a 3D model. The twin is the default; the
//     camera is one deliberate click.
//
//  3. The liveness dot is bound to the twin's own `hasJointData`, which is
//     watchdogged (3 s) and NOT a latch. A dead feed turns the dot grey and
//     says so, instead of leaving a green dot over a frozen pose.

import React, { Suspense, useCallback, useMemo, useRef, useState } from 'react';
import { useSelector } from 'react-redux';

import { Led, RobotIcon, Screen } from '../sucher';
import { releasePointerFocus } from '../sucher/pointerFocus';
import { STREAM_QUALITY, STREAM_RECONNECTING_DE } from '../../constants/streamConfig';
import useMjpegStream from '../../hooks/useMjpegStream';
import { videoStreamUrl } from '../../utils/mjpegStream';
import { usePiMode, videoStreamBase } from '../../utils/piMode';
import { robotDisplayName, robotHelpText } from '../../utils/robotIdentity';

const UrdfTwin = React.lazy(() => import('../UrdfTwin'));

// The „Kamera" key's title while the robot has not yet answered which cameras it has.
export const CAMERA_SEARCHING_DE = 'Kamera wird gesucht …';

// Student-scoped: a personal preference about their own workspace, so it is
// registered in utils/sessionScope.js::STUDENT_SCOPED_KEYS and scrubbed at
// handover. `sessionScope.test.js` fails on any edubotics* key in none of the
// three lists, so this constant and that entry ship together.
export const HOME_VIEW_KEY = 'edubotics_home_view';
const VIEW_TWIN = 'twin';
const VIEW_CAMERA = 'camera';

function readSavedView() {
  try {
    const v = localStorage.getItem(HOME_VIEW_KEY);
    return v === VIEW_CAMERA ? VIEW_CAMERA : VIEW_TWIN;
  } catch {
    return VIEW_TWIN;
  }
}

/**
 * Pick the topic to show. Prefer the scene camera — on a follower-only kit it
 * is the ONLY camera, and on a full OMX it is the one showing the workspace
 * rather than the inside of the gripper. Falls back to whatever is first.
 */
export function pickSceneTopic(topics) {
  const list = Array.isArray(topics) ? topics.filter((t) => typeof t === 'string' && t) : [];
  return list.find((t) => t.includes('scene')) || list[0] || '';
}

/**
 * The hero's stream URL: utils/mjpegStream.js::videoStreamUrl, the one
 * builder of every camera stream URL. It hands web_video_server the BARE
 * topic (the `compressed` transport appends `/compressed` itself; a suffixed
 * name subscribes to `<topic>/compressed/compressed`, which has no publisher
 * and yields a black feed), and it passes the topic RAW, never URL-encoded:
 * web_video_server does not decode its query, so `topic=%2Fscene%2Fimage_raw`
 * names no topic and the hero streamed nothing (2.41.9; found by spec C's
 * verification, OQ-C7). The reader adds the per-attempt token.
 */
export function streamUrlFor(topic, base) {
  return videoStreamUrl(topic, { base, quality: STREAM_QUALITY });
}

/**
 * @param {boolean|null} [jointsLive] — from hooks/useJointLiveness, owned by
 *   HomePage and shared with the Health-Check card. One subscription, two
 *   surfaces: two liveness indicators that can disagree is worse than none,
 *   and it must NOT come from the twin, which is unmounted in camera view.
 * @param {string[]|null} [imageTopics] — from hooks/useRobotImageTopics, owned
 *   by HomePage and shared with the Health-Check card: the robot's camera
 *   topics, null until it answered. NOT `state.ros.imageTopicList`, which only
 *   the Aufnahme / Inferenz grid writes (a fresh session read [] there and the
 *   „Kamera" key stayed disabled until the student had opened one of those).
 * @param {boolean} [camerasSearching] — the same hook: an ask (or one of its
 *   bounded retries) is still to come, so „no topics" means „not answered
 *   yet", never „no camera".
 */
export default function RobotHero({ jointsLive = null, imageTopics = null, camerasSearching = false }) {
  const { piMode } = usePiMode();
  const rosHost = useSelector((s) => s.ros.rosHost);
  const heartbeatStatus = useSelector((s) => s.tasks.heartbeatStatus);
  const robotType = useSelector((s) => s.tasks.taskStatus.robotType);
  const robotProfile = useSelector((s) => s.tasks.taskStatus.robotProfile);
  const caps = useSelector((s) => s.tasks.taskStatus.capabilities);

  const [view, setView] = useState(readSavedView);

  const connected = heartbeatStatus === 'connected';
  const name = robotDisplayName(caps, robotProfile, robotType);
  const help = robotHelpText(caps);
  const sceneTopic = useMemo(() => pickSceneTopic(imageTopics), [imageTopics]);
  const cameraAvailable = connected && !!sceneTopic;
  const streamUrl = useMemo(
    () => (cameraAvailable ? streamUrlFor(sceneTopic, videoStreamBase(rosHost, piMode)) : ''),
    [cameraAvailable, sceneTopic, rosHost, piMode],
  );

  const chooseView = useCallback((next) => {
    setView(next);
    try {
      localStorage.setItem(HOME_VIEW_KEY, next);
    } catch {
      /* storage disabled — the choice just does not survive the session */
    }
  }, []);

  // A remembered „Kamera" must not strand the student on a blank panel when
  // this rig has no camera topic. Fall back to the twin for the session
  // WITHOUT rewriting their choice, so the camera comes back when it does.
  const effectiveView = view === VIEW_CAMERA && !cameraAvailable ? VIEW_TWIN : view;

  // „Not answered yet" is not „no camera": while the robot is still being
  // asked, the key says so.
  let cameraKeyTitle = 'Keine Kamera erkannt';
  if (cameraAvailable) cameraKeyTitle = 'Livebild der Kamera zeigen';
  else if (connected && camerasSearching && imageTopics === null) cameraKeyTitle = CAMERA_SEARCHING_DE;

  // The stream is read only while the camera view is shown (one deliberate
  // click, see 2. above); the chip is live only while frames arrive.
  const imgRef = useRef(null);
  const showCamera = connected && effectiveView === VIEW_CAMERA && !!streamUrl;
  const camera = useMjpegStream(showCamera ? streamUrl : '', imgRef);

  // A real view switch (the two buttons below) releases the pointer focus on a
  // mouse click, like every Sucher key (D11).
  const pick = (next) => (event) => {
    releasePointerFocus(event);
    chooseView(next);
  };

  return (
    <Screen
      power
      className="su-hero h-[280px] sm:h-[340px] md:h-[380px] lg:h-full lg:min-h-[540px]"
    >
      {connected && effectiveView === VIEW_TWIN && (
        <Suspense fallback={<div className="absolute inset-0 eb-sweep" />}>
          <UrdfTwin showChrome={false} chronoTrail />
        </Suspense>
      )}

      {showCamera && (
        <img
          ref={imgRef}
          data-stream={streamUrl}
          alt={`Livebild der Kamera ${sceneTopic}`}
          className="absolute inset-0 w-full h-full object-contain"
        />
      )}

      {/* Flat, unmistakably inert stand-in while there is no robot to render:
          the robot's own sprite, dimmed and still. */}
      {!connected && (
        <div className="su-hero__offline" aria-hidden="true">
          <RobotIcon profile={robotProfile || robotType} light dim size={200} />
        </div>
      )}

      {/* Liveness — the real one. Grey whenever we are not receiving. */}
      <div className="absolute top-4 left-4 z-10 flex items-center gap-2 flex-wrap">
        {connected ? (
          effectiveView === VIEW_TWIN ? (
            <span className="su-hero__chip">
              <Led tone={jointsLive === true ? 'ok' : 'off'} pulse={jointsLive === true ? 'breathe' : 'none'} size={8} />
              <span>{jointsLive === true ? 'Gelenke live' : 'Wartet auf Gelenkdaten …'}</span>
            </span>
          ) : (
            <span className="su-hero__chip">
              <Led
                tone={camera.status === 'live' ? 'ok' : 'off'}
                pulse={camera.status === 'live' ? 'breathe' : 'none'}
                size={8}
              />
              <span>{camera.lost ? STREAM_RECONNECTING_DE : 'Kamerabild'}</span>
            </span>
          )
        ) : (
          <span className="su-hero__chip">
            <Led tone="off" size={8} />
            <span>Nicht verbunden</span>
          </span>
        )}
      </div>

      {/* View switch. Disabled rather than hidden when there is no camera, so
          the student can see the option exists and why it is unavailable. */}
      <div className="su-seg su-seg--glass su-seg--md absolute top-4 right-4 z-10">
        <button
          type="button"
          onClick={pick(VIEW_TWIN)}
          aria-pressed={effectiveView === VIEW_TWIN}
        >
          3D-Modell
        </button>
        <button
          type="button"
          onClick={pick(VIEW_CAMERA)}
          disabled={!cameraAvailable}
          aria-pressed={effectiveView === VIEW_CAMERA}
          title={cameraKeyTitle}
        >
          Kamera
        </button>
      </div>

      {/* Identity. The German name from the wire, never the profile id. */}
      <div className="su-hero__id absolute bottom-0 left-0 right-0 z-10">
        <div className="su-lab">Dein Roboter</div>
        <div className="su-hero__name su-serif">
          {name || 'Roboter wird erkannt …'}
        </div>
        {help && <p className="su-hero__help">{help}</p>}
      </div>
    </Screen>
  );
}
