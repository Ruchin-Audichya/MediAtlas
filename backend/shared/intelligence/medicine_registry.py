from __future__ import annotations

from dataclasses import dataclass
from difflib import SequenceMatcher

from shared.models.medicine import MEDICINE_CATALOG, SUBSTITUTE_GROUPS, MedicineProfile
from shared.schemas.medicine import MedicineResolveResponse, MedicineSearchResult


def normalize_text(value: str) -> str:
    return "".join(ch for ch in value.lower().strip() if ch.isalnum())


ALIASES: dict[str, tuple[str, ...]] = {
    "Dolo650": ("dolo", "dolo 650", "dolo-650", "dol650", "dollo", "doloo", "fever tablet"),
    "Paracetamol": ("para", "pcm", "paracetemol", "paracitamol", "acetaminophen", "tylenol"),
    "Crocin": ("crocin advance", "crocin650", "crocin 650"),
    "Calpol": ("calpol 650", "calpol650"),
    "Pacimol": ("pacimol 500", "pacimol650"),
    "Cough Syrup": ("cough syrup", "coughsirup", "cough medicine", "khansi syrup"),
    "Vitamin C": ("vit c", "vitamin-c", "ascorbic acid", "immunity tablet"),
    "ORS": ("oral rehydration", "ors powder", "rehydration salts", "loose motion sachet"),
    "Electral": ("electrol", "electral powder", "electral ors"),
    "Cold Medicine": ("cold", "cold tablet", "cold medicine", "sardi tablet"),
    "Azithral 500": ("azithral", "azithromycin", "azithro", "zithromax"),
    "Azee 500": ("azee", "azee500", "azee 500"),
    "Augmentin 625": ("augmentin", "amoxicillin clavulanate", "amoxicillin clavulanic acid"),
    "Benadryl": ("benedryl", "benadrel", "diphenhydramine"),
    "Allegra 120": ("allegra", "fexofenadine"),
    "Cetirizine": ("cetrizine", "cetrazine", "zyrtec", "allergy tablet"),
    "Cetzine": ("cetzine", "cetzin", "okacet", "alerid"),
    "Montek LC": ("monteklc", "montek lc", "montek-lc", "montair lc"),
    "Pantocid DSR": ("pantocid", "pantocid dsr", "pantoprazole domperidone"),
    "Pan 40": ("pan40", "pan 40", "pantop", "pantoprazole"),
    "Omez": ("omez", "omep", "omeprazole", "acidity medicine", "gas tablet"),
    "Digene": ("digene gel", "antacid", "acidity syrup"),
    "Rantac": ("rantac", "ranitidine"),
    "Aciloc": ("aciloc", "acilok"),
    "Metformin 500": ("metformin", "glucophage", "sugar tablet"),
    "Glycomet GP": ("glycomet gp", "glycomet-gp", "glycometgp"),
    "Volini Gel": ("volini", "pain gel", "sprain gel"),
    "Moov": ("move", "moov cream", "pain balm"),
    "Combiflam": ("combiflam", "ibuprofen paracetamol", "pain tablet", "body pain"),
    "Telma 40": ("telma", "telmisartan", "bp tablet"),
    "Telma AM": ("telma am", "telma-am", "telmaam"),
    "Amlong 5": ("amlong", "amlodipine"),
    "Thyronorm 50": ("thyronorm", "thyroxine"),
    "Eltroxin 50": ("eltroxin", "levothyroxine"),
    "Atorva 10": ("atorva", "atorvastatin", "lipitor"),
    "Ecosprin 75": ("ecosprin", "aspirin"),
    "Shelcal 500": ("shelcal", "calcium tablet"),
    "Zincovit": ("zincovit", "multivitamin"),
    "Becosules": ("becosule", "becosules", "b complex"),
    "Sinarest": ("sinarest", "sinus cold tablet"),
    "Cofsils": ("cofsil", "cofsils", "lozenges"),
}


SYMPTOM_TO_MEDICINES: dict[str, tuple[str, ...]] = {
    "fever": ("Dolo650", "Crocin", "Paracetamol", "Calpol", "Pacimol"),
    "viralfever": ("Dolo650", "Paracetamol", "Crocin", "ORS"),
    "cold": ("Cough Syrup", "Vitamin C", "Cold Medicine", "Sinarest", "Cetirizine"),
    "cough": ("Cough Syrup", "Benadryl", "Ascoril LS", "Cofsils"),
    "headache": ("Paracetamol", "Dolo650", "Crocin", "Combiflam"),
    "pain": ("Combiflam", "Volini Gel", "Moov", "Paracetamol"),
    "bodypain": ("Combiflam", "Dolo650", "Volini Gel", "Moov"),
    "acidity": ("Omez", "Pan 40", "Pantocid DSR", "Digene", "Rantac", "Aciloc"),
    "gas": ("Digene", "Omez", "Pan 40", "Pantocid DSR"),
    "diabetes": ("Metformin 500", "Glycomet GP"),
    "sugar": ("Metformin 500", "Glycomet GP"),
    "dehydration": ("ORS", "Electral"),
    "diarrhea": ("ORS", "Electral", "Pantocid DSR"),
    "allergy": ("Allegra 120", "Cetirizine", "Cetzine", "Montek LC"),
    "bloodpressure": ("Telma 40", "Telma AM", "Amlong 5"),
    "thyroid": ("Thyronorm 50", "Eltroxin 50"),
}


CATEGORY_SYNONYMS: dict[str, tuple[str, ...]] = {
    "fever": ("fever", "temperature", "viral"),
    "cough_cold": ("cold", "cough", "sardi", "khansi", "respiratory"),
    "gastro": ("acidity", "gas", "stomach", "vomiting", "loosemotion", "digestion"),
    "diabetes": ("diabetes", "sugar", "glucose"),
    "pain_relief": ("pain", "bodyache", "sprain", "musclepain"),
    "hydration": ("dehydration", "ors", "electrolyte", "diarrhea"),
    "allergy": ("allergy", "sneezing", "itching"),
    "cardio": ("bp", "bloodpressure", "heart", "cholesterol"),
    "thyroid": ("thyroid", "tsh"),
    "antibiotic": ("infection", "antibiotic"),
    "supplement": ("vitamin", "supplement", "immunity", "calcium"),
}


SEMANTIC_QUERY_MAP: dict[str, tuple[str, ...]] = {
    "high temperature": ("fever",),
    "body ache": ("pain", "fever"),
    "stomach burning": ("acidity",),
    "gas problem": ("acidity", "gas"),
    "loose motion": ("dehydration", "diarrhea"),
    "runny nose": ("cold",),
    "blocked nose": ("cold",),
    "sore throat": ("cough", "cold"),
    "blood sugar": ("diabetes",),
    "high bp": ("bloodpressure",),
}


def _build_generic_to_brands() -> dict[str, tuple[str, ...]]:
    grouped: dict[str, list[str]] = {}
    for profile in MEDICINE_CATALOG:
        grouped.setdefault(profile.active_ingredient, []).append(profile.name)
    return {generic: tuple(names) for generic, names in grouped.items()}


GENERIC_TO_BRANDS = _build_generic_to_brands()
BRAND_TO_GENERIC = {profile.name: profile.active_ingredient for profile in MEDICINE_CATALOG}
CATEGORY_TO_MEDICINES = {
    category: tuple(profile.name for profile in MEDICINE_CATALOG if profile.category == category)
    for category in {profile.category for profile in MEDICINE_CATALOG}
}
MANUFACTURER_TO_MEDICINES: dict[str, tuple[str, ...]] = {
    manufacturer: tuple(
        profile.name for profile in MEDICINE_CATALOG if manufacturer in profile.manufacturers
    )
    for manufacturer in sorted({item for profile in MEDICINE_CATALOG for item in profile.manufacturers})
}


@dataclass(frozen=True)
class MedicineMatch:
    profile: MedicineProfile
    confidence: float
    reason: str


class MedicineRegistry:
    def __init__(self) -> None:
        self.catalog_by_name = {profile.name: profile for profile in MEDICINE_CATALOG}
        self.token_index: dict[str, list[tuple[MedicineProfile, str]]] = {}
        for profile in MEDICINE_CATALOG:
            self._add_token(profile.name, profile, "canonical")
            self._add_token(profile.active_ingredient, profile, "generic")
            self._add_token(profile.category, profile, "category")
            for manufacturer in profile.manufacturers:
                self._add_token(manufacturer, profile, "manufacturer")
            for alias in ALIASES.get(profile.name, ()):
                self._add_token(alias, profile, "alias")

    def resolve(self, query: str, min_confidence: float = 0.62) -> MedicineMatch | None:
        matches = self.search(query, limit=1)
        if not matches or matches[0].confidence < min_confidence:
            return None
        result = matches[0]
        return MedicineMatch(
            profile=self.catalog_by_name[result.canonical_name],
            confidence=result.confidence,
            reason=result.match_reason,
        )

    def canonical_name(self, query: str) -> str:
        match = self.resolve(query)
        return match.profile.name if match else query

    def lookup_key(self, query: str) -> str:
        return normalize_text(self.canonical_name(query))

    def search(self, query: str, limit: int = 10) -> list[MedicineSearchResult]:
        normalized = normalize_text(query)
        if not normalized:
            return []
        candidates: dict[str, tuple[MedicineProfile, float, str]] = {}
        semantic_terms = self._semantic_terms(query)

        for symptom, medicine_names in SYMPTOM_TO_MEDICINES.items():
            score = max(self._score(normalized, symptom), self._semantic_score(semantic_terms, symptom))
            if normalized in symptom or symptom in normalized:
                score = max(score, 0.92)
            if score >= 0.70:
                for position, name in enumerate(medicine_names):
                    # Curated symptom lists are ordered by clinical priority.
                    # Preserve that order with a small positional decay so the
                    # first-line medicine ranks above secondary options on ties.
                    priority = self._priority_decay(position)
                    self._add_candidate(
                        candidates, self.catalog_by_name[name], score * 0.95 * priority, "symptom"
                    )

        for category, synonyms in CATEGORY_SYNONYMS.items():
            score = max(self._score(normalized, normalize_text(term)) for term in synonyms)
            score = max(score, self._semantic_score(semantic_terms, category))
            if normalized in normalize_text(category):
                score = max(score, 0.90)
            if score >= 0.72:
                for name in CATEGORY_TO_MEDICINES.get(category, ()):
                    self._add_candidate(candidates, self.catalog_by_name[name], score * 0.88, "category")

        for token, indexed_profiles in self.token_index.items():
            score = self._score(normalized, token)
            if normalized in token or token in normalized:
                score = max(score, 0.90)
            if score >= 0.58:
                for profile, reason in indexed_profiles:
                    boost = 0.05 if reason in {"canonical", "alias"} else 0.0
                    self._add_candidate(candidates, profile, min(1.0, score + boost), reason)

        results = [
            self._to_result(profile, confidence, reason)
            for profile, confidence, reason in candidates.values()
        ]
        results.sort(key=self._ranking_key, reverse=True)
        return results[:limit]

    def resolve_response(self, query: str, limit: int = 5) -> MedicineResolveResponse:
        matches = self.search(query, limit=limit)
        top = matches[0] if matches else None
        return MedicineResolveResponse(
            query=query,
            normalized_query=normalize_text(query),
            resolved_name=top.canonical_name if top else None,
            confidence=top.confidence if top else 0.0,
            matches=matches,
        )

    def substitutes_for(self, medicine_name: str, limit: int = 6) -> list[str]:
        profile = self.catalog_by_name.get(medicine_name)
        if profile is None:
            resolved = self.resolve(medicine_name)
            profile = resolved.profile if resolved else None
        if profile is None:
            return []
        names: list[str] = []
        for name in SUBSTITUTE_GROUPS.get(profile.name, ()):
            if name in self.catalog_by_name and name not in names:
                names.append(name)
        for name in GENERIC_TO_BRANDS.get(profile.active_ingredient, ()):
            if name != profile.name and name not in names:
                names.append(name)
        for name in CATEGORY_TO_MEDICINES.get(profile.category, ()):
            if name != profile.name and name not in names:
                names.append(name)
        return names[:limit]

    def generic_brands(self, generic: str) -> list[str]:
        normalized = normalize_text(generic)
        for key, names in GENERIC_TO_BRANDS.items():
            if normalize_text(key) == normalized:
                return list(names)
        return []

    def category_medicines(self, category: str) -> list[str]:
        normalized = normalize_text(category)
        for key, names in CATEGORY_TO_MEDICINES.items():
            if normalize_text(key) == normalized:
                return list(names)
        return []

    def manufacturer_medicines(self, manufacturer: str) -> list[str]:
        normalized = normalize_text(manufacturer)
        for key, names in MANUFACTURER_TO_MEDICINES.items():
            if normalize_text(key) == normalized:
                return list(names)
        return []

    def _add_token(self, token: str, profile: MedicineProfile, reason: str) -> None:
        normalized = normalize_text(token)
        bucket = self.token_index.setdefault(normalized, [])
        if (profile, reason) not in bucket:
            bucket.append((profile, reason))

    def _add_candidate(
        self,
        candidates: dict[str, tuple[MedicineProfile, float, str]],
        profile: MedicineProfile,
        confidence: float,
        reason: str,
    ) -> None:
        current = candidates.get(profile.name)
        if current is None or confidence > current[1]:
            candidates[profile.name] = (profile, round(confidence, 4), reason)

    def _to_result(
        self,
        profile: MedicineProfile,
        confidence: float,
        reason: str,
    ) -> MedicineSearchResult:
        symptoms = [
            symptom for symptom, medicines in SYMPTOM_TO_MEDICINES.items() if profile.name in medicines
        ]
        return MedicineSearchResult(
            medicine_id=profile.medicine_id,
            medicine_name=profile.name,
            canonical_name=profile.name,
            active_ingredient=profile.active_ingredient,
            category=profile.category,
            manufacturers=list(profile.manufacturers),
            aliases=list(ALIASES.get(profile.name, ())),
            brands=list(GENERIC_TO_BRANDS.get(profile.active_ingredient, (profile.name,))),
            symptoms=symptoms,
            substitutes=self.substitutes_for(profile.name),
            semantic_tags=sorted(set(symptoms + [profile.category, profile.active_ingredient])),
            confidence=confidence,
            match_reason=reason,
        )

    def _semantic_terms(self, query: str) -> set[str]:
        normalized = normalize_text(query)
        terms: set[str] = set()
        for phrase, mapped_terms in SEMANTIC_QUERY_MAP.items():
            if normalize_text(phrase) in normalized:
                terms.update(mapped_terms)
        for symptom in SYMPTOM_TO_MEDICINES:
            if symptom in normalized:
                terms.add(symptom)
        for category, synonyms in CATEGORY_SYNONYMS.items():
            if any(normalize_text(term) in normalized for term in synonyms):
                terms.add(category)
        return terms

    def _semantic_score(self, terms: set[str], target: str) -> float:
        normalized_target = normalize_text(target)
        if normalized_target in {normalize_text(term) for term in terms}:
            return 0.94
        return 0.0

    def _score(self, left: str, right: str) -> float:
        if left == right:
            return 1.0
        return SequenceMatcher(None, left, right).ratio()

    def _priority_decay(self, position: int) -> float:
        """Small multiplicative decay that keeps curated ordering on ties.

        Position 0 keeps the full score; later positions decay gently so a
        first-line medicine outranks secondary options without suppressing
        genuinely strong lexical matches.
        """
        return max(0.90, 1.0 - position * 0.02)

    def _ranking_key(self, item: MedicineSearchResult) -> tuple[float, float, str]:
        """Deterministic ranking: confidence, then real-world demand, then name.

        Demand weight is a far better clinical tiebreaker than alphabetical
        order. It keeps common first-line medicines (Dolo650, Combiflam) above
        niche options (topical gels) when symptom confidence ties.
        """
        profile = self.catalog_by_name.get(item.canonical_name)
        demand_weight = profile.demand_weight if profile else 0.0
        return (item.confidence, demand_weight, item.medicine_name)


medicine_registry = MedicineRegistry()


def canonical_medicine_name(query: str) -> str:
    return medicine_registry.canonical_name(query)


def medicine_lookup_key(query: str) -> str:
    return medicine_registry.lookup_key(query)
