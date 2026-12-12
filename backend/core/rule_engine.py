from typing import List, Dict, Any

def run_explainable_rule_engine(metrics: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """
    AXON Explainable Clinical Rule Engine:
    Evaluates explicit, deterministic clinical decision trees across extracted biomarkers.
    Provides transparent step-by-step diagnostic reasoning, rule identifiers, triggered thresholds,
    and doctor discussion points.
    """
    explainable_results = []
    rule_counter = 1

    for m in metrics:
        name = m["biomarker_name"]
        val = m["value"]
        unit = m["unit"]
        min_n = m["min_normal"]
        max_n = m["max_normal"]
        status = m["status"]
        name_lower = name.lower()

        # Rule ID Prefix generation
        if any(k in name_lower for k in [
            "hemoglobin", "wbc", "rbc", "platelet", "plt", "mcv", "mch", "mchc",
            "hematocrit", "hct", "neutrophil", "neu", "lymphocyte", "lym",
            "monocyte", "mon", "eosinophil", "eos", "basophil", "bas", "rdw", "esr", "gran"
        ]):
            prefix = "R-CBC"
        elif any(k in name_lower for k in ["fasting", "hba1c", "glucose"]):
            prefix = "R-GLU"
        elif any(k in name_lower for k in ["cholesterol", "ldl", "hdl", "triglycerides"]):
            prefix = "R-LIP"
        elif any(k in name_lower for k in ["alt", "ast", "alp", "bilirubin"]):
            prefix = "R-LFT"
        elif any(k in name_lower for k in ["creatinine", "urea", "bun", "egfr", "potassium"]):
            prefix = "R-KFT"
        elif any(k in name_lower for k in ["tsh", "t3", "t4"]):
            prefix = "R-THY"
        else:
            prefix = "R-GEN"

        rule_id = f"{prefix}-{rule_counter:03d}"
        rule_counter += 1

        ref_str = f"{min_n} - {max_n} {unit}" if max_n < 99990.0 else f"{min_n}+ {unit}"

        clinical_context_low = {
            "hemoglobin": "Low hemoglobin can indicate anemia or nutritional deficiencies (such as iron, folate, or vitamin B12).",
            "rbc": "Reduced RBC count often parallels anemia or decreased red cell production.",
            "hematocrit": "Low hematocrit reflects a smaller proportion of red blood cells in circulation.",
            "hct": "Low hematocrit reflects a smaller proportion of red blood cells in circulation.",
            "mcv": "Low MCV (microcytosis) is often seen with iron deficiency or thalassemia trait.",
            "platelets": "Low platelets (thrombocytopenia) can increase bleeding or bruising tendency.",
            "plt": "Low platelets (thrombocytopenia) can increase bleeding or bruising tendency.",
            "wbc": "Low WBC count (leukopenia) can reflect viral suppression, medication effects, or reduced marrow output.",
            "lymphocytes": "Low lymphocytes can accompany acute inflammatory responses or immune stress.",
            "lym%": "Low lymphocytes can accompany acute inflammatory responses or immune stress.",
            "hdl": "Lower HDL levels can reduce reverse cholesterol transport."
        }
        clinical_context_high = {
            "hemoglobin": "Elevated hemoglobin can result from dehydration, smoking, hypoxia, or increased red cell production.",
            "rbc": "Elevated RBC count can be associated with hemoconcentration or erythrocytosis.",
            "hematocrit": "Elevated hematocrit can reflect dehydration or increased circulating red blood cell mass.",
            "hct": "Elevated hematocrit can reflect dehydration or increased circulating red blood cell mass.",
            "mcv": "Elevated MCV (macrocytosis) can be associated with Vitamin B12/folate deficiency, liver stress, or medication effects.",
            "platelets": "Elevated platelets (thrombocytosis) are commonly reactive (infection, inflammation, iron deficiency) or myeloproliferative.",
            "plt": "Elevated platelets (thrombocytosis) are commonly reactive (infection, inflammation, iron deficiency) or myeloproliferative.",
            "wbc": "Elevated WBC count (leukocytosis) often signals acute infection, inflammation, or physiological stress.",
            "neutrophils": "Elevated neutrophils (neutrophilia) commonly point toward acute bacterial infection, inflammation, stress, or steroid use.",
            "neu%": "Elevated neutrophils (neutrophilia) commonly point toward acute bacterial infection, inflammation, stress, or steroid use.",
            "eosinophils": "Elevated eosinophils (eosinophilia) are commonly associated with allergies, asthma, or parasitic responses.",
            "eos%": "Elevated eosinophils (eosinophilia) are commonly associated with allergies, asthma, or parasitic responses.",
            "esr": "Elevated ESR indicates non-specific systemic inflammatory activity.",
            "fasting": "Elevated fasting glucose suggests impaired fasting glycemia or diabetes risk.",
            "hba1c": "Elevated HbA1c reflects higher average blood sugar over the past 2-3 months."
        }

        ctx_key = next((k for k in clinical_context_low if k in name_lower), None) if status == "Low" else (
            next((k for k in clinical_context_high if k in name_lower), None) if status == "High" else None
        )

        # Build cautious, patient-friendly explanations based on status
        if val is None or status == "Unparseable / Missing":
            explanation = (
                f"Rule '{rule_id}' could not evaluate {name} because its value is missing, "
                "unverified, or could not be safely extracted. Please check the original laboratory report."
            )
            discussion_points = [
                f"Ask doctor: Can you verify the {name} result from the original laboratory report?"
            ]

        elif str(status).startswith("Unreviewed") or m.get("requires_review"):
            explanation = (
                f"Rule '{rule_id}' requires review: {name} was reported as "
                f"{val} {unit}, but its unit or measurement could not be verified. "
                "AXON has avoided assigning a clinical interpretation to this result."
            )
            discussion_points = [
                f"Ask doctor: Can you verify the reported value and unit for {name}?"
            ]

        elif status == "Low":
            ctx_note = f" {clinical_context_low[ctx_key]}" if ctx_key else ""
            explanation = (
                f"Rule '{rule_id}' flagged a low result: {name} is {val} {unit}, "
                f"below the reference lower limit of {min_n} {unit}.{ctx_note} "
                "A result outside the laboratory reference interval does not identify "
                "its cause by itself; interpretation depends on your overall clinical context."
            )
            discussion_points = [
                f"Ask doctor: What could explain this lower-than-reference {name} result?",
                f"Ask doctor: Should this result be repeated or evaluated alongside other tests?"
            ]

        elif status == "High":
            ctx_note = f" {clinical_context_high[ctx_key]}" if ctx_key else ""
            explanation = (
                f"Rule '{rule_id}' flagged a high result: {name} is {val} {unit}, "
                f"above the reference upper limit of {max_n} {unit}.{ctx_note} "
                "A result outside the laboratory reference interval does not establish "
                "a disease or its cause; interpretation depends on your overall clinical context."
            )
            discussion_points = [
                f"Ask doctor: What might explain this higher-than-reference {name} result?",
                f"Ask doctor: Does this finding need repeat testing or evaluation alongside other results?"
            ]

        elif status == "Normal":
            explanation = (
                f"Rule '{rule_id}' satisfied: {name} is {val} {unit}, "
                f"within the reference interval used by this report ({ref_str}). "
                "This individual result is within the stated interval; it does not "
                "by itself confirm overall health or rule out a medical condition."
            )
            discussion_points = [
                f"Ask doctor: How should this {name} result be interpreted alongside my other results?"
            ]

        else:
            explanation = (
                f"Rule '{rule_id}' could not assign a reliable classification to {name}. "
                "Please verify the result and its reference interval."
            )
            discussion_points = [
                f"Ask doctor: Can you verify the {name} result and its reference interval?"
            ]


        explainable_results.append({
            "rule_id": rule_id,
            "title": f"Clinical Evaluation Rule for {name}",
            "input_param": name,
            "input_value": val,
            "unit": unit,
            "reference_range": ref_str,
            "result_status": status.upper(),
            "explanation": explanation,
            "doctor_discussion_points": discussion_points
        })

    return explainable_results
