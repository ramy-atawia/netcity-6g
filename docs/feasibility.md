# NetCity feasibility (math program)

**Purpose.** Prove that the world model is *playable*: idle play becomes insolvent in the design window, and there exists a build/service plan that keeps cash and population alive over a horizon. Bots (`calibrate.ts`) *sample* policies; this document states the equations and the solver checks that search them.

**Code.** `web/scripts/feasibility.py` (PuLP + HiGHS / CBC) and `web/scripts/feasibility-cert.ts` (same engine as the game).

---

## 1. Discrete-time world model

Time is stepped with \(\Delta t = 0.25\) hours (same as live play). Indices: tile \(i\), site \(j\), step \(k\).

### Stocks

| Symbol | Meaning |
| --- | --- |
| \(C_k\) | Cash |
| \(p_{i,k}\) | Population on land tile \(i\) |
| \(s_{i,k}\) | Satisfaction on tile \(i\) |
| \(R_k\) | City reputation |
| \(w_{j,k}\) | Wear of site \(j\in[0,1]\) |

### Exogenous drivers

\[
Q^r(t) = Q_0 + (Q_{\max}-Q_0)\,(1-e^{-t/(24\,\tau_r)}),\qquad
D(t) = 1 + g\cdot(t/24)
\]

Rival quality \(Q^r\) and demand scale \(D\) match `rivalQuality` / `demandScale` in `engine.ts`.

### Instantaneous evaluation (flows)

For each tile, activity \(a_i(h)\) is the zone daily profile normalized to mean 1. Demand at tile \(i\):

\[
d_i = p_i \cdot d^{\mathrm{zone}}_i \cdot a_i(h) \cdot D(t)
\]

Covering sites split \(d_i\) evenly. Site load \(\ell_j = (\text{assigned demand})/\mathrm{cap}_j\). Serve fraction \(\sigma_j = \min(1, 1/\ell_j)\) (or \(1\) if idle). Tile served fraction:

\[
\sigma_i = 1 - \prod_{j\ni i}(1-\sigma_j)
\]

Hourly income and cost (see `evaluate`):

\[
\begin{aligned}
I &= \sum_i \frac{p_i\,\tau_i\,\theta}{24}\,a_i\,D\,\sigma_i^2 \\
K &= \frac{\Omega}{24} + \sum_j \frac{u_j}{24}\bigl(1 + e\cdot\min(1.5,\ell_j) + m\cdot w_j\bigr)
\end{aligned}
\]

with tax scale \(\theta\), overhead \(\Omega\), upkeep \(u_j\), energy factor \(e\), maintenance factor \(m\).

### Stock updates

\[
\begin{aligned}
C_{k+1} &= C_k + (I_k - K_k)\,\Delta t \\
s_{i,k+1} &= s_{i,k} + \frac{(\sigma_{i,k}-s_{i,k})\,\Delta t}{\tau^{\mathrm{sat}}} \\
p_{i,k+1} &= p_{i,k} + \frac{\mathrm{gap}_{i,k}\cdot\rho_{i,k}\,\Delta t}{24} \\
R_{k+1} &= R_k + \frac{(H_k-R_k)\,\Delta t}{24\,\tau_R} \\
w_{j,k+1} &= \min\bigl(1,\; w_{j,k} + \tfrac{\Delta t}{24\,W}(1+\lambda\,\ell_j)\bigr)
\end{aligned}
\]

where \(\mathrm{gap} = P^{\max}_i\cdot\mathrm{choice}(s_i,Q^r) - p_i\), \(\rho\) is join/leave rate × awareness, \(H\) is average happiness (served people / people), and \(\mathrm{choice}\) is the logistic of the quality gap.

### Controls

At any time: **build** (pay site cost, add site), **sell** (refund), **service** (pay fraction of build cost, set \(w_j=0\)).

### Loss (emergent)

Lose if \(C_k < 0\) (clamped to lost) or total population \(< 1\). No hardcoded win day.

---

## 2. What “feasible” means here

| Check | Claim | Method |
| --- | --- | --- |
| **Idle pressure** | Doing nothing, cash hits zero in about 20–35 game days | Exact engine simulation (`feasibility-cert.ts`) |
| **Fleet LP** | There exists a static site mix that is cash-nonnegative at a target served population (necessary condition for a stable operator) | Linear program (PuLP) |
| **Horizon MIP** | There exists a daily build/service schedule keeping cash ≥ 0 for \(H\) days under a *conservative* linear surrogate of income/cost | MILP (PuLP + HiGHS/CBC) |
| **Survival certificate** | A concrete policy survives \(H\) days in the *real* nonlinear engine | Exact engine (`sensible` bot / cert script) |

The MIP is an approximation (aggregated city, no crowds/outages, linearized serve). A MIP-feasible plan is a *candidate*; the engine certificate is the proof that matters for the shipped game. An infeasible fleet LP is a hard red flag: no amount of timing can invent a cash-positive steady fleet.

---

## 3. Fleet LP (static)

Decision variables: non-negative integers \(n_M, n_S, n_T\) (counts of macro / small / Sub-THz).

\[
\begin{aligned}
\min\quad & n_M u_M + n_S u_S + n_T u_T \\
\text{s.t.}\quad
& 1400\,n_M + 450\,n_S + 1000\,n_T \ge D^\* \\
& \theta\,\bar\tau\,P^\* \ge \Omega + n_M u_M + n_S u_S + n_T u_T
  + e\cdot(\text{energy at load 1}) \\
& n_M,n_S,n_T \in \mathbb{Z}_{\ge 0},\quad n_M+n_S+n_T \ge 1
\end{aligned}
\]

\(P^\*\) is a target served population (e.g. 15–25% of market); \(D^\*\) is mean demand those people generate. Income uses \(\sigma=1\) (full serve) as an optimistic necessary check: if even the best static fleet cannot cover cost at \(P^\*\), thriving at that share is impossible without param changes.

---

## 4. Horizon MIP (daily surrogate)

Days \(t = 0,\ldots,H-1\). State: cash \(C_t\), site counts, wear proxy \(w_t\), population \(P_t\).

Controls: builds \(b^M_t,b^S_t,b^T_t \in \{0,1\}\) (at most one build per day), service \(v_t\in\{0,1\}\).

Capacity and conservative served people:

\[
\mathrm{Cap}_t = 1400\,n^M_t + 450\,n^S_t + 1000\,n^T_t,\qquad
U_t \le P_t,\quad U_t \le \mathrm{Cap}_t / \bar d
\]

Daily cash:

\[
C_{t+1} = C_t + \underbrace{\theta\,\bar\tau\,U_t}_{\text{income}} - \underbrace{\bigl(\Omega + \sum n^\cdot u_\cdot(1+e+m\,w_t)\bigr)}_{\text{opex}}
- \text{build costs} - v_t\cdot\text{service cost}
\]

Wear: \(w_{t+1} \ge w_t + \delta(1+\lambda) - M v_t\), and \(w_{t+1}\le 1-v_t\) (service clears wear). Population follows a linear relaxation of join/leave toward a rival-driven target that shrinks when under-covered.

Feasibility problem: find any feasible point with \(C_t \ge 0\), \(P_t \ge P_{\min}\) for all \(t\).

---

## 5. How to run

```bash
# Solver checks (fleet LP + horizon MIP)
cd web && ../.venv-feasibility/bin/python scripts/feasibility.py

# Exact engine certificates (idle fail + sensible survive)
cd web && npm run feasibility
```

Exit code `0` means all required checks passed; `1` means at least one failed.

---

## 6. Relation to calibration

`scripts/calibrate.ts` random-searches `params.ts` so idle / sensible / careless bots hit design targets. Feasibility checks **validate** a fixed param set. If the fleet LP or survival certificate fails, retune params (or fix the model) before shipping balance changes.
