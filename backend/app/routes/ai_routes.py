import json
import uuid

from flask import Blueprint, Response, g, jsonify, request, stream_with_context

from app.middleware.auth_middleware import ROLE_PATIENT, log_audit, require_auth
from app.models.schemas import DATA_LIVE, DATA_SIMULATED, SUPPORTED_LANGUAGES
from app.services import ai_service
from app.services.firebase_service import firebase_gw
from app.services.ocr_service import GOOD_CONFIDENCE, PHOTO_OCR, extract_text
from app.services.report_parser import HIGH, LOW, NORMAL, NOT_COMPARED, parse_report
from app.services.report_pdf import build_analysis_pdf
from app.services.vault_service import read_encrypted_file
from app.utils.file_validation import UploadRejected, validate_upload
from app.utils.rate_limit import rate_limit

ai_bp = Blueprint("ai", __name__, url_prefix="/api/ai")

MAX_MESSAGE_CHARS = 2000
MAX_REPORT_TEXT_CHARS = 50_000


def _current_user_id() -> str:
    return g.current_user["id"]


DISCLAIMERS = {
    "en": "General health information only, not a diagnosis or a prescription. Please ask a qualified doctor.",
    "hi": "चिकित्सा अस्वीकरण: SMARTCARE AI केवल सामान्य स्वास्थ्य जानकारी देता है। यह पक्का निदान या नुस्खा नहीं है। कृपया डॉक्टर से परामर्श करें।",
    "kn": "ವೈದ್ಯಕೀಯ ಸೂಚನೆ: SMARTCARE AI ಸಾಮಾನ್ಯ ಆರೋಗ್ಯ ಮಾಹಿತಿಯನ್ನು ಮಾತ್ರ ನೀಡುತ್ತದೆ. ಇದು ವೈದ್ಯಕೀಯ ರೋಗನಿರ್ಣಯವಲ್ಲ. ಅರ್ಹ ವೈದ್ಯರನ್ನು ಸಂಪರ್ಕಿಸಿ.",
    "ta": "மருத்துவ அறிவிப்பு: SMARTCARE AI பொதுவான சுகாதார தகவலை மட்டுமே வழங்குகிறது. தகுதியான மருத்துவரை அணுகவும்.",
    "te": "వైద్య ప్రకటన: SMARTCARE AI సాధారణ ఆరోగ్య సమాచారాన్ని మాత్రమే అందిస్తుంది. అర్హులైన వైద్యుడిని సంప్రదించండి.",
    "ml": "മെഡിക്കൽ അറിയിപ്പ്: SMARTCARE AI പൊതുവായ ആരോഗ്യ വിവരങ്ങൾ മാത്രമാണ് നൽകുന്നത്. യോഗ്യതയുള്ള ഡോക്ടറെ സമീപിക്കുക.",
    "bn": "চিকিৎসা সংক্রান্ত সতর্কতা: SMARTCARE AI শুধুমাত্র সাধারণ স্বাস্থ্য তথ্য প্রদান করে। অনুগ্রহ করে একজন চিকিৎসকের পরামর্শ নিন।",
}


@ai_bp.get("/info")
@require_auth()
def ai_info():
    """What answers here, and where a question is sent. Shown before the person types anything."""
    return jsonify(
        {
            "gemini_configured": ai_service.gemini_configured(),
            "privacy_note": (
                "Your questions are sent to Google Gemini to be answered. On the free Gemini plan Google may keep them, and its staff may read them, "
                "to improve its services. Do not type names, phone numbers, ID numbers or other personal details."
                if ai_service.gemini_configured()
                else "Answers come from SMARTCARE's own short health texts. No AI service is connected and nothing is sent to another company."
            ),
        }
    ), 200


@ai_bp.post("/chat")
@require_auth()
@rate_limit("ai_chat", 30, 600, key_func=_current_user_id, what="AI messages")
def ai_chat():
    return _answer_chat(request.get_json(silent=True) or {})


def _answer_chat(data: dict):
    msg, lang, refused = _checked_question(data)
    if refused:
        return refused
    emergency = _emergency_reply(msg, lang)
    if emergency:
        return jsonify(emergency), 200
    department = ai_service.suggest_department(msg)
    return jsonify(_chat_reply(ai_service.answer(msg, lang, department), lang, department)), 200


@ai_bp.post("/chat/stream")
@require_auth()
@rate_limit("ai_chat", 30, 600, key_func=_current_user_id, what="AI messages")
def ai_chat_stream():
    """The same answer as /chat, sent as lines of JSON (one per line) while Gemini writes it: {"type": "text"}
    lines with the words so far, then one {"type": "answer"} line with the whole answer as /chat gives it.
    The whole answer always comes last and replaces the words: when Gemini fails halfway, it is the guide's."""
    msg, lang, refused = _checked_question(request.get_json(silent=True) or {})
    if refused:
        return refused
    emergency = _emergency_reply(msg, lang)
    department = None if emergency else ai_service.suggest_department(msg)

    def lines():
        if emergency:
            yield _json_line({"type": "answer", **emergency})
            return
        for item in ai_service.answer_in_pieces(msg, lang, department):
            if isinstance(item, str):
                yield _json_line({"type": "text", "text": item})
            else:
                yield _json_line({"type": "answer", **_chat_reply(item, lang, department)})

    return Response(
        stream_with_context(lines()),
        mimetype="application/x-ndjson",
        # Proxies must pass each line on at once instead of collecting the whole answer first.
        headers={"Cache-Control": "no-cache, no-transform", "X-Accel-Buffering": "no"},
    )


def _json_line(item: dict) -> str:
    return json.dumps(item, ensure_ascii=False) + "\n"


def _checked_question(data: dict):
    """(message, language, None), or (.., .., the error response) for a question that cannot be asked."""
    msg = str(data.get("message") or "").strip()
    lang = data.get("language", "en")
    if lang not in SUPPORTED_LANGUAGES:
        lang = "en"
    if not msg:
        return msg, lang, (jsonify({"error": "Message cannot be empty"}), 422)
    if len(msg) > MAX_MESSAGE_CHARS:
        return msg, lang, (jsonify({"error": f"Message is too long (at most {MAX_MESSAGE_CHARS} characters)"}), 422)
    return msg, lang, None


def _emergency_reply(msg: str, lang: str):
    """Emergency signs are handled by fixed rules before anything else, so they never depend on an AI model."""
    emergency = ai_service.emergency_kind(msg)
    if not emergency:
        return None
    crisis = emergency == "crisis"
    return {
        "reply": ai_service.CRISIS_TEXT if crisis else ai_service.EMERGENCY_TEXT.get(lang, ai_service.EMERGENCY_TEXT["en"]),
        "title": None,
        "points": [],
        "source": ai_service.SOURCE_GUIDE,
        "language": lang,
        "emergency_escalation": True,
        "emergency_kind": emergency,
        "call_number": "14416" if crisis else "112",
        "suggested_department": "Psychiatry" if crisis else "Emergency Medicine",
        "disclaimer": DISCLAIMERS.get(lang, DISCLAIMERS["en"]),
        "data_classification": DATA_SIMULATED,
    }


def _chat_reply(answer: dict, lang: str, department: str) -> dict:
    from_ai = answer["source"] == ai_service.SOURCE_GEMINI
    return {
        **answer,
        "language": lang if from_ai else "en",
        "language_note": None if from_ai or lang == "en" else f"These texts exist in English only. Answers in {SUPPORTED_LANGUAGES[lang]} need the AI service, which is not connected.",
        "emergency_escalation": False,
        "emergency_kind": None,
        "suggested_department": department,
        "disclaimer": DISCLAIMERS.get(lang, DISCLAIMERS["en"]),
        "data_classification": DATA_LIVE if from_ai else DATA_SIMULATED,
    }


@ai_bp.post("/voice")
@require_auth()
@rate_limit("ai_chat", 30, 600, key_func=_current_user_id, what="AI messages")
def ai_voice():
    data = request.get_json(silent=True) or {}
    transcript = str(data.get("transcript") or "").strip()
    if not transcript:
        return jsonify({"error": "Speech transcript is required"}), 422
    # Same pipeline as text chat, so voice and text enforce identical clinical guardrails.
    return _answer_chat({"message": transcript, "language": data.get("language", "en")})


# --- Report check -------------------------------------------------------------------------------


def _truthy(value) -> bool:
    return str(value or "").strip().lower() in {"1", "true", "yes", "on"}


def _report_source(data: dict):
    """(text, source, confidence, record) from a file, one of the patient's own records, or pasted text."""
    if "file" in request.files:
        upload = request.files["file"]
        raw = upload.read()
        validate_upload(raw, upload.filename)
        read = extract_text(raw, upload.filename)
        return read.text, read.source, read.confidence, None, read.problem
    record_id = str(data.get("record_id") or "").strip()
    if record_id:
        record = firebase_gw.store.get_doc("medical_records", record_id)
        if not record or record.get("patient_user_id") != g.current_user["id"]:
            return "", "", None, None, "Record not found"
        raw = read_encrypted_file(record)
        if raw is None:
            return "", "", None, None, "The stored file of this record is missing"
        read = extract_text(raw, record.get("file_name") or "")
        return read.text, read.source, read.confidence, record, read.problem
    return str(data.get("report_text") or "").strip(), "user_entered_text", None, None, None


@ai_bp.post("/report/analyze")
@require_auth(roles={ROLE_PATIENT})
@rate_limit("ai_report", 20, 600, key_func=_current_user_id, what="report analyses")
def analyze_report():
    data = request.form if request.files or request.form else (request.get_json(silent=True) or {})
    try:
        text, source, confidence, record, problem = _report_source(data)
    except UploadRejected as err:
        return jsonify({"error": str(err), "error_code": "UPLOAD_REJECTED"}), 422
    if problem == "Record not found":
        return jsonify({"error": problem}), 404
    if not text:
        return jsonify({"error": problem or "Paste the text of a report, or choose a PDF, photo or text file", "error_code": "NO_READABLE_TEXT"}), 422

    read = parse_report(text[:MAX_REPORT_TEXT_CHARS])
    items = read["parameters"]
    hard_to_read = source == PHOTO_OCR and (confidence or 0) < GOOD_CONFIDENCE
    for item in items:
        item["source"] = source
        item["extraction_confidence"] = "uncertain" if source == PHOTO_OCR else "high"

    counts = {flag: sum(1 for i in items if i["flagged_result"] == flag) for flag in (HIGH, LOW, NORMAL, NOT_COMPARED)}
    reading_note = None
    if hard_to_read:
        reading_note = f"The photo was hard to read (about {confidence}% sure). Check every value against your report."
    elif source == PHOTO_OCR:
        reading_note = "These values were read from a photo. Single digits can be wrong, so check them against your report."

    # Only test names and values go to the AI service, and only when the patient ticks the box for this report.
    ai_text = ai_service.explain_report(items) if _truthy(data.get("use_ai")) else None
    if not items:
        own_text = "No laboratory values were recognised in this text. Please go through the report with your doctor."
    else:
        outside = counts[HIGH] + counts[LOW]
        own_text = (
            f"{len(items)} {'value was' if len(items) == 1 else 'values were'} found. "
            f"{outside} {'is' if outside == 1 else 'are'} outside the range printed in the report"
            + (f", and {counts[NOT_COMPARED]} could not be compared because the report gives no range" if counts[NOT_COMPARED] else "")
            + ". Please discuss the results with your doctor."
        )

    analysis = firebase_gw.store.add_doc(
        "report_analyses",
        {
            "patient_user_id": g.current_user["id"],
            "record_id": record["id"] if record else None,
            "title": (record or {}).get("title") or read["laboratory"] or "Report check",
            "laboratory": read["laboratory"],
            "report_date": read["report_date"],
            "extracted_parameters": items,
            "comparison": {"outside": counts[HIGH] + counts[LOW], "within": counts[NORMAL], "not_compared": counts[NOT_COMPARED]},
            "ai_explanation": ai_text or own_text,
            "explanation_source": ai_service.SOURCE_GEMINI if ai_text else ai_service.SOURCE_GUIDE,
            "reading_note": reading_note,
            "disclaimer": DISCLAIMERS["en"],
            "source_and_confidence": {"ocr_source": source, "ocr_confidence": confidence, "clearly_separated": True},
            "data_classification": DATA_LIVE if ai_text else DATA_SIMULATED,
        },
        doc_id=f"ana-{uuid.uuid4().hex[:10]}",
    )
    return jsonify({"analysis": analysis}), 200


def _as_shown(doc: dict) -> dict:
    """Checks made before 2026-12-12 compared with general ranges that were not in the report. The
    stored entry stays as it is, but those comparisons are not shown as if the report had said so."""
    if "comparison" in doc:
        return doc
    items = [{**p, "reference_range": None, "flagged_result": NOT_COMPARED} for p in doc.get("extracted_parameters") or []]
    return {
        **doc,
        "title": doc.get("title") or "Report check",
        "extracted_parameters": items,
        "comparison": {"outside": 0, "within": 0, "not_compared": len(items)},
        "ai_explanation": "This older check did not use the ranges of your report. Check the report again to compare the values.",
        "explanation_source": ai_service.SOURCE_GUIDE,
    }


def _own_analysis(analysis_id: str):
    doc = firebase_gw.store.get_doc("report_analyses", analysis_id)
    return _as_shown(doc) if doc and doc.get("patient_user_id") == g.current_user["id"] else None


@ai_bp.get("/reports")
@require_auth(roles={ROLE_PATIENT})
def list_analyses():
    rows = firebase_gw.store.query("report_analyses", [("patient_user_id", "==", g.current_user["id"])], order_by="created_at", descending=True, limit=100)
    return jsonify({"analyses": [_as_shown(r) for r in rows]}), 200


@ai_bp.get("/reports/<analysis_id>/download")
@require_auth(roles={ROLE_PATIENT})
def download_analysis(analysis_id: str):
    doc = _own_analysis(analysis_id)
    if not doc:
        return jsonify({"error": "Report check not found"}), 404
    return Response(
        build_analysis_pdf(doc),
        content_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="smartcare-report-check-{str(doc.get("created_at") or "")[:10]}.pdf"'},
    )


@ai_bp.delete("/reports/<analysis_id>")
@require_auth(roles={ROLE_PATIENT})
def delete_analysis(analysis_id: str):
    if not _own_analysis(analysis_id):
        return jsonify({"error": "Report check not found"}), 404
    firebase_gw.store.delete_doc("report_analyses", analysis_id)
    log_audit(actor_user_id=g.current_user["id"], actor_role=ROLE_PATIENT, action="REPORT_CHECK_DELETED", resource_type="report_analyses", resource_id=analysis_id)
    return jsonify({"deleted": True}), 200
