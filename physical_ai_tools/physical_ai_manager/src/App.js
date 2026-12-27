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

// „Sucher" (student look): mark <html data-ui="sucher"> first, then its CSS,
// which follows index.css (and so Tailwind's utilities) in the cascade.
import './components/sucher/ui';
import './components/sucher/sucher.css';
import React from 'react';
import { Toaster } from 'react-hot-toast';
import StudentApp from './StudentApp';
import WebApp from './WebApp';
import BuildConfigBanner from './components/BuildConfigBanner';
import ToastPause from './components/ToastPause';
import { APP_MODE } from './constants/appMode';
import useVersionCheck from './hooks/useVersionCheck';
import { PiModeProvider } from './utils/piMode';
import { TOASTER_OPTIONS } from './toasterOptions';

function App() {
  useVersionCheck();
  // The student SPA is also the Orange Pi „System"-Fenster host, so it needs the
  // Pi-mode context (marker gate + live agent health). The teacher WebApp never
  // runs on a Pi, so it stays outside the provider (no `/pi-mode.json` probe).
  const inner =
    APP_MODE === 'web' ? (
      <WebApp />
    ) : (
      <PiModeProvider>
        <StudentApp />
      </PiModeProvider>
    );
  return (
    <>
      {/* Visible red banner if the Docker build was missing required
          REACT_APP_* vars. Renders nothing in healthy builds. */}
      <BuildConfigBanner />
      {inner}
      <Toaster position="top-center" gutter={8} containerClassName="su-toaster" toastOptions={TOASTER_OPTIONS} />
      <ToastPause />
    </>
  );
}

export default App;
