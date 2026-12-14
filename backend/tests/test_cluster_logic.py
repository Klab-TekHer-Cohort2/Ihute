import os
import uuid
from datetime import datetime, timedelta, timezone

os.environ.setdefault("DATABASE_URL", "sqlite://")

from sqlalchemy import create_engine, text
from sqlalchemy.orm import Session

from cluster_logic import refresh_cluster_stats, update_cluster
from models import Alert, Cluster, User


def _insert_report(
    db: Session,
    *,
    now: datetime,
    days_ago: int = 0,
    status: str = "verified",
    crop: str = "maize",
    disease: str = "Northern leaf blight",
    confidence: float = 0.8,
) -> uuid.UUID:
    report_id = uuid.uuid4()
    reviewed_at = (now - timedelta(days=days_ago)).replace(tzinfo=None)
    db.execute(
        text(
            "INSERT INTO reports "
            "(id, crop, confirmed_disease, district, sector, status, reviewed_at, confidence) "
            "VALUES (:id, :crop, :disease, :district, :sector, :status, :reviewed_at, :confidence)"
        ),
        {
            "id": report_id.hex,
            "crop": crop,
            "disease": disease,
            "district": "Musanze",
            "sector": "Kinigi",
            "status": status,
            "reviewed_at": reviewed_at.isoformat(sep=" "),
            "confidence": confidence,
        },
    )
    return report_id


def _database():
    engine = create_engine("sqlite://")
    User.__table__.create(engine)
    Cluster.__table__.create(engine)
    Alert.__table__.create(engine)
    with engine.begin() as connection:
        connection.exec_driver_sql(
            "CREATE TABLE reports ("
            "id CHAR(32) PRIMARY KEY, crop VARCHAR(40), confirmed_disease VARCHAR(120), "
            "district VARCHAR(80), sector VARCHAR(80), status VARCHAR(20), "
            "reviewed_at DATETIME, confidence FLOAT)"
        )
    return engine


def _report_proxy(cluster_id=None):
    return type(
        "ReportProxy",
        (),
        {
            "cluster_id": cluster_id,
            "crop": "maize",
            "confirmed_disease": "Northern leaf blight",
            "district": "Musanze",
            "sector": "Kinigi",
        },
    )()


def test_refresh_cluster_counts_only_verified_reports_in_the_seven_day_window():
    engine = _database()
    now = datetime(2025, 1, 10, 12, tzinfo=timezone.utc)
    with Session(engine) as db:
        cluster = Cluster(
            crop="maize",
            disease="northern leaf blight",
            district="musanze",
            sector="kinigi",
            report_count=0,
        )
        db.add(cluster)
        db.flush()
        for _ in range(4):
            _insert_report(db, now=now, confidence=0.6)
        _insert_report(db, now=now, days_ago=8)
        _insert_report(db, now=now, status="pending")
        _insert_report(db, now=now, crop="beans")

        refresh_cluster_stats(cluster, db, now)

        assert cluster.report_count == 4
        assert cluster.average_confidence == 0.6
        assert cluster.level == 1
    engine.dispose()


def test_threshold_drafts_are_deduplicated_and_escalated():
    engine = _database()
    now = datetime.now(timezone.utc)
    with Session(engine) as db:
        for _ in range(5):
            _insert_report(db, now=now)
        warning_report = _report_proxy()
        cluster = update_cluster(warning_report, db)

        assert cluster is not None
        assert cluster.report_count == 5
        assert cluster.level == 2
        alerts = db.query(Alert).all()
        assert len(alerts) == 1
        assert alerts[0].status == "draft"
        assert alerts[0].drafted_by == "system"
        assert alerts[0].level == 2

        for _ in range(5):
            _insert_report(db, now=now)
        emergency_report = _report_proxy(cluster.id)
        escalated = update_cluster(emergency_report, db)

        assert escalated is not None
        assert escalated.report_count == 10
        assert escalated.level == 3
        alerts = db.query(Alert).all()
        assert len(alerts) == 1
        assert alerts[0].level == 3
    engine.dispose()


def test_old_reports_do_not_create_a_warning():
    engine = _database()
    now = datetime.now(timezone.utc)
    with Session(engine) as db:
        for _ in range(4):
            _insert_report(db, now=now, days_ago=8)
        _insert_report(db, now=now)

        cluster = update_cluster(_report_proxy(), db)

        assert cluster is not None
        assert cluster.report_count == 1
        assert cluster.level == 1
        assert db.query(Alert).count() == 0
    engine.dispose()
