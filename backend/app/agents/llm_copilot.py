import json
import logging
from typing import Any, Dict, Optional, Tuple

from app.config import settings
from app.data.models import Language, LiveMatchPayload, PersonaMode, PlayerProfile, TeamMatchStats, TeamProfile

logger = logging.getLogger(__name__)

try:
    from semantic_kernel import Kernel
    from semantic_kernel.connectors.ai.open_ai import (
        AzureChatCompletion,
        OpenAIChatCompletion,
        OpenAIChatPromptExecutionSettings,
    )
    from semantic_kernel.contents import ChatHistory

    SK_AVAILABLE = True
except Exception:
    SK_AVAILABLE = False


LANGUAGE_NAMES = {
    Language.EN: "English",
    Language.RO: "Romanian",
    Language.ES: "Spanish",
}


class GroundedCopilotService:
    """
    Hybrid AI Copilot powered by Microsoft Semantic Kernel (Azure OpenAI / OpenAI)
    with a deterministic, zero-latency multilingual Grounded IQ fallback when
    running locally without cloud API credentials.
    """

    def __init__(self) -> None:
        self.kernel: Optional[Any] = None
        self.service_id = "pitchlens_chat"
        self._init_kernel()

    def _is_real_key(self, val: Optional[str]) -> bool:
        if not val:
            return False
        lowered = val.strip().lower()
        return lowered not in ("", "none", "changeme") and not lowered.startswith("your-")

    def _init_kernel(self) -> None:
        if not SK_AVAILABLE:
            return

        try:
            if self._is_real_key(settings.AZURE_OPENAI_ENDPOINT) and self._is_real_key(settings.AZURE_OPENAI_API_KEY):
                kernel = Kernel()
                kernel.add_service(
                    AzureChatCompletion(
                        service_id=self.service_id,
                        deployment_name=settings.AZURE_OPENAI_DEPLOYMENT_NAME,
                        endpoint=settings.AZURE_OPENAI_ENDPOINT,
                        api_key=settings.AZURE_OPENAI_API_KEY,
                        api_version=settings.AZURE_OPENAI_API_VERSION,
                    )
                )
                self.kernel = kernel
                logger.info("Semantic Kernel initialized with Azure OpenAI.")
            elif self._is_real_key(settings.OPENAI_API_KEY):
                kernel = Kernel()
                kernel.add_service(
                    OpenAIChatCompletion(
                        service_id=self.service_id,
                        ai_model_id="gpt-4o-mini",
                        api_key=settings.OPENAI_API_KEY,
                    )
                )
                self.kernel = kernel
                logger.info("Semantic Kernel initialized with OpenAI.")
        except Exception as exc:
            logger.warning(f"Semantic Kernel initialization skipped: {exc}")
            self.kernel = None

    @property
    def is_llm_active(self) -> bool:
        return self.kernel is not None

    def build_grounded_snapshot(
        self,
        payload: LiveMatchPayload,
        home_team: TeamProfile,
        away_team: TeamProfile,
    ) -> Dict[str, Any]:
        all_players = list(payload.home_players) + list(payload.away_players)
        top_players = sorted(all_players, key=lambda p: p.match_rating, reverse=True)[:4]
        top_table = payload.league_standings[:4]

        return {
            "fixture": f"{home_team.name} vs {away_team.name}",
            "score": f"{payload.score_home}-{payload.score_away}",
            "clock": f"{payload.current_minute}:{payload.current_second:02d} ({payload.latest_event.period})",
            "tactical_states": {
                home_team.name: payload.home_game_state,
                away_team.name: payload.away_game_state,
            },
            "rhythm": {
                "control_vs_chaos_index": payload.rhythm.control_vs_chaos_index,
                "tactical_pressure_index": payload.rhythm.tactical_pressure_index,
                "dominant_zone": payload.rhythm.dominant_zone,
                "pace_rating": payload.rhythm.pace_rating,
            },
            "stats": {
                home_team.name: {
                    "possession_pct": payload.stats_home.possession_pct,
                    "xG": payload.stats_home.total_xG,
                    "shots": f"{payload.stats_home.shots_on_target}/{payload.stats_home.total_shots}",
                    "pass_accuracy_pct": payload.stats_home.pass_accuracy_pct,
                    "corners": payload.stats_home.corners,
                    "fouls": payload.stats_home.fouls,
                    "cards": f"{payload.stats_home.cards_yellow}Y/{payload.stats_home.cards_red}R",
                },
                away_team.name: {
                    "possession_pct": payload.stats_away.possession_pct,
                    "xG": payload.stats_away.total_xG,
                    "shots": f"{payload.stats_away.shots_on_target}/{payload.stats_away.total_shots}",
                    "pass_accuracy_pct": payload.stats_away.pass_accuracy_pct,
                    "corners": payload.stats_away.corners,
                    "fouls": payload.stats_away.fouls,
                    "cards": f"{payload.stats_away.cards_yellow}Y/{payload.stats_away.cards_red}R",
                },
            },
            "latest_insight": (
                {
                    "title": payload.latest_insight.title,
                    "pattern": payload.latest_insight.pattern_detected,
                    "why_it_matters": payload.latest_insight.why_it_matters,
                }
                if payload.latest_insight
                else None
            ),
            "top_performers": [
                {
                    "name": p.name,
                    "team": p.team_id,
                    "pos": p.position,
                    "rating": round(p.match_rating, 1),
                    "goals": p.goals,
                    "speed_kmh": p.current_speed_kmh,
                    "distance_m": round(p.distance_covered_meters),
                }
                for p in top_players
            ],
            "live_standings_top4": [
                {"rank": s.rank, "team": s.team_name, "pts": s.points, "gd": s.goal_diff}
                for s in top_table
            ],
        }

    async def _invoke_llm(self, system_prompt: str, user_prompt: str, max_tokens: int = 220) -> Optional[str]:
        if not self.kernel:
            return None

        try:
            chat_service = self.kernel.get_service(self.service_id)
            history = ChatHistory()
            history.add_system_message(system_prompt)
            history.add_user_message(user_prompt)

            exec_settings = OpenAIChatPromptExecutionSettings(
                service_id=self.service_id,
                temperature=0.35,
                max_tokens=max_tokens,
            )
            result = await chat_service.get_chat_message_content(
                chat_history=history,
                settings=exec_settings,
            )
            return str(result).strip() if result else None
        except Exception as exc:
            err_text = str(exc)
            if "401" in err_text or "403" in err_text or "AuthenticationError" in err_text:
                logger.warning("Cloud API key is invalid or expired; switching permanently to Grounded IQ fallback.")
                self.kernel = None
            else:
                logger.warning(f"Semantic Kernel LLM call failed, using grounded fallback: {exc}")
            return None

    async def answer_question(
        self,
        question: str,
        payload: LiveMatchPayload,
        home_team: TeamProfile,
        away_team: TeamProfile,
        mode: PersonaMode = PersonaMode.CASUAL_FAN,
        language: Language = Language.EN,
    ) -> Tuple[str, str]:
        snapshot = self.build_grounded_snapshot(payload, home_team, away_team)
        lang_name = LANGUAGE_NAMES.get(language, "English")

        if self.is_llm_active:
            persona_instruction = {
                PersonaMode.CASUAL_FAN: "Use energetic, accessible Premier League broadcast language.",
                PersonaMode.DATA_ANALYST: "Use quantitative tactical telemetry (xG, Control vs Chaos, pass accuracy, zones).",
                PersonaMode.PLAYER_FOCUS: "Spotlight individual player work-rate, sprint speed, positioning, and ratings.",
            }.get(mode, "Be concise and insightful.")

            system_prompt = (
                f"You are PitchLens AI, an official Premier League Broadcasting Copilot. "
                f"Respond strictly in {lang_name} in 2-3 crisp sentences. {persona_instruction} "
                f"Ground every number strictly on this live telemetry JSON (never invent facts):\n"
                f"{json.dumps(snapshot, ensure_ascii=False)}"
            )
            llm_reply = await self._invoke_llm(system_prompt, question)
            if llm_reply:
                return llm_reply, "semantic_kernel_llm"

        return (
            self._fallback_grounded_answer(question, payload, home_team, away_team, language),
            "grounded_tactical_engine",
        )

    def _find_mentioned_player(self, q_lower: str, payload: LiveMatchPayload) -> Optional[PlayerProfile]:
        all_players = list(payload.home_players) + list(payload.away_players)
        for p in all_players:
            parts = [part.lower() for part in p.name.split() if len(part) >= 3]
            if p.name.lower() in q_lower or any(part in q_lower for part in parts):
                return p
        return None

    def _fallback_grounded_answer(
        self,
        question: str,
        curr: LiveMatchPayload,
        home: TeamProfile,
        away: TeamProfile,
        language: Language,
    ) -> str:
        q_lower = question.lower()
        mentioned_player = self._find_mentioned_player(q_lower, curr)
        all_players = list(curr.home_players) + list(curr.away_players)
        mvp = max(all_players, key=lambda p: p.match_rating) if all_players else curr.latest_event.player

        # 1. Specific player mentioned or MVP / player query
        if mentioned_player or any(
            kw in q_lower
            for kw in ("who", "cine", "quién", "player", "jucator", "jucător", "performer", "mvp", "rating", "cel mai bun")
        ):
            p = mentioned_player or curr.focused_player or mvp
            if language == Language.RO:
                return (
                    f"{p.name} (#{p.number}, {p.position}) are nota live {p.match_rating:.1f}: "
                    f"{p.goals} goluri, {p.passes_completed}/{p.passes_total} pase reușite, viteză de vârf "
                    f"{p.current_speed_kmh} km/h și {p.distance_covered_meters:.0f}m alergați ({p.sprint_count} sprinturi)."
                )
            if language == Language.ES:
                return (
                    f"{p.name} (#{p.number}, {p.position}) registra una valoración en vivo de {p.match_rating:.1f}: "
                    f"{p.goals} goles, {p.passes_completed}/{p.passes_total} pases completados y {p.distance_covered_meters:.0f}m recorridos."
                )
            return (
                f"Spotlight performer: {p.name} (#{p.number}, {p.position}) holds a live {p.match_rating:.1f} rating — "
                f"{p.goals}G, {p.passes_completed}/{p.passes_total} passes completed, clocked at {p.current_speed_kmh} km/h "
                f"with {p.distance_covered_meters:.0f}m covered ({p.sprint_count} sprints)."
            )

        # 2. Standings / Title race
        if any(kw in q_lower for kw in ("standing", "table", "leader", "title", "clasament", "lider", "titlu", "tabla")):
            top3 = curr.league_standings[:3]
            if top3:
                summary_str = ", ".join(f"{s.rank}. {s.team_name} ({s.points}p)" for s in top3)
                if language == Language.RO:
                    return f"Clasamentul Premier League în timp real ('As It Stands'): {summary_str}."
                if language == Language.ES:
                    return f"Clasificación en vivo de la Premier League: {summary_str}."
                return f"Live 'As It Stands' Premier League top 3: {summary_str}."

        # 3. Cards / Fouls / Discipline
        if any(kw in q_lower for kw in ("card", "foul", "yellow", "red", "carton", "fault", "arbitru", "tarjeta")):
            if language == Language.RO:
                return (
                    f"Raport disciplinar ({curr.current_minute}'): {home.name} are {curr.stats_home.fouls} faulturi "
                    f"({curr.stats_home.cards_yellow} galbene, {curr.stats_home.cards_red} roșii), iar {away.name} are "
                    f"{curr.stats_away.fouls} faulturi ({curr.stats_away.cards_yellow} galbene, {curr.stats_away.cards_red} roșii)."
                )
            return (
                f"Disciplinary report at {curr.current_minute}': {home.name} ({curr.stats_home.fouls} fouls, "
                f"{curr.stats_home.cards_yellow}Y/{curr.stats_home.cards_red}R) vs {away.name} "
                f"({curr.stats_away.fouls} fouls, {curr.stats_away.cards_yellow}Y/{curr.stats_away.cards_red}R)."
            )

        # 4. Why moments matter / Tactics
        if any(kw in q_lower for kw in ("why", "de ce", "por qué", "tactic", "pattern", "chaos", "control", "press")):
            if language == Language.RO:
                return (
                    f"Analiză tactică ({curr.current_minute}'): Indicele Control vs Haos este la {curr.rhythm.control_vs_chaos_index:.1f}%, "
                    f"cu presiune de {curr.rhythm.tactical_pressure_index:.0f}% în zona '{curr.rhythm.dominant_zone}'. "
                    f"Stări tactice active: {home.short_name} ({curr.home_game_state}) vs {away.short_name} ({curr.away_game_state})."
                )
            if curr.latest_insight and language == Language.EN:
                return (
                    f"{curr.latest_insight.title}: {curr.latest_insight.why_it_matters} "
                    f"{curr.latest_insight.tactical_shift_explanation}"
                )
            return (
                f"Tactical pulse ({curr.current_minute}'): Control vs Chaos sits at {curr.rhythm.control_vs_chaos_index:.1f}% "
                f"with {curr.rhythm.tactical_pressure_index:.0f}% pressing intensity in the {curr.rhythm.dominant_zone}."
            )

        # 5. Stats / xG / Possession
        if any(kw in q_lower for kw in ("stat", "xg", "possession", "posesie", "shot", "sut", "șut", "corner")):
            if language == Language.RO:
                return (
                    f"Statistici Opta ({curr.current_minute}'): {home.name} ({curr.stats_home.possession_pct}% posesie, "
                    f"{curr.stats_home.total_xG:.2f} xG, {curr.stats_home.total_shots} șuturi, {curr.stats_home.corners} cornere) vs "
                    f"{away.name} ({curr.stats_away.possession_pct}% posesie, {curr.stats_away.total_xG:.2f} xG, "
                    f"{curr.stats_away.total_shots} șuturi, {curr.stats_away.corners} cornere)."
                )
            return (
                f"Official Opta Stats ({curr.current_minute}'): {home.name} ({curr.stats_home.possession_pct}% poss, "
                f"{curr.stats_home.total_xG:.2f} xG, {curr.stats_home.total_shots} shots, {curr.stats_home.corners} corners) vs "
                f"{away.name} ({curr.stats_away.possession_pct}% poss, {curr.stats_away.total_xG:.2f} xG, "
                f"{curr.stats_away.total_shots} shots, {curr.stats_away.corners} corners)."
            )

        # 6. Default match overview
        if language == Language.RO:
            return (
                f"Scor live în minutul {curr.current_minute}:{curr.current_second:02d} ({curr.latest_event.period}): "
                f"{home.name} {curr.score_home} - {curr.score_away} {away.name}. Ritmul jocului este '{curr.rhythm.pace_rating}', "
                f"iar cel mai bine cotat jucător de pe teren este {mvp.name} ({mvp.match_rating:.1f})."
            )
        if language == Language.ES:
            return (
                f"Marcador en vivo al {curr.current_minute}:{curr.current_second:02d}: "
                f"{home.name} {curr.score_home} - {curr.score_away} {away.name}. Ritmo '{curr.rhythm.pace_rating}' "
                f"con {mvp.name} ({mvp.match_rating:.1f}) como jugador más destacado."
            )
        return (
            f"Live at {curr.current_minute}:{curr.current_second:02d} ({curr.latest_event.period}): "
            f"{home.name} {curr.score_home} - {curr.score_away} {away.name}. Match tempo is '{curr.rhythm.pace_rating}' "
            f"with {mvp.name} ({mvp.match_rating:.1f}) leading the player ratings."
        )

    async def generate_studio_recap(
        self,
        payload: Optional[LiveMatchPayload],
        home_team: TeamProfile,
        away_team: TeamProfile,
        stats_h: TeamMatchStats,
        stats_a: TeamMatchStats,
        score_home: int,
        score_away: int,
        language: Language = Language.EN,
    ) -> Dict[str, Any]:
        lang_name = LANGUAGE_NAMES.get(language, "English")

        if self.is_llm_active and payload is not None:
            snapshot = self.build_grounded_snapshot(payload, home_team, away_team)
            system_prompt = (
                f"You are a Premier League TV Studio Analyst. Write in {lang_name}. "
                "Return ONLY valid JSON with keys: \"title\", \"summary\" (2-3 sentences), and \"key_takeaway\" (1 sentence), "
                f"strictly grounded on this telemetry:\n{json.dumps(snapshot, ensure_ascii=False)}"
            )
            raw = await self._invoke_llm(system_prompt, "Generate the executive studio match recap.", max_tokens=260)
            if raw:
                try:
                    cleaned = raw.strip().removeprefix("```json").removeprefix("```").removesuffix("```").strip()
                    parsed = json.loads(cleaned)
                    if all(k in parsed for k in ("title", "summary", "key_takeaway")):
                        return {
                            "title": parsed["title"],
                            "score": f"{score_home} - {score_away}",
                            "summary": parsed["summary"],
                            "key_takeaway": parsed["key_takeaway"],
                            "engine": "semantic_kernel_llm",
                            "stats": self._format_recap_stats(stats_h, stats_a),
                        }
                except Exception:
                    pass

        if language == Language.RO:
            title = f"Raport Oficial de Studio: {home_team.name} {score_home} - {score_away} {away_team.name}"
            summary = (
                f"Un duel tactic intens în Premier League. {home_team.name} a înregistrat "
                f"{stats_h.possession_pct}% posesie și {stats_h.total_xG:.2f} xG din {stats_h.total_shots} șuturi "
                f"({stats_h.pass_accuracy_pct}% acuratețe a paselor). În replică, {away_team.name} a produs "
                f"{stats_a.total_xG:.2f} xG din {stats_a.total_shots} ocazii și {stats_a.tackles_won} deposedări reușite."
            )
            key_takeaway = "Eficiența în jumătatea adversă și reacția la tranzițiile rapide au înclinat balanța tactică."
        elif language == Language.ES:
            title = f"Informe de Estudio: {home_team.name} {score_home} - {score_away} {away_team.name}"
            summary = (
                f"Duelo táctico vibrante en la Premier League. {home_team.name} registró un "
                f"{stats_h.possession_pct}% de posesión y {stats_h.total_xG:.2f} xG en {stats_h.total_shots} remates, "
                f"frente a los {stats_a.total_xG:.2f} xG generados por {away_team.name}."
            )
            key_takeaway = "La precisión en los pases verticales bajo presión definió el ritmo del encuentro."
        else:
            title = f"Studio Match Intelligence: {home_team.name} {score_home} - {score_away} {away_team.name}"
            summary = (
                f"A high-intensity Premier League tactical battle. {home_team.name} held {stats_h.possession_pct}% possession "
                f"and generated {stats_h.total_xG:.2f} xG across {stats_h.total_shots} attempts ({stats_h.pass_accuracy_pct}% pass accuracy), "
                f"while {away_team.name} countered with {stats_a.total_xG:.2f} xG and {stats_a.tackles_won} tackles won."
            )
            key_takeaway = "Half-space overloads and clinical transition execution under pressing waves shaped the contest."

        return {
            "title": title,
            "score": f"{score_home} - {score_away}",
            "summary": summary,
            "key_takeaway": key_takeaway,
            "engine": "grounded_tactical_engine",
            "stats": self._format_recap_stats(stats_h, stats_a),
        }

    @staticmethod
    def _format_recap_stats(stats_h: TeamMatchStats, stats_a: TeamMatchStats) -> Dict[str, Any]:
        return {
            "home_possession": stats_h.possession_pct,
            "away_possession": stats_a.possession_pct,
            "home_xg": stats_h.total_xG,
            "away_xg": stats_a.total_xG,
            "home_shots": stats_h.total_shots,
            "away_shots": stats_a.total_shots,
            "home_passes": stats_h.total_passes,
            "away_passes": stats_a.total_passes,
        }


copilot_service = GroundedCopilotService()
