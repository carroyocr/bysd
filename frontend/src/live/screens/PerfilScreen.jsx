import React, { useCallback, useEffect, useRef, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import {
  User, Eye, EyeOff, Pencil, KeyRound, Trophy, FileText, Image as ImageIcon,
  ChevronDown, Medal, Heart, Upload, Paperclip, Camera, Loader2,
  GraduationCap, Check, XCircle, Calendar, Users as UsersIcon, Coffee,
  Mountain, ExternalLink, ScanFace, RefreshCw, AtSign, Instagram, Activity,
  MessageCircle, Send, Trash2, Contact, Share2, Settings, CalendarClock, ArrowRightLeft,
} from 'lucide-react';
import { API, authJson, flagOf, initialsOf, statusLabel, usuarioDeEnlace } from '../liveApi';
import { useLiveTheme, THEMES } from '../liveTheme';
import { Screen } from '../LiveApp';
import { openExternal } from '../../lib/nativeExport';
import { useRaceConfig } from '../../contexts/RaceConfigContext';
import { estadoBiometria, activarBiometria, desactivarBiometria, entrarConBiometria, recordarUsuarioBiometrico } from '../biometria';
import { registrarAtleta } from '../push';
import { marcarAcceso, accesoCaducado, cerrarSesion, HORAS_SESION, TOKEN } from '../sesion';
import PantallaAcceso, { TarjetaAcceso } from '../components/PantallaAcceso';
import Picker from '../components/Picker';
import DateField from '../components/DateField';

const TOKEN_KEY = TOKEN;

/** "2027-01-23T14:05:00Z" -> "23 ene 2027, 10:05 a. m." (hora de RD). */
function fechaHora(iso) {
  if (!iso) return '';
  const d = new Date(iso.endsWith('Z') || iso.includes('+') ? iso : `${iso}Z`);
  if (Number.isNaN(d.getTime())) return '';
  return d.toLocaleString('es-DO', {
    day: 'numeric', month: 'short', year: 'numeric',
    hour: 'numeric', minute: '2-digit',
  });
}

/** "2026-11-15" -> "15 nov 2026". Sin pasar por Date: en el móvil una fecha
 *  sin hora se interpreta en UTC y en RD se leía el día anterior. */
const MESES_CORTOS = ['ene', 'feb', 'mar', 'abr', 'may', 'jun', 'jul', 'ago', 'sep', 'oct', 'nov', 'dic'];
function fechaDia(iso) {
  const [y, m, d] = String(iso || '').split('-');
  if (!y || !m || !d) return '';
  return `${parseInt(d, 10)} ${MESES_CORTOS[parseInt(m, 10) - 1]} ${y}`;
}

const pesos = (n) => `RD$ ${Number(n || 0).toLocaleString('es-DO')}`;
// La pagina de volver tras la baja vive en la web y va por token: se abre fuera.
const SITIO_WEB = 'https://www.backyardultrasantodomingo.com';

const SEXOS = ['Masculino', 'Femenino'];
const SANGRES = ['A+', 'A-', 'B+', 'B-', 'AB+', 'AB-', 'O+', 'O-'];
const TALLAS = ['XS', 'S', 'M', 'L', 'XL', 'XXL'];
const TABS = [
  { key: 'datos', label: 'Datos', icon: User },
  { key: 'carreras', label: 'Mis carreras', icon: Medal },
  { key: 'capacitaciones', label: 'Actividades', icon: GraduationCap },
  { key: 'experiencia', label: 'Experiencia', icon: Mountain },
  { key: 'social', label: 'Social', icon: AtSign },
  { key: 'mensajes', label: 'Mensajes de apoyo', icon: MessageCircle },
  { key: 'historial', label: 'Historial', icon: Trophy },
];
// Ajustes es una pestaña más, pero no va en la tira: se entra por el icono de
// la cabecera. Con ocho iconos seguidos ya no se distinguía cuál era cuál, y
// los ajustes no se visitan al mismo ritmo que las carreras o los mensajes.

const VUELTAS_OPCIONES = [
  'Al menos 1', 'De 2 a 5', 'De 6 a 10', 'De 11 a 15', 'De 16 a 20',
  'De 21 a 24', 'Hasta que sea el ganador', 'No estoy seguro',
];

// Fecha y hora de una actividad, en formato corto y legible.
function formatCapDate(iso) {
  if (!iso) return '';
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return '';
  const fecha = d.toLocaleDateString('es-DO', { weekday: 'short', day: 'numeric', month: 'short' });
  const hora = d.toLocaleTimeString('es-DO', { hour: 'numeric', minute: '2-digit' });
  return `${fecha} · ${hora}`;
}

// La duración se escribe a mano en el panel y casi siempre es un número suelto
// ("2"), que sin unidad no dice nada.
function formatDuracion(raw) {
  const s = String(raw ?? '').trim();
  if (!s) return '';
  return /^\d+([.,]\d+)?$/.test(s) ? `${s} h` : s;
}

/**
 * Convierte el programa (texto libre del panel) en una lista de piezas.
 *
 * Viene escrito con una convención estable: líneas "Módulo N — título",
 * viñetas que abren con ●, y la pausa marcada con ☕. Volcarlo tal cual en HTML
 * aplasta los saltos de línea y queda un ladrillo ilegible, así que se
 * reconoce cada tipo de línea y se pinta por separado.
 */
function parsePrograma(raw) {
  if (!raw) return [];
  return String(raw)
    .split('\n')
    .map((linea) => linea.trim())
    .filter(Boolean)
    .map((linea) => {
      if (/^[●•*-]\s*/.test(linea)) {
        return { tipo: 'punto', texto: linea.replace(/^[●•*-]\s*/, '').trim() };
      }
      if (/^☕/.test(linea)) {
        // El icono lo pone la interfaz; el emoji del texto sobra.
        return { tipo: 'pausa', texto: linea.replace(/^☕\s*/, '').trim() };
      }
      if (/^m[óo]dulo\s*\d+/i.test(linea)) {
        return { tipo: 'modulo', texto: linea };
      }
      return { tipo: 'parrafo', texto: linea };
    });
}

/* ---------- piezas de formulario con el tema de LiveApp ---------- */

function Field({ T, label, children }) {
  return (
    <label className="block">
      <span className={`block text-[11px] font-bold mb-1 ${T.muted}`}>{label}</span>
      {children}
    </label>
  );
}

function TextInput({ T, ...props }) {
  return <input {...props} className={`w-full rounded-xl px-3 py-2.5 text-sm outline-none ${T.input}`} />;
}

// Mantiene la firma de un <select> (onChange con e.target.value) pero usa el
// Picker propio de la app en vez del desplegable nativo del sistema.
function SelectInput({ T, options, placeholder, value, onChange }) {
  return (
    <Picker
      options={options}
      placeholder={placeholder}
      value={value}
      onSelect={(v) => onChange({ target: { value: v } })}
    />
  );
}

const ALTO_MAXIMO_RESPUESTA = 120;   // px: a partir de ahi se desplaza dentro

/**
 * Cuadro de respuesta de una línea que crece con el texto.
 *
 * Un textarea fijo de varias líneas ocupa sitio en una lista larga de mensajes
 * aunque no se escriba nada; y uno de una sola línea sin crecer esconde lo que
 * ya se lleva escrito.
 */
function CuadroRespuesta({ T, value, onChange, placeholder }) {
  const ref = useRef(null);

  useEffect(() => {
    const el = ref.current;
    if (!el) return;
    el.style.height = 'auto';
    el.style.height = `${Math.min(el.scrollHeight, ALTO_MAXIMO_RESPUESTA)}px`;
  }, [value]);

  return (
    <textarea
      ref={ref}
      value={value}
      onChange={onChange}
      maxLength={280}
      rows={1}
      placeholder={placeholder}
      className={`flex-1 rounded-lg px-3 py-2 text-sm resize-none ${T.card}`}
      style={{ maxHeight: ALTO_MAXIMO_RESPUESTA }}
    />
  );
}

function PrimaryButton({ children, ...props }) {
  return (
    <button
      {...props}
      className="w-full bg-[#E77622] hover:bg-[#d96a1a] text-white font-bold rounded-xl py-3 text-sm transition-colors disabled:opacity-50"
    >
      {children}
    </button>
  );
}

function Msg({ T, msg }) {
  if (!msg) return null;
  return (
    <p className={`text-xs mt-2 ${msg.type === 'error' ? 'text-red-500' : 'text-green-500'}`}>
      {msg.text}
    </p>
  );
}

/**
 * Selector de fecha con el diseño de la app (día/mes/año): el calendario
 * nativo del sistema desentona con el tema oscuro y no se puede estilizar.
 */

function Toggle({ on, onChange, disabled }) {
  return (
    <button
      role="switch"
      aria-checked={on}
      onClick={onChange}
      disabled={disabled}
      className={`w-12 h-7 rounded-full relative transition-colors shrink-0 disabled:opacity-50 ${on ? 'bg-[#E77622]' : 'bg-gray-500/40'}`}
    >
      <span className={`absolute top-1 w-5 h-5 rounded-full bg-white shadow transition-all ${on ? 'left-6' : 'left-1'}`} />
    </button>
  );
}

function InfoRow({ T, label, value }) {
  return (
    <div className={`flex justify-between gap-3 py-2 border-b last:border-b-0 ${T.divider}`}>
      <span className={`text-xs ${T.muted}`}>{label}</span>
      <span className="text-xs font-semibold text-right">{value || '—'}</span>
    </div>
  );
}

/**
 * Perfil del corredor dentro de BYSD Live: inicia sesión con la cuenta de
 * atleta del sitio (mismos endpoints) y muestra sus datos, carreras y
 * certificados con el diseño de la app.
 */
export default function PerfilScreen() {
  const { T } = useLiveTheme();
  const navigate = useNavigate();
  const { config } = useRaceConfig();

  const [view, setView] = useState(() => (localStorage.getItem(TOKEN_KEY) ? 'cargando' : 'login'));
  const [msg, setMsg] = useState(null);
  const [loading, setLoading] = useState(false);

  // Login / verificación / restablecer
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [showPwd, setShowPwd] = useState(false);
  const [pendingEmail, setPendingEmail] = useState('');
  const [code, setCode] = useState('');
  const [newPassword, setNewPassword] = useState('');
  const [regData, setRegData] = useState({});
  const [bio, setBio] = useState({ disponible: false, nombre: '', activada: false });
  const [bioBusy, setBioBusy] = useState(false);
  // Dejar activada la biometría desde el propio login: antes había que entrar
  // con la contraseña y luego buscarla en la pestaña Datos, y casi nadie la
  // encontraba. Viene marcada porque es lo que casi todo el mundo quiere.
  const [conBio, setConBio] = useState(true);

  // Panel
  const [athlete, setAthlete] = useState(null);
  const [myRaces, setMyRaces] = useState([]);
  // Si este atleta puede inscribirse hoy en la carrera publicada: con el botón
  // encendido para todos, o porque la organización se lo habilitó a él.
  const [inscripcion, setInscripcion] = useState(null);
  const [history, setHistory] = useState([]);
  // Transferencia de cupo: las inscripciones cuyo cupo pasó a otra persona,
  // el aviso que se lee antes de transferir, y la tarjeta con el formulario
  // abierto (su registration_id) con el correo escrito.
  const [transferencias, setTransferencias] = useState([]);
  const [avisoTransferencia, setAvisoTransferencia] = useState('');
  const [transferRace, setTransferRace] = useState(null);
  const [transferEmail, setTransferEmail] = useState('');
  const [transfiriendo, setTransfiriendo] = useState(false);
  const recibirCarreras = (data) => {
    setMyRaces(data.races || []);
    setInscripcion(data.inscripcion || null);
    setTransferencias(data.transferencias || []);
    setAvisoTransferencia(data.aviso_transferencia || '');
  };
  const [editMode, setEditMode] = useState(false);
  const [editData, setEditData] = useState({});
  const [showPwdForm, setShowPwdForm] = useState(false);
  const [pwdData, setPwdData] = useState({ current_password: '', new_password: '', confirm_password: '' });
  const [uploadingPhoto, setUploadingPhoto] = useState(false);

  // Inscripción a la carrera activa (mismo flujo que /mi-perfil en la web)
  const [showInscription, setShowInscription] = useState(false);
  const [inscribing, setInscribing] = useState(false);
  const [inscriptionData, setInscriptionData] = useState({
    motivacion: '', anos_experiencia: '', maxima_distancia_km: '',
    vueltas_aspiradas: '', tiene_carpa: '', hospedaje: '', acompanantes: '',
  });

  // Comprobante de pago (mismo endpoint que /subir-comprobante en la web)
  const [receiptRace, setReceiptRace] = useState(null);
  const [receiptInfo, setReceiptInfo] = useState(null);
  const [receiptFile, setReceiptFile] = useState(null);
  const [receiptData, setReceiptData] = useState({ payment_date: '', bank_origin: '', transfer_number: '', monto_pagado: '' });
  // Lo que tiene que cubrir el comprobante (el costo, o lo que faltaba con un
  // plazo aprobado). Por debajo es un abono y va por el plazo, no por aquí.
  const [montoEsperado, setMontoEsperado] = useState(0);
  const [submittingReceipt, setSubmittingReceipt] = useState(false);

  // Plazo para terminar de pagar: se abona una parte, se propone cuándo se
  // salda el resto y la organización lo revisa. Mismo endpoint que la página
  // web `/plazo-de-pago`, que va por `edit_token` y no por sesión.
  const [plazoRace, setPlazoRace] = useState(null);
  const [plazoInfo, setPlazoInfo] = useState(null);
  const [plazoFile, setPlazoFile] = useState(null);
  const [plazoData, setPlazoData] = useState({
    monto_abonado: '', fecha_propuesta: '', payment_date: '', bank_origin: '', transfer_number: '',
  });
  const [enviandoPlazo, setEnviandoPlazo] = useState(false);

  // Actividades (mismos endpoints que la pestaña de /mi-perfil en la web)
  const [caps, setCaps] = useState([]);
  const [capBusy, setCapBusy] = useState(null);
  // Acordeón: los programas son largos, así que arrancan cerrados y solo se
  // abre uno a la vez.
  const [capAbierta, setCapAbierta] = useState(null);

  // Cancelar la inscripción a una carrera
  const [cancelando, setCancelando] = useState(null);

  const [tab, setTab] = useState('datos');

  // Perfil público. Se guarda al vuelo y se pinta de inmediato, para que el
  // interruptor no se quede quieto mientras responde el backend.
  const [savingPrivacidad, setSavingPrivacidad] = useState(false);
  const perfilPublico = athlete?.perfil_publico !== false;

  const togglePerfilPublico = async () => {
    if (savingPrivacidad) return;
    const siguiente = !perfilPublico;
    setSavingPrivacidad(true);
    setMsg(null);
    setAthlete((p) => ({ ...p, perfil_publico: siguiente }));
    const { ok, data } = await authJson('PUT', '/api/athletes/profile', {
      token: token(),
      body: { perfil_publico: siguiente },
    });
    setSavingPrivacidad(false);
    if (ok) {
      setMsg({
        type: 'ok',
        text: siguiente
          ? 'Tu perfil vuelve a ser público.'
          : 'Tu perfil ya no aparece en las listas públicas.',
      });
    } else {
      setAthlete((p) => ({ ...p, perfil_publico: perfilPublico }));  // se deshace
      setMsg({ type: 'error', text: data.detail || 'No se pudo guardar' });
    }
  };

  // Experiencia ITRA. ITRA no tiene API pública y bloquea la lectura desde
  // servidores, así que el atleta copia sus datos a mano desde itra.run.
  // Mensajes de apoyo recibidos. Se piden al abrir la pestaña y no al cargar
  // el perfil: son cientos en una carrera y casi nadie entra ahí.
  const [mensajes, setMensajes] = useState(null);
  const [carrerasMsg, setCarrerasMsg] = useState([]);
  const [carreraMsg, setCarreraMsg] = useState('');
  const [respuestas, setRespuestas] = useState({});
  const [respondiendo, setRespondiendo] = useState(null);

  const [socialData, setSocialData] = useState({ instagram_url: '', strava_url: '' });
  const [savingSocial, setSavingSocial] = useState(false);
  const [itraEdit, setItraEdit] = useState(false);
  const [savingItra, setSavingItra] = useState(false);
  const [itraData, setItraData] = useState({});
  const [cargandoItra, setCargandoItra] = useState(false);
  const itraSnap = athlete?.itra_snapshot || {};

  /**
   * Trae los datos desde itra.run. Es lo que hace innecesario copiarlos a
   * mano; el formulario manual se queda como plan B, porque esto depende de
   * una página ajena que puede cambiar o no dejarse leer.
   */
  const cargarDesdeItra = async (url) => {
    const enlace = (url ?? athlete?.itra_url ?? '').trim();
    if (!enlace) {
      setMsg({ type: 'error', text: 'Escribe primero el enlace de tu perfil de ITRA' });
      return;
    }
    setCargandoItra(true);
    setMsg(null);
    const { ok, data } = await authJson('POST', '/api/athletes/itra/sync', {
      token: token(),
      body: { itra_url: enlace },
    });
    setCargandoItra(false);
    if (ok) {
      setAthlete((p) => ({ ...p, itra_url: data.itra_url, itra_snapshot: data.itra_snapshot }));
      setItraEdit(false);
      const n = (data.itra_snapshot?.results || []).length;
      setMsg({ type: 'ok', text: `Datos actualizados desde ITRA${n ? ` · ${n} carreras` : ''}.` });
    } else {
      setMsg({ type: 'error', text: data.detail || 'No se pudieron cargar los datos' });
    }
  };

  const startItra = () => {
    setItraData({
      itra_url: athlete?.itra_url || '',
      performance_index: itraSnap.performance_index ?? '',
      level: itraSnap.level || '',
      age_category: itraSnap.age_category || '',
      finished_races: itraSnap.finished_races ?? '',
      total_distance_km: itraSnap.total_distance_km ?? '',
      total_elevation_m: itraSnap.total_elevation_m ?? '',
      total_race_time: itraSnap.total_race_time || '',
    });
    setMsg(null);
    setItraEdit(true);
  };

  /**
   * Redes del corredor. Se guardan solas, sin pasar por el formulario de
   * Datos: son opcionales, cambian por su cuenta y son lo unico del perfil que
   * se publica hacia fuera, en su ficha.
   */
  const cargarMensajes = useCallback(async (codigo) => {
    setMensajes(null);
    const filtro = codigo ? `?race_code=${encodeURIComponent(codigo)}` : '';
    const { ok, data } = await authJson('GET', `/api/athletes/my-messages${filtro}`, { token: token() });
    if (!ok) {
      setMensajes([]);
      return;
    }
    setMensajes(data.messages || []);
    // La lista de carreras solo llega completa cuando no se filtra
    if (!codigo) setCarrerasMsg(data.races || []);
    setRespuestas({});
  }, []);

  /**
   * Envía la respuesta y vacía el cuadro, como en cualquier conversación: lo
   * dicho queda arriba en su burbuja y abajo se empieza de cero. `texto` vacío
   * es lo que usa el enlace de quitar para borrar la respuesta.
   */
  const responder = async (mensaje, texto = null) => {
    const cuerpo = texto === null ? (respuestas[mensaje.id] || '').trim() : texto;
    if (texto === null && !cuerpo) return;
    setRespondiendo(mensaje.id);
    setMsg(null);
    const { ok, data } = await authJson('POST', `/api/athletes/my-messages/${mensaje.id}/reply`, {
      token: token(),
      body: { reply: cuerpo },
    });
    setRespondiendo(null);
    if (ok) {
      setMensajes((prev) => (prev || []).map((m) => (
        m.id === mensaje.id ? { ...m, reply: data.reply, replied_at: new Date().toISOString() } : m
      )));
      setRespuestas((p) => ({ ...p, [mensaje.id]: '' }));
      setMsg({ type: 'ok', text: data.reply ? 'Respuesta enviada.' : 'Respuesta borrada.' });
    } else {
      setMsg({ type: 'error', text: data.detail || 'No se pudo enviar la respuesta' });
    }
  };

  const borrarMensaje = async (mensaje) => {
    if (!window.confirm('¿Quitar este mensaje? Dejará de verse en tu perfil y en el muro público.')) return;
    setRespondiendo(mensaje.id);
    setMsg(null);
    const { ok, data } = await authJson('DELETE', `/api/athletes/my-messages/${mensaje.id}`, { token: token() });
    setRespondiendo(null);
    if (ok) {
      setMensajes((prev) => (prev || []).filter((m) => m.id !== mensaje.id));
      setMsg({ type: 'ok', text: 'Mensaje quitado.' });
    } else {
      setMsg({ type: 'error', text: data.detail || 'No se pudo quitar el mensaje' });
    }
  };

  const saveSocial = async () => {
    setSavingSocial(true);
    setMsg(null);
    const { ok, data } = await authJson('PUT', '/api/athletes/profile', {
      token: token(),
      body: {
        instagram_url: (socialData.instagram_url || '').trim(),
        strava_url: (socialData.strava_url || '').trim(),
      },
    });
    setSavingSocial(false);
    if (ok) {
      setMsg({ type: 'ok', text: 'Redes guardadas.' });
      fetchAll();
    } else {
      setMsg({ type: 'error', text: data.detail || 'No se pudieron guardar' });
    }
  };

  const saveItra = async () => {
    const url = (itraData.itra_url || '').trim();
    if (url && !/^https?:\/\//i.test(url)) {
      setMsg({ type: 'error', text: 'El enlace debe empezar por http:// o https://' });
      return;
    }
    setSavingItra(true);
    setMsg(null);
    const numero = (v) => (v === '' || v === null || v === undefined ? null : Number(v));
    const { ok, data } = await authJson('PUT', '/api/athletes/profile', {
      token: token(),
      body: {
        itra_url: url,
        itra_snapshot: {
          performance_index: numero(itraData.performance_index),
          level: itraData.level || null,
          age_category: itraData.age_category || null,
          finished_races: numero(itraData.finished_races),
          total_distance_km: numero(itraData.total_distance_km),
          total_elevation_m: numero(itraData.total_elevation_m),
          total_race_time: itraData.total_race_time || null,
          // El backend reemplaza el snapshot entero, así que los resultados
          // que se cargaron desde la web hay que devolverlos tal cual o se
          // perderían al guardar desde aquí.
          results: itraSnap.results || [],
        },
      },
    });
    setSavingItra(false);
    if (ok) {
      setItraEdit(false);
      setMsg({ type: 'ok', text: 'Experiencia actualizada' });
      fetchAll();
    } else {
      setMsg({ type: 'error', text: data.detail || 'No se pudo guardar' });
    }
  };

  const token = () => localStorage.getItem(TOKEN_KEY);

  /** Devuelve si la sesión seguía siendo válida, para poder avisar al llamar. */
  const fetchAll = async () => {
    const { ok, data } = await authJson('GET', '/api/athletes/profile', { token: token() });
    if (!ok) {
      localStorage.removeItem(TOKEN_KEY);
      setView('login');
      return false;
    }
    setAthlete(data);
    setView('panel');
    setSocialData({
      instagram_url: data.instagram_url || '',
      strava_url: data.strava_url || '',
    });
    // Liga el teléfono a su cuenta: es lo que permite que la organización le
    // mande un aviso "a los inscritos" y no solo el de sus favoritos.
    registrarAtleta(data.email);
    recordarUsuarioBiometrico(data.email);
    authJson('GET', '/api/athletes/my-races', { token: token() })
      .then((r) => { if (r.ok) recibirCarreras(r.data); });
    authJson('GET', '/api/athletes/race-history', { token: token() })
      .then((r) => { if (r.ok) setHistory(r.data.history || []); });
    fetchCaps();
    return true;
  };

  /**
   * La sesión que guarda la biometría caduca a los 3 días como cualquier otra.
   * Sin esto, pasado ese plazo el teléfono te reconocía la cara y te dejaba en
   * el login sin explicación, como si Face ID estuviera roto. Se avisa y se
   * borra la credencial guardada, que ya no sirve para nada.
   */
  const sesionBiometricaCaducada = async () => {
    await desactivarBiometria();
    setBio((p) => ({ ...p, activada: false }));
    setMsg({
      type: 'error',
      text: `Tu sesión caducó (dura 3 días). Entra con tu contraseña y vuelve a activar ${bio.nombre || 'la biometría'}.`,
    });
  };

  const fetchCaps = () =>
    authJson('GET', '/api/capacitaciones/list', { token: token() })
      .then((r) => { if (r.ok) setCaps(r.data.capacitaciones || []); });

  /** Inscribirse o darse de baja de una actividad (el mismo endpoint, según el verbo). */
  const toggleCap = async (cap) => {
    if (capBusy) return;
    if (cap.my_registered &&
        !window.confirm(`¿Cancelar tu inscripción a "${cap.name}"?`)) return;
    setCapBusy(cap.id);
    setMsg(null);
    const { ok, data } = await authJson(
      cap.my_registered ? 'DELETE' : 'POST',
      `/api/capacitaciones/${cap.id}/register`,
      { token: token() },
    );
    setCapBusy(null);
    if (ok) {
      setMsg({ type: 'ok', text: cap.my_registered ? 'Inscripción cancelada' : '¡Te inscribiste!' });
      fetchCaps();
    } else {
      setMsg({ type: 'error', text: data.detail || 'No se pudo completar la operación' });
    }
  };

  /**
   * Cancelar la inscripción a una carrera. El backend solo lo permite mientras
   * no haya comprobante de pago; aquí el botón ya se esconde en ese caso, pero
   * la comprobación buena es la suya.
   */
  const cancelarCarrera = async (race) => {
    if (cancelando) return;
    const nombre = race.race_name || race.race_code;
    if (!window.confirm(
      `¿Cancelar tu inscripción a ${nombre}?\n\nPerderás tu lugar y no se puede deshacer.`
    )) return;
    setCancelando(race.registration_id);
    setMsg(null);
    const { ok, data } = await authJson(
      'DELETE', `/api/athletes/cancel-race/${race.registration_id}`, { token: token() },
    );
    setCancelando(null);
    if (ok) {
      setMsg({ type: 'ok', text: 'Inscripción cancelada' });
      authJson('GET', '/api/athletes/my-races', { token: token() })
        .then((r) => { if (r.ok) recibirCarreras(r.data); });
    } else {
      setMsg({ type: 'error', text: data.detail || 'No se pudo cancelar' });
    }
  };

  // Transferir el cupo: primero el aviso, después el correo de quien lo recibe.
  const abrirTransferencia = (race) => {
    const aviso = avisoTransferencia ||
      'Vas a transferir tu cupo. Tu inscripción quedará cancelada y el cupo pasará a la persona cuyo correo escribas.';
    if (!window.confirm(`${aviso}\n\n¿Continuar?`)) return;
    setMsg(null);
    setTransferEmail('');
    setTransferRace(race.registration_id);
  };

  const transferirCupo = async (race) => {
    const email = transferEmail.trim();
    if (!email) {
      setMsg({ type: 'error', text: 'Escribe el correo de la persona que recibe tu cupo' });
      return;
    }
    setTransfiriendo(true);
    setMsg(null);
    const { ok, data } = await authJson(
      'POST', `/api/athletes/transferir-cupo/${race.registration_id}`,
      { token: token(), body: { email, confirmo: true } },
    );
    setTransfiriendo(false);
    if (ok) {
      setTransferRace(null);
      setMsg({ type: 'ok', text: data.message || 'Cupo transferido' });
      authJson('GET', '/api/athletes/my-races', { token: token() })
        .then((r) => { if (r.ok) recibirCarreras(r.data); });
    } else {
      setMsg({ type: 'error', text: data.detail || 'No se pudo transferir el cupo' });
    }
  };

  const anularTransferencia = async (t) => {
    if (!window.confirm(
      '¿Anular la transferencia?\n\nTu inscripción vuelve a estar como estaba y la otra persona ya no podrá quedarse con tu cupo.'
    )) return;
    setMsg(null);
    const { ok, data } = await authJson(
      'DELETE', `/api/athletes/transferir-cupo/${t.registration_id}`, { token: token() },
    );
    setMsg(ok
      ? { type: 'ok', text: data.message || 'Transferencia anulada' }
      : { type: 'error', text: data.detail || 'No se pudo anular' });
    authJson('GET', '/api/athletes/my-races', { token: token() })
      .then((r) => { if (r.ok) recibirCarreras(r.data); });
  };

  /**
   * Puerta de entrada al perfil.
   *
   * Con biometría activada se pide la cara o la huella SIEMPRE, aunque la
   * sesión siga abierta: el teléfono se presta y se deja encima de la mesa, y
   * aquí dentro hay datos médicos y de contacto. Sin biometría, la sesión de la
   * app dura 3 horas y luego toca la contraseña, aunque el token del backend
   * aguante más.
   */
  useEffect(() => {
    let cancelado = false;
    (async () => {
      const estado = await estadoBiometria();
      if (cancelado) return;
      setBio(estado);
      // Con la biometría activada ya sabemos de quién es la cuenta: se deja
      // puesto el correo para que, si decide entrar con contraseña, solo tenga
      // que escribir esa.
      if (estado.usuario) setEmail(estado.usuario);

      if (estado.activada) {
        setView('bloqueado');
        const guardado = await entrarConBiometria();
        if (cancelado) return;
        if (!guardado) return;                       // canceló: se queda bloqueado
        localStorage.setItem(TOKEN_KEY, guardado);
        marcarAcceso();
        if (!(await fetchAll()) && !cancelado) await sesionBiometricaCaducada();
        return;
      }

      if (accesoCaducado()) {
        cerrarSesion();
        setMsg({ type: 'error', text: `Han pasado más de ${HORAS_SESION} horas. Entra otra vez.` });
        setView('login');
        return;
      }
      if (token()) fetchAll();
    })();
    return () => { cancelado = true; };
  }, []);

  const doLogin = async (e) => {
    e.preventDefault();
    setLoading(true);
    setMsg(null);
    const { ok, status, data } = await authJson('POST', '/api/athletes/login', { body: { email: email.trim(), password } });
    setLoading(false);
    if (ok) {
      localStorage.setItem(TOKEN_KEY, data.token);
      marcarAcceso();
      if (conBio && bio.disponible && !bio.activada) {
        const { ok: okBio } = await activarBiometria(email.trim(), data.token);
        if (okBio) {
          setBio((p) => ({ ...p, activada: true }));
          setMsg({ type: 'ok', text: `Listo: la próxima vez entra con ${bio.nombre}.` });
        }
      }
      // Login hecho: a la carrera de entrada (la elegida o la más próxima).
      await fetchAll();
      navigate('/live/ir');
    } else if (status === 403) {
      setPendingEmail(email.trim());
      setCode('');
      setMsg({ type: 'ok', text: 'Te enviamos un código de verificación a tu correo.' });
      setView('verificar');
    } else {
      setMsg({ type: 'error', text: data.detail || 'Error al iniciar sesión' });
    }
  };

  const entrarBiometrico = async () => {
    if (bioBusy) return;
    setBioBusy(true);
    setMsg(null);
    const guardado = await entrarConBiometria();
    setBioBusy(false);
    if (guardado) {
      localStorage.setItem(TOKEN_KEY, guardado);
      marcarAcceso();
      if (!(await fetchAll())) await sesionBiometricaCaducada();
      else navigate('/live/ir');
    } else {
      setMsg({ type: 'error', text: 'No se pudo verificar. Entra con tu contraseña.' });
    }
  };

  /** Activa o quita el acceso con cara o huella para esta cuenta. */
  const toggleBiometria = async () => {
    if (bioBusy) return;
    setBioBusy(true);
    setMsg(null);
    if (bio.activada) {
      await desactivarBiometria();
      setBio((p) => ({ ...p, activada: false }));
      setMsg({ type: 'ok', text: `${bio.nombre} desactivado.` });
    } else {
      const { ok } = await activarBiometria(athlete?.email, token());
      if (ok) {
        setBio((p) => ({ ...p, activada: true }));
        setMsg({ type: 'ok', text: `Listo: la próxima vez entra con ${bio.nombre}.` });
      } else {
        setMsg({ type: 'error', text: 'No se pudo activar. Inténtalo de nuevo.' });
      }
    }
    setBioBusy(false);
  };

  useEffect(() => {
    if (tab === 'mensajes') cargarMensajes(carreraMsg);
  }, [tab, carreraMsg, cargarMensajes]);

  const startRegistro = () => {
    setRegData({
      email: email || '', password: '', nombre: '', apellidos: '', telefono: '',
      fecha_nacimiento: '', sexo: '', ciudad_residencia: '',
    });
    setMsg(null);
    setView('registro');
  };

  const updReg = (campo) => (e) => setRegData((p) => ({ ...p, [campo]: e.target.value }));

  /**
   * Alta de cuenta. El backend crea el perfil y manda un código al correo, así
   * que se sigue por la misma pantalla de verificación que ya usaba el login.
   */
  const doRegistro = async (e) => {
    e.preventDefault();
    if ((regData.password || '').length < 8) {
      setMsg({ type: 'error', text: 'La contraseña debe tener al menos 8 caracteres' });
      return;
    }
    setLoading(true);
    setMsg(null);
    const { ok, data } = await authJson('POST', '/api/athletes/register', {
      body: {
        ...regData,
        email: (regData.email || '').trim().toLowerCase(),
        nacionalidad: 'DOM',
      },
    });
    setLoading(false);
    if (ok) {
      setPendingEmail(regData.email.trim().toLowerCase());
      setCode('');
      setMsg({ type: 'ok', text: 'Cuenta creada. Te enviamos un código a tu correo.' });
      setView('verificar');
    } else {
      setMsg({ type: 'error', text: data.detail || 'No se pudo crear la cuenta' });
    }
  };

  const doVerify = async (e) => {
    e.preventDefault();
    setLoading(true);
    setMsg(null);
    const { ok, data } = await authJson('POST', '/api/athletes/verify-email', {
      body: { email: pendingEmail, code },
    });
    setLoading(false);
    if (ok) {
      localStorage.setItem(TOKEN_KEY, data.token);
      marcarAcceso();
      await fetchAll();
      navigate('/live/ir');
    } else {
      setMsg({ type: 'error', text: data.detail || 'Código incorrecto' });
    }
  };

  const doForgot = async (e) => {
    e.preventDefault();
    if (!email) {
      setMsg({ type: 'error', text: 'Escribe tu email primero' });
      return;
    }
    setLoading(true);
    setMsg(null);
    const { ok } = await authJson('POST', '/api/athletes/forgot-password', { body: { email: email.trim() } });
    setLoading(false);
    if (ok) {
      setPendingEmail(email.trim());
      setCode('');
      setNewPassword('');
      setMsg({ type: 'ok', text: 'Código enviado a tu correo.' });
      setView('restablecer');
    } else {
      setMsg({ type: 'error', text: 'No se pudo enviar el código' });
    }
  };

  const doReset = async (e) => {
    e.preventDefault();
    setLoading(true);
    setMsg(null);
    const { ok, data } = await authJson('POST', '/api/athletes/reset-password', {
      body: { email: pendingEmail, code, new_password: newPassword },
    });
    setLoading(false);
    if (ok) {
      setMsg({ type: 'ok', text: 'Contraseña actualizada. Inicia sesión.' });
      setView('login');
    } else {
      setMsg({ type: 'error', text: data.detail || 'Error al restablecer' });
    }
  };

  const startEdit = () => {
    setEditData({
      nombre: athlete?.nombre || '', apellidos: athlete?.apellidos || '',
      telefono: athlete?.telefono || '', fecha_nacimiento: athlete?.fecha_nacimiento || '',
      sexo: athlete?.sexo || '', nacionalidad: athlete?.nacionalidad || '',
      ciudad_residencia: athlete?.ciudad_residencia || '',
      tipo_sangre: athlete?.tipo_sangre || '',
      condicion_medica: athlete?.condicion_medica || 'No',
      condicion_medica_detalle: athlete?.condicion_medica_detalle || '',
      alergias: athlete?.alergias || 'No',
      alergias_detalle: athlete?.alergias_detalle || '',
      contacto_emergencia_nombre: athlete?.contacto_emergencia_nombre || '',
      contacto_emergencia_relacion: athlete?.contacto_emergencia_relacion || '',
      contacto_emergencia_telefono: athlete?.contacto_emergencia_telefono || '',
      talla_camiseta: athlete?.talla_camiseta || '',
      personalizacion_camiseta: athlete?.personalizacion_camiseta || '',
      como_se_entero: athlete?.como_se_entero || '',
    });
    setEditMode(true);
    setMsg(null);
  };

  const saveEdit = async () => {
    setLoading(true);
    setMsg(null);
    const { ok, data } = await authJson('PUT', '/api/athletes/profile', { token: token(), body: editData });
    setLoading(false);
    if (ok) {
      setEditMode(false);
      setMsg({ type: 'ok', text: 'Perfil actualizado' });
      fetchAll();
    } else {
      setMsg({ type: 'error', text: data.detail || 'Error al guardar' });
    }
  };

  const changePassword = async () => {
    if (!pwdData.current_password || !pwdData.new_password) {
      setMsg({ type: 'error', text: 'Completa todos los campos' });
      return;
    }
    if (pwdData.new_password.length < 6) {
      setMsg({ type: 'error', text: 'La nueva contraseña debe tener al menos 6 caracteres' });
      return;
    }
    if (pwdData.new_password !== pwdData.confirm_password) {
      setMsg({ type: 'error', text: 'Las contraseñas no coinciden' });
      return;
    }
    setLoading(true);
    setMsg(null);
    const { ok, data } = await authJson('POST', '/api/athletes/change-password', {
      token: token(),
      body: { current_password: pwdData.current_password, new_password: pwdData.new_password },
    });
    setLoading(false);
    if (ok) {
      setShowPwdForm(false);
      setPwdData({ current_password: '', new_password: '', confirm_password: '' });
      setMsg({ type: 'ok', text: 'Contraseña actualizada' });
    } else {
      setMsg({ type: 'error', text: data.detail || 'Error al cambiar la contraseña' });
    }
  };

  const inscribeRace = async () => {
    if (!inscriptionData.motivacion) {
      setMsg({ type: 'error', text: 'Indica qué te motiva a participar' });
      return;
    }
    setInscribing(true);
    setMsg(null);
    const { ok, data } = await authJson('POST', '/api/athletes/register-race', {
      token: token(),
      body: {
        race_code: config?.code,
        motivacion: inscriptionData.motivacion,
        anos_experiencia: inscriptionData.anos_experiencia ? parseInt(inscriptionData.anos_experiencia, 10) : null,
        maxima_distancia_km: inscriptionData.maxima_distancia_km ? parseFloat(inscriptionData.maxima_distancia_km) : null,
        vueltas_aspiradas: inscriptionData.vueltas_aspiradas,
        tiene_carpa: inscriptionData.tiene_carpa,
        hospedaje: inscriptionData.hospedaje,
        acompanantes: inscriptionData.acompanantes ? parseInt(inscriptionData.acompanantes, 10) : null,
      },
    });
    setInscribing(false);
    if (ok) {
      setShowInscription(false);
      setMsg({
        type: 'ok',
        text: data.transferido
          ? `${data.message}. Tu BIB es el #${data.bib}`
          : data.waitlisted
          ? 'Inscripción recibida: la carrera alcanzó su cupo y quedaste en lista de espera. Te avisaremos por correo si se libera un lugar.'
          : `¡Inscripción realizada! Tu BIB es el #${data.bib}`,
      });
      authJson('GET', '/api/athletes/my-races', { token: token() })
        .then((r) => { if (r.ok) recibirCarreras(r.data); });
    } else {
      setMsg({ type: 'error', text: data.detail || 'Error al inscribirse' });
    }
  };

  const uploadPhoto = async (e) => {
    const file = e.target.files[0];
    e.target.value = '';
    if (!file) return;
    // Mismos límites que el sitio: alta resolución para la credencial
    if (file.size < 1024 * 1024) {
      setMsg({ type: 'error', text: 'La foto debe ser de alta resolución (mínimo 1MB)' });
      return;
    }
    if (file.size > 10 * 1024 * 1024) {
      setMsg({ type: 'error', text: 'El archivo es demasiado grande (máximo 10MB)' });
      return;
    }
    setUploadingPhoto(true);
    setMsg(null);
    try {
      const fd = new FormData();
      fd.append('photo', file);
      const res = await fetch(`${API}/api/athletes/upload-photo`, {
        method: 'POST',
        headers: { Authorization: `Bearer ${token()}` },
        body: fd,
      });
      if (!res.ok) {
        const err = await res.json().catch(() => ({}));
        throw new Error(err.detail || 'No se pudo subir la foto');
      }
      setMsg({ type: 'ok', text: 'Foto actualizada' });
      fetchAll();
    } catch (err) {
      setMsg({ type: 'error', text: err.message });
    } finally {
      setUploadingPhoto(false);
    }
  };

  const openReceiptForm = async (race) => {
    setReceiptRace(race.registration_id);
    setReceiptFile(null);
    setReceiptData({ payment_date: '', bank_origin: '', transfer_number: '', monto_pagado: '' });
    setReceiptInfo(null);
    setMontoEsperado(0);
    setMsg(null);
    try {
      const res = await fetch(`${API}/api/registration/payment-info/${race.edit_token}`);
      if (res.ok) {
        const data = await res.json();
        setReceiptInfo(data.race_config || null);
        setMontoEsperado(Number(data.monto_esperado ?? data.race_config?.registration_cost ?? 0));
      }
    } catch { /* la info bancaria es opcional */ }
  };

  const montoDeclarado = Number(receiptData.monto_pagado) || 0;
  const reciboEsAbono = montoEsperado > 0 && montoDeclarado > 0 && montoDeclarado < montoEsperado;

  const pickReceiptFile = (e) => {
    const file = e.target.files[0];
    if (!file) return;
    const allowed = ['image/jpeg', 'image/jpg', 'image/png', 'image/webp', 'application/pdf'];
    if (!allowed.includes(file.type)) {
      setMsg({ type: 'error', text: 'Formato no válido. Usa JPG, PNG, WebP o PDF.' });
      return;
    }
    if (file.size > 10 * 1024 * 1024) {
      setMsg({ type: 'error', text: 'El archivo es demasiado grande (máximo 10MB)' });
      return;
    }
    setMsg(null);
    setReceiptFile(file);
  };

  const submitReceipt = async (race) => {
    if (!receiptFile) {
      setMsg({ type: 'error', text: 'Selecciona la imagen o PDF del comprobante' });
      return;
    }
    if (!receiptData.payment_date) {
      setMsg({ type: 'error', text: 'Indica la fecha del pago' });
      return;
    }
    if (!receiptData.bank_origin) {
      setMsg({ type: 'error', text: 'Indica el banco desde donde pagaste' });
      return;
    }
    if (!(montoDeclarado > 0)) {
      setMsg({ type: 'error', text: 'Indica cuánto pagaste' });
      return;
    }
    if (reciboEsAbono) {
      setMsg({ type: 'error', text: 'Eso es un abono: pide más tiempo para pagar y súbelo por ahí' });
      return;
    }
    setSubmittingReceipt(true);
    setMsg(null);
    try {
      const fd = new FormData();
      fd.append('receipt_image', receiptFile);
      fd.append('payment_date', receiptData.payment_date);
      fd.append('bank_origin', receiptData.bank_origin);
      fd.append('monto_pagado', receiptData.monto_pagado);
      if (receiptData.transfer_number) fd.append('transfer_number', receiptData.transfer_number);
      const res = await fetch(`${API}/api/registration/submit-payment-receipt/${race.edit_token}`, {
        method: 'POST',
        body: fd,
      });
      if (!res.ok) {
        const err = await res.json().catch(() => ({}));
        throw new Error(err.detail || 'Error al enviar el comprobante');
      }
      setReceiptRace(null);
      setMsg({ type: 'ok', text: '¡Comprobante enviado! El equipo lo revisará pronto.' });
      authJson('GET', '/api/athletes/my-races', { token: token() })
        .then((r) => { if (r.ok) recibirCarreras(r.data); });
    } catch (err) {
      setMsg({ type: 'error', text: err.message });
    } finally {
      setSubmittingReceipt(false);
    }
  };

  const abrirFormPlazo = async (race) => {
    setPlazoRace(race.registration_id);
    setPlazoFile(null);
    setPlazoData({ monto_abonado: '', fecha_propuesta: '', payment_date: '', bank_origin: '', transfer_number: '' });
    setPlazoInfo(null);
    setMsg(null);
    // El GET del plazo trae de una vez el costo, el abono mínimo, la fecha
    // tope y los datos bancarios: sin él habría que adivinar los límites, y
    // `my-races` no devuelve el costo.
    try {
      const res = await fetch(`${API}/api/registration/plazo/${race.edit_token}`);
      if (res.ok) setPlazoInfo(await res.json());
    } catch { /* sin los límites el formulario sigue: los valida el backend */ }
  };

  const elegirArchivoPlazo = (e) => {
    const file = e.target.files[0];
    if (!file) return;
    const allowed = ['image/jpeg', 'image/jpg', 'image/png', 'image/webp', 'application/pdf'];
    if (!allowed.includes(file.type)) {
      setMsg({ type: 'error', text: 'Formato no válido. Usa JPG, PNG, WebP o PDF.' });
      return;
    }
    if (file.size > 10 * 1024 * 1024) {
      setMsg({ type: 'error', text: 'El archivo es demasiado grande (máximo 10MB)' });
      return;
    }
    setMsg(null);
    setPlazoFile(file);
  };

  const enviarPlazo = async (race) => {
    if (!plazoData.monto_abonado) {
      setMsg({ type: 'error', text: 'Escribe cuánto abonaste' });
      return;
    }
    if (!plazoData.fecha_propuesta) {
      setMsg({ type: 'error', text: 'Elige cuándo saldarás el resto' });
      return;
    }
    if (!plazoFile) {
      setMsg({ type: 'error', text: 'Adjunta el comprobante de tu abono' });
      return;
    }
    if (!plazoData.payment_date) {
      setMsg({ type: 'error', text: 'Indica la fecha del abono' });
      return;
    }
    if (!plazoData.bank_origin) {
      setMsg({ type: 'error', text: 'Indica el banco desde donde pagaste' });
      return;
    }
    setEnviandoPlazo(true);
    setMsg(null);
    try {
      const fd = new FormData();
      fd.append('monto_abonado', plazoData.monto_abonado);
      fd.append('fecha_propuesta', plazoData.fecha_propuesta);
      fd.append('payment_date', plazoData.payment_date);
      fd.append('bank_origin', plazoData.bank_origin);
      if (plazoData.transfer_number) fd.append('transfer_number', plazoData.transfer_number);
      fd.append('receipt_image', plazoFile);
      const res = await fetch(`${API}/api/registration/plazo/${race.edit_token}`, {
        method: 'POST',
        body: fd,
      });
      if (!res.ok) {
        const err = await res.json().catch(() => ({}));
        throw new Error(err.detail || 'No se pudo enviar la solicitud');
      }
      setPlazoRace(null);
      setMsg({ type: 'ok', text: 'Solicitud enviada. Tu cupo queda reservado en cuanto la aprobemos.' });
      authJson('GET', '/api/athletes/my-races', { token: token() })
        .then((r) => { if (r.ok) recibirCarreras(r.data); });
    } catch (err) {
      setMsg({ type: 'error', text: err.message });
    } finally {
      setEnviandoPlazo(false);
    }
  };

  const upd = (field) => (e) => setEditData((p) => ({ ...p, [field]: e.target.value }));

  /* ---------------- vistas de autenticación ---------------- */

  // Las pantallas de acceso van con la paleta oscura fija, sea cual sea el
  // tema: son parte del camino de entrada, que es nocturno de principio a fin.
  const Tacc = THEMES.dark;

  const authCard = (title, subtitle, body) => (
    <TarjetaAcceso Icono={User} titulo={title} subtitulo={subtitle}>
      {body}
      <Msg T={Tacc} msg={msg} />
    </TarjetaAcceso>
  );

  if (view === 'cargando') {
    return (
      <Screen title="Perfil del corredor">
        <p className={`text-center text-sm py-16 ${T.muted}`}>Cargando…</p>
      </Screen>
    );
  }

  // Biometría activada y todavía sin pasar: el perfil no se enseña.
  if (view === 'bloqueado') {
    return (
      <Screen title="Perfil del corredor">
        <div className="px-4 py-10 text-center">
          <span className="w-20 h-20 rounded-full bg-[#E77622]/15 flex items-center justify-center mx-auto mb-5">
            <ScanFace className="w-9 h-9 text-[#E77622]" />
          </span>
          <p className="font-bold">Perfil protegido</p>
          <p className={`text-xs mt-1.5 mb-6 leading-relaxed ${T.muted}`}>
            Usa {bio.nombre || 'tu biometría'} para entrar.
          </p>
          <Msg T={T} msg={msg} />
          <button
            onClick={entrarBiometrico}
            disabled={bioBusy}
            className="w-full flex items-center justify-center gap-2 bg-[#E77622] text-white font-bold rounded-xl py-3 text-sm disabled:opacity-50"
          >
            {bioBusy ? <Loader2 className="w-4 h-4 animate-spin" /> : <ScanFace className="w-4 h-4" />}
            {bioBusy ? 'Verificando…' : `Entrar con ${bio.nombre}`}
          </button>
          <button
            onClick={async () => {
              // El correo se lee antes de apagar la biometría, que se lo lleva
              const correo = bio.usuario || email;
              await desactivarBiometria();
              setBio((p) => ({ ...p, activada: false }));
              cerrarSesion();
              setEmail(correo);
              setView('login');
            }}
            className={`block mx-auto text-xs underline mt-5 ${T.muted}`}
          >
            Entrar con mi contraseña
          </button>
        </div>
      </Screen>
    );
  }

  if (view === 'login') {
    return (
      <PantallaAcceso>
        {authCard('Mi cuenta de atleta', 'Usa la misma cuenta del sitio web', (
          <form onSubmit={doLogin} className="space-y-3">
            <Field T={Tacc} label="Email">
              <TextInput T={Tacc} type="email" value={email} onChange={(e) => setEmail(e.target.value)} required autoComplete="email" />
            </Field>
            <Field T={Tacc} label="Contraseña">
              <div className="relative">
                <TextInput T={Tacc} type={showPwd ? 'text' : 'password'} value={password} onChange={(e) => setPassword(e.target.value)} required autoComplete="current-password" />
                <button type="button" onClick={() => setShowPwd(!showPwd)} className={`absolute right-3 top-1/2 -translate-y-1/2 ${Tacc.muted}`} aria-label="Mostrar contraseña">
                  {showPwd ? <EyeOff className="w-4 h-4" /> : <Eye className="w-4 h-4" />}
                </button>
              </div>
            </Field>
            {bio.disponible && !bio.activada && (
              <button
                type="button"
                onClick={() => setConBio(!conBio)}
                className="w-full flex items-center gap-2.5 text-left"
              >
                <span className={`w-5 h-5 rounded-md border-2 flex items-center justify-center shrink-0 ${conBio ? 'bg-[#E77622] border-[#E77622]' : 'border-gray-500/50'}`}>
                  {conBio && <Check className="w-3 h-3 text-white" />}
                </span>
                <span className="text-xs flex items-center gap-1.5">
                  <ScanFace className="w-4 h-4 text-[#E77622]" /> Entrar con {bio.nombre} la próxima vez
                </span>
              </button>
            )}
            <PrimaryButton type="submit" disabled={loading}>
              {loading ? 'Entrando…' : 'Iniciar sesión'}
            </PrimaryButton>
            {bio.activada && (
              <button
                type="button"
                onClick={entrarBiometrico}
                disabled={bioBusy}
                className={`w-full flex items-center justify-center gap-2 rounded-xl py-3 text-sm font-bold border disabled:opacity-50 ${Tacc.divider}`}
              >
                <ScanFace className="w-4 h-4 text-[#E77622]" />
                {bioBusy ? 'Verificando…' : `Entrar con ${bio.nombre}`}
              </button>
            )}
            <div className="flex justify-between pt-1">
              <button type="button" onClick={doForgot} className={`text-xs underline ${Tacc.muted}`}>
                Olvidé mi contraseña
              </button>
              <button type="button" onClick={startRegistro} className="text-xs underline text-[#E77622]">
                Crear cuenta
              </button>
            </div>
          </form>
        ))}
      </PantallaAcceso>
    );
  }

  if (view === 'registro') {
    return (
      <PantallaAcceso>
        {authCard('Crear mi cuenta', 'Con ella te inscribes y sigues tu carrera', (
          <form onSubmit={doRegistro} className="space-y-3">
            <div className="grid grid-cols-2 gap-3">
              <Field T={Tacc} label="Nombre *">
                <TextInput T={Tacc} value={regData.nombre} onChange={updReg('nombre')} required autoComplete="given-name" />
              </Field>
              <Field T={Tacc} label="Apellidos *">
                <TextInput T={Tacc} value={regData.apellidos} onChange={updReg('apellidos')} required autoComplete="family-name" />
              </Field>
            </div>
            <Field T={Tacc} label="Email *">
              <TextInput T={Tacc} type="email" inputMode="email" autoCapitalize="none" value={regData.email} onChange={updReg('email')} required autoComplete="email" />
            </Field>
            <Field T={Tacc} label="Contraseña * (mínimo 8 caracteres)">
              <div className="relative">
                <TextInput T={Tacc} type={showPwd ? 'text' : 'password'} value={regData.password} onChange={updReg('password')} required autoComplete="new-password" />
                <button type="button" onClick={() => setShowPwd(!showPwd)} className={`absolute right-3 top-1/2 -translate-y-1/2 ${Tacc.muted}`} aria-label="Mostrar contraseña">
                  {showPwd ? <EyeOff className="w-4 h-4" /> : <Eye className="w-4 h-4" />}
                </button>
              </div>
            </Field>
            <div className="grid grid-cols-2 gap-3">
              <Field T={Tacc} label="Teléfono">
                <TextInput T={Tacc} type="tel" inputMode="tel" value={regData.telefono} onChange={updReg('telefono')} autoComplete="tel" />
              </Field>
              <Field T={Tacc} label="Sexo">
                <SelectInput T={Tacc} options={SEXOS} value={regData.sexo} onChange={updReg('sexo')} />
              </Field>
            </div>
            <Field T={Tacc} label="Fecha de nacimiento">
              <DateField
                T={Tacc}
                title="Fecha de nacimiento"
                value={regData.fecha_nacimiento}
                onChange={(v) => setRegData((p) => ({ ...p, fecha_nacimiento: v }))}
              />
            </Field>
            <Field T={Tacc} label="Ciudad de residencia">
              <TextInput T={Tacc} value={regData.ciudad_residencia} onChange={updReg('ciudad_residencia')} />
            </Field>
            <p className={`text-[11px] leading-relaxed ${Tacc.muted}`}>
              Los datos médicos y el contacto de emergencia se completan después,
              en la pestaña Datos. Hacen falta para poder inscribirte a la carrera.
            </p>
            <PrimaryButton type="submit" disabled={loading}>
              {loading ? 'Creando…' : 'Crear cuenta'}
            </PrimaryButton>
            <button type="button" onClick={() => { setView('login'); setMsg(null); }} className={`block mx-auto text-xs underline ${Tacc.muted}`}>
              Ya tengo cuenta
            </button>
          </form>
        ))}
      </PantallaAcceso>
    );
  }

  if (view === 'verificar') {
    return (
      <PantallaAcceso>
        {authCard('Verifica tu email', `Enviamos un código a ${pendingEmail}`, (
          <form onSubmit={doVerify} className="space-y-3">
            <Field T={Tacc} label="Código de verificación">
              <TextInput T={Tacc} inputMode="numeric" value={code} onChange={(e) => setCode(e.target.value)} required />
            </Field>
            <PrimaryButton type="submit" disabled={loading}>
              {loading ? 'Verificando…' : 'Verificar'}
            </PrimaryButton>
            <button type="button" onClick={() => setView('login')} className={`block mx-auto text-xs underline ${Tacc.muted}`}>
              Volver
            </button>
          </form>
        ))}
      </PantallaAcceso>
    );
  }

  if (view === 'restablecer') {
    return (
      <PantallaAcceso>
        {authCard('Restablecer contraseña', `Enviamos un código a ${pendingEmail}`, (
          <form onSubmit={doReset} className="space-y-3">
            <Field T={Tacc} label="Código recibido">
              <TextInput T={Tacc} inputMode="numeric" value={code} onChange={(e) => setCode(e.target.value)} required />
            </Field>
            <Field T={Tacc} label="Nueva contraseña">
              <TextInput T={Tacc} type="password" value={newPassword} onChange={(e) => setNewPassword(e.target.value)} required minLength={6} />
            </Field>
            <PrimaryButton type="submit" disabled={loading}>
              {loading ? 'Guardando…' : 'Guardar contraseña'}
            </PrimaryButton>
            <button type="button" onClick={() => setView('login')} className={`block mx-auto text-xs underline ${Tacc.muted}`}>
              Volver
            </button>
          </form>
        ))}
      </PantallaAcceso>
    );
  }

  /* ---------------- panel del atleta ---------------- */

  return (
    <Screen title="Perfil del corredor">
      <div className="px-4 py-4 space-y-4">
        {/* Cabecera */}
        <div className={`rounded-2xl px-4 py-4 flex items-center gap-4 ${T.card}`}>
          {/* Tocar la foto abre la cámara o la galería del teléfono */}
          <label className="relative shrink-0 cursor-pointer">
            {athlete?.photo_url ? (
              <img
                src={`${API}${athlete.photo_url}`}
                alt={athlete.nombre}
                className="w-16 h-16 rounded-full object-cover border-2 border-[#E77622]"
              />
            ) : (
              <span className={`w-16 h-16 rounded-full flex items-center justify-center text-lg font-extrabold ${T.avatar}`}>
                {initialsOf(athlete?.nombre, athlete?.apellidos)}
              </span>
            )}
            <span className="absolute -bottom-0.5 -right-0.5 w-6 h-6 rounded-full bg-[#E77622] flex items-center justify-center border-2 border-[#0C0C0C]">
              {uploadingPhoto
                ? <Loader2 className="w-3 h-3 text-white animate-spin" />
                : <Camera className="w-3 h-3 text-white" />}
            </span>
            <input
              type="file"
              accept="image/jpeg,image/png,image/webp"
              onChange={uploadPhoto}
              disabled={uploadingPhoto}
              className="hidden"
            />
          </label>
          <div className="min-w-0 flex-1">
            <p className="font-bold truncate">{athlete?.nombre} {athlete?.apellidos}</p>
            {athlete?.nacionalidad && (
              <p className={`text-xs mt-0.5 ${T.muted}`}>{flagOf(athlete.nacionalidad)} {athlete.nacionalidad}</p>
            )}
          </div>
          {/* Los ajustes de la cuenta —quién te ve, cómo entras, tu contraseña—
              no son datos del corredor: estaban mezclados en la pestaña Datos,
              entre el tipo de sangre y la talla de camiseta. */}
          <button
            aria-label="Ajustes de la cuenta"
            onClick={() => { setTab(tab === 'ajustes' ? 'datos' : 'ajustes'); setMsg(null); }}
            className={`w-9 h-9 rounded-full flex items-center justify-center shrink-0 ${tab === 'ajustes' ? T.chipOn : T.actionChip}`}
          >
            <Settings className={`w-4 h-4 ${tab === 'ajustes' ? '' : 'text-[#E77622]'}`} />
          </button>
        </div>

        <Msg T={T} msg={msg} />

        {/* Pestañas solo con icono: con texto no caben las cinco en un teléfono
            estrecho y alguna quedaba fuera de la pantalla. Repartidas a partes
            iguales entran siempre. El nombre de la sección lo dice el título de
            la tarjeta que se abre debajo. */}
        <div className="flex gap-1.5">
          {TABS.map(({ key, label, icon: Icon }) => (
            <button
              key={key}
              onClick={() => setTab(key)}
              aria-current={tab === key}
              aria-label={label}
              title={label}
              className={`flex-1 flex items-center justify-center py-2.5 rounded-xl ${
                tab === key ? T.chipOn : T.chip
              }`}
            >
              <Icon className="w-[18px] h-[18px]" />
            </button>
          ))}
        </div>

        {tab === 'datos' && (
        <div className={`rounded-2xl px-4 py-4 ${T.card}`}>
          <div className="flex items-center justify-between mb-2">
            <h3 className="text-sm font-bold flex items-center gap-2">
              <User className="w-4 h-4 text-[#E77622]" /> Datos personales
            </h3>
            {!editMode && (
              <button onClick={startEdit} className="flex items-center gap-1 text-xs font-bold text-[#E77622]">
                <Pencil className="w-3.5 h-3.5" /> Editar
              </button>
            )}
          </div>

          {/* Sin estos datos el bloque de inscripción no aparece; decirlo evita
              que alguien recién registrado no entienda por qué no puede
              inscribirse. */}
          {!editMode && athlete && !athlete.profile_complete && (
            <div className={`rounded-xl px-3 py-3 mb-3 ${T.itraBox}`}>
              <p className={`text-[11px] leading-relaxed ${T.muted}`}>
                Para poder inscribirte a la carrera faltan tu <strong>tipo de sangre</strong>,
                la <strong>talla de camiseta</strong> y el <strong>contacto de emergencia</strong>.
                Toca Editar y complétalos.
              </p>
            </div>
          )}

          {!editMode ? (
            <div>
              {/* El correo baja aquí desde la cabecera: sigue haciendo falta
                  para saber con qué cuenta se entró, pero no tiene por qué
                  encabezar la pantalla. */}
              <InfoRow T={T} label="Correo" value={athlete?.email} />
              <InfoRow T={T} label="Teléfono" value={athlete?.telefono} />
              <InfoRow T={T} label="Fecha de nacimiento" value={athlete?.fecha_nacimiento} />
              <InfoRow T={T} label="Sexo" value={athlete?.sexo} />
              <InfoRow T={T} label="Ciudad" value={athlete?.ciudad_residencia} />
              <InfoRow T={T} label="Tipo de sangre" value={athlete?.tipo_sangre} />
              <InfoRow T={T} label="Condición médica" value={athlete?.condicion_medica === 'Si' ? athlete?.condicion_medica_detalle : 'No'} />
              <InfoRow T={T} label="Alergias" value={athlete?.alergias === 'Si' ? athlete?.alergias_detalle : 'No'} />
              <InfoRow T={T} label="Contacto de emergencia" value={athlete?.contacto_emergencia_nombre} />
              <InfoRow T={T} label="Teléfono de emergencia" value={athlete?.contacto_emergencia_telefono} />
              <InfoRow T={T} label="Talla de camiseta" value={athlete?.talla_camiseta} />
              <InfoRow T={T} label="Nombre en camiseta" value={athlete?.personalizacion_camiseta} />
            </div>
          ) : (
            <div className="space-y-3 mt-2">
              <div className="grid grid-cols-2 gap-3">
                <Field T={T} label="Nombre"><TextInput T={T} value={editData.nombre} onChange={upd('nombre')} /></Field>
                <Field T={T} label="Apellidos"><TextInput T={T} value={editData.apellidos} onChange={upd('apellidos')} /></Field>
              </div>
              <div className="grid grid-cols-2 gap-3">
                <Field T={T} label="Teléfono"><TextInput T={T} value={editData.telefono} onChange={upd('telefono')} /></Field>
                <Field T={T} label="Fecha de nacimiento">
                  <DateField T={T} title="Fecha de nacimiento" value={editData.fecha_nacimiento} onChange={(v) => setEditData((p) => ({ ...p, fecha_nacimiento: v }))} />
                </Field>
              </div>
              <div className="grid grid-cols-2 gap-3">
                <Field T={T} label="Sexo"><SelectInput T={T} options={SEXOS} value={editData.sexo} onChange={upd('sexo')} /></Field>
                <Field T={T} label="Tipo de sangre"><SelectInput T={T} options={SANGRES} value={editData.tipo_sangre} onChange={upd('tipo_sangre')} /></Field>
              </div>
              <Field T={T} label="Ciudad de residencia"><TextInput T={T} value={editData.ciudad_residencia} onChange={upd('ciudad_residencia')} /></Field>
              <div className="grid grid-cols-2 gap-3">
                <Field T={T} label="¿Condición médica?"><SelectInput T={T} options={['No', 'Si']} value={editData.condicion_medica} onChange={upd('condicion_medica')} /></Field>
                <Field T={T} label="¿Alergias?"><SelectInput T={T} options={['No', 'Si']} value={editData.alergias} onChange={upd('alergias')} /></Field>
              </div>
              {editData.condicion_medica === 'Si' && (
                <Field T={T} label="Detalle de condición médica"><TextInput T={T} value={editData.condicion_medica_detalle} onChange={upd('condicion_medica_detalle')} /></Field>
              )}
              {editData.alergias === 'Si' && (
                <Field T={T} label="Detalle de alergias"><TextInput T={T} value={editData.alergias_detalle} onChange={upd('alergias_detalle')} /></Field>
              )}
              <Field T={T} label="Contacto de emergencia"><TextInput T={T} value={editData.contacto_emergencia_nombre} onChange={upd('contacto_emergencia_nombre')} /></Field>
              <div className="grid grid-cols-2 gap-3">
                <Field T={T} label="Relación"><TextInput T={T} value={editData.contacto_emergencia_relacion} onChange={upd('contacto_emergencia_relacion')} /></Field>
                <Field T={T} label="Teléfono"><TextInput T={T} value={editData.contacto_emergencia_telefono} onChange={upd('contacto_emergencia_telefono')} /></Field>
              </div>
              <div className="grid grid-cols-2 gap-3">
                <Field T={T} label="Talla de camiseta"><SelectInput T={T} options={TALLAS} value={editData.talla_camiseta} onChange={upd('talla_camiseta')} /></Field>
                <Field T={T} label="Nombre en camiseta"><TextInput T={T} maxLength={15} value={editData.personalizacion_camiseta} onChange={upd('personalizacion_camiseta')} /></Field>
              </div>
              <div className="flex gap-3 pt-1">
                <button onClick={() => setEditMode(false)} className={`flex-1 rounded-xl py-3 text-sm font-bold border ${T.divider}`}>
                  Cancelar
                </button>
                <button onClick={saveEdit} disabled={loading} className="flex-1 bg-[#E77622] text-white font-bold rounded-xl py-3 text-sm disabled:opacity-50">
                  {loading ? 'Guardando…' : 'Guardar'}
                </button>
              </div>
            </div>
          )}
        </div>

        )}


        {tab === 'carreras' && (<>
        {/* Inscripción a la carrera activa */}
        {config && (config.show_preregistration !== false || inscripcion?.habilitada === true) &&
          athlete?.profile_complete && !myRaces.some((r) => r.is_active) &&
          !transferencias.some((t) => t.race_code === config.code) && (
          <div className={`rounded-2xl px-4 py-4 ${T.card}`}>
            <h3 className="text-sm font-bold flex items-center gap-2 mb-1">
              <Heart className="w-4 h-4 text-[#E77622]" /> {config.name || 'Próxima edición'}
            </h3>
            {!showInscription ? (
              <>
                <p className={`text-xs mb-3 ${T.muted}`}>
                  {inscripcion?.transferencia
                    ? `${inscripcion.transferencia.de_nombre} te transfirió su cupo: inscríbete y queda confirmado al momento, con su dorsal y lo que ya estaba pagado.`
                    : inscripcion?.por_excepcion
                    ? 'La organización habilitó tu inscripción a esta edición. Completar el formulario garantiza tu espacio en la carrera.'
                    : 'Inscríbete a la próxima edición desde la app. Completar el formulario garantiza tu espacio en la carrera.'}
                </p>
                <PrimaryButton onClick={() => { setShowInscription(true); setMsg(null); }}>
                  Inscribirme
                </PrimaryButton>
              </>
            ) : (
              <div className="space-y-3 mt-2">
                {inscripcion?.transferencia ? (
                <div className={`rounded-xl px-3 py-3 ${T.itraBox}`}>
                  <p className={`text-xs leading-relaxed ${T.muted}`}>
                    <strong>{inscripcion.transferencia.de_nombre}</strong> te transfirió su cupo. Al
                    confirmar, tu inscripción queda confirmada al momento con su dorsal y lo que ya
                    estaba pagado; si quedaba algo por pagar, lo verás en tu inscripción.
                  </p>
                </div>
                ) : (
                <div className={`rounded-xl px-3 py-3 ${T.itraBox}`}>
                  <p className={`text-xs leading-relaxed ${T.muted}`}>
                    El costo de la carrera será de{' '}
                    <strong className="text-[#E77622]">
                      RD${(config.registration_cost || 4000).toLocaleString('es-DO')}
                    </strong>. Cuatro meses antes del evento te enviaremos por correo las
                    instrucciones de pago, con 30 días de plazo; si no se completa, el
                    pre-registro se desestima y el cupo puede reasignarse. Revisa también
                    tu carpeta de spam.
                  </p>
                </div>
                )}
                <Field T={T} label="¿Qué te motiva a participar en este evento? *">
                  <textarea
                    value={inscriptionData.motivacion}
                    onChange={(e) => setInscriptionData((p) => ({ ...p, motivacion: e.target.value }))}
                    maxLength={1000}
                    placeholder="Cuéntanos tu motivación…"
                    className={`w-full min-h-[90px] rounded-xl px-3 py-2.5 text-sm outline-none ${T.input}`}
                  />
                </Field>
                <div className="grid grid-cols-2 gap-3">
                  <Field T={T} label="Años de experiencia">
                    <TextInput T={T} type="number" min="0" inputMode="numeric" placeholder="Ej: 5" value={inscriptionData.anos_experiencia} onChange={(e) => setInscriptionData((p) => ({ ...p, anos_experiencia: e.target.value }))} />
                  </Field>
                  <Field T={T} label="Máxima distancia (km)">
                    <TextInput T={T} type="number" min="0" step="0.1" inputMode="decimal" placeholder="Ej: 42.2" value={inscriptionData.maxima_distancia_km} onChange={(e) => setInscriptionData((p) => ({ ...p, maxima_distancia_km: e.target.value }))} />
                  </Field>
                </div>
                <Field T={T} label="¿Cuántas vueltas aspiras completar?">
                  <SelectInput T={T} options={VUELTAS_OPCIONES} value={inscriptionData.vueltas_aspiradas} onChange={(e) => setInscriptionData((p) => ({ ...p, vueltas_aspiradas: e.target.value }))} />
                </Field>
                <div className="grid grid-cols-2 gap-3 items-end">
                  <Field T={T} label="¿Tienes carpa o toldo?">
                    <SelectInput T={T} options={['Si', 'No', 'Tal vez']} value={inscriptionData.tiene_carpa} onChange={(e) => setInscriptionData((p) => ({ ...p, tiene_carpa: e.target.value }))} />
                  </Field>
                  <Field T={T} label="Acompañantes">
                    <TextInput T={T} type="number" min="0" max="20" inputMode="numeric" placeholder="0" value={inscriptionData.acompanantes} onChange={(e) => setInscriptionData((p) => ({ ...p, acompanantes: e.target.value }))} />
                  </Field>
                </div>
                <Field T={T} label="¿Te gustaría dormir en el lugar?">
                  <Picker
                    title="¿Te gustaría dormir en el lugar?"
                    value={inscriptionData.hospedaje}
                    onSelect={(v) => setInscriptionData((p) => ({ ...p, hospedaje: v }))}
                    options={[
                      { value: 'Si quiero acampar', label: 'Sí, quiero acampar' },
                      { value: 'Si quisiera hospedarme en el hotel', label: 'Sí, quisiera hospedarme en el hotel' },
                      { value: 'No lo he decidido aun', label: 'No lo he decidido aún' },
                    ]}
                  />
                </Field>
                <div className="flex gap-3 pt-1">
                  <button onClick={() => setShowInscription(false)} className={`flex-1 rounded-xl py-3 text-sm font-bold border ${T.divider}`}>
                    Cancelar
                  </button>
                  <button onClick={inscribeRace} disabled={inscribing} className="flex-1 bg-[#E77622] text-white font-bold rounded-xl py-3 text-sm disabled:opacity-50">
                    {inscribing ? 'Enviando…' : 'Confirmar'}
                  </button>
                </div>
              </div>
            )}
          </div>
        )}

        {/* Mis carreras */}
        <div className={`rounded-2xl px-4 py-4 ${T.card}`}>
          <h3 className="text-sm font-bold flex items-center gap-2 mb-2">
            <Medal className="w-4 h-4 text-[#E77622]" /> Mis carreras
          </h3>
          {myRaces.length === 0 && transferencias.length === 0 ? (
            <p className={`text-xs py-3 ${T.muted}`}>No tienes inscripciones activas.</p>
          ) : (<>
            {myRaces.map((race) => {
              const enEspera = race.status === 'waitlist';
              // Dada de baja por falta de pago: se le dice y se le manda a
              // pedir volver desde la web (la pagina va por token).
              const deBaja = race.status === 'baja';
              const receiptPending = race.payment_receipt_status === 'pending';
              // Desde la lista de espera no se paga: aún no hay cupo, y cobrar
              // antes obliga a devolver el dinero. Y con un comprobante ya
              // enviado, otro solo duplica el trabajo de revisión.
              const puedeSubirComprobante = race.edit_token && !enEspera &&
                race.payment_status !== 'paid' && !receiptPending &&
                !race.payment_receipt_status;
              // El plazo para terminar de pagar. Un plazo rechazado se puede
              // volver a pedir; uno pendiente o aprobado, no, y el motivo lo
              // dice el aviso de abajo en vez de esconder el botón sin más.
              const plazo = race.plazo_pago || null;
              const puedePedirPlazo = puedeSubirComprobante &&
                (!plazo || plazo.estado === 'rechazado');
                            // Una vez hay comprobante o pago no se puede soltar el lugar:
              // habría que devolver dinero y eso lo lleva la organización.
              const puedeCancelar = !race.payment_receipt_status &&
                race.payment_status !== 'paid' &&
                ['registered', 'waitlist'].includes(race.status);
              const badge = deBaja
                ? { cls: 'bg-gray-500/15 text-gray-500', label: 'Dada de baja' }
                : enEspera
                ? { cls: 'bg-orange-500/15 text-[#E77622]', label: 'Lista de espera' }
                : race.payment_status === 'paid'
                  ? { cls: 'bg-green-500/15 text-green-500', label: 'Pagado' }
                  : receiptPending
                    ? { cls: 'bg-sky-500/15 text-sky-500', label: 'Comprobante en revisión' }
                    : race.cupo?.situacion === 'asegurado'
                      ? { cls: 'bg-green-500/15 text-green-500', label: 'Cupo asegurado' }
                      : race.cupo?.situacion === 'por_confirmar'
                        ? { cls: 'bg-yellow-500/15 text-yellow-600', label: 'Cupo por confirmar' }
                        : { cls: 'bg-yellow-500/15 text-yellow-600', label: 'Pendiente de pago' };
              return (
                <div key={race.registration_id} className={`py-3 border-b last:border-b-0 ${T.divider}`}>
                  <div className="flex items-center justify-between gap-2">
                    <p className="text-sm font-bold truncate">{race.race_name || race.race_code}</p>
                    <span className={`text-[10px] font-bold px-2 py-1 rounded-full shrink-0 ${badge.cls}`}>
                      {badge.label}
                    </span>
                  </div>
                  {race.bib && !enEspera && !deBaja && <p className={`text-xs mt-1 ${T.muted}`}>BIB #{race.bib}</p>}
                  {race.transferido_de && (
                    <p className={`text-xs mt-1 flex items-center gap-1 ${T.muted}`}>
                      <ArrowRightLeft className="w-3 h-3" /> Cupo transferido por {race.transferido_de.nombre}
                    </p>
                  )}
                  {deBaja && (
                    <div className="mt-2 rounded-xl px-3 py-2.5 bg-gray-500/10 border border-gray-500/30">
                      <p className="text-xs leading-relaxed">{race.baja?.mensaje}</p>
                      {race.baja?.solicitud_estado === 'pendiente' ? (
                        <p className={`text-xs leading-relaxed mt-1.5 ${T.muted}`}>Tu solicitud para volver está en revisión.</p>
                      ) : race.edit_token && (
                        <button
                          onClick={() => openExternal(`${SITIO_WEB}/reactivar-inscripcion?token=${race.edit_token}`)}
                          className="inline-block text-xs font-bold mt-2 underline"
                        >
                          Quiero seguir: me comprometo a participar
                        </button>
                      )}
                    </div>
                  )}
                  {enEspera && (
                    <p className={`text-xs mt-1.5 leading-relaxed ${T.muted}`}>
                      {race.cupo?.mensaje
                        || 'La carrera alcanzó su cupo. Estás en lista de espera: si se libera un lugar te avisaremos por correo y podrás completar el pago.'}
                    </p>
                  )}
                  {/* El cupo se asegura pagando, no inscribiéndose: quien aún
                      no paga lo lee aquí con las mismas palabras del correo. */}
                  {!enEspera && race.cupo?.situacion === 'por_confirmar' && (
                    <div className="mt-2 rounded-xl px-3 py-2.5 bg-yellow-500/10 border border-yellow-500/30">
                      <p className="text-xs leading-relaxed">{race.cupo.mensaje}</p>
                      {race.cupo.mensaje_abono && (
                        <p className={`text-xs leading-relaxed mt-1.5 ${T.muted}`}>{race.cupo.mensaje_abono}</p>
                      )}
                      {race.cupo.disponibles > 0 && (
                        <p className="text-xs font-bold mt-1.5">
                          Quedan {race.cupo.disponibles} de {race.cupo.limite} cupos por asegurar.
                        </p>
                      )}
                    </div>
                  )}
                  {receiptPending && (
                    <p className={`text-xs mt-1.5 ${T.muted}`}>
                      Tu comprobante está siendo revisado por el equipo.
                    </p>
                  )}
                  {plazo?.estado === 'pendiente' && (
                    <p className={`text-xs mt-1.5 leading-relaxed ${T.muted}`}>
                      Pediste plazo para terminar de pagar: abonaste {pesos(plazo.monto_abonado)} y
                      propusiste saldar el {fechaDia(plazo.fecha_propuesta)}. Está en revisión; tu
                      cupo queda reservado cuando la aprobemos.
                    </p>
                  )}
                  {plazo?.estado === 'aprobado' && (
                    <p className="text-xs mt-1.5 leading-relaxed text-green-600">
                      Plazo aprobado: abonaste {pesos(plazo.monto_abonado)}
                      {plazo.fecha_propuesta
                        ? ` y tienes hasta el ${fechaDia(plazo.fecha_propuesta)} para saldar el resto.`
                        : '. La fecha para saldar el resto queda por acordar.'}
                    </p>
                  )}
                  {plazo?.estado === 'rechazado' && (
                    <p className="text-xs mt-1.5 leading-relaxed text-red-500">
                      Tu solicitud de plazo no fue aprobada{plazo.motivo ? `: ${plazo.motivo}` : ''}.
                      Puedes enviar otra.
                    </p>
                  )}

                  {/* Compartir el BIB y los resultados son cosas de uno mismo:
                      viven aquí, y no en la ficha pública de cualquiera. El
                      dorsal hace falta para las dos. */}
                  {race.bib && !enEspera && (
                    <div className="flex flex-wrap items-center gap-2 mt-2.5">
                      <button
                        onClick={() => navigate(`/live/${race.race_code}/atleta/${race.bib}/bib`)}
                        className={`flex items-center gap-1.5 text-xs font-bold px-3 py-2 rounded-lg ${T.actionChip}`}
                      >
                        <Contact className="w-3.5 h-3.5 text-[#E77622]" /> Compartir mi BIB
                      </button>
                      <button
                        onClick={() => navigate(`/live/${race.race_code}/atleta/${race.bib}/resultados`)}
                        className={`flex items-center gap-1.5 text-xs font-bold px-3 py-2 rounded-lg ${T.actionChip}`}
                      >
                        <Share2 className="w-3.5 h-3.5 text-[#E77622]" /> Compartir mis resultados
                      </button>
                    </div>
                  )}

                  {receiptRace !== race.registration_id && plazoRace !== race.registration_id
                    && transferRace !== race.registration_id
                    && (puedeSubirComprobante || puedePedirPlazo || puedeCancelar || race.puede_transferir) && (
                    <div className="flex flex-wrap items-center gap-2 mt-2.5">
                      {puedeSubirComprobante && (
                        <button
                          onClick={() => openReceiptForm(race)}
                          className={`flex items-center gap-1.5 text-xs font-bold px-3 py-2 rounded-lg ${T.actionChip}`}
                        >
                          <Upload className="w-3.5 h-3.5 text-[#E77622]" /> Subir comprobante de pago
                        </button>
                      )}
                      {puedePedirPlazo && (
                        <button
                          onClick={() => abrirFormPlazo(race)}
                          className={`flex items-center gap-1.5 text-xs font-bold px-3 py-2 rounded-lg ${T.actionChip}`}
                        >
                          <CalendarClock className="w-3.5 h-3.5 text-[#E77622]" /> Pedir más tiempo para pagar
                        </button>
                      )}
                      {race.puede_transferir && (
                        <button
                          onClick={() => abrirTransferencia(race)}
                          className={`flex items-center gap-1.5 text-xs font-bold px-3 py-2 rounded-lg ${T.actionChip}`}
                        >
                          <ArrowRightLeft className="w-3.5 h-3.5 text-[#E77622]" /> Transferir mi cupo
                        </button>
                      )}
                      {puedeCancelar && (
                        <button
                          onClick={() => cancelarCarrera(race)}
                          disabled={cancelando === race.registration_id}
                          className="flex items-center gap-1.5 text-xs font-bold px-3 py-2 rounded-lg text-red-500 disabled:opacity-50"
                        >
                          {cancelando === race.registration_id
                            ? <Loader2 className="w-3.5 h-3.5 animate-spin" />
                            : <XCircle className="w-3.5 h-3.5" />}
                          Cancelar inscripción
                        </button>
                      )}
                    </div>
                  )}

                  {transferRace === race.registration_id && (
                    <div className="space-y-3 mt-3">
                      <Field T={T} label="Correo de la persona que recibe tu cupo *">
                        <TextInput
                          T={T}
                          type="email"
                          inputMode="email"
                          autoCapitalize="none"
                          autoCorrect="off"
                          value={transferEmail}
                          onChange={(e) => setTransferEmail(e.target.value)}
                          placeholder="correo@ejemplo.com"
                        />
                      </Field>
                      <p className={`text-xs leading-relaxed ${T.muted}`}>
                        Tiene que ser el correo con el que esa persona tiene su perfil de corredor. Si
                        aún no lo tiene, deberá crearlo con este mismo correo para ver el cupo e inscribirse.
                      </p>
                      <div className="flex gap-3">
                        <button onClick={() => setTransferRace(null)} disabled={transfiriendo} className={`flex-1 rounded-xl py-3 text-sm font-bold border ${T.divider}`}>
                          Cancelar
                        </button>
                        <button onClick={() => transferirCupo(race)} disabled={transfiriendo || !transferEmail.trim()} className="flex-1 bg-[#E77622] text-white font-bold rounded-xl py-3 text-sm disabled:opacity-50">
                          {transfiriendo ? 'Transfiriendo…' : 'Transferir cupo'}
                        </button>
                      </div>
                    </div>
                  )}

                  {receiptRace === race.registration_id && (
                    <div className="space-y-3 mt-3">
                      {receiptInfo && (receiptInfo.payment_bank_name || receiptInfo.payment_account_number) && (
                        <div className={`rounded-xl px-3 py-3 ${T.itraBox}`}>
                          <p className={`text-xs leading-relaxed ${T.muted}`}>
                            Transfiere a: <strong>{receiptInfo.payment_bank_name}</strong>
                            {receiptInfo.payment_account_type && <> · {receiptInfo.payment_account_type}</>}
                            {receiptInfo.payment_account_number && <> · Cuenta {receiptInfo.payment_account_number}</>}
                            {receiptInfo.payment_account_name && <> · A nombre de {receiptInfo.payment_account_name}</>}
                            {montoEsperado > 0 && (
                              <> · {race.plazo_pago?.estado === 'aprobado' ? 'Te falta' : 'Monto'} {pesos(montoEsperado)}</>
                            )}
                          </p>
                        </div>
                      )}
                      <Field T={T} label="¿Cuánto pagaste? (RD$) *">
                        <TextInput
                          T={T}
                          type="number"
                          inputMode="numeric"
                          value={receiptData.monto_pagado}
                          onChange={(e) => setReceiptData((p) => ({ ...p, monto_pagado: e.target.value }))}
                          placeholder={montoEsperado > 0 ? String(montoEsperado) : ''}
                        />
                      </Field>
                      {reciboEsAbono && (
                        <div className={`rounded-xl px-3 py-3 space-y-2 ${T.itraBox}`}>
                          <p className={`text-xs leading-relaxed ${T.muted}`}>
                            Eso no cubre lo que falta ({pesos(montoEsperado)}), así que es un <strong>abono</strong>.
                            Los abonos van por «más tiempo para pagar»: ahí se anota lo que abonaste y
                            cuándo saldas el resto, y tu cupo queda reservado.
                          </p>
                          <button
                            onClick={() => { setReceiptRace(null); abrirFormPlazo(race); }}
                            className={`flex items-center gap-1.5 text-xs font-bold px-3 py-2 rounded-lg ${T.actionChip}`}
                          >
                            <CalendarClock className="w-3.5 h-3.5 text-[#E77622]" /> Pedir más tiempo para pagar
                          </button>
                        </div>
                      )}
                      <Field T={T} label="Comprobante (JPG, PNG, WebP o PDF) *">
                        <label className={`flex items-center gap-2 rounded-xl px-3 py-2.5 text-sm cursor-pointer ${T.input}`}>
                          <Paperclip className="w-4 h-4 text-[#E77622] shrink-0" />
                          <span className={`truncate ${receiptFile ? '' : 'opacity-50'}`}>
                            {receiptFile ? receiptFile.name : 'Seleccionar archivo o foto'}
                          </span>
                          <input type="file" accept="image/jpeg,image/png,image/webp,application/pdf" onChange={pickReceiptFile} className="hidden" />
                        </label>
                      </Field>
                      <Field T={T} label="Fecha del pago *">
                        <DateField
                          T={T}
                          title="Fecha del pago"
                          value={receiptData.payment_date}
                          onChange={(v) => setReceiptData((p) => ({ ...p, payment_date: v }))}
                          fromYear={new Date().getFullYear()}
                          toYear={new Date().getFullYear() - 1}
                        />
                      </Field>
                      <div className="grid grid-cols-2 gap-3 items-end">
                        <Field T={T} label="Banco de origen *">
                          <TextInput T={T} value={receiptData.bank_origin} onChange={(e) => setReceiptData((p) => ({ ...p, bank_origin: e.target.value }))} placeholder="Ej: Banreservas" />
                        </Field>
                        <Field T={T} label="Nº de transferencia">
                          <TextInput T={T} value={receiptData.transfer_number} onChange={(e) => setReceiptData((p) => ({ ...p, transfer_number: e.target.value }))} placeholder="Opcional" />
                        </Field>
                      </div>
                      <div className="flex gap-3">
                        <button onClick={() => setReceiptRace(null)} className={`flex-1 rounded-xl py-3 text-sm font-bold border ${T.divider}`}>
                          Cancelar
                        </button>
                        <button onClick={() => submitReceipt(race)} disabled={submittingReceipt || reciboEsAbono} className="flex-1 bg-[#E77622] text-white font-bold rounded-xl py-3 text-sm disabled:opacity-50">
                          {submittingReceipt ? 'Enviando…' : 'Enviar'}
                        </button>
                      </div>
                    </div>
                  )}

                  {plazoRace === race.registration_id && (
                    <div className="space-y-3 mt-3">
                      {/* El impedimento lo decide el backend (`plazos.puede_solicitar`):
                          si llega, se enseña tal cual y no se pide nada. Pasa
                          cuando algo cambió entre la lista y el formulario. */}
                      {plazoInfo?.impedimento ? (
                        <div className={`rounded-xl px-3 py-3 ${T.itraBox}`}>
                          <p className="text-xs leading-relaxed">{plazoInfo.impedimento}</p>
                        </div>
                      ) : (
                        <>
                          <div className={`rounded-xl px-3 py-3 ${T.itraBox}`}>
                            <p className={`text-xs leading-relaxed ${T.muted}`}>
                              Abona una parte ahora y dinos cuándo saldas el resto. El cupo
                              queda reservado cuando aprobemos tu solicitud.
                              {plazoInfo && (
                                <> El abono mínimo es de {pesos(plazoInfo.abono_minimo)}
                                  {plazoInfo.costo ? <> de {pesos(plazoInfo.costo)}</> : null}, y la
                                  fecha máxima para saldar es el {fechaDia(plazoInfo.fecha_tope)}.</>
                              )}
                            </p>
                            {plazoInfo?.carrera?.payment_account_number && (
                              <p className={`text-xs leading-relaxed mt-2 ${T.muted}`}>
                                Transfiere a: <strong>{plazoInfo.carrera.payment_bank_name}</strong>
                                {plazoInfo.carrera.payment_account_type && <> · {plazoInfo.carrera.payment_account_type}</>}
                                <> · Cuenta {plazoInfo.carrera.payment_account_number}</>
                                {plazoInfo.carrera.payment_account_name && <> · A nombre de {plazoInfo.carrera.payment_account_name}</>}
                              </p>
                            )}
                          </div>
                          <div className="grid grid-cols-2 gap-3 items-end">
                            <Field T={T} label="Cuánto abonaste *">
                              <TextInput
                                T={T}
                                type="number"
                                inputMode="decimal"
                                value={plazoData.monto_abonado}
                                onChange={(e) => setPlazoData((p) => ({ ...p, monto_abonado: e.target.value }))}
                                placeholder={plazoInfo ? String(plazoInfo.abono_minimo) : 'Ej: 2000'}
                              />
                            </Field>
                            <Field T={T} label="Fecha del abono *">
                              <DateField
                                T={T}
                                title="Fecha del abono"
                                value={plazoData.payment_date}
                                onChange={(v) => setPlazoData((p) => ({ ...p, payment_date: v }))}
                                fromYear={new Date().getFullYear()}
                                toYear={new Date().getFullYear() - 1}
                              />
                            </Field>
                          </div>
                          {/* Lo que falta, a la vista: es la cifra por la que se
                              compromete, y sale de lo que acaba de teclear. */}
                          {plazoInfo?.costo > 0 && plazoData.monto_abonado !== '' && (
                            <p className={`text-[11px] -mt-1 ${T.muted}`}>
                              Quedarían {pesos(Math.max(plazoInfo.costo - Number(plazoData.monto_abonado || 0), 0))} por pagar.
                            </p>
                          )}
                          <Field T={T} label="Cuándo saldas el resto *">
                            <DateField
                              T={T}
                              title="Fecha para saldar"
                              value={plazoData.fecha_propuesta}
                              onChange={(v) => setPlazoData((p) => ({ ...p, fecha_propuesta: v }))}
                              fromYear={plazoInfo ? Number(String(plazoInfo.fecha_tope).slice(0, 4)) : new Date().getFullYear() + 1}
                              toYear={new Date().getFullYear()}
                            />
                          </Field>
                          <Field T={T} label="Comprobante del abono (JPG, PNG, WebP o PDF) *">
                            <label className={`flex items-center gap-2 rounded-xl px-3 py-2.5 text-sm cursor-pointer ${T.input}`}>
                              <Paperclip className="w-4 h-4 text-[#E77622] shrink-0" />
                              <span className={`truncate ${plazoFile ? '' : 'opacity-50'}`}>
                                {plazoFile ? plazoFile.name : 'Seleccionar archivo o foto'}
                              </span>
                              <input type="file" accept="image/jpeg,image/png,image/webp,application/pdf" onChange={elegirArchivoPlazo} className="hidden" />
                            </label>
                          </Field>
                          <div className="grid grid-cols-2 gap-3 items-end">
                            <Field T={T} label="Banco de origen *">
                              <TextInput T={T} value={plazoData.bank_origin} onChange={(e) => setPlazoData((p) => ({ ...p, bank_origin: e.target.value }))} placeholder="Ej: Banreservas" />
                            </Field>
                            <Field T={T} label="Nº de transferencia">
                              <TextInput T={T} value={plazoData.transfer_number} onChange={(e) => setPlazoData((p) => ({ ...p, transfer_number: e.target.value }))} placeholder="Opcional" />
                            </Field>
                          </div>
                        </>
                      )}
                      <div className="flex gap-3">
                        <button onClick={() => setPlazoRace(null)} className={`flex-1 rounded-xl py-3 text-sm font-bold border ${T.divider}`}>
                          {plazoInfo?.impedimento ? 'Cerrar' : 'Cancelar'}
                        </button>
                        {!plazoInfo?.impedimento && (
                          <button onClick={() => enviarPlazo(race)} disabled={enviandoPlazo} className="flex-1 bg-[#E77622] text-white font-bold rounded-xl py-3 text-sm disabled:opacity-50">
                            {enviandoPlazo ? 'Enviando…' : 'Enviar solicitud'}
                          </button>
                        )}
                      </div>
                    </div>
                  )}
                </div>
              );
            })}
            {/* Cupos transferidos a otra persona: mientras no se inscriba,
                se puede anular. */}
            {transferencias.map((t) => (
              <div key={t.registration_id} className={`py-3 border-b last:border-b-0 ${T.divider}`}>
                <div className="flex items-center justify-between gap-2">
                  <p className="text-sm font-bold truncate">{t.race_name || t.race_code}</p>
                  <span className="text-[10px] font-bold px-2 py-1 rounded-full shrink-0 bg-gray-500/15 text-gray-500">
                    Cupo transferido
                  </span>
                </div>
                <p className={`text-xs mt-1.5 leading-relaxed ${T.muted}`}>
                  {t.estado === 'pendiente'
                    ? `Transferiste tu cupo a ${t.a}. Queda a la espera de que se inscriba con ese correo; hasta entonces tu cupo sigue reservado para esa persona.`
                    : `Transferiste tu cupo a ${t.a}, que ya está inscrito con él.`}
                </p>
                {t.puede_anular && (
                  <button
                    onClick={() => anularTransferencia(t)}
                    className="flex items-center gap-1.5 text-xs font-bold px-3 py-2 mt-2 rounded-lg text-red-500"
                  >
                    <XCircle className="w-3.5 h-3.5" /> Anular transferencia
                  </button>
                )}
              </div>
            ))}
          </>)}
        </div>

        </>)}

        {tab === 'capacitaciones' && (
          <div className={`rounded-2xl px-4 py-4 ${T.card}`}>
            <h3 className="text-sm font-bold flex items-center gap-2 mb-2">
              <GraduationCap className="w-4 h-4 text-[#E77622]" /> Actividades
            </h3>
            {caps.length === 0 && (
              <p className={`text-xs py-3 ${T.muted}`}>
                No hay actividades publicadas por ahora.
              </p>
            )}
            {caps.map((cap) => {
              const abierta = capAbierta === cap.id;
              const programa = abierta ? parsePrograma(cap.program) : [];
              return (
                <div key={cap.id} className={`border-b last:border-b-0 ${T.divider}`}>
                  {/* Cabecera: lo justo para decidir si interesa abrirla */}
                  <button
                    onClick={() => setCapAbierta(abierta ? null : cap.id)}
                    aria-expanded={abierta}
                    className="w-full flex items-start gap-2.5 py-3 text-left"
                  >
                    <div className="min-w-0 flex-1">
                      <div className="flex items-center gap-2">
                        <p className="text-sm font-bold truncate">{cap.name}</p>
                        {/* El tipo distingue un entrenamiento de una charla o
                            de la entrega de kits, que ya no son lo mismo. */}
                        {cap.tipo_label && (
                          <span className="text-[10px] font-bold px-2 py-0.5 rounded-full shrink-0 bg-[#E77622]/15 text-[#E77622]">
                            {cap.tipo_label}
                          </span>
                        )}
                        {cap.my_registered && (
                          <span className="text-[10px] font-bold px-2 py-0.5 rounded-full shrink-0 bg-green-500/15 text-green-500">
                            Inscrito
                          </span>
                        )}
                      </div>
                      <div className={`flex flex-wrap items-center gap-x-2 gap-y-0.5 mt-1 text-[11px] ${T.muted}`}>
                        {cap.datetime && (
                          <span className="flex items-center gap-1">
                            <Calendar className="w-3.5 h-3.5 shrink-0" /> {formatCapDate(cap.datetime)}
                          </span>
                        )}
                        {cap.duration && <span>· {formatDuracion(cap.duration)}</span>}
                        <span className={cap.is_free ? 'text-green-500 font-semibold' : ''}>
                          · {cap.is_free ? 'Gratis' : `RD$${Number(cap.cost || 0).toLocaleString('es-DO')}`}
                        </span>
                      </div>
                    </div>
                    <ChevronDown
                      className={`w-4 h-4 mt-0.5 shrink-0 transition-transform ${abierta ? 'rotate-180' : ''} ${T.muted}`}
                    />
                  </button>

                  {abierta && (
                    <div className="pb-3.5">
                      {programa.length > 0 && (
                        <div className="space-y-2">
                          {programa.map((item, i) => {
                            if (item.tipo === 'modulo') {
                              return (
                                <p key={i} className="text-[11px] font-bold uppercase tracking-wide text-[#E77622] pt-1.5">
                                  {item.texto}
                                </p>
                              );
                            }
                            if (item.tipo === 'pausa') {
                              return (
                                <p key={i} className={`flex items-center gap-1.5 text-[11px] italic ${T.subtle}`}>
                                  <Coffee className="w-3.5 h-3.5 shrink-0" /> {item.texto}
                                </p>
                              );
                            }
                            if (item.tipo === 'punto') {
                              return (
                                <div key={i} className="flex gap-2">
                                  <span className="w-1.5 h-1.5 rounded-full bg-[#E77622] shrink-0 mt-[6px]" />
                                  <p className={`text-[12px] leading-relaxed flex-1 ${T.muted}`}>{item.texto}</p>
                                </div>
                              );
                            }
                            return (
                              <p key={i} className={`text-[12px] leading-relaxed ${T.muted}`}>{item.texto}</p>
                            );
                          })}
                        </div>
                      )}

                      <div className="flex items-center justify-between gap-3 mt-3.5">
                        <span className={`flex items-center gap-1.5 text-[11px] ${T.subtle}`}>
                          <UsersIcon className="w-3.5 h-3.5" /> {cap.registered_count} inscritos
                        </span>
                        <button
                          onClick={() => toggleCap(cap)}
                          disabled={capBusy === cap.id}
                          className={`flex items-center gap-1.5 text-xs font-bold px-3 py-2 rounded-lg disabled:opacity-50 ${
                            cap.my_registered ? 'text-red-500' : T.actionChip
                          }`}
                        >
                          {capBusy === cap.id
                            ? <Loader2 className="w-3.5 h-3.5 animate-spin" />
                            : cap.my_registered
                              ? <XCircle className="w-3.5 h-3.5" />
                              : <Check className="w-3.5 h-3.5 text-[#E77622]" />}
                          {cap.my_registered ? 'Cancelar inscripción' : 'Inscribirme'}
                        </button>
                      </div>
                    </div>
                  )}
                </div>
              );
            })}
          </div>
        )}

        {tab === 'experiencia' && (
          <div className={`rounded-2xl px-4 py-4 ${T.card}`}>
            <div className="flex items-center justify-between mb-2">
              <h3 className="text-sm font-bold flex items-center gap-2">
                <Mountain className="w-4 h-4 text-[#E77622]" /> Experiencia ITRA
              </h3>
              {!itraEdit && (
                <button onClick={startItra} className="flex items-center gap-1 text-xs font-bold text-[#E77622]">
                  <Pencil className="w-3.5 h-3.5" /> Editar
                </button>
              )}
            </div>

            {!itraEdit ? (
              <div>
                <p className={`text-[11px] leading-relaxed mb-2 ${T.muted}`}>
                  Se leen de tu ficha pública de itra.run cuando pulsas actualizar.
                </p>
                {athlete?.itra_url ? (
                  <div className="flex flex-wrap gap-2 mb-2">
                    <button
                      onClick={() => cargarDesdeItra()}
                      disabled={cargandoItra}
                      className="flex items-center gap-1.5 text-xs font-bold px-3 py-2 rounded-lg bg-[#E77622] text-white disabled:opacity-50"
                    >
                      {cargandoItra
                        ? <Loader2 className="w-3.5 h-3.5 animate-spin" />
                        : <RefreshCw className="w-3.5 h-3.5" />}
                      {cargandoItra ? 'Cargando…' : 'Actualizar desde ITRA'}
                    </button>
                    <button
                      onClick={() => openExternal(athlete.itra_url)}
                      className={`flex items-center gap-1.5 text-xs font-bold px-3 py-2 rounded-lg ${T.actionChip}`}
                    >
                      <ExternalLink className="w-3.5 h-3.5 text-[#E77622]" /> Ver en ITRA
                    </button>
                  </div>
                ) : (
                  <p className={`text-xs py-2 ${T.muted}`}>Aún no has añadido tu perfil de ITRA.</p>
                )}
                <InfoRow T={T} label="Índice de rendimiento" value={itraSnap.performance_index} />
                <InfoRow T={T} label="Nivel" value={itraSnap.level} />
                <InfoRow T={T} label="Categoría de edad" value={itraSnap.age_category} />
                <InfoRow T={T} label="Carreras finalizadas" value={itraSnap.finished_races} />
                <InfoRow T={T} label="Distancia total" value={itraSnap.total_distance_km ? `${itraSnap.total_distance_km} km` : null} />
                <InfoRow T={T} label="Desnivel total" value={itraSnap.total_elevation_m ? `${itraSnap.total_elevation_m} m` : null} />
                <InfoRow T={T} label="Tiempo total en carrera" value={itraSnap.total_race_time} />

                {(itraSnap.results || []).length > 0 && (
                  <div className="mt-3">
                    <p className="text-[11px] font-bold uppercase tracking-wide text-[#E77622] mb-1.5">
                      Resultados
                    </p>
                    {itraSnap.results.map((r, i) => (
                      <div key={i} className={`py-2 border-b last:border-b-0 ${T.divider}`}>
                        <p className="text-xs font-bold">{r.race}</p>
                        <div className={`flex flex-wrap gap-x-3 gap-y-0.5 mt-0.5 text-[11px] ${T.muted}`}>
                          {r.date && <span>{r.date}</span>}
                          {r.distance_km != null && <span>{r.distance_km} km</span>}
                          {r.time && <span>{r.time}</span>}
                          {r.position && <span>Puesto {r.position}</span>}
                        </div>
                      </div>
                    ))}
                    <p className={`text-[11px] mt-2 ${T.subtle}`}>
                      Vienen de tu ficha de ITRA. Vuelve a cargarlos cuando corras algo nuevo.
                    </p>
                  </div>
                )}
              </div>
            ) : (
              <div className="space-y-3 mt-2">
                <Field T={T} label="Enlace a tu perfil de ITRA">
                  <TextInput
                    T={T}
                    type="url"
                    inputMode="url"
                    autoCapitalize="none"
                    placeholder="https://itra.run/RunnerSpace/..."
                    value={itraData.itra_url}
                    onChange={(e) => setItraData((p) => ({ ...p, itra_url: e.target.value }))}
                  />
                </Field>
                <button
                  onClick={() => cargarDesdeItra(itraData.itra_url)}
                  disabled={cargandoItra || !(itraData.itra_url || '').trim()}
                  className="w-full flex items-center justify-center gap-2 bg-[#E77622] text-white font-bold rounded-xl py-3 text-sm disabled:opacity-50"
                >
                  {cargandoItra
                    ? <Loader2 className="w-4 h-4 animate-spin" />
                    : <RefreshCw className="w-4 h-4" />}
                  {cargandoItra ? 'Cargando desde ITRA…' : 'Cargar datos de ITRA'}
                </button>
                <p className={`text-[11px] leading-relaxed ${T.muted}`}>
                  Se leen solos de tu ficha pública de itra.run. Si ITRA no responde,
                  puedes escribirlos abajo a mano.
                </p>
                <div className="grid grid-cols-2 gap-3">
                  <Field T={T} label="Índice de rendimiento">
                    <TextInput T={T} type="number" inputMode="numeric" placeholder="Ej: 520"
                      value={itraData.performance_index}
                      onChange={(e) => setItraData((p) => ({ ...p, performance_index: e.target.value }))} />
                  </Field>
                  <Field T={T} label="Nivel">
                    <TextInput T={T} placeholder="Ej: Intermediate 3" value={itraData.level}
                      onChange={(e) => setItraData((p) => ({ ...p, level: e.target.value }))} />
                  </Field>
                </div>
                <div className="grid grid-cols-2 gap-3">
                  <Field T={T} label="Categoría de edad">
                    <TextInput T={T} placeholder="Ej: M 45-49" value={itraData.age_category}
                      onChange={(e) => setItraData((p) => ({ ...p, age_category: e.target.value }))} />
                  </Field>
                  <Field T={T} label="Carreras finalizadas">
                    <TextInput T={T} type="number" inputMode="numeric" placeholder="Ej: 24"
                      value={itraData.finished_races}
                      onChange={(e) => setItraData((p) => ({ ...p, finished_races: e.target.value }))} />
                  </Field>
                </div>
                <div className="grid grid-cols-2 gap-3">
                  <Field T={T} label="Distancia total (km)">
                    <TextInput T={T} type="number" step="0.1" inputMode="decimal" placeholder="Ej: 1840"
                      value={itraData.total_distance_km}
                      onChange={(e) => setItraData((p) => ({ ...p, total_distance_km: e.target.value }))} />
                  </Field>
                  <Field T={T} label="Desnivel total (m)">
                    <TextInput T={T} type="number" step="1" inputMode="numeric" placeholder="Ej: 42000"
                      value={itraData.total_elevation_m}
                      onChange={(e) => setItraData((p) => ({ ...p, total_elevation_m: e.target.value }))} />
                  </Field>
                </div>
                <Field T={T} label="Tiempo total en carrera">
                  <TextInput T={T} placeholder="Ej: 187:39:05" value={itraData.total_race_time}
                    onChange={(e) => setItraData((p) => ({ ...p, total_race_time: e.target.value }))} />
                </Field>
                <div className="flex gap-3 pt-1">
                  <button onClick={() => setItraEdit(false)} className={`flex-1 rounded-xl py-3 text-sm font-bold border ${T.divider}`}>
                    Cancelar
                  </button>
                  <button onClick={saveItra} disabled={savingItra} className="flex-1 bg-[#E77622] text-white font-bold rounded-xl py-3 text-sm disabled:opacity-50">
                    {savingItra ? 'Guardando…' : 'Guardar'}
                  </button>
                </div>
              </div>
            )}
          </div>
        )}

        {tab === 'social' && (
          <div className={`rounded-2xl px-4 py-4 ${T.card}`}>
            <h3 className="text-sm font-bold flex items-center gap-2 mb-1">
              <AtSign className="w-4 h-4 text-[#E77622]" /> Redes
            </h3>
            <p className={`text-[11px] leading-relaxed mb-4 ${T.muted}`}>
              Si las pones, aparecen como iconos en tu ficha pública y cualquiera
              podrá seguirte desde la app. Déjalas vacías para no publicarlas.
            </p>

            <Field T={T} label="Instagram">
              <TextInput
                T={T}
                autoCapitalize="none"
                placeholder="@micuenta"
                value={socialData.instagram_url}
                onChange={(e) => setSocialData((p) => ({ ...p, instagram_url: e.target.value }))}
              />
            </Field>
            {athlete?.instagram_url && (
              <button
                onClick={() => openExternal(athlete.instagram_url)}
                className={`flex items-center gap-1.5 text-xs font-bold px-3 py-2 rounded-lg mb-3 w-fit ${T.actionChip}`}
              >
                <Instagram className="w-3.5 h-3.5 text-[#E77622]" />
                {usuarioDeEnlace(athlete.instagram_url) || 'Abrir'}
                <ExternalLink className="w-3 h-3 opacity-60" />
              </button>
            )}

            <Field T={T} label="Strava">
              <TextInput
                T={T}
                autoCapitalize="none"
                placeholder="Número de atleta o enlace de tu perfil"
                value={socialData.strava_url}
                onChange={(e) => setSocialData((p) => ({ ...p, strava_url: e.target.value }))}
              />
            </Field>
            {athlete?.strava_url && (
              <button
                onClick={() => openExternal(athlete.strava_url)}
                className={`flex items-center gap-1.5 text-xs font-bold px-3 py-2 rounded-lg mb-3 w-fit ${T.actionChip}`}
              >
                <Activity className="w-3.5 h-3.5 text-[#E77622]" />
                {usuarioDeEnlace(athlete.strava_url) || 'Abrir'}
                <ExternalLink className="w-3 h-3 opacity-60" />
              </button>
            )}

            {/* Vale el usuario suelto o el enlace entero: casi nadie copia la
                URL completa desde el teléfono, y el backend la normaliza. */}
            <p className={`text-[11px] leading-relaxed mb-3 ${T.subtle}`}>
              Puedes escribir solo tu usuario (@micuenta) o pegar el enlace completo.
              En Strava, el número que sale en la dirección de tu perfil también sirve.
            </p>

            <PrimaryButton onClick={saveSocial} disabled={savingSocial}>
              {savingSocial ? 'Guardando…' : 'Guardar redes'}
            </PrimaryButton>
          </div>
        )}

        {tab === 'mensajes' && (
          <div className={`rounded-2xl px-4 py-4 ${T.card}`}>
            <h3 className="text-sm font-bold flex items-center gap-2 mb-1">
              <MessageCircle className="w-4 h-4 text-[#E77622]" /> Mensajes de apoyo
            </h3>
            <p className={`text-[11px] leading-relaxed mb-3 ${T.muted}`}>
              Lo que te escribieron desde la app. Si respondes, tu respuesta sale
              junto al mensaje para que quien lo mandó la vea.
            </p>

            {/* Filtro por carrera: quien lleva varios años tiene mensajes de
                todas y mezclados no se leen. */}
            {carrerasMsg.length > 1 && (
              <div className="flex gap-1.5 mb-3 overflow-x-auto no-scrollbar">
                <button
                  onClick={() => setCarreraMsg('')}
                  className={`shrink-0 px-3 py-2 rounded-xl text-[11px] font-bold ${carreraMsg === '' ? T.chipOn : T.chip}`}
                >
                  Todas
                </button>
                {carrerasMsg.map((c) => (
                  <button
                    key={c.code}
                    onClick={() => setCarreraMsg(c.code)}
                    className={`shrink-0 px-3 py-2 rounded-xl text-[11px] font-bold ${carreraMsg === c.code ? T.chipOn : T.chip}`}
                  >
                    {c.name}
                  </button>
                ))}
              </div>
            )}

            {mensajes === null && (
              <div className={`flex justify-center py-10 ${T.muted}`}>
                <Loader2 className="w-5 h-5 animate-spin" />
              </div>
            )}

            {mensajes && mensajes.length === 0 && (
              <p className={`text-xs py-3 ${T.muted}`}>
                Todavía no tienes mensajes de apoyo.
              </p>
            )}

            {(mensajes || []).map((m) => (
              <div key={m.id} className={`rounded-xl px-3 py-3 mb-2.5 ${T.input}`}>
                <p className="text-sm leading-snug">{m.message}</p>
                <div className="flex items-start justify-between gap-2 mt-1.5">
                  <p className={`text-[11px] flex-1 min-w-0 ${T.muted}`}>
                    — {m.fan_name} · {fechaHora(m.created_at)}
                    {carreraMsg === '' && m.race_name ? ` · ${m.race_name}` : ''}
                  </p>
                  <button
                    aria-label="Quitar mensaje"
                    onClick={() => borrarMensaje(m)}
                    disabled={respondiendo === m.id}
                    className={`shrink-0 disabled:opacity-40 ${T.subtle}`}
                  >
                    <Trash2 className="w-4 h-4" />
                  </button>
                </div>

                {/* Burbuja a la derecha, como en una conversación: se lee de
                    un vistazo quién dijo qué. */}
                {m.reply && (
                  <div className="flex justify-end mt-2">
                    <div className="max-w-[85%] rounded-2xl rounded-br-sm bg-[#E77622]/15 px-3 py-2">
                      <p className="text-[11px] font-bold text-[#E77622]">Tu respuesta</p>
                      <p className="text-sm leading-snug">{m.reply}</p>
                      <div className="flex items-center justify-end gap-2 mt-0.5">
                        {m.replied_at && (
                          <p className={`text-[10px] ${T.subtle}`}>{fechaHora(m.replied_at)}</p>
                        )}
                        <button
                          onClick={() => responder(m, '')}
                          disabled={respondiendo === m.id}
                          className={`text-[10px] underline disabled:opacity-40 ${T.subtle}`}
                        >
                          Quitar
                        </button>
                      </div>
                    </div>
                  </div>
                )}

                <div className="flex items-end gap-2 mt-2">
                  <CuadroRespuesta
                    T={T}
                    value={respuestas[m.id] ?? ''}
                    onChange={(e) => setRespuestas((p) => ({ ...p, [m.id]: e.target.value }))}
                    placeholder={m.reply ? 'Cambia tu respuesta…' : 'Responder…'}
                  />
                  <button
                    onClick={() => responder(m)}
                    disabled={respondiendo === m.id || !(respuestas[m.id] || '').trim()}
                    aria-label="Enviar respuesta"
                    className="w-10 h-10 rounded-lg bg-[#E77622] text-white flex items-center justify-center shrink-0 disabled:opacity-50"
                  >
                    {respondiendo === m.id
                      ? <Loader2 className="w-4 h-4 animate-spin" />
                      : <Send className="w-4 h-4" />}
                  </button>
                </div>
              </div>
            ))}
          </div>
        )}

        {tab === 'historial' && (
        <div className={`rounded-2xl px-4 py-4 ${T.card}`}>
          <h3 className="text-sm font-bold flex items-center gap-2 mb-2">
            <Trophy className="w-4 h-4 text-[#E77622]" /> Historial de carreras
          </h3>
          {history.length === 0 ? (
            <p className={`text-xs py-3 ${T.muted}`}>Aún no tienes historial de carreras.</p>
          ) : (
            history.map((race) => (
              <div key={race.registration_id} className={`py-3 border-b last:border-b-0 ${T.divider}`}>
                <div className="flex items-center justify-between gap-2">
                  <p className="text-sm font-bold truncate">{race.race_name || race.race_code}</p>
                  <span className={`text-[10px] font-bold px-2 py-1 rounded-full shrink-0 ${T.chipOn}`}>
                    {statusLabel(race.status)}
                  </span>
                </div>
                <div className={`flex flex-wrap gap-x-4 gap-y-1 mt-1.5 text-xs ${T.muted}`}>
                  <span>{race.laps_completed} vueltas</span>
                  <span>{race.total_km || (race.laps_completed * 6.7).toFixed(1)} km</span>
                  {race.overall_position && <span>General {race.overall_position}/{race.overall_total}</span>}
                  {race.gender_position && <span>Sexo {race.gender_position}/{race.gender_total}</span>}
                </div>
                {race.certificate_available && race.bib && (
                  <div className="flex gap-2 mt-2.5">
                    <button
                      onClick={() => openExternal(`${API}/api/race/certificate/${race.bib}`)}
                      className={`flex items-center gap-1.5 text-xs font-bold px-3 py-2 rounded-lg ${T.actionChip}`}
                    >
                      <FileText className="w-3.5 h-3.5" /> Certificado
                    </button>
                    <button
                      onClick={() => openExternal(`${API}/api/race/certificate/${race.bib}/image`)}
                      className={`flex items-center gap-1.5 text-xs font-bold px-3 py-2 rounded-lg ${T.actionChip}`}
                    >
                      <ImageIcon className="w-3.5 h-3.5" /> Imagen
                    </button>
                  </div>
                )}
              </div>
            ))
          )}
        </div>

        )}

        {tab === 'ajustes' && (
          <>
            <div className={`rounded-2xl px-4 py-4 ${T.card}`}>
              <div className="flex items-center gap-3.5">
                {perfilPublico
                  ? <Eye className="w-5 h-5 text-[#E77622] shrink-0" />
                  : <EyeOff className="w-5 h-5 text-[#E77622] shrink-0" />}
                <div className="flex-1 min-w-0">
                  <p className="text-sm font-bold">Perfil público</p>
                  <p className={`text-[11px] mt-0.5 leading-relaxed ${T.muted}`}>
                    {perfilPublico
                      ? 'Apareces en la lista de corredores y cualquiera puede ver tu ficha.'
                      : 'No apareces en la lista de corredores ni en el seguimiento público.'}
                  </p>
                </div>
                <Toggle on={perfilPublico} disabled={savingPrivacidad} onChange={togglePerfilPublico} />
              </div>

              {bio.disponible && (
                <div className={`flex items-center gap-3.5 pt-4 mt-4 border-t ${T.divider}`}>
                  <ScanFace className="w-5 h-5 text-[#E77622] shrink-0" />
                  <div className="flex-1 min-w-0">
                    <p className="text-sm font-bold">Entrar con {bio.nombre}</p>
                    <p className={`text-[11px] mt-0.5 leading-relaxed ${T.muted}`}>
                      Sin escribir la contraseña. Tu sesión queda guardada en el
                      llavero del teléfono, no en la app.
                    </p>
                  </div>
                  <Toggle on={bio.activada} disabled={bioBusy} onChange={toggleBiometria} />
                </div>
              )}
            </div>

            <div className={`rounded-2xl px-4 py-4 ${T.card}`}>
              <button onClick={() => setShowPwdForm(!showPwdForm)} className="w-full flex items-center justify-between">
                <h3 className="text-sm font-bold flex items-center gap-2">
                  <KeyRound className="w-4 h-4 text-[#E77622]" /> Cambiar contraseña
                </h3>
                <ChevronDown className={`w-4 h-4 transition-transform ${showPwdForm ? 'rotate-180' : ''} ${T.muted}`} />
              </button>
              {showPwdForm && (
                <div className="space-y-3 mt-3">
                  <Field T={T} label="Contraseña actual">
                    <TextInput T={T} type="password" value={pwdData.current_password} onChange={(e) => setPwdData((p) => ({ ...p, current_password: e.target.value }))} />
                  </Field>
                  <Field T={T} label="Nueva contraseña">
                    <TextInput T={T} type="password" value={pwdData.new_password} onChange={(e) => setPwdData((p) => ({ ...p, new_password: e.target.value }))} />
                  </Field>
                  <Field T={T} label="Confirmar nueva contraseña">
                    <TextInput T={T} type="password" value={pwdData.confirm_password} onChange={(e) => setPwdData((p) => ({ ...p, confirm_password: e.target.value }))} />
                  </Field>
                  <PrimaryButton onClick={changePassword} disabled={loading}>
                    {loading ? 'Guardando…' : 'Actualizar contraseña'}
                  </PrimaryButton>
                </div>
              )}
            </div>
          </>
        )}

        {/* Cerrar sesión vive en el menú lateral, no aquí: se busca desde
            cualquier pantalla y no solo desde el perfil. */}
      </div>
    </Screen>
  );
}
