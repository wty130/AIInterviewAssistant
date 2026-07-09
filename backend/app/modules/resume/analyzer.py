import json
from copy import deepcopy
from datetime import datetime, timezone
from sqlalchemy.orm import Session
from fastapi import HTTPException, status

from app.modules.resume.models import Resume, ResumeAnalysis
from app.modules.ai.client import analyze_resume_text

def get_utc_now():
    return datetime.now(timezone.utc)

def trigger_resume_analysis(db: Session, resume_id: str) -> dict:
    """
    Trigger the AI analysis for a parsed resume.
    """
    resume = db.query(Resume).filter(Resume.id == resume_id).first()
    if not resume:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Resume not found",
        )
    
    if resume.status not in ["parsed", "failed"]:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Cannot analyze resume in '{resume.status}' status. Must be 'parsed'.",
        )
        
    if not resume.content_text:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Resume text content is empty. Please ensure it was parsed correctly.",
        )

    # Try to find existing analysis, or create a new one
    analysis = db.query(ResumeAnalysis).filter(ResumeAnalysis.resume_id == resume_id).first()
    if not analysis:
        analysis = ResumeAnalysis(resume_id=resume_id)
        db.add(analysis)

    reusable_analysis = _find_reusable_analysis(db, resume)
    if reusable_analysis:
        _copy_analysis_result(analysis, reusable_analysis)
        resume.status = "analyzed"
        resume.updated_at = get_utc_now()
        db.commit()
        db.refresh(analysis)
        return get_resume_analysis_dict(analysis)

    # Update status to analyzing
    resume.status = "analyzing"
    db.commit()
    
    try:
        # Call AI module
        result_dict = analyze_resume_text(resume.content_text)
        result_dict = _normalize_resume_analysis_result(result_dict)
        
        # Save results
        analysis.result_json = result_dict
        analysis.raw_ai_result = json.dumps(result_dict, ensure_ascii=False)
        analysis.overall_score = result_dict.get("overallScore")
        analysis.error_message = None
        analysis.created_at = get_utc_now()
        
        resume.status = "analyzed"
    except Exception as e:
        analysis.error_message = str(e)
        resume.status = "failed"
        
    resume.updated_at = get_utc_now()
    db.commit()
    db.refresh(analysis)
    
    return get_resume_analysis_dict(analysis)

def trigger_resume_analysis_stream(db: Session, resume_id: str):
    """
    Generator that yields JSON chunks from the AI analysis stream.
    Saves the complete JSON to the database at the end.
    """
    resume = db.query(Resume).filter(Resume.id == resume_id).first()
    if not resume:
        yield '{"error": "Resume not found"}'
        return
        
    if resume.status not in ["parsed", "failed"]:
        yield f'{{"error": "Cannot analyze resume in \'{resume.status}\' status."}}'
        return
        
    if not resume.content_text:
        yield '{"error": "Resume text content is empty."}'
        return

    analysis = db.query(ResumeAnalysis).filter(ResumeAnalysis.resume_id == resume_id).first()
    if not analysis:
        analysis = ResumeAnalysis(resume_id=resume_id)
        db.add(analysis)
        db.commit()

    reusable_analysis = _find_reusable_analysis(db, resume)
    if reusable_analysis:
        _copy_analysis_result(analysis, reusable_analysis)
        resume.status = "analyzed"
        resume.updated_at = get_utc_now()
        db.commit()
        yield json.dumps(analysis.result_json or {}, ensure_ascii=False)
        return

    resume.status = "analyzing"
    db.commit()

    from app.modules.ai.client import analyze_resume_stream
    
    full_json_str = ""
    error_occurred = False
    usage_json = None

    def capture_usage(usage: dict):
        nonlocal usage_json
        usage_json = usage
    
    try:
        for chunk in analyze_resume_stream(resume.content_text, on_usage=capture_usage):
            if chunk.strip().startswith("[ERROR:") or chunk.strip().startswith("[FATAL ERROR:"):
                error_occurred = True
            full_json_str += chunk
            yield chunk

        if not full_json_str.strip():
            error_occurred = True
            full_json_str = "[FATAL ERROR: AI analysis returned no content]"
            yield full_json_str
            
        if not error_occurred:
            try:
                clean_text = full_json_str.strip()
                start_idx = clean_text.find('{')
                if start_idx != -1:
                    clean_text = clean_text[start_idx:]
                
                result_dict = None
                for i in range(len(clean_text), 0, -1):
                    if clean_text[i-1] == '}':
                        try:
                            result_dict = json.loads(clean_text[:i])
                            break
                        except json.JSONDecodeError:
                            continue
                
                if not result_dict:
                    raise json.JSONDecodeError("Could not extract valid JSON", clean_text, 0)

                result_dict = _normalize_resume_analysis_result(result_dict)
                analysis.result_json = result_dict
                analysis.raw_ai_result = full_json_str
                analysis.usage_json = usage_json
                analysis.overall_score = result_dict.get("overallScore")
                analysis.error_message = None
                analysis.created_at = get_utc_now()
                resume.status = "analyzed"
            except json.JSONDecodeError as e:
                analysis.error_message = f"Failed to parse JSON: {e}\nRaw: {full_json_str[:200]}"
                resume.status = "failed"
        else:
            analysis.error_message = full_json_str
            resume.status = "failed"
            
    except Exception as e:
        analysis.error_message = str(e)
        resume.status = "failed"
        yield f'\n\n[FATAL ERROR: {str(e)}]'
        
    resume.updated_at = get_utc_now()
    db.commit()

def get_resume_analysis(db: Session, resume_id: str) -> dict:
    analysis = db.query(ResumeAnalysis).filter(ResumeAnalysis.resume_id == resume_id).first()
    if not analysis:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Analysis not found for this resume",
        )
    return get_resume_analysis_dict(analysis)

def get_resume_analysis_dict(analysis: ResumeAnalysis) -> dict:
    return {
        "id": analysis.id,
        "resume_id": analysis.resume_id,
        "overall_score": analysis.overall_score,
        "result_json": analysis.result_json,
        "usage_json": analysis.usage_json,
        "error_message": analysis.error_message,
        "created_at": analysis.created_at.isoformat() if analysis.created_at else None,
    }


def _find_reusable_analysis(db: Session, resume: Resume) -> ResumeAnalysis | None:
    if not resume.file_hash:
        return None

    return (
        db.query(ResumeAnalysis)
        .join(Resume, ResumeAnalysis.resume_id == Resume.id)
        .filter(
            Resume.file_hash == resume.file_hash,
            Resume.id != resume.id,
            Resume.status == "analyzed",
            ResumeAnalysis.result_json.isnot(None),
            ResumeAnalysis.error_message.is_(None),
        )
        .order_by(ResumeAnalysis.created_at.desc())
        .first()
    )


def _copy_analysis_result(target: ResumeAnalysis, source: ResumeAnalysis) -> None:
    target.result_json = deepcopy(source.result_json)
    target.raw_ai_result = source.raw_ai_result
    target.usage_json = deepcopy(source.usage_json)
    target.overall_score = source.overall_score
    target.error_message = None
    target.created_at = get_utc_now()


def _normalize_resume_analysis_result(result: dict) -> dict:
    if not isinstance(result, dict):
        return result

    normalized = dict(result)
    normalized.pop("interviewQuestions", None)

    if isinstance(normalized.get("dimensions"), list):
        normalized["dimensions"] = normalized["dimensions"][:4]
    if isinstance(normalized.get("strengths"), list):
        normalized["strengths"] = normalized["strengths"][:4]
    if isinstance(normalized.get("suggestions"), list):
        normalized["suggestions"] = [
            _trim_suggestion_detail(suggestion)
            for suggestion in normalized["suggestions"][:4]
        ]

    return normalized


def _trim_suggestion_detail(suggestion):
    if not isinstance(suggestion, dict):
        return suggestion

    trimmed = dict(suggestion)
    detail = trimmed.get("detail")
    if isinstance(detail, str) and len(detail) > 80:
        trimmed["detail"] = detail[:80]
    return trimmed
