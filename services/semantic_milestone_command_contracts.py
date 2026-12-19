# 📄 Dosya Yolu: /nova9/services/semantic_milestone_command_contracts.py
# 📌 Amac: Semantic milestone public mutation payload alanlarini merkezi tanimlamak
# 📌 Service - Python
# Version: 1.22.0
# Aciklama: Milestone create ve verification command JSON alanlarini magic string kullanmadan ortak kontratta tutar.

# Bagimli Oldugu Katman: Service


class SemanticMilestoneCommandField:
    TITLE = "title"
    START_SEQUENCE = "start_sequence"
    END_SEQUENCE = "end_sequence"
    SUCCESS_CONTRACT = "success_contract"
    REQUIRED_EVIDENCE = "required_evidence"
    DEPENDENCY_IDS = "dependency_ids"
    REQUIRED = "required"
    VERIFIER_ID = "verifier_id"
    OUTCOME = "outcome"
    EVIDENCE_REFS = "evidence_refs"
    FAILURE_CODE = "failure_code"
