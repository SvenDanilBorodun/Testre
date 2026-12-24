#!/usr/bin/env python3
#
# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""Who asks the Hugging Face Hub on LeRobot's behalf (spec C, C5-06). Not a test module.

LeRobot makes clients of its own, with no token: ``get_safe_version``, ``LeRobotDatasetMetadata``, ``LeRobotDataset``
and ``push_to_hub``, on 0.5.1 and 0.6.1 alike. ``install`` puts the spy where every request of ``huggingface_hub``
passes, its HTTP client, so a call site nobody listed is seen too. A request with LeRobot's code on its stack is noted
and fails as without a network (unless ``answers``); any other one is sent.
"""

import traceback

ASKED = []                                 # (method, path, whether it carried a token)
answers = False                            # True: the Hub answers LeRobot too


def install():
    import httpx
    from huggingface_hub import set_client_factory

    def look(request):
        if any('/lerobot/' in frame.filename.replace('\\', '/') for frame in traceback.extract_stack()):
            ASKED.append((request.method, request.url.path, 'authorization' in request.headers))
            if not answers:
                raise httpx.ConnectError('no network, says lerobot_hub_spy', request=request)
    set_client_factory(lambda: httpx.Client(follow_redirects=True, event_hooks={'request': [look]}))
