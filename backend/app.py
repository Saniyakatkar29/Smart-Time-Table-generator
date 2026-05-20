"""
AI-Based Timetable Generation System — RL + LSTM + Heuristic Search
==========================================================================
Architecture:
  - Reinforcement Learning (RL)  : Global optimisation over 500 episodes
  - LSTM Model                   : Scores each candidate slot (0-1 quality)
  - Heuristic Search             : Pre-filters conflict-free candidates
  All three work together during slot selection inside every RL episode.
"""

import math
import os
import random
import traceback
from itertools import product
import pandas as pd
from flask import Flask, jsonify, render_template, request
import lstm_advisor

BASE_DIR = os.path.abspath(os.path.dirname(__file__))
FRONTEND_DIR = os.path.join(BASE_DIR, "..", "frontend")

app = Flask(__name__,
            template_folder=os.path.join(FRONTEND_DIR, "templates"),
            static_folder=os.path.join(FRONTEND_DIR, "static"))

# ── Heuristic constants ────────────────────────────────────────────────────────
HARD_SUBJECTS     = {"DS","COA","AI","ML","TOC","CD","BDA","DBMS","CN","OS",
                     "AM","CG","SE","MATHEMATICS","PHYSICS"}
MORNING_SLOT_IDX  = {0, 1, 2}   # first 3 slot indices preferred for hard subjects
MAX_TEACHER_DAY   = 3
LAB_BLOCK_SIZE    = 2           # each lab session = 2 consecutive hours
LSTM_WEIGHT       = 0.60        # weight of LSTM score in combined ranking
HEURISTIC_WEIGHT  = 0.40        # weight of rule-based score in combined ranking


def _subject_has_lab(subj_info) -> bool:
    return bool(subj_info.get("hasLab") or subj_info.get("has_lab"))


def build_division_tasks(subjects):
    """
    Build scheduling tasks from division subjects.
    Theory: one slot per lecture/week. Lab: one 2-hour block per lab session/week.
    """
    tasks = []
    for s in subjects:
        name = s.get("name", "")
        if not name:
            continue
        theory_count = int(s.get("lecturesPerWeek", 3))
        for _ in range(theory_count):
            tasks.append({**s, "sessionType": "Theory", "blockSize": 1})

        if _subject_has_lab(s):
            lab_sessions = int(s.get("labSessionsPerWeek", 1))
            for _ in range(max(1, lab_sessions)):
                tasks.append({**s, "sessionType": "Lab", "blockSize": LAB_BLOCK_SIZE})
    return tasks


def _occupied(entries, day, slot, division=None, teacher=None, room=None):
    for e in entries:
        if e["day"] != day or e["slot"] != slot:
            continue
        if division and e["division"] == division:
            return True
        if teacher and e["teacher"] == teacher:
            return True
        if room and e["room"] == room:
            return True
    return False


def _lab_pair_clear(entries, day, slots, si, division, teacher, room):
    """Both consecutive slots must be free for division, teacher, and room."""
    if si + 1 >= len(slots):
        return False
    s0, s1 = slots[si], slots[si + 1]
    return not (
        _occupied(entries, day, s0, division=division)
        or _occupied(entries, day, s1, division=division)
        or _occupied(entries, day, s0, teacher=teacher)
        or _occupied(entries, day, s1, teacher=teacher)
        or _occupied(entries, day, s0, room=room)
        or _occupied(entries, day, s1, room=room)
    )


# ══════════════════════════════════════════════════════════════
#  HEURISTIC FILTER & SCORER
# ══════════════════════════════════════════════════════════════

def heuristic_filter(entries, days, slots, rooms, subj_info, division):
    """
    Generate all (day, slot, room) combinations and filter out those that:
      - Cause a teacher clash
      - Cause a room clash
      - Cause a division-slot clash
      - Exceed teacher daily load (MAX_TEACHER_DAY)
    Returns a list of candidate dicts with a heuristic_score pre-computed.
    """
    subject      = subj_info.get("name", "")
    teacher      = subj_info.get("teacher", "")
    session_type = subj_info.get("sessionType", "Theory")
    block_size   = int(subj_info.get("blockSize", 1))
    is_lab       = session_type == "Lab" or block_size >= LAB_BLOCK_SIZE
    is_hard      = any(h in subject.upper() for h in HARD_SUBJECTS)

    candidates = []
    for di, day in enumerate(days):
        teacher_day_load = sum(
            1 for e in entries
            if e["teacher"] == teacher and e["day"] == day
        )
        div_day_load = sum(
            1 for e in entries
            if e["division"] == division and e["day"] == day
        )

        if is_lab:
            if teacher_day_load + LAB_BLOCK_SIZE > MAX_TEACHER_DAY:
                continue
            slot_range = range(len(slots) - 1)
        else:
            if teacher_day_load >= MAX_TEACHER_DAY:
                continue
            slot_range = range(len(slots))

        for si in slot_range:
            slot = slots[si]
            if is_lab:
                if not _lab_pair_clear(entries, day, slots, si, division, teacher, None):
                    continue
                slot_end = slots[si + 1]
            else:
                if _occupied(entries, day, slot, division=division, teacher=teacher):
                    continue
                slot_end = None

            for ri, room in enumerate(rooms):
                if is_lab:
                    if not _lab_pair_clear(entries, day, slots, si, division, teacher, room):
                        continue
                elif _occupied(entries, day, slot, room=room):
                    continue

                h_score = 0.5
                if is_lab:
                    h_score += 0.25
                    if "lab" in room.lower():
                        h_score += 0.15
                elif is_hard and si in MORNING_SLOT_IDX:
                    h_score += 0.30
                elif is_hard and si >= len(slots) - 2:
                    h_score -= 0.20
                if teacher_day_load == 0:
                    h_score += 0.10
                if div_day_load < 3:
                    h_score += 0.05
                h_score = max(0.0, min(1.0, h_score))

                cand = {
                    "subject"      : subject,
                    "teacher"      : teacher,
                    "room"         : room,
                    "day"          : day,
                    "slot"         : slot,
                    "slot_no"      : si + 1,
                    "session_type" : session_type,
                    "division"     : division,
                    "day_idx"      : di,
                    "slot_idx"     : si,
                    "room_idx"     : ri,
                    "h_score"      : h_score,
                    "blockSize"    : block_size if is_lab else 1,
                }
                if is_lab:
                    cand["slot_end"] = slot_end
                    cand["slot_end_idx"] = si + 1
                candidates.append(cand)

    return candidates


def pick_best_candidate(candidates, all_entries, q_table, state_key, actions):
    """
    Combine LSTM score + heuristic score to pick the best candidate.
    Falls back to Q-table or random if no clean candidates exist.
    """
    if not candidates:
        # Safety net: pick least-conflict action from Q-table
        if q_table:
            q_values = [q_table.get((state_key, j), 0.0) for j in range(len(actions))]
            best_idx = q_values.index(max(q_values))
        else:
            best_idx = random.randint(0, len(actions) - 1)
        return None, best_idx   # signals: use action_idx, no candidate dict

    # Batch-score all candidates with LSTM
    lstm_scores = lstm_advisor.batch_score_candidates(candidates, all_entries)

    # Combined score
    best_score  = -1.0
    best_cand   = None
    for cand, ls in zip(candidates, lstm_scores):
        combined = LSTM_WEIGHT * ls + HEURISTIC_WEIGHT * cand["h_score"]
        if combined > best_score:
            best_score = combined
            best_cand  = cand
            best_cand["lstm_score"] = ls
            best_cand["combined_score"] = combined

    # Find matching action index for Q-table update
    action_triple = (best_cand["day_idx"], best_cand["slot_idx"], best_cand["room_idx"])
    action_idx = actions.index(action_triple) if action_triple in actions else 0

    return best_cand, action_idx


# ══════════════════════════════════════════════════════════════
#  LOAD-BALANCED MULTI-DIVISION RL AGENT
# ══════════════════════════════════════════════════════════════

class MultiDivisionTimetableRL:

    def __init__(self, divisions, div_subjects, rooms, days, slots):
        self.divisions    = divisions
        self.div_subjects = div_subjects
        self.rooms        = rooms
        self.days         = days
        self.slots        = slots

        self.div_max_per_day = {}
        for div in divisions:
            total_slots = 0
            for s in div_subjects.get(div, []):
                total_slots += int(s.get("lecturesPerWeek", 3))
                if _subject_has_lab(s):
                    total_slots += int(s.get("labSessionsPerWeek", 1)) * LAB_BLOCK_SIZE
            self.div_max_per_day[div] = math.ceil(total_slots / max(len(days), 1)) + 1

        self.actions = list(product(range(len(days)), range(len(slots)), range(len(rooms))))
        self.q_table = {}
        self.alpha   = 0.7
        self.gamma   = 0.9
        self.epsilon = 0.35

    def _get_q(self, key, action_idx):
        return self.q_table.get((key, action_idx), 0.0)

    def _set_q(self, key, action_idx, val):
        self.q_table[(key, action_idx)] = val

    def _reward(self, tc, rc, dsc, t_ol, d_ol, lstm_score=0.5):
        """
        Enhanced reward:  conflict penalties  +  LSTM quality bonus.
        The LSTM bonus (0-10 pts) teaches the RL agent to prefer
        high-quality slot patterns over time.
        """
        r = 10
        if tc:   r -= 15
        if rc:   r -= 15
        if dsc:  r -= 20
        if t_ol: r -= 10
        if d_ol: r -= 5
        r += lstm_score * 10    # LSTM quality bonus  (0 – 10 pts)
        return r

    def _run_episode(self):
        entries        = []
        div_timetables = {div: [] for div in self.divisions}

        div_order = list(self.divisions)
        random.shuffle(div_order)

        for div in div_order:
            tasks = build_division_tasks(self.div_subjects.get(div, []))
            random.shuffle(tasks)

            for i, subj in enumerate(tasks):
                state_key = (div, i)

                # ── Heuristic-filtered candidate generation ────────────
                candidates = heuristic_filter(
                    entries, self.days, self.slots, self.rooms, subj, div
                )

                # ── Epsilon-greedy exploration ────────────────────────
                # Even with heuristics we sometimes explore randomly so
                # the Q-table keeps learning diverse patterns.
                if random.random() < self.epsilon and candidates:
                    cand = random.choice(candidates)
                    action_triple = (cand["day_idx"], cand["slot_idx"], cand["room_idx"])
                    action_idx = (self.actions.index(action_triple)
                                  if action_triple in self.actions else 0)
                    lstm_score = lstm_advisor.score_slot(
                        cand["subject"], cand["teacher"], cand["room"],
                        cand["day"], cand["slot_no"], cand["session_type"],
                        div, entries
                    )
                    cand["lstm_score"] = lstm_score
                else:
                    # ── LSTM + Heuristic guided selection ─────────────
                    cand, action_idx = pick_best_candidate(
                        candidates, entries, self.q_table, state_key, self.actions
                    )

                # ── Resolve slot placement ────────────────────────────
                is_lab_task = subj.get("sessionType") == "Lab"
                if cand is not None:
                    day  = cand["day"]
                    slot = cand["slot"]
                    room = cand["room"]
                    lstm_score = cand.get("lstm_score", 0.5)
                    slot_end = cand.get("slot_end") if is_lab_task else None
                    slot_end_idx = cand.get("slot_end_idx") if is_lab_task else None
                else:
                    di, si, ri = self.actions[action_idx]
                    day  = self.days[di]
                    slot = self.slots[si]
                    room = self.rooms[ri]
                    lstm_score = 0.5
                    slot_end = None
                    slot_end_idx = None
                    if is_lab_task and si + 1 < len(self.slots):
                        slot_end = self.slots[si + 1]
                        slot_end_idx = si + 1

                placements = [{"day": day, "slot": slot}]
                if is_lab_task and slot_end:
                    placements.append({"day": day, "slot": slot_end})

                block_reward = lstm_score
                tc = rc = dsc = t_ol = d_ol = False

                for pi, pl in enumerate(placements):
                    pday, pslot = pl["day"], pl["slot"]
                    tc  = tc or _occupied(entries, pday, pslot, teacher=subj["teacher"])
                    rc  = rc or _occupied(entries, pday, pslot, room=room)
                    dsc = dsc or _occupied(entries, pday, pslot, division=div)

                    t_count = sum(1 for e in entries if e["day"] == pday and e["teacher"] == subj["teacher"])
                    d_count = sum(1 for e in entries if e["day"] == pday and e["division"] == div)
                    t_ol = t_ol or (t_count >= MAX_TEACHER_DAY)
                    d_ol = d_ol or (d_count >= self.div_max_per_day.get(div, 99))

                    entry = {
                        "division"     : div,
                        "subject"      : subj["name"],
                        "teacher"      : subj["teacher"],
                        "room"         : room,
                        "day"          : pday,
                        "slot"         : pslot,
                        "sessionType"  : subj.get("sessionType", "Theory"),
                        "lstmScore"    : round(lstm_score, 3),
                        "conflicted"   : (tc or rc or dsc),
                        "teacherClash" : tc,
                        "roomClash"    : rc,
                        "divSlotClash" : dsc,
                        "loadWarning"  : (t_ol or d_ol),
                        "labBlockStart": is_lab_task and pi == 0,
                        "labBlockCont" : is_lab_task and pi == 1,
                    }
                    entries.append(entry)
                    div_timetables[div].append(entry)

                reward = self._reward(tc, rc, dsc, t_ol, d_ol, block_reward)
                if is_lab_task and len(placements) == LAB_BLOCK_SIZE and not (tc or rc or dsc):
                    reward += 5

                next_state_key = (div, i + 1)
                best_next_q    = max(
                    [self._get_q(next_state_key, j) for j in range(len(self.actions))],
                    default=0.0,
                )
                old_q = self._get_q(state_key, action_idx)
                new_q = old_q + self.alpha * (reward + self.gamma * best_next_q - old_q)
                self._set_q(state_key, action_idx, new_q)

        return div_timetables, entries

    def train(self, episodes=500):
        best_tables    = None
        best_conflicts = float('inf')
        best_score     = 0.0

        for ep in range(episodes):
            self.epsilon = max(0.05, 0.35 - (ep / episodes) * 0.30)
            tabs, entries = self._run_episode()

            conflicts  = sum(1 for e in entries if e["conflicted"])
            avg_lstm   = (sum(e.get("lstmScore", 0.5) for e in entries) / len(entries)
                          if entries else 0.5)
            load_score = (sum(1 for e in entries if not e["loadWarning"]) / len(entries) * 100
                          if entries else 0)

            # Composite episode quality (used to pick the best episode)
            ep_quality = (0.50 * (1 - conflicts / max(len(entries), 1))
                          + 0.35 * avg_lstm
                          + 0.15 * (load_score / 100))

            if conflicts < best_conflicts or (
                conflicts == best_conflicts and ep_quality > best_score
            ):
                best_conflicts = conflicts
                best_score     = ep_quality
                best_tables    = tabs

            if best_conflicts == 0 and ep > 300:
                break

        return best_tables, best_score


# ══════════════════════════════════════════════════════════════
#  LOAD SUMMARY HELPER
# ══════════════════════════════════════════════════════════════

def build_load_summary(divisions, all_entries, days):
    teachers     = sorted(list(set(e["teacher"] for e in all_entries)))
    teacher_day  = {t: {d: 0 for d in days} for t in teachers}
    teacher_total = {t: 0 for t in teachers}
    div_day      = {div: {d: 0 for d in days} for div in divisions}
    div_total    = {div: 0 for div in divisions}

    for e in all_entries:
        t, d, div = e["teacher"], e["day"], e["division"]
        if d in days:
            teacher_day[t][d]  += 1
            teacher_total[t]   += 1
            if div in div_day:
                div_day[div][d] += 1
                div_total[div]  += 1

    teacher_max_day = {t: max(teacher_day[t].values(), default=0) for t in teachers}

    return {
        "teachers"      : teachers,
        "teacherDay"    : teacher_day,
        "teacherTotal"  : teacher_total,
        "teacherMaxDay" : teacher_max_day,
        "divDay"        : div_day,
        "divTotal"      : div_total,
    }


# ══════════════════════════════════════════════════════════════
#  FLASK ROUTES
# ══════════════════════════════════════════════════════════════

@app.route("/")
def home():
    return render_template("home.html")


@app.route("/timetable")
def timetable_page():
    return render_template("timetable.html")


@app.route("/analytics")
def analytics_page():
    return render_template("analytics.html")


@app.route("/generate", methods=["POST"])
def generate():
    try:
        data = request.get_json()

        days         = data.get("days") or data.get("selectedDays", [])
        divisions    = data.get("divisions", [])
        div_subjects = data.get("divisionSubjects", {})
        rooms        = data.get("rooms", [])
        slots        = data.get("slots", [])

        if not divisions or not rooms or not slots or not days:
            return jsonify({"error": "Missing required configuration data."}), 400

        if len(slots) < LAB_BLOCK_SIZE:
            return jsonify({
                "error": f"Need at least {LAB_BLOCK_SIZE} time slots for 2-hour lab sessions.",
            }), 400

        for div in divisions:
            for s in div_subjects.get(div, []):
                if _subject_has_lab(s) and int(s.get("labSessionsPerWeek", 1)) < 1:
                    return jsonify({
                        "error": f"Subject '{s.get('name')}' in {div}: lab sessions per week must be at least 1.",
                    }), 400

        agent = MultiDivisionTimetableRL(divisions, div_subjects, rooms, days, slots)
        best_tables, best_ep_score = agent.train(episodes=500)

        all_entries = [e for div in divisions for e in best_tables.get(div, [])]
        conflicts   = [e for e in all_entries if e["conflicted"]]

        # ── Composite quality score (RL + LSTM + Load balance) ─────────
        conflict_free_ratio = 1 - len(conflicts) / max(len(all_entries), 1)
        avg_lstm_score      = (sum(e.get("lstmScore", 0.5) for e in all_entries)
                               / max(len(all_entries), 1))
        load_score          = (sum(1 for e in all_entries if not e["loadWarning"])
                               / max(len(all_entries), 1))

        quality_score = (
            0.40 * conflict_free_ratio +
            0.35 * avg_lstm_score      +
            0.25 * load_score
        ) * 100

        stats = {
            "totalLectures"   : len(all_entries),
            "conflictCount"   : len(conflicts),
            "conflictFree"    : len(conflicts) == 0,
            "divisionsCount"  : len(divisions),
            "loadScore"       : round(load_score * 100, 2),
            "avgLstmScore"    : round(avg_lstm_score * 100, 2),
            "qualityScore"    : round(quality_score, 2),
        }

        load_summary = build_load_summary(divisions, all_entries, days)

        # Save conflict-free schedules as training data for future LSTM re-training
        if len(conflicts) == 0:
            pd.DataFrame(all_entries).to_csv(
                os.path.join(BASE_DIR, "training_data.csv"), index=False
            )

        advice = lstm_advisor.get_lstm_advice(all_entries, days, slots)

        return jsonify({
            "divisionTimetables": best_tables,
            "stats"             : stats,
            "loadSummary"       : load_summary,
            "days"              : days,
            "slots"             : slots,
            "divisions"         : divisions,
            "lstmAdvice"        : advice,
        })

    except Exception as e:
        return jsonify({
            "error": str(e),
            "trace": traceback.format_exc()
        }), 500


if __name__ == "__main__":
    app.run(debug=True, port=5000)