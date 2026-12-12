from typing import List, Dict, Any

def evaluate_disease_risk_patterns(metrics: List[Dict[str, Any]]) -> List[str]:
    """
    AXON Disease Risk Pattern Engine:
    Combines trained local Machine Learning model predictions (`ml/axon_ml_weights.json`)
    with deterministic, explainable clinical decision trees.
    Outputs non-diagnostic pattern indicators with explicit recommendation to consult healthcare providers.
    Abnormal laboratory findings are clearly distinguished from disease predictions.
    """
    if not metrics:
        return ["No clinically evaluated biomarkers available for pattern recognition."]

    patterns = []
    ml_detected_keys = set()

        # 1. Experimental ML predictions temporarily disabled.
    # The current model uses synthetic training data and is not clinically validated.
    # Keep deterministic, explainable rules active for patient-facing findings.
    # ML source code and trained weights are preserved.

    # 2. Deterministic Rule-Based Clinical Verification (Never bypassed by ML output!)
    valid_metrics = [
        m for m in metrics 
        if m.get("value") is not None 
        and not m.get("requires_review") 
        and (m.get("status") in ["Low", "High", "Normal"] or m.get("status") is None)
    ]
    
    if not valid_metrics and not patterns:
        return ["No clinically evaluated biomarkers available for pattern recognition."]

    m_map = {m["biomarker_name"].lower(): m for m in valid_metrics}

    # Helper to check if analyte was already covered by positive ML prediction
    def already_covered_by_ml(*keys):
        return any(k in ml_detected_keys for k in keys)

    # A. Glycemia / Diabetes Panel
    if not already_covered_by_ml("Prediabetes_Diabetes_Risk"):
        fbs = m_map.get("fasting") or m_map.get("fasting glucose") or m_map.get("glucose")
        hba1c = m_map.get("hba1c")
        if fbs or hba1c:
            f_val = fbs["value"] if fbs else 0.0
            a_val = hba1c["value"] if hba1c else 0.0
            if f_val >= 126.0 or a_val >= 6.5:
                patterns.append(
                    "Elevated Glycemic Pattern: Fasting glucose (>= 126 mg/dL) or HbA1c (>= 6.5%) indicates diabetic range values requiring clinical evaluation with your healthcare professional."
                )
            elif (100.0 <= f_val < 126.0) or (5.7 <= a_val < 6.5):
                patterns.append(
                    "Prediabetes Risk Indicator: Measured glucose or HbA1c values fall within the prediabetes range (Fasting 100-125 mg/dL or HbA1c 5.7-6.4%). Discuss glycemic monitoring with your doctor."
                )

    # B. Lipid Profile Panel
    if not already_covered_by_ml("Dyslipidemia_Cardiovascular_Risk"):
        chol = m_map.get("total cholesterol") or m_map.get("cholesterol")
        ldl = m_map.get("ldl")
        hdl = m_map.get("hdl")
        trig = m_map.get("triglycerides")
        if chol or ldl or trig:
            c_val = chol["value"] if chol else 0.0
            l_val = ldl["value"] if ldl else 0.0
            h_val = hdl["value"] if hdl else 99.0
            t_val = trig["value"] if trig else 0.0
            if c_val >= 200.0 or l_val >= 130.0 or t_val >= 150.0 or h_val < 40.0:
                patterns.append(
                    "Dyslipidemia / Lipid Risk Profile: Elevated cholesterol (>= 200 mg/dL), LDL (>= 130 mg/dL), or triglycerides (>= 150 mg/dL) detected. This pattern is associated with cardiovascular health risk. Review dietary and exercise plans with a physician."
                )

    # C. Hematology / Red Cell & Anemia Panel
    if not already_covered_by_ml("Anemia_Microcytic_Risk"):
        hb = m_map.get("hemoglobin") or m_map.get("hb")
        hct = m_map.get("hematocrit") or m_map.get("hct")
        rbc = m_map.get("rbc")
        mcv = m_map.get("mcv")
        mch = m_map.get("mch")
        rdw = m_map.get("rdw-cv")

        hb_low = hb and (hb.get("status") == "Low" or (hb.get("status") is None and hb["value"] < 12.0))
        hb_high = hb and (hb.get("status") == "High" or (hb.get("status") is None and hb["value"] > 17.5))
        hct_high = hct and (hct.get("status") == "High" or (hct.get("status") is None and hct["value"] > 52.0))
        rbc_high = rbc and (rbc.get("status") == "High" or (rbc.get("status") is None and rbc["value"] > 6.0))

        if hb_low:
            h_val = hb["value"]
            m_val = mcv["value"] if mcv else 90.0
            sub_type = "microcytic" if m_val < 80.0 else ("macrocytic" if m_val > 100.0 else "normocytic")
            rdw_note = f" Elevated RDW-CV ({rdw['value']}%) suggests increased red cell size variation." if (rdw and (rdw.get("status") == "High" or rdw["value"] > 14.5)) else ""
            patterns.append(
                f"Anemia Risk Pattern ({sub_type}): Hemoglobin ({h_val} {hb.get('unit', 'g/dL')}) is below reference bounds.{rdw_note} Low hemoglobin reduces oxygen-carrying capacity and warrants clinical evaluation (e.g., iron studies, B12/folate, or nutritional review)."
            )
        elif (hct and hct.get("status") == "Low") or (rbc and rbc.get("status") == "Low"):
            patterns.append(
                "Reduced Red Cell Indices Pattern: Hematocrit or RBC count is below reference bounds. Discuss with your physician to assess hydration status or early anemia."
            )

        if hb_high or hct_high or rbc_high:
            patterns.append(
                "Elevated Red Cell Mass / Hemoconcentration Pattern: Hemoglobin, RBC, or Hematocrit is above the upper reference bound. Possible non-diagnostic contributors include dehydration, smoking, high-altitude adaptation, or secondary erythrocytosis; review with your clinician."
            )

        if not hb_low and mcv:
            if mcv.get("status") == "Low" or (mcv.get("status") is None and mcv["value"] < 80.0):
                patterns.append(
                    f"Microcytosis Finding (Small Red Blood Cells): MCV ({mcv['value']} {mcv.get('unit', 'fL')}) is below reference bounds, which can occur with early iron deficiency or thalassemia trait even before hemoglobin drops."
                )
            elif mcv.get("status") == "High" or (mcv.get("status") is None and mcv["value"] > 100.0):
                patterns.append(
                    f"Macrocytosis Finding (Enlarged Red Blood Cells): MCV ({mcv['value']} {mcv.get('unit', 'fL')}) is elevated above reference bounds, warranting review of Vitamin B12, folate, liver health, or medication effects."
                )

    # D. Platelet Count / Bleeding & Clotting Risk Indicators
    plt = m_map.get("platelets") or m_map.get("plt")
    if plt:
        p_val = plt["value"]
        p_status = plt.get("status")
        if p_status == "Low" or (p_status is None and p_val < 150.0):
            patterns.append(
                f"Thrombocytopenia Finding (Low Platelet Count indicator): Measured platelets ({p_val} {plt.get('unit', '10^3/uL')}) are below reference bounds. Low platelets may impair normal blood clotting and require clinical review."
            )
        elif p_status == "High" or (p_status is None and p_val > 450.0):
            patterns.append(
                f"Thrombocytosis Finding (Elevated Platelet Count indicator): Measured platelets ({p_val} {plt.get('unit', '10^3/uL')}) exceed the reference limit (450 10^3/uL or printed report bound). Can reflect reactive inflammation, iron deficiency, or primary marrow elevation; consult your doctor."
            )

    # E. Electrolytes Panel (Potassium & Sodium)
    pot = m_map.get("potassium") or m_map.get("k+")
    if pot:
        k_val = pot["value"]
        if k_val > 5.0:
            patterns.append(
                f"Elevated Serum Potassium Finding (Hyperkalemia indicator): Measured potassium ({k_val} {pot.get('unit', 'mEq/L')}) exceeds standard reference limits (3.5-5.0 mEq/L). Elevated potassium can affect cardiac rhythm; prompt medical consultation is advised."
            )
        elif k_val < 3.5:
            patterns.append(
                f"Low Serum Potassium Finding (Hypokalemia indicator): Measured potassium ({k_val} {pot.get('unit', 'mEq/L')}) is below standard reference limits (3.5-5.0 mEq/L). Consult your healthcare provider."
            )

    sod = m_map.get("sodium") or m_map.get("na+")
    if sod:
        na_val = sod["value"]
        if na_val > 145.0:
            patterns.append(
                f"Elevated Serum Sodium Finding (Hypernatremia indicator): Measured sodium ({na_val} {sod.get('unit', 'mEq/L')}) is elevated (> 145 mEq/L), indicating possible fluid deficit or electrolyte imbalance."
            )
        elif na_val < 135.0:
            patterns.append(
                f"Low Serum Sodium Finding (Hyponatremia indicator): Measured sodium ({na_val} {sod.get('unit', 'mEq/L')}) is below reference bounds (< 135 mEq/L). Consult your physician."
            )

    # F. Thyroid Profile Panel
    if not already_covered_by_ml("Hypothyroidism_Risk"):
        tsh = m_map.get("tsh")
        if tsh:
            t_val = tsh["value"]
            if t_val > 4.5:
                patterns.append(
                    "Subclinical / Overt Hypothyroidism Indicator: Elevated TSH (> 4.5 uIU/mL) suggests reduced thyroid gland hormone secretion. Discuss thyroid function testing with your doctor."
                )
            elif t_val < 0.4:
                patterns.append(
                    "Hyperthyroidism / Low TSH Indicator: Suppressed TSH (< 0.4 uIU/mL) indicates thyroid overactivity. Discuss findings with your physician."
                )

    # G. Hepatic Function Panel (LFT)
    if not already_covered_by_ml("Hepatic_Stress_Risk"):
        alt = m_map.get("alt") or m_map.get("sgpt")
        ast = m_map.get("ast") or m_map.get("sgot")
        bili = m_map.get("bilirubin")
        alp = m_map.get("alp")
        if alt or ast or bili or alp:
            alt_v = alt["value"] if alt else 0.0
            ast_v = ast["value"] if ast else 0.0
            bili_v = bili["value"] if bili else 0.0
            alp_v = alp["value"] if alp else 0.0
            if alt_v > 56.0 or ast_v > 40.0:
                patterns.append(
                    "Hepatic Enzyme Elevation (Transaminitis finding): ALT or AST liver enzymes exceed upper reference limits, indicating possible hepatic cellular stress or fatty liver pattern. Discuss lifestyle and medications with your clinician."
                )
            if bili_v > 1.2:
                patterns.append(
                    f"Hyperbilirubinemia Finding: Total bilirubin ({bili_v} mg/dL) exceeds standard reference bounds (0.2-1.2 mg/dL). Clinical evaluation is recommended."
                )
            if alp_v > 147.0:
                patterns.append(
                    f"Alkaline Phosphatase Elevation: ALP ({alp_v} U/L) exceeds upper reference limit. Discuss with your physician."
                )

    # H. Renal Function Panel (KFT)
    if not already_covered_by_ml("Renal_Clearance_Risk"):
        cre = m_map.get("creatinine")
        egfr = m_map.get("egfr")
        bun = m_map.get("bun")
        if cre or egfr or bun:
            c_v = cre["value"] if cre else 0.0
            e_v = egfr["value"] if egfr else 100.0
            b_v = bun["value"] if bun else 0.0
            if c_v > 1.2 or e_v < 60.0 or b_v > 20.0:
                patterns.append(
                    "Renal Clearance Risk Pattern: Elevated serum creatinine (> 1.2 mg/dL), BUN (> 20 mg/dL), or reduced eGFR (< 60 mL/min) indicates reduced kidney filtration capacity requiring physician evaluation."
                )

    # I. Inflammatory, Immune & WBC Differential Markers
    if not already_covered_by_ml("Acute_Inflammatory_Risk"):
        crp = m_map.get("c-reactive protein") or m_map.get("crp")
        wbc = m_map.get("wbc")
        esr = m_map.get("esr")
        if crp or wbc:
            crp_v = crp["value"] if crp else 0.0
            wbc_v = wbc["value"] if wbc else 0.0
            if (crp and (crp.get("status") == "High" or (crp.get("status") is None and crp_v > 5.0))) or (wbc and (wbc.get("status") == "High" or (wbc.get("status") is None and wbc_v > 11.0))):
                patterns.append(
                    "Acute Inflammatory / Immune Response Pattern: Elevated CRP (> 5.0 mg/L) or WBC count (> 11.0 10^3/uL) signals active inflammatory or immune system activation. Review with your doctor."
                )
            elif wbc and (wbc.get("status") == "Low" or (wbc.get("status") is None and 0.0 < wbc_v < 4.0)):
                patterns.append(
                    f"Leukopenia Finding (Low White Blood Cell count): WBC count ({wbc_v} {wbc.get('unit', '10^3/uL')}) is below reference bounds. Consult your physician."
                )
        if esr and (esr.get("status") == "High" or (esr.get("status") is None and esr["value"] > 20.0)):
            patterns.append(
                f"Elevated Inflammatory Marker (ESR): Erythrocyte sedimentation rate ({esr['value']} {esr.get('unit', 'mm/hr')}) is elevated above reference limits, which is a non-specific indicator of systemic inflammation or infection."
            )

    neut = m_map.get("neutrophils") or m_map.get("neu%")
    if neut:
        n_val = neut["value"]
        if neut.get("status") == "High" or (neut.get("status") is None and n_val > 75.0):
            patterns.append(
                f"Neutrophilia Finding (Elevated Neutrophils): Neutrophils ({n_val}%) exceed standard reference limits. Elevated neutrophils commonly appear with acute bacterial infection, systemic inflammation, physiological stress, or corticosteroid use; review with your physician."
            )
        elif neut.get("status") == "Low" or (neut.get("status") is None and n_val < 40.0):
            patterns.append(
                f"Neutropenia Finding (Low Neutrophils): Neutrophils ({n_val}%) are below reference bounds. Discuss immune status and viral or marrow evaluation with your clinician."
            )

    lymph = m_map.get("lymphocytes") or m_map.get("lym%")
    if lymph:
        l_val = lymph["value"]
        if lymph.get("status") == "High" or (lymph.get("status") is None and l_val > 45.0):
            patterns.append(
                f"Lymphocytosis Finding (Elevated Lymphocytes): Lymphocytes ({l_val}%) exceed reference bounds, frequently seen during viral infections or immune recovery."
            )
        elif lymph.get("status") == "Low" or (lymph.get("status") is None and l_val < 20.0):
            patterns.append(
                f"Lymphopenia Finding (Low Lymphocytes): Lymphocytes ({l_val}%) are below reference bounds (often seen inversely when neutrophils are elevated or during acute stress/infection). Discuss with your physician."
            )

    eos = m_map.get("eosinophils") or m_map.get("eos%")
    if eos and (eos.get("status") == "High" or (eos.get("status") is None and eos["value"] > 6.0)):
        patterns.append(
            f"Eosinophilia Finding (Elevated Eosinophils): Eosinophils ({eos['value']}%) exceed reference bounds, commonly associated with allergic conditions, asthma, parasitic exposure, or medication reactions."
        )

    # 3. Overall Baseline Determination
    # If no patterns were triggered, ensure abnormal metrics NEVER receive a false-reassurance message
    if not patterns:
        abnormal_fallback = [
            m for m in valid_metrics if m.get("status") in ["Low", "High"] or m.get("is_critical")
        ]
        if abnormal_fallback:
            for ab in abnormal_fallback:
                patterns.append(
                    f"Out-of-Range Clinical Finding ({ab['biomarker_name']}): Measured value ({ab['value']} {ab.get('unit', '')}) is {ab.get('status', 'abnormal').lower()} relative to reference bounds. Discuss this finding with your physician."
                )
        else:
            has_unreviewed = any(
                m.get("requires_review") or m.get("value") is None or (m.get("status", "") or "").startswith("Unreviewed")
                for m in metrics
            )
            if has_unreviewed:
                patterns.append(
                    "Clinical Notice: One or more biomarkers could not be evaluated due to unverified units or missing values. Review physical laboratory report with your doctor."
                )
            else:
                patterns.append(
                    "Reference Range Concordance: All evaluated biomarkers fall within standard reference intervals. Maintain routine annual health monitoring with your physician."
                )

    return patterns
