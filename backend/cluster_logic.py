from datetime import datetime, timedelta, timezone

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from models import Alert, Cluster, Report

WARNING_WINDOW_DAYS = 7
_LEVEL_THRESHOLDS = {2: 5, 3: 10}


def _compute_level(report_count: int) -> int:
    if report_count >= _LEVEL_THRESHOLDS[3]:
        return 3
    if report_count >= _LEVEL_THRESHOLDS[2]:
        return 2
    return 1


def refresh_cluster_stats(cluster: Cluster, db: Session, now: datetime | None = None) -> Cluster:
    """Recalculate cluster totals from reports verified in the rolling warning window."""
    cutoff = (now or datetime.now(timezone.utc)) - timedelta(days=WARNING_WINDOW_DAYS)
    count, average, first, last = db.execute(
        select(
            func.count(Report.id),
            func.avg(Report.confidence),
            func.min(Report.reviewed_at),
            func.max(Report.reviewed_at),
        ).where(
            func.lower(Report.crop) == cluster.crop.strip().lower(),
            func.lower(Report.confirmed_disease) == cluster.disease.strip().lower(),
            func.lower(Report.district) == cluster.district.strip().lower(),
            func.lower(Report.sector) == cluster.sector.strip().lower(),
            Report.status == "verified",
            Report.reviewed_at >= cutoff,
        )
    ).one()
    cluster.report_count = int(count or 0)
    cluster.average_confidence = float(average) if average is not None else None
    cluster.first_report_at = first
    cluster.last_report_at = last
    cluster.level = _compute_level(cluster.report_count)
    return cluster


def _draft_warning(cluster: Cluster, db: Session, now: datetime) -> None:
    if cluster.level < 2:
        return

    draft = db.scalar(
        select(Alert)
        .where(
            Alert.cluster_id == cluster.id,
            Alert.status == "draft",
            Alert.drafted_by == "system",
        )
        .order_by(Alert.created_at.desc())
        .limit(1)
    )
    if draft is not None:
        if cluster.level > draft.level:
            draft.level = cluster.level
            draft.title = f"Possible {cluster.disease} increase in {cluster.sector}"
            draft.message = (
                f"{cluster.report_count} reports of {cluster.disease} on {cluster.crop} "
                f"were verified in {cluster.sector}, {cluster.district}, during the last "
                f"{WARNING_WINDOW_DAYS} days. Review and add locally appropriate guidance "
                "before approving this draft."
            )
        return

    recent_alert = db.scalar(
        select(Alert.id)
        .where(
            Alert.cluster_id == cluster.id,
            Alert.level >= cluster.level,
            Alert.created_at >= now - timedelta(days=WARNING_WINDOW_DAYS),
        )
        .limit(1)
    )
    if recent_alert is not None:
        return

    db.add(
        Alert(
            cluster_id=cluster.id,
            crop=cluster.crop,
            title=f"Possible {cluster.disease} increase in {cluster.sector}",
            message=(
                f"{cluster.report_count} reports of {cluster.disease} on {cluster.crop} "
                f"were verified in {cluster.sector}, {cluster.district}, during the last "
                f"{WARNING_WINDOW_DAYS} days. Review and add locally appropriate guidance "
                "before approving this draft."
            ),
            district=cluster.district,
            sector=cluster.sector,
            radius_km=5,
            level=cluster.level,
            status="draft",
            drafted_by="system",
        )
    )


def update_cluster(report: Report, db: Session) -> Cluster | None:
    """
    Recalculate the cluster for a newly verified report and prepare a draft at warning level.
    """
    previous_cluster_id = report.cluster_id
    if not report.confirmed_disease or not report.district or not report.sector:
        remove_report_from_cluster(report, db)
        return None

    crop = report.crop.strip().lower()
    disease = report.confirmed_disease.strip().lower()
    district = report.district.strip().lower()
    sector = report.sector.strip().lower()

    cluster = db.scalar(
        select(Cluster).where(
            func.lower(Cluster.crop) == crop,
            func.lower(Cluster.disease) == disease,
            func.lower(Cluster.district) == district,
            func.lower(Cluster.sector) == sector,
        )
    )
    if cluster is None:
        cluster = Cluster(
            crop=crop,
            disease=disease,
            district=district,
            sector=sector,
            report_count=0,
            status="pending",
        )
        db.add(cluster)
        db.flush()

    report.cluster_id = cluster.id
    db.flush()
    now = datetime.now(timezone.utc)
    refresh_cluster_stats(cluster, db, now)

    if previous_cluster_id and previous_cluster_id != cluster.id:
        previous_cluster = db.get(Cluster, previous_cluster_id)
        if previous_cluster is not None:
            refresh_cluster_stats(previous_cluster, db, now)

    _draft_warning(cluster, db, now)
    db.commit()
    db.refresh(cluster)
    return cluster


def remove_report_from_cluster(report: Report, db: Session) -> None:
    """Remove a report that is no longer verified and recalculate its previous cluster."""
    if report.cluster_id is None:
        return

    cluster = db.get(Cluster, report.cluster_id)
    report.cluster_id = None
    db.flush()
    if cluster is not None:
        refresh_cluster_stats(cluster, db)
    db.commit()
