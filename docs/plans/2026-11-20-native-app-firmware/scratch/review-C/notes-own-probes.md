# Review C — own probes (2026-11-27)

P-R1  docker run ghcr.io/svendanilborodun/physical-ai-server:2.38.0 (amd64, base robotis/physical-ai-server:amd64-0.8.2 = the 2.41.x base pin):
      dpkg: ros-jazzy-rosbridge-server 2.4.2, ros-jazzy-web-video-server 2.1.1
      rosbridge_websocket.py PROTOCOL_PARAMETERS: call_services_in_new_thread True, default_call_service_timeout 5.0, max_message_size 1000000
      services.py: server_ready_timeout 1.0, "Timeout exceeded while waiting for service response"
P-R2  physical-ai-server-opi:2.38.1: rosbridge 2.7.0, web_video_server 3.1.0, default_call_service_timeout 5.0
P-R3  extended architect probe against 2.4.2 (logs/rosbridge_242_product.log): rows 1-14 identical in kind to 2.7.1;
      NEW row 15: a 6 s service -> {"values":"Timeout exceeded while waiting for service response","result":false} after 5026 ms
      NEW row 16: two ids on one topic, type 'std_msgs/Int32' and 'std_msgs/msg/Int32' -> one merged stream
P-L1  lerobot 0.5.1 METADATA: numpy>=2.0.0,<2.3.0; torch>=2.7,<2.11; opencv-python-headless<4.14; av>=15,<16; torchcodec not on win32;
      rerun-sdk, wandb, cmake, imageio[ffmpeg], pynput are hard requirements
P-P1  PEP 719: 3.13.16 last regular bugfix (2026-10-01), 3.13.17 exceptional binaries (2026-10-21); 3.13.18 (2026-10-25) source only
P-P2  python-build-standalone release 20261026 carries 3.13.18 (and 3.14.10)
P-T1  docs.python.org/3.13 time: monotonic() on Windows = QueryPerformanceCounter; sleep() high-res waitable timer since 3.11
