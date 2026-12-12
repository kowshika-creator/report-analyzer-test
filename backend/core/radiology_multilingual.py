import re
from typing import Dict, Any, List, Tuple


SUPPORTED_OFFLINE_LANGUAGES = {"English", "Tamil", "Hindi", "Telugu", "Spanish", "French", "German"}


# Localized framing labels and safety notices (glossary-based, offline, deterministic)
RADIOLOGY_UI_TRANSLATIONS: Dict[str, Dict[str, str]] = {
    "Tamil": {
        "notice_banner": "AI/சொற்களஞ்சிய அடிப்படையிலான உள்ளூர் மொழிபெயர்ப்பு (நிறுவன உறுதிப்படுத்தலுக்கு அசல் ஆங்கில அறிக்கையைப் பார்க்கவும்).",
        "report_headline_prefix": "எழுதப்பட்ட கதிரியக்க அறிக்கை (தமிழ் சொற்களஞ்சிய விளக்கம்):",
        "image_headline_notice": "ஸ்கேன் படம் உள்ளூரில் சரிபார்க்கப்பட்டது — ஆஃப்லைனில் தானியங்கி பட நோயறிதல் செய்யப்படவில்லை.",
        "cat_urgent": "அவசர கவனம் தேவை",
        "cat_abnormal": "குறிப்பிடத்தக்க கண்டுபிடிப்பு",
        "cat_incidental": "தற்செயலான கண்டுபிடிப்பு",
        "cat_normal": "இயல்பானது / விலக்கப்பட்டது",
        "cat_unreviewed": "மதிப்பாய்வு செய்யப்படவில்லை",
        "expl_urgent": "அசல் ஆங்கில அறிக்கையில் அவசரக் கவனம் தேவைப்படும் சொல் உள்ளது. உடனடியாக மருத்துவரை அணுகவும்.",
        "expl_abnormal": "அசல் ஆங்கில அறிக்கையில் கவனம் தேவைப்படும் மாற்றம் குறிப்பிடப்பட்டுள்ளது. உங்கள் மருத்துவருடன் ஆலோசிக்கவும்.",
        "expl_incidental": "அசல் அறிக்கையில் பொதுவாக லேசான/தற்செயலான குறிப்பு உள்ளது. உங்கள் மருத்துவரிடம் உறுதிப்படுத்தவும்.",
        "expl_normal": "அசல் அறிக்கையில் இந்தப் பகுதி இயல்பானது அல்லது அந்தப் பிரச்சனை இல்லை என்று குறிப்பிடப்பட்டுள்ளது.",
        "impression_prefix": "அசல் ஆங்கில கதிரியக்க நிபுணர் முடிவு மாற்றமின்றி பாதுகாக்கப்பட்டது",
        "no_offline_dx": "ஆஃப்லைன் பயன்முறையில் X-ray, CT, MRI அல்லது Ultrasound படங்களை தானியங்கியாக நோயறிதல் செய்ய முடியாது; தகுதியான கதிரியக்க நிபுணரின் மதிப்பாய்வு அவசியம்.",
        "questions": [
            "என் அசல் ஆங்கில கதிரியக்க அறிக்கையில் உள்ள முடிவுகள் என் அறிகுறிகளுடன் எவ்வாறு தொடர்புடையவை?",
            "மேலும் சோதனைகள் அல்லது பின்தொடர் ஸ்கேன் தேவையா?",
        ],
    },
    "Hindi": {
        "notice_banner": "ऑफ़लाइन क्लिनिकल शब्दावली-आधारित व्याख्या (सटीक पुष्टि के लिए मूल अंग्रेज़ी रिपोर्ट देखें)।",
        "report_headline_prefix": "लिखित रेडियोलॉजी रिपोर्ट (हिन्दी शब्दावली व्याख्या):",
        "image_headline_notice": "स्कैन छवि स्थानीय रूप से जाँची गई — ऑफ़लाइन स्वचालित छवि निदान नहीं किया गया।",
        "cat_urgent": "तत्काल चिकित्सकीय ध्यान आवश्यक",
        "cat_abnormal": "महत्वपूर्ण / असामान्य निष्कर्ष",
        "cat_incidental": "आकस्मिक (सामान्यतः सौम्य) निष्कर्ष",
        "cat_normal": "सामान्य / अनुपस्थित",
        "cat_unreviewed": "समीक्षा शेष",
        "expl_urgent": "मूल अंग्रेज़ी रिपोर्ट में तत्काल मूल्यांकन योग्य निष्कर्ष दर्ज है। कृपया तुरंत चिकित्सक से संपर्क करें।",
        "expl_abnormal": "मूल अंग्रेज़ी रिपोर्ट में चिकित्सीय ध्यान देने योग्य निष्कर्ष दर्ज है। अपने डॉक्टर से परामर्श करें।",
        "expl_incidental": "मूल रिपोर्ट में एक सामान्य आकस्मिक टिप्पणी दर्ज है। अपने डॉक्टर से इसकी पुष्टि करें।",
        "expl_normal": "मूल रिपोर्ट के अनुसार यह भाग सामान्य है या संबंधित स्थिति नहीं पाई गई है।",
        "impression_prefix": "मूल अंग्रेज़ी रेडियोलॉजिस्ट इंप्रेशन बिना बदलाव के सुरक्षित है",
        "no_offline_dx": "ऑफ़लाइन मोड में X-ray, CT, MRI या Ultrasound छवियों का स्वचालित निदान उपलब्ध नहीं है; योग्य रेडियोलॉजिस्ट की समीक्षा आवश्यक है।",
        "questions": [
            "मेरी मूल रेडियोलॉजी रिपोर्ट के निष्कर्ष मेरे लक्षणों से कैसे संबंधित हैं?",
            "क्या आगे कोई अतिरिक्त जांच या फॉलो-अप स्कैन आवश्यक है?",
        ],
    },
    "Telugu": {
        "notice_banner": "ఆఫ్‌లైన్ క్లినికల్ పదకోశం ఆధారిత వివరణ (ఖచ్చితమైన నిర్ధారణ కోసం అసలు ఆంగ్ల నివేదికను చూడండి).",
        "report_headline_prefix": "వ్రాతపూర్వక రేడియాలజీ నివేదిక (తెలుగు పదకోశ వివరణ):",
        "image_headline_notice": "స్కాన్ చిత్రం స్థానికంగా తనిఖీ చేయబడింది — ఆఫ్‌లైన్ స్వయంచాలక చిత్ర నిర్ధారణ జరగలేదు.",
        "cat_urgent": "తక్షణ వైద్య పరీక్ష అవసరం",
        "cat_abnormal": "ముఖ్యమైన / అసాధారణ అంశం",
        "cat_incidental": "యాదృచ్ఛిక అంశం",
        "cat_normal": "సాధారణం / లేదు అని నిర్ధారించబడింది",
        "cat_unreviewed": "సమీక్షించబడలేదు",
        "expl_urgent": "అసలు ఆంగ్ల నివేదికలో తక్షణ వైద్య సలహా అవసరమైన అంశం ఉంది. వెంటనే వైద్యుడిని సంప్రదించండి.",
        "expl_abnormal": "అసలు ఆంగ్ల నివేదికలో వైద్య పరిశీలన అవసరమైన మార్పు నమోదైంది. మీ వైద్యుడితో చర్చించండి.",
        "expl_incidental": "అసలు నివేదికలో సాధారణమైన యాదృచ్ఛిక గమనిక ఉంది. మీ వైద్యుడితో నిర్ధారించుకోండి.",
        "expl_normal": "అసలు నివేదిక ప్రకారం ఈ భాగం సాధారణంగా ఉంది లేదా ఆ సమస్య కనుగొనబడలేదు.",
        "impression_prefix": "అసలు ఆంగ్ల రేడియాలజిస్ట్ అభిప్రాయం మార్పు లేకుండా భద్రపరచబడింది",
        "no_offline_dx": "ఆఫ్‌లైన్ మోడ్‌లో X-ray, CT, MRI లేదా Ultrasound చిత్రాలకు స్వయంచాలక నిర్ధారణ అందుబాటులో లేదు; అర్హత కలిగిన రేడియాలజిస్ట్ సమీక్ష తప్పనిసరి.",
        "questions": [
            "నా అసలు రేడియాలజీ నివేదికలోని అంశాలు నా లక్షణాలకు ఎలా సంబంధం కలిగి ఉన్నాయి?",
            "తదుపరి పరీక్షలు లేదా ఫాలో-అప్ స్కాన్ అవసరమా?",
        ],
    },
    "Spanish": {
        "notice_banner": "Explicación sin conexión basada en glosario clínico (verifique siempre con el informe original en inglés).",
        "report_headline_prefix": "Informe radiológico escrito (glosario clínico en español):",
        "image_headline_notice": "Imagen verificada localmente — NO se realizó diagnóstico visual automático sin conexión.",
        "cat_urgent": "Atención urgente recomendada",
        "cat_abnormal": "Hallazgo relevante / anormal",
        "cat_incidental": "Hallazgo incidental",
        "cat_normal": "Normal / Descartado",
        "cat_unreviewed": "Sin revisión médica",
        "expl_urgent": "El informe original en inglés describe un hallazgo que requiere evaluación médica pronta.",
        "expl_abnormal": "El informe original en inglés señala un hallazgo que debe comentarse con su médico.",
        "expl_incidental": "El informe original menciona una observación incidental frecuente; confírmela con su médico.",
        "expl_normal": "El informe original indica anatomía normal o ausencia de la alteración evaluada.",
        "impression_prefix": "Impresión original del radiólogo conservada textualmente en inglés",
        "no_offline_dx": "El modo sin conexión no diagnostica imágenes de rayos X, TC, RM o ultrasonido; se requiere interpretación de un radiólogo.",
        "questions": [
            "¿Cómo se relacionan los hallazgos de mi informe radiológico con mis síntomas?",
            "¿Se recomienda algún estudio adicional o seguimiento?",
        ],
    },
    "French": {
        "notice_banner": "Explication hors ligne basée sur un glossaire clinique (référez-vous toujours au rapport original en anglais).",
        "report_headline_prefix": "Compte rendu radiologique écrit (glossaire clinique en français) :",
        "image_headline_notice": "Image vérifiée localement — AUCUN diagnostic visuel automatique effectué hors ligne.",
        "cat_urgent": "Attention médicale urgente recommandée",
        "cat_abnormal": "Anomalie / observation notable",
        "cat_incidental": "Découverte fortuite",
        "cat_normal": "Normal / Écarté",
        "cat_unreviewed": "Non interprété médicalement",
        "expl_urgent": "Le rapport original en anglais signale un élément nécessitant une évaluation médicale rapide.",
        "expl_abnormal": "Le rapport original en anglais décrit une observation à discuter avec votre médecin.",
        "expl_incidental": "Le rapport original note un élément fortuit courant ; confirmez son importance avec votre médecin.",
        "expl_normal": "Le rapport original indique un aspect normal ou l'absence d'anomalie aiguë sur ce point.",
        "impression_prefix": "Conclusion originale du radiologue conservée mot pour mot en anglais",
        "no_offline_dx": "Le mode hors ligne n'établit pas de diagnostic sur les images (radiographie, scanner, IRM, échographie) ; l'avis d'un radiologue est indispensable.",
        "questions": [
            "Comment les résultats du compte rendu correspondent-ils à mes symptômes ?",
            "Un contrôle ou un examen complémentaire est-il nécessaire ?",
        ],
    },
    "German": {
        "notice_banner": "Offline-Erklärung auf Basis eines klinischen Glossars (maßgeblich bleibt der englische Originalbefund).",
        "report_headline_prefix": "Schriftlicher Radiologiebefund (deutsches klinisches Glossar):",
        "image_headline_notice": "Bild lokal technisch geprüft — offline wurde KEINE automatische Bilddiagnose erstellt.",
        "cat_urgent": "Dringende ärztliche Abklärung empfohlen",
        "cat_abnormal": "Abklärungsbedürftiger Befund",
        "cat_incidental": "Zufallsbefund",
        "cat_normal": "Normal / Ausgeschlossen",
        "cat_unreviewed": "Nicht medizinisch befundet",
        "expl_urgent": "Der englische Originalbericht enthält einen dringlichen Hinweis; bitte suchen Sie zeitnah ärztlichen Rat.",
        "expl_abnormal": "Der englische Originalbericht beschreibt einen auffälligen Befund, den Sie ärztlich besprechen sollten.",
        "expl_incidental": "Der Originalbericht erwähnt einen häufigen Nebenbefund; bitte ärztlich einordnen lassen.",
        "expl_normal": "Der Originalbericht beschreibt hier einen unauffälligen Befund bzw. schließt eine akute Veränderung aus.",
        "impression_prefix": "Originaler englischer Radiologie-Beurteilungstext unverändert erhalten",
        "no_offline_dx": "Im Offline-Modus erfolgt keine automatische Bilddiagnose von Röntgen-, CT-, MRT- oder Ultraschallbildern; eine radiologische Befundung ist erforderlich.",
        "questions": [
            "Wie hängen die Befunde meines Radiologieberichts mit meinen Beschwerden zusammen?",
            "Sind weitere Untersuchungen oder Verlaufskontrollen empfehlenswert?",
        ],
    },
}


# Structured clinical radiology glossary across all 6 offline languages
RADIOLOGY_TERM_TRANSLATIONS: List[Tuple[str, Dict[str, str]]] = [
    ("pneumothorax", {
        "Tamil": "நியூமோதோராக்ஸ் (நுரையீரலைச் சுற்றி காற்று)",
        "Hindi": "न्यूमोथोरैक्स (फेफड़े के बाहर हवा का जमाव)",
        "Telugu": "న్యూమోథొరాక్స్ (ఊపిరితిత్తి చుట్టూ గాలి చేరడం)",
        "Spanish": "neumotórax (aire en el espacio pleural)",
        "French": "pneumothorax (présence d'air autour du poumon)",
        "German": "Pneumothorax (Luftansammlung im Brustfellspalt)",
    }),
    ("pleural effusion", {
        "Tamil": "ப்ளூரல் எஃப்யூஷன் (நுரையீரல் உறையில் திரவம்)",
        "Hindi": "प्ल्यूरल इफ्यूजन (फेफड़ों के चारों ओर द्रव)",
        "Telugu": "ప్లూరల్ ఎఫ్యూషన్ (ఊపిరితిత్తుల చుట్టూ ద్రవం)",
        "Spanish": "derrame pleural (líquido alrededor del pulmón)",
        "French": "épanchement pleural (liquide autour du poumon)",
        "German": "Pleuraerguss (Flüssigkeit um die Lunge)",
    }),
    ("consolidation", {
        "Tamil": "நுரையீரல் திசு அடர்த்தி (கன்சாலிடேஷன்)",
        "Hindi": "फेफड़े का कंसोलिडेशन (द्रव या संक्रमण से सघन क्षेत्र)",
        "Telugu": "కన్సాలిడేషన్ (ఊపిరితిత్తి కణజాలం దట్టంగా మారడం)",
        "Spanish": "consolidación pulmonar",
        "French": "condensation pulmonaire",
        "German": "Lungenkonsolidierung (Verdichtung des Lungengewebes)",
    }),
    ("cardiomegaly", {
        "Tamil": "கார்டியோமெகலி (இதய நிழல் பெரிதாக இருத்தல்)",
        "Hindi": "कार्डियोमेगाली (हृदय का आकार सामान्य से बड़ा दिखना)",
        "Telugu": "కార్డియోమెగలీ (గుండె పరిమాణం పెరిగి కనిపించడం)",
        "Spanish": "cardiomegalia (silueta cardíaca aumentada)",
        "French": "cardiomégalie (augmentation de la taille du cœur)",
        "German": "Kardiomegalie (vergrößerte Herzsilhouette)",
    }),
    ("disc herniation", {
        "Tamil": "முதுகெலும்பு வட்டு பிதுக்கம் (Disc Herniation)",
        "Hindi": "डिस्क हर्निएशन (रीढ़ की डिस्क का बाहर निकलना)",
        "Telugu": "డిస్క్ హెర్నియేషన్ (వెన్నెముక డిస్క్ ఉబ్బడం)",
        "Spanish": "hernia discal",
        "French": "hernie discale",
        "German": "Bandscheibenvorfall (Diskushernie)",
    }),
    ("foraminal narrowing", {
        "Tamil": "நரம்பு வழி சுருக்கம் (Foraminal Narrowing)",
        "Hindi": "फोरामिनल नैरोइंग (नस निकलने के मार्ग का संकुचन)",
        "Telugu": "ఫొరామినల్ సంకుచితం (నరాల మార్గం సన్నబడటం)",
        "Spanish": "estrechamiento foraminal",
        "French": "rétrécissement foraminal",
        "German": "Foramenstenose (Einengung des Nervenaustrittskanals)",
    }),
    ("spinal canal stenosis", {
        "Tamil": "முதுகுத் தண்டுவடக் கால்வாய் சுருக்கம்",
        "Hindi": "स्पाइनल कैनाल स्टेनोसिस (रीढ़ की नली का संकुचन)",
        "Telugu": "స్పైనల్ కెనాల్ స్టెనోసిస్",
        "Spanish": "estenosis del canal espinal",
        "French": "sténose du canal rachidien",
        "German": "Spinalkanalstenose",
    }),
    ("fracture", {
        "Tamil": "எலும்பு முறிவு (Fracture)",
        "Hindi": "फ्रैक्चर (हड्डी टूटना)",
        "Telugu": "ఎముక విరుగుట (Fracture)",
        "Spanish": "fractura ósea",
        "French": "fracture osseuse",
        "German": "Fraktur (Knochenbruch)",
    }),
    ("simple hepatic cyst", {
        "Tamil": "கல்லீரல் எளிய நீர்க்கட்டி",
        "Hindi": "साधारण हेपेटिक सिस्ट (लिवर की सामान्य पानी की थैली)",
        "Telugu": "సాధారణ హెపాటిక్ తిత్తి (కాలేయపు నీటి తిత్తి)",
        "Spanish": "quiste hepático simple",
        "French": "kyste hépatique simple",
        "German": "einfache Leberzyste",
    }),
    ("nodule", {
        "Tamil": "சிறிய கட்டி / நாட்யூல் (Nodule)",
        "Hindi": "नोड्यूल (छोटी गांठ/बिंदु)",
        "Telugu": "నాడ్యూల్ (చిన్న గడ్డ)",
        "Spanish": "nódulo",
        "French": "nodule",
        "German": "Rundherd / Knötchen (Nodus)",
    }),
]


def _preserve_measurements_note(statement: str) -> str:
    """Extract numeric measurements with units verbatim so localization never alters quantities."""
    nums = re.findall(r"\b\d+(?:\.\d+)?\s*(?:cm|mm|mL|ml|HU|kVp|mAs|%)\b|\b[CTLS]\d(?:-[CTLS]?\d)?\b", statement)
    if not nums:
        return ""
    unique = []
    for n in nums:
        if n not in unique:
            unique.append(n)
    return ", ".join(unique[:4])


def localize_radiology_result_offline(result: Dict[str, Any], language: str = "English") -> Dict[str, Any]:
    """
    Phase 2 Structured Offline Clinical Glossary & Phrase Localization.
    - Leaves English payloads untouched cleanly.
    - For Tamil, Hindi, Telugu, Spanish, French, German:
      * NEVER removes, overwrites, or alters verbatim English radiologist findings or impression.
      * Preserves negations, numerical measurements, and units identically.
      * Clearly labels explanations as offline glossary-based clinical guidance.
    """
    lang = (language or "English").strip()
    if lang == "English" or lang not in RADIOLOGY_UI_TRANSLATIONS:
        return result

    t = RADIOLOGY_UI_TRANSLATIONS[lang]
    localized = dict(result)
    input_cls = result.get("input_classification")

    # Preserve triage headline + prepend clear glossary notice
    triage = dict(result.get("triage") or {})
    orig_headline = triage.get("summary_headline", "")
    if input_cls == "written_radiology_report":
        triage["summary_headline"] = f"{t['report_headline_prefix']} {orig_headline}"
    else:
        triage["summary_headline"] = f"{t['image_headline_notice']} ({orig_headline})"

    if triage.get("is_emergency") and triage.get("emergency_message"):
        triage["emergency_message"] = f"[{t['cat_urgent']}] {triage['emergency_message']}"
    localized["triage"] = triage

    # Findings breakdown: preserve verbatim `finding_text`, enrich plain_english_explanation cleanly
    new_findings: List[Dict[str, str]] = []
    for f in result.get("findings_breakdown", []):
        cat = f.get("category", "unreviewed")
        raw_stmt = f.get("finding_text", "")
        orig_expl = f.get("plain_english_explanation", "")
        cat_label = t.get(f"cat_{cat}", cat)
        cat_expl = t.get(f"expl_{cat}") or t.get("expl_unreviewed") or t["no_offline_dx"]

        matched_terms: List[str] = []
        s_low = raw_stmt.lower()
        for eng_term, lang_map in RADIOLOGY_TERM_TRANSLATIONS:
            if eng_term in s_low and lang in lang_map:
                matched_terms.append(f"{eng_term} = {lang_map[lang]}")

        # Preserve negation & measurements explicitly verbatim
        neg_flag = bool(re.search(r"\b(no|negative\s+for|without|clear|unremarkable|normal)\b", s_low))
        neg_note = " | Negation preserved (No / Absent / Normal)" if neg_flag else ""
        meas = _preserve_measurements_note(raw_stmt)
        meas_note = f" | Measurements: {meas}" if meas else ""
        term_note = f" | Glossary: {'; '.join(matched_terms[:3])}" if matched_terms else ""

        item = dict(f)
        item["finding_text"] = raw_stmt  # Authoritative English finding preserved verbatim
        item["plain_english_explanation"] = (
            f"[{lang} Glossary · {cat_label}] {cat_expl}{term_note}{meas_note}{neg_note} "
            f"(Original English reference: {orig_expl})"
        )
        new_findings.append(item)

    localized["findings_breakdown"] = new_findings

    # Authoritative Impression preserved verbatim alongside target-language notice
    orig_impression = result.get("radiologist_impression_summary", "")
    if input_cls == "written_radiology_report":
        localized["radiologist_impression_summary"] = (
            f"{t['notice_banner']}\n[{t['impression_prefix']}] {orig_impression}"
        )
    else:
        localized["radiologist_impression_summary"] = (
            f"{t['no_offline_dx']} ({orig_impression})"
        )

    if result.get("limitation_reason"):
        localized["limitation_reason"] = f"{t['no_offline_dx']} [{result['limitation_reason']}]"

    localized["questions_for_doctor"] = t["questions"] + list(result.get("questions_for_doctor", []))[:2]
    localized["analysis_mode"] = f"{result.get('analysis_mode', 'AXON Local Engine')} + {lang} Offline Glossary"
    localized["analysis_scope"] = f"{t['notice_banner']} {result.get('analysis_scope', '')}".strip()

    return localized
