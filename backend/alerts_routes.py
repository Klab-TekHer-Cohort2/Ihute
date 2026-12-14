import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from cluster_logic import refresh_cluster_stats
from database import get_db
from deps import get_current_user, require_role
from models import Alert, Cluster, User
from schemas import AlertOut, CamelModel

router = APIRouter(prefix="/api/alerts", tags=["alerts"])
ALERT_CROPS = {"maize", "beans", "cassava", "potato"}


class AlertDraftRequest(CamelModel):
    cluster_id: uuid.UUID | None = None
    crop: str = Field(min_length=1, max_length=40)
    title: str = Field(min_length=3, max_length=200)
    message: str = Field(min_length=10)
    symptoms: str | None = None
    measures: str | None = None
    district: str | None = Field(default=None, max_length=80)
    sector: str | None = Field(default=None, max_length=80)
    radius_km: float = Field(default=5, gt=0, le=200)
    level: int = Field(default=2, ge=0, le=3)


def to_out(a: Alert) -> AlertOut:
    return AlertOut.model_validate(a)


def officer_can_manage_area(user: User, district: str | None, sector: str | None) -> bool:
    if user.role == "admin":
        return True
    same_district = (district or "").strip().lower() == (user.district or "").strip().lower()
    if not same_district:
        return False
    if user.sector:
        return (sector or "").strip().lower() == user.sector.strip().lower()
    return True


def officer_can_manage(user: User, alert: Alert) -> bool:
    return officer_can_manage_area(user, alert.district, alert.sector)


def _validate_alert_area(user: User, district: str | None, sector: str | None) -> None:
    if user.role != "admin" and not user.district:
        raise HTTPException(status_code=403, detail="Officer account has no district assigned")
    if not district or not sector:
        raise HTTPException(status_code=422, detail="Choose a district and sector for this alert")
    if not officer_can_manage_area(user, district, sector):
        raise HTTPException(status_code=403, detail="You cannot create alerts outside your assigned area")


# ── Officer: draft a new alert ────────────────────────────────────────────────

@router.post("", response_model=AlertOut, status_code=201)
def create_alert(
    data: AlertDraftRequest,
    user: User = Depends(require_role("officer", "admin")),
    db: Session = Depends(get_db),
):
    district = (data.district or user.district or "").strip() or None
    sector = (data.sector or user.sector or "").strip() or None
    crop = data.crop.strip().lower()
    if crop not in ALERT_CROPS:
        raise HTTPException(status_code=422, detail="Unsupported crop")

    if data.cluster_id:
        cluster = db.get(Cluster, data.cluster_id)
        if cluster is None:
            raise HTTPException(status_code=404, detail="Cluster not found")
        if not officer_can_manage_area(user, cluster.district, cluster.sector):
            raise HTTPException(status_code=404, detail="Cluster not found")
        if crop != cluster.crop.strip().lower():
            raise HTTPException(status_code=422, detail="Crop must match the selected cluster")
        district, sector = cluster.district, cluster.sector
    _validate_alert_area(user, district, sector)

    alert = Alert(
        cluster_id=data.cluster_id,
        crop=crop,
        title=data.title.strip(),
        message=data.message.strip(),
        symptoms=(data.symptoms or "").strip() or None,
        measures=(data.measures or "").strip() or None,
        district=district,
        sector=sector,
        radius_km=data.radius_km,
        level=data.level,
        status="draft",
        drafted_by="officer",
    )
    db.add(alert)
    db.commit()
    db.refresh(alert)
    return to_out(alert)


@router.patch("/{alert_id}", response_model=AlertOut)
def update_alert(
    alert_id: uuid.UUID,
    data: AlertDraftRequest,
    user: User = Depends(require_role("officer", "admin")),
    db: Session = Depends(get_db),
):
    alert = db.get(Alert, alert_id)
    if alert is None or not officer_can_manage(user, alert):
        raise HTTPException(status_code=404, detail="Alert not found")
    if alert.status != "draft":
        raise HTTPException(status_code=409, detail="Only draft alerts can be edited")

    district = (data.district or user.district or "").strip() or None
    sector = (data.sector or user.sector or "").strip() or None
    crop = data.crop.strip().lower()
    if crop not in ALERT_CROPS:
        raise HTTPException(status_code=422, detail="Unsupported crop")

    cluster = db.get(Cluster, data.cluster_id) if data.cluster_id else None
    if data.cluster_id and cluster is None:
        raise HTTPException(status_code=404, detail="Cluster not found")
    if cluster is not None:
        if not officer_can_manage_area(user, cluster.district, cluster.sector):
            raise HTTPException(status_code=404, detail="Cluster not found")
        if crop != cluster.crop.strip().lower():
            raise HTTPException(status_code=422, detail="Crop must match the selected cluster")
        district, sector = cluster.district, cluster.sector
    _validate_alert_area(user, district, sector)

    alert.cluster_id = data.cluster_id
    alert.crop = crop
    alert.title = data.title.strip()
    alert.message = data.message.strip()
    alert.symptoms = (data.symptoms or "").strip() or None
    alert.measures = (data.measures or "").strip() or None
    alert.district = district
    alert.sector = sector
    alert.radius_km = data.radius_km
    alert.level = data.level
    alert.drafted_by = "officer"
    db.commit()
    db.refresh(alert)
    return to_out(alert)


# ── Officer: list alerts in their area ───────────────────────────────────────

@router.get("/officer", response_model=list[AlertOut])
def list_alerts_officer(
    status: str | None = Query(None),
    user: User = Depends(require_role("officer", "admin")),
    db: Session = Depends(get_db),
):
    query = select(Alert)
    if user.role != "admin":
        if not user.district:
            raise HTTPException(status_code=403, detail="Officer account has no district assigned")
        query = query.where(func.lower(Alert.district) == user.district.strip().lower())
        if user.sector:
            query = query.where(func.lower(Alert.sector) == user.sector.strip().lower())
    if status:
        query = query.where(Alert.status == status)
    alerts = db.scalars(query.order_by(Alert.created_at.desc()).limit(200)).all()
    return [to_out(a) for a in alerts]


# ── Officer: approve (send) or dismiss an alert ───────────────────────────────

@router.patch("/{alert_id}/approve", response_model=AlertOut)
def approve_alert(
    alert_id: uuid.UUID,
    user: User = Depends(require_role("officer", "admin")),
    db: Session = Depends(get_db),
):
    alert = db.get(Alert, alert_id)
    if alert is None or not officer_can_manage(user, alert):
        raise HTTPException(status_code=404, detail="Alert not found")
    if alert.status != "draft":
        raise HTTPException(status_code=409, detail=f"Alert is already '{alert.status}'")
    if alert.drafted_by == "system":
        raise HTTPException(status_code=409, detail="Review and save this generated draft before approving it")
    if alert.cluster_id:
        cluster = db.get(Cluster, alert.cluster_id)
        if cluster is None:
            raise HTTPException(status_code=409, detail="The alert's cluster no longer exists")
        refresh_cluster_stats(cluster, db)
        if cluster.level < 2 or cluster.level < alert.level:
            raise HTTPException(status_code=409, detail="The cluster no longer meets this alert level")

    now = datetime.now(timezone.utc)
    alert.status = "sent"
    alert.approved_by = user.id
    alert.approved_at = now
    alert.sent_at = now
    db.commit()
    db.refresh(alert)
    return to_out(alert)


@router.patch("/{alert_id}/dismiss", response_model=AlertOut)
def dismiss_alert(
    alert_id: uuid.UUID,
    user: User = Depends(require_role("officer", "admin")),
    db: Session = Depends(get_db),
):
    alert = db.get(Alert, alert_id)
    if alert is None or not officer_can_manage(user, alert):
        raise HTTPException(status_code=404, detail="Alert not found")
    if alert.status == "dismissed":
        raise HTTPException(status_code=409, detail="Alert is already dismissed")

    alert.status = "dismissed"
    db.commit()
    db.refresh(alert)
    return to_out(alert)


# ── Farmer: fetch sent alerts for their area ─────────────────────────────────

@router.get("", response_model=list[AlertOut])
def farmer_alerts(
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Returns sent alerts that match the farmer's district (and sector if set)."""
    query = select(Alert).where(Alert.status == "sent")
    if user.role == "farmer":
        if not user.district:
            return []
        query = query.where(func.lower(Alert.district) == user.district.strip().lower())
        if user.sector:
            query = query.where(func.lower(Alert.sector) == user.sector.strip().lower())
    alerts = db.scalars(query.order_by(Alert.sent_at.desc()).limit(100)).all()
    return [to_out(a) for a in alerts]


# ── Officer: get clusters to help draft alerts ────────────────────────────────

@router.get("/clusters", response_model=list[dict])
def list_clusters(
    user: User = Depends(require_role("officer", "admin")),
    db: Session = Depends(get_db),
):
    query = select(Cluster)
    if user.role != "admin":
        if not user.district:
            raise HTTPException(status_code=403, detail="Officer account has no district assigned")
        query = query.where(func.lower(Cluster.district) == user.district.strip().lower())
        if user.sector:
            query = query.where(func.lower(Cluster.sector) == user.sector.strip().lower())
    clusters = db.scalars(query.order_by(Cluster.last_report_at.desc()).limit(100)).all()
    now = datetime.now(timezone.utc)
    for cluster in clusters:
        refresh_cluster_stats(cluster, db, now)
    db.commit()
    return [
        {
            "id": str(c.id),
            "crop": c.crop,
            "disease": c.disease,
            "district": c.district,
            "sector": c.sector,
            "reportCount": c.report_count,
            "averageConfidence": c.average_confidence,
            "level": c.level,
            "status": c.status,
            "firstReportAt": c.first_report_at.isoformat() if c.first_report_at else None,
            "lastReportAt": c.last_report_at.isoformat() if c.last_report_at else None,
        }
        for c in clusters
    ]
