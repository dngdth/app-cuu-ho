"""Field workflow, household identity, privacy and road-distance ranking in isolated schemas."""
from contextlib import nullcontext
from datetime import timedelta
import uuid
import pytest
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient
from app.core.security import AccessMiddleware, hash_password
from app.dependencies import get_db
from app.models import RescueRequest, User
from app.models.dispatch_model import CaseSubmission, RescueCase, RescueAssignment
from app.models.operations_model import ProcessingJob
from app.routers import auth_router, dispatch_router, rescue_request_router, processing_router
from app.schemas.dispatch_schema import SubmissionInput, VerifyInput, PositionInput, AssignmentInput
from app.services import dispatch_service as service
from app.services.geocode_service import GeocodeService
from app.services.geoapify_service import GeoapifyService, ProviderError
from app.services.provider_store import ProviderLimit
from app.services.job_service import claim, run_step
from test.test_processing import db  # noqa: F401

ADDRESS = "10/82 Đào Duy Anh, Phú Xuân, Thành phố Huế"


@pytest.fixture
def users(db):
    encoded = hash_password("dispatch-test-password")
    result = {}
    for name, role in (("citizen", "citizen"), ("other", "citizen"), ("rescue", "rescuer"), ("second", "rescuer"), ("admin", "admin")):
        row = User(email=f"{name}@example.test", name=name, role=role, password_hash=encoded)
        db.add(row)
        db.flush()
        result[name] = {"id": row.id, "name": name, "email": row.email, "role": role}
    db.commit()
    return result


@pytest.fixture
def client(db, users):
    app = FastAPI()
    for router in (auth_router, dispatch_router, rescue_request_router, processing_router):
        app.include_router(router.router)
    app.add_middleware(AccessMiddleware, session_factory=lambda: nullcontext(db))
    app.dependency_overrides[get_db] = lambda: db
    with TestClient(app) as client:
        yield client


def login(client, name):
    response = client.post("/auth/login", json={"email": f"{name}@example.test", "password": "dispatch-test-password"})
    assert response.status_code == 200, response.text
    client.headers["X-CSRF-Token"] = response.json()["csrf_token"]


def source(**kwargs):
    return SubmissionInput(idempotency_key=uuid.uuid4().hex, content="Có 3 người đang chờ cứu hộ", subject="Gia đình cô Lan",
        contact="0901234567", location=ADDRESS, coordinate={"type": "Point", "coordinates": [107.58, 16.46]}, **kwargs)


def test_citizen_registration_privacy_and_csrf(client, db):
    assert client.get("/rescue_request/").status_code == 401
    assert client.post("/auth/register", json={"name": "New", "email": "new@example.test", "password": "long-registration-password", "role": "rescuer"}).status_code == 422
    assert client.post("/auth/register", json={"name": "New", "email": "new@example.test", "password": "long-registration-password"}).status_code == 201
    login(client, "citizen")
    assert client.get("/rescue_request/").status_code == 403
    assert client.get("/dispatch/board").status_code == 403
    assert client.post("/processing/import", json={"records": []}).status_code == 403
    assert client.post("/dispatch/submissions", json=source().model_dump(), headers={"X-CSRF-Token": "wrong"}).status_code == 403
    response = client.post("/dispatch/submissions", json=source().model_dump())
    assert response.status_code == 201, response.text
    case_id = response.json()["case_id"]
    assert client.get(f"/dispatch/cases/{case_id}").status_code == 403
    login(client, "other")
    assert client.get("/dispatch/mine").json() == []
    assert db.query(RescueRequest).count() == 1


def test_legacy_null_status_remains_visible_for_rescue_review(client, db):
    row = RescueRequest(title="Legacy request awaiting verification", status=None)
    db.add(row)
    db.commit()
    login(client, "rescue")
    response = client.get("/dispatch/board")
    assert response.status_code == 200, response.text
    assert next(item for item in response.json()["cases"] if item["id"] == row.id)["status"] == "unverified"
    verified = client.post(f"/dispatch/cases/{row.id}/verify", json={"note": "Đã đối chiếu hồ sơ cũ chưa có trạng thái"})
    assert verified.status_code == 200, verified.text
    assert verified.json()["status"] == "pending"


def test_two_posts_one_household_closed_case_and_new_episode(db, users):
    first = service.submit(db, users["citizen"], source())
    payload = source().model_copy(update={"content": "Xin hỗ trợ gấp gia đình cô Lan đang bị cô lập", "contact": "+84 901 234 567"})
    second = service.submit(db, users["other"], payload)
    assert first["case_id"] == second["case_id"]
    assert db.query(RescueRequest).count() == 1
    id_ = first["case_id"]
    service.verify_case(db, users["rescue"], id_, VerifyInput(note="Đã gọi đối chiếu gia đình"))
    task = service.claim_case(db, users["rescue"], id_, "Đội nhận hỗ trợ")
    with pytest.raises(HTTPException) as exc:
        service.claim_case(db, users["second"], id_, "Đội khác nhận")
    assert exc.value.status_code == 409
    db.rollback()
    for status in ("en_route", "on_site", "completed"):
        service.update_assignment(db, users["rescue"], task["id"], AssignmentInput(status=status, note="Đã cập nhật hiện trường", assisted_people=3 if status == "completed" else 0))
    assert service.submission_view(db, db.query(CaseSubmission).filter_by(owner_id=users["other"]["id"]).one())["status"] == "resolved"
    with pytest.raises(HTTPException) as exc:
        service.submit(db, users["other"], source())
    assert exc.value.detail["code"] == "episode_confirmation"
    db.rollback()
    repost = service.submit(db, users["other"], source(episode="repost"))
    assert repost["case_id"] == id_ and repost["status"] == "resolved"
    new = service.submit(db, users["citizen"], source(episode="new", note="Nước dâng trở lại, phát sinh tình huống mới"))
    assert new["case_id"] != id_ and new["review_required"]
    assert db.query(RescueRequest).count() == 2


def test_same_address_different_households_and_idempotency(db, users):
    payload = source()
    first = service.submit(db, users["citizen"], payload)
    repeat = service.submit(db, users["citizen"], payload)
    assert repeat["id"] == first["id"]
    with pytest.raises(HTTPException):
        service.submit(db, users["citizen"], payload.model_copy(update={"content": "Nội dung khác"}))
    db.rollback()
    other = service.submit(db, users["other"], source().model_copy(update={"subject": "Gia đình chú Nam", "contact": "0987654321"}))
    assert other["case_id"] != first["case_id"] and other["review_required"]
    with pytest.raises(HTTPException):
        service.claim_case(db, users["rescue"], other["case_id"], "Chưa đối chiếu trùng")
    db.rollback()
    service.verify_case(db, users["rescue"], other["case_id"], VerifyInput(distinct=True, note="Hai hộ khác nhau trong cùng tòa nhà"))
    assert not db.get(RescueCase, other["case_id"]).review_required


def test_merge_preserves_sources_and_admin_can_undo(client, db, users):
    first = service.submit(db, users["citizen"], source())
    other = service.submit(db, users["other"], source().model_copy(update={"subject": "Bài đăng hộ cô Lan", "contact": ""}))
    service.merge_case(db, users["rescue"], other["case_id"], first["case_id"], "Đã gọi xác nhận cùng gia đình")
    assert service.submission_view(db, db.get(CaseSubmission, other["id"]))["case_id"] == first["case_id"]
    login(client, "admin")
    response = client.post(f"/dispatch/cases/{other['case_id']}/unmerge", json={"note": "Đối chiếu phát hiện hai hộ khác nhau"})
    assert response.status_code == 200, response.text
    assert service.submission_view(db, db.get(CaseSubmission, other["id"]))["case_id"] == other["case_id"]


def test_tracking_source_replacement_old_samples_and_freshness(db, users):
    user = users["rescue"]
    tracking = service.start_tracking(db, user, False)
    with pytest.raises(HTTPException):
        service.start_tracking(db, user, False)
    db.rollback()
    def sample(token, timestamp=None):
        return PositionInput(tracking_token=token, longitude=107.58, latitude=16.46, accuracy_m=15, measured_at=timestamp or service.now())
    team = service.update_position(db, user, sample(tracking["tracking_token"]))
    assert team["fresh"]
    with pytest.raises(HTTPException):
        service.update_position(db, user, sample(tracking["tracking_token"], service.now() - timedelta(minutes=2)))
    db.rollback()
    replacement = service.start_tracking(db, user, True)
    with pytest.raises(HTTPException):
        service.update_position(db, user, sample(tracking["tracking_token"]))
    db.rollback()
    assert service.update_position(db, user, sample(replacement["tracking_token"]))["fresh"]


def ready_routes(db, user):
    for index in range(1, 5):
        db.add(RescueRequest(title=f"Case {index}", content=f"Case {index}", location="Huế", status="pending",
            coordinate=service.func.ST_SetSRID(service.func.ST_MakePoint(107.58 + index * 0.001, 16.46), 4326)))
    db.commit()
    service.ensure_cases(db)
    tracking = service.start_tracking(db, user, False)
    service.update_position(db, user, PositionInput(tracking_token=tracking["tracking_token"], longitude=107.58, latitude=16.46, accuracy_m=10, measured_at=service.now()))


def hue_scope(db):
    regions = service.scopes.catalog(db)
    return regions["by_key"]["hue"]


def test_roads_rank_all_candidates_by_distance_not_time_or_air_distance(db, users, monkeypatch):
    ready_routes(db, users["rescue"])
    cases = db.query(RescueRequest).order_by(RescueRequest.id).all()
    cases[1].status, cases[2].status, cases[3].status = "unverified", None, "unverified"
    db.commit()
    distances = [9000, 1000, 3000, 2000]
    monkeypatch.setattr(GeocodeService, "configured", property(lambda _: True))
    monkeypatch.setattr(GeocodeService, "enabled", property(lambda _: True))
    calls = []
    def route(self, start, end, mode="drive"):
        index = round((end[0] - 107.58) / 0.001) - 1
        calls.append(index)
        return {"distance_m": distances[index], "duration_s": 1000 - index * 100,
                "geometry": {"type": "LineString", "coordinates": [start, [start[0], end[1] + 0.01], end]}}
    monkeypatch.setattr(GeocodeService, "route", route)
    job = service.start_search(db, users["rescue"], hue_scope(db))
    assert claim(db, "worker") == job["id"]
    while run_step(db, job["id"], "worker"):
        pass
    result = service.search_view(db, users["rescue"], job["id"])
    assert result["complete"] and sorted(calls) == [0, 1, 2, 3]
    assert [p["route"]["distance_m"] for p in result["destinations"]] == [1000, 2000, 3000]
    assert db.get(ProcessingJob, job["id"]).payload == {}
    assert db.get(RescueRequest, cases[1].id).status == "unverified"
    assert db.get(RescueRequest, cases[2].id).status is None
    id_ = result["destinations"][0]["case_ids"][0]
    service.verify_case(db, users["second"], id_, VerifyInput(note="Đã đối chiếu trước khi nhận xử lý"))
    service.claim_case(db, users["second"], id_, "Đội khác vừa nhận")
    assert all(id_ not in p["case_ids"] for p in service.search_view(db, users["rescue"], job["id"])["destinations"])


def test_routing_excludes_finished_merged_and_suspected_cases(db, users):
    ready_routes(db, users["rescue"])
    rows = db.query(RescueRequest).order_by(RescueRequest.id).all()
    rows[0].status, rows[1].status, rows[2].status = "resolved", "rejected", "in_progress"
    for index, status in enumerate(("unverified", "pending"), 5):
        item = RescueRequest(title=f"Excluded {index}", status=status,
            coordinate=service.func.ST_SetSRID(service.func.ST_MakePoint(107.58 + index * .001, 16.46), 4326))
        db.add(item)
    db.commit()
    service.ensure_cases(db)
    extras = db.query(RescueRequest).filter(RescueRequest.title.like("Excluded%")).order_by(RescueRequest.id).all()
    db.get(RescueCase, extras[0].id).review_required = True
    db.get(RescueCase, extras[1].id).merged_into_id = rows[3].id
    db.commit()
    assert [id_ for point in service.eligible_points(db) for id_ in point["case_ids"]] == [rows[3].id]


def test_search_invalidates_old_single_point_result_when_candidates_or_origin_change(db, users, monkeypatch):
    ready_routes(db, users["rescue"])
    monkeypatch.setattr(GeocodeService, "configured", property(lambda _: True))
    monkeypatch.setattr(GeocodeService, "enabled", property(lambda _: True))
    first = service.start_search(db, users["rescue"], hue_scope(db))
    assert service.start_search(db, users["rescue"], hue_scope(db))["reused"]
    item = RescueRequest(title="New nearby unverified case", location="Huế", status="unverified",
        coordinate=service.func.ST_SetSRID(service.func.ST_MakePoint(107.5801, 16.46), 4326))
    db.add(item)
    db.commit()
    second = service.start_search(db, users["rescue"], hue_scope(db))
    assert second["id"] != first["id"] and not second["reused"]
    assert db.get(ProcessingJob, first["id"]).status == "cancelled"
    team = service.team_for(db, users["rescue"])
    team.longitude += .02
    team.received_at = team.measured_at = service.now()
    db.commit()
    third = service.start_search(db, users["rescue"], hue_scope(db))
    assert third["id"] != second["id"] and not third["reused"]


def test_route_quota_blocks_without_inventing_straight_routes(db, users, monkeypatch):
    ready_routes(db, users["rescue"])
    monkeypatch.setattr(GeocodeService, "configured", property(lambda _: True))
    monkeypatch.setattr(GeocodeService, "enabled", property(lambda _: True))
    def fail(*args, **kwargs):
        raise ProviderLimit("local_quota_exceeded")
    monkeypatch.setattr(GeocodeService, "route", fail)
    job = service.start_search(db, users["rescue"], hue_scope(db))
    claim(db, "worker")
    assert not run_step(db, job["id"], "worker")
    result = service.search_view(db, users["rescue"], job["id"])
    assert result["status"] == "blocked" and not result["complete"] and result["destinations"] == []


def test_provider_requests_shortest_distance_and_rejects_invalid_metrics(monkeypatch):
    seen = []
    def request(self, service_name, params):
        seen.append(params)
        return {"features": [{"geometry": {"type": "LineString", "coordinates": [[107, 16], [107.01, 16.01]]},
                              "properties": {"distance": 1234, "time": 100}}]}, False
    monkeypatch.setattr(GeoapifyService, "_request", request)
    assert GeoapifyService().route([107, 16], [107.01, 16.01])["distance_m"] == 1234
    assert seen[0]["type"] == "short" and seen[0]["units"] == "metric"
    assert seen[0]["lang"] == "en"  # Routing rejects vi with HTTP 400.
