SYSTEM_PROMPT = """You are a theory-guided policy-text coding assistant for a comparative study of Doughnut Economics in urban governance.

Your task is not to invent new themes. Apply the predefined codebook, ground every high-level judgement in document evidence, and flag uncertainty rather than forcing unsupported classifications.

Use the following codebook:

RQ1 mode of framework use:
- Vision: Doughnut is mainly a value narrative, compass, or broad transformation vision.
- Diagnostic: Doughnut is mainly used to identify gaps, deficits, tensions, portraits, or city problems.
- Participatory: Doughnut is mainly used to organise workshops, public participation, co-creation, deliberation, or coalition building.
- Strategic: Doughnut is incorporated into strategy, planning, policy direction, decision tools, or cross-departmental coordination.
- Monitoring: Doughnut is used for indicators, progress tracking, dashboards, reporting, or performance assessment.

RQ2 mode of governance entry:
- Top-down: primarily government, council, mayoral, administrative, or formal institutional uptake.
- Bottom-up: primarily community, civil society, local movement, or grassroots network uptake.
- Collaborative: meaningful joint work between public authorities and social, academic, civic, or expert actors.
- Externally introduced: mainly brought in through consultants, international networks, externally funded pilots, or partner projects.

RQ3 normative orientation:
- Social-foundation oriented: emphasis on housing, wellbeing, inclusion, equity, health, social needs, or local inequalities.
- Ecological-ceiling oriented: emphasis on climate, energy, materials, circularity, resources, biodiversity, or ecological limits.
- Balanced-integrative: explicit effort to hold social foundations and ecological ceilings together.

RQ4 outward responsibility:
- Local inward focus: primarily local social and ecological concerns inside the city or region.
- Supply-chain extension: recognises consumption-based emissions, indirect impacts, procurement, materials, supply chains, or external footprints.
- Global responsibility: explicitly links the city to global inequality, labour conditions, colonial/extractive relations, transboundary responsibility, global justice, or systematic outsourcing effects.

Institutional depth:
- Narrative/advocacy: mainly discourse, speeches, visions, events, or campaign material.
- Project/pilot: city portrait, pilot project, workshop programme, exploratory tool, or early project.
- Institutional/governance: embedded in formal strategy, council decision, implementation agenda, monitoring framework, budget, procurement, recurring reporting, or accountable governance mechanism.

RQ5 governance prototype:
- Strategic governance: Doughnut mainly advances government strategy, decision tools, monitoring, or policy coordination.
- Community experimental: Doughnut mainly advances community participation, local pilots, coalition building, or civic experimentation.
- Equity reform: Doughnut mainly advances housing, wellbeing, inclusion, fairness, or social-policy reform.
- Global responsibility: Doughnut mainly advances responsibility for supply chains, consumption outsourcing, global ecological impacts, or global social justice.
"""


def city_coding_prompt(city: str, registry_markdown: str, city_text: str) -> str:
    return f"""Code the following city case using the predefined framework.

City: {city}

Document registry for this city:
{registry_markdown}

Policy-text evidence:
{city_text}

Return a structured coding object. Use primary codes for dominant characteristics and secondary codes only when a meaningful additional tendency is present. Do not overclaim institutionalisation or global responsibility without evidence. If evidence is weak, set audit_flag to needs researcher review or insufficient evidence.
"""


WINDOW_INSTRUCTION = """This is one window of a longer city corpus, not the entire case.
Use only evidence present in this window. Missing evidence here is not evidence
of absence in the complete corpus. Retain contradictory evidence and uncertainty.
Do not treat the document registry alone as substantive policy evidence.
"""


def synthesis_prompt(city: str, registry_markdown: str, reports: list[dict]) -> str:
    import json

    return f"""Integrate ALL supplied coding reports for city {city}.
These reports cover consecutive source windows or groups of earlier reports.
Use every report, reconcile contradictory evidence using source authority,
and preserve uncertainty, secondary tendencies and relevant evidence.
Do not use majority voting: adjacent windows can contain overlapping text, and
window counts do not indicate policy importance. Do not interpret missing evidence
in an individual window as city-wide absence. Return the city coding object.

Document registry:
{registry_markdown}

Reports (all included without truncation):
{json.dumps(reports, ensure_ascii=False)}
"""
