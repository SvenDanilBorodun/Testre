// Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
//
// Proprietary and confidential. Licensed under the EduBotics End-User
// Licence Agreement; see LICENSE at the repository root.
//
// The last resort of both builds (index.js): a render error nobody caught
// unmounts the whole app and would leave a white page. It stands outside every
// provider and uses nothing of the app (no store, no CSS, no shared component),
// so whatever broke cannot break it too. It does not log: React writes a caught
// error to the console itself (createRoot's default `onCaughtError`).

import React from 'react';

export default class AppErrorBoundary extends React.Component {
  constructor(props) {
    super(props);
    this.state = { failed: false };
  }

  static getDerivedStateFromError() {
    return { failed: true };
  }

  render() {
    if (!this.state.failed) return this.props.children;
    return (
      <div
        role="alert"
        style={{
          minHeight: '100vh',
          boxSizing: 'border-box',
          padding: '20vh 24px 24px',
          textAlign: 'center',
          fontFamily: 'system-ui, sans-serif',
          fontSize: 16,
          lineHeight: 1.5,
          color: '#1f2937',
          background: '#ffffff',
        }}
      >
        <h1 style={{ fontSize: 22, fontWeight: 600, margin: '0 0 8px' }}>Etwas ist schiefgelaufen.</h1>
        <p style={{ margin: '0 0 20px' }}>
          Die Seite kann gerade nicht angezeigt werden. Bitte die Seite neu laden.
        </p>
        <button
          type="button"
          onClick={() => window.location.reload()}
          style={{
            padding: '10px 20px',
            border: 0,
            borderRadius: 8,
            fontSize: 16,
            color: '#ffffff',
            background: '#0f766e',
            cursor: 'pointer',
          }}
        >
          Seite neu laden
        </button>
      </div>
    );
  }
}
