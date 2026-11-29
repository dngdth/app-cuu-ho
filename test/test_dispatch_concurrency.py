"""Use separate committed connections to exercise competing claims, not a shared mock session."""
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
import uuid
from fastapi import HTTPException
from sqlalchemy import create_engine, func, text
from sqlalchemy.orm import sessionmaker
from app.core.config import DATABASE_URL
from app.db.database import Base
from app.models import User, RescueRequest
from app.models.dispatch_model import RescueCase, RescueAssignment
from app.services.dispatch_service import claim_case


def test_two_teams_claim_simultaneously_only_one_wins():
    schema = "dispatch_race_" + uuid.uuid4().hex
    base = create_engine(DATABASE_URL)
    engine = create_engine(DATABASE_URL, connect_args={"options": f"-csearch_path={schema},public"}).execution_options(schema_translate_map={None: schema})
    try:
        with base.begin() as connection:
            connection.execute(text(f'CREATE SCHEMA "{schema}"'))
        Base.metadata.create_all(engine)
        factory = sessionmaker(bind=engine, autoflush=False)
        with factory() as db:
            accounts = [User(email=f"race{i}@example.test", name=f"Race {i}", role="rescuer", password_hash="unused") for i in range(2)]
            db.add_all(accounts)
            request = RescueRequest(title="Concurrent claim", status="pending", coordinate=func.ST_SetSRID(func.ST_MakePoint(107.58, 16.46), 4326))
            db.add(request)
            db.flush()
            db.add(RescueCase(request_id=request.id))
            db.commit()
            users = [{"id": a.id, "name": a.name, "email": a.email, "role": a.role} for a in accounts]
            id_ = request.id
        barrier = Barrier(2)
        def attempt(user):
            with factory() as db:
                barrier.wait(timeout=10)
                try:
                    claim_case(db, user, id_, "Đồng thời nhận nhiệm vụ")
                    return 200
                except HTTPException as exc:
                    db.rollback()
                    return exc.status_code
        with ThreadPoolExecutor(max_workers=2) as pool:
            statuses = list(pool.map(attempt, users))
        assert sorted(statuses) == [200, 409]
        with factory() as db:
            assert db.query(RescueAssignment).count() == 1
            assert db.get(RescueRequest, id_).status == "in_progress"
    finally:
        engine.dispose()
        # The only dropped schema is the UUID-named schema this test just created.
        with base.begin() as connection:
            connection.execute(text(f'DROP SCHEMA IF EXISTS "{schema}" CASCADE'))
        base.dispose()
