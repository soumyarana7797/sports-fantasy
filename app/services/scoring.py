"""
Cricket Fantasy Scoring Engine.

Points are calculated per event and accumulated in PlayerMatchStat.
Captain multiplier: 2x  |  Vice-Captain multiplier: 1.5x
"""

SCORING_RULES = {
    "run": 1.0,
    "boundary_bonus": 1.0,    # extra +1 for hitting a 4 (on top of 4 runs)
    "six_bonus": 2.0,          # extra +2 for hitting a 6 (on top of 6 runs)
    "half_century_bonus": 8.0, # crossing 50 runs milestone
    "century_bonus": 16.0,     # crossing 100 runs milestone
    "duck": -2.0,              # out for 0
    "wicket": 25.0,            # bowler takes a wicket
    "lbw_bowled_bonus": 8.0,   # bonus for LBW or Bowled dismissal
    "maiden_over": 4.0,
    "catch": 8.0,
    "stumping": 12.0,
    "run_out": 6.0,
}

CAPTAIN_MULTIPLIER = 2.0
VICE_CAPTAIN_MULTIPLIER = 1.5


def calculate_event_points(event_type: str, event_data: dict) -> float:
    """Return fantasy points for a single match event."""
    points = 0.0

    if event_type == "RUNS_SCORED":
        runs = event_data.get("runs", 0)
        is_duck = event_data.get("is_duck", False)
        total_runs = event_data.get("total_runs", 0)
        prev_total = total_runs - runs

        if is_duck:
            points += SCORING_RULES["duck"]
        else:
            points += runs * SCORING_RULES["run"]

            if event_data.get("is_six"):
                points += SCORING_RULES["six_bonus"]
            elif event_data.get("is_boundary"):
                points += SCORING_RULES["boundary_bonus"]

            # milestone bonuses — only fire once per match
            if prev_total < 100 <= total_runs:
                points += SCORING_RULES["century_bonus"]
            elif prev_total < 50 <= total_runs:
                points += SCORING_RULES["half_century_bonus"]

    elif event_type == "WICKET_TAKEN":
        points += SCORING_RULES["wicket"]
        wicket_type = event_data.get("wicket_type", "")
        if wicket_type in ("lbw", "bowled"):
            points += SCORING_RULES["lbw_bowled_bonus"]

    elif event_type == "CATCH_TAKEN":
        points += SCORING_RULES["catch"]

    elif event_type == "STUMPING":
        points += SCORING_RULES["stumping"]

    elif event_type == "RUN_OUT":
        points += SCORING_RULES["run_out"]

    elif event_type == "MAIDEN_OVER":
        points += SCORING_RULES["maiden_over"]

    return points


def apply_role_multiplier(points: float, is_captain: bool, is_vice_captain: bool) -> float:
    if is_captain:
        return points * CAPTAIN_MULTIPLIER
    if is_vice_captain:
        return points * VICE_CAPTAIN_MULTIPLIER
    return points
