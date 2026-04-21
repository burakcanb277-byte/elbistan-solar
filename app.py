"""
╔══════════════════════════════════════════════════════════════════════╗
║  ELBISTAN SOLAR ANALYZER v2.0                                        ║
║  Harita Tabanlı Otomatik Saha Analiz Sistemi                         ║
║                                                                      ║
║  Çalıştır:  streamlit run app.py                                     ║
║  Kur:       pip install streamlit folium streamlit-folium requests   ║
╚══════════════════════════════════════════════════════════════════════╝
"""

import streamlit as st
import folium
from streamlit_folium import st_folium
import requests
import math
import time
from typing import Optional, Tuple, List, Dict

# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
#  SAYFA AYARLARI
# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
st.set_page_config(
    page_title="Elbistan Solar Analyzer",
    page_icon="☀️",
    layout="wide",
    initial_sidebar_state="collapsed",
)

# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
#  STATİK VERİ: ALTYAPI & BÖLGE
# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

ELBISTAN_CENTER = (38.2083, 36.9042)

THERMAL_PLANTS = [
    {"name": "Afşin-Elbistan A Termik", "lat": 38.2450, "lon": 36.7820, "mw": 1376},
    {"name": "Afşin-Elbistan B Termik", "lat": 38.2610, "lon": 36.7650, "mw": 1440},
]

SUBSTATIONS = [
    {"name": "Elbistan 154 kV TM",   "lat": 38.2050, "lon": 36.9120, "kv": 154},
    {"name": "Afşin 154 kV TM",      "lat": 38.2480, "lon": 36.9180, "kv": 154},
    {"name": "Nurhak 34.5 kV TM",    "lat": 37.9650, "lon": 36.9850, "kv": 34},
    {"name": "Göksun 154 kV TM",     "lat": 38.0120, "lon": 36.4920, "kv": 154},
    {"name": "Pazarcık 154 kV TM",   "lat": 37.4950, "lon": 37.2960, "kv": 154},
]

ASPECT_TABLE = [
    (157.5, 202.5, 1.00, "Güney ↓"),
    (112.5, 157.5, 0.96, "Güneydoğu ↘"),
    (202.5, 247.5, 0.94, "Güneybatı ↙"),
    (67.5,  112.5, 0.82, "Doğu →"),
    (247.5, 292.5, 0.79, "Batı ←"),
    (22.5,   67.5, 0.55, "Kuzeydoğu ↗"),
    (292.5, 337.5, 0.52, "Kuzeybatı ↖"),
]

SOIL_MAP = {
    "loam":   {"name": "Tınlı Toprak",  "cost": 1.00, "eff": 1.00, "exc": 1.0},
    "clay":   {"name": "Killi Toprak",  "cost": 1.15, "eff": 0.98, "exc": 1.3},
    "basalt": {"name": "Bazaltik",      "cost": 2.10, "eff": 1.01, "exc": 3.2},
    "rocky":  {"name": "Kayalık",       "cost": 1.85, "eff": 1.02, "exc": 2.8},
    "sandy":  {"name": "Kumlu",         "cost": 0.90, "eff": 0.95, "exc": 0.8},
}

# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
#  YARDIMCI: MATEMATİK
# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

def haversine(lat1, lon1, lat2, lon2) -> float:
    R = 6371.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lon2 - lon1)
    a = math.sin(dp/2)**2 + math.cos(p1)*math.cos(p2)*math.sin(dl/2)**2
    return R * 2 * math.atan2(math.sqrt(a), math.sqrt(1 - a))


def polygon_area_ha(coords: List[Tuple[float, float]]) -> float:
    """Shoelace + küresel düzeltme → hektar"""
    if len(coords) < 3:
        return 0.0
    R = 6_371_000.0
    n, area = len(coords), 0.0
    for i in range(n):
        j = (i + 1) % n
        lat1 = math.radians(coords[i][0]); lon1 = math.radians(coords[i][1])
        lat2 = math.radians(coords[j][0]); lon2 = math.radians(coords[j][1])
        area += (lon2 - lon1) * (2 + math.sin(lat1) + math.sin(lat2))
    return round(abs(area) * R**2 / 2 / 10_000, 2)


def aspect_info(aspect_deg: float, slope_deg: float) -> Tuple[float, str]:
    if slope_deg < 2.0:
        return 0.98, "Düz (F)"
    a = aspect_deg % 360
    for lo, hi, eff, name in ASPECT_TABLE:
        if lo <= a < hi:
            return eff, name
    return 0.40, "Kuzey ↑"


def soil_from_elevation(elev: float) -> dict:
    if elev < 1050: return SOIL_MAP["loam"]
    if elev < 1200: return SOIL_MAP["clay"]
    if elev < 1500: return SOIL_MAP["basalt"]
    return SOIL_MAP["rocky"]


def nearest_substation(lat, lon) -> dict:
    best = min(SUBSTATIONS, key=lambda s: haversine(lat, lon, s["lat"], s["lon"]))
    return {**best, "dist_km": round(haversine(lat, lon, best["lat"], best["lon"]), 2)}


def nearest_thermal(lat, lon) -> dict:
    best = min(THERMAL_PLANTS, key=lambda t: haversine(lat, lon, t["lat"], t["lon"]))
    return {**best, "dist_km": round(haversine(lat, lon, best["lat"], best["lon"]), 2)}


# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
#  API KATMANI  (Rakım + Eğim)
# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

@st.cache_data(ttl=3600, show_spinner=False)
def api_elevation(lat: float, lon: float) -> float:
    """Open-Elevation → OpenTopoData → bölgesel tahmin"""
    for url, method, body in [
        ("https://api.open-elevation.com/api/v1/lookup",
         "POST",
         {"locations": [{"latitude": lat, "longitude": lon}]}),
    ]:
        try:
            r = requests.post(url, json=body, timeout=6)
            if r.status_code == 200:
                v = r.json()["results"][0]["elevation"]
                if v and v > 0:
                    return float(v)
        except Exception:
            pass

    try:
        r = requests.get(
            f"https://api.opentopodata.org/v1/srtm30m?locations={lat},{lon}",
            timeout=6)
        if r.status_code == 200:
            v = r.json()["results"][0]["elevation"]
            if v and v > 0:
                return float(v)
    except Exception:
        pass

    # Bölgesel fallback (Elbistan havzası: merkeze uzaklıkla rakım artar)
    dist = haversine(lat, lon, *ELBISTAN_CENTER)
    return round(1050 + dist * 18, 0)


@st.cache_data(ttl=3600, show_spinner=False)
def api_slope_aspect(lat: float, lon: float) -> Tuple[float, float]:
    """
    3×3 SRTM penceresi → Horn metodu → (slope°, aspect°)
    9 adet elevation çağrısı yapar.
    """
    STEP = 0.000278   # ~30 m
    positions = [
        (lat - STEP, lon - STEP), (lat - STEP, lon), (lat - STEP, lon + STEP),
        (lat,        lon - STEP),                     (lat,        lon + STEP),
        (lat + STEP, lon - STEP), (lat + STEP, lon), (lat + STEP, lon + STEP),
    ]
    elevs = [api_elevation(p[0], p[1]) for p in positions]
    a, b, c = elevs[0], elevs[1], elevs[2]
    d,      f = elevs[3],          elevs[4]
    g, h, i = elevs[5], elevs[6], elevs[7]

    sz = 30.0
    dzdx = ((c + 2*f + i) - (a + 2*d + g)) / (8 * sz)
    dzdy = ((g + 2*h + i) - (a + 2*b + c)) / (8 * sz)

    slope = math.degrees(math.atan(math.sqrt(dzdx**2 + dzdy**2)))
    asp   = math.degrees(math.atan2(-dzdy, dzdx))
    compass = (90 - asp) % 360

    return round(slope, 2), round(compass, 1)


@st.cache_data(ttl=86400, show_spinner=False)
def api_overpass_substation(lat: float, lon: float) -> Optional[dict]:
    """OSM Overpass: en yakın 154 kV trafo merkezi"""
    q = f"""
    [out:json][timeout:10];
    (node["power"="substation"]["voltage"~"154000|66000"](around:80000,{lat},{lon});
     way["power"="substation"]["voltage"~"154000|66000"](around:80000,{lat},{lon}););
    out center 5;"""
    try:
        r = requests.post("https://overpass-api.de/api/interpreter",
                          data={"data": q}, timeout=10)
        if r.status_code == 200:
            els = r.json().get("elements", [])
            best, bd = None, 1e9
            for el in els:
                nlat = el.get("lat") or el.get("center", {}).get("lat")
                nlon = el.get("lon") or el.get("center", {}).get("lon")
                if nlat and nlon:
                    d = haversine(lat, lon, nlat, nlon)
                    if d < bd:
                        bd, best = d, {
                            "name": el.get("tags", {}).get("name", "OSM Trafo"),
                            "lat": nlat, "lon": nlon,
                            "dist_km": round(d, 2), "kv": 154,
                            "source": "OSM Overpass",
                        }
            if best:
                return best
    except Exception:
        pass
    return None


# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
#  ANALİZ MOTORu
# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

def run_analysis(lat, lon, area_ha, elev, slope, asp_eff, asp_name,
                 soil, grid_km, road_km, thermal_km) -> dict:

    mw = round(area_ha * 0.33, 2)

    # ── Enerji üretimi ──────────────────────────────────────
    dust = (0.12 if thermal_km < 5  else
            0.07 if thermal_km < 15 else
            0.04 if thermal_km < 30 else 0.02)
    snow, soiling = 0.021, 0.015
    alt_bonus = 1 + (elev - 1000) * 0.0001
    env = (1 - dust) * (1 - snow) * (1 - soiling) * alt_bonus
    area_panel_m2 = area_ha * 10_000 * 0.35
    kwh = area_panel_m2 * 1680 * 0.215 * 0.80 * (1 - 0.0035*15) * asp_eff * soil["eff"] * env
    gwh = round(kwh / 1e6, 3)

    # ── Kurulum maliyeti ────────────────────────────────────
    equip  = 329_000 * mw * soil["cost"]
    labor  = 42_000  * mw
    sf     = 1 + (slope / 10) * 0.3
    excav  = 3_500 * area_ha * soil["exc"] * sf
    grid_c = grid_km * 25_000 + (120_000 if mw > 5 else 48_000)
    road_c = road_km * 12_000
    capex  = round(equip + labor + excav + grid_c + road_c)

    # ── Finansal metrikler ──────────────────────────────────
    PRICE, OM, DEGR, DR = 0.078, 8_500, 0.005, 0.085

    # ROI (basit)
    roi, cum, e = ">30", -capex, kwh
    for y in range(1, 31):
        e  *= (1 - DEGR)
        cum += e * PRICE - OM * mw
        if cum >= 0:
            roi = y; break

    # NPV 25 yıl
    npv, e = -capex, kwh
    for y in range(1, 26):
        e   *= (1 - DEGR)
        npv += (e * PRICE - OM * mw) / (1 + DR)**y
    npv = round(npv)

    # LCOE
    epv, opv, e = 0, 0, kwh
    for y in range(1, 26):
        e   *= (1 - DEGR)
        d    = (1 + DR)**y
        epv += e / d
        opv += OM * mw / d
    lcoe = round((capex + opv) / max(epv, 1), 5)

    # ── Skor ────────────────────────────────────────────────
    ss = (50 if slope <= 5 else
          50 - (slope - 5)*4 if slope <= 10 else
          max(0, 30 - (slope - 10)*2))
    score  = round(ss + asp_eff * 50)
    grade  = ("A+" if score >= 85 else "A" if score >= 70 else
              "B"  if score >= 60 else "C" if score >= 45 else "D")
    gcolor = {"A+": "#22D3EE", "A": "#A3E635",
              "B": "#FBBF24",  "C": "#F97316", "D": "#EF4444"}[grade]

    dust_risk = ("🔴 YÜKSEK" if thermal_km < 10 else
                 "🟡 ORTA"   if thermal_km < 25 else "🟢 DÜŞÜK")

    return dict(
        mw=mw, area_ha=area_ha, elev=elev, slope=slope,
        asp_name=asp_name, asp_eff=asp_eff,
        soil_name=soil["name"], grid_km=grid_km, thermal_km=thermal_km,
        gwh=gwh, capex=capex, roi=roi, npv=npv, lcoe=lcoe,
        score=score, grade=grade, gcolor=gcolor,
        dust_pct=round(dust*100, 1), dust_risk=dust_risk,
        net_yield=round((1 - dust - snow - soiling)*100, 1),
        co2=round(gwh * 550), rev=round(kwh * PRICE),
    )


# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
#  FOLİUM HARİTA
# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

def build_map(sel_pt=None, sel_poly=None, sub=None) -> folium.Map:
    m = folium.Map(location=ELBISTAN_CENTER, zoom_start=11,
                   tiles=None, prefer_canvas=True)

    # Temel katmanlar
    folium.TileLayer(
        "https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png",
        name="OpenStreetMap", attr="© OpenStreetMap", show=True,
    ).add_to(m)
    folium.TileLayer(
        "https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}",
        name="🛰 Uydu (Esri)", attr="Esri", show=False,
    ).add_to(m)
    folium.TileLayer(
        "https://mt1.google.com/vt/lyrs=y&x={x}&y={y}&z={z}",
        name="🌍 Google Hibrit", attr="Google", show=False,
    ).add_to(m)

    # Termik santraller + tozlanma çemberleri
    for tp in THERMAL_PLANTS:
        folium.Marker(
            [tp["lat"], tp["lon"]],
            icon=folium.Icon(color="red", icon="industry", prefix="fa"),
            tooltip=f"🏭 {tp['name']}",
            popup=folium.Popup(
                f"<b>🏭 {tp['name']}</b><br/>{tp['mw']} MW<br/>"
                "<span style='color:red;font-size:11px'>⚠️ Yüksek tozlanma riski</span>",
                max_width=220),
        ).add_to(m)
        for r_km, opacity, label in [(5, 0.12, "Kritik"), (15, 0.06, "Yüksek"), (30, 0.03, "Orta")]:
            folium.Circle(
                [tp["lat"], tp["lon"]], radius=r_km * 1000,
                color="#FF4444", weight=1, fill=True,
                fill_color="#FF4444", fill_opacity=opacity,
                tooltip=f"{label} Tozlanma Bölgesi ({r_km}km)",
            ).add_to(m)

    # Trafo merkezleri
    for s in SUBSTATIONS:
        folium.Marker(
            [s["lat"], s["lon"]],
            icon=folium.Icon(color="orange", icon="bolt", prefix="fa"),
            tooltip=f"⚡ {s['name']} ({s['kv']}kV)",
            popup=folium.Popup(f"<b>⚡ {s['name']}</b><br/>{s['kv']} kV", max_width=160),
        ).add_to(m)

    # Şebeke bağlantı hattı (nokta seçiliyse)
    if sel_pt and sub:
        folium.PolyLine(
            [sel_pt, [sub["lat"], sub["lon"]]],
            color="#FBBF24", weight=2.5, dash_array="8 5",
            tooltip=f"⚡ Şebeke hattı: {sub['dist_km']:.1f} km",
        ).add_to(m)

    # Seçili nokta
    if sel_pt:
        folium.Marker(
            sel_pt,
            icon=folium.Icon(color="green", icon="sun-o", prefix="fa"),
            tooltip="📍 Seçili saha merkezi",
            popup=folium.Popup(
                f"<b>📍 Saha</b><br/>{sel_pt[0]:.5f}°N, {sel_pt[1]:.5f}°E",
                max_width=160),
        ).add_to(m)

    # Seçili poligon
    if sel_poly and len(sel_poly) >= 3:
        area = polygon_area_ha(sel_poly)
        folium.Polygon(
            locations=sel_poly,
            color="#22D3EE", fill_color="#22D3EE",
            fill_opacity=0.22, weight=2.5,
            tooltip=f"📐 {area:.1f} hektar",
        ).add_to(m)

    # Draw plugin (olursa)
    try:
        from folium.plugins import Draw, MeasureControl
        Draw(
            export=False,
            draw_options={
                "polygon": {
                    "allowIntersection": False,
                    "shapeOptions": {"color": "#22D3EE", "fillOpacity": 0.2},
                },
                "rectangle": {"shapeOptions": {"color": "#A3E635", "fillOpacity": 0.2}},
                "polyline": False, "circle": False,
                "circlemarker": False, "marker": True,
            },
        ).add_to(m)
        MeasureControl(primary_length_unit="kilometers",
                       position="bottomleft").add_to(m)
    except Exception:
        pass

    folium.LayerControl(collapsed=False, position="topright").add_to(m)
    m.add_child(folium.LatLngPopup())
    return m


# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
#  CSS
# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

CSS = """
<style>
@import url('https://fonts.googleapis.com/css2?family=Space+Mono:wght@400;700&family=Inter:wght@300;400;600;800&display=swap');
html,body,[class*="css"]{background:#030712!important;color:#CBD5E1!important;font-family:'Inter',sans-serif;}
.stApp{background:#030712;}
.hdr{background:linear-gradient(135deg,#0C1A2E,#0F172A 60%,#0a1628);border-bottom:1px solid #1E3A5F;padding:16px 24px 12px;margin:-1rem -1rem 1.2rem;}
.hdr-badge{font-size:10px;color:#0EA5E9;letter-spacing:3px;margin-bottom:3px;}
.hdr-title{font-size:1.45rem;font-weight:900;color:#F0F9FF;letter-spacing:.5px;}
.hdr-sub{font-size:10px;color:#475569;letter-spacing:2px;margin-top:2px;}
.grade-box{background:rgba(34,211,238,.1);border:2px solid #22D3EE;border-radius:10px;padding:8px 14px;text-align:center;font-family:'Space Mono',monospace;display:inline-block;}
.mcard{background:linear-gradient(135deg,#0F172A,#1E293B);border:1px solid #1E3A5F;border-radius:11px;padding:12px 14px;margin-bottom:7px;}
.mv{font-size:1.35rem;font-weight:800;font-family:'Space Mono',monospace;}
.ml{font-size:9px;color:#64748B;text-transform:uppercase;letter-spacing:1.5px;}
.ms{font-size:11px;color:#475569;margin-top:1px;}
.irow{display:flex;justify-content:space-between;align-items:center;padding:5px 0;border-bottom:1px solid #1E293B;font-size:12px;}
.ik{color:#64748B;}
.iv{color:#CBD5E1;font-weight:600;font-family:'Space Mono',monospace;font-size:11px;}
.inst{background:#0C1A2E;border:1px dashed #1E3A5F;border-radius:10px;padding:28px 16px;text-align:center;}
iframe{border-radius:12px!important;border:1px solid #1E3A5F!important;}
#MainMenu,footer,header{visibility:hidden;}
.stButton>button{background:#0EA5E9!important;color:#030712!important;font-weight:700!important;border:none!important;border-radius:8px!important;}
</style>
"""

# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
#  ANA UYGULAMA
# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

def main():
    st.markdown(CSS, unsafe_allow_html=True)

    # Header
    st.markdown("""
    <div class='hdr'>
      <div class='hdr-badge'>◈ ELBİSTAN GÜNEŞ SANTRALİ ANALİZ SİSTEMİ v2.0 ◈</div>
      <div class='hdr-title'>☀ Harita Tabanlı Saha Seçim & Otomatik Analiz</div>
      <div class='hdr-sub'>38.2°N 36.9°E · KAHRAMANMARAŞ / ELBİSTAN · GHI ~1,680 kWh/m²/yıl</div>
    </div>
    """, unsafe_allow_html=True)

    # ── Session state başlat ──────────────────────────────────────────
    for k, v in [
        ("sel_pt", None), ("sel_poly", None), ("res", None),
        ("sub", None), ("manual_ha", 100.0), ("fetching", False),
    ]:
        if k not in st.session_state:
            st.session_state[k] = v

    # ── Layout: harita (sol) + sonuç (sağ) ───────────────────────────
    col_map, col_res = st.columns([1.65, 1], gap="medium")

    # ╔══════════════════════════════════════════╗
    # ║  SOL KOLON — HARİTA                      ║
    # ╚══════════════════════════════════════════╝
    with col_map:
        st.markdown("#### 🗺 Elbistan & Çevresi")

        mode = st.radio(
            "Seçim modu",
            ["📍 Nokta tıkla (alan slider ile)", "📐 Poligon çiz (alan otomatik)"],
            horizontal=True, label_visibility="collapsed",
        )
        point_mode = mode.startswith("📍")

        # Haritayı çiz
        m = build_map(
            sel_pt=st.session_state.sel_pt,
            sel_poly=st.session_state.sel_poly,
            sub=st.session_state.sub,
        )
        map_data = st_folium(m, width="100%", height=520,
                             returned_objects=["last_clicked", "last_active_drawing"],
                             key="elbistan_map")

        # ── Tıklama / çizim yakaları ──────────────────────────────────
        new_pt    = None
        new_poly  = None
        triggered = False

        if map_data:
            # Nokta tıklama
            lc = map_data.get("last_clicked")
            if lc:
                pt = (round(lc["lat"], 6), round(lc["lng"], 6))
                if pt != st.session_state.sel_pt:
                    new_pt   = pt
                    triggered = True

            # Draw çizimi
            ad = map_data.get("last_active_drawing")
            if ad:
                gtype = ad.get("geometry", {}).get("type", "")
                crds  = ad.get("geometry", {}).get("coordinates", [[]])

                if gtype in ("Polygon", "Rectangle") and crds:
                    poly = [(c[1], c[0]) for c in crds[0]]
                    if poly != st.session_state.sel_poly and len(poly) >= 3:
                        new_poly  = poly
                        clat = sum(p[0] for p in poly) / len(poly)
                        clon = sum(p[1] for p in poly) / len(poly)
                        new_pt    = (round(clat, 6), round(clon, 6))
                        triggered = True

                elif gtype == "Point" and crds:
                    pt = (round(crds[1], 6), round(crds[0], 6))
                    if pt != st.session_state.sel_pt:
                        new_pt    = pt
                        triggered = True

        # Alan hesabı
        if new_poly:
            area_ha = polygon_area_ha(new_poly)
            area_ha = area_ha if area_ha >= 1 else st.session_state.manual_ha
        elif st.session_state.sel_poly and not new_pt:
            area_ha = polygon_area_ha(st.session_state.sel_poly)
        else:
            area_ha = st.session_state.manual_ha

        # Alan slider (sadece nokta modunda)
        if st.session_state.sel_pt and point_mode:
            c1, c2 = st.columns([3, 1])
            with c1:
                st.session_state.manual_ha = st.slider(
                    "🏞 Proje alanı (poligon çizmediyseniz)",
                    10.0, 600.0, st.session_state.manual_ha, 5.0,
                )
            with c2:
                st.metric("Kapasite", f"{round(st.session_state.manual_ha*0.33,1)} MW")
            area_ha = st.session_state.manual_ha

        # Koordinat satırı
        if st.session_state.sel_pt:
            src = "poligon" if st.session_state.sel_poly else "nokta"
            lat, lon = st.session_state.sel_pt
            st.caption(f"📍 {lat:.5f}°N, {lon:.5f}°E — {src} — {area_ha:.1f} ha")

        # ── Veri çekme ve analiz tetikleme ────────────────────────────
        if triggered and new_pt:
            st.session_state.sel_pt   = new_pt
            st.session_state.sel_poly = new_poly
            lat, lon = new_pt

            progress = st.progress(0)

            with st.spinner("📡 API verileri çekiliyor..."):
                progress.progress(10, "🏔 Rakım sorgulanıyor (SRTM)...")
                elev = api_elevation(lat, lon)

                progress.progress(30, "📐 Eğim hesaplanıyor (3×3 Horn)...")
                slope, aspect_deg = api_slope_aspect(lat, lon)

                progress.progress(55, "⚡ Şebeke altyapısı sorgulanıyor (OSM)...")
                osm_sub = api_overpass_substation(lat, lon)
                sub = osm_sub if osm_sub else nearest_substation(lat, lon)
                st.session_state.sub = sub

                progress.progress(75, "🏭 Termik mesafesi & tozlanma...")
                thermal = nearest_thermal(lat, lon)

                progress.progress(88, "💰 Finansal model çalıştırılıyor...")
                asp_eff, asp_name = aspect_info(aspect_deg, slope)
                soil = soil_from_elevation(elev)
                road_km = max(0.3, thermal["dist_km"] * 0.12)

                st.session_state.res = run_analysis(
                    lat, lon, area_ha,
                    elev, slope, asp_eff, asp_name,
                    soil, sub["dist_km"], road_km,
                    thermal["dist_km"],
                )
                st.session_state.res["thermal_name"] = thermal["name"]
                st.session_state.res["sub_name"]     = sub["name"]
                st.session_state.res["sub_src"]      = sub.get("source","Yerel DB")

                progress.progress(100, "✅ Tamamlandı!")

            time.sleep(0.25)
            progress.empty()
            st.rerun()

        # Başlangıç talimatı
        if not st.session_state.sel_pt:
            st.markdown("""
            <div class='inst'>
              <div style='font-size:2.4rem;margin-bottom:10px'>☝️</div>
              <div style='color:#94A3B8;font-size:14px;line-height:1.6'>
                Haritada potansiyel bir araziye <b>tıklayın</b><br>
                <span style='color:#64748B;font-size:12px'>ya da Draw aracıyla poligon çizin</span>
              </div>
              <div style='margin-top:14px;font-size:11px;color:#334155'>
                🏔 NASA SRTM rakım &amp; eğim &nbsp;·&nbsp;
                ⚡ OSM şebeke &nbsp;·&nbsp;
                🏭 Tozlanma riski &nbsp;·&nbsp;
                💰 NPV / ROI / LCOE
              </div>
            </div>
            """, unsafe_allow_html=True)

    # ╔══════════════════════════════════════════╗
    # ║  SAĞ KOLON — SONUÇLAR                    ║
    # ╚══════════════════════════════════════════╝
    with col_res:
        st.markdown("#### 📊 Saha Analizi")

        res = st.session_state.res
        if not res:
            st.markdown("""
            <div style='padding:40px 10px;text-align:center;color:#334155;'>
              <div style='font-size:3rem'>🗺</div>
              <div style='color:#475569;font-size:13px;margin-top:10px;line-height:1.7'>
                Haritada arazi seçin.<br>Analiz sonuçları burada görünecek.
              </div>
              <div style='margin-top:18px;font-size:10px;color:#334155;line-height:1.9'>
                Otomatik çekilen veriler:<br>
                📡 NASA SRTM — rakım &amp; eğim<br>
                ⚡ OSM Overpass — şebeke TM<br>
                🏭 Termik santral mesafesi<br>
                💰 NPV · ROI · LCOE · LCOE
              </div>
            </div>""", unsafe_allow_html=True)
        else:
            gc = res["gcolor"]

            # ── Skor rozeti + karar ────────────────────────────────────
            verdict_bg  = "#052E16" if res["npv"] > 0 else "#450A0A"
            verdict_bdr = "#22C55E44" if res["npv"] > 0 else "#EF444444"
            verdict_txt = "YATIRIM ÖNERİLİR ✅" if res["npv"] > 0 else "EKONOMİK DEĞİL ❌"
            verdict_clr = "#22C55E" if res["npv"] > 0 else "#EF4444"

            st.markdown(f"""
            <div style='display:flex;gap:12px;align-items:center;margin-bottom:14px;'>
              <div class='grade-box' style='border-color:{gc};'>
                <div style='font-size:2rem;font-weight:900;color:{gc};'>{res['grade']}</div>
                <div style='font-size:9px;color:#94A3B8;'>SINIF</div>
                <div style='font-size:11px;color:{gc};'>{res['score']}/100</div>
              </div>
              <div style='flex:1;background:{verdict_bg};border:1px solid {verdict_bdr};
                          border-radius:9px;padding:10px 12px;'>
                <div style='font-size:13px;font-weight:800;color:{verdict_clr};'>{verdict_txt}</div>
                <div style='font-size:10px;color:#64748B;margin-top:4px;'>
                  {res['area_ha']:.1f} ha · {res['mw']} MW<br>{res['asp_name']}
                </div>
              </div>
            </div>
            """, unsafe_allow_html=True)

            # ── 6 metrik kart (2×3) ───────────────────────────────────
            cards = [
                (f"{res['gwh']} GWh",          "Yıllık Üretim",  "#A3E635", "⚡"),
                (f"{res['mw']} MW",             "Kapasite",       "#22D3EE", "🔋"),
                (f"${res['capex']/1e6:.2f}M",   "Yatırım",        "#FBBF24", "💰"),
                (f"{res['roi']} yıl",           "Geri Ödeme",     "#C084FC", "📅"),
                (f"${res['npv']/1e6:.2f}M",     "NPV (25y)",      "#22C55E" if res['npv']>0 else "#EF4444", "📈"),
                (f"${res['lcoe']:.4f}",         "LCOE / kWh",     "#94A3B8", "⚖"),
            ]
            for i in range(0, 6, 2):
                cc1, cc2 = st.columns(2)
                for col, (val, lbl, col_, ico) in zip([cc1, cc2], cards[i:i+2]):
                    with col:
                        st.markdown(f"""
                        <div class='mcard'>
                          <div style='font-size:1.1rem'>{ico}</div>
                          <div class='mv' style='color:{col_};'>{val}</div>
                          <div class='ml'>{lbl}</div>
                        </div>""", unsafe_allow_html=True)

            # ── Otomatik çekilen veri tablosu ─────────────────────────
            st.markdown("<br>**📡 Otomatik Çekilen Arazi Verileri**",
                        unsafe_allow_html=True)

            rows = [
                ("🏔 Rakım",           f"{res['elev']:.0f} m",
                 "NASA SRTM / Open-Elevation API"),
                ("📐 Eğim",            f"{res['slope']:.1f}°",
                 "SRTM 3×3 Horn metodu"),
                ("🧭 Yön",             res["asp_name"],
                 f"Verimlilik: %{res['asp_eff']*100:.0f}"),
                ("🌱 Toprak (rakım)",  res["soil_name"],
                 "Bölgesel DEM interpolasyon"),
                ("⚡ Şebeke TM",       f"{res['grid_km']:.1f} km",
                 f"{res['sub_name']} ({res['sub_src']})"),
                ("🏭 Termik Mesafe",   f"{res['thermal_km']:.1f} km",
                 res["thermal_name"]),
                ("💨 Tozlanma Riski",  res["dust_risk"],
                 f"Yıllık kayıp: %{res['dust_pct']}"),
                ("❄️ Kar Kaybı",       "%2.1",
                 "Ara–Şub (MGM tarihi ort.)"),
                ("🌿 Net Verim",       f"%{res['net_yield']}",
                 "Tüm çevresel kayıplar"),
                ("🌲 CO₂ Tasarrufu",  f"{res['co2']:,} t/yıl",
                 "Kömür baz (550 g/kWh)"),
            ]
            for k, v, note in rows:
                st.markdown(f"""
                <div class='irow'>
                  <span class='ik'>{k}</span>
                  <span style='text-align:right'>
                    <span class='iv'>{v}</span>
                    <span style='color:#334155;font-size:9px;display:block'>{note}</span>
                  </span>
                </div>""", unsafe_allow_html=True)

            # ── Sıfırla ───────────────────────────────────────────────
            st.markdown("<br>", unsafe_allow_html=True)
            if st.button("🔄 Yeni Lokasyon Seç", use_container_width=True):
                for k in ["sel_pt", "sel_poly", "res", "sub"]:
                    st.session_state[k] = None
                st.rerun()

    # Footer
    st.markdown("---")
    st.caption(
        "Veri kaynakları: **Open-Elevation / OpenTopoData** (SRTM 30m) · "
        "**OSM Overpass API** (trafo) · **MGM** iklim ort. · "
        "**YEKDEM 2024** fiyatları  |  "
        "Kur: `pip install streamlit folium streamlit-folium requests`"
    )


if __name__ == "__main__":
    main()
