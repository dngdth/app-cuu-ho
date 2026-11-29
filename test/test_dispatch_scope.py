"""Province isolation, GPS detection cache and explicit single-destination routing."""
from datetime import timedelta
from unittest.mock import Mock
import pytest
import requests
from fastapi import HTTPException
from app.core import config
from app.models import Region, RescueRequest
from app.models.dispatch_model import RescueCase
from app.models.operations_model import ProcessingJob, ProviderCache
from app.services import dispatch_service as service
from app.services import dispatch_scope_service as scopes
from app.services.geocode_service import GeocodeService
from app.services.geoapify_service import GeoapifyService, ProviderError
from app.services.job_service import claim, run_step
from test.test_dispatch import db, users, client, login, ready_routes, hue_scope  # noqa: F401
from test.test_prototype import MemoryStore


def add_case(db, title, region_id=None, location=None, lng=107.58):
    row = RescueRequest(title=title, status="unverified", region_id=region_id, location=location,
                       coordinate=service.func.ST_SetSRID(service.func.ST_MakePoint(lng, 16.46), 4326))
    db.add(row)
    db.flush()
    return row


def configured(monkeypatch):
    monkeypatch.setattr(GeocodeService, "configured", property(lambda _: True))
    monkeypatch.setattr(GeocodeService, "enabled", property(lambda _: True))


def test_province_filter_includes_children_and_historic_hue_alias_excludes_unknown(db, users):
    regions = scopes.catalog(db)
    hue, danang = regions["by_key"]["hue"], regions["by_key"]["da nang"]
    child = Region(name="Phú Xuân", parent_id=hue)
    alias = Region(name="Thừa Thiên - Huế")
    db.add_all([child, alias]); db.flush()
    first = add_case(db, "Hue district", child.id)
    second = add_case(db, "Hue historic", alias.id)
    third = add_case(db, "Hue explicit address", location="10/82 Đào Duy Anh, Thành phố Huế")
    other = add_case(db, "Da Nang same coordinates", danang)
    unknown = add_case(db, "Unknown province")
    db.commit(); service.ensure_cases(db)
    hue_points = service.eligible_points(db, hue)
    ids = {id_ for point in hue_points for id_ in point["case_ids"]}
    assert ids == {first.id, second.id, third.id}
    assert other.id not in ids and unknown.id not in ids
    assert len(hue_points) == 1  # Same physical point, three independently tracked cases.
    options = service.scope_options(db)
    assert options["unknown_region_cases"] == 1
    assert next(r for r in options["regions"] if r["id"] == hue)["point_count"] == 1
    assert next(r for r in options["regions"] if r["id"] == danang)["point_count"] == 1


def test_jobs_and_cached_searches_are_isolated_by_province(db, users, monkeypatch):
    ready_routes(db, users["rescue"])
    configured(monkeypatch)
    regions = scopes.catalog(db)
    hue, danang = regions["by_key"]["hue"], regions["by_key"]["da nang"]
    # Identical coordinates must not make a result from another province reusable.
    for row in db.query(RescueRequest):
        add_case(db, "Other province", danang, lng=107.58 + row.id * .001)
    db.commit(); service.ensure_cases(db)
    first = service.start_search(db, users["rescue"], hue)
    first_job = db.get(ProcessingJob, first["id"])
    first_ids = {id_ for point in first_job.payload["points"] for id_ in point["case_ids"]}
    assert all(db.get(RescueRequest, id_).location == "Huế" for id_ in first_ids)
    second = service.start_search(db, users["rescue"], danang)
    second_job = db.get(ProcessingJob, second["id"])
    assert first["id"] != second["id"] and not second["reused"]
    assert first_job.status == "cancelled"
    assert second_job.report["region_id"] == danang
    assert all(db.get(RescueRequest, id_).region_id == danang for point in second_job.payload["points"] for id_ in point["case_ids"])


def test_search_requires_province_and_cancel_is_owned(client, db, users, monkeypatch):
    ready_routes(db, users["rescue"])
    configured(monkeypatch)
    login(client, "rescue")
    assert client.post("/dispatch/searches", json={}).status_code == 422
    assert client.post("/dispatch/searches", json={"region_id": 999999}).status_code == 422
    response = client.post("/dispatch/searches", json={"region_id": hue_scope(db)})
    assert response.status_code == 202, response.text
    id_ = response.json()["id"]
    login(client, "second")
    assert client.post(f"/dispatch/searches/{id_}/cancel").status_code == 404
    login(client, "rescue")
    assert client.post(f"/dispatch/searches/{id_}/cancel").json()["status"] == "cancelled"


def test_gps_detection_is_cached_separately_from_routing_and_has_manual_fallback(db, users, monkeypatch):
    ready_routes(db, users["rescue"])
    reverse = Mock(return_value={"province": "Thành phố Huế", "country_code": "vn"})
    monkeypatch.setattr(GeocodeService, "reverse_region", reverse)
    team = service.team_for(db, users["rescue"])
    first = scopes.detect(db, team)
    assert first["name"] == "Huế" and first["cached"] is False
    assert scopes.detect(db, team)["cached"] is True and reverse.call_count == 1
    reverse.side_effect = ProviderError("no_match")
    with pytest.raises(HTTPException) as exc:
        scopes.detect(db, team, refresh=True)
    assert exc.value.status_code == 503
    # An explicit user choice remains available; detection failure never selects all regions.
    assert len(service.eligible_points(db, first["id"])) == 4


def test_reverse_adapter_uses_geocoding_budget_and_supported_endpoint(monkeypatch):
    monkeypatch.setattr(config, "GEOCODING_ENABLED", True)
    store, reservations = MemoryStore(), []
    store.reserve = lambda name: reservations.append(name)
    get = Mock(return_value=Mock(status_code=200, json=lambda: {"results": [{"state": "Huế", "country_code": "vn"}]}))
    monkeypatch.setattr(requests, "get", get)
    adapter = GeoapifyService(api_key="test-only", store=store)
    assert adapter.reverse_region([107.58, 16.46])["province"] == "Huế"
    adapter.reverse_region([107.58, 16.46])
    assert reservations == ["geocoding"] and get.call_count == 1
    assert get.call_args.args[0].endswith("/geocode/reverse")
    assert get.call_args.kwargs["params"]["type"] == "state"


def test_reading_a_case_does_not_route_and_explicit_button_endpoint_uses_latest_position(client, db, users, monkeypatch):
    ready_routes(db, users["rescue"])
    login(client, "rescue")
    id_ = db.query(RescueRequest).order_by(RescueRequest.id).first().id
    route = Mock(return_value={"geometry": {"type": "LineString", "coordinates": [[107.58, 16.46], [107.581, 16.46]]}, "distance_m": 1234, "duration_s": 150})
    monkeypatch.setattr(GeocodeService, "route", route)
    assert client.get(f"/dispatch/cases/{id_}").status_code == 200
    assert route.call_count == 0
    team = service.team_for(db, users["rescue"])
    team.longitude = 107.582
    db.commit()
    response = client.post(f"/dispatch/cases/{id_}/route")
    assert response.status_code == 200, response.text
    assert route.call_args.args[0] == [107.582, 16.46]
    assert response.json()["origin"] == [107.582, 16.46]
    assert response.json()["route"]["distance_m"] == 1234


def test_old_unscoped_jobs_do_not_keep_spending_routing_quota(db, users, monkeypatch):
    route = Mock(side_effect=AssertionError("Unscoped legacy jobs must not call routing"))
    monkeypatch.setattr(GeocodeService, "route", route)
    db.add(ProcessingJob(id="legacy-unscoped", kind="routes", owner_id=users["rescue"]["id"],
        status="queued", progress=0, total=1, payload={"points": [{"coordinate": [107, 16], "case_ids": [1]}]}, report={}))
    db.commit()
    claim(db, "worker")
    assert not run_step(db, "legacy-unscoped", "worker")
    assert db.get(ProcessingJob, "legacy-unscoped").status == "cancelled"
    assert route.call_count == 0
