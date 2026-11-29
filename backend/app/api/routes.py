from typing import Optional

from fastapi import APIRouter, Query
from pydantic import BaseModel

from app.agents.llm_copilot import copilot_service
from app.agents.orchestrator import PitchLensOrchestrator
from app.data.models import Language, PersonaMode
from app.data.teams_data import get_premier_league_teams

router = APIRouter(prefix="/api/match", tags=["Match Intelligence"])

# Shared global orchestrator instance
global_orchestrator = PitchLensOrchestrator()


class FocusPlayerRequest(BaseModel):
    player_id: Optional[str] = None


class LanguageRequest(BaseModel):
    language: Language


class SwitchFixtureRequest(BaseModel):
    home_team_id: str
    away_team_id: str


class FanQueryRequest(BaseModel):
    question: str
    mode: PersonaMode = PersonaMode.CASUAL_FAN
    language: Language = Language.EN


@router.get("/clubs")
async def get_clubs():
    """Returns all available official Premier League clubs and their squads."""
    teams = get_premier_league_teams()
    return {
        "clubs": [
            {
                "id": t.id,
                "name": t.name,
                "short_name": t.short_name,
                "primary_color": t.primary_color,
                "secondary_color": t.secondary_color,
                "manager": t.manager,
                "tactical_style": t.tactical_style,
            }
            for t in teams.values()
        ]
    }


@router.get("/teams")
async def get_teams():
    """Returns the current match's home and away squad metadata."""
    return {
        "home_team": global_orchestrator.engine.home_team,
        "away_team": global_orchestrator.engine.away_team,
    }


@router.post("/switch-fixture")
async def switch_fixture(req: SwitchFixtureRequest):
    """Switches the active match to another Premier League fixture."""
    payload = global_orchestrator.set_fixture(req.home_team_id, req.away_team_id)
    try:
        from app.api.websocket import manager

        await manager.broadcast({"type": "MATCH_TICK", "data": payload.model_dump(mode="json")})
    except Exception:
        pass
    return payload


@router.get("/state")
async def get_match_state():
    """Returns the current state of the live simulated match."""
    if not global_orchestrator.current_payload:
        global_orchestrator.tick()
    return global_orchestrator.current_payload


@router.post("/tick")
async def trigger_manual_tick():
    """Advances match simulation by one event cycle."""
    return global_orchestrator.tick()


@router.post("/reset")
async def reset_match():
    """Resets the match to minute 0:00."""
    return global_orchestrator.reset_match()


@router.get("/standings")
async def get_league_standings():
    """Returns the live 'As It Stands' Premier League standings."""
    return {"standings": global_orchestrator.league_engine.compute_standings()}


@router.get("/matchweek")
async def get_matchweek_fixtures():
    """Returns the live status of all 10 Matchweek 28 fixtures."""
    return {"matches": global_orchestrator.league_engine.get_matchweek_summaries()}


@router.post("/focus-player")
async def set_focus_player(req: FocusPlayerRequest):
    """Sets focused player for Player-Focused Experience mode."""
    global_orchestrator.set_focused_player(req.player_id)
    return {"status": "ok", "focused_player_id": req.player_id}


@router.post("/language")
async def set_match_language(req: LanguageRequest):
    """Sets language for real-time storytelling."""
    global_orchestrator.set_language(req.language)
    return {"status": "ok", "language": req.language}


@router.get("/recap")
async def get_studio_recap(lang: Language = Query(Language.EN)):
    """Generates an explainable studio recap of the match via Semantic Kernel or Grounded IQ."""
    return await global_orchestrator.generate_studio_recap(language=lang)


@router.post("/ask")
async def ask_pitchlens_ai(req: FanQueryRequest):
    """
    Fan & Analyst Conversational Q&A grounded on real-time match telemetry.
    Uses Microsoft Semantic Kernel (Azure OpenAI / OpenAI) when configured,
    with automatic zero-latency multilingual fallback.
    """
    curr = global_orchestrator.current_payload
    if not curr:
        curr = global_orchestrator.tick()

    answer, engine_used = await copilot_service.answer_question(
        question=req.question,
        payload=curr,
        home_team=global_orchestrator.engine.home_team,
        away_team=global_orchestrator.engine.away_team,
        mode=req.mode,
        language=req.language,
    )

    return {
        "question": req.question,
        "answer": answer,
        "mode": req.mode,
        "language": req.language,
        "engine": engine_used,
        "grounded_data": {
            "minute": curr.current_minute,
            "score": f"{curr.score_home}-{curr.score_away}",
            "control_index": curr.rhythm.control_vs_chaos_index,
            "dominant_zone": curr.rhythm.dominant_zone,
        },
    }
