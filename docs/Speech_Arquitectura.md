# Speech — Arquitectura Cloud AWS
## Guión para presentación del diagrama (~5 minutos)

---

### Apertura (30 seg)

> La pregunta que responde esta arquitectura es simple: **si la empresa quiere que esta solución funcione sola, todos los días, sin que nadie la toque — ¿qué necesitamos?**
>
> La respuesta corta es: muy poco. Estamos hablando de series de precios que pesan kilobytes, no terabytes. No necesitamos Spark, no necesitamos Kubernetes, no necesitamos una base de datos relacional. Todo corre con servicios serverless de AWS que se pagan por uso y en conjunto cuestan menos de diez dólares al mes.
>
> Veamos capa por capa.

---

### Capa 1 — Ingesta (45 seg)

> *(Señalar la capa superior del diagrama)*
>
> Todo empieza con los datos. Tenemos dos fuentes: las materias primas, que vienen de Yahoo Finance vía API, y los precios de equipos, que la empresa registra en su ERP o sube como CSV.
>
> Para las materias primas, un **EventBridge** — que es básicamente un cron de AWS — dispara todos los días hábiles a las 6 de la tarde una función **Lambda** que descarga los precios del día y los deposita en S3. No hay servidor encendido esperando — Lambda se activa, ejecuta en milisegundos, y se apaga.
>
> Los datos de equipos llegan cuando el área de compras registra una adquisición. Suben el CSV a S3 y otro Lambda se activa automáticamente con el evento de carga.

---

### Capa 2 — Almacenamiento (30 seg)

> *(Señalar los tres buckets S3)*
>
> Todo se almacena en S3, organizado en tres zonas:
>
> - **Raw**: los datos tal cual llegan, sin tocar. Esto es inmutable — si algo sale mal, siempre podemos volver al dato original.
> - **Processed**: los datos ya limpios, consolidados, en formato Parquet, listos para modelar.
> - **Artifacts**: los modelos serializados en joblib, las métricas, y la base de conocimiento que alimenta al agente.
>
> ¿Por qué S3 y no una base de datos? Porque nuestro patrón de acceso es leer series completas para modelar, no hacer queries SQL. S3 es diez veces más barato para esto.

---

### Capa 3 — Procesamiento (60 seg)

> *(Señalar la cadena de 5 pasos)*
>
> Esta es la capa más importante para la operación continua. Un **Step Functions** — que es el orquestador de AWS — ejecuta un pipeline de cinco pasos en secuencia:
>
> **Primero**, consolida los datos nuevos del raw con el histórico en processed.
>
> **Segundo**, verifica si hay drift en el modelo — es decir, compara lo que el modelo predijo la semana pasada contra lo que realmente pasó. Si la desviación es pequeña, el pipeline termina aquí. Todo bien, no hay que hacer nada.
>
> **Tercero** — y esto solo se ejecuta si hay drift o si toca el reentrenamiento mensual — reentrena el modelo OLS y los Holt-Winters con los datos actualizados. El modelo nuevo se serializa y se guarda en artifacts.
>
> **Cuarto**, genera la proyección actualizada: corre las 2,000 simulaciones Monte Carlo y calcula los nuevos intervalos de confianza.
>
> **Quinto**, actualiza la base de conocimiento del agente con los resultados frescos.
>
> Todo esto corre automáticamente. Nadie tiene que intervenir.

---

### Capa 4 — Predicción (30 seg)

> *(Señalar el lado izquierdo inferior)*
>
> Las proyecciones se generan de dos formas:
>
> En **batch**, que es el modo principal — una Lambda que corre mensualmente o después de cada reentrenamiento. El resultado queda guardado en S3 como un archivo Parquet que cualquiera puede consultar.
>
> Y opcionalmente, un **API Gateway** que expone un endpoint REST para predicciones en tiempo real. Alguien puede mandar un POST con el equipo y el horizonte, y recibe la proyección al instante. Esto es para la fase de madurez.

---

### Capa 5 — Agente de IA (45 seg)

> *(Señalar el lado derecho inferior)*
>
> Acá vive el agente conversacional que construimos en la Fase 4. Es una aplicación Streamlit desplegada en **App Runner**, que es el servicio más simple de AWS para contenedores — maneja el balanceador de carga, el HTTPS y el auto-scaling sin configuración.
>
> El agente tiene cuatro herramientas: consulta de proyecciones, análisis de sensibilidad, información del modelo, y contexto de mercado. Cuando la gerencia le hace una pregunta, el agente decide qué herramienta usar, la ejecuta contra los datos en S3, y sintetiza la respuesta usando la **API de Claude** de Anthropic.
>
> Las API keys nunca están en el código — viven en **Secrets Manager**, que las encripta y las rota automáticamente.

---

### Capa 6 — Monitoreo (30 seg)

> *(Señalar la capa inferior)*
>
> Finalmente, todo el sistema está instrumentado con **CloudWatch** para logs y métricas, **SNS** para alertas por email cuando algo falla o cuando el drift supera el umbral, **AWS Budgets** para controlar que el costo no se dispare, y **CloudTrail** para auditoría — quién hizo qué y cuándo.

---

### Cierre (45 seg)

> Dos puntos para cerrar:
>
> **Costo.** Toda esta arquitectura cuesta aproximadamente **diez dólares al mes**. La mitad es la API de Claude, no la infraestructura. El primer año con free tier de AWS puede ser incluso menos. Comparado con las desviaciones presupuestales que la empresa ha tenido históricamente — que en un proyecto mediano pueden ser decenas de miles de dólares — el retorno de inversión es claro.
>
> **Implementación.** No se construye todo de golpe. El MVP — que es S3, dos Lambdas y el agente desplegado — se puede tener en dos semanas. La automatización con Step Functions toma dos semanas más. Y la capa de madurez — drift monitoring, MLflow, autenticación — se va agregando a partir del segundo mes.
>
> La arquitectura está diseñada para la escala real del problema: una empresa constructora con datos diarios de precios, no Netflix. Serverless puro, sin servidores encendidos las 24 horas, sin sobredimensionar.

---

*Tiempo total estimado: ~4.5 minutos*
