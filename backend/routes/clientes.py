import os
import time
import json
import urllib.request
import urllib.parse
import urllib.error
from datetime import datetime, timezone, timedelta
from flask import Blueprint, request, jsonify
from sqlalchemy import text
from database import get_db

clientes_bp = Blueprint("clientes", __name__)

PEPITO_API_URL = os.getenv("PEPITO_API_URL", "https://pepitoricosaas.duckdns.org/api/v1/clientes").rstrip("/")
PEPITO_API_KEY = os.getenv("PEPITO_API_KEY", "").strip()
PERU_TZ = timezone(timedelta(hours=-5))


def _format_dt_pe(dt):
    if not dt:
        return ""
    try:
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(PERU_TZ).strftime("%d/%m/%Y %H:%M:%S")
    except Exception:
        return str(dt)


def _registrar_auditoria_api(db, api_nombre, endpoint, metodo, estado_http, exito, tiempo_ms, registros, mensaje, usuario="Sistema"):
    """Registra en Supabase la trazabilidad y latencia de cada consumo de API externa."""
    try:
        db.execute(
            text("""
                CALL sp_registrar_auditoria_api(
                    :api, :ep, :met, :code, :ok, :ms, :regs, :msg, :usr, NULL
                )
            """),
            {
                "api": api_nombre,
                "ep": str(endpoint)[:250],
                "met": metodo,
                "code": int(estado_http or 0),
                "ok": bool(exito),
                "ms": round(float(tiempo_ms or 0.0), 2),
                "regs": int(registros or 0),
                "msg": str(mensaje or "")[:500],
                "usr": str(usuario or "Sistema")[:95]
            }
        )
        db.commit()
    except Exception as e:
        db.rollback()
        print(f"[Warn Auditoria API]: {e}")


def _pepito_request(endpoint_suffix="", method="GET", payload=None, timeout=8):
    """Realiza peticiones HTTP seguras al Web Service REST de Pepito Rico SaaS midiendo latencia."""
    if not PEPITO_API_KEY:
        return 500, {"message": "PEPITO_API_KEY no configurada en variables de entorno"}, 0.0

    url = f"{PEPITO_API_URL}{endpoint_suffix}"
    headers = {
        "x-api-key": PEPITO_API_KEY,
        "Accept": "application/json",
        "User-Agent": "Sistema-Jesmi-ERP/2.5"
    }
    data_bytes = None
    if payload is not None:
        headers["Content-Type"] = "application/json"
        data_bytes = json.dumps(payload).encode("utf-8")

    t0 = time.perf_counter()
    req = urllib.request.Request(url, data=data_bytes, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read().decode("utf-8")
            ms = round((time.perf_counter() - t0) * 1000.0, 2)
            return resp.status, (json.loads(raw) if raw else {}), ms
    except urllib.error.HTTPError as e:
        ms = round((time.perf_counter() - t0) * 1000.0, 2)
        raw_err = e.read().decode("utf-8", errors="ignore")
        try:
            err_json = json.loads(raw_err)
        except Exception:
            err_json = {"message": raw_err}
        return e.code, err_json, ms
    except Exception as e:
        ms = round((time.perf_counter() - t0) * 1000.0, 2)
        return 503, {"message": f"Sin conexión con Red Aliada: {str(e)}"}, ms


def _normalizar_cliente_pepito(item):
    """Adapta la estructura JSON de Pepito Rico extrayendo únicamente los campos que usa Sistema Jesmi."""
    if not isinstance(item, dict):
        return None
    nombre = str(item.get("nombreRazonSocial") or "").strip()
    return {
        "tipo_documento": (item.get("tipoDocumento") or "DNI").upper(),
        "numero_documento": str(item.get("numeroDocumento") or "").strip(),
        "nombre": nombre,
        "nombres_razon_social": nombre,
        "telefono": str(item.get("telefono") or "").strip()
    }

# Listar clientes mediante Función Almacenada fn_listar_clientes
@clientes_bp.route("/api/clientes", methods=["GET"])
def get_clientes():
    db = get_db()
    try:
        search = (request.args.get("search") or "").strip().lower()
        page = request.args.get("page", type=int)
        limit = request.args.get("limit", default=20, type=int)

        rows = db.execute(
            text("SELECT * FROM fn_listar_clientes(:p_search)"),
            {"p_search": search if search else None}
        ).fetchall()

        resultado = []
        for r in rows:
            resultado.append({
                "id_cliente": r.id_cliente,
                "tipo_documento": r.tipo_documento or "DNI",
                "numero_documento": r.numero_documento,
                "nombre": r.nombre,
                "nombres_razon_social": r.nombre,
                "telefono": r.telefono or "",
                "fecha_registro": r.fecha_registro.strftime("%Y-%m-%d %H:%M") if r.fecha_registro else "",
                "origen": getattr(r, "origen", "LOCAL") or "LOCAL",
                "sistema_origen": getattr(r, "sistema_origen", "SISTEMA_JESMI") or "SISTEMA_JESMI",
                "fecha_sincronizacion": _format_dt_pe(getattr(r, "fecha_sincronizacion", None))
            })

        if page and page > 0:
            total_items = len(resultado)
            total_pages = (total_items + limit - 1) // limit if limit > 0 else 1
            start_idx = (page - 1) * limit
            paged_items = resultado[start_idx : start_idx + limit]
            return jsonify({
                "items": paged_items,
                "total": total_items,
                "page": page,
                "pages": total_pages,
                "limit": limit
            }), 200

        return jsonify(resultado), 200

    except Exception as e:
        return jsonify({"error": f"Error al consultar clientes: {str(e)}"}), 500


# Búsqueda rápida de cliente mediante Función Almacenada fn_buscar_cliente
@clientes_bp.route("/api/clientes/buscar/<doc>", methods=["GET"])
def buscar_cliente_por_doc(doc):
    db = get_db()
    try:
        doc_limpio = str(doc).strip()
        row = db.execute(
            text("SELECT * FROM fn_buscar_cliente(:criterio)"),
            {"criterio": doc_limpio}
        ).fetchone()

        if not row:
            return jsonify({"error": "Cliente no encontrado"}), 404

        return jsonify({
            "id_cliente": row.id_cliente,
            "tipo_documento": row.tipo_documento or "DNI",
            "numero_documento": row.numero_documento,
            "nombre": row.nombre,
            "nombres_razon_social": row.nombre,
            "telefono": row.telefono or ""
        }), 200

    except Exception as e:
        return jsonify({"error": f"Error al buscar cliente: {str(e)}"}), 500


# Obtener datos de un cliente mediante Función Almacenada fn_obtener_cliente
@clientes_bp.route("/api/clientes/<int:id_cliente>", methods=["GET"])
def get_cliente(id_cliente):
    db = get_db()
    try:
        row = db.execute(
            text("SELECT * FROM fn_obtener_cliente(:id)"),
            {"id": id_cliente}
        ).fetchone()

        if not row:
            return jsonify({"error": "Cliente no encontrado"}), 404

        return jsonify({
            "id_cliente": row.id_cliente,
            "tipo_documento": row.tipo_documento or "DNI",
            "numero_documento": row.numero_documento,
            "nombre": row.nombre,
            "nombres_razon_social": row.nombre,
            "telefono": row.telefono or "",
            "fecha_registro": row.fecha_registro.strftime("%Y-%m-%d %H:%M") if row.fecha_registro else ""
        }), 200

    except Exception as e:
        return jsonify({"error": f"Error al obtener cliente: {str(e)}"}), 500


# Registrar un nuevo cliente mediante Stored Procedure sp_guardar_cliente
@clientes_bp.route("/api/clientes", methods=["POST"])
def create_cliente():
    db = get_db()
    try:
        data = request.json or {}
        num_doc = str(data.get("numero_documento", "")).strip()
        nombre = str(data.get("nombre") or data.get("nombres_razon_social", "")).strip()
        tipo_doc = str(data.get("tipo_documento", "DNI")).strip().upper()
        telefono = str(data.get("telefono", "")).strip()

        if not num_doc:
            return jsonify({"error": "El número de documento es obligatorio."}), 400

        if not nombre:
            return jsonify({"error": "El nombre o razón social es obligatorio."}), 400

        if tipo_doc == "DNI":
            if not num_doc.isdigit() or len(num_doc) != 8:
                return jsonify({"error": f"El DNI debe tener exactamente 8 dígitos numéricos (ingresaste {len(num_doc)})."}), 400
        elif tipo_doc == "RUC":
            if not num_doc.isdigit() or len(num_doc) != 11:
                return jsonify({"error": f"El RUC debe tener exactamente 11 dígitos numéricos (ingresaste {len(num_doc)})."}), 400
            if not (num_doc.startswith("10") or num_doc.startswith("20")):
                return jsonify({"error": "El RUC debe iniciar con '10' (Persona Natural) o '20' (Empresa)."}), 400

        res = db.execute(
            text("CALL sp_guardar_cliente(NULL, :tipo_doc, :num_doc, :nombre, :telefono, NULL, NULL)"),
            {
                "tipo_doc": tipo_doc,
                "num_doc": num_doc,
                "nombre": nombre,
                "telefono": telefono
            }
        ).fetchone()
        db.commit()

        id_final = res[0] if res else None
        msg = res[1] if res and len(res) > 1 else "Cliente registrado exitosamente"

        synced_aliado = False
        sync_msg = None
        if data.get("sync_aliado"):
            ext_payload = {
                "tipoDocumento": tipo_doc,
                "numeroDocumento": num_doc,
                "nombreRazonSocial": nombre,
                "telefono": telefono or "000000000",
                "notasPreferencia": "Cliente registrado desde Sistema Jesmi (Ferretería)"
            }
            st_code, ext_resp, ms = _pepito_request("", method="POST", payload=ext_payload)
            ok_sync = st_code in (200, 201)
            _registrar_auditoria_api(
                db, "PEPITO_RICO_CLIENTES", "/api/v1/clientes", "POST", st_code,
                ok_sync, ms, 1 if ok_sync else 0,
                "Cliente enviado a Pepito Rico SaaS" if ok_sync else ext_resp.get("message", "Error al enviar"),
                request.headers.get("X-User", "Sistema")
            )
            if ok_sync:
                synced_aliado = True
                sync_msg = "Sincronizado también con Pepito Rico SaaS"
            else:
                sync_msg = f"Guardado local OK (Aliado: {ext_resp.get('message', 'no disponible')})"

        return jsonify({
            "message": msg,
            "id_cliente": id_final,
            "numero_documento": num_doc,
            "nombre": nombre,
            "nombres_razon_social": nombre,
            "telefono": telefono,
            "synced_aliado": synced_aliado,
            "sync_msg": sync_msg
        }), 201

    except Exception as e:
        db.rollback()
        err_msg = str(e)
        if "ya está registrado" in err_msg:
            clean_err = err_msg.split("CONTEXT:")[0].replace("pgcode: P0001", "").strip()
            return jsonify({"error": clean_err}), 400
        return jsonify({"error": f"Error al registrar cliente: {err_msg}"}), 500


# Actualizar datos de un cliente mediante Stored Procedure sp_guardar_cliente
@clientes_bp.route("/api/clientes/<int:id_cliente>", methods=["PUT"])
def update_cliente(id_cliente):
    db = get_db()
    try:
        data = request.json or {}
        num_doc = str(data.get("numero_documento", "")).strip()
        nombre = str(data.get("nombre") or data.get("nombres_razon_social", "")).strip()
        tipo_doc = str(data.get("tipo_documento", "DNI")).strip().upper()
        telefono = str(data.get("telefono", "")).strip()

        res = db.execute(
            text("CALL sp_guardar_cliente(:id_cliente, :tipo_doc, :num_doc, :nombre, :telefono, NULL, NULL)"),
            {
                "id_cliente": id_cliente,
                "tipo_doc": tipo_doc if tipo_doc else None,
                "num_doc": num_doc if num_doc else None,
                "nombre": nombre if nombre else None,
                "telefono": telefono
            }
        ).fetchone()
        db.commit()

        msg = res[1] if res and len(res) > 1 else "Cliente actualizado con éxito"
        return jsonify({"message": msg, "id_cliente": id_cliente}), 200

    except Exception as e:
        db.rollback()
        err_msg = str(e)
        if "ya está registrado" in err_msg:
            clean_err = err_msg.split("CONTEXT:")[0].replace("pgcode: P0001", "").strip()
            return jsonify({"error": clean_err}), 400
        return jsonify({"error": f"Error al actualizar cliente: {err_msg}"}), 500


# Eliminar un cliente de forma lógica mediante Stored Procedure sp_eliminar_cliente
@clientes_bp.route("/api/clientes/<int:id_cliente>", methods=["DELETE"])
def delete_cliente(id_cliente):
    db = get_db()
    try:
        res = db.execute(
            text("CALL sp_eliminar_cliente(:id_cliente, NULL)"),
            {"id_cliente": id_cliente}
        ).fetchone()
        db.commit()

        msg = res[0] if res else "Cliente eliminado exitosamente"
        return jsonify({"message": msg}), 200

    except Exception as e:
        db.rollback()
        return jsonify({"error": f"Error al eliminar cliente: {str(e)}"}), 500


# ==============================================================================
# INTEROPERABILIDAD B2B: RED ALIADA (Pepito Rico SaaS)
# ==============================================================================

@clientes_bp.route("/api/clientes/red-aliada/buscar", methods=["GET"])
def buscar_en_red_aliada():
    """Consulta en tiempo real la API REST del sistema aliado (Pepito Rico SaaS) con auditoría."""
    db = get_db()
    q = (request.args.get("q") or "").strip()
    usuario = request.headers.get("X-User", "Caja/Clientes")

    if not q:
        ep_suffix = "?limit=10"
        status, resp, ms = _pepito_request(ep_suffix, method="GET")
    elif q.isdigit() and len(q) in (8, 11):
        ep_suffix = f"/{urllib.parse.quote(q)}"
        status, resp, ms = _pepito_request(ep_suffix, method="GET")
    else:
        query_str = urllib.parse.urlencode({"search": q, "limit": 15})
        ep_suffix = f"?{query_str}"
        status, resp, ms = _pepito_request(ep_suffix, method="GET")

    if status == 404:
        _registrar_auditoria_api(db, "PEPITO_RICO_CLIENTES", ep_suffix, "GET", 404, True, ms, 0, "Sin coincidencias en Red Aliada", usuario)
        return jsonify({"success": True, "source": "Pepito Rico SaaS", "items": [], "tiempo_ms": ms}), 200

    if status >= 500:
        msg_err = resp.get("message", "El servidor del sistema aliado no respondió a tiempo.")
        _registrar_auditoria_api(db, "PEPITO_RICO_CLIENTES", ep_suffix, "GET", status, False, ms, 0, msg_err, usuario)
        return jsonify({"error": msg_err}), 503

    if status in (401, 403):
        _registrar_auditoria_api(db, "PEPITO_RICO_CLIENTES", ep_suffix, "GET", status, False, ms, 0, "API Key inválida", usuario)
        return jsonify({"error": "Autenticación rechazada por el sistema aliado (API Key inválida)."}), 502

    raw_data = resp.get("data")
    items = []
    if isinstance(raw_data, list):
        items = [_normalizar_cliente_pepito(x) for x in raw_data if x]
    elif isinstance(raw_data, dict):
        norm = _normalizar_cliente_pepito(raw_data)
        if norm:
            items = [norm]

    items = [i for i in items if i and i.get("numero_documento")]
    _registrar_auditoria_api(
        db, "PEPITO_RICO_CLIENTES", ep_suffix, "GET", status, True, ms, len(items),
        f"Consulta exitosa ({len(items)} registros encontrados)", usuario
    )
    return jsonify({
        "success": True,
        "source": "Pepito Rico SaaS",
        "tiempo_ms": ms,
        "items": items
    }), 200


@clientes_bp.route("/api/clientes/red-aliada/importar", methods=["POST"])
def importar_cliente_aliado():
    """Persiste un cliente externo usando sp_sincronizar_clientes_externos marcándolo como RED_ALIADA."""
    db = get_db()
    try:
        data = request.json or {}
        num_doc = str(data.get("numero_documento", "")).strip()
        nombre = str(data.get("nombre") or data.get("nombres_razon_social", "")).strip()
        tipo_doc = str(data.get("tipo_documento", "DNI")).strip().upper()
        telefono = str(data.get("telefono", "")).strip()

        if not num_doc or not nombre:
            return jsonify({"error": "Documento y nombre son requeridos para importar."}), 400

        lote = [{
            "tipo_documento": tipo_doc,
            "numero_documento": num_doc,
            "nombre": nombre,
            "telefono": telefono
        }]
        res = db.execute(
            text("CALL sp_sincronizar_clientes_externos(:sistema, CAST(:detalles AS jsonb), 0, 0, NULL)"),
            {"sistema": "Pepito Rico SaaS", "detalles": json.dumps(lote)}
        ).fetchone()
        db.commit()

        msg = res[2] if res and len(res) > 2 else "Cliente importado desde Red Aliada exitosamente"
        return jsonify({
            "message": msg,
            "numero_documento": num_doc,
            "nombre": nombre,
            "telefono": telefono
        }), 201

    except Exception as e:
        db.rollback()
        return jsonify({"error": f"Error al importar cliente: {str(e)}"}), 500


@clientes_bp.route("/api/clientes/red-aliada/sincronizar-masivo", methods=["POST"])
def sincronizar_masivo_red_aliada():
    """
    Proceso ETL 100% Backend: Extrae de forma paginada todos los clientes de Pepito Rico SaaS
    (100, 500 o más), filtra solo los campos requeridos y los persiste en lote en Supabase.
    """
    db = get_db()
    usuario = request.headers.get("X-User", "Administrador")
    t_inicio = time.perf_counter()

    limit_por_pagina = 100
    offset = 0
    max_paginas = 50  # Hasta 5,000 clientes por ejecución
    todos_normalizados = []
    ultimo_status = 200

    try:
        for _ in range(max_paginas):
            ep_suffix = f"?limit={limit_por_pagina}&offset={offset}"
            status, resp, _ = _pepito_request(ep_suffix, method="GET", timeout=10)
            ultimo_status = status

            if status >= 500 or status in (401, 403):
                ms_total = round((time.perf_counter() - t_inicio) * 1000.0, 2)
                err_msg = resp.get("message", f"Error HTTP {status} en sistema aliado")
                _registrar_auditoria_api(db, "PEPITO_RICO_CLIENTES", "/api/v1/clientes (BATCH)", "SYNC_BATCH", status, False, ms_total, 0, err_msg, usuario)
                return jsonify({"error": err_msg}), 503 if status >= 500 else 502

            raw_data = resp.get("data") or []
            if not isinstance(raw_data, list) or len(raw_data) == 0:
                break

            for item in raw_data:
                norm = _normalizar_cliente_pepito(item)
                if norm and norm.get("numero_documento") and norm.get("nombre"):
                    todos_normalizados.append(norm)

            meta = resp.get("meta") or {}
            total_remoto = meta.get("total")
            offset += len(raw_data)
            if total_remoto is not None and offset >= int(total_remoto):
                break
            if len(raw_data) < limit_por_pagina:
                break

        if not todos_normalizados:
            ms_total = round((time.perf_counter() - t_inicio) * 1000.0, 2)
            _registrar_auditoria_api(db, "PEPITO_RICO_CLIENTES", "/api/v1/clientes (BATCH)", "SYNC_BATCH", ultimo_status, True, ms_total, 0, "0 clientes encontrados en Red Aliada", usuario)
            return jsonify({
                "message": "No hay clientes externos nuevos para sincronizar.",
                "insertados": 0,
                "actualizados": 0,
                "total_procesados": 0,
                "tiempo_ms": ms_total
            }), 200

        # Persistir todo el lote atómicamente mediante Stored Procedure
        sp_res = db.execute(
            text("CALL sp_sincronizar_clientes_externos(:sistema, CAST(:detalles AS jsonb), 0, 0, NULL)"),
            {"sistema": "Pepito Rico SaaS", "detalles": json.dumps(todos_normalizados)}
        ).fetchone()
        db.commit()

        insertados = int(sp_res[0]) if sp_res else 0
        actualizados = int(sp_res[1]) if sp_res and len(sp_res) > 1 else 0
        msg_sp = sp_res[2] if sp_res and len(sp_res) > 2 else "Sincronización masiva completada"
        ms_total = round((time.perf_counter() - t_inicio) * 1000.0, 2)

        _registrar_auditoria_api(
            db, "PEPITO_RICO_CLIENTES", "/api/v1/clientes (BATCH)", "SYNC_BATCH",
            ultimo_status, True, ms_total, len(todos_normalizados),
            f"{msg_sp} (Total leídos: {len(todos_normalizados)})", usuario
        )

        return jsonify({
            "message": msg_sp,
            "insertados": insertados,
            "actualizados": actualizados,
            "total_procesados": len(todos_normalizados),
            "tiempo_ms": ms_total
        }), 200

    except Exception as e:
        db.rollback()
        ms_total = round((time.perf_counter() - t_inicio) * 1000.0, 2)
        _registrar_auditoria_api(db, "PEPITO_RICO_CLIENTES", "/api/v1/clientes (BATCH)", "SYNC_BATCH", 500, False, ms_total, 0, str(e), usuario)
        return jsonify({"error": f"Error en sincronización masiva: {str(e)}"}), 500


@clientes_bp.route("/api/apis/auditoria", methods=["GET"])
def get_auditoria_apis():
    """Retorna métricas de monitoreo y trazabilidad de auditoría de APIs desde Supabase."""
    db = get_db()
    try:
        api_nombre = request.args.get("api") or None
        limit = request.args.get("limit", default=40, type=int)

        m = db.execute(
            text("SELECT * FROM fn_metricas_apis(:api)"),
            {"api": api_nombre}
        ).mappings().fetchone()

        logs = db.execute(
            text("SELECT * FROM fn_listar_auditoria_apis(:api, :lim)"),
            {"api": api_nombre, "lim": limit}
        ).mappings().all()

        metricas = {
            "total_llamadas": int(m["total_llamadas"]) if m else 0,
            "llamadas_exitosas": int(m["llamadas_exitosas"]) if m else 0,
            "llamadas_fallidas": int(m["llamadas_fallidas"]) if m else 0,
            "tasa_exito": float(m["tasa_exito"]) if m else 100.0,
            "latencia_promedio_ms": float(m["latencia_promedio_ms"]) if m else 0.0,
            "total_registros_sincronizados": int(m["total_registros_sincronizados"]) if m else 0,
            "ultima_ejecucion": _format_dt_pe(m["ultima_ejecucion"]) if m and m["ultima_ejecucion"] else "Nunca"
        }

        logs_list = [{
            "id_log": r["id_log"],
            "api_nombre": r["api_nombre"],
            "endpoint": r["endpoint"],
            "metodo": r["metodo"],
            "estado_http": r["estado_http"],
            "exito": bool(r["exito"]),
            "tiempo_ms": round(float(r["tiempo_ms"] or 0.0), 1),
            "registros_procesados": int(r["registros_procesados"] or 0),
            "mensaje_resultado": r["mensaje_resultado"] or "",
            "usuario_ejecutor": r["usuario_ejecutor"] or "Sistema",
            "fecha_ejecucion": _format_dt_pe(r["fecha_ejecucion"])
        } for r in logs]

        return jsonify({"metricas": metricas, "logs": logs_list}), 200

    except Exception as e:
        return jsonify({"error": f"Error al obtener auditoría de APIs: {str(e)}"}), 500
