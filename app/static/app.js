"use strict";

const API_BASE = "/api/v1/devices";
const REQUEST_TIMEOUT_MS = 10000;
const MAX_METADATA_BYTES = 32 * 1024;
const STATUS_LABELS = {
  active: "Activo",
  inactive: "Inactivo",
  maintenance: "Mantenimiento",
};
const DEVICE_EVENT_MESSAGES = {
  device_created: "Se creo un dispositivo",
  device_updated: "Se actualizo un dispositivo",
  device_deleted: "Se elimino un dispositivo",
};

const state = {
  devices: [],
  stats: null,
  skip: 0,
  limit: 20,
  status: "",
  type: "",
  editingDevice: null,
  deletingDevice: null,
  requestId: 0,
  inventoryLoaded: false,
  hasNext: false,
  renderedQuery: "",
};

const elements = {
  apiStatus: document.querySelector("#api-status"),
  wsStatus: document.querySelector("#ws-status"),
  themeToggle: document.querySelector("#theme-toggle"),
  newDeviceButton: document.querySelector("#new-device-button"),
  emptyCreateButton: document.querySelector("#empty-create-button"),
  reloadButton: document.querySelector("#reload-button"),
  lastUpdated: document.querySelector("#last-updated"),
  stats: {
    total: document.querySelector("#stat-total"),
    active: document.querySelector("#stat-active"),
    inactive: document.querySelector("#stat-inactive"),
    maintenance: document.querySelector("#stat-maintenance"),
  },
  filtersForm: document.querySelector("#filters-form"),
  statusFilter: document.querySelector("#status-filter"),
  typeFilter: document.querySelector("#type-filter"),
  clearFilters: document.querySelector("#clear-filters"),
  errorBanner: document.querySelector("#error-banner"),
  errorMessage: document.querySelector("#error-message"),
  dismissError: document.querySelector("#dismiss-error"),
  tableWrap: document.querySelector("#table-wrap"),
  devicesBody: document.querySelector("#devices-body"),
  loadingState: document.querySelector("#loading-state"),
  emptyState: document.querySelector("#empty-state"),
  emptyTitle: document.querySelector("#empty-title"),
  emptyMessage: document.querySelector("#empty-message"),
  limitSelect: document.querySelector("#limit-select"),
  pageRange: document.querySelector("#page-range"),
  previousPage: document.querySelector("#previous-page"),
  nextPage: document.querySelector("#next-page"),
  deviceDialog: document.querySelector("#device-dialog"),
  deviceForm: document.querySelector("#device-form"),
  dialogTitle: document.querySelector("#dialog-title"),
  dialogDescription: document.querySelector("#dialog-description"),
  dialogError: document.querySelector("#dialog-error"),
  saveDeviceButton: document.querySelector("#save-device-button"),
  saveDeviceLabel: document.querySelector("#save-device-button .button-label"),
  deviceName: document.querySelector("#device-name"),
  deviceType: document.querySelector("#device-type"),
  deviceLocation: document.querySelector("#device-location"),
  deviceStatus: document.querySelector("#device-status"),
  deviceMetadata: document.querySelector("#device-metadata"),
  metadataError: document.querySelector("#metadata-error"),
  deleteDialog: document.querySelector("#delete-dialog"),
  deleteDeviceName: document.querySelector("#delete-device-name"),
  cancelDelete: document.querySelector("#cancel-delete"),
  confirmDelete: document.querySelector("#confirm-delete"),
  toastRegion: document.querySelector("#toast-region"),
};

function setConnectionState(element, connectionState, title) {
  const connectionName = element === elements.apiStatus ? "API" : "WebSocket";
  element.dataset.state = connectionState;
  element.title = title;
  element.setAttribute("aria-label", `${connectionName}: ${title}`);
}

function setLoading(isLoading) {
  elements.loadingState.hidden = !isLoading;
  elements.tableWrap.setAttribute("aria-busy", String(isLoading));
  elements.reloadButton.disabled = isLoading;
}

function setButtonLoading(button, isLoading) {
  button.classList.toggle("is-submitting", isLoading);
  button.disabled = isLoading;
}

function showError(message) {
  elements.errorMessage.textContent = message;
  elements.errorBanner.hidden = false;
}

function clearError() {
  elements.errorBanner.hidden = true;
  elements.errorMessage.textContent = "";
}

function formatApiError(payload, statusCode) {
  if (Array.isArray(payload?.detail)) {
    return payload.detail
      .map((issue) => {
        const field = Array.isArray(issue.loc) ? issue.loc.at(-1) : "Campo";
        return `${field}: ${issue.msg}`;
      })
      .join(". ");
  }
  if (typeof payload?.detail === "string") {
    if (payload.detail === "A device with this name already exists") {
      return "Ya existe un dispositivo con ese nombre.";
    }
    if (payload.detail === "Device not found") {
      return "El dispositivo ya no existe.";
    }
    return payload.detail;
  }
  return `La solicitud no pudo completarse (HTTP ${statusCode}).`;
}

async function apiRequest(path, options = {}) {
  const controller = new AbortController();
  const timeoutId = window.setTimeout(() => controller.abort(), REQUEST_TIMEOUT_MS);
  const { headers = {}, ...requestOptions } = options;

  try {
    const response = await fetch(path, {
      ...requestOptions,
      headers: options.body ? { ...headers, "Content-Type": "application/json" } : headers,
      signal: controller.signal,
    });

    if (!response.ok) {
      let payload = null;
      try {
        payload = await response.json();
      } catch (error) {
        if (error.name === "AbortError") {
          throw error;
        }
        // Some infrastructure errors do not include a JSON response.
      }
      throw new Error(formatApiError(payload, response.status));
    }

    if (response.status === 204) {
      return null;
    }
    return await response.json();
  } catch (error) {
    if (error.name === "AbortError") {
      throw new Error("La solicitud tardo demasiado. Comprueba la conexion e intentalo de nuevo.");
    }
    if (error instanceof TypeError) {
      throw new Error("No se pudo conectar con la API. Comprueba que el servicio este disponible.");
    }
    throw error;
  } finally {
    window.clearTimeout(timeoutId);
  }
}

function currentQuery() {
  const params = new URLSearchParams({
    skip: String(state.skip),
    limit: String(state.limit + 1),
  });
  if (state.status) {
    params.set("status", state.status);
  }
  if (state.type) {
    params.set("type", state.type);
  }
  return params.toString();
}

async function loadDashboard({ silent = false } = {}) {
  const requestId = ++state.requestId;
  const query = currentQuery();
  if (!silent) {
    setLoading(true);
  }
  clearError();

  const [devicesResult, statsResult, healthResult] = await Promise.allSettled([
    apiRequest(`${API_BASE}?${query}`),
    apiRequest(`${API_BASE}/stats`),
    apiRequest("/health"),
  ]);

  if (requestId !== state.requestId) {
    return;
  }

  const errors = [];
  const devicesLoaded = devicesResult.status === "fulfilled";
  if (devicesLoaded) {
    state.hasNext = devicesResult.value.length > state.limit;
    state.devices = devicesResult.value.slice(0, state.limit);
    state.inventoryLoaded = true;
    state.renderedQuery = query;
  } else {
    if (state.renderedQuery !== query) {
      state.devices = [];
      state.inventoryLoaded = false;
      state.hasNext = false;
    }
    errors.push(devicesResult.reason.message);
  }

  if (statsResult.status === "fulfilled") {
    state.stats = statsResult.value;
  } else {
    state.stats = null;
    errors.push(statsResult.reason.message);
  }

  if (healthResult.status === "fulfilled") {
    setConnectionState(elements.apiStatus, "online", "API y base de datos disponibles");
  } else {
    setConnectionState(elements.apiStatus, "offline", "API o base de datos no disponible");
  }

  renderStats();
  if (devicesLoaded) {
    renderDevices();
    renderPagination();
  } else if (!state.inventoryLoaded) {
    renderDevices();
    elements.pageRange.textContent = "No disponible";
    elements.previousPage.disabled = true;
    elements.nextPage.disabled = true;
  } else {
    elements.previousPage.disabled = true;
    elements.nextPage.disabled = true;
  }
  setLoading(false);

  if (errors.length) {
    showError(errors[0]);
  } else {
    const now = new Intl.DateTimeFormat("es", {
      hour: "2-digit",
      minute: "2-digit",
      second: "2-digit",
    }).format(new Date());
    elements.lastUpdated.textContent = `Actualizado a las ${now}`;
  }
}

let dashboardRefreshTimer = null;

function scheduleDashboardRefresh(delay = 350) {
  window.clearTimeout(dashboardRefreshTimer);
  dashboardRefreshTimer = window.setTimeout(() => {
    dashboardRefreshTimer = null;
    loadDashboard({ silent: true });
  }, delay);
}

function renderStats() {
  for (const key of Object.keys(elements.stats)) {
    elements.stats[key].textContent = state.stats
      ? String(state.stats[key] ?? 0)
      : "--";
  }
}

function createIcon(paths) {
  const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
  svg.setAttribute("viewBox", "0 0 24 24");
  svg.setAttribute("aria-hidden", "true");
  for (const pathData of paths) {
    const path = document.createElementNS("http://www.w3.org/2000/svg", "path");
    path.setAttribute("d", pathData);
    svg.append(path);
  }
  return svg;
}

function makeCell(label) {
  const cell = document.createElement("td");
  cell.dataset.label = label;
  return cell;
}

function displayDate(value) {
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) {
    return "Sin fecha";
  }
  return new Intl.DateTimeFormat("es", {
    dateStyle: "medium",
    timeStyle: "short",
  }).format(date);
}

function createRowAction(label, className, iconPaths, handler) {
  const button = document.createElement("button");
  button.type = "button";
  button.className = `row-action ${className}`;
  button.setAttribute("aria-label", label);
  button.title = label;
  button.append(createIcon(iconPaths));
  button.addEventListener("click", handler);
  return button;
}

function createDeviceRow(device) {
  const row = document.createElement("tr");

  const nameCell = makeCell("Dispositivo");
  const nameWrap = document.createElement("div");
  nameWrap.className = "device-name";
  const glyph = document.createElement("span");
  glyph.className = "device-glyph";
  glyph.setAttribute("aria-hidden", "true");
  glyph.textContent = device.name.trim().charAt(0) || "I";
  const identity = document.createElement("span");
  const name = document.createElement("strong");
  name.textContent = device.name;
  const id = document.createElement("small");
  id.textContent = device.id;
  identity.append(name, id);
  nameWrap.append(glyph, identity);
  nameCell.append(nameWrap);

  const typeCell = makeCell("Tipo");
  const type = document.createElement("span");
  type.className = "cell-text";
  type.textContent = device.type;
  typeCell.append(type);

  const locationCell = makeCell("Ubicacion");
  const location = document.createElement("span");
  location.className = "cell-text";
  location.textContent = device.location;
  location.title = device.location;
  locationCell.append(location);

  const statusCell = makeCell("Estado");
  const status = document.createElement("span");
  status.className = `status-badge status-${device.status}`;
  status.textContent = STATUS_LABELS[device.status] ?? device.status;
  statusCell.append(status);

  const updatedCell = makeCell("Actualizacion");
  const updated = document.createElement("time");
  updated.className = "updated-time";
  updated.dateTime = device.updated_at;
  updated.textContent = displayDate(device.updated_at);
  updatedCell.append(updated);

  const actionsCell = makeCell("Acciones");
  const actions = document.createElement("div");
  actions.className = "row-actions";
  const editButton = createRowAction(
    `Editar ${device.name}`,
    "edit",
    ["M12 20h9", "M16.5 3.5a2.1 2.1 0 0 1 3 3L8 18l-4 1 1-4L16.5 3.5Z"],
    () => openDeviceDialog(device),
  );
  const deleteButton = createRowAction(
    `Eliminar ${device.name}`,
    "delete",
    ["M3 6h18", "M8 6V4h8v2", "m19 6-1 15H6L5 6", "M10 11v5M14 11v5"],
    () => openDeleteDialog(device),
  );
  actions.append(editButton, deleteButton);
  actionsCell.append(actions);

  row.append(nameCell, typeCell, locationCell, statusCell, updatedCell, actionsCell);
  return row;
}

function renderDevices() {
  elements.devicesBody.replaceChildren();
  const isEmpty = state.devices.length === 0;
  elements.emptyState.hidden = !isEmpty;

  if (isEmpty) {
    if (!state.inventoryLoaded) {
      elements.emptyTitle.textContent = "Inventario no disponible";
      elements.emptyMessage.textContent = "No fue posible cargar los dispositivos. Intenta recargar en unos segundos.";
      elements.emptyCreateButton.hidden = true;
      return;
    }
    const hasFilters = Boolean(state.status || state.type);
    elements.emptyTitle.textContent = "No hay dispositivos";
    elements.emptyMessage.textContent = hasFilters
      ? "No se encontraron resultados con los filtros seleccionados."
      : "Crea el primer dispositivo para comenzar a supervisar tu red.";
    elements.emptyCreateButton.hidden = false;
    return;
  }

  const fragment = document.createDocumentFragment();
  for (const device of state.devices) {
    fragment.append(createDeviceRow(device));
  }
  elements.devicesBody.append(fragment);
}

function knownFilteredTotal() {
  if (!state.stats || state.type) {
    return null;
  }
  return state.status ? state.stats[state.status] : state.stats.total;
}

function renderPagination() {
  const count = state.devices.length;
  const total = knownFilteredTotal();
  const start = count ? state.skip + 1 : 0;
  const end = state.skip + count;

  if (total !== null) {
    elements.pageRange.textContent = count
      ? `${start}-${end} de ${total}`
      : `0 de ${total}`;
  } else {
    elements.pageRange.textContent = count
      ? `${start}-${end} mostrados`
      : "0 resultados";
  }

  elements.previousPage.disabled = state.skip === 0;
  elements.nextPage.disabled = total !== null
    ? end >= total
    : !state.hasNext;
}

function validateTrimmedRequiredFields() {
  const fields = [elements.deviceName, elements.deviceType, elements.deviceLocation];
  let valid = true;
  for (const field of fields) {
    field.setCustomValidity(field.value.trim() ? "" : "Este campo es obligatorio.");
    if (!field.reportValidity()) {
      valid = false;
      break;
    }
  }
  return valid;
}

function parseMetadata() {
  const raw = elements.deviceMetadata.value.trim();
  if (!raw) {
    return null;
  }

  let metadata;
  try {
    metadata = JSON.parse(raw);
  } catch (_error) {
    throw new Error("La metadata no contiene JSON valido.");
  }

  if (metadata !== null && (typeof metadata !== "object" || Array.isArray(metadata))) {
    throw new Error("La metadata debe ser un objeto JSON o null.");
  }
  const serializedSize = new TextEncoder().encode(JSON.stringify(metadata)).length;
  if (serializedSize > MAX_METADATA_BYTES) {
    throw new Error("La metadata no puede superar 32 KiB una vez serializada.");
  }
  return metadata;
}

function openDeviceDialog(device = null) {
  state.editingDevice = device;
  elements.deviceForm.reset();
  elements.metadataError.textContent = "";
  elements.deviceMetadata.removeAttribute("aria-invalid");
  elements.dialogError.textContent = "";
  elements.dialogError.hidden = true;

  if (device) {
    elements.dialogTitle.textContent = "Editar dispositivo";
    elements.dialogDescription.textContent = "Actualiza todos los campos del dispositivo seleccionado.";
    elements.saveDeviceLabel.textContent = "Guardar cambios";
    elements.deviceName.value = device.name;
    elements.deviceType.value = device.type;
    elements.deviceLocation.value = device.location;
    elements.deviceStatus.value = device.status;
    elements.deviceMetadata.value = JSON.stringify(device.metadata, null, 2);
  } else {
    elements.dialogTitle.textContent = "Nuevo dispositivo";
    elements.dialogDescription.textContent = "Registra un nuevo equipo en el inventario.";
    elements.saveDeviceLabel.textContent = "Crear dispositivo";
    elements.deviceStatus.value = "active";
    elements.deviceMetadata.value = "{}";
  }

  elements.deviceDialog.showModal();
  elements.deviceName.focus();
}

function closeDeviceDialog() {
  if (!elements.saveDeviceButton.disabled) {
    elements.deviceDialog.close();
  }
}

async function submitDevice(event) {
  event.preventDefault();
  elements.metadataError.textContent = "";
  elements.deviceMetadata.removeAttribute("aria-invalid");
  elements.dialogError.textContent = "";
  elements.dialogError.hidden = true;

  if (!elements.deviceForm.reportValidity() || !validateTrimmedRequiredFields()) {
    return;
  }

  let metadata;
  try {
    metadata = parseMetadata();
  } catch (error) {
    elements.metadataError.textContent = error.message;
    elements.deviceMetadata.setAttribute("aria-invalid", "true");
    elements.deviceMetadata.focus();
    return;
  }

  const payload = {
    name: elements.deviceName.value.trim(),
    type: elements.deviceType.value.trim(),
    location: elements.deviceLocation.value.trim(),
    status: elements.deviceStatus.value,
    metadata,
  };
  const editing = state.editingDevice;
  const path = editing ? `${API_BASE}/${editing.id}` : API_BASE;
  const method = editing ? "PUT" : "POST";

  setButtonLoading(elements.saveDeviceButton, true);
  try {
    await apiRequest(path, { method, body: JSON.stringify(payload) });
    elements.deviceDialog.close();
    if (!editing) {
      state.skip = 0;
    }
    showToast(
      editing ? "Dispositivo actualizado correctamente." : "Dispositivo creado correctamente.",
      "success",
    );
    scheduleDashboardRefresh();
  } catch (error) {
    elements.dialogError.textContent = error.message;
    elements.dialogError.hidden = false;
    showToast(error.message, "error");
  } finally {
    setButtonLoading(elements.saveDeviceButton, false);
  }
}

function openDeleteDialog(device) {
  state.deletingDevice = device;
  elements.deleteDeviceName.textContent = device.name;
  elements.deleteDialog.showModal();
  elements.cancelDelete.focus();
}

async function deleteDevice() {
  if (!state.deletingDevice) {
    return;
  }
  setButtonLoading(elements.confirmDelete, true);
  elements.cancelDelete.disabled = true;
  try {
    await apiRequest(`${API_BASE}/${state.deletingDevice.id}`, { method: "DELETE" });
    elements.deleteDialog.close();
    state.deletingDevice = null;
    showToast("Dispositivo eliminado correctamente.", "success");
    if (state.devices.length === 1 && state.skip > 0) {
      state.skip = Math.max(0, state.skip - state.limit);
    }
    scheduleDashboardRefresh();
  } catch (error) {
    showToast(error.message, "error");
  } finally {
    setButtonLoading(elements.confirmDelete, false);
    elements.cancelDelete.disabled = false;
  }
}

function showToast(message, type = "info") {
  const toast = document.createElement("div");
  toast.className = "toast";
  toast.dataset.type = type;
  toast.setAttribute("role", type === "error" ? "alert" : "status");

  const mark = document.createElement("span");
  mark.className = "toast-mark";
  mark.setAttribute("aria-hidden", "true");
  const text = document.createElement("span");
  text.className = "toast-message";
  text.textContent = message;
  const close = document.createElement("button");
  close.type = "button";
  close.className = "toast-close";
  close.setAttribute("aria-label", "Cerrar notificacion");
  close.textContent = "\u00d7";

  let timeoutId;
  const remove = () => {
    window.clearTimeout(timeoutId);
    toast.remove();
  };
  close.addEventListener("click", remove);
  toast.append(mark, text, close);
  elements.toastRegion.append(toast);
  timeoutId = window.setTimeout(remove, type === "error" ? 7000 : 4500);
}

function applyStoredTheme() {
  let theme = null;
  try {
    theme = window.localStorage.getItem("iot-theme");
  } catch (_error) {
    // Storage can be disabled without affecting the dashboard.
  }
  if (theme !== "light" && theme !== "dark") {
    theme = window.matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light";
  }
  document.documentElement.dataset.theme = theme;
  updateThemeLabel();
}

function updateThemeLabel() {
  const isDark = document.documentElement.dataset.theme === "dark";
  const label = isDark ? "Cambiar a tema claro" : "Cambiar a tema oscuro";
  elements.themeToggle.setAttribute("aria-label", label);
  elements.themeToggle.title = label;
}

function toggleTheme() {
  const nextTheme = document.documentElement.dataset.theme === "dark" ? "light" : "dark";
  document.documentElement.dataset.theme = nextTheme;
  try {
    window.localStorage.setItem("iot-theme", nextTheme);
  } catch (_error) {
    // The theme still works for the current session.
  }
  updateThemeLabel();
}

let socket = null;
let reconnectAttempt = 0;
let reconnectTimer = null;
let heartbeatTimer = null;
let pongTimer = null;
let shouldReconnect = true;

function connectWebSocket() {
  window.clearTimeout(reconnectTimer);
  window.clearTimeout(pongTimer);
  window.clearInterval(heartbeatTimer);
  setConnectionState(elements.wsStatus, "checking", "Conectando al canal en tiempo real");
  const protocol = window.location.protocol === "https:" ? "wss:" : "ws:";
  const wsUrl = `${protocol}//${window.location.host}/api/v1/ws/devices`;
  const currentSocket = new WebSocket(wsUrl);
  socket = currentSocket;

  currentSocket.addEventListener("open", () => {
    if (socket !== currentSocket) {
      return;
    }
    reconnectAttempt = 0;
    setConnectionState(elements.wsStatus, "online", "Actualizaciones en tiempo real conectadas");
    // Refresh on every successful connection to recover events missed while offline.
    scheduleDashboardRefresh(100);
    heartbeatTimer = window.setInterval(() => {
      if (currentSocket.readyState === WebSocket.OPEN) {
        currentSocket.send("ping");
        window.clearTimeout(pongTimer);
        pongTimer = window.setTimeout(() => {
          if (currentSocket.readyState === WebSocket.OPEN) {
            currentSocket.close(4000, "Pong timeout");
          }
        }, 8000);
      }
    }, 25000);
  });

  currentSocket.addEventListener("message", (event) => {
    let message;
    try {
      message = JSON.parse(event.data);
    } catch (_error) {
      return;
    }
    if (message.event === "pong") {
      window.clearTimeout(pongTimer);
      pongTimer = null;
      return;
    }
    const eventMessage = DEVICE_EVENT_MESSAGES[message.event];
    if (!eventMessage) {
      return;
    }

    const deviceName = typeof message.name === "string" ? `: ${message.name}` : "";
    showToast(`${eventMessage}${deviceName}.`);
    scheduleDashboardRefresh();
  });

  currentSocket.addEventListener("close", () => {
    if (socket !== currentSocket) {
      return;
    }
    window.clearInterval(heartbeatTimer);
    window.clearTimeout(pongTimer);
    pongTimer = null;
    setConnectionState(elements.wsStatus, "offline", "Canal desconectado; reconexion programada");
    if (!shouldReconnect) {
      return;
    }
    const baseDelay = Math.min(30000, 1000 * (2 ** reconnectAttempt));
    const delay = Math.round(baseDelay * (0.85 + Math.random() * 0.3));
    reconnectAttempt += 1;
    reconnectTimer = window.setTimeout(connectWebSocket, delay);
  });

  currentSocket.addEventListener("error", () => {
    currentSocket.close();
  });
}

function bindEvents() {
  elements.themeToggle.addEventListener("click", toggleTheme);
  elements.newDeviceButton.addEventListener("click", () => openDeviceDialog());
  elements.emptyCreateButton.addEventListener("click", () => openDeviceDialog());
  elements.reloadButton.addEventListener("click", () => loadDashboard());
  elements.dismissError.addEventListener("click", clearError);

  let typeFilterTimer = null;
  const applyFilters = () => {
    window.clearTimeout(typeFilterTimer);
    state.status = elements.statusFilter.value;
    state.type = elements.typeFilter.value.trim();
    state.skip = 0;
    loadDashboard();
  };

  elements.filtersForm.addEventListener("submit", (event) => {
    event.preventDefault();
    applyFilters();
  });

  elements.statusFilter.addEventListener("change", applyFilters);
  elements.typeFilter.addEventListener("input", () => {
    window.clearTimeout(typeFilterTimer);
    typeFilterTimer = window.setTimeout(applyFilters, 350);
  });
  elements.typeFilter.addEventListener("keydown", (event) => {
    if (event.key === "Enter") {
      event.preventDefault();
      applyFilters();
    }
  });

  elements.clearFilters.addEventListener("click", () => {
    window.clearTimeout(typeFilterTimer);
    elements.filtersForm.reset();
    state.status = "";
    state.type = "";
    state.skip = 0;
    loadDashboard();
  });

  elements.limitSelect.addEventListener("change", () => {
    state.limit = Number(elements.limitSelect.value);
    state.skip = 0;
    loadDashboard();
  });

  elements.previousPage.addEventListener("click", () => {
    state.skip = Math.max(0, state.skip - state.limit);
    loadDashboard();
  });

  elements.nextPage.addEventListener("click", () => {
    state.skip += state.limit;
    loadDashboard();
  });

  elements.deviceForm.addEventListener("submit", submitDevice);
  elements.deviceMetadata.addEventListener("input", () => {
    elements.metadataError.textContent = "";
    elements.deviceMetadata.removeAttribute("aria-invalid");
  });
  for (const button of document.querySelectorAll("[data-close-dialog]")) {
    button.addEventListener("click", closeDeviceDialog);
  }
  elements.deviceDialog.addEventListener("click", (event) => {
    if (event.target === elements.deviceDialog) {
      closeDeviceDialog();
    }
  });
  elements.deviceDialog.addEventListener("cancel", (event) => {
    if (elements.saveDeviceButton.disabled) {
      event.preventDefault();
    }
  });

  elements.cancelDelete.addEventListener("click", () => {
    if (elements.confirmDelete.disabled) {
      return;
    }
    state.deletingDevice = null;
    elements.deleteDialog.close();
  });
  elements.confirmDelete.addEventListener("click", deleteDevice);
  elements.deleteDialog.addEventListener("click", (event) => {
    if (event.target === elements.deleteDialog && !elements.confirmDelete.disabled) {
      elements.deleteDialog.close();
    }
  });
  elements.deleteDialog.addEventListener("cancel", (event) => {
    if (elements.confirmDelete.disabled) {
      event.preventDefault();
    }
  });
  elements.deleteDialog.addEventListener("close", () => {
    state.deletingDevice = null;
  });

  window.addEventListener("beforeunload", () => {
    shouldReconnect = false;
    window.clearTimeout(reconnectTimer);
    window.clearTimeout(typeFilterTimer);
    window.clearTimeout(dashboardRefreshTimer);
    window.clearTimeout(pongTimer);
    window.clearInterval(heartbeatTimer);
    socket?.close();
  });
}

applyStoredTheme();
bindEvents();
loadDashboard();
connectWebSocket();
