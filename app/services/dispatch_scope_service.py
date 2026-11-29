"""Province-scoped routing. Unknown locations never broaden a search to all provinces."""
import hashlib
import re
from datetime import datetime, timedelta, timezone
from fastapi import HTTPException
from app.models import Region
from app.models.operations_model import ProviderCache
from app.services.region_catalog import ensure_catalog, region_key


def plain_key(value):
    clean = re.sub(r"\s+", " ", re.sub(r"[-–]", " ", str(value or ""))).strip()
    return re.sub(r"\s+", " ", region_key(clean)).strip()


def key(value):
    # Match the historic-name aliases already used by this project's geocoder.
    value = plain_key(value)
    return {"quang nam": "da nang"}.get(value, value)


def catalog(db):
    ensure_catalog(db)
    rows = {row.id: row for row in db.query(Region).order_by(Region.id)}
    roots, by_key, root_for = {}, {}, {}
    for row in rows.values():
        if row.parent_id is None:
            name_key = key(row.name)
            if name_key not in by_key:
                by_key[name_key] = row.id
                roots[row.id] = {"id": row.id, "name": {"hue": "Huế", "da nang": "Đà Nẵng"}.get(name_key, row.name)}
    for row in rows.values():
        current, seen = row, set()
        while current.parent_id is not None and current.id not in seen:
            seen.add(current.id)
            current = rows.get(current.parent_id)
            if current is None:
                break
        if current is not None and current.parent_id is None:
            root_for[row.id] = by_key[key(current.name)]
    names = {plain_key(row.name): root_for[row.id] for row in rows.values() if row.parent_id is None and row.id in root_for}
    return {"roots": roots, "by_key": by_key, "root_for": root_for, "names": names}


def from_address(address, regions):
    if not address or str(address).startswith(("http://", "https://")):
        return None
    for part in reversed(str(address).split(",")):
        id_ = regions["by_key"].get(key(part))
        if id_:
            return id_
    text = key(address)
    matches = {id_ for name, id_ in regions["names"].items()
               if re.search(r"(?<!\w)" + re.escape(name) + r"(?!\w)", text)}
    return next(iter(matches)) if len(matches) == 1 else None


def for_case(row, regions):
    return regions["root_for"].get(row.get("region_id")) or from_address(row.get("location"), regions)


def selected(db, region_id, regions=None):
    regions = regions or catalog(db)
    id_ = regions["root_for"].get(region_id)
    if id_ is None:
        raise HTTPException(422, "Chọn một tỉnh/thành trong danh mục trước khi tìm đường")
    return regions["roots"][id_]


def detect(db, team, refresh=False):
    from app.services.dispatch_service import km_between, now, team_view
    from app.services.geocode_service import GeocodeService
    from app.services.geoapify_service import ProviderError
    from app.services.provider_store import ProviderLimit
    if not team_view(team)["fresh"] or team.longitude is None or team.accuracy_m is None or team.accuracy_m > 250:
        raise HTTPException(422, "Cần vị trí GPS mới và sai số không quá 250 m để nhận diện tỉnh/thành")
    origin = [team.longitude, team.latitude]
    cache_key = hashlib.sha256(f"dispatch_province:{team.id}".encode()).hexdigest()
    regions = catalog(db)
    cached = db.get(ProviderCache, cache_key)
    if not refresh and cached and cached.expires_at > now() and cached.payload.get("region_id") in regions["roots"] and km_between(origin, cached.payload["origin"]) < 1:
        result = {**regions["roots"][cached.payload["region_id"]], "source": "gps", "cached": True, "checked_at": cached.payload["checked_at"]}
        db.commit()
        return result
    db.commit()  # Never hold account/catalog locks over the provider request.
    try:
        result = GeocodeService().reverse_region(origin)
    except ProviderLimit as exc:
        raise HTTPException(429, "Đã chạm hạn mức nhận diện địa chỉ. Bạn vẫn có thể chọn tỉnh/thành thủ công.") from exc
    except ProviderError as exc:
        raise HTTPException(503, "Chưa nhận diện được tỉnh theo GPS. Chọn tỉnh/thành thủ công để tiếp tục.") from exc
    if str(result.get("country_code") or "").lower() != "vn":
        raise HTTPException(422, "Vị trí chưa được nhận diện thuộc Việt Nam; hãy chọn tỉnh/thành thủ công")
    id_ = regions["by_key"].get(key(result.get("province")))
    if id_ is None:
        raise HTTPException(404, "Tên tỉnh từ GPS chưa khớp danh mục; hãy chọn tỉnh/thành thủ công")
    checked_at = datetime.now(timezone.utc).isoformat()
    db.merge(ProviderCache(key=cache_key, payload={"origin": origin, "region_id": id_, "checked_at": checked_at},
                           expires_at=now() + timedelta(minutes=10)))
    db.commit()
    return {**regions["roots"][id_], "source": "gps", "cached": False, "checked_at": checked_at}
