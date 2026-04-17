# Fase 4 — Agente de IA Conversacional

## Descripción

Agente de IA que permite hacer preguntas interactivas sobre el análisis de costos operativos de un proyecto de construcción. Combina un modelo OLS con herramientas de consulta en tiempo real.

## Requisitos previos

1. **Python 3.9+** instalado
2. **API Key de Anthropic** — obtener en [console.anthropic.com](https://console.anthropic.com)

## Instalación (3 pasos)

```bash
# 1. Crear carpeta del proyecto
mkdir agente_costos && cd agente_costos

# 2. Instalar dependencias
pip install streamlit anthropic

# 3. Copiar el archivo agente_costos.py a esta carpeta
```

## Ejecución

```bash
streamlit run agente_costos.py
```

Se abrirá el navegador en `http://localhost:8501`. Ingresa tu API Key en la barra lateral.

## Herramientas del agente

| Herramienta | Qué hace | Ejemplo de pregunta |
|:---|:---|:---|
| `consultar_proyeccion` | Pronósticos, IC 80%/95%, escenarios | "¿Cuánto costará el Equipo 2 en 6 meses?" |
| `analizar_sensibilidad` | Impacto de cambios en MPs | "¿Qué pasa si Y sube 20%?" |
| `consultar_modelo` | Ecuaciones, R², variables, elasticidades | "¿Qué modelo se seleccionó?" |
| `buscar_contexto_mercado` | Info externa de mercado | "¿Las proyecciones son realistas?" |

## Preguntas de ejemplo

**Sobre resultados:**
- ¿Cuáles materias primas afectan más al Equipo 1?
- ¿Cuál es el R² del modelo?
- ¿Por qué se eligió OLS sobre Random Forest?

**Sobre proyecciones:**
- ¿Cuánto costará el Equipo 2 en 6 meses?
- Dame el escenario pesimista para ambos equipos
- ¿Hasta cuándo son confiables las proyecciones?

**Sobre sensibilidad:**
- ¿Qué pasa si Y sube 15%?
- ¿Cuál es el peor caso razonable para el Equipo 1?

**Fuera de alcance (el agente lo reconoce):**
- ¿Cuántos trabajadores necesito?
- ¿Qué proveedor me recomiendas?

## Arquitectura

```
Usuario → Streamlit Chat UI → API Anthropic (Claude)
                                    ↓
                              ¿Necesita herramienta?
                              /                    \
                           Sí                      No
                            ↓                       ↓
                     Ejecutar tool            Responder directo
                     (Python local)
                            ↓
                     Devolver resultado
                     al modelo → Síntesis
```

## Datos embebidos

El agente tiene los resultados de las 3 fases integrados directamente en el código:

- **Fase 1:** Variables relevantes, correlaciones, tests de estacionariedad
- **Fase 2:** Modelo OLS, coeficientes, R², elasticidades, modelos descartados
- **Fase 3:** Proyecciones 6 meses, intervalos Monte Carlo, escenarios, sensibilidad

## Limitaciones

- La herramienta de mercado requiere integración con API externa (Yahoo Finance, etc.)
- El modelo asume que la relación histórica MP→Equipo se mantiene
- Proyecciones confiables hasta 6 meses; más allá, recalibrar
- Requiere conexión a internet para la API de Anthropic
