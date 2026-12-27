"""Continuous Creative Learning Engine — model-independent proprietary studio memory."""

from __future__ import annotations

import logging
import re
from typing import Any

from ayah.config import Settings, get_settings
from ayah.contracts import KnowledgeEpistemicCategory
from ayah.persistence.database import session_scope
from ayah.persistence.repositories import WorldAndLearningRepository

logger = logging.getLogger("ayah.learning")

_TAG_STOPWORDS = {
    "the", "and", "for", "with", "that", "this", "from", "into", "make", "create",
    "film", "video", "shot", "scene", "production", "about", "more", "less", "keep",
}

PROJECT_SCOPED_CATEGORIES = {
    KnowledgeEpistemicCategory.VERIFIED_FACT.value,
    KnowledgeEpistemicCategory.APPROVED_CANON.value,
    KnowledgeEpistemicCategory.PROJECT_FACT.value,
}


def extract_learning_tags(text: str, extra: list[str] | None = None) -> list[str]:
    words = [w for w in re.findall(r"[a-zA-Z0-9_]{4,}", (text or "").lower()) if w not in _TAG_STOPWORDS]
    combined = list(dict.fromkeys(words[:18] + [t.strip().lower() for t in (extra or []) if t.strip()]))
    return combined[:24]


class CreativeLearningEngine:
    """Persists and retrieves studio experience while enforcing epistemic separation and zero cross-project bleed."""

    AUTHORITY_BY_CATEGORY = {
        KnowledgeEpistemicCategory.USER_PREFERENCE.value: 1.85,
        KnowledgeEpistemicCategory.VERIFIED_FACT.value: 1.65,
        KnowledgeEpistemicCategory.APPROVED_CANON.value: 1.45,
        KnowledgeEpistemicCategory.PROJECT_FACT.value: 1.25,
        KnowledgeEpistemicCategory.PRODUCTION_EXPERIENCE.value: 1.15,
        KnowledgeEpistemicCategory.AI_HYPOTHESIS.value: 0.55,
        KnowledgeEpistemicCategory.AI_ASSUMPTION.value: 0.55,
    }

    def __init__(self, settings: Settings | None = None) -> None:
        self.settings = settings or get_settings()

    def record_creative_decision(
        self,
        *,
        production_id: str | None,
        universe_id: str | None,
        decision_summary: str,
        epistemic_category: KnowledgeEpistemicCategory = KnowledgeEpistemicCategory.AI_HYPOTHESIS,
        tags: list[str] | None = None,
        payload: dict[str, Any] | None = None,
        tenant_id: str = "tenant_owner",
    ) -> str:
        cat = epistemic_category.value
        with session_scope(self.settings) as session:
            rec = WorldAndLearningRepository(session).record_learning_memory(
                epistemic_category=cat,
                memory_type="creative_decision",
                lesson_summary=decision_summary,
                context_tags=extract_learning_tags(decision_summary, tags),
                payload=payload or {},
                authority_weight=self.AUTHORITY_BY_CATEGORY.get(cat, 1.0),
                production_id=production_id,
                universe_id=universe_id,
                tenant_id=tenant_id,
            )
            return str(rec.id)

    def record_verified_source_fact(
        self,
        *,
        production_id: str | None,
        universe_id: str,
        fact_summary: str,
        source_citation: str,
        is_approved_canon: bool = False,
        tags: list[str] | None = None,
        tenant_id: str = "tenant_owner",
    ) -> str:
        cat = (
            KnowledgeEpistemicCategory.APPROVED_CANON.value
            if is_approved_canon
            else KnowledgeEpistemicCategory.VERIFIED_FACT.value
        )
        with session_scope(self.settings) as session:
            rec = WorldAndLearningRepository(session).record_learning_memory(
                epistemic_category=cat,
                memory_type="canon_rule" if is_approved_canon else "verified_source_fact",
                lesson_summary=fact_summary,
                context_tags=extract_learning_tags(fact_summary, tags),
                payload={"source_citation": source_citation, "strict_universe_scope": universe_id},
                authority_weight=self.AUTHORITY_BY_CATEGORY[cat],
                production_id=production_id,
                universe_id=universe_id,
                tenant_id=tenant_id,
            )
            return str(rec.id)

    def record_shot_outcome(
        self,
        *,
        production_id: str,
        universe_id: str | None,
        shot_index: int,
        approved: bool,
        quality_score: float,
        model_id: str,
        prompt_summary: str,
        defect_category: str = "",
        winning_strategy: str = "",
        cost_usd: float = 0.0,
        score_delta_after_correction: float = 0.0,
        guidance_was_applied: bool = False,
        tenant_id: str = "tenant_owner",
    ) -> str:
        mtype = "successful_shot" if approved else "rejected_shot"
        summary = (
            f"Shot {shot_index} ({model_id}) {'approved' if approved else 'rejected'} "
            f"(score={quality_score:.2f}, cost=${cost_usd:.2f})"
            + (f" | defect={defect_category}" if defect_category else "")
            + (f" | strategy={winning_strategy}" if winning_strategy else "")
            + (f" | delta={score_delta_after_correction:+.2f}" if score_delta_after_correction else "")
        )
        with session_scope(self.settings) as session:
            rec = WorldAndLearningRepository(session).record_learning_memory(
                epistemic_category=KnowledgeEpistemicCategory.PRODUCTION_EXPERIENCE.value,
                memory_type=mtype,
                model_id=model_id,
                lesson_summary=summary,
                context_tags=extract_learning_tags(prompt_summary, [model_id, defect_category, winning_strategy, mtype]),
                payload={
                    "shot_index": shot_index,
                    "approved": approved,
                    "quality_score": quality_score,
                    "defect_category": defect_category,
                    "winning_strategy": winning_strategy,
                    "cost_usd": cost_usd,
                    "score_delta_after_correction": score_delta_after_correction,
                    "guidance_was_applied": guidance_was_applied,
                    "prompt_excerpt": prompt_summary[:240],
                },
                authority_weight=self.AUTHORITY_BY_CATEGORY[KnowledgeEpistemicCategory.PRODUCTION_EXPERIENCE.value],
                production_id=production_id,
                universe_id=universe_id,
                tenant_id=tenant_id,
            )
            return str(rec.id)

    def record_correction_effectiveness(
        self,
        *,
        production_id: str,
        universe_id: str | None,
        defect_category: str,
        correction_action: str,
        score_before: float,
        score_after: float,
        cost_usd: float = 0.0,
        model_id: str = "",
        tenant_id: str = "tenant_owner",
    ) -> str:
        delta = round(score_after - score_before, 4)
        effective = delta > 0.02
        summary = (
            f"Defect '{defect_category}' -> '{correction_action}': "
            f"{'effective' if effective else 'ineffective'} ({score_before:.2f} -> {score_after:.2f}, delta={delta:+.3f}, ${cost_usd:.2f})"
        )
        with session_scope(self.settings) as session:
            rec = WorldAndLearningRepository(session).record_learning_memory(
                epistemic_category=KnowledgeEpistemicCategory.PRODUCTION_EXPERIENCE.value,
                memory_type="correction_effectiveness",
                model_id=model_id or None,
                lesson_summary=summary,
                context_tags=extract_learning_tags(summary, [defect_category, correction_action]),
                payload={
                    "defect_category": defect_category,
                    "correction_action": correction_action,
                    "score_before": score_before,
                    "score_after": score_after,
                    "delta": delta,
                    "effective": effective,
                    "cost_usd": cost_usd,
                },
                authority_weight=1.35 if effective else 1.15,
                production_id=production_id,
                universe_id=universe_id,
                tenant_id=tenant_id,
            )
            return str(rec.id)

    def record_human_correction(
        self,
        *,
        production_id: str | None,
        universe_id: str | None,
        instruction: str,
        learned_preference: str,
        project_specific: bool = False,
        tags: list[str] | None = None,
        payload: dict[str, Any] | None = None,
        tenant_id: str = "tenant_owner",
    ) -> str:
        """Records human director instructions or review overrides at highest authority weight."""
        cat = (
            KnowledgeEpistemicCategory.APPROVED_CANON.value
            if (project_specific and universe_id)
            else KnowledgeEpistemicCategory.USER_PREFERENCE.value
        )
        with session_scope(self.settings) as session:
            rec = WorldAndLearningRepository(session).record_learning_memory(
                epistemic_category=cat,
                memory_type="human_correction",
                lesson_summary=learned_preference or instruction,
                context_tags=extract_learning_tags(f"{instruction} {learned_preference}", tags),
                payload={"raw_instruction": instruction, "project_specific": project_specific, **(payload or {})},
                authority_weight=self.AUTHORITY_BY_CATEGORY[cat],
                production_id=production_id,
                universe_id=universe_id,
                tenant_id=tenant_id,
            )
            return str(rec.id)

    def retrieve_relevant_guidance(
        self,
        *,
        query_text: str,
        universe_id: str | None = None,
        tenant_id: str = "tenant_owner",
        limit: int = 16,
    ) -> dict[str, Any]:
        """Retrieves ranked studio experience strictly partitioned by epistemic category with zero cross-project bleed."""
        q_tags = set(extract_learning_tags(query_text))
        user_prefs: list[dict[str, Any]] = []
        verified_facts: list[dict[str, Any]] = []
        approved_canon: list[dict[str, Any]] = []
        production_exp: list[dict[str, Any]] = []
        ai_hypotheses: list[dict[str, Any]] = []
        defect_warnings: list[str] = []
        effective_corrections: dict[str, str] = {}
        blocked_cross_project_count = 0

        with session_scope(self.settings) as session:
            rows = WorldAndLearningRepository(session).list_learning_memories(
                tenant_id=tenant_id, universe_id=None, limit=150
            )
            scored: list[tuple[float, Any]] = []
            for r in rows:
                if r.epistemic_category in PROJECT_SCOPED_CATEGORIES:
                    if not universe_id or r.universe_id != universe_id:
                        blocked_cross_project_count += 1
                        continue
                if (r.payload_json or {}).get("project_specific") and r.universe_id and r.universe_id != universe_id:
                    blocked_cross_project_count += 1
                    continue

                r_tags = set(r.context_tags_json or [])
                overlap = len(q_tags & r_tags) / max(1, len(q_tags)) if q_tags else 0.1
                uni_bonus = 0.55 if (universe_id and r.universe_id == universe_id) else 0.0
                rank_score = round(float(r.authority_weight) * (0.35 + overlap + uni_bonus), 4)
                scored.append((rank_score, r))

            scored.sort(key=lambda x: x[0], reverse=True)
            for rank_score, r in scored[:limit]:
                r.applied_count = int(r.applied_count or 0) + 1
                entry = {
                    "id": r.id, "memory_type": r.memory_type, "epistemic_category": r.epistemic_category,
                    "lesson_summary": r.lesson_summary, "authority_weight": r.authority_weight,
                    "relevance_score": rank_score, "universe_id": r.universe_id,
                    "model_id": r.model_id, "payload": r.payload_json or {},
                }
                cat = r.epistemic_category
                if cat == KnowledgeEpistemicCategory.USER_PREFERENCE.value:
                    user_prefs.append(entry)
                elif cat == KnowledgeEpistemicCategory.VERIFIED_FACT.value:
                    verified_facts.append(entry)
                elif cat in (KnowledgeEpistemicCategory.APPROVED_CANON.value, KnowledgeEpistemicCategory.PROJECT_FACT.value):
                    approved_canon.append(entry)
                elif cat == KnowledgeEpistemicCategory.PRODUCTION_EXPERIENCE.value:
                    production_exp.append(entry)
                    if r.memory_type == "rejected_shot":
                        defect_warnings.append(r.lesson_summary)
                    elif r.memory_type == "correction_effectiveness" and (r.payload_json or {}).get("effective"):
                        dc = str((r.payload_json or {}).get("defect_category", ""))
                        ca = str((r.payload_json or {}).get("correction_action", ""))
                        if dc and ca and dc not in effective_corrections:
                            effective_corrections[dc] = ca
                else:
                    ai_hypotheses.append(entry)

        merged_facts = verified_facts + approved_canon + production_exp
        return {
            "user_preferences": user_prefs,
            "verified_facts": verified_facts,
            "approved_canon": approved_canon,
            "production_experience": production_exp,
            "project_facts": merged_facts,
            "ai_hypotheses": ai_hypotheses,
            "ai_assumptions": ai_hypotheses,
            "defect_warnings": defect_warnings[:8],
            "effective_corrections_by_defect": effective_corrections,
            "blocked_cross_project_count": blocked_cross_project_count,
            "total_retrieved": len(user_prefs) + len(merged_facts) + len(ai_hypotheses),
        }

    def measure_learning_improvement(self, tenant_id: str = "tenant_owner") -> dict[str, Any]:
        """Measures whether retrieved experience improves shot approval rate, quality scores, and defect recovery."""
        with session_scope(self.settings) as session:
            rows = WorldAndLearningRepository(session).list_learning_memories(tenant_id=tenant_id, limit=300)
            guided_scores: list[float] = []
            unguided_scores: list[float] = []
            g_ok = g_tot = u_ok = u_tot = eff_fix = tot_fix = 0
            for r in rows:
                p = r.payload_json or {}
                if r.memory_type in ("successful_shot", "rejected_shot"):
                    sc = float(p.get("quality_score", 0.0))
                    ok = bool(p.get("approved", r.memory_type == "successful_shot"))
                    if p.get("guidance_was_applied"):
                        guided_scores.append(sc)
                        g_tot += 1
                        g_ok += int(ok)
                    else:
                        unguided_scores.append(sc)
                        u_tot += 1
                        u_ok += int(ok)
                elif r.memory_type == "correction_effectiveness":
                    tot_fix += 1
                    eff_fix += int(bool(p.get("effective")))
            avg_g = round(sum(guided_scores) / len(guided_scores), 4) if guided_scores else 0.0
            avg_u = round(sum(unguided_scores) / len(unguided_scores), 4) if unguided_scores else 0.0
            return {
                "guided_shot_count": g_tot,
                "unguided_shot_count": u_tot,
                "guided_approval_rate": round(g_ok / max(1, g_tot), 4) if g_tot else None,
                "unguided_approval_rate": round(u_ok / max(1, u_tot), 4) if u_tot else None,
                "mean_guided_quality_score": avg_g,
                "mean_unguided_quality_score": avg_u,
                "measured_quality_delta": round(avg_g - avg_u, 4) if (guided_scores and unguided_scores) else 0.0,
                "correction_effectiveness_rate": round(eff_fix / max(1, tot_fix), 4) if tot_fix else None,
                "total_memories_stored": len(rows),
            }


