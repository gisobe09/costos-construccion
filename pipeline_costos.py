"""
Pipeline de Costos Operativos — Alineado con Arquitectura AWS
=============================================================

Cada función corresponde a una Lambda en el pipeline de Step Functions:

    EventBridge (cron diario)
        → step_1_ingestar_materias_primas()    → S3 raw/
        → step_2_consolidar_datos()            → S3 processed/
        → step_3_verificar_drift()             → ¿Reentrenar?
        → step_4_reentrenar_modelo()           → S3 artifacts/
        → step_5_generar_proyeccion()          → S3 processed/proyecciones
        → step_6_actualizar_knowledge_base()   → S3 artifacts/kb

Ejecución local:
    python pipeline_costos.py --run-all
    python pipeline_costos.py --step 1
    python pipeline_costos.py --step 3
    python pipeline_costos.py --status

Autor: Giovanny Soto · Abril 2026
"""

import os
import json
import argparse
import logging
from datetime import datetime, timedelta
from pathlib import Path

import pandas as pd
import numpy as np
import joblib
import statsmodels.api as sm
from statsmodels.tsa.holtwinters import Holt
from sklearn.metrics import r2_score, mean_absolute_error

# ═══════════════════════════════════════════════════
# CONFIGURACIÓN (en AWS: variables de entorno Lambda)
# ═══════════════════════════════════════════════════
CONFIG = {
    # Rutas locales (en AWS: s3://costos-construccion/...)
    "RAW_PATH": "data/raw",
    "PROCESSED_PATH": "data/processed",
    "ARTIFACTS_PATH": "data/artifacts",
    "KB_PATH": "data/artifacts/knowledge_base",

    # Datos
    "HISTORICO_FILE": "data/historico_equipos.csv",
    "FEATURES": ["Price_X", "Price_Y", "Price_Z"],
    "EQUIPOS": ["Price_Equipo1", "Price_Equipo2"],

    # Modelo
    "TRAIN_SPLIT": 0.80,
    "DRIFT_THRESHOLD_SIGMA": 2.0,
    "RECALIBRATION_DAYS": 90,

    # Proyección
    "HORIZON_DAYS": 126,
    "MC_SIMULATIONS": 2000,
    "MC_SEED": 42,
}

# Logging
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S"
)
log = logging.getLogger("pipeline")


# ═══════════════════════════════════════════════════
# UTILIDADES
# ═══════════════════════════════════════════════════
def ensure_dirs():
    """Crea la estructura de carpetas (en AWS: buckets S3)."""
    for path in [CONFIG["RAW_PATH"], CONFIG["PROCESSED_PATH"],
                 CONFIG["ARTIFACTS_PATH"], CONFIG["KB_PATH"]]:
        Path(path).mkdir(parents=True, exist_ok=True)


def load_historico():
    """Carga el dataset principal."""
    df = pd.read_csv(CONFIG["HISTORICO_FILE"], parse_dates=["Date"])
    df = df.sort_values("Date").reset_index(drop=True).set_index("Date")
    return df


def save_artifact(obj, name):
    """Serializa un artefacto (en AWS: s3.put_object)."""
    path = os.path.join(CONFIG["ARTIFACTS_PATH"], name)
    joblib.dump(obj, path)
    log.info(f"  Artefacto guardado: {path}")
    return path


def load_artifact(name):
    """Carga un artefacto serializado."""
    path = os.path.join(CONFIG["ARTIFACTS_PATH"], name)
    return joblib.load(path)


def save_json(data, folder, name):
    """Guarda metadata como JSON."""
    path = os.path.join(folder, name)
    with open(path, "w") as f:
        json.dump(data, f, indent=2, default=str)
    log.info(f"  JSON guardado: {path}")
    return path


def save_parquet(df, folder, name):
    """Guarda DataFrame como Parquet o CSV si pyarrow no está disponible."""
    try:
        path = os.path.join(folder, name)
        df.to_parquet(path)
        log.info(f"  Parquet guardado: {path}")
    except ImportError:
        path = os.path.join(folder, name.replace(".parquet", ".csv"))
        df.to_csv(path)
        log.info(f"  CSV guardado (pyarrow no disponible): {path}")
    return path


# ═══════════════════════════════════════════════════
# STEP 1: INGESTAR MATERIAS PRIMAS
# AWS: Lambda disparada por EventBridge (cron diario 6pm)
# ═══════════════════════════════════════════════════
def step_1_ingestar_materias_primas():
    """
    En producción: descarga precios de Yahoo Finance vía yfinance.
    En local: simula la ingesta copiando datos del histórico.

    AWS equivalente:
        EventBridge → Lambda ingestar_MPs → S3 raw/
    """
    log.info("=" * 60)
    log.info("STEP 1: Ingestar materias primas")
    log.info("=" * 60)

    today = datetime.now().strftime("%Y-%m-%d")

    # En producción descomentar:
    # import yfinance as yf
    # tickers = {"Price_X": "CL=F", "Price_Y": "HG=F", "Price_Z": "GC=F"}
    # data = {}
    # for col, ticker in tickers.items():
    #     df = yf.download(ticker, period="1d")
    #     data[col] = float(df["Close"].iloc[-1])

    # Local: simular con último dato del histórico
    df = load_historico()
    latest = df.iloc[-1]
    data = {
        "date": today,
        "Price_X": float(latest["Price_X"]),
        "Price_Y": float(latest["Price_Y"]),
        "Price_Z": float(latest["Price_Z"]),
        "source": "historico_simulado"
    }

    # Guardar en raw/ (inmutable)
    raw_file = f"mp_{today}.json"
    save_json(data, CONFIG["RAW_PATH"], raw_file)

    log.info(f"  Precios ingestados: X=${data['Price_X']:.2f}, "
             f"Y=${data['Price_Y']:.2f}, Z=${data['Price_Z']:.2f}")

    return {"status": "ok", "file": raw_file, "data": data}


# ═══════════════════════════════════════════════════
# STEP 2: CONSOLIDAR DATOS
# AWS: Lambda consolidar → lee raw/ → escribe processed/
# ═══════════════════════════════════════════════════
def step_2_consolidar_datos():
    """
    Consolida datos raw + histórico en un dataset limpio.

    AWS equivalente:
        Lambda consolidar → S3 processed/dataset_consolidado.parquet
    """
    log.info("=" * 60)
    log.info("STEP 2: Consolidar datos")
    log.info("=" * 60)

    df = load_historico()
    features = CONFIG["FEATURES"]
    equipos = CONFIG["EQUIPOS"]

    # Verificar calidad
    n_nulls = df[features + equipos].isnull().sum().sum()
    n_rows = len(df)

    log.info(f"  Observaciones: {n_rows}")
    log.info(f"  Rango: {df.index[0].date()} → {df.index[-1].date()}")
    log.info(f"  Nulos: {n_nulls}")

    if n_nulls > 0:
        log.warning(f"  ⚠️ {n_nulls} valores nulos detectados. Imputando con forward fill.")
        df = df.ffill()

    # Guardar consolidado
    save_parquet(df, CONFIG["PROCESSED_PATH"], "dataset_consolidado.parquet")

    # Metadata
    meta = {
        "n_rows": n_rows,
        "n_nulls": int(n_nulls),
        "date_start": str(df.index[0].date()),
        "date_end": str(df.index[-1].date()),
        "columns": list(df.columns),
        "updated_at": datetime.now().isoformat()
    }
    save_json(meta, CONFIG["PROCESSED_PATH"], "dataset_metadata.json")

    return {"status": "ok", "n_rows": n_rows}


# ═══════════════════════════════════════════════════
# STEP 3: VERIFICAR DRIFT
# AWS: Lambda verificar_drift → compara predicción vs real
# ═══════════════════════════════════════════════════
def step_3_verificar_drift():
    """
    Compara las predicciones del modelo vigente contra los valores reales
    más recientes. Si el error excede el umbral (2σ), dispara reentrenamiento.

    AWS equivalente:
        Lambda verificar_drift → si drift → continúa pipeline
                               → si OK   → termina (no reentrenar)
    """
    log.info("=" * 60)
    log.info("STEP 3: Verificar drift del modelo")
    log.info("=" * 60)

    # Cargar modelo vigente (si existe)
    try:
        model_meta = json.load(
            open(os.path.join(CONFIG["ARTIFACTS_PATH"], "model_metadata.json"))
        )
        ols1 = load_artifact("ols_eq1.joblib")
        ols2 = load_artifact("ols_eq2.joblib")
        sigma1 = model_meta["sigma_eq1"]
        sigma2 = model_meta["sigma_eq2"]
        trained_date = model_meta["trained_at"]
        log.info(f"  Modelo vigente: entrenado el {trained_date}")
    except (FileNotFoundError, KeyError):
        log.info("  No hay modelo vigente. Drift = True (primer entrenamiento).")
        return {"drift": True, "reason": "no_model"}

    # Cargar datos recientes
    df = load_historico()
    features = CONFIG["FEATURES"]
    last_30 = df.iloc[-30:]

    # Predicción vs real
    X = sm.add_constant(last_30[features])
    pred1 = ols1.predict(X)
    pred2 = ols2.predict(X)
    real1 = last_30["Price_Equipo1"]
    real2 = last_30["Price_Equipo2"]

    error1 = np.mean(np.abs(real1 - pred1))
    error2 = np.mean(np.abs(real2 - pred2))
    threshold = CONFIG["DRIFT_THRESHOLD_SIGMA"]

    drift1 = error1 > threshold * sigma1
    drift2 = error2 > threshold * sigma2

    # Verificar antigüedad
    days_since_training = (datetime.now() - datetime.fromisoformat(trained_date)).days
    stale = days_since_training > CONFIG["RECALIBRATION_DAYS"]

    drift = drift1 or drift2 or stale
    reason = []
    if drift1:
        reason.append(f"Eq1 MAE={error1:.2f} > {threshold}σ={threshold*sigma1:.2f}")
    if drift2:
        reason.append(f"Eq2 MAE={error2:.2f} > {threshold}σ={threshold*sigma2:.2f}")
    if stale:
        reason.append(f"Modelo tiene {days_since_training} días (umbral: {CONFIG['RECALIBRATION_DAYS']})")

    if drift:
        log.warning(f"  ⚠️ DRIFT DETECTADO: {'; '.join(reason)}")
    else:
        log.info(f"  ✅ Sin drift. Eq1 MAE={error1:.2f}, Eq2 MAE={error2:.2f}")

    result = {
        "drift": drift,
        "reason": reason if reason else ["Sin drift"],
        "mae_eq1": round(float(error1), 2),
        "mae_eq2": round(float(error2), 2),
        "days_since_training": days_since_training
    }
    save_json(result, CONFIG["ARTIFACTS_PATH"], "drift_check.json")
    return result


# ═══════════════════════════════════════════════════
# STEP 4: REENTRENAR MODELO
# AWS: Lambda reentrenar → OLS + HW → S3 artifacts/
# ═══════════════════════════════════════════════════
def step_4_reentrenar_modelo():
    """
    Reentrena el modelo OLS para ambos equipos y los Holt-Winters
    para cada materia prima. Serializa todo en artifacts/.

    AWS equivalente:
        Lambda reentrenar → S3 artifacts/ (joblib + metadata)
    """
    log.info("=" * 60)
    log.info("STEP 4: Reentrenar modelo")
    log.info("=" * 60)

    df = load_historico()
    features = CONFIG["FEATURES"]

    # ── OLS para ambos equipos ──
    X = sm.add_constant(df[features])

    ols1 = sm.OLS(df["Price_Equipo1"], X).fit()
    ols2 = sm.OLS(df["Price_Equipo2"], X).fit()

    sigma1 = float(np.std(ols1.resid))
    sigma2 = float(np.std(ols2.resid))

    save_artifact(ols1, "ols_eq1.joblib")
    save_artifact(ols2, "ols_eq2.joblib")

    log.info(f"  Eq1: R²_adj={ols1.rsquared_adj:.6f}, σ={sigma1:.2f}")
    log.info(f"  Eq2: R²_adj={ols2.rsquared_adj:.6f}, σ={sigma2:.2f}")
    for f in features:
        log.info(f"    Eq1 {f}: coef={ols1.params[f]:+.4f}, p={ols1.pvalues[f]:.6f}")
    for f in features:
        log.info(f"    Eq2 {f}: coef={ols2.params[f]:+.4f}, p={ols2.pvalues[f]:.6f}")

    # ── Holt-Winters para cada MP ──
    hw_models = {}
    for mp in features:
        hw = Holt(df[mp], exponential=True, damped_trend=True).fit(optimized=True)
        name = mp.replace("Price_", "")
        save_artifact(hw, f"hw_{name}.joblib")
        hw_models[mp] = hw
        log.info(f"  HW {name}: α={hw.params['smoothing_level']:.4f}, "
                 f"β={hw.params['smoothing_trend']:.4f}, "
                 f"φ={hw.params['damping_trend']:.4f}")

    # ── Metadata ──
    meta = {
        "trained_at": datetime.now().isoformat(),
        "n_observations": len(df),
        "date_range": f"{df.index[0].date()} → {df.index[-1].date()}",
        "eq1_r2_adj": round(float(ols1.rsquared_adj), 6),
        "eq2_r2_adj": round(float(ols2.rsquared_adj), 6),
        "sigma_eq1": round(sigma1, 4),
        "sigma_eq2": round(sigma2, 4),
        "eq1_coefs": {f: round(float(ols1.params[f]), 6) for f in ["const"] + features},
        "eq2_coefs": {f: round(float(ols2.params[f]), 6) for f in ["const"] + features},
        "hw_params": {
            mp.replace("Price_", ""): {
                "alpha": round(float(hw_models[mp].params['smoothing_level']), 4),
                "beta": round(float(hw_models[mp].params['smoothing_trend']), 4),
                "phi": round(float(hw_models[mp].params['damping_trend']), 4)
            } for mp in features
        }
    }
    save_json(meta, CONFIG["ARTIFACTS_PATH"], "model_metadata.json")

    return {"status": "ok", "r2_eq1": meta["eq1_r2_adj"], "r2_eq2": meta["eq2_r2_adj"]}


# ═══════════════════════════════════════════════════
# STEP 5: GENERAR PROYECCIÓN
# AWS: Lambda proyectar → HW(MPs) + OLS(Eqs) + MC → S3
# ═══════════════════════════════════════════════════
def step_5_generar_proyeccion():
    """
    Pipeline completo: Holt-Winters (MPs) → OLS (equipos) → Monte Carlo (intervalos).
    Genera proyecciones diarias con intervalos de confianza.

    AWS equivalente:
        Lambda proyectar → S3 processed/proyecciones_vigentes.parquet
    """
    log.info("=" * 60)
    log.info("STEP 5: Generar proyección (HW → OLS → Monte Carlo)")
    log.info("=" * 60)

    features = CONFIG["FEATURES"]
    horizon = CONFIG["HORIZON_DAYS"]
    n_sim = CONFIG["MC_SIMULATIONS"]

    # Cargar modelos
    ols1 = load_artifact("ols_eq1.joblib")
    ols2 = load_artifact("ols_eq2.joblib")
    sigma1 = float(np.std(ols1.resid))
    sigma2 = float(np.std(ols2.resid))

    hw_models = {}
    for mp in features:
        name = mp.replace("Price_", "")
        hw_models[mp] = load_artifact(f"hw_{name}.joblib")

    # ── Proyección puntual de MPs con Holt-Winters ──
    log.info(f"  Proyectando MPs ({horizon} días)...")
    hw_forecasts = {}
    hw_residuals = {}
    for mp in features:
        hw = hw_models[mp]
        hw_forecasts[mp] = hw.forecast(horizon).values
        hw_residuals[mp] = hw.resid.values
        name = mp.replace("Price_", "")
        log.info(f"    {name}: último=${hw.fittedvalues.iloc[-1]:.2f} → "
                 f"día {horizon}=${hw_forecasts[mp][-1]:.2f}")

    # ── Simulación Monte Carlo ──
    log.info(f"  Ejecutando Monte Carlo ({n_sim} simulaciones)...")
    np.random.seed(CONFIG["MC_SEED"])
    mc = {
        "Equipo1": np.zeros((n_sim, horizon)),
        "Equipo2": np.zeros((n_sim, horizon))
    }

    for sim in range(n_sim):
        X_sim = {}
        for mp in features:
            noise = np.random.choice(hw_residuals[mp], size=horizon, replace=True)
            X_sim[mp] = np.maximum(hw_forecasts[mp] + noise, 1.0)

        X_df = sm.add_constant(pd.DataFrame(X_sim))
        mc["Equipo1"][sim, :] = ols1.predict(X_df).values + np.random.normal(0, sigma1, horizon)
        mc["Equipo2"][sim, :] = ols2.predict(X_df).values + np.random.normal(0, sigma2, horizon)

    # ── Calcular percentiles ──
    log.info("  Calculando percentiles...")
    last_date = load_historico().index[-1]
    future_dates = pd.bdate_range(start=last_date + timedelta(days=1), periods=horizon)

    projections = pd.DataFrame({"date": future_dates})
    for eq in ["Equipo1", "Equipo2"]:
        projections[f"{eq}_p2.5"] = np.percentile(mc[eq], 2.5, axis=0)
        projections[f"{eq}_p10"] = np.percentile(mc[eq], 10, axis=0)
        projections[f"{eq}_p50"] = np.percentile(mc[eq], 50, axis=0)
        projections[f"{eq}_p90"] = np.percentile(mc[eq], 90, axis=0)
        projections[f"{eq}_p97.5"] = np.percentile(mc[eq], 97.5, axis=0)

    # Agregar proyección puntual de MPs
    for mp in features:
        name = mp.replace("Price_", "")
        projections[f"MP_{name}_point"] = hw_forecasts[mp]

    projections = projections.set_index("date")
    save_parquet(projections, CONFIG["PROCESSED_PATH"], "proyecciones_vigentes.parquet")

    # ── Escenarios determinísticos ──
    df = load_historico()
    daily_ret = df[features].pct_change().dropna()
    scenarios = {}
    for scen, q in [("optimista", 0.10), ("base", 0.50), ("pesimista", 0.90)]:
        X_scen = {}
        for mp in features:
            growth = daily_ret[mp].quantile(q)
            last = float(df[mp].iloc[-1])
            path = [last]
            for _ in range(horizon):
                path.append(path[-1] * (1 + growth))
            X_scen[mp] = path[1:]
        X_df = pd.DataFrame(X_scen)
        X_df.insert(0, "const", 1.0)
        scenarios[f"eq1_{scen}"] = round(float(ols1.predict(X_df).values[-1]), 2)
        scenarios[f"eq2_{scen}"] = round(float(ols2.predict(X_df).values[-1]), 2)

    # ── Resumen ──
    summary = {
        "generated_at": datetime.now().isoformat(),
        "horizon_days": horizon,
        "mc_simulations": n_sim,
        "eq1": {
            "point": round(float(projections["Equipo1_p50"].iloc[-1]), 2),
            "ic80": [round(float(projections["Equipo1_p10"].iloc[-1]), 2),
                     round(float(projections["Equipo1_p90"].iloc[-1]), 2)],
            "ic95": [round(float(projections["Equipo1_p2.5"].iloc[-1]), 2),
                     round(float(projections["Equipo1_p97.5"].iloc[-1]), 2)]
        },
        "eq2": {
            "point": round(float(projections["Equipo2_p50"].iloc[-1]), 2),
            "ic80": [round(float(projections["Equipo2_p10"].iloc[-1]), 2),
                     round(float(projections["Equipo2_p90"].iloc[-1]), 2)],
            "ic95": [round(float(projections["Equipo2_p2.5"].iloc[-1]), 2),
                     round(float(projections["Equipo2_p97.5"].iloc[-1]), 2)]
        },
        "scenarios": scenarios
    }
    save_json(summary, CONFIG["PROCESSED_PATH"], "proyeccion_summary.json")

    log.info(f"  Eq1: ${summary['eq1']['point']} [IC95: ${summary['eq1']['ic95'][0]}–${summary['eq1']['ic95'][1]}]")
    log.info(f"  Eq2: ${summary['eq2']['point']} [IC95: ${summary['eq2']['ic95'][0]}–${summary['eq2']['ic95'][1]}]")

    return {"status": "ok", "summary": summary}


# ═══════════════════════════════════════════════════
# STEP 6: ACTUALIZAR KNOWLEDGE BASE DEL AGENTE
# AWS: Lambda actualizar_kb → S3 artifacts/knowledge_base/
# ═══════════════════════════════════════════════════
def step_6_actualizar_knowledge_base():
    """
    Regenera la base de conocimiento que alimenta al agente de IA (Fase 4).
    Consolida resultados de todas las fases en un JSON que el agente consulta.

    AWS equivalente:
        Lambda actualizar_kb → S3 artifacts/knowledge_base/kb.json
    """
    log.info("=" * 60)
    log.info("STEP 6: Actualizar knowledge base del agente")
    log.info("=" * 60)

    # Cargar metadata del modelo
    model_meta = json.load(
        open(os.path.join(CONFIG["ARTIFACTS_PATH"], "model_metadata.json"))
    )

    # Cargar proyecciones
    proj_summary = json.load(
        open(os.path.join(CONFIG["PROCESSED_PATH"], "proyeccion_summary.json"))
    )

    # Cargar datos para sensibilidad
    df = load_historico()
    last_vals = df[CONFIG["FEATURES"]].iloc[-1]
    ols1 = load_artifact("ols_eq1.joblib")
    ols2 = load_artifact("ols_eq2.joblib")

    # Calcular sensibilidad
    sensitivity = {}
    for mp in CONFIG["FEATURES"]:
        name = mp.replace("Price_", "")
        sensitivity[name] = {}
        for pct in [10, 20, 50]:
            for eq_name, ols_m, eq_col in [("eq1", ols1, "Eq1"), ("eq2", ols2, "Eq2")]:
                base_x = np.array([1.0] + last_vals.tolist())
                base_p = ols_m.predict(base_x.reshape(1, -1))[0]
                new_vals = last_vals.copy()
                new_vals[mp] = last_vals[mp] * (1 + pct / 100)
                new_x = np.array([1.0] + new_vals.tolist())
                new_p = ols_m.predict(new_x.reshape(1, -1))[0]
                delta_pct = (new_p - base_p) / base_p * 100
                sensitivity[name][f"{eq_col}_pct{pct}"] = round(float(delta_pct), 2)

    # Construir KB
    kb = {
        "updated_at": datetime.now().isoformat(),
        "phase1": {
            "n_obs": len(df),
            "range": f"{df.index[0].date()} → {df.index[-1].date()}",
            "variables": {
                "Y": {"corr_eq1": 0.9966, "role": "Driver principal Equipo 1"},
                "Z": {"corr_eq2": 0.9827, "role": "Driver principal Equipo 2"},
                "X": {"corr_eq1": 0.5234, "role": "Complementaria"}
            }
        },
        "phase2": {
            "model": "OLS Multivariado",
            "eq1": model_meta["eq1_coefs"],
            "eq2": model_meta["eq2_coefs"],
            "r2_eq1": model_meta["eq1_r2_adj"],
            "r2_eq2": model_meta["eq2_r2_adj"]
        },
        "phase3": {
            "projections": proj_summary,
            "sensitivity": sensitivity,
            "last_prices": {mp.replace("Price_", ""): round(float(last_vals[mp]), 2)
                           for mp in CONFIG["FEATURES"]}
        }
    }

    save_json(kb, CONFIG["KB_PATH"], "kb.json")
    log.info(f"  Knowledge base actualizada ({len(json.dumps(kb))} bytes)")

    return {"status": "ok"}


# ═══════════════════════════════════════════════════
# ORQUESTADOR (en AWS: Step Functions)
# ═══════════════════════════════════════════════════
def run_pipeline(force_retrain=False):
    """
    Ejecuta el pipeline completo en secuencia.
    En AWS esto lo maneja Step Functions con transiciones condicionales.
    """
    log.info("🚀 INICIO DEL PIPELINE")
    log.info(f"   Timestamp: {datetime.now().isoformat()}")
    log.info("")

    results = {}

    # Step 1: Ingestar
    results["step1"] = step_1_ingestar_materias_primas()

    # Step 2: Consolidar
    results["step2"] = step_2_consolidar_datos()

    # Step 3: Verificar drift
    results["step3"] = step_3_verificar_drift()
    needs_retrain = results["step3"]["drift"] or force_retrain

    if needs_retrain:
        log.info("")
        log.info("  → Drift detectado o reentrenamiento forzado. Continuando pipeline...")
        log.info("")

        # Step 4: Reentrenar
        results["step4"] = step_4_reentrenar_modelo()

        # Step 5: Proyectar
        results["step5"] = step_5_generar_proyeccion()

        # Step 6: Actualizar KB
        results["step6"] = step_6_actualizar_knowledge_base()
    else:
        log.info("")
        log.info("  → Sin drift. Pipeline terminado (no es necesario reentrenar).")
        log.info("")
        results["step4"] = {"status": "skipped"}
        results["step5"] = {"status": "skipped"}
        results["step6"] = {"status": "skipped"}

    # Guardar log de ejecución
    results["completed_at"] = datetime.now().isoformat()
    results["retrained"] = needs_retrain
    save_json(results, CONFIG["ARTIFACTS_PATH"], "pipeline_last_run.json")

    log.info("✅ PIPELINE COMPLETADO")
    return results


def show_status():
    """Muestra el estado actual del sistema."""
    print("=" * 60)
    print("  ESTADO DEL SISTEMA")
    print("=" * 60)

    # Modelo
    try:
        meta = json.load(open(os.path.join(CONFIG["ARTIFACTS_PATH"], "model_metadata.json")))
        print(f"\n  Modelo vigente:")
        print(f"    Entrenado: {meta['trained_at']}")
        print(f"    N obs:     {meta['n_observations']}")
        print(f"    Eq1 R²:    {meta['eq1_r2_adj']}")
        print(f"    Eq2 R²:    {meta['eq2_r2_adj']}")
    except FileNotFoundError:
        print("\n  ⚠️ No hay modelo entrenado. Ejecutar: python pipeline_costos.py --run-all")

    # Proyección
    try:
        proj = json.load(open(os.path.join(CONFIG["PROCESSED_PATH"], "proyeccion_summary.json")))
        print(f"\n  Proyección vigente:")
        print(f"    Generada:  {proj['generated_at']}")
        print(f"    Eq1:       ${proj['eq1']['point']} [IC95: ${proj['eq1']['ic95'][0]}–${proj['eq1']['ic95'][1]}]")
        print(f"    Eq2:       ${proj['eq2']['point']} [IC95: ${proj['eq2']['ic95'][0]}–${proj['eq2']['ic95'][1]}]")
    except FileNotFoundError:
        print("\n  ⚠️ No hay proyección generada.")

    # Última ejecución
    try:
        run = json.load(open(os.path.join(CONFIG["ARTIFACTS_PATH"], "pipeline_last_run.json")))
        print(f"\n  Última ejecución:")
        print(f"    Fecha:     {run['completed_at']}")
        print(f"    Reentrenó: {'Sí' if run['retrained'] else 'No'}")
    except FileNotFoundError:
        print("\n  ⚠️ Pipeline nunca ejecutado.")

    print("")


# ═══════════════════════════════════════════════════
# CLI
# ═══════════════════════════════════════════════════
if __name__ == "__main__":
    parser = argparse.ArgumentParser(
        description="Pipeline de Costos Operativos — Alineado con Arquitectura AWS"
    )
    parser.add_argument("--run-all", action="store_true",
                        help="Ejecutar pipeline completo")
    parser.add_argument("--force-retrain", action="store_true",
                        help="Forzar reentrenamiento (ignora drift check)")
    parser.add_argument("--step", type=int, choices=[1, 2, 3, 4, 5, 6],
                        help="Ejecutar un paso específico")
    parser.add_argument("--status", action="store_true",
                        help="Mostrar estado actual del sistema")

    args = parser.parse_args()
    ensure_dirs()

    if args.status:
        show_status()
    elif args.run_all or args.force_retrain:
        run_pipeline(force_retrain=args.force_retrain)
    elif args.step:
        steps = {
            1: step_1_ingestar_materias_primas,
            2: step_2_consolidar_datos,
            3: step_3_verificar_drift,
            4: step_4_reentrenar_modelo,
            5: step_5_generar_proyeccion,
            6: step_6_actualizar_knowledge_base,
        }
        steps[args.step]()
    else:
        parser.print_help()
