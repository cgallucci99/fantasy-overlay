# NFL Import
import os
import sys
from datetime import datetime
import dotenv
from espn_api.football import League

SLOT_ORDER = {
    "QB": 0,
    "RB": 1,
    "WR": 2,
    "TE": 3,
    "FLEX": 4,
    "RB/WR/TE": 4,
    "WR/TE": 5,
    "OP": 6,
    "D/ST": 7,
    "K": 8,
    "BE": 9,
    "IR": 10,
}

BOLD = "\033[1m"
DIM = "\033[2m"
GREEN = "\033[32m"
RED = "\033[31m"
CYAN = "\033[36m"
YELLOW = "\033[33m"
RESET = "\033[0m"


def _sort_lineup(lineup):
    return sorted(lineup, key=lambda p: (SLOT_ORDER.get(p.slot_position, 99), -p.points))


def _is_starter(player) -> bool:
    return player.slot_position not in ("BE", "IR")


def _print_lineup_from_data(team: dict, is_my_team: bool) -> None:
    starters = [p for p in team["lineup"] if p["starter"]]
    bench = [p for p in team["lineup"] if not p["starter"]]

    tag = f" {CYAN}(YOU){RESET}" if is_my_team else ""
    print(f"\n{BOLD}{team['name']}{RESET}{tag}  —  Score: {BOLD}{team['score']:.2f}{RESET}  (Proj: {team['projected']:.2f})")
    print(f"{DIM}{'Slot':<8} {'Player':<26} {'Pts':>7} {'Proj':>7}{RESET}")
    print("-" * 52)

    for p in starters:
        pts_color = GREEN if p["points"] >= p["projected"] and p["points"] > 0 else ""
        pts_end = RESET if pts_color else ""
        print(f"{p['slot']:<8} {p['name'][:25]:<26} {pts_color}{p['points']:>7.2f}{pts_end} {p['projected']:>7.2f}")

    if bench:
        print(f"{DIM}{'-' * 52}{RESET}")
        for p in bench:
            print(f"{DIM}{p['slot']:<8} {p['name'][:25]:<26} {p['points']:>7.2f} {p['projected']:>7.2f}{RESET}")


def get_matchup_data(
    team_id: int | None = None,
    league_id: int | None = None,
    year: int | None = None,
) -> dict | None:
    """Fetch the current week's matchup data for team_id (defaulting to TEAM_ID env) from ESPN."""
    dotenv.load_dotenv()

    league = League(
        league_id=league_id if league_id is not None else int(os.environ["LEAGUE_ID"]),
        year=year if year is not None else int(os.environ["SEASON_ID"]),
        espn_s2=os.getenv("ESPN_S2"),
        swid=os.getenv("SWID"),
    )
    resolved_team_id = team_id if team_id is not None else int(os.environ["TEAM_ID"])

    matchup = next(
        (b for b in league.box_scores() if b.home_team.team_id == resolved_team_id or b.away_team.team_id == resolved_team_id),
        None,
    )
    if not matchup:
        return None

    is_home = matchup.home_team.team_id == resolved_team_id
    my_team, my_score, my_lineup = (
        (matchup.home_team, matchup.home_score, matchup.home_lineup)
        if is_home
        else (matchup.away_team, matchup.away_score, matchup.away_lineup)
    )
    opp_team, opp_score, opp_lineup = (
        (matchup.away_team, matchup.away_score, matchup.away_lineup)
        if is_home
        else (matchup.home_team, matchup.home_score, matchup.home_lineup)
    )

    def _serialize_lineup(lineup):
        now = datetime.now()
        return [
            {
                "name": p.name,
                "slot": p.slot_position,
                "points": p.points,
                "projected": p.projected_points,
                "starter": _is_starter(p),
                "started": not (getattr(p, "game_date", None) and p.game_date > now and p.points == 0),
                "finished": getattr(p, "game_played", 0) == 100,
                "injury": getattr(p, "injuryStatus", None),
                "pro_team": getattr(p, "proTeam", None),
                "breakdown": getattr(p, "points_breakdown", {}) or {},
            }
            for p in _sort_lineup(lineup)
        ]

    return {
        "league_name": league.settings.name,
        "week": league.current_week,
        "my_team": {
            "name": my_team.team_name,
            "wins": my_team.wins,
            "losses": my_team.losses,
            "score": my_score,
            "projected": sum(p.projected_points for p in my_lineup if _is_starter(p)),
            "lineup": _serialize_lineup(my_lineup),
        },
        "opp_team": {
            "name": opp_team.team_name,
            "wins": opp_team.wins,
            "losses": opp_team.losses,
            "score": opp_score,
            "projected": sum(p.projected_points for p in opp_lineup if _is_starter(p)),
            "lineup": _serialize_lineup(opp_lineup),
        },
    }


def main() -> None:
    if "--web" in sys.argv:
        from fantasy.web import run_server

        run_server()
        return

    data = get_matchup_data()
    if not data:
        print("No matchup found for TEAM_ID in the current week.")
        return

    my_team = data["my_team"]
    opp_team = data["opp_team"]
    diff = my_team["score"] - opp_team["score"]
    if diff > 0:
        status = f"{GREEN}Leading by {diff:.2f}{RESET}"
    elif diff < 0:
        status = f"{RED}Trailing by {abs(diff):.2f}{RESET}"
    else:
        status = f"{YELLOW}Tied{RESET}"

    print("=" * 52)
    print(f"{BOLD}{data['league_name']}{RESET} — Week {data['week']}")
    print(
        f"{my_team['name']} ({my_team['wins']}-{my_team['losses']}) {BOLD}{my_team['score']:.2f}{RESET} "
        f"vs {opp_team['name']} ({opp_team['wins']}-{opp_team['losses']}) {BOLD}{opp_team['score']:.2f}{RESET}"
    )
    print(f"Status: {status}")
    print("=" * 52)

    _print_lineup_from_data(my_team, is_my_team=True)
    _print_lineup_from_data(opp_team, is_my_team=False)
