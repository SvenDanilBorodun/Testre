# Program legs vs the camera tower (program_path2.py), V1, tower at the contract place

Cell: worst over tempo 0.5/1/2 of  d_min (mm, executed minus commanded smallest margin; < 0 = closer to the tower at the binding point) / sweep (mm, executed swept boxes outside the commanded ones) / fingertip deviation from the commanded path (mm).

| leg | commanded margin uncal / cal mm | duration s (tempo 0.5 / 1 / 2) | today vc | today none | B-50 vc | B-50 none | B-254 vc | B-254 none |
|---|---|---|---|---|---|---|---|---|
| HOME->OBS claw open | 0.1 / 11.2 | 4.50 / 2.50 / 1.25 | +0.2 / 7.2 / 2.9 | +0.2 / 0.5 / 0.5 | -0.0 / 7.2 / 2.9 | -0.1 / 0.6 / 0.5 | +0.1 / 1.9 / 0.6 | -0.1 / 0.6 / 0.5 |
| OBS->HOME claw open | 0.1 / 11.2 | 4.50 / 3.00 / 1.50 | +0.2 / 6.5 / 1.8 | +0.2 / 0.3 / 0.4 | +0.1 / 6.4 / 1.9 | -0.1 / 0.3 / 0.4 | +0.3 / 1.4 / 0.5 | -0.1 / 0.3 / 0.4 |
| HOME->OBS claw holding | 11.9 / 25.3 | 4.50 / 2.50 / 1.25 | +0.0 / 7.2 / 2.9 | -0.1 / 0.5 / 0.5 | +0.1 / 7.2 / 2.9 | +0.0 / 0.6 / 0.5 | -0.1 / 1.9 / 0.6 | +0.0 / 0.6 / 0.5 |
| OBS->HOME claw holding | 11.9 / 25.3 | 4.50 / 3.00 / 1.50 | -0.1 / 6.5 / 1.8 | -0.1 / 0.3 / 0.4 | -0.1 / 6.4 / 1.9 | +0.1 / 0.3 / 0.4 | -0.1 / 1.4 / 0.5 | +0.1 / 0.3 / 0.4 |
| HOME->OBS claw closed | 11.9 / 25.3 | 4.50 / 2.50 / 1.25 | +0.0 / 7.2 / 2.9 | -0.1 / 0.5 / 0.5 | +0.1 / 7.2 / 2.9 | +0.0 / 0.6 / 0.5 | -0.1 / 1.9 / 0.6 | +0.0 / 0.6 / 0.5 |
| OBS->HOME claw closed | 11.9 / 25.3 | 4.50 / 3.00 / 1.50 | -0.1 / 6.5 / 1.8 | -0.1 / 0.3 / 0.4 | -0.1 / 6.4 / 1.9 | +0.1 / 0.3 / 0.4 | -0.1 / 1.4 / 0.5 | +0.1 / 0.3 / 0.4 |
| OBS->hover r0.156 az+75 | 0.0 / 11.7 | 4.50 / 2.50 / 1.25 | +0.1 / 7.5 / 5.6 | +0.1 / 0.4 / 0.5 | +0.0 / 7.4 / 5.5 | +0.0 / 0.4 / 0.4 | +0.1 / 2.0 / 1.5 | +0.0 / 0.4 / 0.4 |
| OBS->hover r0.34 az-30 | 0.0 / 5.3 | 4.50 / 2.50 / 1.42 | -1.4 / 24.4 / 22.1 | +0.0 / 1.4 / 1.2 | -1.4 / 24.3 / 22.0 | -0.0 / 1.6 / 1.4 | -0.2 / 5.5 / 5.0 | -0.0 / 1.6 / 1.4 |
| OBS->hover r0.156 az+30 | 0.0 / 11.7 | 4.50 / 2.50 / 1.25 | +0.0 / 8.0 / 6.4 | +0.1 / 0.4 / 0.5 | +0.1 / 7.9 / 6.3 | +0.1 / 0.4 / 0.5 | +0.0 / 1.9 / 1.6 | +0.1 / 0.4 / 0.5 |
| OBS->hover r0.11 az+15 | 0.0 / 11.7 | 4.50 / 2.50 / 1.25 | +0.0 / 7.1 / 4.1 | +0.0 / 0.5 / 0.6 | +0.0 / 7.0 / 4.1 | +0.0 / 0.4 / 0.5 | +0.0 / 1.6 / 1.0 | +0.0 / 0.4 / 0.5 |
| HOME->hover r0.156 az-75 | 0.8 / 14.2 | 4.50 / 2.50 / 1.25 | +0.2 / 12.8 / 11.8 | -0.1 / 1.5 / 1.4 | +0.2 / 12.7 / 11.8 | -0.1 / 1.7 / 1.6 | -0.1 / 3.4 / 3.2 | -0.1 / 1.7 / 1.6 |
| HOME->hover r0.11 az+90 | 2.5 / 15.5 | 4.50 / 2.50 / 1.25 | -0.2 / 11.9 / 11.2 | -0.2 / 1.9 / 1.8 | -0.2 / 11.7 / 11.0 | -0.2 / 1.8 / 1.7 | -0.2 / 2.6 / 2.5 | -0.2 / 1.8 / 1.7 |
| HOME->hover r0.156 az-60 | 3.4 / 16.8 | 4.50 / 2.50 / 1.25 | +0.2 / 16.7 / 15.2 | +0.0 / 1.6 / 1.5 | +0.2 / 16.6 / 15.1 | +0.0 / 1.7 / 1.6 | +0.1 / 4.4 / 4.1 | +0.0 / 1.7 / 1.6 |
| HOME->hover r0.248 az+90 | 6.3 / 19.8 | 4.50 / 2.50 / 1.25 | +0.3 / 10.3 / 9.3 | +0.3 / 1.0 / 0.9 | +0.3 / 10.2 / 9.2 | +0.3 / 1.1 / 0.9 | +0.3 / 2.8 / 2.5 | +0.3 / 1.1 / 0.9 |
| zone swing az-85 -> az+70 (cut corner) | 21.0 / 34.0 | 4.50 / 2.50 / 1.76 | +0.5 / 7.9 / 6.6 | +0.5 / 0.5 / 0.5 | +0.5 / 7.9 / 6.5 | +0.5 / 0.5 / 0.5 | +0.5 / 1.8 / 1.7 | +0.5 / 0.5 / 0.5 |
| zone swing az+70 -> az-85 | 21.0 / 34.0 | 4.50 / 2.50 / 1.76 | +0.0 / 7.9 / 6.3 | +0.0 / 0.5 / 0.5 | +0.0 / 7.9 / 6.2 | +0.0 / 0.5 / 0.5 | +0.0 / 1.8 / 1.7 | +0.0 / 0.5 / 0.5 |

Tempo 2, planner vc, d_min / sweep, nominal and heavy joints 2-3:

| leg | nominal today | nominal B-254 | heavy today | heavy B-50 | heavy B-254 |
|---|---|---|---|---|---|
| HOME->OBS claw open | +0.5 / 7.2 | +0.5 / 1.9 | +3.7 / 9.5 | +0.3 / 9.5 | +2.1 / 12.2 |
| OBS->HOME claw open | +0.3 / 6.5 | +0.3 / 1.4 | -0.0 / 8.0 | -0.1 / 8.0 | -0.0 / 9.2 |
| HOME->OBS claw holding | +1.1 / 7.2 | +0.2 / 1.9 | +4.8 / 9.8 | +4.6 / 9.8 | +4.2 / 13.0 |
| OBS->HOME claw holding | -0.0 / 6.5 | -0.1 / 1.4 | -2.5 / 8.2 | -2.6 / 8.2 | -2.3 / 9.8 |
| HOME->OBS claw closed | +1.1 / 7.2 | +0.2 / 1.9 | +4.8 / 9.8 | +4.6 / 9.8 | +4.2 / 13.0 |
| OBS->HOME claw closed | -0.0 / 6.5 | -0.1 / 1.4 | -2.5 / 8.2 | -2.6 / 8.2 | -2.3 / 9.8 |
| OBS->hover r0.156 az+75 | +0.3 / 7.5 | +0.3 / 2.0 | +0.3 / 6.1 | +0.2 / 6.2 | +0.3 / 10.3 |
| OBS->hover r0.34 az-30 | -1.4 / 24.4 | -0.2 / 5.5 | -2.4 / 29.8 | -2.3 / 29.7 | -1.1 / 12.4 |
| OBS->hover r0.156 az+30 | +0.2 / 8.0 | +0.1 / 1.9 | +0.2 / 12.2 | +0.1 / 12.1 | +0.1 / 6.4 |
| OBS->hover r0.11 az+15 | +0.1 / 7.1 | +0.1 / 1.6 | +0.1 / 7.9 | +0.1 / 7.9 | +0.0 / 3.1 |
| HOME->hover r0.156 az-75 | +2.6 / 12.8 | +0.7 / 3.4 | +1.2 / 10.2 | +1.0 / 10.1 | +0.1 / 1.6 |
| HOME->hover r0.11 az+90 | -0.2 / 11.9 | -0.2 / 2.6 | -0.3 / 9.2 | -0.3 / 9.1 | -0.3 / 1.7 |
| HOME->hover r0.156 az-60 | +1.9 / 16.7 | +0.5 / 4.4 | +1.1 / 14.2 | +1.2 / 14.1 | -0.2 / 2.0 |
| HOME->hover r0.248 az+90 | +0.3 / 10.3 | +0.3 / 2.8 | +0.3 / 3.7 | +0.3 / 3.6 | +0.3 / 4.8 |
| zone swing az-85 -> az+70 (cut corner) | +0.5 / 7.9 | +0.5 / 1.8 | +0.5 / 5.9 | +0.5 / 5.9 | +0.5 / 1.0 |
| zone swing az+70 -> az-85 | +0.0 / 7.9 | +0.0 / 1.8 | +0.0 / 5.9 | +0.0 / 5.9 | +0.0 / 1.0 |

- today, vc, nominal, tempo 0.5: worst sweep 2.6 mm, worst d_min -0.25 mm, worst fingertip 2.4 mm
- today, vc, nominal, tempo 1.0: worst sweep 9.4 mm, worst d_min -0.59 mm, worst fingertip 8.5 mm
- today, vc, nominal, tempo 2.0: worst sweep 24.4 mm, worst d_min -1.44 mm, worst fingertip 22.1 mm
- B-50, vc, nominal, tempo 0.5: worst sweep 2.6 mm, worst d_min -0.25 mm, worst fingertip 2.4 mm
- B-50, vc, nominal, tempo 1.0: worst sweep 9.4 mm, worst d_min -0.54 mm, worst fingertip 8.5 mm
- B-50, vc, nominal, tempo 2.0: worst sweep 24.3 mm, worst d_min -1.35 mm, worst fingertip 22.0 mm
- B-254, vc, nominal, tempo 0.5: worst sweep 1.0 mm, worst d_min -0.25 mm, worst fingertip 1.0 mm
- B-254, vc, nominal, tempo 1.0: worst sweep 1.5 mm, worst d_min -0.25 mm, worst fingertip 1.4 mm
- B-254, vc, nominal, tempo 2.0: worst sweep 5.5 mm, worst d_min -0.25 mm, worst fingertip 5.0 mm
