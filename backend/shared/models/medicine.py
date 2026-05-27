from dataclasses import dataclass


@dataclass(frozen=True)
class MedicineProfile:
    medicine_id: str
    name: str
    active_ingredient: str
    category: str
    base_price: float
    demand_weight: float
    manufacturers: tuple[str, ...]
    outbreak_sensitive: bool = False
    winter_sensitive: bool = False
    festival_sensitive: bool = False
    side_effect_profile: tuple[str, ...] = ()


MEDICINE_CATALOG: tuple[MedicineProfile, ...] = (
    MedicineProfile("med_0001", "Dolo650", "Paracetamol", "fever", 31.5, 1.00, ("Micro Labs",), True, side_effect_profile=("nausea", "rash")),
    MedicineProfile("med_0002", "Paracetamol", "Paracetamol", "fever", 18.0, 0.95, ("Cipla", "Sun Pharma"), True, side_effect_profile=("nausea", "rash")),
    MedicineProfile("med_0003", "Crocin", "Paracetamol", "fever", 22.0, 0.90, ("GSK",), True, side_effect_profile=("nausea", "rash")),
    MedicineProfile("med_0004", "Calpol", "Paracetamol", "fever", 28.0, 0.75, ("GSK",), True, side_effect_profile=("nausea", "rash")),
    MedicineProfile("med_0005", "Azithral 500", "Azithromycin", "antibiotic", 119.0, 0.35, ("Alembic",), side_effect_profile=("diarrhea", "nausea")),
    MedicineProfile("med_0006", "Allegra 120", "Fexofenadine", "allergy", 151.0, 0.42, ("Sanofi",), False, True, side_effect_profile=("drowsiness",)),
    MedicineProfile("med_0007", "Cetirizine", "Cetirizine", "allergy", 18.0, 0.55, ("Cipla", "Torrent"), False, True, side_effect_profile=("drowsiness",)),
    MedicineProfile("med_0008", "Benadryl", "Diphenhydramine", "cough_cold", 142.0, 0.50, ("Johnson & Johnson",), False, True, side_effect_profile=("drowsiness", "dry_mouth")),
    MedicineProfile("med_0009", "Ascoril LS", "Ambroxol Levosalbutamol", "cough_cold", 118.0, 0.48, ("Glenmark",), False, True, side_effect_profile=("tremor",)),
    MedicineProfile("med_0010", "Vitamin C", "Ascorbic Acid", "supplement", 85.0, 0.62, ("Himalaya", "Zydus"), False, True),
    MedicineProfile("med_0011", "ORS", "Oral Rehydration Salts", "hydration", 21.0, 0.70, ("FDC", "Cipla"), False, False, True),
    MedicineProfile("med_0012", "Pantocid DSR", "Pantoprazole Domperidone", "gastro", 165.0, 0.45, ("Sun Pharma",), False, False, True, side_effect_profile=("headache",)),
    MedicineProfile("med_0013", "Digene", "Magaldrate Simethicone", "gastro", 99.0, 0.40, ("Abbott",), False, False, True),
    MedicineProfile("med_0014", "Metformin 500", "Metformin", "diabetes", 28.0, 0.58, ("USV", "Sun Pharma"), side_effect_profile=("nausea", "diarrhea")),
    MedicineProfile("med_0015", "Telma 40", "Telmisartan", "cardio", 126.0, 0.52, ("Glenmark",), side_effect_profile=("dizziness",)),
    MedicineProfile("med_0016", "Amlong 5", "Amlodipine", "cardio", 68.0, 0.46, ("Micro Labs",), side_effect_profile=("swelling", "dizziness")),
    MedicineProfile("med_0017", "Thyronorm 50", "Levothyroxine", "thyroid", 155.0, 0.48, ("Abbott",)),
    MedicineProfile("med_0018", "Shelcal 500", "Calcium Vitamin D3", "supplement", 132.0, 0.44, ("Torrent",)),
    MedicineProfile("med_0019", "Zincovit", "Multivitamin Zinc", "supplement", 110.0, 0.60, ("Apex",), False, True),
    MedicineProfile("med_0020", "Volini Gel", "Diclofenac", "pain_relief", 145.0, 0.36, ("Sun Pharma",), side_effect_profile=("skin_irritation",)),
    MedicineProfile("med_0021", "Moov", "Diclofenac", "pain_relief", 158.0, 0.34, ("Reckitt",), side_effect_profile=("skin_irritation",)),
    MedicineProfile("med_0022", "Combiflam", "Ibuprofen Paracetamol", "pain_relief", 42.0, 0.62, ("Sanofi",), True, side_effect_profile=("acidity", "nausea")),
    MedicineProfile("med_0023", "Becosules", "Vitamin B Complex", "supplement", 53.0, 0.45, ("Pfizer",)),
    MedicineProfile("med_0024", "Montek LC", "Montelukast Levocetirizine", "allergy", 169.0, 0.38, ("Sun Pharma",), False, True, side_effect_profile=("drowsiness",)),
    MedicineProfile("med_0025", "Augmentin 625", "Amoxicillin Clavulanate", "antibiotic", 204.0, 0.32, ("GSK",), side_effect_profile=("diarrhea", "nausea")),
    MedicineProfile("med_0026", "Ecosprin 75", "Aspirin", "cardio", 15.0, 0.41, ("USV",), side_effect_profile=("acidity",)),
    MedicineProfile("med_0027", "Atorva 10", "Atorvastatin", "cardio", 92.0, 0.40, ("Zydus",), side_effect_profile=("muscle_pain",)),
    MedicineProfile("med_0028", "Rantac", "Ranitidine", "gastro", 19.0, 0.22, ("JB Pharma",), False, False, True),
    MedicineProfile("med_0029", "Sinarest", "Paracetamol Phenylephrine", "cough_cold", 76.0, 0.58, ("Centaur",), True, True, side_effect_profile=("drowsiness",)),
    MedicineProfile("med_0030", "Cofsils", "Lozenges", "cough_cold", 33.0, 0.50, ("Cipla",), False, True),
    MedicineProfile("med_0031", "Electral", "Oral Rehydration Salts", "hydration", 24.0, 0.66, ("FDC",), False, False, True),
    MedicineProfile("med_0032", "Cough Syrup", "Dextromethorphan", "cough_cold", 96.0, 0.57, ("Cipla", "Glenmark"), False, True, side_effect_profile=("drowsiness",)),
    MedicineProfile("med_0033", "Cold Medicine", "Paracetamol Phenylephrine Caffeine", "cough_cold", 65.0, 0.60, ("Torrent", "Centaur"), True, True, side_effect_profile=("drowsiness",)),
    MedicineProfile("med_0034", "Omez", "Omeprazole", "gastro", 72.0, 0.38, ("Dr Reddy's",), False, False, True, side_effect_profile=("headache",)),
    MedicineProfile("med_0035", "Pan 40", "Pantoprazole", "gastro", 92.0, 0.41, ("Alkem",), False, False, True, side_effect_profile=("headache",)),
    MedicineProfile("med_0036", "Glycomet GP", "Metformin Glimepiride", "diabetes", 118.0, 0.50, ("USV",), side_effect_profile=("nausea", "hypoglycemia")),
    MedicineProfile("med_0037", "Cetzine", "Cetirizine", "allergy", 24.0, 0.53, ("GSK",), False, True, side_effect_profile=("drowsiness",)),
    MedicineProfile("med_0038", "Pacimol", "Paracetamol", "fever", 16.0, 0.72, ("Ipca",), True, side_effect_profile=("nausea", "rash")),
    MedicineProfile("med_0039", "Telma AM", "Telmisartan Amlodipine", "cardio", 142.0, 0.43, ("Glenmark",), side_effect_profile=("dizziness", "swelling")),
    MedicineProfile("med_0040", "Eltroxin 50", "Levothyroxine", "thyroid", 148.0, 0.42, ("GSK",)),
    MedicineProfile("med_0041", "Azee 500", "Azithromycin", "antibiotic", 105.0, 0.34, ("Cipla",), side_effect_profile=("diarrhea", "nausea")),
    MedicineProfile("med_0042", "Aciloc", "Ranitidine", "gastro", 24.0, 0.24, ("Cadila",), False, False, True),
)

CATALOG_BY_NAME = {medicine.name.lower(): medicine for medicine in MEDICINE_CATALOG}
CATALOG_BY_NORMALIZED_NAME = {
    "".join(ch for ch in medicine.name.lower() if ch.isalnum()): medicine
    for medicine in MEDICINE_CATALOG
}

SUBSTITUTE_GROUPS: dict[str, tuple[str, ...]] = {
    "Dolo650": ("Paracetamol", "Crocin", "Calpol", "Pacimol", "Combiflam"),
    "Paracetamol": ("Dolo650", "Crocin", "Calpol", "Pacimol", "Combiflam"),
    "Crocin": ("Dolo650", "Paracetamol", "Calpol", "Pacimol"),
    "Calpol": ("Dolo650", "Paracetamol", "Crocin", "Pacimol"),
    "Pacimol": ("Dolo650", "Paracetamol", "Crocin", "Calpol"),
    "Cetirizine": ("Cetzine", "Allegra 120", "Montek LC"),
    "Cetzine": ("Cetirizine", "Allegra 120", "Montek LC"),
    "Allegra 120": ("Cetirizine", "Cetzine", "Montek LC"),
    "Benadryl": ("Ascoril LS", "Sinarest", "Cofsils", "Cough Syrup"),
    "Ascoril LS": ("Benadryl", "Sinarest", "Cofsils", "Cough Syrup", "Cold Medicine"),
    "Cough Syrup": ("Benadryl", "Ascoril LS", "Cofsils"),
    "Cold Medicine": ("Sinarest", "Cofsils", "Dolo650"),
    "Vitamin C": ("Zincovit", "Becosules"),
    "ORS": ("Electral",),
    "Electral": ("ORS",),
    "Volini Gel": ("Moov",),
    "Moov": ("Volini Gel",),
    "Pantocid DSR": ("Pan 40", "Omez", "Digene", "Rantac", "Aciloc"),
    "Pan 40": ("Pantocid DSR", "Omez", "Digene", "Rantac", "Aciloc"),
    "Omez": ("Pan 40", "Pantocid DSR", "Digene", "Rantac", "Aciloc"),
    "Digene": ("Pantocid DSR", "Pan 40", "Omez", "Rantac", "Aciloc"),
    "Rantac": ("Aciloc", "Digene", "Omez", "Pan 40"),
    "Aciloc": ("Rantac", "Digene", "Omez", "Pan 40"),
    "Metformin 500": ("Glycomet GP",),
    "Glycomet GP": ("Metformin 500",),
    "Telma 40": ("Telma AM", "Amlong 5"),
    "Telma AM": ("Telma 40", "Amlong 5"),
    "Amlong 5": ("Telma AM", "Telma 40"),
    "Thyronorm 50": ("Eltroxin 50",),
    "Eltroxin 50": ("Thyronorm 50",),
    "Azithral 500": ("Azee 500", "Augmentin 625"),
    "Azee 500": ("Azithral 500", "Augmentin 625"),
    "Augmentin 625": ("Azithral 500", "Azee 500"),
    "Ecosprin 75": ("Atorva 10", "Telma 40"),
    "Atorva 10": ("Ecosprin 75", "Telma 40"),
    "Shelcal 500": ("Zincovit", "Becosules"),
    "Zincovit": ("Vitamin C", "Becosules", "Shelcal 500"),
    "Becosules": ("Vitamin C", "Zincovit", "Shelcal 500"),
    "Combiflam": ("Dolo650", "Paracetamol", "Crocin", "Calpol"),
    "Montek LC": ("Cetirizine", "Cetzine", "Allegra 120"),
    "Sinarest": ("Cold Medicine", "Cough Syrup", "Cofsils", "Benadryl"),
    "Cofsils": ("Cough Syrup", "Benadryl", "Ascoril LS", "Sinarest"),
}
