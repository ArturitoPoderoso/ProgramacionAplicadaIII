# Flujo Literal y Ubicación Exacta: Módulo de Clientes, Red Aliada y Monitor de API

---

## 1. ¿Dónde está cada parte del código? (Mapa de Archivos)

| Capa | Archivo | Qué contiene |
| :--- | :--- | :--- |
| **Interfaz (Tabla y Filtros)** | [frontend/views/clientes.html](file:///c:/Users/luisa/OneDrive/Desktop/Sistema%20Jesmi/frontend/views/clientes.html) | Tarjetas KPI, buscador, botones **Red Aliada**, **Sincronizar Todo**, **Monitor API**, filtros (`Todos` / `Locales` / `Externos`) y tabla con columna **ORIGEN**. |
| **Interfaz (Modales)** | [frontend/modals/modals_clientes.html](file:///c:/Users/luisa/OneDrive/Desktop/Sistema%20Jesmi/frontend/modals/modals_clientes.html) | Modal de Nuevo/Editar Cliente (botón **`⚡ Aliado`** y checkbox de sincronización) + Modal **`modal-monitor-api`** (KPIs y tabla de auditoría). |
| **Lógica Frontend (JS)** | [frontend/clientes.js](file:///c:/Users/luisa/OneDrive/Desktop/Sistema%20Jesmi/frontend/clientes.js) | Funciones que llaman al backend (`cargarClientes`, `filtrarClientes`, `buscarEnRedAliada`, `importarClienteRedAliada`, `sincronizarMasivoRedAliada`, `cargarAuditoriaApis`, `autocompletarDesdeRedAliada`). |
| **Servidor / Proxy (Backend)** | [backend/routes/clientes.py](file:///c:/Users/luisa/OneDrive/Desktop/Sistema%20Jesmi/backend/routes/clientes.py) | Lee `PEPITO_API_URL` y `PEPITO_API_KEY` desde entorno (`.env` / Render), mide latencia (`time.perf_counter()`), filtra datos, ejecuta el ETL paginado y llama a los Stored Procedures. |
| **Base de Datos (Supabase)** | [backend/stored_procedures.sql](file:///c:/Users/luisa/OneDrive/Desktop/Sistema%20Jesmi/backend/stored_procedures.sql) | Tablas `clientes` y `auditoria_apis`, más las rutinas `fn_listar_clientes`, `fn_buscar_cliente`, `fn_obtener_cliente`, `sp_guardar_cliente`, `sp_sincronizar_clientes_externos`, `sp_registrar_auditoria_api`, `fn_listar_auditoria_apis`, `fn_metricas_apis`. |

---

## 2. Cómo Funciona Literalmente (Paso a Paso: "Esto lleva esto, luego hace esto")

### Flujo A: Cargar la lista de Clientes y distinguir Local vs Externo
1. Entras a la pestaña **Clientes** en el navegador.
2. [clientes.js](file:///c:/Users/luisa/OneDrive/Desktop/Sistema%20Jesmi/frontend/clientes.js) ejecuta `cargarClientes()` y hace `GET /api/clientes` hacia tu backend.
3. En [backend/routes/clientes.py](file:///c:/Users/luisa/OneDrive/Desktop/Sistema%20Jesmi/backend/routes/clientes.py), `get_clientes()` ejecuta en Supabase:
   `SELECT * FROM fn_listar_clientes(NULL)`
4. Supabase devuelve cada cliente con sus columnas, incluyendo **`origen`** (`LOCAL` o `RED_ALIADA`), **`sistema_origen`** (`SISTEMA_JESMI` o `Pepito Rico SaaS`) y **`fecha_sincronizacion`**.
5. El frontend recibe ese JSON y `renderizarTablaClientes()` pinta cada fila:
   * Si `origen === 'RED_ALIADA'` → dibuja un badge **verde** (`🌐 Pepito Rico SaaS`).
   * Si `origen === 'LOCAL'` → dibuja un badge **azul** (`🏠 Local (Jesmi)`).
6. Si presionas los botones de filtro (`Todos` / `Locales` / `Externos`), `setFiltroOrigenClientes()` filtra en memoria al instante sin volver a consultar la red.

---

### Flujo B: Buscar en Vivo en el Sistema del Otro Equipo (Red Aliada)
1. En el buscador de Clientes escribes un DNI (ej. `45892134`) o un nombre (ej. `Carlos`) y presionas **Enter** o el botón **Red Aliada** (o si escribes 8/11 dígitos que no están en tu tabla local, se dispara solo).
2. `clientes.js` llama a tu backend: `GET /api/clientes/red-aliada/buscar?q=45892134`.
3. En `backend/routes/clientes.py`, `buscar_en_red_aliada()` toma `PEPITO_API_KEY` desde las variables de entorno (Render o `.env`) y llama a `_pepito_request()`:
   * Abre el cronómetro (`t0 = time.perf_counter()`).
   * Envía `GET https://pepitoricosaas.duckdns.org/api/v1/clientes/45892134` con cabecera `x-api-key`.
   * Detiene el cronómetro y calcula `ms` (milisegundos exactos).
4. **Filtrado estricto:** La respuesta de Pepito Rico trae datos de restaurante (`email`, `direccion`, `notasPreferencia`, `totalVisitas`, etc.). `_normalizar_cliente_pepito()` **descarta todo lo que no sirve para la ferretería** y deja únicamente:
   * `tipo_documento`, `numero_documento`, `nombre`, `telefono`.
5. **Auditoría automática:** El backend llama a `CALL sp_registrar_auditoria_api(...)` en Supabase y guarda: API `PEPITO_RICO_CLIENTES`, endpoint, método `GET`, código HTTP `200`, `tiempo_ms`, cantidad de registros y mensaje.
6. Devuelve esos datos al frontend y `clientes.js` muestra el recuadro verde **"EN VIVO API REST"** con el botón **`📥 Importar a Jesmi`**.

---

### Flujo C: Sincronización Masiva en Backend (ETL para 100, 500 o más clientes)
1. Haces clic en el botón **`🔄 Sincronizar Todo`** en la barra superior de Clientes.
2. `clientes.js` llama a `POST /api/clientes/red-aliada/sincronizar-masivo` enviando en cabecera el nombre del usuario (`X-User`).
3. En `backend/routes/clientes.py`, `sincronizar_masivo_red_aliada()` inicia un cronómetro global (`t_inicio`) y ejecuta un **bucle paginado**:
   * Pide `?limit=100&offset=0` a Pepito Rico.
   * Si hay más páginas (ej. 500 clientes), sigue pidiendo `offset=100`, `offset=200`, etc. hasta traer todos.
   * Por cada cliente recibido, `_normalizar_cliente_pepito()` extrae solo los 4 campos de Jesmi.
4. Junta todo el lote en un arreglo JSON y hace **1 sola llamada** a PostgreSQL:
   `CALL sp_sincronizar_clientes_externos('Pepito Rico SaaS', CAST(:detalles AS jsonb), 0, 0, NULL)`
5. Adentro de Supabase, ese Stored Procedure recorre el JSONB:
   * Si el `numero_documento` **no existe** → hace `INSERT` marcando `origen = 'RED_ALIADA'`, `sistema_origen = 'Pepito Rico SaaS'` y `fecha_sincronizacion = NOW()`.
   * Si **ya existe como `RED_ALIADA`** → actualiza nombre y teléfono si cambiaron.
   * Si **ya existe como `LOCAL`** → lo respeta intacto sin sobreescribir su origen local.
6. Al terminar, el backend guarda el registro consolidado en `auditoria_apis` con método **`SYNC_BATCH`**, el tiempo total (`tiempo_ms`) y cuántos clientes insertó/actualizó, y responde al frontend para recargar la tabla automáticamente.

---

### Flujo D: Monitor de Control, Latencia y Auditoría (`📊 Monitor API`)
1. Haces clic en **`📊 Monitor API`** en la pantalla de Clientes.
2. `clientes.js` abre `modal-monitor-api` y llama a `GET /api/apis/auditoria?api=PEPITO_RICO_CLIENTES`.
3. El backend ejecuta dos funciones almacenadas en Supabase:
   * `SELECT * FROM fn_metricas_apis('PEPITO_RICO_CLIENTES')` → calcula total de llamadas, exitosas, fallidas, **tasa de éxito (%)**, **latencia promedio (ms)** y total de registros procesados.
   * `SELECT * FROM fn_listar_auditoria_apis('PEPITO_RICO_CLIENTES', 30)` → trae los últimos 30 eventos ordenados del más reciente al más antiguo.
4. El modal pinta las 4 tarjetas KPI arriba y la tabla detallada abajo mostrando exactamente **qué pasó en cada llamada, cuánto demoró en milisegundos y qué código HTTP respondió**.
