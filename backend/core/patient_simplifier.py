from typing import List, Dict, Any

# Local multilingual dictionaries for patient summaries
MULTILINGUAL_SUMMARY_HEADERS = {
    "English": {
        "header": "AXON Patient Health Summary (Local Engine)",
        "all_normal": "All evaluated biomarkers are within their stated reference intervals. This does not rule out every medical condition.",
        "abnormal_intro": "Here is a clear breakdown of your lab report results in simple terms:",
        "normal_text": "is within your normal expected range",
        "low_text": "is lower than the expected normal range",
        "high_text": "is higher than the expected normal range",
        "disclaimer": "This summary is generated for educational understanding. Please discuss these findings with your doctor for diagnostic guidance."
    },
    "Tamil": {
        "header": "AXON நோயாளி சுகாதார சுருக்கம் (உள்ளூர் இன்ஜின்)",
        "all_normal": "நற்செய்தி! அனைத்து பரிசோதனை முடிவுகளும் இயல்பான வரம்பிற்குள் உள்ளன.",
        "abnormal_intro": "உங்கள் மருத்துவ சோதனையின் எளிய விளக்கக் குறிப்பு கீழே கொடுக்கப்பட்டுள்ளது:",
        "normal_text": "இயல்பான வரம்பிற்குள் உள்ளது",
        "low_text": "எதிர்பார்க்கப்பட்ட இயல்பான வரம்பை விட குறைவாக உள்ளது",
        "high_text": "எதிர்பார்க்கப்பட்ட இயல்பான வரம்பை விட அதிகமாக உள்ளது",
        "disclaimer": "இந்த சுருக்கம் கல்வி மற்றும் விழிப்புணர்வுக்காக வழங்கப்படுகிறது. மருத்துவ ஆலோசனைக்கு உங்கள் மருத்துவரை அணுகவும்."
    },
    "Hindi": {
        "header": "AXON रोगी स्वास्थ्य सारांश (लोकल इंजन)",
        "all_normal": "अच्छी खबर! सभी जांच परिणाम सामान्य सीमा के भीतर हैं।",
        "abnormal_intro": "आपकी लैब रिपोर्ट के परिणामों का सरल विवरण नीचे दिया गया है:",
        "normal_text": "सामान्य सीमा के भीतर है",
        "low_text": "सामान्य सीमा से कम है",
        "high_text": "सामान्य सीमा से अधिक है",
        "disclaimer": "यह सारांश केवल जानकारी के लिए है। सटीक निदान के लिए अपने डॉक्टर से परामर्श करें।"
    },
    "Telugu": {
        "header": "AXON పేషెంట్ హెల్త్ సారాంశం (లోకల్ ఇంజిన్)",
        "all_normal": "మంచి వార్త! పరీక్ష ఫలితాలన్నీ సాధారణ పరిమితిలోనే ఉన్నాయి.",
        "abnormal_intro": "మీ ల్యాబ్ నివేదిక వివరాల సులభమైన వివరణ ఇక్కడ ఉంది:",
        "normal_text": "సాధారణ పరిమితిలోనే ఉంది",
        "low_text": "సాధారణ పరిమితి కంటే తక్కువగా ఉంది",
        "high_text": "సాధారణ పరిమితి కంటే ఎక్కువగా ఉంది",
        "disclaimer": "ఈ వివరాలు అవగాహన కోసం మాత్రమే. చికిత్స కోసం మీ వైద్యుడిని సంప్రదించండి."
    },
    "Spanish": {
        "header": "Resumen de Salud del Paciente AXON (Motor Local)",
        "all_normal": "¡Buenas noticias! Todos los marcadores están dentro del rango normal.",
        "abnormal_intro": "Aquí tiene una explicación sencilla de los resultados de su informe médico:",
        "normal_text": "está dentro de su rango normal esperado",
        "low_text": "está por debajo del rango normal esperado",
        "high_text": "está por encima del rango normal esperado",
        "disclaimer": "Este resumen es solo para fines educativos. Consulte a su médico para obtener un diagnóstico formal."
    },
    "French": {
        "header": "Résumé de Santé AXON (Moteur Local)",
        "all_normal": "Bonne nouvelle! Tous les biomarqueurs sont dans les limites normales.",
        "abnormal_intro": "Voici une explication simple et claire de vos résultats d'analyse:",
        "normal_text": "est dans la plage normale attendue",
        "low_text": "est inférieur à la plage normale attendue",
        "high_text": "est supérieur à la plage normale attendue",
        "disclaimer": "Ce résumé est fourni à titre éducatif. Veuillez consulter votre médecin pour un avis médical."
    },
    "German": {
        "header": "AXON Patientengesundheitszusammenfassung (Lokaler Motor)",
        "all_normal": "Gute Nachrichten! Alle gemessenen Werte liegen im normalen Referenzbereich.",
        "abnormal_intro": "Hier ist eine einfache und verständliche Erklärung Ihrer Laborergebnisse:",
        "normal_text": "liegt im erwarteten normalen Bereich",
        "low_text": "liegt unter dem normalen Bereich",
        "high_text": "liegt über dem normalen Bereich",
        "disclaimer": "Diese Zusammenfassung dient nur zu Informationszwecken. Besprechen Sie die Ergebnisse mit Ihrem Arzt."
    }
}

# Biomarker plain English explanations database
BIOMARKER_EXPLANATIONS = {
    "Hemoglobin": "Hemoglobin is the iron-rich protein in red blood cells that carries oxygen from your lungs to your body.",
    "WBC": "White blood cells help the immune system respond to infections and other threats.",
    "Platelets": "Platelets are specialized blood cell fragments that help your blood clot to prevent bleeding.",
    "Fasting": "Fasting glucose measures the sugar level in your blood after an overnight fast.",
    "HbA1c": "HbA1c measures your average blood sugar levels over the past 2 to 3 months.",
    "Total Cholesterol": "Total cholesterol represents the overall amount of lipids circulating in your bloodstream.",
    "HDL": "HDL is commonly called 'good cholesterol'. It helps transport cholesterol back to the liver.",
    "LDL": "LDL is often called 'bad cholesterol' because high levels can form plaque in blood vessels.",
    "Triglycerides": "Triglycerides are a type of fat stored in your body for energy between meals.",
    "ALT": "ALT is an enzyme found mainly in the liver. Its blood level is one measurement used when assessing liver health.",
    "AST": "AST is an enzyme found in the liver, heart, and other tissues. Its level can be interpreted alongside other tests.",
    "Creatinine": "Creatinine is a waste product from normal muscle activity. Its blood level is one measure used to assess kidney function.",
    "TSH": "TSH is a hormone produced by the pituitary gland that helps regulate thyroid activity.",
    "C-Reactive Protein": "CRP is a blood protein that increases when there is active inflammation or infection in your body.",
    "RBC": "Red blood cells carry oxygen from your lungs to the rest of your body.",
    "Hematocrit": "Hematocrit measures the percentage of your blood volume made up of red blood cells.",
    "MCV": "MCV measures the average size of your red blood cells.",
    "MCH": "MCH measures the average amount of hemoglobin in each red blood cell.",
    "MCHC": "MCHC measures the average concentration of hemoglobin inside your red blood cells.",
    "Neutrophils": "Neutrophils are white blood cells that help your body fight infections.",
    "VLDL": "VLDL is a type of cholesterol particle that carries triglycerides through your bloodstream.",
    "Bilirubin": "Bilirubin is a yellow substance produced when old red blood cells are broken down.",
    "ALP": "Alkaline phosphatase is an enzyme found mainly in the liver and bones.",
    "Albumin": "Albumin is a protein made by the liver that helps maintain fluid balance in your bloodstream.",
    "Urea": "Urea is a waste product formed when your body breaks down protein and removed by the kidneys.",
    "BUN": "Blood urea nitrogen measures the amount of nitrogen in your blood that comes from urea.",
    "PLT": "Platelets are specialized blood cell fragments that help your blood clot to prevent bleeding.",
    "HCT": "Hematocrit (HCT) measures the percentage of your blood volume made up of red blood cells.",
    "NEU%": "Neutrophils are the most common type of white blood cell and respond rapidly to bacterial infection or inflammation.",
    "Lymphocytes": "Lymphocytes are white blood cells essential for adaptive and viral immune defense.",
    "LYM%": "Lymphocytes (LYM%) represent the percentage of immune lymphocytes among your white blood cells.",
    "Monocytes": "Monocytes are white blood cells that clear cellular debris and support tissue repair.",
    "MON%": "Monocytes (MON%) represent the percentage of monocyte immune cells in your blood.",
    "Eosinophils": "Eosinophils are white blood cells commonly activated in allergies, asthma, and parasitic defense.",
    "EOS%": "Eosinophils (EOS%) represent the percentage of eosinophil white blood cells.",
    "Basophils": "Basophils are a small subset of white blood cells involved in allergic and inflammatory signaling.",
    "BAS%": "Basophils (BAS%) represent the percentage of basophil white blood cells.",
    "RDW-CV": "RDW-CV measures variation in the size of your red blood cells.",
    "RDW-SD": "RDW-SD measures the width of your red blood cell size distribution in femtoliters.",
    "LYMA": "Absolute lymphocyte count (LYMA) measures the total number of circulating lymphocytes.",
    "GRAN": "Granulocytes (GRAN) include neutrophils, eosinophils, and basophils that combat infection and inflammation.",
    "ESR": "Erythrocyte sedimentation rate (ESR) is a general marker that increases when inflammation is present.",
    "Sodium": "Sodium is a vital electrolyte that helps regulate fluid balance, blood pressure, and nerve signaling.",
    "Potassium": "Potassium is a critical electrolyte required for normal heart rhythm and muscle function.",
    "EGFR": "Estimated glomerular filtration rate (eGFR) estimates how efficiently your kidneys filter blood.",
    "Base Excess": "Base excess reflects acid-base balance in your blood."
}

def generate_patient_summary_local(metrics: List[Dict[str, Any]], language: str = "English") -> str:
    """
    Generates a patient-friendly summary locally using template interpolation.
    Supports English, Tamil, Hindi, Telugu, Spanish, French, and German.
    """
    lang_dict = MULTILINGUAL_SUMMARY_HEADERS.get(language, MULTILINGUAL_SUMMARY_HEADERS["English"])
    
    abnormal_metrics = [
        m for m in metrics 
        if m.get("status") in ["Low", "High"] 
        and m.get("value") is not None 
        and not m.get("requires_review")
    ]
    unreviewed_metrics = [
        m for m in metrics 
        if m.get("requires_review") or m.get("status", "").startswith("Unreviewed") or m.get("status") in ["Unparseable / Missing"]
    ]
    
    summary_lines = [f"### {lang_dict['header']}\n"]

    if not abnormal_metrics and not unreviewed_metrics:
        summary_lines.append(f"{lang_dict['all_normal']}\n")
    elif abnormal_metrics:
        summary_lines.append(f"{lang_dict['abnormal_intro']}\n")
        for m in abnormal_metrics:
            name = m["biomarker_name"]
            val = m["value"]
            unit = m["unit"]
            status = m["status"]
            status_text = lang_dict["low_text"] if status == "Low" else lang_dict["high_text"]
            
            expl = BIOMARKER_EXPLANATIONS.get(
                name,
                f"{name} is a laboratory measurement used to help assess your health. Its meaning depends on your overall clinical context."
            )
            
            line = f"- **{name}** ({val} {unit}) {status_text}. {expl}"
            summary_lines.append(line)

    if unreviewed_metrics:
        unrev_names = ", ".join([m["biomarker_name"] for m in unreviewed_metrics])
        summary_lines.append(f"\n*Clinical Notice: The following metrics require physician review due to unverified units or unclear values: {unrev_names}.*")

    summary_lines.append(f"\n*{lang_dict['disclaimer']}*")
    return "\n".join(summary_lines)
