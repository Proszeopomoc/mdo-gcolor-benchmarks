MDO SOLVER GRAPH COLORING CHECKPOINT 04
=======================================

DATE:
2026-05-11 09:54:26

HARDWARE:
Intel i5-9500, 6C/6T, 15.88 GB RAM, Python 3.12.10

INSTANCE:
queen10_10.col

GRAPH_SHA256:
e89dda8fe7dba239c1679e5690a58c7216925e64c25f5adb6379cf29e3d01fc6

TARGET:
k = 11

BASELINE V01:
status = NO_VALID_COLORING_IN_TIME
limit_seconds = 1200
steps = 9185589
best_conflicts = 2

LOCAL REPAIR V02:
status = NO_VALID_COLORING_IN_TIME
limit_seconds = 600
steps = 78729
best_conflicts = 2

RAMSEY-GRADE V03:
run_id = MDO_GCOLOR_RAMSEY_GRADE_V03_20260511_094549
status = VALID_COLORING_FOUND
steps = 12054
restarts = 1
conflicts = 0
colors_used = 11
certificate_sha256 = ee260b98fa66cd4678e06ce139ffa695e62fe252bb036bff3d7a5ef080c1707b

INTERPRETATION:
The Ramsey-grade V03 engine solved the queen10_10 k=11 instance that V01 and V02 failed to close.
This supports the architecture hypothesis: the successful engine is not simple score minimization, but layered propagation, saturation, tabu, basin memory, and Kempe-style escape.
