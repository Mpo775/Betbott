import os
from dotenv import load_dotenv
load_dotenv()
import math
import requests
from dataclasses import dataclass
from typing import List, Optional

ODDS_API_KEY = os.getenv("ODDS_API_KEY")
APIFOOTBALL_KEY = os.getenv("APIFOOTBALL_KEY")

WANTED_POINTS = {0.5, 1.5, 2.5, 3.5, 4.5, 5.5}


@dataclass
class CandidatePick:
    match_name: str
    is_live: bool
    minute: Optional[int]
    odd: float
    lam: float
    bet365_event_url: str
    point: float  # 0.5, 1.5, 2.5...


def prob_over_total(lam: float, point: float) -> float:
    # point 0.5 => >=1 gol; 1.5 => >=2 gols; ... 5.5 => >=6 gols
    k = int(point) + 1

    # P(X >= k) = 1 - sum_{i=0}^{k-1} e^-lam * lam^i / i!
    e = math.exp(-lam)
    s = 0.0
    for i in range(k):
        s += e * (lam ** i) / math.factorial(i)

    p = 1.0 - s
    return max(0.0, min(1.0, p))


class OddsProvider:
    def __init__(self):
        if not ODDS_API_KEY:
            raise RuntimeError("ODDS_API_KEY não definido no .env")
        if not APIFOOTBALL_KEY:
            raise RuntimeError("APIFOOTBALL_KEY não definido no .env")

    def fetch_candidates_pregame(self) -> List[CandidatePick]:
        url = "https://api.the-odds-api.com/v4/sports/soccer/odds"
        params = {
            "apiKey": ODDS_API_KEY,
            "regions": "eu",
            "markets": "totals",
            "bookmakers": "bet365",
            "oddsFormat": "decimal",
        }

        resp = requests.get(url, params=params, timeout=30)
        data = resp.json()

        picks: List[CandidatePick] = []

        for game in data:
            match_name = f"{game.get('home_team')} x {game.get('away_team')}"
            bet365_url = "https://www.bet365.com/"  # depois a gente melhora pra link do evento
            lam = 1.8  # fallback por enquanto (depois pluga últimos 10 jogos reais)

            for bm in game.get("bookmakers", []):
                if bm.get("key") != "bet365":
                    continue

                for market in bm.get("markets", []):
                    if market.get("key") != "totals":
                        continue

                    for outcome in market.get("outcomes", []):
                        if outcome.get("name") != "Over":
                            continue

                        point = float(outcome.get("point"))
                        if point not in WANTED_POINTS:
                            continue

                        odd = float(outcome.get("price"))

                        picks.append(
                            CandidatePick(
                                match_name=match_name,
                                is_live=False,
                                minute=None,
                                odd=odd,
                                lam=lam,
                                bet365_event_url=bet365_url,
                                point=point,
                            )
                        )

        return picks

    def fetch_candidates_live(self) -> List[CandidatePick]:
        return []
