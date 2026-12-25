#!/usr/bin/env python3
#
# Copyright 2025 ROBOTIS CO., LTD.
# Modifications copyright 2026 Sven Danil Borodun (EduBotics)
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.
#
# Author: Kiwoong Park

import io
import logging
import os
import re
import sys
import threading
import time

from tqdm import tqdm

# F7 (Aufnahme 2.0 round 5, spec-r5-final §7.4): huggingface_hub's
# upload_large_folder logs every failed step of an upload on this logger at
# ERROR („Failed to preupload LFS", „Failed to commit", „Failed to get upload
# mode", „Failed to compute sha256") and then retries it FOREVER. The child
# forwards each such record to the parent, whose stall watchdog
# (hf_api_worker.UploadStallWatch) ends an upload that keeps failing without
# moving.
UPLOAD_ERROR_LOGGER = 'huggingface_hub._upload_large_folder'
UPLOAD_ERROR_ITEM_TYPE = 'upload_error'
UPLOAD_BYTES_ITEM_TYPE = 'upload_bytes'
# hf_xet ends a request after 300 s, however well it goes, and starts it over: 5 MB at a classroom's share of
# 2 Mbit/s. It sends up to 64 MB in one: over two hours at a fifteenth of 1 Mbit/s, and that twice.
UPLOAD_REQUEST_S = 5 * 3600
_FORWARDER_LOCK = threading.Lock()


class UploadErrorForwarder(logging.Handler):
    """Puts ``{'type': 'upload_error'}`` on the progress queue for every ERROR
    record of ``huggingface_hub._upload_large_folder``; nothing else."""

    # recognised across module reloads
    edubotics_upload_error_forwarder = True

    def __init__(self, progress_queue):
        super().__init__(level=logging.ERROR)
        self.progress_queue = progress_queue

    def emit(self, record):
        if record.name != UPLOAD_ERROR_LOGGER or record.levelno < logging.ERROR:
            return
        try:
            self.progress_queue.put({'type': UPLOAD_ERROR_ITEM_TYPE}, block=False)
        except Exception:  # noqa: BLE001 - a full queue must never break the upload
            pass


def install_upload_error_forwarder(progress_queue, logger_name='huggingface_hub'):
    """Attach the forwarder to huggingface_hub's root logger once (a second
    call re-points it at ``progress_queue``) and make sure the upload logger
    still creates ERROR records under a stricter ``HF_HUB_VERBOSITY``."""
    logger = logging.getLogger(logger_name)
    with _FORWARDER_LOCK:
        forwarder = next((h for h in logger.handlers
                          if getattr(h, 'edubotics_upload_error_forwarder', False)), None)
        if forwarder is None:
            forwarder = UploadErrorForwarder(progress_queue)
            logger.addHandler(forwarder)
        else:
            forwarder.progress_queue = progress_queue
        upload_logger = logging.getLogger(UPLOAD_ERROR_LOGGER)
        if upload_logger.getEffectiveLevel() > logging.ERROR:
            upload_logger.setLevel(logging.ERROR)
        return forwarder


def install_upload_bytes_forwarder(progress_queue):
    """Put ``{'type': 'upload_bytes', 'bytes': n}`` on the progress queue for every new part of a file hf_xet has
    sent, so that the parent's stall watchdog tells a slow line from a dead one. Only then may a request take
    ``UPLOAD_REQUEST_S``. The library names no way to hear of the bytes: if this one is gone, the caller goes on
    without."""
    from huggingface_hub.utils import _xet_progress_reporting as reporting

    class Forwarder(reporting.XetUploadProgressReporter):
        edubotics_sent = 0

        def update_progress(self, group_report, item_reports):
            sent = getattr(group_report, 'total_transfer_bytes_completed', 0)
            if sent > self.edubotics_sent:
                self.edubotics_sent = sent
                try:
                    progress_queue.put({'type': UPLOAD_BYTES_ITEM_TYPE, 'bytes': int(sent)}, block=False)
                except Exception:  # noqa: BLE001 - a full queue must never break the upload
                    pass
            super().update_progress(group_report, item_reports)

    reporting.XetUploadProgressReporter = Forwarder
    os.environ.setdefault('HF_XET_CLIENT_READ_TIMEOUT', f'{UPLOAD_REQUEST_S}s')


class HuggingFaceProgressTqdm(tqdm):
    """Custom tqdm class for HuggingFace download progress tracking."""

    def __init__(self, *args, **kwargs):
        # Set default parameters for better visibility
        kwargs.setdefault('desc', 'Downloading')
        kwargs.setdefault('unit', 'files')
        kwargs.setdefault('unit_scale', True)
        kwargs.setdefault('miniters', 1)

        # Extract custom parameters
        self.progress_queue = kwargs.pop('progress_queue', None)
        self.print_progress = kwargs.pop('print_progress', True)

        super().__init__(*args, **kwargs)
        self.last_update = time.time()

    def update(self, n=1):
        super().update(n)

        percentage = (
            round((self.n / self.total * 100), 2)
            if self.total and self.total > 0 else 0.0
        )

        # Create progress info
        progress_info = {
            'current': self.n,
            'total': self.total if self.total else 0,
            'percentage': percentage,
            'is_downloading': True,
        }

        # Send progress to queue if available (for multiprocessing)
        if self.progress_queue:
            try:
                self.progress_queue.put(progress_info, block=False)
            except Exception:
                pass  # Queue might be full, skip this update

        # Print progress every 10 files or every 0.5 seconds, whichever comes first
        current_time = time.time()
        should_print = self.print_progress and (
            (current_time - self.last_update >= 0.5) or  # Time-based
            (self.n % 10 == 0) or  # Every 10 files
            (self.n == self.total)  # Final file
        )

        if should_print:
            if self.total and self.total > 0:
                # Use logging for better visibility in multiprocessing
                import logging
                logger = logging.getLogger('hf_progress')
                progress_msg = f'{self.n}/{self.total} files ({percentage:.1f}%)'
                logger.info(progress_msg)
            self.last_update = current_time


class HuggingFaceLogCapture(io.StringIO):
    """
    Captures HuggingFace upload output and parses progress information.

    This class redirects stdout to capture HuggingFace upload logs while
    simultaneously parsing progress information and sending it to a progress
    queue.
    """

    def __init__(self, progress_queue=None):
        super().__init__()
        self.captured_output = []
        self.progress_queue = progress_queue

    def write(self, text):
        # Filter out noisy timestamp lines
        if text.strip() and self._should_show_line(text.strip()):
            # Print to original stdout (console)
            sys.__stdout__.write(text)
            sys.__stdout__.flush()

        # Capture for logging and parse progress
        if text.strip():  # Only log non-empty lines
            line = text.strip()
            self.captured_output.append(line)

            # Parse progress from HuggingFace output
            self._parse_and_send_progress(line)

            # Use sys.__stdout__ directly to avoid recursion
            if False:
                sys.__stdout__.write(f'[HF Upload Log] {line}\n')
                sys.__stdout__.flush()

        return super().write(text)

    def _should_show_line(self, line):
        """Filter out noisy lines that shouldn't be displayed."""
        # Filter out timestamp separator lines like
        # "---------- 2025-09-17 12:11:00 (0:00:01) ----------"
        if line.startswith('----------') and '(' in line and ')' in line:
            return False

        # Show important lines
        if any(keyword in line for keyword in [
            'Files:', 'Workers:', 'Processing Files', 'New Data Upload',
            'Scanning', 'Found', 'Error', 'Warning', 'Exception'
        ]):
            return True

        # Show file upload progress lines
        if '.mp4:' in line or '.parquet:' in line or 'episode_' in line:
            return True

        # Hide other noise
        return False

    def _parse_and_send_progress(self, line):
        """Parse HuggingFace upload progress and send to progress_queue."""
        if not self.progress_queue:
            return

        try:
            # Parse HF upload progress line format:
            # "Files: hashed X/Y (size) | pre-uploaded: A/B (size) | committed: C/D (size)"
            if 'Files:' in line and 'hashed' in line:
                # Extract all progress indicators
                hashed_match = re.search(r'hashed (\d+)/(\d+)', line)
                pre_uploaded_match = re.search(
                    r'pre-uploaded: (\d+)/(\d+)', line
                )
                committed_match = re.search(r'committed: (\d+)/(\d+)', line)

                if hashed_match:
                    hashed_current = int(hashed_match.group(1))
                    hashed_total = int(hashed_match.group(2))

                    pre_uploaded_current = 0
                    pre_uploaded_total = 0
                    if pre_uploaded_match:
                        pre_uploaded_current = int(pre_uploaded_match.group(1))
                        pre_uploaded_total = int(pre_uploaded_match.group(2))

                    committed_current = 0
                    committed_total = 0
                    if committed_match:
                        committed_current = int(committed_match.group(1))
                        committed_total = int(committed_match.group(2))

                    # Calculate composite progress (weighted average)
                    # Hashing: 30%, Pre-upload: 40%, Commit: 30%
                    if hashed_total > 0:
                        hash_progress = (hashed_current / hashed_total) * 30

                        preupload_progress = 0
                        if pre_uploaded_total > 0:
                            preupload_progress = (
                                pre_uploaded_current / pre_uploaded_total
                            ) * 40

                        commit_progress = 0
                        if committed_total > 0:
                            commit_progress = (
                                committed_current / committed_total
                            ) * 30

                        # Total composite progress
                        composite_percent = (
                            hash_progress + preupload_progress + commit_progress
                        )

                        # Use total files as the consistent total (usually hashed_total)
                        total_files = hashed_total

                        # Calculate equivalent current files based on composite progress
                        current_files = int(
                            (composite_percent / 100) * total_files
                        )

                        # Determine current stage for display
                        if (committed_current == committed_total and
                                committed_total > 0):
                            stage = 'Upload Complete'
                            current_files = total_files  # Show 100% completion
                        elif committed_current > 0:
                            stage = 'Committing'
                        elif pre_uploaded_current > 0:
                            stage = 'Uploading'
                        else:
                            stage = 'Hashing'

                        progress_data = {
                            'type': 'upload_progress',
                            'current': current_files,
                            'total': total_files,
                            'percentage': composite_percent
                        }

                        self.progress_queue.put(progress_data)
                        print('Upload Progress: '
                              f'{composite_percent:.1f}% - {stage}: '
                              f'{current_files}/{total_files} files')

        except Exception as e:
            # Don't let parsing errors break the upload
            print(f'Progress parsing error: {e}')

    def flush(self):
        sys.__stdout__.flush()
        return super().flush()
