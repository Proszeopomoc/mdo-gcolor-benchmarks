MDO SOLVER - GRAPH COLORING MASTER
==================================

WORKING NAME:
MDO Solver

TASK:
Find valid colorings for hard DIMACS graph coloring instances.

PUBLIC CLAIM STYLE:
Certificate-producing graph coloring solver.

DO NOT USE:
- MCDO description
- private method details
- internal Ramsey terminology

SUCCESS CONDITION:
For graph G and color count k:
every vertex has exactly one color
no edge has both endpoints with the same color
max color used <= k

OUTPUT:
- coloring certificate
- validator report
- SHA256 manifest
- ZIP package

CREATED:
2026-05-11 08:34:21
