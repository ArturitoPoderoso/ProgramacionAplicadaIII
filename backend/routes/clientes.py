import os
import json
import urllib.request
import urllib.parse
import urllib.error
from flask import Blueprint, request, jsonify
from sqlalchemy import text
from database import get_db

clientes_bp = Blueprint("clientes", __name__)

PEPITO_API_URL = os.getenv("PEPITO_API_URL", "https://pepitoricosaas.duckdns.org/api/v1/clientes")
PEPITO_API_KEY = os.getenv("PEPITO_API_KEY", "tuntunsajur")


def _pepito_request(endpoint_suffix="", method="GET", payload=None, timeout=6):
    """Realiza peticiones HTTP seguras al Web Service REST de Pepito Rico SaaS."""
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

    req = urllib.request.Request(url, data=data_bytes, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read().decode("utf-8")
            return resp.status, json.loads(raw) if raw else {}
    except urllib.error.HTTPError as e:
        raw_err = e.read().decode("utf-8", errors="ignore")
        try:
            err_json = json.loads(raw_err)
        except Exception:
            err_json = {"message": raw_err}
        return e.code, err_json
    except Exception as e:
        return 503, {"message": f"Sin conexión con Red Aliada: {str(e)}"}


def _normalizar_cliente_pepito(item):
    """Adapta la estructura JSON de Pepito Rico al formato estándar de Sistema Jesmi."""
    if not isinstance(item, dict):
        return None
    return {
        "origen": "RED_ALIADA",
        "aliado_nombre": "Pepito Rico SaaS",
        "id_externo": item.get("idCliente"),
        "tipo_documento": (item.get("tipoDocumento") or "DNI").upper(),
        "numero_documento": str(item.get("numeroDocumento") or "").strip(),
        "nombre": str(item.get("nombreRazonSocial") or "").strip(),
        "nombres_razon_social": str(item.get("nombreRazonSocial") or "").strip(),
        "telefono": str(item.get("telefono") or "").strip(),
        "email": item.get("email") or "",
        "direccion": item.get("direccion") or "",
        "notas": item.get("notasPreferencia") or ""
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
                "fecha_registro": r.fecha_registro.strftime("%Y-%m-%d %H:%M") if r.fecha_registro else ""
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
            st_code, ext_resp = _pepito_request("", method="POST", payload=ext_payload)
            if st_code in (200, 201):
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
    """Consulta en tiempo real la API REST del sistema aliado (Pepito Rico SaaS)."""
    q = (request.args.get("q") or "").strip()
    if not q:
        # Si no hay criterio, traer los primeros 10 registros recientes del aliado
        status, resp = _pepito_request("?limit=10", method="GET")
    elif q.isdigit() and len(q) in (8, 11):
        # Búsqueda exacta por documento (DNI o RUC)
        status, resp = _pepito_request(f"/{urllib.parse.quote(q)}", method="GET")
        if status == 404:
            return jsonify({"success": True, "source": "Pepito Rico SaaS", "items": []}), 200
    else:
        # Búsqueda por texto (nombre / razón social)
        query_str = urllib.parse.urlencode({"search": q, "limit": 15})
        status, resp = _pepito_request(f"?{query_str}", method="GET")

    if status >= 500:
        return jsonify({"error": resp.get("message", "El servidor del sistema aliado no respondió a tiempo.")}), 503

    if status == 401 or status == 403:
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
    return jsonify({
        "success": True,
        "source": "Pepito Rico SaaS",
        "items": items
    }), 200


@clientes_bp.route("/api/clientes/red-aliada/importar", methods=["POST"])
def importar_cliente_aliado():
    """Persiste en Supabase un cliente traído desde la API aliada usando el Stored Procedure sp_guardar_cliente."""
    db = get_db()
    try:
        data = request.json or {}
        num_doc = str(data.get("numero_documento", "")).strip()
        nombre = str(data.get("nombre") or data.get("nombres_razon_social", "")).strip()
        tipo_doc = str(data.get("tipo_documento", "DNI")).strip().upper()
        telefono = str(data.get("telefono", "")).strip()

        if not num_doc or not nombre:
            return jsonify({"error": "Documento y nombre son requeridos para importar."}), 400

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
        msg = res[1] if res and len(res) > 1 else "Cliente importado desde Red Aliada exitosamente"

        return jsonify({
            "message": msg,
            "id_cliente": id_final,
            "numero_documento": num_doc,
            "nombre": nombre,
            "telefono": telefono
        }), 201

    except Exception as e:
        db.rollback()
        err_msg = str(e)
        if "ya está registrado" in err_msg:
            clean_err = err_msg.split("CONTEXT:")[0].replace("pgcode: P0001", "").strip()
            return jsonify({"error": clean_err}), 400
        return jsonify({"error": f"Error al importar cliente: {err_msg}"}), 500
