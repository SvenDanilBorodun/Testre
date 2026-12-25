// Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
//
// Proprietary and confidential. Licensed under the EduBotics End-User
// Licence Agreement; see LICENSE at the repository root.
//
// Which host serves this page, and the live health of its agent.
//
// Four hosts serve the one student build, and two questions tell them apart:
// is the robot reached over a network others share (`piMode`: the robot login,
// the encrypted token), and does the page itself set the robot up (`systemHost`:
// the System tab, /api/system instead of the Windows window's control bridge,
// the sentences that name that tab)?
//
//                                       piMode  stationMode  systemHost
//   today's Windows window              -       -            -
//   Orange Pi (an iPad at a station)    yes     -            yes
//   the native app's window (spec C)    -       yes          yes
//
// (The teacher web build never mounts the provider: every flag stays false.)
//
// Two independent signals live here:
//
//   1. `piMode` — resolved ONCE at boot from the STATIC `/pi-mode.json` marker
//      baked into the `-opi` manager image (nginx.opi.conf serves
//      `{"pi":true}`). It gates the System tab and the StartupGate carve-out.
//      Deterministic and independent of agent health — the image IS the Pi
//      flavor. On a NON-Pi image the SPA catch-all answers `/pi-mode.json` with
//      200 + index.html, so we require a VALID JSON parse of `{pi:true}` (the
//      same defensive guard `useVersionCheck` uses against the `/version.json`
//      fallthrough) — a 200-HTML body must NOT flip Pi mode. The marker only
//      ever ADDS Pi mode to a loopback page (a kiosk browser on the Pi): a
//      page whose own host is not loopback is a Pi's whatever the marker
//      answered (verification round C, VC-01; utils/pageHost.js).
//      The native app's station writes `{"pi": false, "station": "windows"}` into
//      the page it serves (`readHostBlock`): its window asks nobody. A page there
//      without that block asks and is answered the same; a marker that did not
//      answer is asked again and decides nothing: the old product may run on the
//      same PC, and a station that takes itself for its page would show no System
//      tab and send its control calls to it (RC-1).
//
//   2. `agentStatus` — the live `/api/system/status` snapshot, probed with
//      BACKOFF (never one-shot): the pi-agent binds its gateway listener only
//      AFTER its boot-time manager `up`, so an early probe 502s through the
//      proxy. This feeds the System window (and the network-aware disconnect
//      wording), NOT the tab gate.
//
// `piMode` MUST resolve before StartupGate decides whether to block (deploy
// plan §6 ordering constraint) — the static marker makes that cheap and
// race-free, and the provider exposes `piModeResolved` so StartupGate can wait
// the few ms it takes.

import React, {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useState,
} from 'react';
import { noteUnauthorized, PI_AUTH_PHASE, usePiAuth } from '../features/piAuth/piAuth';
import { isLoopbackPage, mayBeStationPage } from './pageHost';

// ── module-level cache ───────────────────────────────────────────────────────
//
// Written once the marker resolves (by PiModeProvider), BEFORE `piModeResolved`
// flips true. Retained as the default for a no-arg `rsControlBase()` and read by
// `getPiModeSync()`. The Workshop control components (LeaderToggle / RunControls)
// no longer read it synchronously — they consume `piMode`/`piModeResolved` from
// the context and gate their FIRST Roboter-Studio probe on resolution, so the
// control base is never read before the marker resolves (it defaulted to the
// loopback :8769 during the boot window, i.e. the student's own PC from a remote
// Pi browser). Defaults to false so a non-Pi build AND every unit test with no
// provider behaves exactly as before.
let _piModeCache = false;
let _systemHostCache = false;

export function getPiModeSync() {
  return _piModeCache;
}

// Windows GUI control bridge (roboter_studio_control.py, loopback :8769). On the
// Pi the exact same JSON contract is served SAME-ORIGIN through the manager's
// `/api/system` reverse proxy — from a remote browser `localhost:8769` resolves
// to the student's own PC, so the Roboter-Studio toggle must route host-relative
// in Pi mode. The native app's station serves the contract the same way, and
// :8769 there is the OLD product's, if it runs.
const RS_LOCAL_BASE = 'http://localhost:8769';
const RS_SYSTEM_BASE = '/api/system';

// Resolve the Roboter-Studio control base. Callers holding a live context value
// pass `systemHost` explicitly (the components do, gated on `piModeResolved`) so
// the base can never be resolved before the marker does; a no-arg call falls back
// to the module cache.
export function rsControlBase(systemHost = _systemHostCache) {
  return systemHost ? RS_SYSTEM_BASE : RS_LOCAL_BASE;
}

// ── same-origin robot transports (ALL local rigs) ────────────────────────────
//
// These two helpers are the single source of the LOCAL robot-transport URLs,
// and since 2026-08-06 they are same-origin on EVERY platform, for two
// independent reasons that happen to want the same answer:
//
//   * Orange Pi — school networks routinely filter non-standard ports, and
//     port 80 is the one port guaranteed reachable if the SPA loaded at all.
//   * Windows student rig — SECURITY. rosbridge is unauthenticated, so anyone
//     who can open the socket can publish to /leader/joint_trajectory and drive
//     a physical arm. Serving the page from :80 while connecting to :9090 made
//     that a CROSS-ORIGIN connection, and a WebSocket handshake has no CORS
//     preflight to stop one — so any site open in the student's browser could
//     reach it. The loopback bind was never a boundary against a page running
//     ON that PC. Both host port-publishes are now REMOVED from
//     docker-compose.yml and nginx.conf carries an Origin allowlist on
//     /rosbridge, so the only route in is same-origin from our own page.
//
// The `-opi` compose publishes neither :9090 nor :8080 on the host (SA-05,
// 2026-11-13; the loopback debug publishes were removed, debugging is
// `docker exec`). The un-tunnelled LAN
// ROLLBACK half was deleted in 4d1b046: while those publishes were LAN-bound,
// rosbridge_server 2.7.0's `check_origin` (literally `return True`) made the
// nginx Origin gate skippable rather than defeatable. The student compose
// publishes neither port at all.
//
// Both functions keep their `piMode` parameter purely so the four call sites
// and their tests need no churn — it no longer selects behaviour.

/**
 * Local rosbridge WebSocket URL — always the same-origin nginx proxy
 * (`ws(s)://<origin-host>/rosbridge`). `hostname` is used only as the
 * fallback when there is no DOM (jsdom without a location, SSR); it keeps
 * the same-origin SHAPE rather than naming a port, because :9090 is no
 * longer published on any student rig. `piMode` is vestigial (see above).
 */
export function localRosbridgeUrl(hostname, piMode) {  // eslint-disable-line no-unused-vars
  if (typeof window !== 'undefined' && window.location) {
    const proto = window.location.protocol === 'https:' ? 'wss' : 'ws';
    return `${proto}://${window.location.host}/rosbridge`;
  }
  return `ws://${hostname}/rosbridge`;
}

/**
 * Base URL for web_video_server MJPEG streams (`<base>/stream?topic=…`).
 * Always the same-origin `/video` proxy — a relative URL, which is valid in
 * `<img src>` and is what keeps those requests Origin-less (and therefore
 * deliberately ungated in nginx.conf). `rosHost`/`piMode` are vestigial.
 */
export function videoStreamBase(rosHost, piMode) {  // eslint-disable-line no-unused-vars
  return '/video';
}

// Shared German network-blocked wording (Pi mode). Shown by StartupGate's
// timeout screen and the heartbeat „Getrennt" state instead of the Windows-era
// „Docker prüfen" text, which is actively misleading on a Pi. Since rosbridge
// now rides the same-origin :80 proxy, the old „Port 9090 blockiert" wording
// is itself misleading — the realistic causes are the robot service still
// starting, or a middlebox breaking WebSocket upgrades.
export const PI_PORT_BLOCKED_HINT =
  'Verbindung zum Roboter blockiert? Netzwerk-Anleitung prüfen';
// The same state in the native app's window: nothing lies between the page and
// the robot's service there, so no network guide helps.
export const STATION_DOWN_HINT = 'Die Roboter-Umgebung läuft nicht. Starte sie im Tab „System“.';
export const STATION_LINK_HINT =
  'Die Verbindung zum Roboter-Dienst ist unterbrochen. Bitte kurz warten; hilft das nicht, die Umgebung im Tab „System“ '
  + 'stoppen und neu starten.';

// ── the static Pi-mode marker ────────────────────────────────────────────────

const PI_MARKER_URL = '/pi-mode.json';
const MARKER_TIMEOUT_MS = 4000;

/**
 * Fetch the `/pi-mode.json` marker: `{pi, station, definite}`. `pi` and `station`
 * need a valid JSON parse (the SPA catch-all of a host without a marker answers
 * 200 + index.html). `definite`: the server has answered — a whole 200, whatever
 * is in it, or a 404. A network error, a timeout, a body cut off on its way and
 * every other status say nothing about the host.
 */
export async function fetchPiMarker() {
  const unanswered = { pi: false, station: false, definite: false };
  if (typeof fetch !== 'function') return unanswered;
  const ctrl = typeof AbortController === 'function' ? new AbortController() : null;
  const timer = ctrl ? setTimeout(() => ctrl.abort(), MARKER_TIMEOUT_MS) : null;
  try {
    const res = await fetch(`${PI_MARKER_URL}?_=${Date.now()}`, {
      cache: 'no-store',
      ...(ctrl ? { signal: ctrl.signal } : {}),
    });
    if (!res.ok) return { ...unanswered, definite: res.status === 404 };
    const json = await res.json();
    return { pi: json?.pi === true, station: json?.station === 'windows', definite: true };
  } catch (error) {
    // An HTML body is a whole answer that is no marker.
    return { ...unanswered, definite: error?.name === 'SyntaxError' };
  } finally {
    if (timer) clearTimeout(timer);
  }
}

const HOST_BLOCK_ID = 'edubotics-host';

/**
 * What the native app's station wrote into the page it serves (a JSON data block,
 * native/engine/edubotics_station/static.py): the marker's own answer, there before
 * anybody asks. null on every other host, whose pages have none, and for one that
 * cannot be read: those ask for the marker.
 */
export function readHostBlock() {
  try {
    const said = JSON.parse(document.getElementById(HOST_BLOCK_ID).textContent);
    return said.station === 'windows' ? { pi: said.pi === true, station: true, definite: true } : null;
  } catch {
    return null;
  }
}

/** What a marker makes of this page, for everybody who asks: only a loopback page is no Pi's (VC-01). */
function decide(marker) {
  const isPi = marker.pi || !isLoopbackPage();
  const isStation = marker.station && !isPi;
  _piModeCache = isPi;
  _systemHostCache = isPi || isStation;
  return { isPi, isStation };
}

// ── the live agent-status probe ──────────────────────────────────────────────

const AGENT_STATUS_URL = '/api/system/status';
const AGENT_STATUS_TIMEOUT_MS = 6000;
// Backoff ladder while the agent gateway listener is not yet bound (or the proxy
// 502s). Caps at 15 s so a persistently-down agent doesn't hammer the proxy.
const AGENT_BACKOFF_MS = [1000, 2000, 4000, 8000, 15000];
const backoffMs = (attempt) => AGENT_BACKOFF_MS[Math.min(attempt, AGENT_BACKOFF_MS.length - 1)];
// Steady refresh cadence once the agent answers.
const AGENT_REFRESH_MS = 15000;

/**
 * GET `/api/system/status`. Returns the parsed status object, or null when the
 * proxy 502s (agent gateway not yet bound) / the body isn't valid JSON / the
 * request errors. Like the marker, a non-JSON body must NOT be mistaken for a
 * healthy agent.
 */
export async function fetchAgentStatus() {
  if (typeof fetch !== 'function') return null;
  const ctrl = typeof AbortController === 'function' ? new AbortController() : null;
  const timer = ctrl ? setTimeout(() => ctrl.abort(), AGENT_STATUS_TIMEOUT_MS) : null;
  try {
    const res = await fetch(`${AGENT_STATUS_URL}?_=${Date.now()}`, {
      cache: 'no-store',
      ...(ctrl ? { signal: ctrl.signal } : {}),
    });
    // 401: the robot login (2026-11-10) — no robot session in this browser
    // (yet). Not a healthy answer; tell the login so it re-checks.
    if (res.status === 401) noteUnauthorized();
    if (!res.ok) return null;
    const json = await res.json();
    return json && typeof json === 'object' ? json : null;
  } catch {
    return null;
  } finally {
    if (timer) clearTimeout(timer);
  }
}

// ── React context / provider ─────────────────────────────────────────────────

const DEFAULT_CONTEXT = {
  // `piMode` false + `piModeResolved` true so a MISSING provider (unit tests,
  // the teacher WebApp) is treated as a resolved non-Pi rig — StartupGate never
  // waits and never blocks on Pi grounds.
  piMode: false,
  stationMode: false,
  systemHost: false,
  piModeResolved: true,
  agentStatus: null,
  agentReachable: false,
  refreshAgentStatus: async () => null,
};

const PiModeContext = createContext(DEFAULT_CONTEXT);

export function usePiMode() {
  return useContext(PiModeContext);
}

export function PiModeProvider({ children }) {
  // Which host this is; null until it is known. A page that was told so knows it before its first picture.
  const [kind, setKind] = useState(() => {
    const told = readHostBlock();
    return told && decide(told);
  });
  const piMode = kind ? kind.isPi : _piModeCache;
  const stationMode = kind !== null && kind.isStation;
  const systemHost = piMode || stationMode;
  const piModeResolved = kind !== null;
  const [agentStatus, setAgentStatus] = useState(null);
  // null until the first answer, or none, has come: nobody is silent before anybody asked.
  const [agentReachable, setAgentReachable] = useState(null);

  // 1) Resolve the static marker exactly once at boot. The marker fails to
  //    non-Pi, but only a LOOPBACK page may end up non-Pi (verification round
  //    C, VC-01): the Windows GUI opens exactly http://localhost/ and the
  //    student nginx serves no other Host, so a page anywhere else is a Pi's,
  //    and the robot login, its session hygiene and the sign-out's logout must
  //    run there even when the marker did not answer (utils/pageHost.js). Where
  //    the app's own window may be, only an ANSWER decides: until one came,
  //    nothing is resolved and the marker is asked again.
  useEffect(() => {
    if (kind) return undefined;
    let cancelled = false;
    let timer = null;
    let attempt = 0;
    const ask = async () => {
      const marker = await fetchPiMarker();
      if (cancelled) return;
      if (!marker.definite && mayBeStationPage()) {
        timer = setTimeout(ask, backoffMs(attempt));
        attempt += 1;
        return;
      }
      setKind(decide(marker));
    };
    ask();
    return () => {
      cancelled = true;
      if (timer) clearTimeout(timer);
    };
  }, [kind]);

  // 2) Once we know there is an agent (a Pi's, or a station), probe it with backoff, then refresh
  //    steadily. A single self-rescheduling timer (no overlapping intervals).
  useEffect(() => {
    if (!systemHost) return undefined;
    let cancelled = false;
    let timer = null;
    let attempt = 0;

    const tick = async () => {
      const status = await fetchAgentStatus();
      if (cancelled) return;
      if (status) {
        setAgentStatus(status);
        setAgentReachable(true);
        attempt = 0;
        timer = setTimeout(tick, AGENT_REFRESH_MS);
      } else {
        setAgentReachable(false);
        timer = setTimeout(tick, backoffMs(attempt));
        attempt += 1;
      }
    };
    tick();

    return () => {
      cancelled = true;
      if (timer) clearTimeout(timer);
    };
  }, [systemHost]);

  // Imperative refresh for the System window to call after an action (scan,
  // start, stop, …) so the snapshot reflects the change without waiting for the
  // steady poll. Runs alongside the backoff loop; both only setState, so a race
  // is idempotent.
  const refreshAgentStatus = useCallback(async () => {
    const status = await fetchAgentStatus();
    if (status) {
      setAgentStatus(status);
      setAgentReachable(true);
    } else {
      setAgentReachable(false);
    }
    return status;
  }, []);

  // The robot login just produced a session: /status answers now, so read it at
  // once instead of waiting out the backoff that the 401s before it built up.
  const piAuthPhase = usePiAuth().phase;
  useEffect(() => {
    if (piMode && piAuthPhase === PI_AUTH_PHASE.SESSION) refreshAgentStatus();
  }, [piMode, piAuthPhase, refreshAgentStatus]);

  const value = useMemo(
    () => ({ piMode, stationMode, systemHost, piModeResolved, agentStatus, agentReachable, refreshAgentStatus }),
    [piMode, stationMode, systemHost, piModeResolved, agentStatus, agentReachable, refreshAgentStatus]
  );

  return <PiModeContext.Provider value={value}>{children}</PiModeContext.Provider>;
}
