// Modulo para la administracion de clientes del sistema

let listaClientesCache = [];
let resultadosAliadosCache = [];
let _debounceAliadoTimer = null;
let filtroOrigenClientes = 'TODOS';

// Carga los clientes desde la API y actualiza la tabla y tarjetas de resumen
async function cargarClientes() {
    try {
        const baseUrl = window.API_BASE_URL || 'http://localhost:8000/api';
        const res = await fetch(`${baseUrl}/clientes`);
        if (!res.ok) throw new Error('Error al consultar clientes');

        listaClientesCache = await res.json();
        renderizarTablaClientes(listaClientesCache);
        actualizarEstadisticasClientes(listaClientesCache);
    } catch (err) {
        console.error('Error cargando clientes:', err);
        if (window.Toast) Toast.error('No se pudo cargar la lista de clientes.');
    }
}

// Dibuja las filas de la tabla de clientes en el DOM
function renderizarTablaClientes(clientes) {
    const tbody = document.getElementById('clientes-tbody');
    if (!tbody) return;

    if (!clientes || clientes.length === 0) {
        tbody.innerHTML = `
            <tr>
                <td colspan="4" style="text-align: center; padding: 40px; color: #94a3b8;">
                    <i class="ph-fill ph-users" style="font-size: 2.2rem; display: block; margin-bottom: 8px;"></i>
                    No se encontraron clientes registrados.
                </td>
            </tr>
        `;
        return;
    }

    tbody.innerHTML = clientes.map(c => {
        const badgeColor = c.tipo_documento === 'RUC' ? '#d97706' : '#0284c7';
        const badgeBg = c.tipo_documento === 'RUC' ? '#fef3c7' : '#e0f2fe';
        const esExterno = (c.origen === 'RED_ALIADA');
        const origenBadge = esExterno
            ? `<span title="Sincronizado: ${c.fecha_sincronizacion || 'Reciente'}" style="background: #dcfce7; color: #15803d; border: 1px solid #bbf7d0; font-size: 0.74rem; font-weight: 700; padding: 3px 9px; border-radius: 999px; display: inline-flex; align-items: center; gap: 4px;"><i class="ph-bold ph-globe"></i> ${c.sistema_origen || 'Pepito Rico'}</span>`
            : `<span style="background: #eff6ff; color: #1d4ed8; border: 1px solid #bfdbfe; font-size: 0.74rem; font-weight: 700; padding: 3px 9px; border-radius: 999px; display: inline-flex; align-items: center; gap: 4px;"><i class="ph-bold ph-storefront"></i> Local (Jesmi)</span>`;

        return `
            <tr style="border-bottom: 1px solid #f1f5f9; transition: background 0.15s;" onmouseover="this.style.background='#f8fafc'" onmouseout="this.style.background='white'">
                <td style="padding: 14px 16px;">
                    <span style="font-size: 0.72rem; font-weight: 700; padding: 2px 7px; border-radius: 4px; background: ${badgeBg}; color: ${badgeColor}; margin-right: 6px;">
                        ${c.tipo_documento || 'DNI'}
                    </span>
                    <span style="font-family: monospace; font-weight: 700; color: #0f172a;">${c.numero_documento}</span>
                </td>
                <td style="padding: 14px 16px; font-weight: 600; color: #1e293b;">
                    ${c.nombre || c.nombres_razon_social}
                </td>
                <td style="padding: 14px 16px; color: #475569; font-size: 0.88rem;">
                    ${c.telefono ? `<i class="ph ph-phone" style="color: #64748b; margin-right: 4px;"></i>${c.telefono}` : '<span style="color:#cbd5e1;">---</span>'}
                </td>
                <td style="padding: 14px 16px; white-space: nowrap;">
                    ${origenBadge}
                </td>
            </tr>
        `;
    }).join('');
}

// Calcula y muestra las tarjetas de total, personas y empresas
function actualizarEstadisticasClientes(clientes) {
    const elTotal = document.getElementById('cli-stat-total');
    const elDni = document.getElementById('cli-stat-dni');
    const elRuc = document.getElementById('cli-stat-ruc');

    if (elTotal) elTotal.innerText = clientes.length;
    if (elDni) elDni.innerText = clientes.filter(c => c.tipo_documento === 'DNI').length;
    if (elRuc) elRuc.innerText = clientes.filter(c => c.tipo_documento === 'RUC').length;
}

// Filtra la tabla localmente segun el texto ingresado y el origen seleccionado
function setFiltroOrigenClientes(origen) {
    filtroOrigenClientes = origen || 'TODOS';
    ['TODOS', 'LOCAL', 'RED_ALIADA'].forEach(o => {
        const btn = document.getElementById(`btn-filtro-origen-${o}`);
        if (!btn) return;
        if (o === filtroOrigenClientes) {
            btn.style.background = '#0284c7';
            btn.style.color = 'white';
            btn.style.borderColor = '#0284c7';
        } else {
            btn.style.background = 'white';
            btn.style.color = '#475569';
            btn.style.borderColor = '#cbd5e1';
        }
    });
    filtrarClientes();
}

function filtrarClientes() {
    const input = document.getElementById('clientes-search-input');
    const term = input ? input.value.trim().toLowerCase() : '';

    if (!term) {
        cerrarResultadosRedAliada();
    }

    const filtrados = listaClientesCache.filter(c => {
        if (filtroOrigenClientes !== 'TODOS' && (c.origen || 'LOCAL') !== filtroOrigenClientes) {
            return false;
        }
        if (!term) return true;
        const nom = (c.nombre || c.nombres_razon_social || '').toLowerCase();
        return (c.numero_documento && c.numero_documento.toLowerCase().includes(term)) ||
               nom.includes(term) ||
               (c.telefono && c.telefono.toLowerCase().includes(term));
    });

    renderizarTablaClientes(filtrados);

    // Búsqueda automática inteligente si ingresa DNI/RUC completo no encontrado localmente
    if (term && filtrados.length === 0 && /^\d{8}$|^\d{11}$/.test(term)) {
        clearTimeout(_debounceAliadoTimer);
        _debounceAliadoTimer = setTimeout(() => {
            buscarEnRedAliada(term, true);
        }, 450);
    }
}

// Ajusta los placeholders y limites segun el tipo de documento seleccionado
function onCambioTipoDocumentoCliente() {
    const tipo = document.getElementById('cli-tipo-doc').value;
    const inputDoc = document.getElementById('cli-numero-doc');
    if (!inputDoc) return;

    if (tipo === 'DNI') {
        inputDoc.maxLength = 8;
        inputDoc.placeholder = 'Ej: 71234567';
    } else if (tipo === 'RUC') {
        inputDoc.maxLength = 11;
        inputDoc.placeholder = 'Ej: 20601234567';
    } else {
        inputDoc.maxLength = 12;
        inputDoc.placeholder = 'N° de Carnet';
    }
}

// Abre el modal para crear un cliente nuevo con los campos vacios
function abrirModalCrearCliente() {
    document.getElementById('edit-cliente-id').value = '';
    document.getElementById('modal-cliente-title').innerHTML = '<i class="ph-fill ph-user-plus"></i> Registrar Nuevo Cliente';
    document.getElementById('cli-tipo-doc').value = 'DNI';
    document.getElementById('cli-numero-doc').value = '';
    document.getElementById('cli-nombre').value = '';
    document.getElementById('cli-telefono').value = '';
    const elCorreo = document.getElementById('cli-correo');
    if (elCorreo) elCorreo.value = '';
    const elDir = document.getElementById('cli-direccion');
    if (elDir) elDir.value = '';
    const banner = document.getElementById('cli-aliado-info-banner');
    if (banner) banner.style.display = 'none';
    const syncWrap = document.getElementById('cli-sync-aliado-wrap');
    if (syncWrap) syncWrap.style.display = 'flex';
    const syncChk = document.getElementById('cli-sync-aliado');
    if (syncChk) syncChk.checked = false;
    onCambioTipoDocumentoCliente();

    if (typeof openModal === 'function') {
        openModal('modal-cliente');
    } else {
        const m = document.getElementById('modal-cliente');
        if (m) m.classList.add('active');
    }
}

// Abre el modal cargando los datos del cliente para modificarlos
function abrirModalEditarCliente(idCliente) {
    const cliente = listaClientesCache.find(c => c.id_cliente === idCliente);
    if (!cliente) return;

    document.getElementById('edit-cliente-id').value = cliente.id_cliente;
    document.getElementById('modal-cliente-title').innerHTML = '<i class="ph-fill ph-pencil-simple"></i> Editar Información del Cliente';
    document.getElementById('cli-tipo-doc').value = cliente.tipo_documento || 'DNI';
    document.getElementById('cli-numero-doc').value = cliente.numero_documento || '';
    document.getElementById('cli-nombre').value = cliente.nombre || cliente.nombres_razon_social || '';
    document.getElementById('cli-telefono').value = cliente.telefono || '';
    const banner = document.getElementById('cli-aliado-info-banner');
    if (banner) banner.style.display = 'none';
    const syncWrap = document.getElementById('cli-sync-aliado-wrap');
    if (syncWrap) syncWrap.style.display = 'none';
    onCambioTipoDocumentoCliente();

    if (typeof openModal === 'function') {
        openModal('modal-cliente');
    } else {
        const m = document.getElementById('modal-cliente');
        if (m) m.classList.add('active');
    }
}

// Valida el formulario y guarda los cambios en el servidor
async function guardarCliente() {
    const idCliente = document.getElementById('edit-cliente-id').value;
    const tipoDoc = document.getElementById('cli-tipo-doc').value;
    const numDoc = document.getElementById('cli-numero-doc').value.trim();
    const nombre = document.getElementById('cli-nombre').value.trim();
    const telefono = document.getElementById('cli-telefono').value.trim();

    if (!numDoc) {
        if (window.Toast) Toast.error('El número de documento es obligatorio.');
        return;
    }

    if (!nombre) {
        if (window.Toast) Toast.error('El nombre o razón social es obligatorio.');
        return;
    }

    if (tipoDoc === 'DNI' && (!/^\d{8}$/.test(numDoc))) {
        if (window.Toast) Toast.error('El DNI debe tener exactamente 8 dígitos numéricos.');
        return;
    }

    if (tipoDoc === 'RUC' && (!/^\d{11}$/.test(numDoc) || (!numDoc.startsWith('10') && !numDoc.startsWith('20')))) {
        if (window.Toast) Toast.error('El RUC debe tener 11 dígitos y empezar con 10 o 20.');
        return;
    }

    const syncChk = document.getElementById('cli-sync-aliado');
    const isEdit = Boolean(idCliente);

    const payload = {
        tipo_documento: tipoDoc,
        numero_documento: numDoc,
        nombre: nombre,
        nombres_razon_social: nombre,
        telefono: telefono,
        sync_aliado: (!isEdit && syncChk) ? syncChk.checked : false
    };

    const baseUrl = window.API_BASE_URL || 'http://localhost:8000/api';
    const url = isEdit ? `${baseUrl}/clientes/${idCliente}` : `${baseUrl}/clientes`;
    const method = isEdit ? 'PUT' : 'POST';

    const btn = document.getElementById('btn-guardar-cliente');
    if (btn) btn.disabled = true;

    try {
        const res = await fetch(url, {
            method: method,
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify(payload)
        });

        const data = await res.json();
        if (!res.ok) throw new Error(data.error || 'Error al guardar el cliente');

        let successMsg = isEdit ? 'Cliente actualizado con éxito' : 'Cliente registrado con éxito';
        if (data.sync_msg) successMsg += ` (${data.sync_msg})`;
        if (window.Toast) Toast.success(successMsg);

        if (typeof closeModal === 'function') {
            closeModal('modal-cliente');
        } else {
            const m = document.getElementById('modal-cliente');
            if (m) m.classList.remove('active');
        }

        await cargarClientes();
    } catch (err) {
        console.error('Error guardando cliente:', err);
        if (window.Toast) Toast.error(err.message);
    } finally {
        if (btn) btn.disabled = false;
    }
}

// Elimina el cliente tras confirmacion del usuario
async function eliminarCliente(idCliente, nombreCliente) {
    if (!confirm(`¿Estás seguro de eliminar a "${nombreCliente}" del directorio de clientes?`)) {
        return;
    }

    const baseUrl = window.API_BASE_URL || 'http://localhost:8000/api';
    try {
        const res = await fetch(`${baseUrl}/clientes/${idCliente}`, {
            method: 'DELETE'
        });
        const data = await res.json();
        if (!res.ok) throw new Error(data.error || 'Error al eliminar cliente');

        if (window.Toast) Toast.success('Cliente eliminado correctamente');
        await cargarClientes();
    } catch (err) {
        console.error('Error eliminando cliente:', err);
        if (window.Toast) Toast.error(err.message);
    }
}

// Exponer funciones en window para que los botones onclick funcionen
window.cargarClientes = cargarClientes;
window.renderizarTablaClientes = renderizarTablaClientes;
window.filtrarClientes = filtrarClientes;
window.onCambioTipoDocumentoCliente = onCambioTipoDocumentoCliente;
window.abrirModalCrearCliente = abrirModalCrearCliente;
window.abrirModalEditarCliente = abrirModalEditarCliente;
window.guardarCliente = guardarCliente;
window.eliminarCliente = eliminarCliente;

// Escuchar eventos globales del sistema para reactividad asincrona
if (window.EventBus) {
    window.EventBus.on('cliente:registrado', () => {
        const sec = document.getElementById('section-clientes');
        if (sec && sec.style.display !== 'none') {
            cargarClientes();
        }
    });
}


// ==============================================================================
// INTEROPERABILIDAD B2B: RED ALIADA (Pepito Rico SaaS)
// ==============================================================================

function buscarEnRedAliadaManual() {
    const input = document.getElementById('clientes-search-input');
    const q = input ? input.value.trim() : '';
    buscarEnRedAliada(q, false);
}

async function buscarEnRedAliada(termino, silencioso = false) {
    const container = document.getElementById('clientes-aliados-container');
    const tbody = document.getElementById('clientes-aliados-tbody');
    const btn = document.getElementById('btn-buscar-red-aliada');
    if (!container || !tbody) return;

    if (btn) {
        btn.disabled = true;
        btn.innerHTML = '<i class="ph ph-spinner ph-spin"></i> Consultando...';
    }

    try {
        const baseUrl = window.API_BASE_URL || 'http://localhost:8000/api';
        const url = `${baseUrl}/clientes/red-aliada/buscar?q=${encodeURIComponent(termino || '')}`;
        const res = await fetch(url);
        const data = await res.json();

        if (!res.ok) throw new Error(data.error || 'No se pudo consultar la Red Aliada');

        resultadosAliadosCache = data.items || [];

        if (resultadosAliadosCache.length === 0) {
            if (!silencioso && window.Toast) {
                Toast.info('No se encontraron coincidencias en Pepito Rico SaaS.');
            }
            if (silencioso) {
                container.style.display = 'none';
                return;
            }
            tbody.innerHTML = `
                <tr>
                    <td colspan="4" style="text-align: center; padding: 20px; color: #64748b; font-size: 0.86rem;">
                        No se encontraron clientes en Pepito Rico SaaS para "${termino || 'búsqueda'}".
                    </td>
                </tr>
            `;
            container.style.display = 'block';
            return;
        }

        const docsLocales = new Set(listaClientesCache.map(c => String(c.numero_documento || '').trim()));

        tbody.innerHTML = resultadosAliadosCache.map((c, idx) => {
            const yaExiste = docsLocales.has(String(c.numero_documento || '').trim());
            const badgeColor = c.tipo_documento === 'RUC' ? '#d97706' : '#0284c7';
            const badgeBg = c.tipo_documento === 'RUC' ? '#fef3c7' : '#e0f2fe';

            return `
                <tr style="border-bottom: 1px solid #f1f5f9;">
                    <td style="padding: 12px 14px; white-space: nowrap;">
                        <span style="font-size: 0.72rem; font-weight: 700; padding: 2px 7px; border-radius: 4px; background: ${badgeBg}; color: ${badgeColor}; margin-right: 6px;">
                            ${c.tipo_documento || 'DNI'}
                        </span>
                        <span style="font-family: monospace; font-weight: 700; color: #0f172a;">${c.numero_documento}</span>
                    </td>
                    <td style="padding: 12px 14px; font-weight: 700; color: #0f172a;">
                        ${c.nombre}
                    </td>
                    <td style="padding: 12px 14px; font-size: 0.84rem; color: #475569;">
                        ${c.telefono ? `<i class="ph ph-phone" style="color: #64748b; margin-right: 4px;"></i>${c.telefono}` : '<span style="color:#cbd5e1;">---</span>'}
                    </td>
                    <td style="padding: 12px 14px; text-align: right; white-space: nowrap;">
                        ${yaExiste
                            ? `<span style="background: #dcfce7; color: #166534; font-size: 0.76rem; font-weight: 700; padding: 5px 10px; border-radius: 6px; display: inline-flex; align-items: center; gap: 4px;"><i class="ph-bold ph-check"></i> Ya en Jesmi</span>`
                            : `<button type="button" onclick="importarClienteRedAliada(${idx})" style="background: #16a34a; color: white; border: none; padding: 6px 12px; border-radius: 6px; font-size: 0.8rem; font-weight: 700; cursor: pointer; display: inline-flex; align-items: center; gap: 5px;">
                                <i class="ph-bold ph-download-simple"></i> Importar a Jesmi
                               </button>`
                        }
                    </td>
                </tr>
            `;
        }).join('');

        container.style.display = 'block';
    } catch (err) {
        console.error('Error consultando Red Aliada:', err);
        if (!silencioso && window.Toast) Toast.error(err.message);
    } finally {
        if (btn) {
            btn.disabled = false;
            btn.innerHTML = '<i class="ph-bold ph-plugs-connected"></i> Red Aliada';
        }
    }
}

async function importarClienteRedAliada(idx) {
    const cli = resultadosAliadosCache[idx];
    if (!cli) return;

    const baseUrl = window.API_BASE_URL || 'http://localhost:8000/api';
    try {
        const res = await fetch(`${baseUrl}/clientes/red-aliada/importar`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({
                tipo_documento: cli.tipo_documento,
                numero_documento: cli.numero_documento,
                nombre: cli.nombre,
                telefono: cli.telefono
            })
        });
        const data = await res.json();
        if (!res.ok) throw new Error(data.error || 'Error al importar cliente');

        if (window.Toast) Toast.success(`"${cli.nombre}" importado a Jesmi exitosamente`);
        await cargarClientes();

        // Actualizar botones en la tabla aliada
        const input = document.getElementById('clientes-search-input');
        await buscarEnRedAliada(input ? input.value.trim() : '', true);
    } catch (err) {
        console.error('Error importando cliente:', err);
        if (window.Toast) Toast.error(err.message);
    }
}

function cerrarResultadosRedAliada() {
    const container = document.getElementById('clientes-aliados-container');
    if (container) container.style.display = 'none';
}

async function autocompletarDesdeRedAliada() {
    const inputDoc = document.getElementById('cli-numero-doc');
    const btn = document.getElementById('btn-autocompletar-aliado');
    const banner = document.getElementById('cli-aliado-info-banner');
    const doc = inputDoc ? inputDoc.value.trim() : '';

    if (!doc || doc.length < 8) {
        if (window.Toast) Toast.warning('Ingresa un DNI (8 dígitos) o RUC (11 dígitos) para consultar.');
        return;
    }

    if (btn) {
        btn.disabled = true;
        btn.innerHTML = '<i class="ph ph-spinner ph-spin"></i>';
    }

    try {
        const baseUrl = window.API_BASE_URL || 'http://localhost:8000/api';
        const res = await fetch(`${baseUrl}/clientes/red-aliada/buscar?q=${encodeURIComponent(doc)}`);
        const data = await res.json();
        if (!res.ok) throw new Error(data.error || 'Error consultando Red Aliada');

        const items = data.items || [];
        if (items.length === 0) {
            if (banner) banner.style.display = 'none';
            if (window.Toast) Toast.info('Documento no encontrado en Pepito Rico SaaS.');
            return;
        }

        const c = items[0];
        const elTipo = document.getElementById('cli-tipo-doc');
        const elNom = document.getElementById('cli-nombre');
        const elTel = document.getElementById('cli-telefono');
        const syncChk = document.getElementById('cli-sync-aliado');

        if (elTipo && c.tipo_documento) elTipo.value = c.tipo_documento;
        if (elNom && c.nombre) elNom.value = c.nombre;
        if (elTel && c.telefono) elTel.value = c.telefono;
        if (syncChk) syncChk.checked = false;

        if (banner) {
            banner.innerHTML = `<strong><i class="ph-bold ph-check-circle"></i> Autocompletado desde Pepito Rico SaaS:</strong> Datos cargados (${c.tipo_documento}: ${c.numero_documento}).`;
            banner.style.display = 'block';
        }
        if (window.Toast) Toast.success('Datos cargados desde Red Aliada');
    } catch (err) {
        if (window.Toast) Toast.error(err.message);
    } finally {
        if (btn) {
            btn.disabled = false;
            btn.innerHTML = '<i class="ph-fill ph-lightning"></i> Aliado';
        }
    }
}

window.buscarEnRedAliadaManual = buscarEnRedAliadaManual;
window.buscarEnRedAliada = buscarEnRedAliada;
window.importarClienteRedAliada = importarClienteRedAliada;
window.cerrarResultadosRedAliada = cerrarResultadosRedAliada;
window.autocompletarDesdeRedAliada = autocompletarDesdeRedAliada;


// ==============================================================================
// SINCRONIZACIÓN MASIVA (ETL BACKEND) Y MONITOREO / AUDITORÍA DE API
// ==============================================================================

async function sincronizarMasivoRedAliada(desdeMonitor = false) {
    const btn = document.getElementById('btn-sync-masivo-aliado');
    if (btn) {
        btn.disabled = true;
        btn.innerHTML = '<i class="ph ph-spinner ph-spin"></i> Sincronizando...';
    }

    try {
        const u = JSON.parse(localStorage.getItem('user')) || {};
        const userName = `${u.first_name || ''} ${u.last_name || ''}`.trim() || u.username || 'Administrador';
        const baseUrl = window.API_BASE_URL || 'http://localhost:8000/api';

        const res = await fetch(`${baseUrl}/clientes/red-aliada/sincronizar-masivo`, {
            method: 'POST',
            headers: {
                'Content-Type': 'application/json',
                'X-User': userName
            }
        });
        const data = await res.json();
        if (!res.ok) throw new Error(data.error || 'Error en sincronización masiva');

        if (window.Toast) {
            Toast.success(`${data.message} (${data.tiempo_ms} ms)`);
        }

        await cargarClientes();
        filtrarClientes();
        if (desdeMonitor) {
            await cargarAuditoriaApis();
        }
    } catch (err) {
        console.error('Error sync masivo:', err);
        if (window.Toast) Toast.error(err.message);
    } finally {
        if (btn) {
            btn.disabled = false;
            btn.innerHTML = '<i class="ph-bold ph-arrows-clockwise"></i> Sincronizar Todo';
        }
    }
}

let _apiMonitorActual = 'PEPITO_RICO_CLIENTES';

function cambiarApiMonitor(apiNombre) {
    _apiMonitorActual = apiNombre || 'PEPITO_RICO_CLIENTES';
    ['PEPITO_RICO_CLIENTES', 'SUNAT_FACTURACION'].forEach(a => {
        const btn = document.getElementById(`tab-mon-${a}`);
        if (!btn) return;
        if (a === _apiMonitorActual) {
            btn.style.background = '#0284c7';
            btn.style.color = 'white';
            btn.style.borderColor = '#0284c7';
        } else {
            btn.style.background = 'white';
            btn.style.color = '#475569';
            btn.style.borderColor = '#cbd5e1';
        }
    });
    cargarAuditoriaApis();
}

async function abrirMonitorApiClientes() {
    if (typeof openModal === 'function') {
        openModal('modal-monitor-api');
    } else {
        const m = document.getElementById('modal-monitor-api');
        if (m) m.classList.add('active');
    }
    await cargarAuditoriaApis();
}

async function abrirMonitorSunat() {
    if (typeof openModal === 'function') {
        openModal('modal-monitor-api');
    } else {
        const m = document.getElementById('modal-monitor-api');
        if (m) m.classList.add('active');
    }
    cambiarApiMonitor('SUNAT_FACTURACION');
}

async function cargarAuditoriaApis() {
    const tbody = document.getElementById('api-mon-tbody');
    if (tbody) {
        tbody.innerHTML = '<tr><td colspan="7" style="text-align:center; padding:24px; color:#64748b;">Cargando métricas y trazabilidad...</td></tr>';
    }

    try {
        const baseUrl = window.API_BASE_URL || 'http://localhost:8000/api';
        const res = await fetch(`${baseUrl}/apis/auditoria?api=${encodeURIComponent(_apiMonitorActual)}&limit=30`);
        const data = await res.json();
        if (!res.ok) throw new Error(data.error || 'Error cargando auditoría');

        const m = data.metricas || {};
        const elTot = document.getElementById('api-mon-total');
        const elExi = document.getElementById('api-mon-exito');
        const elLat = document.getElementById('api-mon-latencia');
        const elReg = document.getElementById('api-mon-registros');
        const elUlt = document.getElementById('api-mon-ultima');

        if (elTot) elTot.textContent = m.total_llamadas ?? 0;
        if (elExi) elExi.textContent = `${m.tasa_exito ?? 100}%`;
        if (elLat) elLat.textContent = `${m.latencia_promedio_ms ?? 0} ms`;
        if (elReg) elReg.textContent = m.total_registros_sincronizados ?? 0;
        if (elUlt) elUlt.textContent = `Última ejecución: ${m.ultima_ejecucion || 'Nunca'}`;

        const logs = data.logs || [];
        if (!tbody) return;

        if (logs.length === 0) {
            tbody.innerHTML = '<tr><td colspan="7" style="text-align:center; padding:24px; color:#94a3b8;">Aún no hay registros de auditoría. Haz clic en "Ejecutar Sync Masivo" o busca en Red Aliada.</td></tr>';
            return;
        }

        tbody.innerHTML = logs.map(l => {
            const okBadge = l.exito
                ? `<span style="background:#dcfce7; color:#15803d; padding:2px 7px; border-radius:4px; font-weight:700;">${l.estado_http || 200} OK</span>`
                : `<span style="background:#fee2e2; color:#b91c1c; padding:2px 7px; border-radius:4px; font-weight:700;">${l.estado_http || 500} ERR</span>`;
            return `
                <tr style="border-bottom: 1px solid #f1f5f9;">
                    <td style="padding: 9px 12px; white-space: nowrap; color:#475569;">${l.fecha_ejecucion}</td>
                    <td style="padding: 9px 12px; font-weight:700; color:#0284c7;">${l.metodo}</td>
                    <td style="padding: 9px 12px; font-family:monospace; font-size:0.76rem; color:#334155;">${l.endpoint}</td>
                    <td style="padding: 9px 12px; white-space: nowrap;">${okBadge}</td>
                    <td style="padding: 9px 12px; font-weight:700; color:#0f172a;">${l.tiempo_ms} ms</td>
                    <td style="padding: 9px 12px; text-align:center; font-weight:700;">${l.registros_procesados}</td>
                    <td style="padding: 9px 12px; color:#334155;">${l.mensaje_resultado}</td>
                </tr>
            `;
        }).join('');
    } catch (err) {
        console.error('Error cargando auditoria:', err);
        if (tbody) {
            tbody.innerHTML = `<tr><td colspan="7" style="text-align:center; padding:20px; color:#dc2626;">${err.message}</td></tr>`;
        }
    }
}

window.setFiltroOrigenClientes = setFiltroOrigenClientes;
window.sincronizarMasivoRedAliada = sincronizarMasivoRedAliada;
window.abrirMonitorApiClientes = abrirMonitorApiClientes;
window.abrirMonitorSunat = abrirMonitorSunat;
window.cambiarApiMonitor = cambiarApiMonitor;
window.cargarAuditoriaApis = cargarAuditoriaApis;
