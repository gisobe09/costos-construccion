"""
Fase 4 — Agente de IA Conversacional
Caso de Consultoría: Gestión de Costos Operativos

Ejecutar: streamlit run agente_costos.py
"""
import streamlit as st
import json
from anthropic import Anthropic

# ═══════════════════════════════════════════════════
# CONFIGURACIÓN
# ═══════════════════════════════════════════════════
st.set_page_config(page_title="Agente de Costos", page_icon="📊", layout="centered")

# ═══════════════════════════════════════════════════
# BASE DE CONOCIMIENTO — Fases 1-3
# ═══════════════════════════════════════════════════
KB = {
    "phase1": {
        "n_obs": 3530, "freq": "diaria", "range": "Ene 2010 – Ago 2023",
        "variables": {
            "Y": {"corr_eq1": 0.9966, "corr_eq2": 0.9127, "role": "Driver principal Equipo 1"},
            "Z": {"corr_eq1": 0.8440, "corr_eq2": 0.9827, "role": "Driver principal Equipo 2"},
            "X": {"corr_eq1": 0.5234, "corr_eq2": 0.5303, "role": "Variable complementaria"}
        },
        "stationarity": "Todas las series son I(1)",
        "granger": "Las 3 MPs causan-Granger a ambos equipos"
    },
    "phase2": {
        "model": "OLS Multivariado",
        "eq1": {"equation": "Eq1 = -0.08 + 0.199·X + 0.800·Y + 0.000·Z",
                "r2_adj": 0.9947, "r2_test": 0.9913, "mae": 8.87, "mape": 1.51,
                "coefs": {"const": -0.08, "X": 0.199, "Y": 0.800, "Z": 0.000}},
        "eq2": {"equation": "Eq2 = 1.23 + 0.333·X + 0.336·Y + 0.332·Z",
                "r2_adj": 0.9915, "r2_test": 0.9853, "mae": 16.55, "mape": 1.50,
                "coefs": {"const": 1.23, "X": 0.333, "Y": 0.336, "Z": 0.332}},
        "elasticities": {
            "eq1": {"X": 0.033, "Y": 0.971, "Z": -0.005},
            "eq2": {"X": 0.028, "Y": 0.205, "Z": 0.760}
        },
        "alternatives": "OLS, Ridge, Lasso, ARIMAX, OLS+Prophet, Random Forest, Gradient Boosting, VECM",
        "why_ols": "Relación genuinamente lineal (R²>0.99). ML sobreajustó. VECM divergió."
    },
    "phase3": {
        "horizon": "126 días hábiles (~6 meses)",
        "mp_method": "Holt-Winters exponencial amortiguado",
        "mc_simulations": 2000,
        "last_prices": {"X": 85.10, "Y": 556.30, "Z": 2133.02, "Eq1": 461.04, "Eq2": 924.35},
        "projections": {
            "eq1": {"point": 457, "ic80": [432, 492], "ic95": [397, 519]},
            "eq2": {"point": 939, "ic80": [900, 982], "ic95": [864, 1029]}
        },
        "scenarios": {
            "eq1": {"optimista": 384, "base": 447, "pesimista": 548},
            "eq2": {"optimista": 777, "base": 908, "pesimista": 1116}
        },
        "recalibration": "Cada 3 meses o si alguna MP se mueve > 2σ"
    }
}

# ═══════════════════════════════════════════════════
# HERRAMIENTAS DEL AGENTE
# ═══════════════════════════════════════════════════
TOOLS = [
    {
        "name": "consultar_proyeccion",
        "description": "Consulta proyecciones de costos de equipos. Usa cuando pregunten sobre costos futuros, intervalos de confianza o escenarios.",
        "input_schema": {
            "type": "object",
            "properties": {
                "equipo": {"type": "string", "enum": ["1", "2", "ambos"],
                           "description": "Equipo a consultar"},
                "tipo": {"type": "string", "enum": ["puntual", "intervalos", "escenarios", "todo"],
                         "description": "Tipo de información"}
            },
            "required": ["equipo"]
        }
    },
    {
        "name": "analizar_sensibilidad",
        "description": "Calcula el impacto en equipos si una materia prima cambia. Usa cuando pregunten 'qué pasa si X sube/baja N%'.",
        "input_schema": {
            "type": "object",
            "properties": {
                "materia_prima": {"type": "string", "enum": ["X", "Y", "Z"],
                                  "description": "Materia prima a variar"},
                "variacion_pct": {"type": "number",
                                  "description": "Variación porcentual (ej: 15 para +15%)"}
            },
            "required": ["materia_prima", "variacion_pct"]
        }
    },
    {
        "name": "consultar_modelo",
        "description": "Información sobre el modelo estadístico: variables, R², coeficientes, elasticidades, alternativas evaluadas.",
        "input_schema": {
            "type": "object",
            "properties": {
                "aspecto": {"type": "string",
                            "enum": ["ecuacion", "metricas", "variables", "elasticidades", "alternativas", "diagnostico"],
                            "description": "Aspecto del modelo a consultar"}
            },
            "required": ["aspecto"]
        }
    },
    {
        "name": "buscar_contexto_mercado",
        "description": "Busca información sobre mercados de commodities, tendencias y factores externos.",
        "input_schema": {
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "Tema de búsqueda"}
            },
            "required": ["query"]
        }
    }
]

def execute_tool(name: str, tool_input: dict) -> str:
    """Ejecuta una herramienta y devuelve el resultado como texto."""

    if name == "consultar_proyeccion":
        p = KB["phase3"]
        result = f"**Horizonte:** {p['horizon']}\n**Método MPs:** {p['mp_method']}\n**Simulaciones MC:** {p['mc_simulations']}\n\n"
        eqs = ["1", "2"] if tool_input.get("equipo") == "ambos" else [tool_input.get("equipo", "1")]
        for eq in eqs:
            k = f"eq{eq}"
            proj = p["projections"][k]
            scen = p["scenarios"][k]
            result += f"**Equipo {eq}:**\n"
            result += f"- Pronóstico puntual (mediana MC): ${proj['point']}\n"
            result += f"- IC 80%: [${proj['ic80'][0]}, ${proj['ic80'][1]}]\n"
            result += f"- IC 95%: [${proj['ic95'][0]}, ${proj['ic95'][1]}]\n"
            result += f"- Escenario optimista: ${scen['optimista']}\n"
            result += f"- Escenario base: ${scen['base']}\n"
            result += f"- Escenario pesimista: ${scen['pesimista']}\n\n"
        return result

    elif name == "analizar_sensibilidad":
        mp = tool_input["materia_prima"]
        pct = tool_input["variacion_pct"]
        lp = KB["phase3"]["last_prices"]
        new_val = lp[mp] * (1 + pct / 100)
        result = f"**Sensibilidad: {mp} {'+' if pct > 0 else ''}{pct}%**\n"
        result += f"Valor actual: ${lp[mp]:.2f} → Nuevo: ${new_val:.2f}\n\n"
        for eq in ["eq1", "eq2"]:
            coefs = KB["phase2"][eq]["coefs"]
            base = lp["Eq1" if eq == "eq1" else "Eq2"]
            delta = coefs[mp] * lp[mp] * (pct / 100)
            result += f"**Equipo {eq[-1]}:** ${base:.2f} → ${base + delta:.2f} ({'+' if delta >= 0 else ''}{delta / base * 100:.2f}%)\n"
        return result

    elif name == "consultar_modelo":
        m = KB["phase2"]
        aspect = tool_input["aspecto"]
        if aspect == "ecuacion":
            return f"**Modelo: {m['model']}**\nEq1: {m['eq1']['equation']}\nEq2: {m['eq2']['equation']}"
        elif aspect == "metricas":
            return (f"**Equipo 1:** R²_adj={m['eq1']['r2_adj']}, R²_test={m['eq1']['r2_test']}, MAE={m['eq1']['mae']}, MAPE={m['eq1']['mape']}%\n"
                    f"**Equipo 2:** R²_adj={m['eq2']['r2_adj']}, R²_test={m['eq2']['r2_test']}, MAE={m['eq2']['mae']}, MAPE={m['eq2']['mape']}%")
        elif aspect == "variables":
            v = "**Variables:**\n"
            for k, val in KB["phase1"]["variables"].items():
                v += f"- **{k}**: r(Eq1)={val['corr_eq1']}, r(Eq2)={val['corr_eq2']} — {val['role']}\n"
            return v
        elif aspect == "elasticidades":
            e = m["elasticities"]
            return (f"Si X sube 10%: Eq1 +{e['eq1']['X']*10:.1f}%, Eq2 +{e['eq2']['X']*10:.1f}%\n"
                    f"Si Y sube 10%: Eq1 +{e['eq1']['Y']*10:.1f}%, Eq2 +{e['eq2']['Y']*10:.1f}%\n"
                    f"Si Z sube 10%: Eq1 {e['eq1']['Z']*10:.1f}% (n.s.), Eq2 +{e['eq2']['Z']*10:.1f}%")
        elif aspect == "alternativas":
            return f"**Modelos evaluados:** {m['alternatives']}\n**¿Por qué OLS?** {m['why_ols']}"
        elif aspect == "diagnostico":
            return "DW~1.96 (OK), JB p<0.05 (no normal — típico datos diarios), BP p<0.05 (heterocedástico), VIF<5 (OK)"
        return "Aspecto no reconocido."

    elif name == "buscar_contexto_mercado":
        return f'[Búsqueda: "{tool_input["query"]}"]\nEsta herramienta requiere API externa. El agente responderá con conocimiento base.'

    return "Herramienta no reconocida."


SYSTEM_PROMPT = """Eres un asistente analítico especializado en costos de construcción.
Tienes acceso a resultados de un análisis de 3 fases (EDA, Modelamiento, Proyección).

DATOS CLAVE:
- 3,530 obs diarias (2010-2023). Modelo: OLS (R²>0.99).
- Eq1 = -0.08 + 0.199·X + 0.800·Y (Y domina 80%)
- Eq2 = 1.23 + 0.333·X + 0.336·Y + 0.332·Z (distribución equilibrada)
- Proyección 6m: Eq1 ~$457 [IC95: $397-$519], Eq2 ~$939 [IC95: $864-$1029]
- MPs proyectadas con Holt-Winters exp-amortiguado + Monte Carlo (2000 sim)

INSTRUCCIONES:
- Usa herramientas para datos precisos. Siempre incluye intervalos de confianza.
- Responde en español, lenguaje accesible para gerencia.
- Si algo está fuera del alcance del análisis, dilo claramente."""


# ═══════════════════════════════════════════════════
# INTERFAZ STREAMLIT
# ═══════════════════════════════════════════════════

# Sidebar
with st.sidebar:
    st.title("⚙️ Configuración")
    api_key = st.text_input("API Key de Anthropic", type="password",
                            help="Obtener en console.anthropic.com")

    st.divider()
    st.subheader("📋 Herramientas del agente")
    st.markdown("""
    - **consultar_proyeccion** — Pronósticos, IC, escenarios
    - **analizar_sensibilidad** — Impacto de cambios en MPs
    - **consultar_modelo** — Ecuaciones, R², variables
    - **buscar_contexto_mercado** — Info externa
    """)

    st.divider()
    st.subheader("💡 Preguntas sugeridas")
    suggestions = [
        "¿Cuáles MPs afectan más al Equipo 1?",
        "¿Cuánto costará el Equipo 2 en 6 meses?",
        "¿Qué pasa si Y sube 20%?",
        "Escenario pesimista para ambos equipos",
        "¿Qué modelo se seleccionó y por qué?",
        "¿Cuál es el peor caso para Equipo 1?",
    ]
    for s in suggestions:
        if st.button(s, key=s, use_container_width=True):
            st.session_state["next_input"] = s

    st.divider()
    st.caption("Fase 4 · Caso de Consultoría · OLS + Holt-Winters")

# Main
st.title("📊 Agente de Costos — Proyecto de Construcción")
st.caption("Modelo OLS · 3,530 obs diarias · Holt-Winters · Monte Carlo 2,000 sim")

# Init session state
if "messages" not in st.session_state:
    st.session_state.messages = []

# Display chat history
for msg in st.session_state.messages:
    with st.chat_message(msg["role"]):
        st.markdown(msg["content"])

# Chat input
prompt = st.chat_input("Pregunta sobre costos, proyecciones, sensibilidad...")

# Handle sidebar button clicks
if "next_input" in st.session_state:
    prompt = st.session_state.pop("next_input")

if prompt:
    # Display user message
    st.session_state.messages.append({"role": "user", "content": prompt})
    with st.chat_message("user"):
        st.markdown(prompt)

    if not api_key:
        with st.chat_message("assistant"):
            st.warning("⚠️ Ingresa tu API Key de Anthropic en la barra lateral para comenzar.")
        st.stop()

    # Call API with tool use loop
    with st.chat_message("assistant"):
        with st.spinner("Pensando..."):
            try:
                client = Anthropic(api_key=api_key)

                # Build conversation history
                api_messages = [{"role": m["role"], "content": m["content"]}
                                for m in st.session_state.messages]

                # First call
                response = client.messages.create(
                    model="claude-sonnet-4-20250514",
                    max_tokens=1500,
                    system=SYSTEM_PROMPT,
                    messages=api_messages,
                    tools=TOOLS
                )

                # Tool use loop
                max_iterations = 3
                iteration = 0

                while response.stop_reason == "tool_use" and iteration < max_iterations:
                    iteration += 1

                    # Execute tools
                    tool_results = []
                    for block in response.content:
                        if block.type == "tool_use":
                            st.info(f"🔧 Usando herramienta: **{block.name}**")
                            result = execute_tool(block.name, block.input)
                            tool_results.append({
                                "type": "tool_result",
                                "tool_use_id": block.id,
                                "content": result
                            })

                    # Continue conversation
                    api_messages.append({"role": "assistant", "content": response.content})
                    api_messages.append({"role": "user", "content": tool_results})

                    response = client.messages.create(
                        model="claude-sonnet-4-20250514",
                        max_tokens=1500,
                        system=SYSTEM_PROMPT,
                        messages=api_messages,
                        tools=TOOLS
                    )

                # Extract final text
                final_text = ""
                for block in response.content:
                    if hasattr(block, "text"):
                        final_text += block.text

                st.markdown(final_text)
                st.session_state.messages.append({"role": "assistant", "content": final_text})

            except Exception as e:
                error_msg = f"Error: {str(e)}"
                st.error(error_msg)
                st.session_state.messages.append({"role": "assistant", "content": error_msg})
