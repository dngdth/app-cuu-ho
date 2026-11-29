"""Canonical cases, conservative duplicate review and atomic field ownership."""
import hashlib
import json
import math
import re
import secrets
import unicodedata
from datetime import datetime, timedelta, timezone
from fastapi import HTTPException
from sqlalchemy import func, or_, select
from sqlalchemy.orm import selectinload
from app.models import RescueRequest, RequestEvent, User
from app.models.dispatch_model import RescueCase, CaseSubmission, RescueTeam, TeamMember, RescueAssignment
from app.models.operations_model import ProcessingJob
from app.schemas.rescue_request_schema import RescueRequestOut
from app.services.request_management_service import request_query
from app.core.workflow import TRANSITIONS, canonical_status
from app.services import dispatch_scope_service as scopes

ACTIVE = ("accepted", "en_route", "on_site")
RESCUERS = ("rescuer", "operator", "admin")


def now():
    return datetime.now(timezone.utc)


def text_key(value):
    value = unicodedata.normalize("NFKD", str(value or "").casefold().replace("đ", "d"))
    value = "".join(ch for ch in value if not unicodedata.combining(ch))
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9/ ]", " ", value)).strip()


def address_key(value):
    return re.sub(r"\b(thanh pho|tp|tinh|phuong|xa|quan|huyen)\b", " ", text_key(value)).split()


def phone_key(value):
    matches = re.findall(r"(?:\+?84|0)(?:[ .()-]*\d){8,10}", str(value or ""))
    numbers = set()
    for match in matches:
        number = re.sub(r"\D", "", match)
        if number.startswith("84"):
            number = "0" + number[2:]
        if 9 <= len(number) <= 11:
            numbers.add(number)
    return next(iter(numbers)) if len(numbers) == 1 else ""


def km_between(a, b):
    lng1, lat1, lng2, lat2 = map(math.radians, [*a, *b])
    value = math.sin((lat2 - lat1) / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin((lng2 - lng1) / 2) ** 2
    return 12742.0176 * math.asin(math.sqrt(min(1, max(0, value))))


def require_rescuer(user):
    if user["role"] not in RESCUERS:
        raise HTTPException(403, "Cần tài khoản cứu hộ")


def ensure_cases(db):
    """Add case metadata to legacy records; never change their predictions or status."""
    db.execute(select(func.pg_advisory_xact_lock(1416, 0)))
    existing = set(db.scalars(select(RescueCase.request_id)))
    for item in db.query(RescueRequest).filter(~RescueRequest.id.in_(existing)).all():
        db.add(RescueCase(request_id=item.id, phone_key=phone_key(item.contact),
                         address_key=" ".join(address_key(item.location))))
    db.flush()


def team_for(db, user):
    require_rescuer(user)
    # Lock the account to serialize first-use team creation and membership edits.
    db.execute(select(User).where(User.id == user["id"]).with_for_update()).scalar_one()
    member = db.get(TeamMember, user["id"])
    if not member:
        team = RescueTeam(name=f"Đội {user['name']}")
        db.add(team)
        db.flush()
        member = TeamMember(user_id=user["id"], team_id=team.id)
        db.add(member)
        db.flush()
    return db.get(RescueTeam, member.team_id)


def team_view(team):
    fresh = bool(team.received_at and team.received_at >= now() - timedelta(seconds=90))
    return {"id": team.id, "name": team.name, "longitude": team.longitude, "latitude": team.latitude,
            "accuracy_m": team.accuracy_m, "measured_at": team.measured_at, "received_at": team.received_at,
            "fresh": fresh, "tracking_user_id": team.tracking_user_id}


def canonical_case(db, case_id, lock=False):
    seen = set()
    while case_id not in seen:
        seen.add(case_id)
        query = select(RescueCase).where(RescueCase.request_id == case_id)
        case = db.execute(query.with_for_update() if lock else query).scalar_one_or_none()
        if not case:
            raise HTTPException(404, "Không tìm thấy hồ sơ cứu hộ")
        if not case.merged_into_id:
            return case
        case_id = case.merged_into_id
    raise HTTPException(409, "Liên kết hồ sơ cần được quản trị kiểm tra")


def event(db, case_id, user, note, changes):
    db.add(RequestEvent(rescue_request_id=case_id, actor=f"{user['name']} ({user['email']})", note=note, changes=changes))


def case_rows(db):
    return db.query(RescueCase, RescueRequest).join(RescueRequest, RescueRequest.id == RescueCase.request_id).options(
        selectinload(RescueRequest.needs), selectinload(RescueRequest.disaster_types), selectinload(RescueRequest.prediction_result))


def board_context(db, regions=None):
    parents = dict(db.query(RescueCase.request_id, RescueCase.merged_into_id))
    counts, assignments = {}, {}
    for case_id, count in db.query(CaseSubmission.case_id, func.count()).group_by(CaseSubmission.case_id):
        seen = set()
        while parents.get(case_id) and case_id not in seen:
            seen.add(case_id)
            case_id = parents[case_id]
        counts[case_id] = counts.get(case_id, 0) + count
    for assignment in db.query(RescueAssignment).order_by(RescueAssignment.id):
        assignments[assignment.case_id] = assignment
    return counts, assignments, regions or scopes.catalog(db)


def case_view(db, case, item=None, context=None):
    item = item or request_query(db).filter(RescueRequest.id == case.request_id).one()
    row = RescueRequestOut.model_validate(item).model_dump(mode="json")
    assignment = context[1].get(case.request_id) if context is not None else db.query(RescueAssignment).filter(RescueAssignment.case_id == case.request_id).order_by(RescueAssignment.id.desc()).first()
    row.update(review_required=case.review_required, possible_duplicates=case.possible_duplicates,
               subject=case.subject_key, merged_into_id=case.merged_into_id,
               assignment=assignment_view(assignment) if assignment else None,
               submission_count=context[0].get(case.request_id, 0) if context is not None else db.query(CaseSubmission).filter(CaseSubmission.case_id.in_(case_family(case.request_id))).count())
    regions = context[2] if context is not None else scopes.catalog(db)
    row["scope_region_id"] = scopes.for_case(row, regions)
    row["scope_region_name"] = regions["roots"].get(row["scope_region_id"], {}).get("name")
    return row


def case_family(case_id):
    family = select(RescueCase.request_id).where(RescueCase.request_id == case_id).cte("case_family", recursive=True)
    family = family.union_all(select(RescueCase.request_id).join(family, RescueCase.merged_into_id == family.c.request_id))
    return select(family.c.request_id)


def assignment_view(row):
    return {key: getattr(row, key) for key in ("id", "case_id", "team_id", "status", "assisted_people", "note", "updated_at")}


def candidates(db, record, subject):
    phone, address, name = phone_key(record.get("contact")), " ".join(address_key(record.get("location"))), text_key(subject)
    point = (record.get("coordinate") or {}).get("coordinates")
    exact, possible = [], []
    for case, item in case_rows(db).filter(RescueCase.merged_into_id.is_(None)):
        same_phone = bool(phone and phone == phone_key(item.contact))
        same_address = bool(address and address == " ".join(address_key(item.location)))
        same_content = len(text_key(record.get("content"))) >= 10 and text_key(record.get("content")) == text_key(item.content)
        row_point = (RescueRequestOut.model_validate(item).coordinate or {}).get("coordinates")
        close = bool(point and row_point and km_between(point, row_point) < 0.05)
        # A phone/address alone never identifies a household. Require the named
        # beneficiary as a third signal, and require review for ambiguous legacy data.
        if same_phone and same_address and name and name == case.subject_key and not case.review_required:
            exact.append(case)
        elif same_phone or same_address or close or same_content:
            possible.append(case.request_id)
    return exact, possible[:50]


def submit(db, user, data):
    from ai.extraction import extract_post
    from app.services.processing_service import ProcessingService
    ensure_cases(db)  # Transaction lock covers matching, creation and idempotency together.
    payload = data.model_dump(mode="json")
    fingerprint = hashlib.sha256(json.dumps(payload, sort_keys=True, ensure_ascii=False).encode()).hexdigest()
    previous = db.query(CaseSubmission).filter_by(owner_id=user["id"], idempotency_key=data.idempotency_key).first()
    if previous:
        if previous.fingerprint != fingerprint:
            raise HTTPException(409, "Mã gửi đã được dùng cho nội dung khác; hãy tạo lần gửi mới")
        return submission_view(db, previous)
    record = extract_post(data.content)
    record.update(content=data.content)
    for key in ("contact", "location", "coordinate", "affected_people"):
        value = getattr(data, key)
        if value is not None and value != "":
            record[key] = value
    exact, possible = candidates(db, record, data.subject)
    active = [case for case in exact if db.get(RescueRequest, case.request_id).status not in ("resolved", "rejected")]
    case = active[-1] if len(active) == 1 else exact[-1] if len(exact) == 1 else None
    if case and db.get(RescueRequest, case.request_id).status in ("resolved", "rejected"):
        if data.episode == "check":
            raise HTTPException(409, {"code": "episode_confirmation", "message": "Có dấu hiệu trùng hồ sơ đã kết thúc. Đây là bài đăng lại hay tình huống mới phát sinh?"})
        if data.episode == "new":
            if len(data.note.strip()) < 3:
                raise HTTPException(422, "Ghi rõ tình huống mới phát sinh")
            possible.append(case.request_id)
            case = None
    elif case and data.episode == "new":
        raise HTTPException(409, "Trường hợp này vẫn đang được tiếp nhận; hãy bổ sung vào hồ sơ hiện có")
    if not case:
        result = ProcessingService.process(db, [record], geocode=True, commit=False, deduplicate=False)
        row = result["results"][0]
        if row["status"] != "created":
            raise HTTPException(422, row.get("error") or "Chưa tạo được yêu cầu")
        item = db.get(RescueRequest, row["id"])
        case = RescueCase(request_id=item.id, subject_key=text_key(data.subject), phone_key=phone_key(item.contact),
                          address_key=" ".join(address_key(item.location)), review_required=bool(possible or len(exact) > 1),
                          possible_duplicates=list(dict.fromkeys(possible + [c.request_id for c in exact])))
        db.add(case)
        db.flush()
    submission = CaseSubmission(case_id=case.request_id, owner_id=user["id"], idempotency_key=data.idempotency_key,
                                fingerprint=fingerprint, payload=payload)
    db.add(submission)
    event(db, case.request_id, user, data.note or "Tiếp nhận bài cầu cứu", {"submission": {"linked": True}})
    db.commit()
    return submission_view(db, submission)


def submission_view(db, submission):
    case = canonical_case(db, submission.case_id)
    item = request_query(db).filter(RescueRequest.id == case.request_id).one()
    row = RescueRequestOut.model_validate(item)
    # Citizens see their own source and case outcome, never other submitters' sources.
    return {"id": submission.id, "case_id": case.request_id, "created_at": submission.created_at,
            "payload": submission.payload, "status": row.status, "location": row.location,
            "coordinate": row.coordinate, "urgency_score": row.urgency_score,
            "prediction": {"urgency_label": (row.prediction or {}).get("urgency_label"),
                           "warnings": (row.prediction or {}).get("warnings", [])},
            "review_required": case.review_required,
            "updates": [{"status": a.status, "assisted_people": a.assisted_people, "updated_at": a.updated_at}
                        for a in db.query(RescueAssignment).filter_by(case_id=case.request_id).order_by(RescueAssignment.id)]}


def start_tracking(db, user, replace):
    team = team_for(db, user)
    db.refresh(team, with_for_update=True)
    if team.tracker_hash and (team.received_at or team.tracking_started_at) and (team.received_at or team.tracking_started_at) > now() - timedelta(seconds=90) and not replace:
        raise HTTPException(409, "Đội đang có thiết bị chia sẻ vị trí. Chọn thay thiết bị để tiếp quản.")
    token = secrets.token_urlsafe(32)
    team.tracker_hash = hashlib.sha256(token.encode()).hexdigest()
    team.tracking_user_id, team.tracking_started_at = user["id"], now()
    team.longitude = team.latitude = team.received_at = team.measured_at = team.accuracy_m = None
    db.commit()
    return {"tracking_token": token, "team": team_view(team)}


def update_position(db, user, data):
    team = team_for(db, user)
    db.refresh(team, with_for_update=True)
    if team.tracking_user_id != user["id"] or not team.tracker_hash or not secrets.compare_digest(team.tracker_hash, hashlib.sha256(data.tracking_token.encode()).hexdigest()):
        raise HTTPException(409, "Thiết bị này không còn là nguồn vị trí của đội")
    sample = data.measured_at
    if sample.tzinfo is None or abs((now() - sample).total_seconds()) > 90:
        raise HTTPException(422, "Vị trí quá cũ hoặc đồng hồ thiết bị chưa đúng")
    if team.measured_at and sample <= team.measured_at:
        raise HTTPException(409, "Bỏ qua vị trí cũ hơn bản cập nhật hiện tại")
    team.longitude, team.latitude, team.accuracy_m = data.longitude, data.latitude, data.accuracy_m
    team.measured_at, team.received_at = sample, now()
    db.commit()
    return team_view(team)


def claim_case(db, user, case_id, note):
    team = team_for(db, user)
    db.refresh(team, with_for_update=True)
    case = canonical_case(db, case_id, lock=True)
    item = db.execute(select(RescueRequest).where(RescueRequest.id == case.request_id).with_for_update()).scalar_one()
    if item.status != "pending" or case.review_required:
        raise HTTPException(409, "Hồ sơ cần được xác minh, còn nghi trùng hoặc đã kết thúc")
    if db.query(RescueAssignment).filter(RescueAssignment.status.in_(ACTIVE),
            (RescueAssignment.case_id == case.request_id) | (RescueAssignment.team_id == team.id)).first():
        raise HTTPException(409, "Hồ sơ đã có đội nhận hoặc đội của bạn đang có nhiệm vụ")
    assignment = RescueAssignment(case_id=case.request_id, team_id=team.id, actor_id=user["id"], note=note)
    db.add(assignment)
    item.status = "in_progress"
    event(db, case.request_id, user, note, {"assignment": {"team_id": team.id, "status": "accepted"}})
    db.commit()
    return assignment_view(assignment)


def update_assignment(db, user, assignment_id, data):
    team = team_for(db, user)
    db.refresh(team, with_for_update=True)
    assignment = db.execute(select(RescueAssignment).where(RescueAssignment.id == assignment_id).with_for_update()).scalar_one_or_none()
    if not assignment or assignment.team_id != team.id:
        raise HTTPException(404, "Không tìm thấy nhiệm vụ của đội")
    transitions = {"accepted": ("en_route", "cancelled"), "en_route": ("on_site", "cancelled"),
                   "on_site": ("completed", "partial", "cancelled")}
    if data.status not in transitions.get(assignment.status, ()):
        raise HTTPException(409, "Chuyển bước nhiệm vụ không hợp lệ; hãy tải lại")
    item = db.execute(select(RescueRequest).where(RescueRequest.id == assignment.case_id).with_for_update()).scalar_one()
    if data.status in ("completed", "partial") and data.assisted_people < 1:
        raise HTTPException(422, "Ghi số người đã hỗ trợ; dùng hủy nếu chưa hỗ trợ được ai")
    if data.status == "completed" and item.affected_people:
        previous = db.query(func.coalesce(func.sum(RescueAssignment.assisted_people), 0)).filter(
            RescueAssignment.case_id == assignment.case_id, RescueAssignment.status.in_(("completed", "partial"))).scalar()
        if previous + data.assisted_people < item.affected_people:
            raise HTTPException(422, "Chưa hỗ trợ đủ số người trong hồ sơ; chọn Còn người cần hỗ trợ")
    assignment.status, assignment.note, assignment.updated_at = data.status, data.note, now()
    assignment.assisted_people = data.assisted_people if data.status in ("completed", "partial") else 0
    if data.status == "completed":
        item.status = "resolved"
    elif data.status in ("partial", "cancelled"):
        item.status = "pending"
    event(db, assignment.case_id, user, data.note, {"assignment": assignment_view(assignment) | {"updated_at": now().isoformat()}})
    db.commit()
    return assignment_view(assignment)


def verify_case(db, user, case_id, data):
    require_rescuer(user)
    case = canonical_case(db, case_id, lock=True)
    item = db.execute(select(RescueRequest).where(RescueRequest.id == case.request_id).with_for_update()).scalar_one()
    if canonical_status(item.status) not in ("unverified", "pending"):
        raise HTTPException(409, "Chỉ xác minh hồ sơ đang chờ")
    if case.review_required and not data.distinct:
        raise HTTPException(409, "Cần xác nhận đây là trường hợp riêng hoặc gộp vào hồ sơ đã có")
    from app.schemas.review_schema import ReviewInput
    from app.services.request_management_service import review_request
    values = {"status": "pending", "note": data.note, "actor": f"{user['name']} ({user['email']})"}
    for field in ("location", "contact", "coordinate"):
        if getattr(data, field) is not None:
            values[field] = getattr(data, field)
    case.review_required, case.possible_duplicates, item.status = False, [], "pending"
    event(db, case.request_id, user, data.note, {"verification": {"distinct": data.distinct, "status": "pending"}})
    # Reuse existing coordinate validation, audit and AI refresh when source fields change.
    item = review_request(db, case.request_id, ReviewInput(**values))
    case.phone_key, case.address_key = phone_key(item.contact), " ".join(address_key(item.location))
    db.commit()
    return case_view(db, case)


def merge_case(db, user, source_id, target_id, note):
    require_rescuer(user)
    # Serialize review with submission matching; stable lock order prevents cycles.
    db.execute(select(func.pg_advisory_xact_lock(1416, 0)))
    source, target = canonical_case(db, source_id), canonical_case(db, target_id)
    if source.request_id == target.request_id:
        raise HTTPException(409, "Hai bài đã thuộc cùng hồ sơ")
    for id_ in sorted((source.request_id, target.request_id)):
        canonical_case(db, id_, lock=True)
        db.execute(select(RescueRequest).where(RescueRequest.id == id_).with_for_update()).scalar_one()
    if db.query(RescueAssignment).filter(RescueAssignment.case_id.in_((source.request_id, target.request_id)), RescueAssignment.status.in_(ACTIVE)).first():
        raise HTTPException(409, "Cần kết thúc hoặc hủy nhiệm vụ đang hoạt động trước khi gộp")
    source.merged_into_id = target.request_id
    # Keep each submission's original case reference so a reviewed merge can be undone.
    event(db, source.request_id, user, note, {"merge": {"target_id": target.request_id}})
    event(db, target.request_id, user, note, {"merge": {"source_id": source.request_id}})
    db.commit()
    return case_view(db, target)


def eligible_points(db, region_id=None, regions=None):
    busy = select(RescueAssignment.case_id).where(RescueAssignment.status.in_(ACTIVE))
    regions = regions or scopes.catalog(db)
    selected_id = scopes.selected(db, region_id, regions)["id"] if region_id is not None else None
    groups = {}
    for case, item in case_rows(db).filter(
            RescueCase.merged_into_id.is_(None), RescueCase.review_required.is_(False),
            or_(RescueRequest.status.in_(("pending", "unverified")), RescueRequest.status.is_(None),
                RescueRequest.status.notin_(tuple(TRANSITIONS))),
            ~RescueCase.request_id.in_(busy), RescueRequest.coordinate.is_not(None)):
        row = RescueRequestOut.model_validate(item)
        case_region = scopes.for_case({"region_id": row.region_id, "location": row.location}, regions)
        if selected_id is not None and case_region != selected_id:
            continue
        point = (row.coordinate or {}).get("coordinates")
        if point:
            key = tuple(point)
            entry = groups.setdefault(key, {"coordinate": list(point), "case_ids": [], "region_ids": [], "unknown_cases": 0})
            entry["case_ids"].append(case.request_id)
            if case_region is None:
                entry["unknown_cases"] += 1
            elif case_region not in entry["region_ids"]:
                entry["region_ids"].append(case_region)
    return list(groups.values())


def scope_options(db, regions=None):
    regions = regions or scopes.catalog(db)
    counts, unknown = {}, 0
    for point in eligible_points(db, regions=regions):
        unknown += point["unknown_cases"]
        for id_ in point["region_ids"]:
            counts[id_] = counts.get(id_, 0) + 1
    return {"regions": sorted([{**row, "point_count": counts.get(id_, 0)} for id_, row in regions["roots"].items()], key=lambda row: row["name"]),
            "unknown_region_cases": unknown}


def start_search(db, user, region_id):
    from app.services.geocode_service import GeocodeService
    from app.services.job_service import enqueue
    require_rescuer(user)
    ensure_cases(db)
    scope = scopes.selected(db, region_id)
    team = team_for(db, user)
    if not team_view(team)["fresh"] or team.longitude is None or team.accuracy_m > 250:
        raise HTTPException(422, "Cần vị trí mới trong 90 giây và sai số không quá 250 m")
    service = GeocodeService()
    if not service.configured or not service.enabled:
        raise HTTPException(503, "Cần bật Geoapify và cấu hình GEOAPIFY_API_KEY để xếp hạng theo tuyến đường")
    latest = db.query(ProcessingJob).filter_by(owner_id=user["id"], kind="routes").order_by(ProcessingJob.created_at.desc()).first()
    origin = [team.longitude, team.latitude]
    points = eligible_points(db, scope["id"])
    # Visit nearby candidates first to produce useful provisional road results.
    # This only schedules requests: final ordering always uses provider distance_m.
    points.sort(key=lambda point: km_between(origin, point["coordinate"]))
    snapshot = {tuple(point["coordinate"]) for point in points}
    previous = (latest.report or {}) if latest else {}
    same_inputs = (previous.get("team_id") == team.id and previous.get("region_id") == scope["id"] and previous.get("origin")
                   and km_between(origin, previous["origin"]) < 0.05
                   and snapshot == {tuple(point) for point in previous.get("points", [])})
    if latest and same_inputs and latest.status in ("queued", "running", "completed") and latest.created_at > now() - timedelta(seconds=60):
        db.commit()
        return {"id": latest.id, "reused": True}
    for job in db.query(ProcessingJob).filter(ProcessingJob.owner_id == user["id"], ProcessingJob.kind == "routes", ProcessingJob.status.in_(("queued", "running", "blocked", "failed"))):
        job.status, job.payload, job.updated_at = "cancelled", {}, now()
    db.flush()
    payload = {"points": points, "origin": origin, "team_id": team.id, "measured_at": team.measured_at.isoformat(),
               "region_id": scope["id"], "region_name": scope["name"]}
    job = enqueue(db, "routes", payload, user["id"])
    return {"id": job.id, "reused": False}


def search_view(db, user, job_id):
    job = db.get(ProcessingJob, job_id)
    if not job or job.owner_id != user["id"] or job.kind != "routes":
        raise HTTPException(404, "Không tìm thấy lượt tìm đường")
    report = job.report or {}
    eligible = ({tuple(point["coordinate"]): point["case_ids"] for point in eligible_points(db, report["region_id"])}
                if report.get("region_id") else {})
    destinations = []
    for result in sorted(report.get("routes", []), key=lambda entry: entry["route"]["distance_m"]):
        ids = eligible.get(tuple(result["coordinate"]), [])
        if not ids:
            continue
        destinations.append({"coordinate": result["coordinate"], "case_ids": ids, "route": result["route"],
                             "cases": [case_view(db, db.get(RescueCase, id_)) for id_ in ids]})
        if len(destinations) == 3:
            break
    return {"id": job.id, "status": job.status, "progress": job.progress, "total": job.total,
            "origin": report.get("origin"), "measured_at": report.get("measured_at"),
            "complete": bool(report.get("region_id")) and job.status == "completed" and not report.get("unrouted") and set(eligible).issubset({tuple(p) for p in report.get("points", [])}),
            "region_id": report.get("region_id"), "region_name": report.get("region_name"),
            "destinations": destinations, "unrouted": report.get("unrouted", []), "error": job.error,
            "created_at": job.created_at}
