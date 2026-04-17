import { useState, useRef, useEffect } from "react";

// ═══════════════════════════════════════════════════
// KNOWLEDGE BASE — Phases 1-3 results
// ═══════════════════════════════════════════════════
const KB = {
  phase1: {
    n_obs: 3530, freq: "diaria", range: "Ene 2010 – Ago 2023",
    variables: {
      Y: { classification: "RELEVANTE", corr_eq1: 0.9966, corr_eq2: 0.9127, role: "Driver principal Equipo 1" },
      Z: { classification: "RELEVANTE", corr_eq1: 0.8440, corr_eq2: 0.9827, role: "Driver principal Equipo 2" },
      X: { classification: "RELEVANTE", corr_eq1: 0.5234, corr_eq2: 0.5303, role: "Variable complementaria" }
    },
    stationarity: "Todas las series son I(1): no estacionarias en niveles, estacionarias en primeras diferencias",
    granger: "Las 3 MPs causan-Granger a ambos equipos. Y opera con lag=1, X y Z con lags 5-10 días."
  },
  phase2: {
    model: "OLS Multivariado",
    eq1: { equation: "Eq1 = -0.08 + 0.199·X + 0.800·Y + 0.000·Z", r2_adj: 0.9947, r2_test: 0.9913, mae: 8.87, mape: 1.51, sigma: 10.31,
           coefs: { const: -0.08, X: 0.199, Y: 0.800, Z: 0.000 } },
    eq2: { equation: "Eq2 = 1.23 + 0.333·X + 0.336·Y + 0.332·Z", r2_adj: 0.9915, r2_test: 0.9853, mae: 16.55, mape: 1.50, sigma: 19.32,
           coefs: { const: 1.23, X: 0.333, Y: 0.336, Z: 0.332 } },
    elasticities: {
      eq1: { X: 0.033, Y: 0.971, Z: -0.005 },
      eq2: { X: 0.028, Y: 0.205, Z: 0.760 }
    },
    alternatives_tested: ["OLS", "Ridge", "Lasso", "ARIMAX", "OLS+Prophet", "Random Forest", "Gradient Boosting", "VECM"],
    why_ols: "Relación genuinamente lineal (R²>0.99). ML sobreajustó. VECM divergió en forecast multi-paso."
  },
  phase3: {
    horizon: "126 días hábiles (~6 meses)",
    mp_method: "Holt-Winters exponencial amortiguado (superior a ARIMA y Prophet para commodities)",
    mc_simulations: 2000,
    last_prices: { X: 85.10, Y: 556.30, Z: 2133.02, Eq1: 461.04, Eq2: 924.35 },
    projections: {
      eq1: { point: 457, ic80: [432, 492], ic95: [397, 519] },
      eq2: { point: 939, ic80: [900, 982], ic95: [864, 1029] }
    },
    scenarios: {
      eq1: { optimista: 384, base: 447, pesimista: 548 },
      eq2: { optimista: 777, base: 908, pesimista: 1116 }
    },
    sensitivity: {
      eq1: { Y_20: { delta: 89.07, pct: 19.3 }, Z_20: { delta: -0.05, pct: 0.0 }, X_20: { delta: 3.38, pct: 0.7 } },
      eq2: { Z_20: { delta: 141.73, pct: 15.3 }, Y_20: { delta: 37.30, pct: 4.0 }, X_20: { delta: 5.71, pct: 0.6 } }
    },
    recalibration: "Cada 3 meses o si alguna MP se mueve > 2σ"
  }
};

// ═══════════════════════════════════════════════════
// TOOLS DEFINITIONS
// ═══════════════════════════════════════════════════
const tools = [
  {
    name: "consultar_proyeccion",
    description: "Consulta las proyecciones de costos de equipos. Usa esta herramienta cuando el usuario pregunte sobre costos futuros, proyecciones, intervalos de confianza o escenarios.",
    input_schema: {
      type: "object",
      properties: {
        equipo: { type: "string", enum: ["1", "2", "ambos"], description: "Equipo a consultar" },
        tipo: { type: "string", enum: ["puntual", "intervalos", "escenarios", "todo"], description: "Tipo de información" }
      },
      required: ["equipo"]
    }
  },
  {
    name: "analizar_sensibilidad",
    description: "Calcula el impacto en el precio de los equipos si una materia prima cambia. Usa cuando pregunten 'qué pasa si X sube/baja N%'.",
    input_schema: {
      type: "object",
      properties: {
        materia_prima: { type: "string", enum: ["X", "Y", "Z"], description: "Materia prima a variar" },
        variacion_pct: { type: "number", description: "Variación porcentual (ej: 15 para +15%, -10 para -10%)" }
      },
      required: ["materia_prima", "variacion_pct"]
    }
  },
  {
    name: "consultar_modelo",
    description: "Devuelve información sobre el modelo estadístico, variables, R², coeficientes, elasticidades. Usa cuando pregunten sobre el modelo, variables relevantes, por qué se eligió OLS, etc.",
    input_schema: {
      type: "object",
      properties: {
        aspecto: { type: "string", enum: ["ecuacion", "metricas", "variables", "elasticidades", "alternativas", "diagnostico"], description: "Aspecto del modelo a consultar" }
      },
      required: ["aspecto"]
    }
  },
  {
    name: "buscar_contexto_mercado",
    description: "Busca información de contexto sobre mercados de materias primas, tendencias y factores externos. Usa cuando pregunten sobre el mercado actual, noticias, o si las proyecciones son realistas.",
    input_schema: {
      type: "object",
      properties: {
        query: { type: "string", description: "Tema de búsqueda sobre mercado" }
      },
      required: ["query"]
    }
  }
];

// ═══════════════════════════════════════════════════
// TOOL EXECUTION
// ═══════════════════════════════════════════════════
function executeTool(name, input) {
  switch (name) {
    case "consultar_proyeccion": {
      const p = KB.phase3;
      let result = `**Horizonte:** ${p.horizon}\n**Método MPs:** ${p.mp_method}\n**Simulaciones MC:** ${p.mc_simulations}\n\n`;
      const eqs = input.equipo === "ambos" ? ["1", "2"] : [input.equipo || "1"];
      for (const eq of eqs) {
        const k = `eq${eq}`;
        const proj = p.projections[k];
        const scen = p.scenarios[k];
        result += `**Equipo ${eq}:**\n`;
        result += `- Pronóstico puntual (mediana MC, 6 meses): $${proj.point}\n`;
        result += `- IC 80%: [$${proj.ic80[0]}, $${proj.ic80[1]}]\n`;
        result += `- IC 95%: [$${proj.ic95[0]}, $${proj.ic95[1]}]\n`;
        result += `- Escenario optimista: $${scen.optimista}\n`;
        result += `- Escenario base: $${scen.base}\n`;
        result += `- Escenario pesimista: $${scen.pesimista}\n\n`;
      }
      result += `Recalibración recomendada: ${p.recalibration}`;
      return result;
    }
    case "analizar_sensibilidad": {
      const mp = input.materia_prima;
      const pct = input.variacion_pct;
      const lastP = KB.phase3.last_prices;
      const newVal = lastP[mp] * (1 + pct / 100);
      let result = `**Análisis de sensibilidad: ${mp} ${pct > 0 ? '+' : ''}${pct}%**\n`;
      result += `Valor actual de ${mp}: $${lastP[mp].toFixed(2)} → Nuevo: $${newVal.toFixed(2)}\n\n`;
      for (const eq of ["eq1", "eq2"]) {
        const coefs = KB.phase2[eq].coefs;
        const basePrice = lastP[eq === "eq1" ? "Eq1" : "Eq2"];
        const delta = coefs[mp] * lastP[mp] * (pct / 100);
        const newPrice = basePrice + delta;
        const deltaPct = (delta / basePrice) * 100;
        result += `**Equipo ${eq.replace("eq", "")}:**\n`;
        result += `- Precio base: $${basePrice.toFixed(2)}\n`;
        result += `- Cambio: ${delta >= 0 ? '+' : ''}$${delta.toFixed(2)} (${deltaPct >= 0 ? '+' : ''}${deltaPct.toFixed(2)}%)\n`;
        result += `- Nuevo precio estimado: $${newPrice.toFixed(2)}\n\n`;
      }
      return result;
    }
    case "consultar_modelo": {
      const m = KB.phase2;
      switch (input.aspecto) {
        case "ecuacion":
          return `**Modelo seleccionado: ${m.model}**\n\nEquipo 1: ${m.eq1.equation}\nEquipo 2: ${m.eq2.equation}\n\nEntrenado con ${KB.phase1.n_obs} observaciones diarias (${KB.phase1.range}).`;
        case "metricas":
          return `**Métricas del modelo:**\n\nEquipo 1: R²_adj=${m.eq1.r2_adj}, R²_test=${m.eq1.r2_test}, MAE=${m.eq1.mae}, MAPE=${m.eq1.mape}%\nEquipo 2: R²_adj=${m.eq2.r2_adj}, R²_test=${m.eq2.r2_test}, MAE=${m.eq2.mae}, MAPE=${m.eq2.mape}%`;
        case "variables":
          let v = "**Variables del modelo:**\n\n";
          for (const [k, val] of Object.entries(KB.phase1.variables))
            v += `- **${k}**: ${val.classification} | r(Eq1)=${val.corr_eq1} | r(Eq2)=${val.corr_eq2} | ${val.role}\n`;
          v += `\n${KB.phase1.stationarity}\n${KB.phase1.granger}`;
          return v;
        case "elasticidades":
          const e = m.elasticities;
          return `**Elasticidades (modelo log-log):**\nSi X sube 10%: Eq1 +${(e.eq1.X*10).toFixed(1)}%, Eq2 +${(e.eq2.X*10).toFixed(1)}%\nSi Y sube 10%: Eq1 +${(e.eq1.Y*10).toFixed(1)}%, Eq2 +${(e.eq2.Y*10).toFixed(1)}%\nSi Z sube 10%: Eq1 ${(e.eq1.Z*10).toFixed(1)}% (n.s.), Eq2 +${(e.eq2.Z*10).toFixed(1)}%`;
        case "alternativas":
          return `**Modelos evaluados:** ${m.alternatives_tested.join(", ")}\n\n**¿Por qué OLS?** ${m.why_ols}`;
        case "diagnostico":
          return `**Diagnóstico OLS (datos diarios):**\n- Durbin-Watson: ~1.96 (sin autocorrelación)\n- Jarque-Bera: p < 0.05 (residuos no normales — típico de datos financieros diarios)\n- Breusch-Pagan: p < 0.05 (heterocedasticidad presente)\n- VIF: X=1.78, Y=4.03, Z=3.31 (multicolinealidad aceptable)`;
        default:
          return "Aspecto no reconocido.";
      }
    }
    case "buscar_contexto_mercado":
      return `[Búsqueda de mercado: "${input.query}"]\n\nNota: Esta herramienta requiere conexión a APIs externas de mercado (ej: Yahoo Finance, Bloomberg). En esta versión demo, el agente responderá con su conocimiento base sobre mercados de commodities. Para producción, se integraría con web search o APIs de datos financieros en tiempo real.`;
    default:
      return "Herramienta no reconocida.";
  }
}

const SYSTEM_PROMPT = `Eres un asistente analítico especializado en costos de construcción. Tienes acceso a los resultados completos de un análisis de datos de 3 fases para una empresa constructora.

RESUMEN DEL PROYECTO:
- Dataset: 3,530 observaciones diarias (Ene 2010 – Ago 2023)
- 3 materias primas (X, Y, Z) → 2 equipos (Equipo 1, Equipo 2)
- Modelo: OLS Multivariado. Eq1 = -0.08 + 0.199·X + 0.800·Y. Eq2 = 1.23 + 0.333·X + 0.336·Y + 0.332·Z
- R² > 0.99 para ambos equipos
- Y es el driver de Equipo 1 (80% del peso). Las 3 MPs contribuyen por igual a Equipo 2 (~33% cada una).
- Proyección MPs: Holt-Winters exponencial amortiguado (validado como superior a ARIMA y Prophet)
- Proyección 6 meses: Eq1 ~$457 [IC95: $397-$519], Eq2 ~$939 [IC95: $864-$1029]
- Simulación Monte Carlo con 2,000 trayectorias

INSTRUCCIONES:
- Siempre cita datos específicos del análisis
- Cuando des proyecciones, SIEMPRE incluye el intervalo de confianza
- Responde en español, lenguaje accesible para gerencia
- Si una pregunta está fuera del alcance, dilo claramente
- Usa las herramientas disponibles para responder con datos precisos
- Distingue entre "lo que dice el modelo" y "lo que dice el mercado"`;

// ═══════════════════════════════════════════════════
// MAIN COMPONENT
// ═══════════════════════════════════════════════════
export default function Agent() {
  const [messages, setMessages] = useState([]);
  const [input, setInput] = useState("");
  const [loading, setLoading] = useState(false);
  const [toolUse, setToolUse] = useState(null);
  const chatEnd = useRef(null);

  useEffect(() => { chatEnd.current?.scrollIntoView({ behavior: "smooth" }); }, [messages, loading]);

  const sendMessage = async () => {
    if (!input.trim() || loading) return;
    const userMsg = input.trim();
    setInput("");
    setMessages(prev => [...prev, { role: "user", content: userMsg }]);
    setLoading(true);
    setToolUse(null);

    try {
      const conversationHistory = [...messages, { role: "user", content: userMsg }]
        .filter(m => m.role === "user" || m.role === "assistant")
        .map(m => ({ role: m.role, content: m.content }));

      let response = await fetch("https://api.anthropic.com/v1/messages", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          model: "claude-sonnet-4-20250514",
          max_tokens: 1500,
          system: SYSTEM_PROMPT,
          messages: conversationHistory,
          tools: tools
        })
      });

      let data = await response.json();
      let finalText = "";
      let iterations = 0;
      const maxIterations = 3;
      let currentMessages = [...conversationHistory];

      while (iterations < maxIterations) {
        iterations++;
        const toolUses = data.content?.filter(b => b.type === "tool_use") || [];
        const textBlocks = data.content?.filter(b => b.type === "text") || [];

        if (textBlocks.length > 0) {
          finalText += textBlocks.map(b => b.text).join("\n");
        }

        if (toolUses.length === 0) break;

        // Execute tools
        const toolResults = [];
        for (const tu of toolUses) {
          setToolUse(`Usando: ${tu.name}...`);
          const result = executeTool(tu.name, tu.input);
          toolResults.push({ type: "tool_result", tool_use_id: tu.id, content: result });
        }

        // Continue conversation with tool results
        currentMessages.push({ role: "assistant", content: data.content });
        currentMessages.push({ role: "user", content: toolResults });

        response = await fetch("https://api.anthropic.com/v1/messages", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            model: "claude-sonnet-4-20250514",
            max_tokens: 1500,
            system: SYSTEM_PROMPT,
            messages: currentMessages,
            tools: tools
          })
        });
        data = await response.json();
      }

      // Get final text
      const lastText = data.content?.filter(b => b.type === "text").map(b => b.text).join("\n") || "";
      if (lastText) finalText = lastText;

      setMessages(prev => [...prev, { role: "assistant", content: finalText || "No pude generar una respuesta." }]);
    } catch (err) {
      setMessages(prev => [...prev, { role: "assistant", content: `Error: ${err.message}. Verifica la conexión.` }]);
    }

    setLoading(false);
    setToolUse(null);
  };

  const suggestions = [
    "¿Cuáles materias primas afectan más al Equipo 1?",
    "¿Cuánto costará el Equipo 2 en 6 meses?",
    "¿Qué pasa si Y sube 20%?",
    "Dame el escenario pesimista para ambos equipos",
    "¿Qué modelo se seleccionó y por qué?",
    "¿Cuál es el peor caso razonable para el Equipo 1?"
  ];

  return (
    <div style={{ maxWidth: 800, margin: "0 auto", fontFamily: "'DM Sans', system-ui, sans-serif", display: "flex", flexDirection: "column", height: "100vh", padding: "0 16px" }}>
      <link href="https://fonts.googleapis.com/css2?family=DM+Sans:wght@400;500;600&display=swap" rel="stylesheet" />

      {/* Header */}
      <div style={{ padding: "20px 0 12px", borderBottom: "1px solid #e5e7eb" }}>
        <div style={{ fontSize: 20, fontWeight: 600, color: "#111" }}>Agente de costos — Proyecto de construcción</div>
        <div style={{ fontSize: 13, color: "#666", marginTop: 4 }}>Fase 4 · OLS + Holt-Winters · 3,530 obs diarias · 4 herramientas</div>
      </div>

      {/* Chat area */}
      <div style={{ flex: 1, overflowY: "auto", padding: "16px 0" }}>
        {messages.length === 0 && (
          <div style={{ textAlign: "center", padding: "40px 0" }}>
            <div style={{ fontSize: 14, color: "#999", marginBottom: 20 }}>Haz una pregunta sobre el análisis de costos</div>
            <div style={{ display: "flex", flexWrap: "wrap", gap: 8, justifyContent: "center" }}>
              {suggestions.map((s, i) => (
                <button key={i} onClick={() => { setInput(s); }}
                  style={{ padding: "8px 14px", fontSize: 12, border: "1px solid #e5e7eb", borderRadius: 20, background: "#fff", cursor: "pointer", color: "#444", transition: "all .15s" }}
                  onMouseOver={e => e.target.style.borderColor = "#2563eb"}
                  onMouseOut={e => e.target.style.borderColor = "#e5e7eb"}>
                  {s}
                </button>
              ))}
            </div>
          </div>
        )}

        {messages.map((m, i) => (
          <div key={i} style={{ display: "flex", justifyContent: m.role === "user" ? "flex-end" : "flex-start", marginBottom: 12 }}>
            <div style={{
              maxWidth: "85%", padding: "10px 14px", borderRadius: 16,
              background: m.role === "user" ? "#2563eb" : "#f3f4f6",
              color: m.role === "user" ? "#fff" : "#111",
              fontSize: 14, lineHeight: 1.6, whiteSpace: "pre-wrap",
              borderBottomRightRadius: m.role === "user" ? 4 : 16,
              borderBottomLeftRadius: m.role === "user" ? 16 : 4,
            }}>
              {m.content}
            </div>
          </div>
        ))}

        {loading && (
          <div style={{ display: "flex", alignItems: "center", gap: 8, padding: "8px 14px", fontSize: 13, color: "#666" }}>
            <div style={{ width: 8, height: 8, borderRadius: "50%", background: "#2563eb", animation: "pulse 1s infinite" }} />
            {toolUse || "Pensando..."}
          </div>
        )}
        <div ref={chatEnd} />
      </div>

      {/* Input */}
      <div style={{ padding: "12px 0 20px", borderTop: "1px solid #e5e7eb" }}>
        <div style={{ display: "flex", gap: 8 }}>
          <input value={input} onChange={e => setInput(e.target.value)}
            onKeyDown={e => e.key === "Enter" && sendMessage()}
            placeholder="Pregunta sobre costos, proyecciones, sensibilidad..."
            style={{ flex: 1, padding: "10px 16px", fontSize: 14, border: "1px solid #e5e7eb", borderRadius: 24, outline: "none", fontFamily: "inherit" }}
          />
          <button onClick={sendMessage} disabled={loading || !input.trim()}
            style={{ padding: "10px 20px", fontSize: 14, fontWeight: 500, background: "#2563eb", color: "#fff", border: "none", borderRadius: 24, cursor: "pointer", opacity: loading || !input.trim() ? 0.5 : 1 }}>
            Enviar
          </button>
        </div>
        <div style={{ fontSize: 11, color: "#999", marginTop: 8, textAlign: "center" }}>
          Herramientas: consultar_proyeccion · analizar_sensibilidad · consultar_modelo · buscar_contexto_mercado
        </div>
      </div>

      <style>{`@keyframes pulse { 0%,100% { opacity: 1 } 50% { opacity: 0.3 } }`}</style>
    </div>
  );
}
