"""
Retrieval eval — hit@3 + false positives for near-duplicate detection.
CI uses mock embeddings (deterministic, $0 / offline).
Real Ollama report: python -m tests.evals.run_retrieval_real
"""

from __future__ import annotations

import pytest

from app.rag.embeddings import mock_embed


pytestmark = pytest.mark.eval

# Cosine above this → treated as "flagged as duplicate" on pure negatives.
DUP_SIM_THRESHOLD = 0.72


def _cosine(a: list[float], b: list[float]) -> float:
    return sum(x * y for x, y in zip(a, b))


# ≥15 cases: paraphrase | cross_lingual | same_domain_negative
RETRIEVAL_FIXTURES = [
    # ----- paraphrase (EN↔EN rewordings) -----
    {
        "case_type": "paraphrase",
        "query": {
            "id": "q-solar",
            "title": "Solar panel cleaning drone",
            "description": "Autonomous drone cleans utility-scale solar farms using water and brushes.",
        },
        "corpus": [
            {
                "id": "solar-dup-1",
                "title": "Solar farm cleaning drone",
                "description": "Autonomous drone cleans utility-scale solar farms using water and brushes.",
            },
            {
                "id": "solar-dup-2",
                "title": "Drone for solar panel cleaning",
                "description": "A drone that cleans solar panels on utility-scale farms with brushes and water.",
            },
            {
                "id": "solar-noise-agri",
                "title": "Agricultural crop spraying drone",
                "description": "Drone sprays pesticides over crop fields with GPS waypoints.",
            },
            {
                "id": "noise-hr",
                "title": "HR chatbot for onboarding",
                "description": "Internal chatbot answers employee onboarding questions in German.",
            },
        ],
        "relevant_ids": {"solar-dup-1", "solar-dup-2"},
        "hard_negative_ids": {"solar-noise-agri"},
    },
    {
        "case_type": "paraphrase",
        "query": {
            "id": "q-invoice",
            "title": "Invoice OCR automation",
            "description": "Extract line items from supplier PDFs into SAP using OCR and validation rules.",
        },
        "corpus": [
            {
                "id": "inv-1",
                "title": "Supplier invoice OCR to SAP",
                "description": "Extract line items from supplier PDFs into SAP using OCR and validation rules.",
            },
            {
                "id": "inv-2",
                "title": "PDF invoice capture for ERP",
                "description": "OCR pipeline reads supplier invoice PDFs and posts validated lines into SAP.",
            },
            {
                "id": "inv-noise-contract",
                "title": "Contract clause extractor",
                "description": "NLP extracts liability clauses from legal PDF contracts into a database.",
            },
            {
                "id": "noise-cafeteria",
                "title": "Cafeteria menu app",
                "description": "Mobile app shows daily canteen menus across campuses.",
            },
        ],
        "relevant_ids": {"inv-1", "inv-2"},
        "hard_negative_ids": {"inv-noise-contract"},
    },
    {
        "case_type": "paraphrase",
        "query": {
            "id": "q-parking",
            "title": "Smart parking spot finder",
            "description": "App shows free parking spaces in real time using IoT sensors in city garages.",
        },
        "corpus": [
            {
                "id": "park-1",
                "title": "Real-time garage vacancy app",
                "description": "Mobile app displays available parking spots via IoT sensors in urban garages.",
            },
            {
                "id": "park-2",
                "title": "IoT parking availability finder",
                "description": "Find empty parking spaces in city garages using live IoT sensor feeds.",
            },
            {
                "id": "park-noise-toll",
                "title": "Highway toll payment app",
                "description": "App pays motorway tolls automatically via license-plate recognition.",
            },
        ],
        "relevant_ids": {"park-1", "park-2"},
        "hard_negative_ids": {"park-noise-toll"},
    },
    {
        "case_type": "paraphrase",
        "query": {
            "id": "q-shift",
            "title": "Nurse shift swap marketplace",
            "description": "Hospital nurses trade open shifts through a verified internal marketplace.",
        },
        "corpus": [
            {
                "id": "shift-1",
                "title": "Internal nurse shift exchange",
                "description": "Verified marketplace where hospital nurses swap open shifts with colleagues.",
            },
            {
                "id": "shift-2",
                "title": "Healthcare roster swap platform",
                "description": "Nurses trade open hospital shifts via an internal verified marketplace.",
            },
            {
                "id": "shift-noise-recruit",
                "title": "Nurse recruitment job board",
                "description": "Job board matching hospitals with new graduate nurses for permanent hires.",
            },
        ],
        "relevant_ids": {"shift-1", "shift-2"},
        "hard_negative_ids": {"shift-noise-recruit"},
    },
    {
        "case_type": "paraphrase",
        "query": {
            "id": "q-waste",
            "title": "Office food waste tracker",
            "description": "Sensors weigh cafeteria leftovers and report weekly waste KPIs to facility managers.",
        },
        "corpus": [
            {
                "id": "waste-1",
                "title": "Cafeteria leftover weighing sensors",
                "description": "Sensors measure leftover food weight and send weekly waste KPIs to facility managers.",
            },
            {
                "id": "waste-2",
                "title": "Facility food-waste KPI dashboard",
                "description": "Track office cafeteria leftovers with sensors and weekly waste reports for managers.",
            },
            {
                "id": "waste-noise-recycle",
                "title": "Paper recycling bin fill alerts",
                "description": "IoT lids alert janitors when paper recycling bins are full on each floor.",
            },
        ],
        "relevant_ids": {"waste-1", "waste-2"},
        "hard_negative_ids": {"waste-noise-recycle"},
    },
    {
        "case_type": "paraphrase",
        "query": {
            "id": "q-meeting",
            "title": "Meeting room air-quality booking",
            "description": "Book meeting rooms ranked by CO2 and particulate readings from wall sensors.",
        },
        "corpus": [
            {
                "id": "meet-1",
                "title": "CO2-aware conference room booking",
                "description": "Reserve meeting rooms ordered by CO2 and particulate sensor readings.",
            },
            {
                "id": "meet-2",
                "title": "Air-quality ranked room scheduler",
                "description": "Wall sensors feed CO2 data so employees book healthier meeting rooms first.",
            },
            {
                "id": "meet-noise-hvac",
                "title": "HVAC energy optimizer for campuses",
                "description": "ML reduces HVAC energy use across office campuses without room booking.",
            },
        ],
        "relevant_ids": {"meet-1", "meet-2"},
        "hard_negative_ids": {"meet-noise-hvac"},
    },
    # ----- cross_lingual (same idea DE ↔ EN) -----
    {
        "case_type": "cross_lingual",
        "query": {
            "id": "q-solar-de",
            "title": "Drohne zur Solarreinigung",
            "description": "Autonome Drohne reinigt große Solarparks mit Wasser und Bürsten.",
        },
        "corpus": [
            {
                "id": "solar-en-1",
                "title": "Solar panel cleaning drone",
                "description": "Autonomous drone cleans utility-scale solar farms using water and brushes.",
            },
            {
                "id": "solar-en-2",
                "title": "Drone that washes solar arrays",
                "description": "Robot drone washes large solar farms automatically with water and brushes.",
            },
            {
                "id": "solar-de-noise",
                "title": "Drohnenlieferung für Medikamente",
                "description": "Drohne liefert Notfallmedikamente zwischen Kliniken in ländlichen Regionen.",
            },
            {
                "id": "noise-payroll",
                "title": "Payroll tax calculator",
                "description": "Calculates German payroll taxes for part-time contracts.",
            },
        ],
        "relevant_ids": {"solar-en-1", "solar-en-2"},
        "hard_negative_ids": {"solar-de-noise"},
    },
    {
        "case_type": "cross_lingual",
        "query": {
            "id": "q-invoice-de",
            "title": "Rechnungs-OCR Automatisierung",
            "description": "Extrahiert Positionen aus Lieferanten-PDFs nach SAP mit OCR und Prüfregeln.",
        },
        "corpus": [
            {
                "id": "inv-en-1",
                "title": "Invoice OCR automation",
                "description": "Extract line items from supplier PDFs into SAP using OCR and validation rules.",
            },
            {
                "id": "inv-en-2",
                "title": "Supplier PDF to SAP capture",
                "description": "OCR reads supplier invoices and posts validated line items into SAP.",
            },
            {
                "id": "inv-de-noise",
                "title": "Reisekostenbeleg Scanner",
                "description": "App scannt Mitarbeiter-Reisebelege und bucht Spesen in das ERP.",
            },
        ],
        "relevant_ids": {"inv-en-1", "inv-en-2"},
        "hard_negative_ids": {"inv-de-noise"},
    },
    {
        "case_type": "cross_lingual",
        "query": {
            "id": "q-park-en",
            "title": "Smart parking spot finder",
            "description": "App shows free parking spaces in real time using IoT sensors in city garages.",
        },
        "corpus": [
            {
                "id": "park-de-1",
                "title": "Smarte Parkplatzsuche",
                "description": "App zeigt freie Parkplätze in Echtzeit über IoT-Sensoren in Stadtgaragen.",
            },
            {
                "id": "park-de-2",
                "title": "Echtzeit-Parkplatzfinder",
                "description": "IoT-Sensoren melden freie Stellplätze in städtischen Parkhäusern an die App.",
            },
            {
                "id": "park-de-noise",
                "title": "Fahrradverleih in der Innenstadt",
                "description": "App findet freie Leihfahrräder an Stationen in der Innenstadt.",
            },
        ],
        "relevant_ids": {"park-de-1", "park-de-2"},
        "hard_negative_ids": {"park-de-noise"},
    },
    {
        "case_type": "cross_lingual",
        "query": {
            "id": "q-shift-de",
            "title": "Marktplatz für Schichttausch Pflege",
            "description": "Krankenhauspflegekräfte tauschen offene Schichten über einen internen Marktplatz.",
        },
        "corpus": [
            {
                "id": "shift-en-1",
                "title": "Nurse shift swap marketplace",
                "description": "Hospital nurses trade open shifts through a verified internal marketplace.",
            },
            {
                "id": "shift-en-2",
                "title": "Internal nursing roster exchange",
                "description": "Nurses swap open hospital shifts via a verified internal marketplace.",
            },
            {
                "id": "shift-de-noise",
                "title": "Arzttermin-Buchungsportal",
                "description": "Patienten buchen Facharzttermine online in regionalen Kliniken.",
            },
        ],
        "relevant_ids": {"shift-en-1", "shift-en-2"},
        "hard_negative_ids": {"shift-de-noise"},
    },
    {
        "case_type": "cross_lingual",
        "query": {
            "id": "q-waste-en",
            "title": "Office food waste tracker",
            "description": "Sensors weigh cafeteria leftovers and report weekly waste KPIs to facility managers.",
        },
        "corpus": [
            {
                "id": "waste-de-1",
                "title": "Kantinen-Lebensmittelverschwendung Tracker",
                "description": "Sensoren wiegen Kantinenreste und melden wöchentliche Abfall-KPIs an Facility Manager.",
            },
            {
                "id": "waste-de-2",
                "title": "Essensabfall-KPI für Bürokantinen",
                "description": "Wöchentliche KPIs zu Kantinenresten per Sensorwaage für Facility Manager.",
            },
            {
                "id": "waste-de-noise",
                "title": "Energieverbrauch Monitor Büro",
                "description": "Dashboard zeigt Stromverbrauch pro Etage für Facility Manager.",
            },
        ],
        "relevant_ids": {"waste-de-1", "waste-de-2"},
        "hard_negative_ids": {"waste-de-noise"},
    },
    # ----- same_domain_negative (same field, different idea — must NOT look like duplicates) -----
    {
        "case_type": "same_domain_negative",
        "query": {
            "id": "q-neg-drone-inspect",
            "title": "Wind turbine inspection drone",
            "description": "Drone photographs wind turbine blades and flags cracks with computer vision.",
        },
        "corpus": [
            {
                "id": "neg-drone-spray",
                "title": "Agricultural crop spraying drone",
                "description": "Drone sprays pesticides over crop fields with GPS waypoints.",
            },
            {
                "id": "neg-drone-delivery",
                "title": "Hospital medicine delivery drone",
                "description": "Drone delivers emergency medicines between rural clinics.",
            },
            {
                "id": "neg-drone-map",
                "title": "Construction site mapping drone",
                "description": "Drone builds 3D maps of construction sites for progress tracking.",
            },
        ],
        "relevant_ids": set(),
        "hard_negative_ids": {
            "neg-drone-spray",
            "neg-drone-delivery",
            "neg-drone-map",
        },
    },
    {
        "case_type": "same_domain_negative",
        "query": {
            "id": "q-neg-ap-ocr",
            "title": "Invoice OCR automation",
            "description": "Extract line items from supplier PDFs into SAP using OCR and validation rules.",
        },
        "corpus": [
            {
                "id": "neg-receipt-travel",
                "title": "Travel expense receipt scanner",
                "description": "Employees photograph travel receipts; app books expenses into ERP.",
            },
            {
                "id": "neg-contract-nlp",
                "title": "Legal contract clause extractor",
                "description": "NLP pulls liability clauses from PDF contracts into a clause database.",
            },
            {
                "id": "neg-id-kyc",
                "title": "ID card OCR for KYC",
                "description": "OCR reads passport and ID card fields for banking KYC onboarding.",
            },
        ],
        "relevant_ids": set(),
        "hard_negative_ids": {
            "neg-receipt-travel",
            "neg-contract-nlp",
            "neg-id-kyc",
        },
    },
    {
        "case_type": "same_domain_negative",
        "query": {
            "id": "q-neg-park-find",
            "title": "Smart parking spot finder",
            "description": "App shows free parking spaces in real time using IoT sensors in city garages.",
        },
        "corpus": [
            {
                "id": "neg-ev-charge",
                "title": "EV charging station locator",
                "description": "App finds available electric-vehicle chargers with live occupancy.",
            },
            {
                "id": "neg-bike-share",
                "title": "City bike-share availability",
                "description": "Shows free rental bikes at downtown docking stations in real time.",
            },
            {
                "id": "neg-toll-pay",
                "title": "Highway toll auto-pay",
                "description": "Pays motorway tolls via license-plate recognition without stopping.",
            },
        ],
        "relevant_ids": set(),
        "hard_negative_ids": {
            "neg-ev-charge",
            "neg-bike-share",
            "neg-toll-pay",
        },
    },
    {
        "case_type": "same_domain_negative",
        "query": {
            "id": "q-neg-nurse-swap",
            "title": "Nurse shift swap marketplace",
            "description": "Hospital nurses trade open shifts through a verified internal marketplace.",
        },
        "corpus": [
            {
                "id": "neg-nurse-jobs",
                "title": "Nurse recruitment job board",
                "description": "Job board matching hospitals with graduate nurses for permanent roles.",
            },
            {
                "id": "neg-doctor-appt",
                "title": "Specialist appointment booking",
                "description": "Patients book specialist clinic appointments online by region.",
            },
            {
                "id": "neg-bed-mgmt",
                "title": "Hospital bed occupancy board",
                "description": "Live board of free inpatient beds across hospital wards.",
            },
        ],
        "relevant_ids": set(),
        "hard_negative_ids": {
            "neg-nurse-jobs",
            "neg-doctor-appt",
            "neg-bed-mgmt",
        },
    },
    {
        "case_type": "same_domain_negative",
        "query": {
            "id": "q-neg-food-waste",
            "title": "Office food waste tracker",
            "description": "Sensors weigh cafeteria leftovers and report weekly waste KPIs to facility managers.",
        },
        "corpus": [
            {
                "id": "neg-energy-dash",
                "title": "Office energy consumption dashboard",
                "description": "Dashboard shows electricity use per floor for facility managers.",
            },
            {
                "id": "neg-paper-bin",
                "title": "Paper recycling bin fill alerts",
                "description": "IoT lids alert janitors when paper recycling bins are full.",
            },
            {
                "id": "neg-water-leak",
                "title": "Restroom water leak detectors",
                "description": "Sensors detect restroom leaks and page facility managers.",
            },
        ],
        "relevant_ids": set(),
        "hard_negative_ids": {
            "neg-energy-dash",
            "neg-paper-bin",
            "neg-water-leak",
        },
    },
]


def _score_case(case: dict, embed_fn) -> list[tuple[str, float]]:
    q = case["query"]
    q_emb = embed_fn(f"{q['title']}\n\n{q['description']}")
    scored = []
    for doc in case["corpus"]:
        d_emb = embed_fn(f"{doc['title']}\n\n{doc['description']}")
        scored.append((doc["id"], _cosine(q_emb, d_emb)))
    scored.sort(key=lambda x: x[1], reverse=True)
    return scored


def hit_rate_at_k(
    fixtures: list[dict],
    k: int = 3,
    *,
    embed_fn=mock_embed,
    case_types: set[str] | None = None,
) -> float:
    """Among cases with relevant_ids (optionally filtered by type), fraction with ≥1 hit in top-k."""
    eligible = [
        c
        for c in fixtures
        if c.get("relevant_ids")
        and (case_types is None or c["case_type"] in case_types)
    ]
    if not eligible:
        return 0.0
    hits = 0
    for case in eligible:
        top = {doc_id for doc_id, _ in _score_case(case, embed_fn)[:k]}
        if top & case["relevant_ids"]:
            hits += 1
    return hits / len(eligible)


def is_false_positive(
    scored: list[tuple[str, float]],
    *,
    relevant_ids: set[str],
    hard_negative_ids: set[str],
    threshold: float = DUP_SIM_THRESHOLD,
) -> bool:
    """
    Mixed corpus: FP if any hard_negative outranks the best relevant
    (same-domain distractor preferred over a true near-duplicate).
    Pure negatives: FP if top-1 is a hard_negative with sim ≥ threshold
    (would be flagged as a duplicate incorrectly).
    """
    if not hard_negative_ids:
        return False
    if relevant_ids:
        best_rel = max(
            (sim for doc_id, sim in scored if doc_id in relevant_ids),
            default=None,
        )
        if best_rel is None:
            return False
        return any(
            sim > best_rel for doc_id, sim in scored if doc_id in hard_negative_ids
        )
    if not scored:
        return False
    top_id, top_sim = scored[0]
    return top_id in hard_negative_ids and top_sim >= threshold


def false_positive_rate_at_k(
    fixtures: list[dict],
    k: int = 3,
    *,
    embed_fn=mock_embed,
    threshold: float = DUP_SIM_THRESHOLD,
) -> float:
    """Fraction of cases with hard_negatives that trigger is_false_positive."""
    eligible = [c for c in fixtures if c.get("hard_negative_ids")]
    if not eligible:
        return 0.0
    fps = 0
    for case in eligible:
        scored = _score_case(case, embed_fn)
        if is_false_positive(
            scored,
            relevant_ids=set(case.get("relevant_ids") or []),
            hard_negative_ids=set(case["hard_negative_ids"]),
            threshold=threshold,
        ):
            fps += 1
    return fps / len(eligible)


def fixture_type_counts(fixtures: list[dict] | None = None) -> dict[str, int]:
    fixtures = fixtures or RETRIEVAL_FIXTURES
    counts: dict[str, int] = {}
    for case in fixtures:
        counts[case["case_type"]] = counts.get(case["case_type"], 0) + 1
    return counts


def test_retrieval_hit_rate_at_3():
    # CI / mock: token-overlap embeddings only reliably hit English paraphrases.
    rate = hit_rate_at_k(
        RETRIEVAL_FIXTURES,
        k=3,
        case_types={"paraphrase"},
    )
    assert rate >= 1.0, f"hit_rate@3(paraphrase/mock)={rate} expected 1.0"


def test_retrieval_schema_fixture_ids_unique():
    assert len(RETRIEVAL_FIXTURES) >= 15
    counts = fixture_type_counts()
    assert counts.get("paraphrase", 0) >= 5
    assert counts.get("cross_lingual", 0) >= 5
    assert counts.get("same_domain_negative", 0) >= 5
    for case in RETRIEVAL_FIXTURES:
        ids = [case["query"]["id"]] + [d["id"] for d in case["corpus"]]
        assert len(ids) == len(set(ids))
        assert case["case_type"] in {
            "paraphrase",
            "cross_lingual",
            "same_domain_negative",
        }
        assert "hard_negative_ids" in case
        assert "relevant_ids" in case
