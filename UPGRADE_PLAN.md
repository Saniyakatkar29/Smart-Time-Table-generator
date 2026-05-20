# Smart Timetable Generator — Upgrade Plan
# RL + LSTM + Heuristic Search Integration

---

## Goal

Increase timetable quality score from **61% → 75%+**
and eliminate merge/slot conflicts by combining:

- **Reinforcement Learning (RL)** — global optimization
- **LSTM Model** — slot quality scoring
- **Heuristic Search** — smart local slot selection

---

## Current System (Before Upgrade)

```
User Input → RL Agent (random epsilon-greedy) → Timetable
                                                    ↓
                                              LSTM Advisor
                                         (only gives advice AFTER)
```

### Problems:
- RL picks slots randomly → causes conflicts
- LSTM only advises AFTER placement (too late)
- No smart pre-filtering of bad slots
- Quality score stuck at ~61%

---

## New System (After Upgrade)

```
User Input
    ↓
RL Agent starts episode
    ↓
For each subject to place:
    ↓
    Heuristic Search generates candidate slots
    (filters out obvious conflicts first)
    ↓
    LSTM scores each remaining candidate
    (gives 0.0–1.0 quality score)
    ↓
    Best scoring slot is selected
    ↓
    RL learns from result (Q-table update)
    ↓
Best timetable from 500 episodes → sent to frontend
```

---

## Files to be Modified

### 1. `backend/app.py` — Core RL Engine

**Current behavior:**
```python
# Random or Q-table based slot picking
action_idx = random.randint(0, len(self.actions)-1)
```

**New behavior:**
```python
# Heuristic-filtered + LSTM-scored slot picking
candidates = heuristic_filter(entries, day, slot, room, subj, div)
scored = [(lstm_score(candidate), candidate) for candidate in candidates]
best = max(scored, key=lambda x: x[0])
```

**What changes:**
- Add `heuristic_filter()` function inside `MultiDivisionTimetableRL`
- This function pre-screens candidates for:
  - No teacher clash on same day+slot
  - No room clash on same day+slot
  - No division clash on same day+slot
  - Teacher not overloaded (max 3 lectures/day)
  - Hard subjects preferred in morning slots (slot 1,2,3)
- After filtering, LSTM scores remaining candidates
- Best-scored candidate is chosen (not random)
- RL still updates Q-table for global learning

---

### 2. `backend/lstm_advisor.py` — LSTM Integration

**Current behavior:**
- `score_slot()` called AFTER timetable is built (post-hoc)

**New behavior:**
- `score_slot()` called DURING slot selection inside RL episode
- Must handle high-frequency calls efficiently (no slowdowns)
- Add `batch_score_candidates()` function for scoring multiple slots at once

**What changes:**
- Add `batch_score_candidates(candidates_list)` — scores all candidates in one numpy batch call
- This is faster than calling `score_slot()` one at a time in a loop

---

### 3. `backend/train_lstm.py` — No changes needed

The LSTM model is already trained and saved correctly.
No retraining required for this upgrade.

---

## Step-by-Step Implementation Plan

### Step 1 — Add Heuristic Filter Function
**File:** `backend/app.py`

Create `heuristic_filter(entries, days, slots, rooms, subj, div)`:
- Generates all (day, slot, room) combinations
- Filters out combinations that violate:
  - Teacher conflict
  - Room conflict
  - Division conflict
  - Teacher daily overload (>3)
  - Division daily overload
- Returns clean list of valid candidates
- Also adds a **heuristic score** based on rules:
  - Hard subject + morning slot = bonus +0.3
  - Hard subject + evening slot = penalty -0.2
  - Teacher has 0 lectures today = bonus +0.1

---

### Step 2 — Add Batch LSTM Scoring
**File:** `backend/lstm_advisor.py`

Create `batch_score_candidates(candidates)`:
- Takes a list of candidate dicts
- Builds feature matrix for all candidates at once
- Runs single `model.predict()` call on the whole batch
- Returns list of (score, candidate) tuples
- Much faster than scoring one-by-one

---

### Step 3 — Wire Heuristic + LSTM into RL Episode
**File:** `backend/app.py` inside `_run_episode()`

Replace current random/Q-table action selection with:

```
1. Call heuristic_filter() → get valid candidates
2. If candidates exist:
     Call batch_score_candidates() → get LSTM scores
     Combine: final_score = 0.6 * lstm_score + 0.4 * heuristic_score
     Pick candidate with highest final_score
3. If no candidates (all slots taken):
     Fall back to least-conflict slot (safety net)
4. Update RL Q-table with reward as before
```

---

### Step 4 — Update Reward Function
**File:** `backend/app.py`

Enhance `_reward()` to also use LSTM score:

```python
def _reward(self, tc, rc, dsc, t_ol, d_ol, lstm_score):
    r = 10
    if tc:   r -= 15        # teacher conflict
    if rc:   r -= 15        # room conflict
    if dsc:  r -= 20        # division conflict
    if t_ol: r -= 10        # teacher overloaded
    if d_ol: r -= 5         # division overloaded
    r += lstm_score * 10    # LSTM quality bonus (0-10 points)
    return r
```

This means RL now LEARNS to prefer high-LSTM-score slots over time.

---

### Step 5 — Update Quality Score Calculation
**File:** `backend/app.py` inside `generate()` route

Current quality score = load balance only (~61%)

New quality score formula:
```
quality_score = (
    0.40 * conflict_free_ratio    +
    0.35 * avg_lstm_score         +
    0.25 * load_balance_score
) * 100
```

This gives a **true composite quality score** that reflects:
- Whether timetable is conflict-free
- How well slots match LSTM-learned patterns
- How evenly teacher workload is distributed

---

## Expected Results After Upgrade

| Metric | Before | After |
|--------|--------|-------|
| Quality Score | ~61% | **75–85%** |
| Slot Conflicts | Medium | Very Low / Zero |
| Hard subject in morning | Random | Always prioritized |
| Teacher overload warnings | Common | Rare |
| LSTM involvement | Advisory only | Drives every decision |
| RL involvement | Full (random) | Full (guided) |

---

## What Does NOT Change

- Frontend (no UI changes needed)
- LSTM model architecture (already trained correctly)
- API endpoints (same `/generate` route)
- Training script (no retraining needed)
- All existing features still work

---

## Implementation Order

```
[ ] Step 1 — Add heuristic_filter() in app.py
[ ] Step 2 — Add batch_score_candidates() in lstm_advisor.py
[ ] Step 3 — Wire heuristic+LSTM into RL episode loop
[ ] Step 4 — Update _reward() to use LSTM score
[ ] Step 5 — Update quality score formula
[ ] Step 6 — Test: generate timetable, check score >= 75%
[ ] Step 7 — Verify no merge conflicts with new values
```

---

## Summary

> We are NOT replacing RL or LSTM.
> We are making them work TOGETHER during slot selection.
> RL learns globally. LSTM + Heuristic guide locally.
> Result: Higher quality, fewer conflicts, smarter timetables.
