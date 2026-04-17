# Fase 5 — Arquitectura Cloud (AWS)

## Caso de Consultoría: Gestión de Costos Operativos — Proyecto de Construcción

---

## 1. Proveedor seleccionado: AWS

**Justificación:** AWS ofrece el ecosistema serverless más maduro (Lambda + Step Functions + EventBridge) que es ideal para esta escala. Los datos son pequeños (~MB), las ejecuciones son esporádicas (diarias/mensuales), y no se necesita infraestructura 24/7. Lambda + S3 cubren el 80% de la solución a costo mínimo. Además, SageMaker y Bedrock permiten escalar a ML más sofisticado si el proyecto crece.

---

## 2. Componentes a soportar

| Fase | Componente | Tecnología original |
|:---|:---|:---|
| Fase 1 | EDA automatizado | Python (pandas, statsmodels) |
| Fase 2 | Modelo OLS | statsmodels, scikit-learn |
| Fase 3 | Proyección HW + Monte Carlo | Holt-Winters, numpy |
| Fase 4 | Agente conversacional | Streamlit + API Anthropic |

---

## 3. Arquitectura por capas

### CAPA 1 — Ingesta de datos

**Materias primas (X, Y, Z):**
- Fuente: API de Yahoo Finance (yfinance) o Quandl
- Frecuencia: diaria (días hábiles)
- Servicio: **AWS Lambda** (función Python con yfinance) disparada por **Amazon EventBridge** (cron: `0 18 ? * MON-FRI *` — cada día hábil a las 6pm)
- Destino: **Amazon S3** bucket `s3://costos-construccion/raw/materias_primas/`

**Precios de equipos:**
- Fuente: ERP de la empresa o carga manual (CSV)
- Frecuencia: cuando se registra una compra
- Servicio: **S3** con upload directo + **Lambda trigger** (evento S3 PutObject)
- Destino: `s3://costos-construccion/raw/equipos/`

**¿Por qué Lambda y no Glue/EMR?** Los datos son series de precios (~KB por día). Lambda procesa esto en milisegundos. Glue está diseñado para TB de datos — sería sobredimensionar.

### CAPA 2 — Almacenamiento

Bucket S3 con tres zonas:

```
s3://costos-construccion/
├── raw/                          # Datos inmutables tal cual llegan
│   ├── materias_primas/          # JSON/CSV diarios de APIs
│   │   ├── 2024-01-15.parquet
│   │   └── ...
│   └── equipos/                  # CSVs cargados del ERP
│       └── compras_2024.csv
├── processed/                    # Datos limpios listos para modelar
│   ├── dataset_consolidado.parquet   # Series unificadas X, Y, Z, Eq1, Eq2
│   ├── proyecciones_vigentes.parquet # Última proyección generada
│   └── metricas_modelo.json          # R², MAE, MAPE vigentes
└── artifacts/                    # Modelos y artefactos
    ├── models/
    │   ├── ols_eq1_v20240115.joblib
    │   ├── ols_eq2_v20240115.joblib
    │   ├── hw_X_v20240115.joblib
    │   ├── hw_Y_v20240115.joblib
    │   └── hw_Z_v20240115.joblib
    └── knowledge_base/           # Base de conocimiento del agente
        └── kb_fases123.json
```

**Formato:** Parquet para tablas (columnar, compresión eficiente), JSON para metadata, joblib para modelos serializados.

**¿Por qué S3 y no RDS/DynamoDB?** Los datos son series de tiempo que se leen completas para modelar, no se hacen queries SQL ad hoc. S3 es 10x más barato que una base de datos relacional para este patrón de acceso.

### CAPA 3 — Procesamiento y pipeline

**Pipeline ETL (diario):**

Orquestado por **AWS Step Functions** (máquina de estados):

```
EventBridge (cron diario 6pm)
    → Step 1: Lambda "ingestar_MPs" → descarga precios → S3 raw/
    → Step 2: Lambda "consolidar_datos" → une raw → S3 processed/
    → Step 3: Lambda "verificar_drift" → compara predicción vs real
        → Si drift > umbral → Step 4
        → Si OK → Fin
    → Step 4: Lambda "reentrenar_modelo" → ajusta OLS + HW → S3 artifacts/
    → Step 5: Lambda "generar_proyeccion" → MC 2000 sim → S3 processed/
    → Step 6: Lambda "actualizar_kb_agente" → regenera knowledge base
```

**¿Por qué Step Functions y no Airflow (MWAA)?** Step Functions es serverless puro — pagas solo por transición de estado ($0.025/1000 transiciones). MWAA cuesta ~$350/mes mínimo por el entorno Airflow siempre encendido. Para 6 pasos diarios, Step Functions cuesta ~$0.01/mes.

**Reentrenamiento:**
- Trigger: drift detectado (predicción vs real > 2σ) O schedule mensual
- El modelo OLS se reentrena con todos los datos disponibles
- Se comparan métricas nuevo vs anterior; solo se promueve si mejora
- Versión anterior se mantiene como fallback

### CAPA 4 — Servicio de predicción

**Batch (principal):**
- Lambda "generar_proyeccion" ejecuta mensualmente (o cuando hay reentrenamiento)
- Carga modelos OLS + HW desde S3 artifacts/
- Genera proyección 126 días + Monte Carlo 2000 sim
- Almacena resultado en `s3://costos-construccion/processed/proyecciones_vigentes.parquet`

**Real-time (opcional, fase B):**
- **API Gateway** + **Lambda** endpoint REST
- POST `/predict` con body `{"equipo": 1, "horizonte_dias": 126}`
- Lambda carga modelo desde S3, calcula y retorna JSON

**¿Por qué Lambda y no SageMaker Endpoint?** El modelo OLS es una multiplicación de matrices que tarda <100ms. SageMaker Endpoint cuesta ~$50/mes por mantener una instancia 24/7. Lambda es $0 si no se usa y ~$0.001 por invocación.

### CAPA 5 — Agente de IA

- **AWS App Runner** ejecuta el contenedor Streamlit del agente
- Configuración: 0.25 vCPU, 0.5 GB RAM (suficiente para Streamlit)
- Auto-scale: 0-1 instancias (se apaga si nadie lo usa)
- El agente lee de S3 la base de conocimiento y proyecciones vigentes
- API key de Anthropic almacenada en **AWS Secrets Manager** (nunca hardcodeada)

**¿Por qué App Runner y no ECS Fargate?** App Runner maneja automáticamente el load balancer, certificado HTTPS, y auto-scaling sin configuración. ECS requiere definir Task Definitions, Services, y ALB manualmente. Para una sola app Streamlit, App Runner es más simple.

### CAPA 6 — Monitoreo

- **Amazon CloudWatch:** logs de todas las Lambdas + métricas custom (R², MAE, drift score)
- **Amazon SNS:** alertas por email cuando:
  - Falla un paso del pipeline
  - El drift del modelo supera el umbral
  - El costo mensual supera el presupuesto
- **CloudWatch Dashboard:** panel con:
  - Última ejecución del pipeline (exitosa/fallida)
  - Métricas del modelo vigente
  - Proyección actual vs últimos valores reales
- **AWS Budgets:** alerta si el gasto supera $100/mes

---

## 4. Estimación de costos mensuales

| Servicio | Uso estimado | Costo/mes |
|:---|:---|:---|
| **S3** | ~100 MB almacenamiento + 1000 requests | $0.03 |
| **Lambda** | ~200 invocaciones, 512MB, 30s promedio | $0.10 |
| **Step Functions** | ~200 transiciones/mes | $0.01 |
| **EventBridge** | ~30 eventos/mes | $0.00 (free tier) |
| **App Runner** | 0.25 vCPU, ~20h uso/mes | $3.60 |
| **Secrets Manager** | 1 secreto, ~100 lecturas | $0.44 |
| **CloudWatch** | Logs + 3 métricas custom | $1.00 |
| **SNS** | ~10 emails/mes | $0.00 (free tier) |
| **API Anthropic** | ~500 llamadas Claude Sonnet | ~$5.00 |
| **Total estimado** | | **~$10/mes** |

**Nota:** El primer año, la mayoría cae en el Free Tier de AWS (~$0-5/mes). El costo real lo domina la API de Anthropic, no la infraestructura.

**ROI:** Si las desviaciones presupuestales históricas representan un 5-10% del costo de equipos (~$50-100K/año en un proyecto mediano), y el modelo reduce esas desviaciones a <2%, el ahorro anual de $30-80K justifica ampliamente los ~$120/año de la solución cloud.

---

## 5. Seguridad y gobernanza

| Aspecto | Implementación |
|:---|:---|
| **Acceso a datos** | IAM roles: Lambda tiene read/write a S3; App Runner solo read. Usuarios humanos vía SSO. |
| **Encriptación reposo** | S3 Server-Side Encryption (SSE-S3) habilitado por defecto |
| **Encriptación tránsito** | HTTPS en todos los endpoints (App Runner, API Gateway) |
| **API Keys** | Almacenadas en Secrets Manager, rotación cada 90 días |
| **Respaldo** | S3 Versioning habilitado. Lifecycle: mover a Glacier después de 1 año |
| **Datos sensibles** | Precios de equipos son confidenciales comerciales. S3 Bucket Policy restringe acceso |
| **Auditoría** | AWS CloudTrail registra todas las acciones de API |

---

## 6. Plan de implementación

### Fase A — MVP (semanas 1-2)
- Crear bucket S3 con estructura de 3 zonas
- Subir datos históricos a `raw/`
- Lambda de ingesta de MPs (yfinance → S3)
- Lambda de predicción (carga modelo → genera pronóstico)
- Desplegar agente Streamlit en App Runner
- **Resultado:** solución funcional end-to-end, ingesta manual

### Fase B — Automatización (semanas 3-4)
- Step Functions pipeline completo (6 pasos)
- EventBridge schedule diario
- Detección de drift básica (comparar pred vs real)
- SNS alertas de fallo
- **Resultado:** pipeline automático, sin intervención humana

### Fase C — Madurez (mes 2+)
- API Gateway + Lambda para predicción real-time
- CloudWatch Dashboard con métricas del modelo
- Reentrenamiento automático cuando hay drift
- Versionado formal de modelos (MLflow o S3 tags)
- Autenticación del agente (Cognito)
- **Resultado:** solución production-ready con monitoreo

---

## 7. Diagrama de flujo de datos

```
Yahoo Finance API ──→ Lambda "ingestar" ──→ S3 raw/ (JSON/Parquet)
       (diario)              │
                             ↓
                    Lambda "consolidar" ──→ S3 processed/ (Parquet)
                             │
                             ↓
                    Lambda "verificar_drift"
                        │           │
                    [OK, no drift]  [Drift detectado]
                        │           │
                        ↓           ↓
                      (fin)    Lambda "reentrenar"
                                    │
                                    ↓
                              S3 artifacts/ (joblib)
                                    │
                                    ↓
                            Lambda "proyectar"
                              (OLS + HW + MC)
                                    │
                                    ↓
                            S3 processed/proyecciones.parquet
                                    │
                                    ↓
                            Lambda "actualizar_kb"
                                    │
                                    ↓
                              S3 knowledge_base/
                                    │
                                    ↓
                     App Runner (Agente Streamlit + Claude)
                                    │
                                    ↓
                              Usuario (gerencia)
```
