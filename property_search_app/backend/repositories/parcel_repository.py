"""Single owner of parcel SQL/data access backed by SQLite."""

from __future__ import annotations

import sqlite3
from pathlib import Path
from typing import List, Optional

from backend.schemas.parcel_schema import ParcelCandidate, ParcelSearchQuery

DEFAULT_DB_PATH = Path(__file__).resolve().parents[2] / "data" / "parcels.db"

SEED_PARCELS: List[ParcelCandidate] = [
    ParcelCandidate(
        parcel_id="LIVE_CORRIDOR_01", taluka="Walwa", area_gunthas=60.0, quoted_lakhs=44.0,
        water="Krishna Lift Irrigation + Borewell", road="Tar Road Touch", detour_km=6.0,
    ),
    ParcelCandidate(
        parcel_id="LIVE_CORRIDOR_02", taluka="Palus", area_gunthas=50.0, quoted_lakhs=38.0,
        water="Independent Well + 3-Phase Power", road="20 ft Sanctioned Murmad Road", detour_km=11.0,
    ),
    ParcelCandidate(
        parcel_id="MB_PHALTAN_01", taluka="Phaltan", area_gunthas=73.46, quoted_lakhs=300.0,
        water="Verify on 7/12", road="Phaltan, Satara", detour_km=12.0,
        source_url="https://www.magicbricks.com/propertyDetails/80000-Sq-ft-Agricultural-Land-FOR-Sale-Phaltan-in-Satara&id=4d423635373933363437",
    ),
    ParcelCandidate(
        parcel_id="MB_PHALTAN_02", taluka="Phaltan", area_gunthas=320.0, quoted_lakhs=20.0,
        water="Verify on 7/12", road="Phaltan, Satara", detour_km=14.0,
        source_url="https://www.magicbricks.com/propertyDetails/8-Acre-Agricultural-Land-FOR-Sale-Phaltan-in-Satara&id=4d423736323633383735",
        lat=17.9911, lon=74.4318,
    ),
    ParcelCandidate(
        parcel_id="MB_SATARA_AMBALE_03", taluka="Satara (Ambale)", area_gunthas=66.12, quoted_lakhs=72.0,
        water="Verify on 7/12", road="Satara-Raighar Road Touch", detour_km=13.0,
        source_url="https://www.magicbricks.com/propertyDetails/72000-Sq-ft-Agricultural-Land-FOR-Sale-in-Satara&id=4d423835303133343335",
        lat=17.6189, lon=73.9110,
    ),
    ParcelCandidate(
        parcel_id="MB_SATARA_WATHAR_04", taluka="Satara (Wathar)", area_gunthas=40.0, quoted_lakhs=250.0,
        water="Verify on 7/12", road="Wathar, Satara", detour_km=10.0,
        source_url="https://www.magicbricks.com/propertyDetails/1-Acre-Agricultural-Land-FOR-Sale-in-Satara&id=4d423239383931343131",
    ),
    ParcelCandidate(
        parcel_id="MB_SHIRWAL_05", taluka="Shirwal", area_gunthas=25.02, quoted_lakhs=200.0,
        water="Verify on 7/12", road="Shirwal, Satara", detour_km=4.0,
        source_url="https://www.magicbricks.com/propertyDetails/27250-Sq-ft-Agricultural-Land-FOR-Sale-Shirwal-in-Satara&id=4d423837323633313137",
    ),
    ParcelCandidate(
        parcel_id="MB_KOREGAON_06", taluka="Koregaon (Mahagaon)", area_gunthas=80.0, quoted_lakhs=500.0,
        water="Verify on 7/12", road="Mahagaon, Koregaon", detour_km=14.0,
        source_url="https://www.magicbricks.com/propertyDetails/2-Acre-Agricultural-Land-FOR-Sale-Koregaon-in-Satara&id=4d423734303334343931",
    ),
    ParcelCandidate(
        parcel_id="MB_KOREGAON_07", taluka="Koregaon", area_gunthas=80.35, quoted_lakhs=400.0,
        water="Verify on 7/12", road="Exit to Satara, Koregaon", detour_km=14.0,
        source_url="https://www.magicbricks.com/propertyDetails/87500-Sq-ft-Agricultural-Land-FOR-Sale-Koregaon-in-Satara&id=4d423837363032383633",
    ),
    ParcelCandidate(
        parcel_id="MB_SATARA_MAHULI_08", taluka="Satara (Mahuli)", area_gunthas=80.0, quoted_lakhs=800.0,
        water="Verify on 7/12", road="Mahuli, Satara", detour_km=9.0,
        source_url="https://www.magicbricks.com/propertyDetails/2-Acre-Agricultural-Land-FOR-Sale-in-Satara&id=4d423537353036393635",
    ),
    ParcelCandidate(
        parcel_id="MB_WAI_09", taluka="Wai (Shendurjane)", area_gunthas=72.0, quoted_lakhs=180.0,
        water="Verify on 7/12", road="8m Road, Shendurjane, Wai", detour_km=12.0,
        source_url="https://www.magicbricks.com/propertyDetails/72-Guntha-Agricultural-Land-FOR-Sale-Wai-in-Satara&id=4d423734343232343339",
    ),
    ParcelCandidate(
        parcel_id="MB_WAI_10", taluka="Wai", area_gunthas=60.0, quoted_lakhs=150.0,
        water="Verify on 7/12", road="Wai, Satara", detour_km=11.0,
        source_url="https://www.magicbricks.com/propertyDetails/60-Guntha-Agricultural-Land-FOR-Sale-Wai-in-Satara&id=4d423837343136363839",
    ),
    ParcelCandidate(
        parcel_id="IG_PHALTAN_KOROLI_01", taluka="Phaltan (Koroli Budruk)", area_gunthas=440.0, quoted_lakhs=242.0,
        water="1 well + 1 farm pond", road="Legal map road", detour_km=12.0,
        source_url="https://www.instagram.com/p/DeYHPBLobYP/",
    ),
    ParcelCandidate(
        parcel_id="IG_PHALTAN_150AC_02", taluka="Phaltan (Shingnapur Hwy)", area_gunthas=6000.0, quoted_lakhs=600.0,
        water="Canal 2 km, tank 1.5 km", road="4 km from Phaltan-Shingnapur Hwy", detour_km=4.0,
        source_url="https://www.instagram.com/p/DZ-OK6YtCDN/",
    ),
    ParcelCandidate(
        parcel_id="IG_PHALTAN_ARADGAON_03", taluka="Phaltan (Aradgaon)", area_gunthas=80.0, quoted_lakhs=50.0,
        water="Touching water canal", road="20 ft road access", detour_km=10.0,
        source_url="https://www.instagram.com/p/DhDrxZwNNep/",
        lat=17.9922, lon=74.2196,
    ),
    ParcelCandidate(
        parcel_id="IG_PHALTAN_WATHAR_04", taluka="Phaltan (Wathar Nimbalkar)", area_gunthas=80.0, quoted_lakhs=44.0,
        water="4 aane well water", road="SOLD on IG (20w ago) - Phaltan-Satara Hwy", detour_km=8.0,
        encumbrance="SOLD_ON_IG",
        source_url="https://www.instagram.com/p/DZ5efTfNjvg/",
        lat=17.9628, lon=74.3702,
    ),
    ParcelCandidate(
        parcel_id="IG_PHALTAN_6KM_05", taluka="Phaltan (6 km)", area_gunthas=340.0, quoted_lakhs=999.0,
        water="Well-irrigated + automation", road="Verify on 7/12 (Price not stated)", detour_km=6.0,
        source_url="https://www.instagram.com/p/DgRJYcptlsG/",
    ),
    ParcelCandidate(
        parcel_id="IG_PHALTAN_RAJALE_06", taluka="Phaltan (Rajale)", area_gunthas=240.0, quoted_lakhs=999.0,
        water="Fully irrigated (Bagayat)", road="Verify on 7/12 (Price not stated)", detour_km=10.0,
        source_url="https://www.instagram.com/p/DgWK1ymtRbY/",
    ),
    ParcelCandidate(
        parcel_id="IG_PHALTAN_9KM_07", taluka="Phaltan (9-10 km)", area_gunthas=360.0, quoted_lakhs=162.0,
        land_type="Jirayat", water="1 well + near lake", road="Tar road", detour_km=10.0,
        source_url="https://www.instagram.com/p/Dgcj1mdo3B5/",
    ),
    ParcelCandidate(
        parcel_id="IG_PHALTAN_NAGAR_08", taluka="Phaltan (Nagarparishad)", area_gunthas=120.0, quoted_lakhs=999.0,
        water="Verify on 7/12", road="Tar road (Price not stated)", detour_km=2.0,
        source_url="https://www.instagram.com/p/DgSVoJohXtX/",
    ),
    ParcelCandidate(
        parcel_id="IG_PHALTAN_200AC_09", taluka="Phaltan", area_gunthas=8000.0, quoted_lakhs=800.0,
        water="Verify on 7/12", road="Phaltan taluka", detour_km=12.0,
        source_url="https://www.instagram.com/p/Dap-aiMt_rJ/",
    ),
    ParcelCandidate(
        parcel_id="IG_PHALTAN_LONAND_10", taluka="Phaltan (Near Lonand)", area_gunthas=80.0, quoted_lakhs=44.0,
        land_type="Jirayat", water="Near water canal (Jirayati)", road="4 km from Palkhi Hwy", detour_km=4.0,
        source_url="https://www.instagram.com/p/DfQyYkRIW77/",
        lat=18.0404, lon=74.1872,
    ),
    ParcelCandidate(
        parcel_id="FB_PHALTAN_SASWAD_01", taluka="Phaltan (Taradgaon / Saswad Rd)", area_gunthas=100.0, quoted_lakhs=37.5,
        water="Bagayat + Water Facility (Ph: 9172829699)", road="Saswad-Phaltan Road Touch (Govt. Demarcation)", detour_km=8.0,
        source_url="https://www.facebook.com/marketplace/item/1155622397145217/",
        lat=18.0285, lon=74.2472,
    ),
    ParcelCandidate(
        parcel_id="FB_PHALTAN_KASHIDWADI_02", taluka="Phaltan (Kashidwadi)", area_gunthas=400.0, quoted_lakhs=500.0,
        water="Bagayat (Irrigated)", road="Lonand Road, Phaltan", detour_km=10.0,
        source_url="https://www.facebook.com/marketplace/item/1174241805000285/",
    ),
    ParcelCandidate(
        parcel_id="FB_PHALTAN_RLY_03", taluka="Phaltan (Rly Stn)", area_gunthas=18.0, quoted_lakhs=180.0,
        water="Verify on 7/12", road="2 min from Phaltan Rly Stn, road-touch", detour_km=2.0,
        source_url="https://www.facebook.com/marketplace/item/2047680002571226/",
    ),
    ParcelCandidate(
        parcel_id="FB_PHALTAN_PADEGAON_04", taluka="Phaltan (Padegaon-Lonand)", area_gunthas=80.0, quoted_lakhs=90.0,
        water="Shared well + canal lift (Bagayat)", road="2.5 km from Palkhi Hwy", detour_km=3.0,
        source_url="https://www.facebook.com/marketplace/item/1663608461894416/",
    ),
]


class _SQLiteSession:
    def __init__(self, conn: sqlite3.Connection) -> None:
        self._conn = conn

    def execute(self, query: ParcelSearchQuery) -> List[ParcelCandidate]:
        cur = self._conn.execute(
            """
            SELECT parcel_id, taluka, area_gunthas, quoted_lakhs, zone, land_type,
                   water, road, electricity, occupancy_class, encumbrance, detour_km,
                   as_of, source_url, lat, lon
            FROM parcels
            WHERE area_gunthas BETWEEN ? AND ?
              AND quoted_lakhs <= ?
              AND detour_km <= ?
            """,
            (query.min_acres * 40.0, query.max_acres * 40.0, query.max_budget_lakhs, query.max_detour_km),
        )
        return [
            ParcelCandidate(
                parcel_id=r[0], taluka=r[1], area_gunthas=r[2], quoted_lakhs=r[3],
                zone=r[4], land_type=r[5], water=r[6], road=r[7],
                electricity=bool(r[8]), occupancy_class=r[9], encumbrance=r[10],
                detour_km=r[11], as_of=r[12], source_url=r[13], lat=r[14], lon=r[15],
            )
            for r in cur.fetchall()
        ]

    def commit(self) -> None:
        self._conn.commit()


class BaseRepository:
    def __init__(self, db_path: Path = DEFAULT_DB_PATH) -> None:
        db_path.parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(str(db_path), check_same_thread=False)
        self.session = _SQLiteSession(self._conn)


class ParcelRepository(BaseRepository):
    """Repository owning parcel SQLite records and search queries."""

    def __init__(self, db_path: Path = DEFAULT_DB_PATH) -> None:
        super().__init__(db_path=db_path)
        self._conn.execute(
            """
            CREATE TABLE IF NOT EXISTS parcels (
                parcel_id TEXT PRIMARY KEY,
                taluka TEXT NOT NULL,
                area_gunthas REAL NOT NULL,
                quoted_lakhs REAL NOT NULL,
                zone TEXT NOT NULL,
                land_type TEXT NOT NULL,
                water TEXT NOT NULL,
                road TEXT NOT NULL,
                electricity INTEGER NOT NULL,
                occupancy_class TEXT NOT NULL,
                encumbrance TEXT NOT NULL,
                detour_km REAL NOT NULL,
                as_of TEXT NOT NULL,
                source_url TEXT NOT NULL DEFAULT '',
                lat REAL NOT NULL DEFAULT 0.0,
                lon REAL NOT NULL DEFAULT 0.0
            )
            """
        )
        for col, ctype in [("lat", "REAL NOT NULL DEFAULT 0.0"), ("lon", "REAL NOT NULL DEFAULT 0.0")]:
            try:
                self._conn.execute(f"ALTER TABLE parcels ADD COLUMN {col} {ctype}")
            except sqlite3.OperationalError:
                pass
        for p in SEED_PARCELS:
            self._conn.execute(
                """
                INSERT OR REPLACE INTO parcels (
                    parcel_id, taluka, area_gunthas, quoted_lakhs, zone, land_type,
                    water, road, electricity, occupancy_class, encumbrance, detour_km,
                    as_of, source_url, lat, lon
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    p.parcel_id, p.taluka, p.area_gunthas, p.quoted_lakhs, p.zone,
                    p.land_type, p.water, p.road, int(p.electricity), p.occupancy_class,
                    p.encumbrance, p.detour_km, p.as_of, p.source_url, p.lat, p.lon,
                ),
            )
        self.session.commit()

    def query(self, q: ParcelSearchQuery) -> List[ParcelCandidate]:
        rows = self.session.execute(q)
        self.session.commit()
        return rows

    def get_by_id(self, parcel_id: str) -> Optional[ParcelCandidate]:
        cur = self._conn.execute(
            """
            SELECT parcel_id, taluka, area_gunthas, quoted_lakhs, zone, land_type,
                   water, road, electricity, occupancy_class, encumbrance, detour_km,
                   as_of, source_url, lat, lon
            FROM parcels WHERE parcel_id = ?
            """,
            (parcel_id,),
        )
        r = cur.fetchone()
        if r is None:
            return None
        return ParcelCandidate(
            parcel_id=r[0], taluka=r[1], area_gunthas=r[2], quoted_lakhs=r[3],
            zone=r[4], land_type=r[5], water=r[6], road=r[7],
            electricity=bool(r[8]), occupancy_class=r[9], encumbrance=r[10],
            detour_km=r[11], as_of=r[12], source_url=r[13], lat=r[14], lon=r[15],
        )

    def save_parcel(self, p: ParcelCandidate) -> ParcelCandidate:
        self._conn.execute(
            """
            INSERT OR REPLACE INTO parcels (
                parcel_id, taluka, area_gunthas, quoted_lakhs, zone, land_type,
                water, road, electricity, occupancy_class, encumbrance, detour_km,
                as_of, source_url, lat, lon
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                p.parcel_id, p.taluka, p.area_gunthas, p.quoted_lakhs, p.zone,
                p.land_type, p.water, p.road, int(p.electricity), p.occupancy_class,
                p.encumbrance, p.detour_km, p.as_of, p.source_url, p.lat, p.lon,
            ),
        )
        self.session.commit()
        return p
