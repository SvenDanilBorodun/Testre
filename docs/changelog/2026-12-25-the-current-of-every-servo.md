# 2026-12-25 — The current of every servo in every cycle, for the bench alone

A collision stop that also judges moving joints needs the servos' current, and the load maps of the owner's bench sitting are the one occasion to record it. So the bench image reads 15 bytes a servo instead of 6 and sends the current behind each STATE; the arm link passes it on, and the client hands it to `on_currents`. Nothing acts on it.

- **The product image is unchanged.** Its kernel compiles to the same instructions as before, its board code differs in the two hashes of the schema and the arm spec, and a whole sequence on the simulated bus (motion, lost replies, both modes, 1,734 packets) is the same to the byte and the microsecond.
- **The repeat stays short.** The first form also asked a silent servo again with the long read. With a lost reply a cycle then took up to 4.17 ms on the simulated bus, above the 4.0 ms bench B1 has for the longer read. A repeat of six bytes, as in the product, keeps every case below 3.7 ms (2.5 ms without a loss, 1.96 ms in the product); only the currents of that one cycle are missing.
- **Not droppable like a follower's sample.** The interface said so, and in the one queue every current would have stood in front of the next sample: at five of six speeds of a slow pipe the follower's samples left later. They wait beside the queue and leave only when nothing else does. Over a real pipe a sample's age went from 137 to 156 µs in the median.
- **No new IPC version.** A client that does not know the message counts it and goes on.
- **Open until the bench:** whether register 69 is refreshed every cycle, how noisy it is, which way its sign goes, and the real length of the longer read.
