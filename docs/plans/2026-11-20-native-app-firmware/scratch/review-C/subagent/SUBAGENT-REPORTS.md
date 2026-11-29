# Sub-agent reports (copied by the reviewer; the sub-agent could not write report files)

## Slice 1 — React wire inventory, /api/system, RC-1..RC-12 (2026-11-27)
Major: S-1 /video/stream topic needs /compressed appended (ImageGridCell.js:152, CameraFeedOverlay.jsx:104-110, RobotHero.jsx:76-83)
       S-2 StartupGateRouter routes on piMode (StartupGate.js:61-69; overlay text "Docker Desktop" :309)
       S-3 LeaderToggle texts/overlay vs C5-02 sync glide (LeaderToggle.jsx:247, :417, :436-446, :64-95)
       S-4 firmware update route has no React caller (RC-7 app update only)
       S-5 iPad session can start the PC app update (PiUpdateGate.jsx:84,120; useAgentUpdate.js:173)
Minor: S-6 wire-inventory equality (/collision_flag; relative 'heartbeat'; config topics; seven arm-side names)
       S-7 roslib sends compression:'none' and type on call_service; both type spellings used
       S-8 RC-6 misses address card (:706), dialout/video help (:908), reset text (:1252), C5-04 409 branch; lists two non-changes
       S-9 /scan-arms confirm key unnamed (SystemPage.js:382)
       S-10 MyModels banner (:364-368), dead start_inference case
       S-11 lan/qr.svg not in B4; wrist_camera no setter; cloud_only unread (SystemPage.js:136)
       S-12 marker fetch failure -> Windows mode -> localhost:8769
Nits:  S-13 .. S-19 (container_status unread; static list; KEY_FILE_DIR; no LAN 'unclaimed'; 127.0.0.1 vs localhost origin; Pi wording; build vars)
Inventory: 20 topics + runtime camera names; 31 services; no publish/advertise/rosapi in React.

## Slice 2 — research (host, Python, installer, updater, sandbox, localhost, iPad, comparables)
1 pywebview: acceptable, run WebView in its own child process (pythonnet 3.2.1 supports 3.11-3.15)
2 embeddable CPython 3.13: should change (binaries ended at 3.13.16/17; python-build-standalone); VC++ runtime msvcp140 not shipped, torch 2.7.0 preloads it
3 Inno: acceptable (Intune Win32; MSIX restrictions; AppLocker blocks per-user)
4 updater: should change (layered payload or Velopack deltas; manifest expiry + serial; backup key)
5 AppContainer + Job: best available, spike-gated; add LPAC variant; JVM from interactive session; reject Windows Sandbox, Pyodide
6 localhost: acceptable; SO_EXCLUSIVEADDRUSE on every listener; navigate to the reported port
7 iPad plain HTTP: acceptable for pilot; client isolation blocks it; MDM CA later
8 comparables: UFACTORY Studio (web UI in control box), Arduino IDE 2 (Electron + arduino-cli daemon), Viam, Scratch Link, Thonny
Sources: see REVIEW-C.md §2.1 rows P1-P14.
