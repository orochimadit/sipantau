"""
SIPANTAU — Offline Data Preparation Pipeline
Processes raw West Kalimantan AQMS ISPU telemetry (ISPU Kalbar.csv)
to generate sanitized station statistics, extreme haze episode timelines,
and research benchmark metrics for the SIPANTAU web prototype.
"""

from __future__ import annotations

import json
from pathlib import Path
import numpy as np
import pandas as pd

try:
    from sklearn.ensemble import IsolationForest
    HAS_SKLEARN = True
except ImportError:
    HAS_SKLEARN = False

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_CSV = (
    ROOT.parent
    / "07_luaran_dan_publikasi"
    / "artikel_jurnal"
    / "Air Quality, Atmosphere & Health"
    / "ISPU Kalbar.csv"
)
DATA_OUT = ROOT / "data"

# Geographic coordinates of the 8 AQMS monitoring stations in West Kalimantan
STATION_COORDS = {
    "Pontianak Tenggara": {"lat": -0.0586, "lon": 109.3547, "region": "Kota Pontianak"},
    "Pontianak": {"lat": -0.0263, "lon": 109.3425, "region": "Kota Pontianak"},
    "Kubu Raya Kapuas": {"lat": -0.1325, "lon": 109.4095, "region": "Kab. Kubu Raya"},
    "Sanggau Kapuas": {"lat": 0.1194, "lon": 110.5889, "region": "Kab. Sanggau"},
    "Sintang": {"lat": 0.0681, "lon": 111.4981, "region": "Kab. Sintang"},
    "Sekadau": {"lat": 0.0156, "lon": 110.9508, "region": "Kab. Sekadau"},
    "Sambas": {"lat": 1.3625, "lon": 109.3047, "region": "Kab. Sambas"},
    "Bengkayang": {"lat": 0.8225, "lon": 109.4778, "region": "Kab. Bengkayang"},
}


def classify_ispu(val: float) -> str:
    if val <= 50:
        return "Baik"
    if val <= 100:
        return "Sedang"
    if val <= 200:
        return "Tidak Sehat"
    if val <= 300:
        return "Sangat Tidak Sehat"
    return "Berbahaya"


def run_pipeline(csv_path: Path = DEFAULT_CSV) -> None:
    if not csv_path.exists():
        raise FileNotFoundError(f"Dataset CSV tidak ditemukan: {csv_path}")

    df = pd.read_csv(csv_path)
    df["Timestamp"] = pd.to_datetime(
        df["Tanggal"].astype(str) + " " + df["Waktu"].astype(str),
        errors="coerce",
    )
    df = df.sort_values(["Stasiun", "Timestamp"]).reset_index(drop=True)

    # Flag raw zero/dropout on PM2.5
    df["is_dropout"] = (df["PM2.5"] <= 0)

    # Stage 2: Multivariate Isolation Forest on (PM2.5, CO, SO2)
    if HAS_SKLEARN:
        iso = IsolationForest(
            n_estimators=200,
            max_samples=256,
            contamination=0.05,
            random_state=42,
        )
        feats = df[["PM2.5", "CO", "SO2"]].fillna(0.0).values
        pred = iso.fit_predict(feats)
        # Preserve genuine extreme wildfire plumes where CO co-elevates with PM2.5
        genuine_plume = (df["PM2.5"] > 150) & (df["CO"] >= 10)
        df["is_anomaly"] = ((pred == -1) & (~genuine_plume)) | df["is_dropout"]
    else:
        # Stoichiometric fallback: zero dropout or unphysical high PM2.5 with near-zero CO
        df["is_anomaly"] = df["is_dropout"] | ((df["PM2.5"] > 300) & (df["CO"] <= 2))

    DATA_OUT.mkdir(parents=True, exist_ok=True)

    # 1. Build stations.json
    stations_out = []
    for st_name, grp in df.groupby("Stasiun", sort=False):
        grp_valid = grp[~grp["is_dropout"]]
        coords = STATION_COORDS.get(st_name, {"lat": 0.0, "lon": 109.35, "region": "Kalimantan Barat"})
        mean_pm25 = float(grp["PM2.5"].mean())
        max_pm25 = float(grp["PM2.5"].max())
        mean_valid = float(grp_valid["PM2.5"].mean()) if len(grp_valid) else 0.0
        p95_pm25 = float(grp_valid["PM2.5"].quantile(0.95)) if len(grp_valid) else 0.0
        unhealthy_hrs = int((grp["PM2.5"] > 100).sum())
        extreme_hrs = int((grp["PM2.5"] > 150).sum())
        valid_ts = grp["Timestamp"].dropna()
        stations_out.append({
            "name": st_name,
            "region": coords["region"],
            "lat": coords["lat"],
            "lon": coords["lon"],
            "start_date": valid_ts.min().strftime("%Y-%m-%d") if len(valid_ts) else "-",
            "end_date": valid_ts.max().strftime("%Y-%m-%d") if len(valid_ts) else "-",
            "total_records": int(len(grp)),
            "active_hours": int((grp["PM2.5"] > 0).sum()),
            "missing_pct": round(float((grp["PM2.5"] <= 0).mean() * 100), 1),
            "mean_pm25": round(mean_pm25, 2),
            "mean_pm25_valid": round(mean_valid, 2),
            "p95_pm25": round(p95_pm25, 1),
            "max_pm25": round(max_pm25, 1),
            "mean_co": round(float(grp["CO"].mean()), 2),
            "mean_so2": round(float(grp["SO2"].mean()), 2),
            "unhealthy_hours": unhealthy_hrs,
            "extreme_hours": extreme_hrs,
            "status": classify_ispu(mean_valid),
        })

    stations_out.sort(key=lambda x: x["mean_pm25"], reverse=True)
    (DATA_OUT / "stations.json").write_text(
        json.dumps({"total_records": int(len(df)), "stations": stations_out}, indent=2),
        encoding="utf-8",
    )

    # 2. Extract real extreme haze episodes & station recent windows for episodes.json
    episodes = []
    # Pick top peak windows from Pontianak, Pontianak Tenggara, Sintang, Kubu Raya Kapuas
    for st_name in ["Pontianak Tenggara", "Pontianak", "Sintang", "Kubu Raya Kapuas"]:
        sub = df[df["Stasiun"] == st_name].reset_index(drop=True)
        if sub.empty:
            continue
        peak_idx = int(sub["PM2.5"].idxmax())
        lo = max(0, peak_idx - 72)
        hi = min(len(sub), peak_idx + 72)
        win = sub.iloc[lo:hi]
        episodes.append({
            "id": st_name.lower().replace(" ", "_"),
            "label": f"{st_name} — Episode Puncak ({win['Tanggal'].iloc[0]} s.d. {win['Tanggal'].iloc[-1]})",
            "station": st_name,
            "peak_pm25": float(win["PM2.5"].max()),
            "peak_time": str(win.loc[win["PM2.5"].idxmax(), "Timestamp"]),
            "timestamps": win["Timestamp"].dt.strftime("%Y-%m-%d %H:%M").tolist(),
            "pm25": [round(float(v), 1) for v in win["PM2.5"].tolist()],
            "co": [round(float(v), 1) for v in win["CO"].tolist()],
            "so2": [round(float(v), 1) for v in win["SO2"].tolist()],
            "anomaly": [bool(v) for v in win["is_anomaly"].tolist()],
        })

    # Also compute monthly network average PM2.5 & CO for trend chart
    df_valid = df[(~df["is_dropout"]) & (df["Timestamp"].notna())].copy()
    df_valid["Month"] = df_valid["Timestamp"].dt.to_period("M").astype(str)
    monthly = (
        df_valid.groupby("Month", as_index=False)[["PM2.5", "CO", "SO2"]]
        .mean()
        .sort_values("Month")
    )

    (DATA_OUT / "episodes.json").write_text(
        json.dumps(
            {
                "episodes": episodes,
                "monthly_trend": {
                    "months": monthly["Month"].tolist(),
                    "pm25": [round(float(v), 2) for v in monthly["PM2.5"].tolist()],
                    "co": [round(float(v), 2) for v in monthly["CO"].tolist()],
                    "so2": [round(float(v), 2) for v in monthly["SO2"].tolist()],
                },
            },
            indent=2,
        ),
        encoding="utf-8",
    )

    # 3. Empirical benchmark & feature importance from published study (Springer 2026)
    benchmark = {
        "study": {
            "title": "Wildfire-Induced Air Pollution Forecasting: Multi-Pollutant Feature Assessment and Deep Recurrent Sequence Learning for Extreme Smoke Episodes",
            "journal": "Air Quality, Atmosphere & Health (Springer, Scopus Q2)",
            "doi": "10.1007/s11869-026-02155-6",
            "url": "https://link.springer.com/article/10.1007/s11869-026-02155-6",
            "contract": "290/C3/DT.05.00/PL-BARU/2026",
            "raw_records": int(len(df)),
            "sanitized_records": 73084,
            "removed_artifacts": 7316,
            "extreme_episodes_gt300": 73,
            "tkt": 3,
        },
        "feature_importance": [
            {"feature": "Carbon Monoxide (CO)", "weight_pct": 68.8},
            {"feature": "Sulfur Dioxide (SO2)", "weight_pct": 14.5},
            {"feature": "Nitrogen Dioxide (NO2)", "weight_pct": 7.2},
            {"feature": "Ozone (O3)", "weight_pct": 5.8},
            {"feature": "Hydrocarbons (HC)", "weight_pct": 3.7},
        ],
        "models": [
            {"name": "Linear Regression (Baseline)", "mae": 24.15, "mse": 1047.85, "rmse": 32.37, "r2": 0.19, "extreme_r2": None},
            {"name": "Random Forest Regressor", "mae": 16.42, "mse": 491.58, "rmse": 22.17, "r2": 0.62, "extreme_r2": 0.34},
            {"name": "Deep LSTM (t+1 jam)", "mae": 8.12, "mse": 142.30, "rmse": 11.93, "r2": 0.89, "extreme_r2": 0.81},
            {"name": "Deep LSTM (t+3 jam)", "mae": 11.45, "mse": 232.85, "rmse": 15.26, "r2": 0.82, "extreme_r2": None},
            {"name": "Deep LSTM (t+6 jam)", "mae": 15.82, "mse": 349.28, "rmse": 18.69, "r2": 0.73, "extreme_r2": None},
        ],
        "ispu_thresholds": [
            {"category": "Baik", "min": 0, "max": 50, "color": "#16a34a", "advice": "Kualitas udara sangat baik. Aktivitas luar ruang aman dilakukan."},
            {"category": "Sedang", "min": 51, "max": 100, "color": "#2563eb", "advice": "Kualitas udara masih dapat diterima; kelompok sensitif tetap waspada."},
            {"category": "Tidak Sehat", "min": 101, "max": 200, "color": "#d97706", "advice": "Kurangi aktivitas luar ruang berat, gunakan masker N95/KN95 bagi kelompok rentan."},
            {"category": "Sangat Tidak Sehat", "min": 201, "max": 300, "color": "#dc2626", "advice": "Hindari aktivitas luar ruang, aktifkan penjernih udara & siapkan fasilitas kesehatan."},
            {"category": "Berbahaya", "min": 301, "max": 999, "color": "#4c1d95", "advice": "DARURAT KABUT ASAP: Tetap di dalam ruangan tertutup, tutup sekolah/aktivitas luar, dan mobilisasi darurat."},
        ],
    }
    (DATA_OUT / "benchmark.json").write_text(json.dumps(benchmark, indent=2), encoding="utf-8")
    print(f"Generated JSON files in {DATA_OUT} (sklearn={HAS_SKLEARN})")


if __name__ == "__main__":
    run_pipeline()
