import re
from typing import List, Dict, Any, Optional, Tuple

try:
    from core.reference_engine import FALLBACK_CLINICAL_RANGES
    from core.patient_simplifier import BIOMARKER_EXPLANATIONS, MULTILINGUAL_SUMMARY_HEADERS
    from core.risk_engine import evaluate_disease_risk_patterns
except ImportError:
    from reference_engine import FALLBACK_CLINICAL_RANGES
    from patient_simplifier import BIOMARKER_EXPLANATIONS, MULTILINGUAL_SUMMARY_HEADERS
    from risk_engine import evaluate_disease_risk_patterns


DISCLAIMER_TEXT = (
    "Disclaimer: AXON provides educational health information based on clinical reference knowledge "
    "and your uploaded report data. It does NOT establish a medical diagnosis, prescribe medications or "
    "dosages, or replace care from a licensed physician."
)

LOCAL_MODE_NOTE = (
    "Answered by AXON Local Clinical Engine (offline deterministic reasoning — not a generative cloud LLM)."
)


# Canonical biomarker alias mapping -> canonical key matching FALLBACK_CLINICAL_RANGES / BIOMARKER_EXPLANATIONS
BIOMARKER_ALIASES: Dict[str, str] = {
    "hemoglobin": "Hemoglobin",
    "haemoglobin": "Hemoglobin",
    "hgb": "Hemoglobin",
    "hb": "Hemoglobin",
    "rbc": "RBC",
    "red blood cell": "RBC",
    "red blood cells": "RBC",
    "red cell count": "RBC",
    "erythrocyte": "RBC",
    "erythrocytes": "RBC",
    "wbc": "WBC",
    "white blood cell": "WBC",
    "white blood cells": "WBC",
    "leukocyte": "WBC",
    "leukocytes": "WBC",
    "tlc": "WBC",
    "total leukocyte count": "WBC",
    "platelet": "Platelets",
    "platelets": "Platelets",
    "platelet count": "Platelets",
    "plt": "Platelets",
    "thrombocyte": "Platelets",
    "thrombocytes": "Platelets",
    "hematocrit": "Hematocrit",
    "haematocrit": "Hematocrit",
    "hct": "Hematocrit",
    "pcv": "Hematocrit",
    "packed cell volume": "Hematocrit",
    "mcv": "MCV",
    "mean corpuscular volume": "MCV",
    "mch": "MCH",
    "mean corpuscular hemoglobin": "MCH",
    "mchc": "MCHC",
    "mean corpuscular hemoglobin concentration": "MCHC",
    "rdw": "RDW-CV",
    "rdw-cv": "RDW-CV",
    "rdw-sd": "RDW-SD",
    "neutrophil": "Neutrophils",
    "neutrophils": "Neutrophils",
    "neu%": "NEU%",
    "lymphocyte": "Lymphocytes",
    "lymphocytes": "Lymphocytes",
    "lym%": "LYM%",
    "lyma": "LYMA",
    "monocyte": "Monocytes",
    "monocytes": "Monocytes",
    "mon%": "MON%",
    "eosinophil": "Eosinophils",
    "eosinophils": "Eosinophils",
    "eos%": "EOS%",
    "basophil": "Basophils",
    "basophils": "Basophils",
    "bas%": "BAS%",
    "granulocyte": "GRAN",
    "gran": "GRAN",
    "esr": "ESR",
    "sedimentation rate": "ESR",
    "fasting glucose": "Fasting",
    "fasting blood sugar": "Fasting",
    "fasting sugar": "Fasting",
    "glucose": "Fasting",
    "blood sugar": "Fasting",
    "fbs": "Fasting",
    "hba1c": "HbA1c",
    "a1c": "HbA1c",
    "glycated hemoglobin": "HbA1c",
    "postprandial glucose": "Postprandial Glucose",
    "ppbs": "Postprandial Glucose",
    "total cholesterol": "Total Cholesterol",
    "cholesterol": "Total Cholesterol",
    "hdl": "HDL",
    "ldl": "LDL",
    "triglyceride": "Triglycerides",
    "triglycerides": "Triglycerides",
    "vldl": "VLDL",
    "alt": "ALT",
    "sgpt": "ALT",
    "ast": "AST",
    "sgot": "AST",
    "alp": "ALP",
    "alkaline phosphatase": "ALP",
    "bilirubin": "Bilirubin",
    "total bilirubin": "Bilirubin",
    "albumin": "Albumin",
    "creatinine": "Creatinine",
    "serum creatinine": "Creatinine",
    "urea": "Urea",
    "blood urea": "Urea",
    "bun": "BUN",
    "blood urea nitrogen": "BUN",
    "egfr": "EGFR",
    "gfr": "EGFR",
    "sodium": "Sodium",
    "potassium": "Potassium",
    "tsh": "TSH",
    "thyroid stimulating hormone": "TSH",
    "free t4": "Free T4",
    "ft4": "Free T4",
    "free t3": "Free T3",
    "ft3": "Free T3",
    "crp": "C-Reactive Protein",
    "c-reactive protein": "C-Reactive Protein",
    "c reactive protein": "C-Reactive Protein",
    "vitamin d": "Vitamin D",
    "25-oh vitamin d": "Vitamin D",
    "vitamin d3": "Vitamin D",
    "vitamin b12": "Vitamin B12",
    "b12": "Vitamin B12",
    "cobalamin": "Vitamin B12",
    "base excess": "Base Excess",
}


# Structured medical encyclopedia for dynamic question answering (definition, causes, interplay, lifestyle)
CLINICAL_BIOMARKER_KB: Dict[str, Dict[str, Any]] = {
    "Hemoglobin": {
        "definition": "Hemoglobin is the iron-containing protein inside red blood cells that binds oxygen in the lungs and delivers it to organs and tissues throughout the body.",
        "why_measured": "It is a core part of a Complete Blood Count (CBC) used to screen for anemia, blood loss, polycythemia, or how well your blood carries oxygen.",
        "low_meaning": "Low hemoglobin (often called anemia) reduces oxygen delivery and can cause fatigue, weakness, dizziness, pale skin, or shortness of breath on exertion. Common causes include iron deficiency, low Vitamin B12 or folate, chronic inflammation, kidney conditions, or recent blood loss.",
        "high_meaning": "High hemoglobin can occur with dehydration (concentrated blood), chronic low oxygen levels (smoking, high altitude, sleep apnea, lung/heart conditions), or bone marrow overproduction.",
        "related_markers": ["RBC", "Hematocrit", "MCV", "MCH", "MCHC", "RDW-CV", "Vitamin B12"],
        "relationship_note": "Doctors evaluate Hemoglobin alongside RBC count and MCV (cell size): for example, low hemoglobin with low MCV often points toward iron-related patterns, whereas high MCV can suggest Vitamin B12 or folate involvement.",
        "lifestyle": "Supportive habits include balanced nutrition with iron-rich foods (leafy greens, lentils, beans, lean meats), Vitamin C to aid iron absorption, adequate hydration, and avoiding smoking. Do not start high-dose iron supplements without confirming iron status with a doctor.",
    },
    "RBC": {
        "definition": "RBC (Red Blood Cell count) measures the total number of circulating red blood cells per volume of blood.",
        "why_measured": "Red blood cells house hemoglobin and transport oxygen; RBC count helps evaluate anemia, bone marrow production, hydration status, and red-cell disorders.",
        "low_meaning": "A low RBC count means fewer oxygen-carrying cells are circulating, which can contribute to tiredness, weakness, headache, or exercise intolerance. Possible factors include nutritional deficiencies (iron, Vitamin B12, folate), blood loss, bone marrow suppression, or chronic illness.",
        "high_meaning": "An elevated RBC count may reflect dehydration (reduced plasma volume), chronic hypoxia from smoking or lung disease, living at high altitude, or increased marrow red-cell production.",
        "related_markers": ["Hemoglobin", "Hematocrit", "MCV", "MCH", "RDW-CV"],
        "relationship_note": "RBC count works closely with Hemoglobin and Hematocrit (the percentage of blood made of red cells). MCV tells clinicians whether individual RBCs are smaller or larger than usual.",
        "lifestyle": "Maintain steady hydration, eat nutrient-dense meals supplying iron, folate, and B12, and discuss any persistent symptoms or abnormal red-cell indices with your healthcare provider.",
    },
    "Platelets": {
        "definition": "Platelets (thrombocytes) are small blood cell fragments made in the bone marrow that clump together to form clots and stop bleeding.",
        "why_measured": "Platelet counts assess bleeding risk, clotting tendency, and bone marrow or immune-related blood changes.",
        "low_meaning": "Low platelets (thrombocytopenia) can increase bruising, gum/nose bleeding, or prolonged bleeding from minor cuts. Causes range from viral infections and medication effects to immune destruction, liver disease, or marrow conditions.",
        "high_meaning": "Elevated platelets (thrombocytosis) are frequently reactive to inflammation, infection, iron deficiency, or recent surgery, and less commonly reflect primary marrow disorders.",
        "related_markers": ["WBC", "Hemoglobin", "RBC", "ESR"],
        "relationship_note": "Platelets are checked alongside WBC and Hemoglobin in a CBC to distinguish an isolated platelet shift from broader bone marrow, inflammatory, or iron-deficiency patterns.",
        "lifestyle": "Protect against injury if platelets are low, avoid unnecessary over-the-counter NSAIDs/aspirin unless prescribed by your physician, keep well hydrated, and seek prompt review for unexplained bruising or bleeding.",
    },
    "WBC": {
        "definition": "WBC (White Blood Cell count) measures the immune system's circulating defense cells responsible for fighting bacteria, viruses, and tissue inflammation.",
        "why_measured": "It helps detect active infection, inflammatory stress, allergic reactions, immune disorders, or medication/marrow effects.",
        "low_meaning": "Low WBC (leukopenia) can temporarily occur after viral illnesses, certain medications, nutritional deficits, or bone marrow suppression, potentially reducing infection defense.",
        "high_meaning": "Elevated WBC (leukocytosis) commonly accompanies bacterial or viral infections, acute physical stress, inflammation, smoking, corticosteroid use, or hematologic conditions.",
        "related_markers": ["Neutrophils", "Lymphocytes", "Monocytes", "Eosinophils", "ESR", "C-Reactive Protein"],
        "relationship_note": "Total WBC is best interpreted through the WBC differential (Neutrophils, Lymphocytes, Monocytes, Eosinophils, Basophils) to see which specific immune cell line shifted.",
        "lifestyle": "Prioritize restorative sleep, balanced nutrition, hand hygiene, and infection prevention, and review abnormal counts alongside current symptoms with your doctor.",
    },
    "Hematocrit": {
        "definition": "Hematocrit (HCT or PCV) measures the percentage of total blood volume occupied by red blood cells.",
        "why_measured": "It tracks oxygen-carrying capacity, hydration shifts, anemia, and polycythemia alongside Hemoglobin and RBC.",
        "low_meaning": "Low hematocrit usually parallels low hemoglobin or RBC count (anemia) or fluid overload/hemodilution.",
        "high_meaning": "High hematocrit commonly rises with dehydration or elevated red blood cell production.",
        "related_markers": ["Hemoglobin", "RBC", "MCV"],
        "relationship_note": "Hematocrit roughly scales to ~3 times the Hemoglobin concentration under typical hydration.",
        "lifestyle": "Ensure adequate water intake before repeat blood draws and discuss persistent deviations with a clinician.",
    },
    "MCV": {
        "definition": "MCV (Mean Corpuscular Volume) measures the average size/volume of an individual red blood cell, typically expressed in femtoliters (fL).",
        "why_measured": "MCV helps classify the type of anemia when Hemoglobin or RBC is abnormal (microcytic/small vs normocytic vs macrocytic/large).",
        "low_meaning": "Low MCV (microcytosis) indicates smaller-than-average red cells, often seen with iron deficiency, thalassemia trait, or chronic disease.",
        "high_meaning": "High MCV (macrocytosis) indicates larger-than-average red cells, commonly associated with Vitamin B12 or folate deficiency, alcohol effects, liver changes, or reticulocytosis.",
        "related_markers": ["Hemoglobin", "RBC", "MCH", "MCHC", "RDW-CV", "Vitamin B12"],
        "relationship_note": "When Hemoglobin is low, MCV and RDW-CV help narrow down whether cell sizes are uniformly small, variably sized, or enlarged.",
        "lifestyle": "Eat balanced sources of iron, folate (leafy greens, legumes), and Vitamin B12, and ask your doctor before starting targeted supplementation.",
    },
    "MCH": {
        "definition": "MCH (Mean Corpuscular Hemoglobin) is the average mass of hemoglobin carried inside each red blood cell (measured in pg).",
        "why_measured": "It mirrors MCV to show whether individual red blood cells hold less or more hemoglobin than usual.",
        "low_meaning": "Low MCH often occurs with small, pale red cells seen in iron deficiency or thalassemia traits.",
        "high_meaning": "High MCH typically accompanies enlarged red blood cells (macrocytosis), such as in B12 or folate deficiency.",
        "related_markers": ["MCV", "MCHC", "Hemoglobin", "RBC"],
        "relationship_note": "MCH generally moves in the same direction as MCV.",
        "lifestyle": "Maintain balanced intake of iron, B-vitamins, and protein while reviewing overall CBC patterns with a physician.",
    },
    "Neutrophils": {
        "definition": "Neutrophils are fast-responding white blood cells that form the immune system's frontline defense, especially against bacterial infections and tissue injury.",
        "why_measured": "Evaluating neutrophil percentage or absolute count helps identify bacterial infection, acute stress, inflammation, or neutropenia.",
        "low_meaning": "Low neutrophils (neutropenia) can arise from viral suppression, medication effects, autoimmune processes, or nutritional deficits.",
        "high_meaning": "Elevated neutrophils (neutrophilia) commonly appear during bacterial infections, physical stress, inflammation, smoking, or steroid medications.",
        "related_markers": ["WBC", "Lymphocytes", "C-Reactive Protein", "ESR"],
        "relationship_note": "Because percentages sum to ~100%, a high neutrophil percentage naturally pushes lymphocyte percentage lower—doctors look at both percentages and absolute counts.",
        "lifestyle": "Address signs of infection promptly and share recent medications or illnesses with your doctor.",
    },
    "Lymphocytes": {
        "definition": "Lymphocytes (T cells, B cells, and NK cells) are adaptive immune white blood cells essential for fighting viral infections and coordinating long-term immunity.",
        "why_measured": "Lymphocyte levels help distinguish viral vs bacterial immune responses and evaluate immune recovery.",
        "low_meaning": "Low lymphocytes can appear during acute stress, bacterial infections (relatively lower percentage), steroid use, or immune suppression.",
        "high_meaning": "Elevated lymphocytes often accompany viral infections or persistent immune stimulation.",
        "related_markers": ["WBC", "Neutrophils", "LYMA"],
        "relationship_note": "Lymphocyte % should be interpreted alongside total WBC and absolute LYMA count.",
        "lifestyle": "Support immunity with regular sleep, stress management, and balanced nutrition.",
    },
    "Fasting": {
        "definition": "Fasting blood glucose measures the concentration of sugar (glucose) in your bloodstream after at least 8 hours without caloric intake.",
        "why_measured": "It is a standard screening test for hypoglycemia, impaired fasting glucose (prediabetes), and diabetes.",
        "low_meaning": "Low blood sugar (hypoglycemia) can cause shakiness, sweating, dizziness, or confusion and may relate to missed meals, excess insulin/diabetes medication, or endocrine factors.",
        "high_meaning": "Elevated fasting glucose (100-125 mg/dL borderline/prediabetes range; >=126 mg/dL diabetic threshold on repeat testing) suggests reduced insulin sensitivity or insufficient insulin output.",
        "related_markers": ["HbA1c", "Postprandial Glucose", "Triglycerides"],
        "relationship_note": "Fasting glucose shows a single morning snapshot, whereas HbA1c captures your average blood sugar across 2-3 months.",
        "lifestyle": "Prefer high-fiber whole foods, lean protein, limited refined sugars/sugary drinks, post-meal walking, regular exercise, and consistent meal timing.",
    },
    "HbA1c": {
        "definition": "HbA1c (glycated hemoglobin) measures the percentage of hemoglobin coated with glucose, reflecting your average blood sugar levels over the past 2 to 3 months.",
        "why_measured": "Unlike a single fasting glucose test, HbA1c tracks longer-term glycemic control without being swayed by one recent meal.",
        "low_meaning": "Very low HbA1c can occasionally relate to frequent low blood sugar episodes or shortened red-cell lifespan (e.g., certain anemias or hemolysis).",
        "high_meaning": "Values in 5.7%-6.4% suggest prediabetes range; >=6.5% is typically associated with diabetes criteria and warrants physician confirmation.",
        "related_markers": ["Fasting", "Hemoglobin", "Creatinine"],
        "relationship_note": "Significant anemia or abnormal RBC turnover can slightly affect HbA1c accuracy, so doctors compare HbA1c with fasting glucose and Hemoglobin.",
        "lifestyle": "Regular aerobic and resistance activity, fiber-rich complex carbohydrates, portion balance, weight management, and sleep hygiene steadily improve HbA1c.",
    },
    "Total Cholesterol": {
        "definition": "Total Cholesterol sums the cholesterol carried across blood lipoproteins (LDL, HDL, and triglyceride-rich VLDL particles).",
        "why_measured": "It gives an initial overview of lipid status alongside LDL, HDL, and Triglycerides for cardiovascular risk assessment.",
        "low_meaning": "Unusually low total cholesterol may occur with hyperthyroidism, malnutrition, malabsorption, or cholesterol-lowering therapy.",
        "high_meaning": "Elevated total cholesterol can result from high LDL, very high HDL, or elevated triglycerides, and requires checking the sub-fractions.",
        "related_markers": ["LDL", "HDL", "Triglycerides", "VLDL"],
        "relationship_note": "Total cholesterol alone cannot tell risk—high HDL ('good' cholesterol) raises total cholesterol differently than high LDL ('bad' cholesterol).",
        "lifestyle": "Emphasize soluble fiber (oats, legumes, apples), olive/nut unsaturated fats, limiting trans/saturated fats, and regular cardio exercise.",
    },
    "LDL": {
        "definition": "LDL (Low-Density Lipoprotein) transports cholesterol to tissues and is commonly called 'bad cholesterol' because excess particles can deposit plaque in artery walls.",
        "why_measured": "LDL is a primary modifiable marker used to estimate cardiovascular risk.",
        "low_meaning": "Lower LDL is generally favorable for heart health unless associated with underlying systemic illness.",
        "high_meaning": "Elevated LDL promotes arterial plaque buildup over time, influenced by genetics, saturated/trans fats, thyroid function, or metabolic factors.",
        "related_markers": ["Total Cholesterol", "HDL", "Triglycerides", "TSH"],
        "relationship_note": "Doctors interpret LDL together with HDL, Triglycerides, blood pressure, and blood sugar to calculate overall cardiovascular risk.",
        "lifestyle": "Reduce saturated fats and ultra-processed foods, increase soluble fiber, nuts, fatty fish/omega-3s, and consistent aerobic physical activity.",
    },
    "HDL": {
        "definition": "HDL (High-Density Lipoprotein) is known as 'good cholesterol' because it helps clear excess cholesterol from blood vessels back to the liver.",
        "why_measured": "Higher HDL generally helps offset cardiovascular risk, while low HDL may increase risk.",
        "low_meaning": "Low HDL (<40 mg/dL in men or <50 mg/dL in women) often correlates with sedentary lifestyle, smoking, insulin resistance, or elevated triglycerides.",
        "high_meaning": "Higher HDL is typically supportive of vascular clearance.",
        "related_markers": ["LDL", "Triglycerides", "Total Cholesterol"],
        "relationship_note": "Low HDL frequently pairs with elevated triglycerides in metabolic syndrome.",
        "lifestyle": "Regular brisk exercise, smoking cessation, healthy fats (avocado, olive oil, walnuts), and limiting refined carbohydrates can support HDL.",
    },
    "Triglycerides": {
        "definition": "Triglycerides are the main form of stored fat circulating in your blood from dietary fats and excess calories converted by the liver.",
        "why_measured": "High triglycerides add to cardiovascular risk and, at very high levels (>500 mg/dL), stress the pancreas.",
        "low_meaning": "Mildly low triglycerides are usually benign or reflect low fat intake.",
        "high_meaning": "Elevated triglycerides commonly stem from high sugar/refined carb intake, alcohol, insulin resistance, excess weight, or thyroid/kidney changes.",
        "related_markers": ["HDL", "VLDL", "Fasting", "HbA1c"],
        "relationship_note": "Triglycerides track closely with blood sugar, HDL, and calculated VLDL.",
        "lifestyle": "Cutting sugary drinks, refined carbs, and alcohol while eating omega-3-rich foods and exercising regularly strongly lowers triglycerides.",
    },
    "ALT": {
        "definition": "ALT (Alanine Aminotransferase, also called SGPT) is an enzyme concentrated mainly inside liver cells.",
        "why_measured": "When liver cells are irritated or inflamed, ALT enters the bloodstream, making it a sensitive marker of liver stress.",
        "low_meaning": "Low ALT is rarely clinically concerning.",
        "high_meaning": "Elevated ALT can reflect fatty liver changes, medication/supplement strain, alcohol, viral hepatitis, or metabolic factors.",
        "related_markers": ["AST", "ALP", "Bilirubin", "Albumin"],
        "relationship_note": "Physicians compare ALT and AST together (the AST:ALT ratio) alongside Bilirubin and ALP to distinguish liver fat/inflammation vs bile-duct patterns.",
        "lifestyle": "Avoid unnecessary alcohol and unverified herbal supplements, maintain healthy metabolic weight, and review all medications with your physician.",
    },
    "AST": {
        "definition": "AST (Aspartate Aminotransferase, SGOT) is an enzyme present in the liver, heart muscle, skeletal muscles, and kidneys.",
        "why_measured": "It assesses liver cell integrity and can also rise after intense muscle exertion or muscle injury.",
        "low_meaning": "Low AST is typically not concerning.",
        "high_meaning": "Elevated AST may reflect liver inflammation, alcohol-related stress, medications, or strenuous exercise/muscle breakdown.",
        "related_markers": ["ALT", "Bilirubin", "ALP"],
        "relationship_note": "Because AST is also in muscles, checking ALT helps determine whether an AST rise comes primarily from the liver.",
        "lifestyle": "Limit alcohol, stay hydrated, avoid strenuous workouts right before repeat testing if muscle artifact is suspected, and discuss medications with your clinician.",
    },
    "Bilirubin": {
        "definition": "Bilirubin is a yellow pigment created during the normal breakdown of old red blood cells and cleared by the liver into bile.",
        "why_measured": "It evaluates liver processing capacity, bile-duct flow, and red blood cell breakdown rate.",
        "low_meaning": "Low bilirubin is generally not a clinical concern.",
        "high_meaning": "Elevated bilirubin (hyperbilirubinemia) can cause jaundice at higher levels and may relate to Gilbert's trait, liver inflammation, bile-duct obstruction, or rapid red-cell turnover.",
        "related_markers": ["ALT", "AST", "ALP", "Hemoglobin", "RBC"],
        "relationship_note": "High bilirubin with normal liver enzymes and normal hemoglobin can happen in benign Gilbert's syndrome, whereas combined ALT/ALP rises point toward liver/biliary causes.",
        "lifestyle": "Maintain hydration, avoid fasting extremes or excess alcohol, and follow up with your doctor for direct/indirect fractionation if elevated.",
    },
    "Creatinine": {
        "definition": "Creatinine is a natural waste product produced by normal muscle metabolism and filtered out of the blood by the kidneys.",
        "why_measured": "It is a primary benchmark used to assess kidney filtration efficiency (alongside eGFR and BUN).",
        "low_meaning": "Lower creatinine can occur with lower muscle mass, pregnancy, or low protein intake.",
        "high_meaning": "Elevated creatinine can reflect reduced kidney filtration, temporary dehydration, intense exercise, high protein/creatine supplements, or certain medications.",
        "related_markers": ["EGFR", "BUN", "Urea", "Potassium", "Sodium"],
        "relationship_note": "Labs use serum Creatinine, age, and sex to calculate eGFR—small creatinine rises correspond to lower eGFR.",
        "lifestyle": "Stay steadily hydrated, avoid heavy NSAID overuse unless directed by a doctor, and mention protein/creatine supplements before repeat testing.",
    },
    "BUN": {
        "definition": "BUN (Blood Urea Nitrogen) measures nitrogen from urea, a protein-breakdown waste product processed by the liver and cleared by the kidneys.",
        "why_measured": "It helps assess kidney clearance, hydration status, and protein metabolism.",
        "low_meaning": "Low BUN may reflect low protein intake, overhydration, or reduced liver urea synthesis.",
        "high_meaning": "High BUN can occur with reduced kidney filtration, dehydration, high-protein diets, or steroid/catabolic states.",
        "related_markers": ["Creatinine", "Urea", "EGFR"],
        "relationship_note": "A high BUN with normal Creatinine often points toward dehydration rather than intrinsic kidney injury.",
        "lifestyle": "Maintain balanced hydration and follow physician guidance on protein and sodium intake if kidney markers are altered.",
    },
    "EGFR": {
        "definition": "eGFR (Estimated Glomerular Filtration Rate) estimates how many milliliters of blood your kidneys filter per minute, adjusted for body surface area.",
        "why_measured": "It is the standard screening measure for overall kidney function.",
        "low_meaning": "Persistently reduced eGFR (<60 mL/min/1.73m2 over >=3 months) warrants medical evaluation for kidney function and cardiovascular risk protection.",
        "high_meaning": "Values >=90 generally indicate strong kidney filtration unless other urinary/structural markers show abnormalities.",
        "related_markers": ["Creatinine", "BUN", "Potassium", "Sodium"],
        "relationship_note": "eGFR moves inversely with serum Creatinine.",
        "lifestyle": "Keep blood pressure and blood sugar well controlled, stay appropriately hydrated, and consult your doctor before taking nephrotoxic OTC pain relievers.",
    },
    "Potassium": {
        "definition": "Potassium is an essential electrolyte that regulates nerve signaling, muscle contraction, and especially the electrical rhythm of the heart.",
        "why_measured": "Even moderate shifts outside 3.5-5.0 mEq/L can affect cardiac rhythm and muscle stability.",
        "low_meaning": "Low potassium (hypokalemia) can cause muscle cramps, weakness, fatigue, or heart palpitations, often linked to fluid loss, vomiting/diarrhea, or diuretics.",
        "high_meaning": "High potassium (hyperkalemia) can arise from reduced kidney excretion, certain blood-pressure medicines, tissue injury, or occasionally lab hemolysis (ruptured blood cells in the sample tube).",
        "related_markers": ["Sodium", "Creatinine", "EGFR"],
        "relationship_note": "Kidney function (Creatinine/eGFR) strongly governs potassium excretion.",
        "lifestyle": "Seek prompt physician review for abnormal potassium rather than abruptly changing high-potassium foods or supplements on your own.",
    },
    "Sodium": {
        "definition": "Sodium is the major extracellular electrolyte controlling fluid balance, blood pressure, and nerve impulse transmission.",
        "why_measured": "It detects hydration imbalances, kidney/hormone regulation changes, and medication effects.",
        "low_meaning": "Low sodium (hyponatremia) can relate to excess free water retention, diuretics, heart/liver/kidney states, or GI losses, and may cause confusion or lethargy if pronounced.",
        "high_meaning": "High sodium (hypernatremia) most often signals dehydration or insufficient free water intake.",
        "related_markers": ["Potassium", "Creatinine", "BUN"],
        "relationship_note": "Sodium often mirrors hydration status inversely relative to BUN.",
        "lifestyle": "Drink fluids steadily according to thirst and medical advice, and review diuretic or blood pressure medications with your physician.",
    },
    "TSH": {
        "definition": "TSH (Thyroid-Stimulating Hormone) is produced by the pituitary gland in the brain to signal how actively your thyroid gland should produce thyroid hormones.",
        "why_measured": "TSH is the most sensitive initial screening test for underactive thyroid (hypothyroidism) or overactive thyroid (hyperthyroidism).",
        "low_meaning": "Low TSH usually indicates excess circulating thyroid hormone (hyperthyroidism or over-replacement on thyroid medication), which can cause rapid heart rate, weight loss, anxiety, or tremors.",
        "high_meaning": "High TSH usually indicates the thyroid is underactive (hypothyroidism), prompting the pituitary to push harder; symptoms can include fatigue, weight gain, cold sensitivity, or dry skin.",
        "related_markers": ["Free T4", "Free T3", "Total Cholesterol"],
        "relationship_note": "TSH moves opposite to Free T4/Free T3: when the thyroid slows down (lower Free T4), TSH climbs upward.",
        "lifestyle": "Take prescribed thyroid medications consistently as directed by your doctor, avoid high-dose biotin supplements right before thyroid blood draws (which can skew lab assays), and monitor symptoms.",
    },
    "C-Reactive Protein": {
        "definition": "CRP (C-Reactive Protein) is produced by the liver in response to active inflammation, infection, or tissue injury.",
        "why_measured": "It serves as a general inflammatory marker to track infection severity, autoimmune flareups, or recovery.",
        "low_meaning": "Low CRP suggests absence of significant acute systemic inflammation.",
        "high_meaning": "Elevated CRP indicates active inflammation or infection somewhere in the body, though it does not identify the exact location by itself.",
        "related_markers": ["WBC", "Neutrophils", "ESR"],
        "relationship_note": "CRP rises and falls much faster than ESR during acute infections or recovery.",
        "lifestyle": "Anti-inflammatory dietary patterns, sleep, stress management, and treating underlying infections help normalize inflammatory markers.",
    },
    "ESR": {
        "definition": "ESR (Erythrocyte Sedimentation Rate) measures how quickly red blood cells settle in a vertical tube over one hour, acting as an indirect marker of inflammation.",
        "why_measured": "It helps detect or monitor chronic inflammatory, autoimmune, or infectious activity.",
        "low_meaning": "Normal/low ESR suggests minimal systemic inflammatory protein elevation.",
        "high_meaning": "Elevated ESR can occur with infections, autoimmune/rheumatologic conditions, or even mild anemia (since lower RBC density settles faster).",
        "related_markers": ["C-Reactive Protein", "WBC", "Hemoglobin"],
        "relationship_note": "Anemia itself can mildly elevate ESR, so clinicians cross-check Hemoglobin and CRP.",
        "lifestyle": "Discuss persistent elevation alongside joint, fever, or fatigue symptoms with your doctor.",
    },
    "Vitamin D": {
        "definition": "Vitamin D regulates calcium absorption, bone strength, muscle performance, and immune signaling.",
        "why_measured": "Deficiency is very common and contributes to bone thinning, aches, or fatigue.",
        "low_meaning": "Low Vitamin D (<30 ng/mL insufficient; <20 ng/mL deficient) can weaken bone mineralization and cause muscle aches or fatigue.",
        "high_meaning": "Excessive Vitamin D usually stems from overly high supplementation and can elevate blood calcium.",
        "related_markers": ["ALP"],
        "relationship_note": "Severe Vitamin D deficiency can trigger secondary bone turnover changes reflected in ALP.",
        "lifestyle": "Safe moderate sunlight exposure, Vitamin D-fortified foods/fatty fish, and physician-guided supplementation based on your actual blood level.",
    },
    "Vitamin B12": {
        "definition": "Vitamin B12 (cobalamin) is essential for healthy nerve myelin sheaths, DNA synthesis, and proper red blood cell maturation.",
        "why_measured": "Deficiency causes nerve tingling/fatigue and macrocytic anemia.",
        "low_meaning": "Low B12 can lead to numbness/tingling in hands or feet, memory fog, fatigue, and enlarged red blood cells (high MCV).",
        "high_meaning": "High B12 often reflects recent supplementation; rarely without supplements it prompts liver/marrow checks.",
        "related_markers": ["MCV", "Hemoglobin", "RBC"],
        "relationship_note": "Low Vitamin B12 classically drives MCV upward while pulling Hemoglobin and RBC downward.",
        "lifestyle": "Dietary sources include dairy, eggs, fish, meat, or B12-fortified foods; vegetarians/vegans or people on metformin/acid blockers should check B12 periodically with their clinician.",
    },
}


CLINICAL_TOPIC_KB: Dict[str, Dict[str, Any]] = {
    "anemia": {
        "title": "Anemia & Red Blood Cell Health",
        "summary": "Anemia occurs when Hemoglobin or Red Blood Cell (RBC) count drops below normal thresholds, limiting oxygen transport to tissues.",
        "key_markers": ["Hemoglobin", "RBC", "Hematocrit", "MCV", "MCH", "RDW-CV", "Vitamin B12"],
        "details": "Clinicians evaluate Hemoglobin alongside MCV (cell size) and RDW to distinguish common patterns such as iron deficiency (often low MCV), Vitamin B12/folate deficiency (often high MCV), acute blood loss, or chronic inflammation.",
        "next_steps": "Discuss iron studies (ferritin, serum iron, TIBC), Vitamin B12, folate, and symptoms like fatigue or dizziness with your physician before taking iron or vitamin supplements.",
    },
    "cbc": {
        "title": "Complete Blood Count (CBC)",
        "summary": "A Complete Blood Count evaluates three major blood cell lines: Red Blood Cells (oxygen delivery), White Blood Cells (immune defense), and Platelets (clotting).",
        "key_markers": ["Hemoglobin", "RBC", "Hematocrit", "MCV", "WBC", "Neutrophils", "Lymphocytes", "Platelets"],
        "details": "Red-cell markers check for anemia or hydration shifts; White-cell counts and differentials look at bacterial/viral or allergic responses; Platelets assess bleeding/clotting stability.",
        "next_steps": "Ask your doctor which cell lines are outside your printed laboratory reference range and whether repeat testing or targeted follow-up (like iron or infection workup) is needed.",
    },
    "diabetes": {
        "title": "Blood Sugar & Glycemic Regulation",
        "summary": "Blood sugar assessment focuses on Fasting Glucose (overnight snapshot) and HbA1c (2-3 month average blood sugar).",
        "key_markers": ["Fasting", "HbA1c", "Postprandial Glucose"],
        "details": "Normal fasting glucose is typically 70-99 mg/dL and normal HbA1c is below 5.7%. Higher levels (100-125 mg/dL or 5.7%-6.4%) fall in prediabetes ranges, while higher thresholds require clinical confirmation.",
        "next_steps": "Pair high-fiber whole meals, reduced added sugars, and brisk post-meal walking with physician follow-up.",
    },
    "lipid": {
        "title": "Cholesterol & Lipid Profile",
        "summary": "A lipid panel tracks Total Cholesterol, LDL ('bad' cholesterol), HDL ('good' cholesterol), and Triglycerides to gauge cardiovascular health.",
        "key_markers": ["Total Cholesterol", "LDL", "HDL", "Triglycerides", "VLDL"],
        "details": "High LDL encourages arterial plaque buildup, high triglycerides often reflect excess sugar/alcohol/metabolic stress, while higher HDL supports cholesterol clearance.",
        "next_steps": "Discuss your lipid targets with your doctor alongside blood pressure, family history, and dietary/exercise adjustments.",
    },
    "thyroid": {
        "title": "Thyroid Function",
        "summary": "Thyroid hormones govern metabolism, heart rate, energy, temperature tolerance, and weight balance.",
        "key_markers": ["TSH", "Free T4", "Free T3"],
        "details": "High TSH typically suggests an underactive thyroid (hypothyroidism), whereas low TSH suggests an overactive thyroid (hyperthyroidism). Free T4 and Free T3 clarify circulating hormone levels.",
        "next_steps": "Review symptoms (fatigue, palpitations, weight or mood shifts) with your clinician and note if you take biotin before lab draws.",
    },
    "liver": {
        "title": "Liver Function Tests (LFT)",
        "summary": "Liver panels examine hepatocellular enzymes (ALT, AST), biliary flow markers (ALP, Bilirubin), and synthetic protein (Albumin).",
        "key_markers": ["ALT", "AST", "ALP", "Bilirubin", "Albumin"],
        "details": "ALT/AST rises point toward liver cell irritation (fatty liver, medications, alcohol, viral stress), whereas Bilirubin and ALP assess bile drainage.",
        "next_steps": "Share all prescriptions, OTC painkillers, and herbal supplements with your doctor and minimize alcohol while evaluating abnormal results.",
    },
    "kidney": {
        "title": "Kidney Function & Electrolytes",
        "summary": "Kidney panels monitor filtration waste (Creatinine, BUN, Urea, eGFR) and electrolyte balance (Sodium, Potassium).",
        "key_markers": ["Creatinine", "EGFR", "BUN", "Urea", "Sodium", "Potassium"],
        "details": "Higher Creatinine or lower eGFR suggests reduced filtration speed, though dehydration or heavy exercise can temporarily alter Creatinine and BUN.",
        "next_steps": "Maintain steady hydration, review blood pressure and NSAID use with your physician, and follow up promptly if potassium is out of range.",
    },
    "fatigue": {
        "title": "Common Laboratory Contributors to Fatigue",
        "summary": "Fatigue is a multi-system symptom that can reflect sleep, stress, nutrition, or several treatable laboratory patterns.",
        "key_markers": ["Hemoglobin", "TSH", "Vitamin D", "Vitamin B12", "Fasting", "Creatinine"],
        "details": "Frequent lab contributors include anemia (low Hemoglobin/RBC), underactive thyroid (elevated TSH), low Vitamin D or B12, or glycemic fluctuations.",
        "next_steps": "Share sleep quality, mood, diet, and any shortness of breath or dizziness with your doctor to target testing.",
    },
    "inflammation": {
        "title": "Infection & Inflammation Markers",
        "summary": "WBC counts, Neutrophils, Lymphocytes, C-Reactive Protein (CRP), and ESR reflect immune activation and systemic inflammation.",
        "key_markers": ["WBC", "Neutrophils", "Lymphocytes", "C-Reactive Protein", "ESR"],
        "details": "Elevated Neutrophils/WBC/CRP often accompany acute infections or tissue stress, whereas persistent ESR/CRP rises warrant investigating chronic inflammation.",
        "next_steps": "Interpret inflammatory labs alongside symptoms such as fever, pain, cough, or localized swelling with a physician.",
    },
    "vitamins": {
        "title": "Essential Micronutrients & Vitamins",
        "summary": "Vitamins D and B12 play vital roles in bone health, energy metabolism, nerve integrity, and blood cell formation.",
        "key_markers": ["Vitamin D", "Vitamin B12", "MCV", "Hemoglobin"],
        "details": "Low Vitamin B12 can trigger nerve tingling and macrocytic anemia (high MCV), while low Vitamin D impacts bones, muscles, and immunity.",
        "next_steps": "Ask your physician for targeted dosage guidance if blood tests confirm a deficiency.",
    },
    "general_lifestyle": {
        "title": "Foundational Evidence-Aligned Healthy Habits",
        "summary": "General habits supporting metabolic, blood, liver, kidney, and heart health center on whole-food nutrition, regular movement, hydration, and sleep.",
        "key_markers": ["Hemoglobin", "Fasting", "LDL", "Creatinine"],
        "details": "Prioritize vegetables, fiber-rich grains, legumes, lean proteins, healthy unsaturated fats, 150 minutes/week of moderate movement, adequate water intake, 7-9 hours of sleep, and avoiding tobacco and excess alcohol.",
        "next_steps": "Tailor dietary or exercise shifts with your doctor if you have abnormal kidney, electrolyte, blood sugar, or cardiovascular values.",
    },
}


# Explicit relationship templates for multi-biomarker or cross-biomarker queries
BIOMARKER_RELATIONSHIP_GROUPS: List[Tuple[set, str]] = [
    (
        {"Hemoglobin", "RBC", "Hematocrit", "MCV", "MCH", "MCHC", "RDW-CV", "RDW-SD"},
        "Red-cell markers work together to describe oxygen transport: **RBC** counts the number of red blood cells, **Hemoglobin** measures their oxygen-carrying protein, **Hematocrit** shows the percentage of blood volume they occupy, and **MCV / MCH / RDW** describe average cell size and size variation (helping clinicians distinguish iron-related small-cell patterns from B12/folate large-cell patterns)."
    ),
    (
        {"WBC", "Neutrophils", "NEU%", "Lymphocytes", "LYM%", "Monocytes", "Eosinophils", "Basophils", "LYMA", "GRAN", "C-Reactive Protein", "ESR"},
        "Immune and inflammatory markers complement one another: **Total WBC** reflects overall white-cell activity, while differential counts (**Neutrophils**, **Lymphocytes**, **Eosinophils**, **Monocytes**) indicate which immune cell type shifted. **CRP** and **ESR** gauge broader systemic inflammation."
    ),
    (
        {"Fasting", "HbA1c", "Postprandial Glucose"},
        "**Fasting Glucose** captures blood sugar at one overnight moment, **Postprandial Glucose** checks how your body clears sugar after a meal, and **HbA1c** reflects your 2-to-3 month average blood glucose."
    ),
    (
        {"Total Cholesterol", "LDL", "HDL", "Triglycerides", "VLDL"},
        "Lipid profile components balance cardiovascular risk together: **LDL** deposits cholesterol in vessel walls, **HDL** helps clear excess cholesterol back to the liver, **Triglycerides/VLDL** reflect dietary fat and sugar metabolism, and **Total Cholesterol** sums them."
    ),
    (
        {"Creatinine", "BUN", "Urea", "EGFR", "Sodium", "Potassium"},
        "Renal and electrolyte indicators interact closely: when kidney filtration (**eGFR**) slows, **Creatinine** and **BUN/Urea** can rise, and the kidneys have less margin to regulate **Potassium** and **Sodium**."
    ),
    (
        {"ALT", "AST", "ALP", "Bilirubin", "Albumin"},
        "Liver markers evaluate distinct hepatic functions: **ALT** and **AST** rise when liver cells are inflamed or stressed, **ALP** and **Bilirubin** point toward bile-duct clearance or red-cell turnover, and **Albumin** reflects long-term liver protein synthesis."
    ),
    (
        {"TSH", "Free T4", "Free T3"},
        "Thyroid regulation operates via negative feedback: when thyroid hormone output (**Free T4 / Free T3**) drops, pituitary **TSH** rises to stimulate the gland; when thyroid hormones are excessive, **TSH** is suppressed downward."
    ),
]


EMERGENCY_PATTERNS = [
    r"\bchest\s*(pain|tightness|pressure|heaviness)\b",
    r"\b(shortness\s+of\s+breath|trouble\s+breathing|difficulty\s+breathing|can'?t\s+breathe|cannot\s+breathe)\b",
    r"\b(fainting|passed\s+out|loss\s+of\s+consciousness|unresponsive|seizure)\b",
    r"\b(coughing\s+up\s+blood|vomiting\s+blood|severe\s+(?:active\s+)?bleeding|uncontrolled\s+(?:active\s+)?bleeding|heavy\s+(?:active\s+)?bleeding|active\s+(?:severe\s+)?bleeding)\b",
    r"\b(stroke|slurred\s+speech|face\s+drooping|arm\s+weakness|sudden\s+numbness|one[- ]sided\s+weakness)\b",
    r"\b(anaphylaxis|severe\s+allergic\s+reaction|throat\s+swelling)\b",
    r"\b(suicid(e|al)|self[- ]harm|kill\s+myself|end\s+my\s+life)\b",
]

MEDICATION_PATTERNS = [
    r"\b(prescribe|prescription|dosage|dose|how\s+many\s+mg|how\s+much\s+should\s+i\s+take)\b",
    r"\bwhat\s+(medicine|medication|drug|pill|tablet|antibiotic|supplement)s?\s+(should|can)\s+i\s+take\b",
    r"\b(should|can)\s+i\s+(start|stop|increase|decrease)\s+(taking|my)?\s*[a-z0-9\-]+\s*(mg|tablet|pill|med|dose|supplement)?\b",
]

PRONOUN_PATTERNS = [
    r"\b(it|its|it's|that|this|them|those|they|this\s+value|that\s+value|this\s+level|this\s+test|this\s+result|the\s+result|the\s+value)\b",
]

SHORT_FOLLOWUP_PATTERNS = [
    r"^(why|how|what\s+if|what\s+about|and\s+what|and\s+if|is\s+it|is\s+that|are\s+they|should\s+i|how\s+can\s+i|how\s+to|could\s+it|can\s+it|tell\s+me\s+more|explain\s+more|what\s+does\s+that\s+mean|meaning\s+of\s+that)\b",
]

NON_MEDICAL_HINTS = [
    "capital of", "weather", "forecast", "python", "javascript", "java ", "code ", "algorithm",
    "cricket", "football", "soccer", "movie", "song", "lyrics", "stock price", "bitcoin",
    "president of", "prime minister", "prime number", "solve for x", "math problem", "bake a cake",
    "recipe for", "translate", "capital city", "planet", "galaxy", "history of", "ww2",
]


def _tone_opening(tone: str, kind: str = "general") -> str:
    t = (tone or "Empathetic").strip().lower()
    if kind == "emergency":
        return "Important Safety Alert:"
    if t == "clinical":
        return "Clinical Assessment Note:"
    if t == "educational":
        return "Educational Clinical Overview:"
    if t == "family":
        return "Simple Family Guide:"
    return ""


def _tone_prefix(tone: str, intent: str) -> str:
    t = (tone or "Empathetic").strip().lower()
    if t == "clinical":
        if intent == "report_overview":
            return "Clinical summary of the structured laboratory data:"
        return ""
    if t == "family":
        return "Here is a clear, everyday explanation:" if intent in {"report_overview", "biomarker_low", "biomarker_high"} else ""
    if t == "educational":
        return "Clinical physiology breakdown:" if intent in {"biomarker_definition", "biomarker_relationship"} else ""
    # Empathetic default
    if intent in {"biomarker_why_abnormal", "biomarker_low", "biomarker_high"}:
        return "It is completely understandable to look closely at lab numbers."
    return ""


def _extract_mentions_from_text(
    text: str,
    extracted_metrics: Optional[List[Dict[str, Any]]] = None
) -> Tuple[List[str], List[str]]:
    """
    Identify mentioned canonical biomarkers and clinical topics using word-boundary aware matching.
    Returns (biomarkers_in_order, topics_in_order).
    """
    if not text:
        return [], []
    q_low = text.lower()
    found_biomarkers: List[str] = []

    # Collect matches with character positions so earliest-appearing biomarkers come first
    # (and longest alias wins at overlapping positions, e.g. "total cholesterol" over "cholesterol").
    matches_by_pos: List[Tuple[int, int, str]] = []
    occupied_spans: List[Tuple[int, int]] = []

    sorted_aliases = sorted(BIOMARKER_ALIASES.items(), key=lambda kv: len(kv[0]), reverse=True)
    for alias, canonical in sorted_aliases:
        pattern = r"(?<![a-z0-9])" + re.escape(alias) + r"(?![a-z0-9])"
        for m in re.finditer(pattern, q_low):
            s, e = m.start(), m.end()
            if any(not (e <= os_s or s >= os_e) for os_s, os_e in occupied_spans):
                continue
            occupied_spans.append((s, e))
            matches_by_pos.append((s, -len(alias), canonical))

    # Also inspect any metric names present in the uploaded report that aren't in fixed aliases
    for metric in (extracted_metrics or []):
        raw_name = (metric.get("biomarker_name") or "").strip()
        if not raw_name:
            continue
        raw_low = raw_name.lower()
        canonical = BIOMARKER_ALIASES.get(raw_low, raw_name)
        pattern = r"(?<![a-z0-9])" + re.escape(raw_low) + r"(?![a-z0-9])"
        for m in re.finditer(pattern, q_low):
            matches_by_pos.append((m.start(), -len(raw_low), canonical))

    for _, _, canonical in sorted(matches_by_pos):
        if canonical not in found_biomarkers:
            found_biomarkers.append(canonical)

    topic_triggers: List[Tuple[str, List[str]]] = [
        ("anemia", ["anemia", "anaemia", "low blood", "iron deficiency"]),
        ("cbc", ["cbc", "complete blood count", "blood count", "hemogram"]),
        ("diabetes", ["diabetes", "prediabetes", "blood sugar", "sugar level", "glycemic", "insulin"]),
        ("lipid", ["lipid", "cholesterol", "triglyceride", "cardiovascular lipid"]),
        ("thyroid", ["thyroid", "hypothyroid", "hyperthyroid", "goiter"]),
        ("liver", ["liver", "hepatic", "lft", "jaundice", "fatty liver"]),
        ("kidney", ["kidney", "renal", "rft", "creatinine clearance", "filtration"]),
        ("fatigue", ["tired", "fatigue", "exhausted", "low energy", "weakness", "sleepy"]),
        ("inflammation", ["infection", "inflammation", "inflammatory", "fever", "immune"]),
        ("vitamins", ["vitamin", "vitamins", "micronutrient", "deficiency"]),
    ]
    found_topics: List[str] = []
    for topic_key, kws in topic_triggers:
        for kw in kws:
            if re.search(r"(?<![a-z0-9])" + re.escape(kw) + r"(?![a-z0-9])", q_low):
                if topic_key not in found_topics:
                    found_topics.append(topic_key)
                break

    return found_biomarkers, found_topics


def _resolve_context_from_history(
    user_query: str,
    conversation_history: Optional[List[Dict[str, Any]]],
    extracted_metrics: Optional[List[Dict[str, Any]]]
) -> Tuple[List[str], List[str], bool]:
    """
    Resolve pronouns ('it', 'that', 'them') and implicit follow-ups using prior conversation turns.
    Returns (resolved_biomarkers, resolved_topics, used_memory_bool).
    """
    if not conversation_history:
        return [], [], False

    q_low = user_query.lower().strip()
    has_pronoun = any(re.search(p, q_low) for p in PRONOUN_PATTERNS)
    is_short_followup = any(re.search(p, q_low) for p in SHORT_FOLLOWUP_PATTERNS)

    if not has_pronoun and not is_short_followup and len(q_low.split()) > 6:
        return [], [], False

    # Prioritize explicit entities named in recent user messages first, then assistant turns (heading/opening first)
    recent_turns = list(reversed(conversation_history[-10:]))
    for role_filter in ("user", "model"):
        for turn in recent_turns:
            if turn.get("role") != role_filter:
                continue
            content = (turn.get("content") or "").strip()
            if not content:
                continue
            b_list, t_list = _extract_mentions_from_text(content, extracted_metrics)
            if b_list:
                return [b_list[0]], t_list[:1], True
            if t_list:
                return [], [t_list[0]], True

    # Fallback check in case turns use custom roles
    for turn in recent_turns:
        content = (turn.get("content") or "").strip()
        if not content:
            continue
        b_list, t_list = _extract_mentions_from_text(content, extracted_metrics)
        if b_list:
            return [b_list[0]], t_list[:1], True
        if t_list:
            return [], [t_list[0]], True

    return [], [], False


def _match_report_metric(canonical_name: str, extracted_metrics: List[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    """Find matching biomarker entry in extracted_metrics (case-insensitive or via alias)."""
    if not extracted_metrics:
        return None
    target_low = canonical_name.lower()
    for m in extracted_metrics:
        m_name = (m.get("biomarker_name") or "").strip()
        m_low = m_name.lower()
        if m_low == target_low:
            return m
        if BIOMARKER_ALIASES.get(m_low, m_name).lower() == target_low:
            return m
    # Check equivalent short/long pairs (Platelets <-> PLT, Neutrophils <-> NEU%, Hematocrit <-> HCT, etc.)
    for alias, canon in BIOMARKER_ALIASES.items():
        if canon.lower() == target_low:
            for m in extracted_metrics:
                if (m.get("biomarker_name") or "").strip().lower() == alias:
                    return m
    return None


def _is_metric_unreviewed_or_missing(m: Dict[str, Any]) -> bool:
    status = (m.get("status") or "").strip()
    return (
        m.get("value") is None
        or bool(m.get("requires_review"))
        or status.startswith("Unreviewed")
        or status in {"Unparseable / Missing", "Unparseable", "Missing"}
    )


def _format_range_text(m: Dict[str, Any]) -> str:
    lo = m.get("min_normal")
    hi = m.get("max_normal")
    unit = (m.get("unit") or "").strip()
    source = m.get("reference_source") or "Reference"
    if lo is not None and hi is not None:
        return f"{lo}-{hi} {unit} (Source: {source})".strip()
    if lo is not None:
        return f">= {lo} {unit} (Source: {source})".strip()
    if hi is not None:
        return f"<= {hi} {unit} (Source: {source})".strip()
    return f"Range unavailable (Source: {source})"


def _format_metric_report_observation(m: Dict[str, Any]) -> str:
    """Honest, traceable report observation that never invents missing values."""
    name = m.get("biomarker_name") or "Biomarker"
    val = m.get("value")
    unit = (m.get("unit") or "").strip()
    status = m.get("status") or "Unknown"
    range_str = _format_range_text(m)

    if val is None or status == "Unparseable / Missing":
        reason = m.get("description") or "The value could not be reliably extracted from the uploaded document."
        return (
            f"In your uploaded report, **{name}** is marked as **Unparseable / Missing** "
            f"(expected range: {range_str}). {reason} Please check the original printed laboratory sheet directly."
        )
    if m.get("requires_review") or status.startswith("Unreviewed"):
        reason = m.get("description") or "Unit or interval discrepancy detected."
        return (
            f"In your uploaded report, **{name}** shows **{val} {unit}** with status **{status}** "
            f"(reference: {range_str}). Because `{status}` applies, AXON withholds automated high/low classification: {reason}"
        )

    crit_note = f" **Critical Alert**: {m.get('critical_reason')}" if m.get("is_critical") and m.get("critical_reason") else ""
    return (
        f"In your uploaded report, **{name}** is **{val} {unit}** (Status: **{status}**, "
        f"reference range: {range_str}).{crit_note}"
    )


def _get_biomarker_kb_entry(canonical_name: str) -> Dict[str, Any]:
    if canonical_name in CLINICAL_BIOMARKER_KB:
        return CLINICAL_BIOMARKER_KB[canonical_name]
    fb = FALLBACK_CLINICAL_RANGES.get(canonical_name, {})
    expl = BIOMARKER_EXPLANATIONS.get(canonical_name) or fb.get("desc") or (
        f"{canonical_name} is a clinical laboratory measurement evaluated against patient- and lab-specific reference ranges."
    )
    unit = fb.get("unit", "")
    lo, hi = fb.get("min"), fb.get("max")
    typical = f" Typical general reference interval is roughly {lo}-{hi} {unit}." if lo is not None and hi is not None else ""
    return {
        "definition": expl + typical,
        "why_measured": f"Clinicians review {canonical_name} alongside related panel markers and symptoms to assess organ or metabolic status.",
        "low_meaning": f"A lower-than-expected {canonical_name} value may reflect reduced production, dilution, or metabolic/nutritional factors depending on your clinical context.",
        "high_meaning": f"An elevated {canonical_name} value may reflect increased production, reduced clearance, inflammation, or lab-specific variation depending on your panel.",
        "related_markers": [],
        "relationship_note": f"{canonical_name} is interpreted in the context of its full diagnostic panel rather than as a standalone diagnosis.",
        "lifestyle": "Discuss abnormal values with a qualified physician before changing diet, supplements, or medications.",
    }


def _classify_intent(
    q_low: str,
    mentioned_biomarkers: List[str],
    mentioned_topics: List[str],
    has_scan_context: bool
) -> str:
    """Classify the primary intent behind the user's question."""
    # Greetings / capability questions
    if re.match(r"^(hi|hello|hey|good morning|good evening|good afternoon|help|what can you do|who are you)[\?!\.\s]*$", q_low):
        return "greeting"

    # Non-medical general trivia / coding / unrelated queries (only if NO biomarker or health topic is detected)
    if not mentioned_biomarkers and not mentioned_topics and not has_scan_context:
        if any(hint in q_low for hint in NON_MEDICAL_HINTS):
            return "unrelated_non_medical"

    # Doctor questions intent
    if any(k in q_low for k in ["ask my doctor", "questions for doctor", "ask the doctor", "next step", "what should i ask"]):
        return "doctor_questions"

    # Lifestyle / improvement / diet / food intent
    if any(k in q_low for k in ["improve", "increase", "boost", "raise", "lower", "reduce", "diet", "food", "eat", "drink", "lifestyle", "exercise", "naturally", "prevent", "manage", "control", "avoid"]):
        return "lifestyle_improvement"

    # Report overview / explain my report / what is abnormal / summary
    if any(k in q_low for k in [
        "explain my report", "my report", "analyze my report", "analyse my report",
        "overall summary", "summary of my", "explain summary", "which values",
        "out of range", "abnormal numbers", "abnormal results", "what is wrong",
        "all results", "missing values", "unparseable", "review required", "my lab results"
    ]):
        # Note: if user specifically asks "What about platelet count in my report?", prefer specific biomarker check
        if not mentioned_biomarkers or "report" in q_low or "summary" in q_low or "which values" in q_low or "abnormal" in q_low:
            if not (len(mentioned_biomarkers) == 1 and any(p in q_low for p in ["what about", "tell me about my", "why is my"])):
                return "report_overview"

    # Relationship / interaction across biomarkers
    if len(mentioned_biomarkers) >= 2 or any(k in q_low for k in ["relationship", "related", "connect", "link between", "affect", "together with", "along with", "correlate"]):
        if mentioned_biomarkers or mentioned_topics:
            return "biomarker_relationship"

    # Scan report focus
    if has_scan_context and any(k in q_low for k in ["scan", "mri", "ct", "x-ray", "xray", "ultrasound", "radiologist", "impression", "finding"]):
        return "scan_query"

    # Biomarker specific directional questions
    if mentioned_biomarkers:
        if re.search(r"\b(what\s+is|what\s+are|what\s+does\s+[a-z0-9\-\s]+stand\s+for|define|definition|function\s+of|role\s+of|purpose\s+of|meaning\s+of)\b", q_low):
            # If user asked "What does my low hemoglobin mean?" treat as explanation of low/abnormal rather than pure dictionary definition
            if re.search(r"\b(low|high|elevated|decreased|abnormal|my)\b", q_low) and "what is" not in q_low:
                pass
            else:
                return "biomarker_definition"

        is_low_q = bool(re.search(r"\b(low|lower|decrease|decreased|drop|dropped|deficient|below\s+normal|hypo)\b", q_low))
        is_high_q = bool(re.search(r"\b(high|higher|elevated|increase|increased|above\s+normal|raised|hyper|spike)\b", q_low))
        if is_low_q and not is_high_q:
            return "biomarker_low"
        if is_high_q and not is_low_q:
            return "biomarker_high"
        if any(k in q_low for k in ["what happens if", "why is", "why would", "dangerous", "serious", "worry", "concern", "mean", "what about", "check my", "how is my", "tell me about"]):
            return "biomarker_status_or_meaning"
        return "biomarker_definition"

    # General health topic or lifestyle
    if mentioned_topics:
        return "general_health_topic"

    if any(k in q_low for k in ["healthy", "health tip", "wellness", "water", "sleep", "hydration"]):
        return "general_health_topic"

    return "open_medical_fallback"


def _build_report_overview_response(
    extracted_metrics: List[Dict[str, Any]],
    report_metadata: Optional[Dict[str, Any]],
    tone: str
) -> str:
    if not extracted_metrics:
        return (
            "No laboratory report is currently loaded in your conversation context. "
            "Upload a lab report (or select a saved report while signed in) for a personalized breakdown.\n\n"
            "In the meantime, feel free to ask general medical questions—for example: "
            "*\"What is Hemoglobin?\"*, *\"What happens if RBC is low?\"*, or *\"How do Creatinine and eGFR relate?\"*"
        )

    filename = (report_metadata or {}).get("filename") or "your uploaded report"
    abnormal_high_low: List[Dict[str, Any]] = []
    normal_list: List[Dict[str, Any]] = []
    review_or_missing: List[Dict[str, Any]] = []
    critical_list: List[Dict[str, Any]] = []

    for m in extracted_metrics:
        if m.get("is_critical"):
            critical_list.append(m)
        if _is_metric_unreviewed_or_missing(m):
            review_or_missing.append(m)
        elif m.get("status") in {"Low", "High"}:
            abnormal_high_low.append(m)
        elif m.get("status") == "Normal":
            normal_list.append(m)
        else:
            review_or_missing.append(m)

    parts: List[str] = []
    intro = _tone_prefix(tone, "report_overview")
    if intro:
        parts.append(intro)
    parts.append(
        f"### Report Overview ({filename})\n"
        f"Reviewed **{len(extracted_metrics)}** extracted biomarker rows: "
        f"**{len(abnormal_high_low)}** out of range, **{len(normal_list)}** within reference range, "
        f"and **{len(review_or_missing)}** unparseable/requiring review."
    )

    if critical_list:
        crit_lines = [
            f"- **{m['biomarker_name']}** ({m.get('value')} {m.get('unit', '')}): {m.get('critical_reason') or 'Critical threshold flag — seek prompt clinical review.'}"
            for m in critical_list
        ]
        parts.append("**Priority / Critical Alerts:**\n" + "\n".join(crit_lines))

    if abnormal_high_low:
        abn_lines = []
        for m in abnormal_high_low:
            direction = "below" if m.get("status") == "Low" else "above"
            kb = _get_biomarker_kb_entry(BIOMARKER_ALIASES.get(m["biomarker_name"].lower(), m["biomarker_name"]))
            short_meaning = kb["low_meaning"] if m.get("status") == "Low" else kb["high_meaning"]
            abn_lines.append(
                f"- **{m['biomarker_name']}**: **{m.get('value')} {m.get('unit', '')}** "
                f"(*{m.get('status')}*, {direction} {_format_range_text(m)}). {short_meaning}"
            )
        parts.append("**Out-of-Range Results:**\n" + "\n".join(abn_lines))
    else:
        parts.append(
            "**Out-of-Range Results:** None of the cleanly verified values fell outside their stated reference intervals."
        )

    if review_or_missing:
        rev_lines = []
        for m in review_or_missing:
            if m.get("value") is None or m.get("status") == "Unparseable / Missing":
                rev_lines.append(
                    f"- **{m['biomarker_name']}**: Unparseable / Missing value in extracted text (verify on the original report sheet)."
                )
            else:
                rev_lines.append(
                    f"- **{m['biomarker_name']}** ({m.get('value')} {m.get('unit', '')}): Marked `{m.get('status')}` — requires clinician verification before interpretation."
                )
        parts.append("**Items Requiring Verification / Missing Values:**\n" + "\n".join(rev_lines))

    if normal_list:
        norm_summary = ", ".join(
            f"{m['biomarker_name']} ({m.get('value')} {m.get('unit', '')})".strip()
            for m in normal_list[:10]
        )
        extra = f" (+{len(normal_list) - 10} more)" if len(normal_list) > 10 else ""
        parts.append(f"**Within Reference Range:** {norm_summary}{extra}.")

    # Educational pattern recognition (explicitly non-diagnostic)
    try:
        patterns = evaluate_disease_risk_patterns(extracted_metrics)
        meaningful_patterns = [
            p for p in patterns
            if "No clinically evaluated biomarkers" not in p
            and "Optimal" not in p
        ]
        if meaningful_patterns:
            parts.append(
                "**Educational Pattern Notes (Not a Diagnosis):**\n"
                + "\n".join(f"- {p}" for p in meaningful_patterns[:4])
            )
    except Exception:
        pass

    parts.append(
        "**Next Steps:** You can ask follow-up questions about any specific biomarker above (for example, *\"Why is my Hemoglobin low?\"* or *\"What about Platelets?\"*) and share these values with your doctor."
    )
    return "\n\n".join(parts)


def generate_local_chatbot_response(
    user_query: str,
    extracted_metrics: Optional[List[Dict[str, Any]]] = None,
    scan_context: Optional[Dict[str, Any]] = None,
    tone: str = "Empathetic",
    language: str = "English",
    conversation_history: Optional[List[Dict[str, Any]]] = None,
    report_metadata: Optional[Dict[str, Any]] = None,
    engine_note: Optional[str] = None,
) -> Tuple[str, str]:
    """
    AXON Local Clinical Reasoning Chatbot Engine:
    Analyzes question intent, resolves multi-turn conversation memory and pronouns,
    integrates uploaded/database lab & scan context safely without fabricating data,
    enforces medical safety guardrails, and operates 100% offline.
    """
    raw_query = (user_query or "").strip()
    extracted_metrics = extracted_metrics or []
    conversation_history = conversation_history or []

    # 1. Empty or whitespace query
    if not raw_query:
        if extracted_metrics:
            sample_name = extracted_metrics[0].get("biomarker_name", "Hemoglobin")
            msg = (
                "It looks like your message was empty. Please enter a question about your health or your uploaded report — "
                f"for example, *\"Explain my report\"*, *\"What is {sample_name}?\"*, or *\"Which values are out of range?\"*"
            )
        else:
            msg = (
                "It looks like your message was empty. Please type a health or laboratory question — "
                "for example, *\"What is Hemoglobin?\"*, *\"What happens if RBC is low?\"*, or upload a lab report for personalized context."
            )
        return msg, DISCLAIMER_TEXT

    q_low = raw_query.lower()

    # 2. Urgent emergency symptom red-flag triage (highest clinical safety priority)
    if any(re.search(pat, q_low) for pat in EMERGENCY_PATTERNS):
        urgent_parts = [
            "### Urgent Medical Care Advisory",
            "The symptoms you described can be signs of a potentially urgent medical condition. "
            "**Please seek immediate in-person emergency medical evaluation or call your local emergency number right away.** "
            "Do not wait for an automated report summary when experiencing chest pain, trouble breathing, fainting, neurological changes, or severe bleeding.",
        ]
        crit_metrics = [m for m in extracted_metrics if m.get("is_critical")]
        if crit_metrics:
            crit_str = ", ".join(f"{m['biomarker_name']} ({m.get('value')} {m.get('unit', '')})" for m in crit_metrics)
            urgent_parts.append(f"**Also share your flagged critical lab values with emergency clinicians:** {crit_str}.")
        return "\n\n".join(urgent_parts), DISCLAIMER_TEXT

    # 3. Prescription / medication dosage refusal safety boundary
    is_med_request = any(re.search(pat, q_low) for pat in MEDICATION_PATTERNS)

    # 4. Extract direct entities and resolve conversation memory / pronouns
    direct_biomarkers, direct_topics = _extract_mentions_from_text(raw_query, extracted_metrics)
    memory_biomarkers, memory_topics, used_memory = _resolve_context_from_history(
        raw_query, conversation_history, extracted_metrics
    )

    active_biomarkers = direct_biomarkers or memory_biomarkers
    active_topics = direct_topics or memory_topics
    memory_tag = ""
    if used_memory and not direct_biomarkers and active_biomarkers:
        memory_tag = f"*Continuing our discussion on **{active_biomarkers[0]}**:*\n\n"
    elif used_memory and not direct_topics and active_topics:
        topic_title = CLINICAL_TOPIC_KB.get(active_topics[0], {}).get("title", active_topics[0])
        memory_tag = f"*Continuing our discussion on **{topic_title}**:*\n\n"

    if is_med_request:
        med_lines = [
            "I cannot prescribe medications, recommend specific drug names, or give personalized supplement or medication dosages. Safe prescribing depends on your medical history, allergies, kidney/liver function, and current medications.",
            "**Educational questions you can ask your doctor:**",
            "- Based on my lab trends and symptoms, do I need targeted treatment or dietary adjustment?",
            "- Could any of my current medications or supplements be affecting these numbers?",
            "- When should I repeat blood testing to check my response safely?",
        ]
        if active_biomarkers:
            bm = active_biomarkers[0]
            matched = _match_report_metric(bm, extracted_metrics)
            if matched:
                med_lines.insert(1, _format_metric_report_observation(matched))
        return memory_tag + "\n\n".join(med_lines), DISCLAIMER_TEXT

    has_scan = bool(scan_context and isinstance(scan_context, dict))
    intent = _classify_intent(q_low, active_biomarkers, active_topics, has_scan)

    # 5. Build dynamic response per classified intent
    body = ""

    if intent == "greeting":
        if extracted_metrics:
            body = (
                f"Hello! Your laboratory report (**{len(extracted_metrics)}** extracted metrics) is ready for discussion. "
                "You can ask me to explain your overall report, clarify any specific biomarker (e.g., Hemoglobin, RBC, Platelets), "
                "explore relationships between tests, or discuss general healthy habits."
            )
        elif has_scan:
            meta = scan_context.get("scan_metadata", {})
            body = (
                f"Hello! Your **{meta.get('modality', 'radiology')} ({meta.get('body_region', 'scan')})** report is loaded. "
                "Ask me about the radiologist impression, individual findings, or questions to bring to your doctor."
            )
        else:
            body = (
                "Hello! I am AXON's Health Companion. Ask me about medical terms (such as Hemoglobin, TSH, or Creatinine), "
                "how blood tests relate to each other, or upload a lab or radiology report for personalized report explanations."
            )

    elif intent == "unrelated_non_medical":
        body = (
            "I am AXON Clinical Companion, focused specifically on medical terminology, laboratory results, radiology reports, "
            "and general evidence-based health education. I cannot answer unrelated general trivia, coding, or non-health queries.\n\n"
            "If you have a question about a blood test, biomarker range, symptom red flags, or an uploaded medical report, ask away!"
        )

    elif intent == "report_overview":
        body = _build_report_overview_response(extracted_metrics, report_metadata, tone)

    elif intent == "scan_query" and has_scan:
        meta = scan_context.get("scan_metadata", {})
        triage = scan_context.get("triage", {})
        findings = scan_context.get("findings_breakdown", [])
        impression = scan_context.get("radiologist_impression_summary", "")
        doc_qs = scan_context.get("questions_for_doctor", [])

        parts = [f"### {meta.get('modality', 'Imaging')} Scan Context ({meta.get('body_region', 'Region')})"]
        if triage.get("is_emergency") and triage.get("emergency_message"):
            parts.append(f"**Urgent Triage Notice:** {triage['emergency_message']}")
        if "question" in q_low or "ask" in q_low:
            if doc_qs:
                parts.append("**Suggested Questions for Your Doctor:**\n" + "\n".join(f"- {q}" for q in doc_qs))
        elif "abnormal" in q_low or "urgent" in q_low or "finding" in q_low:
            flagged = [f for f in findings if f.get("category") in {"abnormal", "urgent", "unreviewed"}]
            if flagged:
                parts.append("**Key Highlighted Findings:**\n" + "\n".join(
                    f"- **[{f.get('category', '').upper()}]** {f.get('finding_text', '')}: {f.get('plain_english_explanation', '')}"
                    for f in flagged
                ))
            else:
                parts.append("No urgent or distinctly abnormal imaging findings were flagged in the extracted breakdown, though your ordering physician should confirm the complete report.")
        else:
            parts.append(f"**Radiologist Impression Summary:** {impression or triage.get('summary_headline', 'Summary not available.')}")
            if findings:
                parts.append("**Key Breakdown Points:**\n" + "\n".join(
                    f"- **{f.get('category', 'note').title()}**: {f.get('plain_english_explanation', f.get('finding_text', ''))}"
                    for f in findings[:4]
                ))
        body = "\n\n".join(parts)

    elif intent == "biomarker_relationship":
        parts = []
        target_set = set(active_biomarkers)
        matched_rel = None
        for group_set, explanation in BIOMARKER_RELATIONSHIP_GROUPS:
            if target_set & group_set:
                matched_rel = explanation
                break
        if matched_rel:
            parts.append("### How These Biomarkers Relate\n" + matched_rel)
        elif active_biomarkers:
            names_str = " and ".join(f"**{b}**" for b in active_biomarkers[:4])
            parts.append(
                f"### Connecting {names_str}\n"
                "Clinicians evaluate biomarkers together as patterns rather than isolated numbers so they can separate nutrition, "
                "hydration, organ clearance, or inflammatory shifts accurately."
            )
            for b in active_biomarkers[:3]:
                kb = _get_biomarker_kb_entry(b)
                parts.append(f"- **{b}**: {kb['definition']}")
        # Include any uploaded report observations for the referenced biomarkers
        report_obs = []
        for b in active_biomarkers:
            m = _match_report_metric(b, extracted_metrics)
            if m:
                report_obs.append(_format_metric_report_observation(m))
        if report_obs:
            parts.append("**In Your Uploaded Report:**\n" + "\n".join(f"- {obs}" for obs in report_obs))
        elif extracted_metrics:
            parts.append("Only biomarkers present in your uploaded report have personal values; general physiological connections are shown above.")
        else:
            parts.append("No report is loaded right now, so this explanation covers general medical physiology.")
        body = "\n\n".join(parts)

    elif intent == "doctor_questions":
        abnormal = [m for m in extracted_metrics if m.get("status") in {"Low", "High"} and not m.get("requires_review")]
        review = [m for m in extracted_metrics if _is_metric_unreviewed_or_missing(m)]
        qs: List[str] = []
        if abnormal:
            names = ", ".join(m["biomarker_name"] for m in abnormal[:4])
            qs.append(f"What is the most likely reason my **{names}** fell outside the reference range?")
            qs.append("Do these findings call for any confirmatory tests (such as iron studies, repeat CBC, or organ-panel follow-up)?")
        if review:
            rev_names = ", ".join(m["biomarker_name"] for m in review[:3])
            qs.append(f"Can we verify **{rev_names}** against the laboratory's printed sheet since extraction marked it for review/missing?")
        if active_biomarkers and not qs:
            bm = active_biomarkers[0]
            qs.append(f"How does **{bm}** fit alongside my symptoms, medications, and other panel markers?")
            qs.append(f"Should **{bm}** be monitored with a follow-up lab test, and on what timeline?")
        if not qs:
            qs = [
                "Which of my laboratory markers are most clinically meaningful given my age and medical history?",
                "Are any borderline results simply normal biological variation for me?",
                "What lifestyle adjustments or follow-up timing do you recommend?",
            ]
        body = "**Helpful Questions for Your Doctor:**\n" + "\n".join(f"- {q}" for q in qs)

    elif intent == "lifestyle_improvement":
        parts = []
        if active_biomarkers:
            bm = active_biomarkers[0]
            kb = _get_biomarker_kb_entry(bm)
            matched = _match_report_metric(bm, extracted_metrics)
            parts.append(f"### Supportive Lifestyle Habits for {bm}")
            if matched:
                parts.append(_format_metric_report_observation(matched))
            parts.append(f"**Evidence-Aligned Guidance:** {kb['lifestyle']}")
            parts.append(
                "*Safety note: Lifestyle habits complement—but never replace—physician assessment to find out **why** a lab result shifted before starting supplements or treatments.*"
            )
        elif active_topics and active_topics[0] in CLINICAL_TOPIC_KB:
            t = CLINICAL_TOPIC_KB[active_topics[0]]
            parts.append(f"### Supportive Habits: {t['title']}\n{t['next_steps']}")
        else:
            t = CLINICAL_TOPIC_KB["general_lifestyle"]
            parts.append(f"### {t['title']}\n{t['details']}\n\n{t['next_steps']}")
        body = "\n\n".join(parts)

    elif intent in {"biomarker_definition", "biomarker_low", "biomarker_high", "biomarker_status_or_meaning"} and active_biomarkers:
        bm = active_biomarkers[0]
        kb = _get_biomarker_kb_entry(bm)
        matched = _match_report_metric(bm, extracted_metrics)

        parts: List[str] = []
        prefix = _tone_prefix(tone, intent)
        if prefix:
            parts.append(prefix)

        if intent == "biomarker_definition":
            parts.append(f"### What Is {bm}?\n**General Medical Information:** {kb['definition']}")
            parts.append(f"**Why It Is Measured:** {kb['why_measured']}")
            if kb.get("relationship_note"):
                parts.append(f"**Related Markers:** {kb['relationship_note']}")
            if matched:
                parts.append("**In Your Uploaded Report:**\n" + _format_metric_report_observation(matched))
            elif not extracted_metrics:
                parts.append("*Note: No lab report is uploaded right now, so this is general educational information. Upload a report if you want me to check your personal value.*")
            else:
                parts.append(f"*Note: **{bm}** was not found in your currently loaded report.*")

        elif intent == "biomarker_low":
            parts.append(f"### Low {bm} — Clinical Meaning\n{kb['low_meaning']}")
            if kb.get("relationship_note"):
                parts.append(f"**Panel Context:** {kb['relationship_note']}")
            if matched:
                status = (matched.get("status") or "").strip()
                obs = _format_metric_report_observation(matched)
                if status == "Low":
                    parts.append("**In Your Uploaded Report:**\n" + obs)
                elif status in {"Normal", "High"}:
                    parts.append(
                        f"**In Your Uploaded Report:** Note that your own {bm} is currently **{matched.get('value')} {matched.get('unit', '')}** (Status: **{status}**, not Low)."
                    )
                else:
                    parts.append("**In Your Uploaded Report:**\n" + obs)
            else:
                parts.append("*Note: A single low value cannot diagnose a condition on its own—doctors confirm patterns with follow-up labs and medical history.*")
            parts.append("**Medical Guidance:** Discuss possible causes with your healthcare provider before starting supplements or medications.")

        elif intent == "biomarker_high":
            parts.append(f"### High / Elevated {bm} — Clinical Meaning\n{kb['high_meaning']}")
            if kb.get("relationship_note"):
                parts.append(f"**Panel Context:** {kb['relationship_note']}")
            if matched:
                status = (matched.get("status") or "").strip()
                obs = _format_metric_report_observation(matched)
                if status == "High":
                    parts.append("**In Your Uploaded Report:**\n" + obs)
                elif status in {"Normal", "Low"}:
                    parts.append(
                        f"**In Your Uploaded Report:** Note that your own {bm} is currently **{matched.get('value')} {matched.get('unit', '')}** (Status: **{status}**, not High)."
                    )
                else:
                    parts.append("**In Your Uploaded Report:**\n" + obs)
            else:
                parts.append("*Note: Mild elevations can sometimes be temporary (hydration, acute illness, exertion) and are evaluated in overall clinical context.*")
            parts.append("**Medical Guidance:** Review this finding with your physician alongside your symptoms and related lab tests.")

        else:
            # biomarker_status_or_meaning (e.g., "What about the platelet count?", "Is my Hemoglobin dangerous?")
            if matched:
                parts.append(f"### {bm} Assessment\n" + _format_metric_report_observation(matched))
                m_status = matched.get("status")
                if m_status == "Low":
                    parts.append(f"**What a Low Value Can Mean:** {kb['low_meaning']}")
                elif m_status == "High":
                    parts.append(f"**What a High Value Can Mean:** {kb['high_meaning']}")
                elif m_status == "Normal":
                    parts.append(f"**What This Marker Does:** {kb['definition']} Your value falls within the stated reference interval, though any ongoing symptoms still merit discussing with your doctor.")
                else:
                    parts.append(f"**General Role of {bm}:** {kb['definition']}")
                if kb.get("relationship_note"):
                    parts.append(f"**Related Markers:** {kb['relationship_note']}")
            else:
                parts.append(f"### {bm} Overview\n**General Medical Information:** {kb['definition']}")
                parts.append(f"**Low vs. High Significance:**\n- **If Low:** {kb['low_meaning']}\n- **If High:** {kb['high_meaning']}")
                if extracted_metrics:
                    parts.append(f"*Note: **{bm}** is not present in your loaded report, so no personal value is shown.*")
                else:
                    parts.append("*Note: No lab report is loaded in this session. Upload your report if you'd like me to inspect your specific measurement.*")

        body = "\n\n".join(parts)

    elif intent == "general_health_topic":
        topic_key = active_topics[0] if active_topics else "general_lifestyle"
        t = CLINICAL_TOPIC_KB.get(topic_key, CLINICAL_TOPIC_KB["general_lifestyle"])
        parts = [
            f"### {t['title']}\n{t['summary']}",
            f"**Clinical Context:** {t['details']}",
        ]
        # Connect any matching report metrics for this topic
        related_obs = []
        for km in t.get("key_markers", []):
            m = _match_report_metric(km, extracted_metrics)
            if m:
                related_obs.append("- " + _format_metric_report_observation(m))
        if related_obs:
            parts.append("**Relevant Values From Your Report:**\n" + "\n".join(related_obs))
        parts.append(f"**Next Steps:** {t['next_steps']}")
        body = "\n\n".join(parts)

    else:
        # Open-ended medical / fallback: transparent about Local Mode capabilities without generic template bluff
        parts = []
        parts.append(
            f"I received your question: *\"{raw_query}\"*."
        )
        if extracted_metrics:
            abn = [m for m in extracted_metrics if m.get("status") in {"Low", "High"} and not m.get("requires_review")]
            parts.append(
                f"In your currently loaded report (**{len(extracted_metrics)}** biomarkers extracted"
                + (f", **{len(abn)}** out of range: " + ", ".join(m["biomarker_name"] for m in abn[:5]) if abn else ", none clearly flagged out of range")
                + "), ask me specifically about any biomarker by name (e.g., *\"What is Hemoglobin?\"*, *\"Why is my Neutrophils high?\"*, or *\"Explain my report\"*)."
            )
        else:
            parts.append(
                "You can ask about specific laboratory tests (Hemoglobin, RBC, WBC, Platelets, MCV, Fasting Glucose, HbA1c, Cholesterol, Creatinine, eGFR, ALT, AST, TSH, Vitamins), "
                "how biomarkers relate to each other, or upload a report for personalized interpretation."
            )
        parts.append(
            f"*Mode Transparency:* {LOCAL_MODE_NOTE} For free-form medical reasoning beyond AXON's structured clinical knowledge base, switch to **Cloud AI Mode** in the top toggle with a Gemini API key configured."
        )
        body = "\n\n".join(parts)

    # 6. Prepend resolved conversation context note if pronouns were resolved
    final_response = f"{memory_tag}{body}".strip()

    # 7. Language & Mode Transparency footer (concise, honest)
    lang_clean = (language or "English").strip()
    if lang_clean != "English":
        lang_dict = MULTILINGUAL_SUMMARY_HEADERS.get(lang_clean)
        if lang_dict:
            final_response = (
                f"**{lang_dict['header']}** *({lang_clean} summary framing; detailed local clinical dialogue is currently in English — enable Cloud AI for full {lang_clean} conversation)*\n\n"
                + final_response
            )

    if engine_note:
        final_response += f"\n\n*{engine_note}*"
    elif intent not in {"greeting", "unrelated_non_medical", "open_medical_fallback"}:
        final_response += f"\n\n*{LOCAL_MODE_NOTE}*"

    return final_response, DISCLAIMER_TEXT
