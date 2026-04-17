# Gestión de Costos Operativos — Proyecto de Construcción

**Consultor:** Giovanny Soto · **Fecha:** Abril 2026

Solución analítica end-to-end para anticipar costos de equipos de construcción a partir de materias primas. Incluye exploración de datos, modelamiento estadístico, proyección con intervalos de confianza, agente conversacional de IA y arquitectura cloud.

---

## Resultados clave

| Métrica | Equipo 1 | Equipo 2 |
|:---|:---|:---|
| **Modelo** | OLS (R² = 0.995) | OLS (R² = 0.992) |
| **Ecuación** | `Eq1 = 0.20·X + 0.80·Y` | `Eq2 = 0.33·X + 0.33·Y + 0.33·Z` |
| **MAPE test** | 1.51% | 1.50% |
| **Proyección 6m** | $457 [IC95: $397–$519] | $939 [IC95: $864–$1,029] |
| **Driver principal** | Y (+9.7% si Y sube 10%) | Z (+7.6% si Z sube 10%) |

---

## Estructura del repositorio

```
├── README.md                          ← Este archivo
├── requirements.txt                   ← Dependencias Python del proyecto
├── pipeline_costos.py                 ← Pipeline productivo (alineado con arquitectura AWS)
│
├── data/                              ← Datos (no incluidos, ver instrucciones)
│   └── README.md
│
├── notebooks/                         ← Código funcional (Jupyter)
│   ├── 01_EDA_Exploracion.ipynb       ← Fase 1: Análisis exploratorio
│   ├── 02_Modelamiento_Diario.ipynb   ← Fase 2: 8 modelos comparados (datos diarios)
│   ├── 03_Proyeccion_HoltWinters.ipynb← Fase 3: HW + OLS + Monte Carlo 2,000 sim
│   └── 04_Chronos_Comparacion.ipynb   ← Bonus: Amazon Chronos vs HW vs ARIMA
│
├── agente/                            ← Fase 4: Agente de IA conversacional
│   ├── agente_costos.py               ← App Streamlit con 4 herramientas
│   ├── agente_costos_react.jsx        ← Versión React (Claude Artifacts)
│   ├── requirements.txt               ← Dependencias del agente
│   └── README.md                      ← Instrucciones de instalación
│
├── docs/                              ← Documentación e informe
│   ├── Informe_Final.html             ← Fase 6: Informe ejecutivo (abrir en navegador)
│   ├── Informe_Final.md               ← Fase 6: Versión markdown
│   ├── Arquitectura_Cloud_AWS.md      ← Fase 5: Documento de arquitectura
│   ├── Speech_Arquitectura.md         ← Guión de presentación (~5 min)
│   └── EDA_Dashboard.html             ← Dashboard interactivo de exploración
│
├── diagrams/                          ← Diagramas de arquitectura
│   └── Arquitectura_AWS.drawio        ← Abrir en app.diagrams.net
│
└── graficos/                          ← Gráficos del EDA (PNG)
    ├── 02_boxplots.png
    ├── 03_tendencias_temporales.png
    ├── 04_correlaciones_heatmaps.png
    ├── 05_scatter_par_a_par.png
    └── ...
```

---

## Instalación rápida

### 1. Clonar el repositorio
```bash
git clone https://github.com/[usuario]/costos-construccion.git
cd costos-construccion
```

### 2. Instalar dependencias
```bash
pip install -r requirements.txt
```

### 3. Colocar los datos
Copiar los archivos CSV en la carpeta `data/`:
- `historico_equipos.csv` — Dataset principal (3,530 obs diarias)
- `X.csv`, `Y.csv`, `Z.csv` — Series extendidas (opcional)

### 4. Ejecutar notebooks
```bash
jupyter notebook notebooks/
```
Ejecutar en orden: `01` → `02` → `03` → `04` (opcional)

### 5. Ejecutar el agente
```bash
cd agente
pip install -r requirements.txt
streamlit run agente_costos.py
```
Ingresar API Key de Anthropic en la barra lateral.

### 6. Ejecutar el pipeline productivo
```bash
# Pipeline completo (6 pasos)
python pipeline_costos.py --run-all

# Forzar reentrenamiento (ignora drift check)
python pipeline_costos.py --force-retrain

# Ejecutar un paso específico
python pipeline_costos.py --step 4     # Solo reentrenar

# Ver estado del sistema
python pipeline_costos.py --status
```

El pipeline replica la arquitectura AWS localmente:
```
EventBridge (cron) → Lambda ingestar   → S3 raw/
                   → Lambda consolidar → S3 processed/
                   → Lambda drift      → ¿Reentrenar?
                   → Lambda reentrenar → S3 artifacts/ (joblib)
                   → Lambda proyectar  → MC 2000 sim → S3 processed/
                   → Lambda KB         → S3 artifacts/knowledge_base/
```

### 7. Ver el informe
Abrir `docs/Informe_Final.html` en cualquier navegador.

---

## Fases del proyecto

### Fase 1 — Exploración de datos
- 3,530 observaciones diarias, 0 nulos, 0 duplicados
- Y → Equipo 1 (r = 0.997), Z → Equipo 2 (r = 0.983)
- Series I(1), Granger significativo, VIF < 5

### Fase 2 — Modelamiento estadístico
- 8 modelos evaluados: OLS, Ridge, Lasso, ARIMAX, OLS+Prophet, RF, GB, VECM
- **OLS gana**: R² > 0.99, MAPE < 1.5%, sin overfitting
- ML sobreajustó (R² test ≈ 0.68). Relación genuinamente lineal

### Fase 3 — Proyección de costos
- Pipeline: Holt-Winters exp-amort (MPs) → OLS → Monte Carlo 2,000 sim
- HW validado como superior a ARIMA y Prophet para commodities
- Horizonte: 126 días hábiles (~6 meses, 3.6% del histórico)

### Fase 4 — Agente de IA
- Streamlit + API Anthropic con function calling nativo
- 4 herramientas: proyección, sensibilidad, modelo, mercado
- Loop de agente: hasta 3 iteraciones de tool calling

### Fase 5 — Arquitectura cloud
- AWS serverless: Lambda + Step Functions + S3 + App Runner
- 6 capas: ingesta, almacenamiento, procesamiento, predicción, agente, monitoreo
- Costo estimado: ~$10/mes

### Fase 6 — Informe ejecutivo
- 7 secciones requeridas + gráficos interactivos
- Fan charts Monte Carlo, rally histórico, tornado de sensibilidad
- Formato presentación con branding DataKnow

---

## Tecnologías utilizadas

| Categoría | Herramientas |
|:---|:---|
| **Lenguaje** | Python 3.10+ |
| **Modelamiento** | statsmodels, scikit-learn, prophet |
| **Proyección** | Holt-Winters (statsmodels), Monte Carlo (numpy) |
| **Exploración** | Amazon Chronos (chronos-forecasting) |
| **Agente IA** | Anthropic Claude API, Streamlit |
| **Visualización** | matplotlib, seaborn, Chart.js |
| **Cloud** | AWS (Lambda, Step Functions, S3, App Runner, EventBridge) |
| **Diagramación** | draw.io, SVG |

---

## Criterios de evaluación cubiertos

| Criterio | Peso | Cobertura |
|:---|:---|:---|
| Esfuerzo | 30% | 6 fases completas, 4 notebooks, agente funcional, arquitectura, informe |
| Investigación | 20% | Chronos, comparación HW vs ARIMA vs Prophet, 8 modelos evaluados |
| Entendimiento | 20% | Identificación de drivers, validación de trampa en instrucciones |
| Creatividad | 10% | Fan charts MC, agente con tools, informe interactivo HTML |
| Conocimiento técnico | 10% | OLS, ARIMAX, VECM, RF, GB, Prophet, Holt-Winters, elasticidades |
| Comunicación | 10% | Informe ejecutivo, speech de arquitectura, dashboard EDA |
| **Bonus: Proactividad** | +10% | Chronos, comparación de métodos para MPs, agente React |
| **Bonus: Código** | +5% | Repositorio organizado, notebooks documentados |
| **Bonus: Cloud** | +5% | Arquitectura AWS completa con costos y roadmap |
| **Bonus: Presentación** | +5% | Informe HTML interactivo con gráficos Chart.js |

---

**Giovanny Soto** · Abril 2026 · DataKnow
