from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy import or_, select
from sqlalchemy.orm import Session
from app.dependencies import get_db
from app.core.security import current_user, require_admin
from app.models import User, RescueRequest, ProcessingJob
from app.models.dispatch_model import RescueCase, CaseSubmission, RescueAssignment, RescueTeam, TeamMember
from app.schemas.dispatch_schema import (SubmissionInput, TrackingInput, PositionInput, NoteInput,
                                         AssignmentInput, MergeInput, VerifyInput, TeamMembershipInput, TrackingTokenInput,
                                         SearchScopeInput, DetectScopeInput)
from app.services import dispatch_service as service
from app.services.request_management_service import request_query

router = APIRouter(prefix="/dispatch", tags=["citizen and rescue operations"])


@router.post("/submissions", status_code=201)
def submit(data: SubmissionInput, request: Request, db: Session = Depends(get_db)):
    user = current_user(request)
    if user["role"] not in (*service.RESCUERS, "citizen"):
        raise HTTPException(403, "Cần tài khoản người dân hoặc cứu hộ")
    return service.submit(db, user, data)


@router.get("/mine")
def mine(request: Request, db: Session = Depends(get_db)):
    user = current_user(request)
    return [service.submission_view(db, row) for row in db.query(CaseSubmission).filter_by(owner_id=user["id"]).order_by(CaseSubmission.id.desc()).limit(100)]


@router.get("/board")
def board(request: Request, db: Session = Depends(get_db)):
    user = current_user(request)
    service.require_rescuer(user)
    service.ensure_cases(db)
    team = service.team_for(db, user)
    regions = service.scopes.catalog(db)
    db.commit()
    cases = []
    context = service.board_context(db, regions)
    for case, item in service.case_rows(db).filter(
            RescueCase.merged_into_id.is_(None), or_(RescueRequest.status.is_(None), RescueRequest.status.notin_(("resolved", "rejected")))).order_by(RescueRequest.id.desc()):
        cases.append(service.case_view(db, case, item, context))
    assignments = db.query(RescueAssignment).filter_by(team_id=team.id).order_by(RescueAssignment.id.desc()).limit(20)
    return {"team": service.team_view(team), "cases": cases, "assignments": [service.assignment_view(a) for a in assignments],
            "server_time": service.now(), **service.scope_options(db, regions)}


@router.get("/cases/{case_id}")
def case_details(case_id: int, request: Request, db: Session = Depends(get_db)):
    user = current_user(request)
    service.require_rescuer(user)
    case = service.canonical_case(db, case_id)
    result = service.case_view(db, case)
    result["sources"] = [{"id": row.id, "created_at": row.created_at, "payload": row.payload}
                         for row in db.query(CaseSubmission).filter(CaseSubmission.case_id.in_(service.case_family(case.request_id))).order_by(CaseSubmission.id)]
    return result


@router.post("/cases/{case_id}/verify")
def verify(case_id: int, data: VerifyInput, request: Request, db: Session = Depends(get_db)):
    return service.verify_case(db, current_user(request), case_id, data)


@router.post("/cases/{case_id}/merge")
def merge(case_id: int, data: MergeInput, request: Request, db: Session = Depends(get_db)):
    return service.merge_case(db, current_user(request), case_id, data.target_id, data.note)


@router.post("/cases/{case_id}/claim")
def claim(case_id: int, data: NoteInput, request: Request, db: Session = Depends(get_db)):
    return service.claim_case(db, current_user(request), case_id, data.note)


@router.patch("/assignments/{assignment_id}")
def assignment(assignment_id: int, data: AssignmentInput, request: Request, db: Session = Depends(get_db)):
    return service.update_assignment(db, current_user(request), assignment_id, data)


@router.post("/tracking/start")
def start_tracking(data: TrackingInput, request: Request, db: Session = Depends(get_db)):
    return service.start_tracking(db, current_user(request), data.replace)


@router.post("/tracking/position")
def position(data: PositionInput, request: Request, db: Session = Depends(get_db)):
    return service.update_position(db, current_user(request), data)


@router.post("/tracking/stop")
def stop_tracking(data: TrackingTokenInput, request: Request, db: Session = Depends(get_db)):
    import hashlib
    import secrets
    team = service.team_for(db, current_user(request))
    db.refresh(team, with_for_update=True)
    if team.tracker_hash and secrets.compare_digest(team.tracker_hash, hashlib.sha256(data.tracking_token.encode()).hexdigest()):
        team.tracker_hash = team.received_at = None
        db.commit()
    return {"stopped": True}


@router.post("/searches", status_code=202)
def search(data: SearchScopeInput, request: Request, db: Session = Depends(get_db)):
    try:
        return service.start_search(db, current_user(request), data.region_id)
    except ValueError as exc:
        raise HTTPException(429, str(exc)) from exc


@router.post("/scope/detect")
def detect_scope(data: DetectScopeInput, request: Request, db: Session = Depends(get_db)):
    team = service.team_for(db, current_user(request))
    return service.scopes.detect(db, team, data.refresh)


@router.get("/searches/{job_id}")
def search_result(job_id: str, request: Request, db: Session = Depends(get_db)):
    service.require_rescuer(current_user(request))
    return service.search_view(db, current_user(request), job_id)


@router.post("/searches/{job_id}/cancel")
def cancel_search(job_id: str, request: Request, db: Session = Depends(get_db)):
    user = current_user(request)
    service.require_rescuer(user)
    job = db.execute(select(ProcessingJob).where(ProcessingJob.id == job_id).with_for_update()).scalar_one_or_none()
    if not job or job.owner_id != user["id"] or job.kind != "routes":
        raise HTTPException(404, "Không tìm thấy lượt tìm đường")
    if job.status in ("queued", "running", "blocked"):
        job.status, job.payload, job.updated_at = "cancelled", {}, service.now()
        db.commit()
    return {"status": job.status}


@router.post("/cases/{case_id}/route")
def case_route(case_id: int, request: Request, db: Session = Depends(get_db)):
    from app.services.geocode_service import GeocodeService
    from app.services.geoapify_service import ProviderError
    from app.services.provider_store import ProviderLimit
    user = current_user(request)
    team = service.team_for(db, user)
    case = service.canonical_case(db, case_id)
    row = service.case_view(db, case)
    if not row.get("coordinate"):
        raise HTTPException(422, "Cần xác minh tọa độ nơi cần cứu")
    if row["status"] in ("resolved", "rejected"):
        raise HTTPException(409, "Hồ sơ đã kết thúc")
    if not service.team_view(team)["fresh"] or team.accuracy_m is None or team.accuracy_m > 250:
        raise HTTPException(422, "Cần vị trí hiện tại của đội với sai số không quá 250 m")
    origin = [team.longitude, team.latitude]
    measured_at = team.measured_at
    db.commit()  # Release account locks before the provider call.
    try:
        route = GeocodeService().route(origin, row["coordinate"]["coordinates"])
    except ProviderLimit as exc:
        raise HTTPException(429, "Đã chạm hạn mức tìm đường") from exc
    except ProviderError as exc:
        raise HTTPException(503, "Chưa tìm được tuyến. Kiểm tra key, kết nối và tọa độ.") from exc
    return {"origin": origin, "measured_at": measured_at, "case": row, "route": route}


@router.post("/cases/{case_id}/unmerge")
def unmerge(case_id: int, data: NoteInput, request: Request, db: Session = Depends(get_db)):
    user = require_admin(request)
    db.execute(select(service.func.pg_advisory_xact_lock(1416, 0)))
    source = db.execute(select(RescueCase).where(RescueCase.request_id == case_id).with_for_update()).scalar_one_or_none()
    if not source or not source.merged_into_id:
        raise HTTPException(409, "Hồ sơ này chưa được gộp")
    target = source.merged_into_id
    source.merged_into_id, source.review_required, source.possible_duplicates = None, True, [target]
    service.event(db, case_id, user, data.note, {"unmerge": {"previous_target_id": target}})
    db.commit()
    return service.case_view(db, source)


@router.get("/teams")
def teams(request: Request, db: Session = Depends(get_db)):
    require_admin(request)
    return [{"id": t.id, "name": t.name, "members": [m.user_id for m in db.query(TeamMember).filter_by(team_id=t.id)]} for t in db.query(RescueTeam)]


@router.post("/teams/membership")
def membership(data: TeamMembershipInput, request: Request, db: Session = Depends(get_db)):
    require_admin(request)
    user = db.execute(select(User).where(User.id == data.user_id).with_for_update()).scalar_one_or_none()
    if not user or user.role not in service.RESCUERS or not db.get(RescueTeam, data.team_id):
        raise HTTPException(422, "Tài khoản cứu hộ hoặc đội không tồn tại")
    previous = db.get(TeamMember, user.id)
    if previous and previous.team_id == data.team_id:
        return {"team_id": data.team_id}
    team_ids = sorted({data.team_id, *([previous.team_id] if previous else [])})
    locked = db.scalars(select(RescueTeam).where(RescueTeam.id.in_(team_ids)).order_by(RescueTeam.id).with_for_update()).all()
    if db.query(RescueAssignment).filter(RescueAssignment.team_id.in_(team_ids), RescueAssignment.status.in_(service.ACTIVE)).first():
        raise HTTPException(409, "Chỉ đổi đội khi các đội không có nhiệm vụ đang hoạt động")
    for team in locked:
        if team.tracking_user_id == user.id:
            team.tracker_hash = team.received_at = None
    if previous:
        previous.team_id = data.team_id
    else:
        db.add(TeamMember(user_id=user.id, team_id=data.team_id))
    db.commit()
    return {"team_id": data.team_id}
