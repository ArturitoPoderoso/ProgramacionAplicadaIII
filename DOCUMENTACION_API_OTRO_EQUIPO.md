# Documentación de Integración: API del Otro Equipo (Pepito Rico SaaS)

---

### Ficha Técnica de la Integración
* **Sistema Aliado:** Pepito Rico SaaS (Sistema de Restaurante).
* **URL Base de Producción:** `https://pepitoricosaas.duckdns.org/api/v1/clientes`
* **Autenticación:** Cabecera HTTP obligatoria `x-api-key: tuntunsajur`
* **Patrón Utilizado:** **Backend-to-Backend Proxy + Adapter Pattern** (el navegador nunca llama directo a la API externa; todo pasa por el backend Flask de Jesmi).
* **Almacenamiento Local:** 100% Stored Procedure `sp_guardar_cliente` en Supabase PostgreSQL.

---

## 1. Propósito de Negocio e Interoperabilidad
Para evitar la duplicación manual de datos entre sistemas aliados, **Sistema Jesmi** se conecta en tiempo real con la API REST del equipo de **Pepito Rico SaaS**. Esto permite:
1. **Búsqueda en Vivo:** Consultar desde la pantalla de Clientes si una persona o empresa ya existe en el sistema aliado por DNI, RUC o nombre.
2. **Importación Selectiva:** Traer el registro e insertarlo en la base de datos de Jesmi con un solo clic, **filtrando únicamente los campos que Jesmi necesita**.
3. **Autocompletado Rápido:** Al abrir el modal de "Nuevo Cliente", presionar el botón **`⚡ Aliado`** para llenar los datos automáticamente a partir del número de documento.
4. **Sincronización Bidireccional Opcional:** Al crear un cliente nuevo en Jesmi, marcar la casilla para enviarlo también hacia Pepito Rico SaaS.

---

## 2. Endpoints de Pepito Rico SaaS Consumidos

| Operación | Método | Endpoint Externo | Cabecera | Uso en Sistema Jesmi |
| :--- | :--- | :--- | :--- | :--- |
| **Buscar por Documento** | `GET` | `/api/v1/clientes/{documento}` | `x-api-key: tuntunsajur` | Búsqueda exacta de DNI (8 dígitos) o RUC (11 dígitos). |
| **Listar / Buscar por Texto** | `GET` | `/api/v1/clientes?search={texto}&limit=15` | `x-api-key: tuntunsajur` | Búsqueda por nombres o razón social desde el buscador. |
| **Registrar Cliente** | `POST` | `/api/v1/clientes` | `x-api-key: tuntunsajur` | Envío de cliente nuevo desde Jesmi cuando se marca la casilla de sincronización. |

---

## 3. Filtrado Estricto de Datos (Patrón Adaptador)

La API de Pepito Rico SaaS retorna campos propios de un restaurante (`email`, `direccion`, `notasPreferencia`, `totalVisitas`, `totalGastado`, `fechaUltimaVisita`, `idCliente`).

Para mantener limpia la base de datos de Jesmi, la función `_normalizar_cliente_pepito()` en [backend/routes/clientes.py](file:///c:/Users/luisa/OneDrive/Desktop/Sistema%20Jesmi/backend/routes/clientes.py#L45-L55) **descarta todos los datos innecesarios** y extrae exclusivamente los **4 campos utilizados por Jesmi**:

| Campo en Pepito Rico (JSON Externo) | Campo Normalizado en Jesmi | ¿Se guarda en Supabase? |
| :--- | :--- | :--- |
| `tipoDocumento` | `tipo_documento` | ✅ Sí (`DNI`, `RUC`, `CE`) |
| `numeroDocumento` | `numero_documento` | ✅ Sí |
| `nombreRazonSocial` | `nombre` / `nombres_razon_social` | ✅ Sí |
| `telefono` | `telefono` | ✅ Sí |
| `email`, `direccion`, `notasPreferencia`, `totalVisitas`, etc. | *(Descartados)* | ❌ No |

---

## 4. Implementación en el Código

### 4.1 Backend ([backend/routes/clientes.py](file:///c:/Users/luisa/OneDrive/Desktop/Sistema%20Jesmi/backend/routes/clientes.py))
* **`_pepito_request()`:** Cliente HTTP basado en la librería estándar `urllib.request` de Python con `timeout=6` segundos. Evita errores de CORS en el navegador y protege al sistema ante caídas del servidor aliado.
* **`GET /api/clientes/red-aliada/buscar?q=...`:** Recibe el término del frontend; si son 8 u 11 dígitos consulta por documento exacto, de lo contrario realiza una búsqueda por texto y devuelve los datos filtrados.
* **`POST /api/clientes/red-aliada/importar`:** Recibe los 4 campos seleccionados y los inserta en Supabase mediante el Stored Procedure `CALL sp_guardar_cliente(...)`.
* **`POST /api/clientes` (Parámetro `sync_aliado`):** Si recibe `"sync_aliado": true`, después de confirmar el guardado local en Supabase, envía un `POST` a Pepito Rico SaaS.

### 4.2 Frontend
* **Vista Principal ([frontend/views/clientes.html](file:///c:/Users/luisa/OneDrive/Desktop/Sistema%20Jesmi/frontend/views/clientes.html)):** Botón **`Red Aliada`** junto al buscador y contenedor dinámico `#clientes-aliados-container` etiquetado como **`EN VIVO API REST`** para mostrar los resultados externos con el botón **`Importar a Jesmi`** (o badge **`Ya en Jesmi`** si ya existe).
* **Modal de Cliente ([frontend/modals/modals_clientes.html](file:///c:/Users/luisa/OneDrive/Desktop/Sistema%20Jesmi/frontend/modals/modals_clientes.html)):** Botón **`⚡ Aliado`** al costado del número de documento y checkbox **`Sincronizar también hacia Red Aliada (Pepito Rico SaaS)`**.
* **Controlador JS ([frontend/clientes.js](file:///c:/Users/luisa/OneDrive/Desktop/Sistema%20Jesmi/frontend/clientes.js)):** Lógica de búsqueda automática inteligente (al ingresar 8 u 11 dígitos no encontrados localmente), importación sin recargar la página y autocompletado del formulario.
