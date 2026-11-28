# Arquitectura de Conexión a APIs Externas: Facturación SUNAT y Red Aliada

---

### Propósito del Documento
Explicar técnicamente cómo el backend de **Sistema Jesmi** se comunica con servicios web REST externos sin comprometer la seguridad, el rendimiento ni la integridad de la base de datos local, detallando la ubicación exacta de cada integración en el código fuente.

---

## 1. Diagrama General de Interoperabilidad

```mermaid
flowchart LR
    UI["Frontend Jesmi\n(Navegador Web)"] -->|HTTP JSON| API["Backend Flask\n(Puerto 8000)"]

    subgraph Servicios_Externos["APIs Externas (Server-to-Server con urllib.request)"]
        SUNAT["Microservicio SUNAT\njesmi-facturacion-sunat.onrender.com\n(Auth: Bearer Token)"]
        ALIADO["API Red Aliada (Pepito Rico SaaS)\npepitoricosaas.duckdns.org\n(Auth: x-api-key)"]
    end

    subgraph Base_Datos["Base de Datos Local"]
        SP["Supabase PostgreSQL\n(43 Stored Procedures & Funciones)"]
    end

    API -->|"1. Emisión Boleta/Factura"| SUNAT
    API -->|"2. Consulta/Sincronización Clientes"| ALIADO
    API -->|"CALL sp_... / SELECT * FROM fn_..."| SP
```

### ¿Por qué todas las conexiones externas se hacen desde el Backend y no desde el Frontend?
1. **Cero Problemas de CORS:** Entre servidores (`Python -> API Externa`) no existen bloqueos de origen cruzado del navegador.
2. **Protección de Credenciales:** Tanto el `Bearer Token` de SUNAT como el `x-api-key` de Pepito Rico viven en el servidor (variables de entorno `.env`), nunca expuestos en el código JavaScript del navegador.
3. **Tolerancia a Fallos (Timeouts y Try/Except):** Si un servidor externo está lento o apagado, el backend aplica timeouts estrictos (6s a 15s) y responde con mensajes controlados sin congelar la interfaz del usuario.
4. **Cero Dependencias Pesadas:** Ambas integraciones utilizan la librería nativa `urllib.request` de Python, sin requerir paquetes externos adicionales.

---

## 2. Integración 1: API de Facturación Electrónica SUNAT

### 2.1 ¿Dónde está la conexión en el código?
* **Módulo de Conexión Dedicado:** [backend/sunat_service.py](file:///c:/Users/luisa/OneDrive/Desktop/Sistema%20Jesmi/backend/sunat_service.py) (función `emitir_comprobante_sunat(venta_data)`).
* **Punto de Invocación:** [backend/routes/ventas.py](file:///c:/Users/luisa/OneDrive/Desktop/Sistema%20Jesmi/backend/routes/ventas.py#L101-L147), dentro del endpoint `POST /api/ventas`.

### 2.2 Credenciales y Configuración
* **URL Base:** `https://jesmi-facturacion-sunat.onrender.com` (variable `SUNAT_API_URL`).
* **Autenticación:** Cabecera `Authorization: Bearer <token>` (variable `SUNAT_API_TOKEN`).

### 2.3 Flujo Exacto de Ejecución (Paso a Paso)
1. **Registro Atómico Local:** Primero, `ventas.py` ejecuta `CALL sp_procesar_venta(...)` en Supabase para descontar stock y guardar la venta.
2. **Clasificación Automática del Comprobante:** `sunat_service.py` evalúa el documento del cliente:
   * Si tiene **11 dígitos (RUC)** → Emite **Factura Electrónica** (Serie `F001`, tipo `01`, endpoint `/api/v1/invoices`).
   * Si tiene **8 dígitos (DNI) o sin documento** → Emite **Boleta Electrónica** (Serie `B001`, tipo `03`, endpoint `/api/v1/boletas`).
3. **Cálculo Tributario (Desglose de IGV):** Calcula el valor unitario base dividiendo el precio final de venta entre `1.18` (`tip_afe_igv: "10"`, 18% IGV).
4. **Paso 1 HTTP (`POST` Creación):** Envía el JSON del comprobante al microservicio (`timeout=12` segundos) y recibe el `cpe_id` y `numero_completo`.
5. **Paso 2 HTTP (`POST` Envío a SUNAT):** Llama a `/{endpoint}/{cpe_id}/send-sunat` (`timeout=15` segundos) para obtener la firma digital, Hash CPE, estado (`ACEPTADO`), XML y CDR.
6. **Resiliencia:** Todo el proceso SUNAT está envuelto en un bloque `try/except` independiente. Si el microservicio de Render está dormido o demora, la venta en Jesmi **no se pierde** y retorna `PENDIENTE_ENVIO`.

---

## 3. Integración 2: API REST del Otro Equipo (Pepito Rico SaaS)

### 3.1 ¿Dónde está la conexión en el código?
* **Backend Gateway:** [backend/routes/clientes.py](file:///c:/Users/luisa/OneDrive/Desktop/Sistema%20Jesmi/backend/routes/clientes.py)
  * Función cliente HTTP: `_pepito_request()` (líneas 16-42).
  * Función adaptadora/filtro: `_normalizar_cliente_pepito()` (líneas 45-55).
  * Rutas expuestas al frontend:
    * `GET /api/clientes/red-aliada/buscar`
    * `POST /api/clientes/red-aliada/importar`
    * `POST /api/clientes` (con parámetro opcional `sync_aliado: true`)
* **Frontend:**
  * [frontend/views/clientes.html](file:///c:/Users/luisa/OneDrive/Desktop/Sistema%20Jesmi/frontend/views/clientes.html) (botón **Red Aliada** y tabla de resultados en vivo).
  * [frontend/modals/modals_clientes.html](file:///c:/Users/luisa/OneDrive/Desktop/Sistema%20Jesmi/frontend/modals/modals_clientes.html) (botón **⚡ Aliado** y checkbox de sincronización).
  * [frontend/clientes.js](file:///c:/Users/luisa/OneDrive/Desktop/Sistema%20Jesmi/frontend/clientes.js) (`buscarEnRedAliada`, `importarClienteRedAliada`, `autocompletarDesdeRedAliada`).

### 3.2 Credenciales y Configuración
* **URL Base:** `https://pepitoricosaas.duckdns.org/api/v1/clientes` (variable `PEPITO_API_URL`).
* **Autenticación:** Cabecera `x-api-key: tuntunsajur` (variable `PEPITO_API_KEY`).

### 3.3 Flujo Exacto de Ejecución
1. **Consulta en Vivo:** El frontend solicita `/api/clientes/red-aliada/buscar?q=...`. El backend decide si consultar `/{documento}` (cuando es DNI/RUC) o `?search=...` (cuando es nombre) con `timeout=6` segundos.
2. **Filtrado Estricto:** `_normalizar_cliente_pepito()` extrae únicamente `tipo_documento`, `numero_documento`, `nombre` y `telefono`, ignorando los campos exclusivos de restaurante.
3. **Persistencia vía Stored Procedure:** Cuando el usuario presiona **Importar a Jesmi**, el endpoint `/api/clientes/red-aliada/importar` llama a `CALL sp_guardar_cliente(...)` en Supabase.

---

## 4. Tabla Comparativa Técnica de Ambas Integraciones

| Característica | API Facturación SUNAT | API Red Aliada (Pepito Rico SaaS) |
| :--- | :--- | :--- |
| **Ubicación Backend** | `backend/sunat_service.py` + `routes/ventas.py` | `backend/routes/clientes.py` |
| **URL Producción** | `https://jesmi-facturacion-sunat.onrender.com` | `https://pepitoricosaas.duckdns.org/api/v1/clientes` |
| **Autenticación** | `Authorization: Bearer <token>` | `x-api-key: tuntunsajur` |
| **Librería HTTP** | `urllib.request` (nativa Python) | `urllib.request` (nativa Python) |
| **Timeouts** | 12s (creación) / 15s (envío SUNAT) | 6s (lectura y escritura) |
| **Dirección del Flujo** | Saliente (`Jesmi` → `SUNAT`) al vender | Bidireccional (`Jesmi` ↔ `Pepito Rico`) en Clientes |
| **Persistencia Local** | Stored Procedure `sp_procesar_venta` | Stored Procedure `sp_guardar_cliente` |
