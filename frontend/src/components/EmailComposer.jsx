import React, { useState, useEffect, useCallback, useRef } from 'react';
import { Card, CardContent, CardHeader, CardTitle } from './ui/card';
import { Button } from './ui/button';
import { Input } from './ui/input';
import { Badge } from './ui/badge';
import { Textarea } from './ui/textarea';
import { RichTextEditor } from './RichTextEditor';
import {
  Send, Eye, Users, UserCheck, UserX, HandHelping, Mail, Loader2,
  AtSign, X, ChevronDown, History, CheckCircle2, XCircle, Download,
  Newspaper, Handshake, CalendarCheck
} from 'lucide-react';
import { toast } from 'sonner';
import { token as sesionToken } from '../lib/sesion';

const API_URL = process.env.REACT_APP_BACKEND_URL;

const FILTER_OPTIONS = [
  { key: 'all_athletes', label: 'Todos los atletas', icon: Users, color: 'text-blue-600' },
  { key: 'inscribed', label: 'Inscritos a carrera', icon: UserCheck, color: 'text-green-600' },
  { key: 'not_inscribed', label: 'No inscritos', icon: UserX, color: 'text-amber-600' },
  { key: 'volunteers', label: 'Voluntarios', icon: HandHelping, color: 'text-purple-600' },
  { key: 'press', label: 'Prensa', icon: Newspaper, color: 'text-sky-600' },
  { key: 'sponsors', label: 'Patrocinadores', icon: Handshake, color: 'text-emerald-600' },
  { key: 'activity', label: 'Inscritos a actividades', icon: CalendarCheck, color: 'text-rose-600' },
  { key: 'manual', label: 'Correos específicos', icon: AtSign, color: 'text-gray-600' },
];

const MERGE_VARIABLES = [
  { tag: '{{nombre}}', label: 'Nombre' },
  { tag: '{{apellidos}}', label: 'Apellidos' },
  { tag: '{{nombre_completo}}', label: 'Nombre completo' },
  { tag: '{{email}}', label: 'Correo' },
];

export const REG_STATUS_OPTIONS = [
  { value: '', label: 'Todos los estados' },
  { value: 'pre_registered', label: 'Pre-registrado' },
  { value: 'registered', label: 'Registrado' },
  { value: 'confirmed', label: 'Confirmado' },
  { value: 'active', label: 'Activo' },
  { value: 'retired', label: 'Retirado' },
  { value: 'dns', label: 'No se presentó (DNS)' },
  { value: 'winner', label: 'Ganador' },
];

export const PAYMENT_OPTIONS = [
  { value: '', label: 'Cualquier estado de pago' },
  { value: 'paid', label: 'Pagado' },
  { value: 'pending', label: 'Pendiente (sin comprobante)' },
  { value: 'in_review', label: 'Comprobante en revisión' },
  { value: 'por_confirmar', label: 'Cupo por confirmar (sin pago ni abono)' },
  { value: 'compromiso', label: 'Con compromiso de pago (no ha pagado)' },
];

export default function EmailComposer() {
  const [subject, setSubject] = useState('');
  const [content, setContent] = useState('');
  const [filterType, setFilterType] = useState('all_athletes');
  const [raceCode, setRaceCode] = useState('');
  const [regStatus, setRegStatus] = useState('');
  const [payment, setPayment] = useState('');
  const [mediaType, setMediaType] = useState('');
  const [sponsorStatus, setSponsorStatus] = useState('');
  const [sponsorCategory, setSponsorCategory] = useState('');
  const [activityId, setActivityId] = useState('');
  const [volunteerRaceCode, setVolunteerRaceCode] = useState('');
  const [volunteerEvento, setVolunteerEvento] = useState('');
  // Solo quien ya tiene algún turno asignado: a quien va el correo de turnos.
  const [volunteerSoloAsignados, setVolunteerSoloAsignados] = useState(false);
  const [recipientOptions, setRecipientOptions] = useState({
    media_types: [], sponsor_statuses: [], sponsor_categories: [], activities: [],
    volunteer_races: [], volunteer_eventos: [], volunteer_legacy_total: 0, volunteer_legacy_code: '',
  });
  const [manualEmails, setManualEmails] = useState('');
  const [recipients, setRecipients] = useState([]);
  const [loadingRecipients, setLoadingRecipients] = useState(false);
  const [sending, setSending] = useState(false);
  const [previewHtml, setPreviewHtml] = useState('');
  const [showPreview, setShowPreview] = useState(false);
  const [showRecipients, setShowRecipients] = useState(false);
  const [raceConfigs, setRaceConfigs] = useState([]);
  const [plainText, setPlainText] = useState(false);
  const [history, setHistory] = useState([]);
  const [showHistory, setShowHistory] = useState(false);
  const [templates, setTemplates] = useState([]);
  const [templateId, setTemplateId] = useState('');
  const editorRef = useRef(null);

  const token = sesionToken();

  const loadHistory = useCallback(async () => {
    try {
      const res = await fetch(`${API_URL}/api/athletes/admin/email-history`, {
        headers: { Authorization: `Bearer ${token}` },
      });
      const data = await res.json();
      setHistory(data.history || []);
    } catch { /* ignore */ }
  }, [token]);

  useEffect(() => { loadHistory(); }, [loadHistory]);

  const insertVariable = (tag) => {
    if (editorRef.current) editorRef.current.insertVariable(tag);
  };

  const downloadRecipientsCsv = () => {
    const esc = (v) => `"${String(v ?? '').replace(/"/g, '""')}"`;
    const header = ['#', 'Correo', 'Nombre'];
    const rows = recipients.map((r, i) => [
      i + 1,
      esc(r.email),
      esc(r.nombre_completo || ''),
    ].join(','));
    const csv = '\uFEFF' + [header.map(esc).join(','), ...rows].join('\n');
    const blob = new Blob([csv], { type: 'text/csv;charset=utf-8;' });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    const stamp = new Date().toISOString().slice(0, 16).replace(/[:T]/g, '-');
    a.download = `orden-destinatarios-${filterType}-${stamp}.csv`;
    document.body.appendChild(a);
    a.click();
    document.body.removeChild(a);
    URL.revokeObjectURL(url);
  };

  const downloadResultsCsv = (results) => {
    const esc = (v) => `"${String(v ?? '').replace(/"/g, '""')}"`;
    const header = ['Correo', 'Nombre', 'Estado', 'Detalle'];
    const rows = results.map(r => [
      esc(r.email),
      esc(r.nombre_completo),
      esc(r.success ? 'Enviado' : 'Fallido'),
      esc(r.error || ''),
    ].join(','));
    const csv = '\uFEFF' + [header.map(esc).join(','), ...rows].join('\n');
    const blob = new Blob([csv], { type: 'text/csv;charset=utf-8;' });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    const stamp = new Date().toISOString().slice(0, 16).replace(/[:T]/g, '-');
    a.download = `resultado-envio-${stamp}.csv`;
    document.body.appendChild(a);
    a.click();
    document.body.removeChild(a);
    URL.revokeObjectURL(url);
  };

  useEffect(() => {
    fetch(`${API_URL}/api/race-config/all`, { headers: { Authorization: `Bearer ${token}` } })
      .then(r => r.json())
      .then(data => setRaceConfigs(Array.isArray(data) ? data : (data?.races || [])))
      .catch(() => {});
    fetch(`${API_URL}/api/email-templates/`, { headers: { Authorization: `Bearer ${token}` } })
      .then(r => r.json())
      .then(data => setTemplates(Array.isArray(data) ? data : []))
      .catch(() => {});
    fetch(`${API_URL}/api/athletes/admin/email-recipient-options`, { headers: { Authorization: `Bearer ${token}` } })
      .then(r => r.json())
      .then(data => setRecipientOptions({
        media_types: data?.media_types || [],
        sponsor_statuses: data?.sponsor_statuses || [],
        sponsor_categories: data?.sponsor_categories || [],
        activities: data?.activities || [],
        volunteer_races: data?.volunteer_races || [],
        volunteer_eventos: data?.volunteer_eventos || [],
        volunteer_legacy_total: data?.volunteer_legacy_total || 0,
        volunteer_legacy_code: data?.volunteer_legacy_code || '',
      }))
      .catch(() => {});
  }, [token]);

  const handleTemplateChange = (id) => {
    const hasContent = subject.trim() || content.replace(/<[^>]*>/g, '').trim();
    if (hasContent && !window.confirm('Esto reemplazará el asunto y el contenido actuales. ¿Continuar?')) {
      return;
    }
    setTemplateId(id);
    if (!id) {
      setSubject('');
      setContent('');
      return;
    }
    const t = templates.find(x => x.id === id);
    if (t) {
      setSubject(t.subject || '');
      setContent(t.content || '');
    }
  };

  const buildRecipientFilter = useCallback(() => ({
    filter_type: filterType,
    race_code: filterType === 'inscribed' ? raceCode : null,
    reg_status: filterType === 'inscribed' ? regStatus || null : null,
    payment: filterType === 'inscribed' ? payment || null : null,
    media_type: filterType === 'press' ? mediaType || null : null,
    sponsor_status: filterType === 'sponsors' ? sponsorStatus || null : null,
    sponsor_category: filterType === 'sponsors' ? sponsorCategory || null : null,
    activity_id: filterType === 'activity' ? activityId || null : null,
    volunteer_race_code: filterType === 'volunteers' ? volunteerRaceCode || null : null,
    volunteer_evento: filterType === 'volunteers' ? volunteerEvento || null : null,
    volunteer_solo_asignados: filterType === 'volunteers' ? volunteerSoloAsignados : false,
    manual_emails: filterType === 'manual' ? manualEmails.split(/[,;\n]+/).filter(Boolean) : null,
  }), [filterType, raceCode, regStatus, payment, mediaType, sponsorStatus, sponsorCategory, activityId,
      volunteerRaceCode, volunteerEvento, volunteerSoloAsignados, manualEmails]);

  const loadRecipients = useCallback(async () => {
    setLoadingRecipients(true);
    try {
      const body = buildRecipientFilter();
      const res = await fetch(`${API_URL}/api/athletes/admin/email-recipients`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json', Authorization: `Bearer ${token}` },
        body: JSON.stringify(body),
      });
      const data = await res.json();
      setRecipients(data.recipients || []);
    } catch {
      toast.error('Error al cargar destinatarios');
    } finally {
      setLoadingRecipients(false);
    }
  }, [buildRecipientFilter, token]);

  useEffect(() => {
    if (filterType !== 'manual') loadRecipients();
  }, [filterType, raceCode, loadRecipients]);

  const handlePreview = async () => {
    if (!subject.trim() || isContentEmpty) {
      toast.error('Escribe un asunto y contenido');
      return;
    }
    try {
      const res = await fetch(`${API_URL}/api/athletes/admin/email-preview`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json', Authorization: `Bearer ${token}` },
        body: JSON.stringify({ subject, content, plain_text: plainText, template_mode: !!templateId }),
      });
      const data = await res.json();
      setPreviewHtml(data.html);
      setShowPreview(true);
    } catch {
      toast.error('Error al generar vista previa');
    }
  };

  const handleSend = async () => {
    if (!subject.trim() || isContentEmpty) {
      toast.error('Escribe un asunto y contenido');
      return;
    }
    if (recipients.length === 0) {
      toast.error('No hay destinatarios seleccionados');
      return;
    }
    if (!window.confirm(`¿Enviar este correo a ${recipients.length} destinatario(s)?`)) return;

    setSending(true);
    try {
      const body = {
        subject,
        content,
        plain_text: plainText,
        template_mode: !!templateId,
        recipients: buildRecipientFilter(),
      };
      const res = await fetch(`${API_URL}/api/athletes/admin/send-email`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json', Authorization: `Bearer ${token}` },
        body: JSON.stringify(body),
      });
      const data = await res.json();
      if (data.success) {
        toast.success(`Correo enviado: ${data.sent} exitosos, ${data.failed} fallidos`);
        if (Array.isArray(data.results) && data.results.length > 0) {
          downloadResultsCsv(data.results);
        }
        loadHistory();
      } else {
        toast.error(data.detail || 'Error al enviar');
      }
    } catch {
      toast.error('Error al enviar correo');
    } finally {
      setSending(false);
    }
  };

  const selectedFilter = FILTER_OPTIONS.find(f => f.key === filterType);
  const isContentEmpty = !content.replace(/<[^>]*>/g, '').replace(/&nbsp;/g, ' ').trim();

  return (
    <div className="space-y-6" data-testid="email-composer">
      <div className="grid lg:grid-cols-3 gap-6">
        {/* Left: Recipients */}
        <div className="space-y-4">
          <Card>
            <CardHeader className="pb-3">
              <CardTitle className="text-base flex items-center gap-2">
                <Users className="w-4 h-4 text-[#E8772E]" />
                Destinatarios
              </CardTitle>
            </CardHeader>
            <CardContent className="space-y-3">
              {FILTER_OPTIONS.map(({ key, label, icon: Icon, color }) => (
                <button
                  key={key}
                  onClick={() => setFilterType(key)}
                  className={`w-full flex items-center gap-3 px-3 py-2.5 rounded-lg text-left text-sm transition-all ${
                    filterType === key
                      ? 'bg-[#E8772E]/10 border border-[#E8772E]/30 font-medium'
                      : 'hover:bg-gray-50 border border-transparent'
                  }`}
                  data-testid={`filter-${key}`}
                >
                  <Icon className={`w-4 h-4 ${filterType === key ? 'text-[#E8772E]' : color}`} />
                  <span className="flex-1">{label}</span>
                  {filterType === key && key !== 'manual' && (
                    <Badge className="bg-[#E8772E] text-white text-xs">{recipients.length}</Badge>
                  )}
                </button>
              ))}

              {filterType === 'inscribed' && (
                <div className="space-y-2 mt-2">
                  <select
                    value={raceCode}
                    onChange={(e) => setRaceCode(e.target.value)}
                    className="w-full border rounded-lg px-3 py-2 text-sm"
                    data-testid="race-select"
                  >
                    <option value="">Todas las carreras</option>
                    {(Array.isArray(raceConfigs) ? raceConfigs : []).map(rc => (
                      <option key={rc.code} value={rc.code}>{rc.name}</option>
                    ))}
                  </select>
                  <select
                    value={regStatus}
                    onChange={(e) => setRegStatus(e.target.value)}
                    className="w-full border rounded-lg px-3 py-2 text-sm"
                    data-testid="reg-status-select"
                  >
                    {REG_STATUS_OPTIONS.map(o => (
                      <option key={o.value} value={o.value}>{o.label}</option>
                    ))}
                  </select>
                  <select
                    value={payment}
                    onChange={(e) => setPayment(e.target.value)}
                    className="w-full border rounded-lg px-3 py-2 text-sm"
                    data-testid="payment-select"
                  >
                    {PAYMENT_OPTIONS.map(o => (
                      <option key={o.value} value={o.value}>{o.label}</option>
                    ))}
                  </select>
                </div>
              )}

              {filterType === 'volunteers' && (
                <div className="space-y-2 mt-2">
                  <select
                    value={volunteerRaceCode}
                    onChange={(e) => {
                      setVolunteerRaceCode(e.target.value);
                      // La lista antigua no distingue eventos: el filtro sobraría
                      if (e.target.value === recipientOptions.volunteer_legacy_code) setVolunteerEvento('');
                    }}
                    className="w-full border rounded-lg px-3 py-2 text-sm"
                    data-testid="volunteer-race-select"
                  >
                    <option value="">Todas las carreras</option>
                    {recipientOptions.volunteer_races.map(r => (
                      <option key={r.code} value={r.code}>{r.name} ({r.total})</option>
                    ))}
                    {recipientOptions.volunteer_legacy_total > 0 && (
                      <option value={recipientOptions.volunteer_legacy_code}>
                        Voluntarios de 2026 · lista antigua ({recipientOptions.volunteer_legacy_total})
                      </option>
                    )}
                  </select>
                  <select
                    value={volunteerEvento}
                    onChange={(e) => setVolunteerEvento(e.target.value)}
                    className="w-full border rounded-lg px-3 py-2 text-sm disabled:bg-gray-50 disabled:text-gray-400"
                    disabled={volunteerRaceCode === recipientOptions.volunteer_legacy_code && !!recipientOptions.volunteer_legacy_code}
                    data-testid="volunteer-evento-select"
                  >
                    <option value="">Carrera y campeonato</option>
                    {recipientOptions.volunteer_eventos.map(o => (
                      <option key={o.value} value={o.value}>{o.label}</option>
                    ))}
                  </select>
                  <label className="flex items-start gap-2 text-sm text-gray-700 cursor-pointer">
                    <input
                      type="checkbox"
                      checked={volunteerSoloAsignados}
                      onChange={(e) => setVolunteerSoloAsignados(e.target.checked)}
                      disabled={volunteerRaceCode === recipientOptions.volunteer_legacy_code && !!recipientOptions.volunteer_legacy_code}
                      className="mt-1"
                      data-testid="volunteer-solo-asignados"
                    />
                    <span>
                      Solo con turnos asignados
                      <span className="block text-xs text-gray-400">
                        Para la plantilla «Tus turnos y la app»: cada quien recibe los suyos.
                      </span>
                    </span>
                  </label>
                  {recipientOptions.volunteer_races.length === 0 && (
                    <p className="text-xs text-gray-400">
                      Aún no hay postulaciones de voluntarios en el formulario público.
                    </p>
                  )}
                </div>
              )}

              {filterType === 'press' && (
                <div className="space-y-2 mt-2">
                  <select
                    value={mediaType}
                    onChange={(e) => setMediaType(e.target.value)}
                    className="w-full border rounded-lg px-3 py-2 text-sm"
                    data-testid="media-type-select"
                  >
                    <option value="">Todos los tipos de medio</option>
                    {recipientOptions.media_types.map(t => (
                      <option key={t} value={t}>{t}</option>
                    ))}
                  </select>
                </div>
              )}

              {filterType === 'sponsors' && (
                <div className="space-y-2 mt-2">
                  <select
                    value={sponsorStatus}
                    onChange={(e) => setSponsorStatus(e.target.value)}
                    className="w-full border rounded-lg px-3 py-2 text-sm"
                    data-testid="sponsor-status-select"
                  >
                    <option value="">Todas las etapas</option>
                    {recipientOptions.sponsor_statuses.map(o => (
                      <option key={o.value} value={o.value}>{o.label}</option>
                    ))}
                  </select>
                  <select
                    value={sponsorCategory}
                    onChange={(e) => setSponsorCategory(e.target.value)}
                    className="w-full border rounded-lg px-3 py-2 text-sm"
                    data-testid="sponsor-category-select"
                  >
                    <option value="">Todas las categorías</option>
                    {recipientOptions.sponsor_categories.map(c => (
                      <option key={c} value={c}>{c}</option>
                    ))}
                  </select>
                  {recipientOptions.sponsor_categories.length === 0 && (
                    <p className="text-xs text-gray-400">
                      Las categorías salen del campo «Categoría» de la propuesta en Patrocinadores.
                    </p>
                  )}
                </div>
              )}

              {filterType === 'activity' && (
                <div className="space-y-2 mt-2">
                  <select
                    value={activityId}
                    onChange={(e) => setActivityId(e.target.value)}
                    className="w-full border rounded-lg px-3 py-2 text-sm"
                    data-testid="activity-select"
                  >
                    <option value="">Todas las actividades</option>
                    {recipientOptions.activities.map(a => (
                      <option key={a.id} value={a.id}>
                        {a.name}
                        {a.datetime ? ` — ${new Date(a.datetime).toLocaleDateString('es-DO', { day: 'numeric', month: 'short' })}` : ''}
                        {a.tipo_label ? ` (${a.tipo_label})` : ''}
                      </option>
                    ))}
                  </select>
                  {recipientOptions.activities.length === 0 && (
                    <p className="text-xs text-gray-400">
                      Aún no hay actividades creadas en la sección Actividades.
                    </p>
                  )}
                </div>
              )}

              {filterType === 'manual' && (
                <div className="space-y-2">
                  <Textarea
                    placeholder="Escribe los correos separados por comas o en líneas separadas"
                    value={manualEmails}
                    onChange={(e) => setManualEmails(e.target.value)}
                    rows={4}
                    className="text-sm"
                    data-testid="manual-emails"
                  />
                  <Button size="sm" variant="outline" onClick={loadRecipients} data-testid="load-manual-btn">
                    Cargar destinatarios
                  </Button>
                </div>
              )}
            </CardContent>
          </Card>

          {/* Recipient list */}
          {recipients.length > 0 && (
            <Card>
              <CardContent className="p-3">
                <button
                  onClick={() => setShowRecipients(!showRecipients)}
                  className="w-full flex items-center justify-between text-sm font-medium text-gray-700"
                  data-testid="toggle-recipients"
                >
                  <span>{recipients.length} destinatario(s)</span>
                  <ChevronDown className={`w-4 h-4 transition-transform ${showRecipients ? 'rotate-180' : ''}`} />
                </button>
                <Button
                  size="sm" variant="outline"
                  onClick={downloadRecipientsCsv}
                  className="w-full mt-2 text-xs"
                  data-testid="export-recipients-btn"
                >
                  <Download className="w-3.5 h-3.5 mr-1.5" />
                  Exportar orden de envío (CSV)
                </Button>
                {showRecipients && (
                  <div className="mt-2 max-h-48 overflow-y-auto space-y-1">
                    {recipients.map((r, i) => (
                      <div key={i} className="flex items-center gap-2 text-xs text-gray-600 py-1 border-b border-gray-50">
                        <span className="text-gray-400 w-6 shrink-0 text-right">{i + 1}.</span>
                        <Mail className="w-3 h-3 text-gray-400 shrink-0" />
                        <span className="truncate">{r.email}</span>
                      </div>
                    ))}
                  </div>
                )}
              </CardContent>
            </Card>
          )}
        </div>

        {/* Right: Compose */}
        <div className="lg:col-span-2 space-y-4">
          <Card>
            <CardHeader className="pb-3">
              <CardTitle className="text-base flex items-center gap-2">
                <Mail className="w-4 h-4 text-[#E8772E]" />
                Redactar Correo
              </CardTitle>
            </CardHeader>
            <CardContent className="space-y-4">
              <div>
                <label className="text-sm font-medium text-gray-700 mb-1 block">Plantilla</label>
                <select
                  value={templateId}
                  onChange={(e) => handleTemplateChange(e.target.value)}
                  className="w-full border rounded-lg px-3 py-2 text-sm"
                  data-testid="template-select"
                >
                  <option value="">✏️ Redactar desde cero</option>
                  {templates.map(t => (
                    <option key={t.id} value={t.id}>{t.name}{t.category ? ` — ${t.category}` : ''}</option>
                  ))}
                </select>
                {templateId && (
                  <p className="text-xs text-gray-400 mt-1">
                    Las variables de la plantilla (carrera, pago, atleta) se completan automáticamente
                    con la carrera activa y los datos de cada destinatario. Puedes editar el contenido antes de enviar.
                  </p>
                )}
              </div>
              <div>
                <label className="text-sm font-medium text-gray-700 mb-1 block">Asunto</label>
                <Input
                  placeholder="Asunto del correo"
                  value={subject}
                  onChange={(e) => setSubject(e.target.value)}
                  data-testid="email-subject"
                />
              </div>
              <div>
                <label className="text-sm font-medium text-gray-700 mb-1 block">
                  Contenido
                </label>
                <div className="mb-2 flex items-center gap-1.5 flex-wrap">
                  <span className="text-xs text-gray-500 mr-1">Insertar variable:</span>
                  {MERGE_VARIABLES.map(({ tag, label }) => (
                    <button
                      key={tag}
                      type="button"
                      onClick={() => insertVariable(tag)}
                      className="px-2 py-1 rounded-md bg-[#E8772E]/10 text-[#E8772E] text-xs font-medium hover:bg-[#E8772E]/20 transition-colors"
                      data-testid={`var-${tag.replace(/[{}]/g, '')}`}
                    >
                      {label}
                    </button>
                  ))}
                </div>
                <RichTextEditor
                  ref={editorRef}
                  value={content}
                  onChange={setContent}
                  placeholder="Escribe el contenido del correo. Usa los botones de arriba para dar formato e insertar variables como el nombre del atleta..."
                />
                <p className="text-xs text-gray-400 mt-1.5">
                  Las variables (ej. {'{{nombre}}'}) se reemplazan por los datos de cada destinatario al enviar.
                </p>
                <label className="flex items-center gap-2 mt-3 cursor-pointer select-none" data-testid="plain-text-toggle">
                  <input
                    type="checkbox"
                    checked={plainText}
                    onChange={(e) => setPlainText(e.target.checked)}
                    className="w-4 h-4 accent-[#E8772E]"
                  />
                  <span className="text-sm text-gray-700">Enviar en formato de texto plano</span>
                  <span className="text-xs text-gray-400">(sin estilos ni colores)</span>
                </label>
              </div>
              <div className="flex items-center justify-between pt-2">
                <div className="flex items-center gap-2 text-sm text-gray-500">
                  <span className="flex items-center gap-1">
                    {selectedFilter && <selectedFilter.icon className="w-3.5 h-3.5" />}
                    {selectedFilter?.label}
                  </span>
                  <Badge variant="outline">{recipients.length} destinatario(s)</Badge>
                </div>
                <div className="flex gap-2">
                  <Button variant="outline" onClick={handlePreview} data-testid="preview-btn">
                    <Eye className="w-4 h-4 mr-2" />
                    Vista previa
                  </Button>
                  <Button
                    onClick={handleSend}
                    disabled={sending || !subject.trim() || isContentEmpty || recipients.length === 0}
                    className="bg-[#E8772E] hover:bg-[#d06a28]"
                    data-testid="send-btn"
                  >
                    {sending ? <Loader2 className="w-4 h-4 mr-2 animate-spin" /> : <Send className="w-4 h-4 mr-2" />}
                    {sending ? 'Enviando...' : 'Enviar'}
                  </Button>
                </div>
              </div>
            </CardContent>
          </Card>
        </div>
      </div>

      {/* Send History */}
      <Card data-testid="email-history">
        <CardHeader className="pb-3">
          <button
            onClick={() => setShowHistory(!showHistory)}
            className="w-full flex items-center justify-between"
            data-testid="toggle-history"
          >
            <CardTitle className="text-base flex items-center gap-2">
              <History className="w-4 h-4 text-[#E8772E]" />
              Historial de Envíos
              {history.length > 0 && (
                <Badge variant="outline" className="ml-1">{history.length}</Badge>
              )}
            </CardTitle>
            <ChevronDown className={`w-4 h-4 text-gray-400 transition-transform ${showHistory ? 'rotate-180' : ''}`} />
          </button>
        </CardHeader>
        {showHistory && (
          <CardContent>
            {history.length === 0 ? (
              <p className="text-sm text-gray-400 text-center py-4">Aún no se han enviado correos.</p>
            ) : (
              <div className="overflow-x-auto">
                <table className="w-full text-sm" data-testid="history-table">
                  <thead>
                    <tr className="text-left text-xs text-gray-500 uppercase border-b">
                      <th className="py-2 pr-3">Fecha</th>
                      <th className="py-2 pr-3">Asunto</th>
                      <th className="py-2 pr-3">Destinatarios</th>
                      <th className="py-2 pr-3">Total</th>
                      <th className="py-2 pr-3">Enviados</th>
                      <th className="py-2 pr-3">Fallidos</th>
                      <th className="py-2">Formato</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-gray-50">
                    {history.map((h, i) => (
                      <tr key={i} className="hover:bg-gray-50" data-testid={`history-row-${i}`}>
                        <td className="py-2.5 pr-3 text-gray-500 text-xs whitespace-nowrap">
                          {h.sent_at ? new Date(h.sent_at).toLocaleString('es-DO', { dateStyle: 'short', timeStyle: 'short' }) : '—'}
                        </td>
                        <td className="py-2.5 pr-3 max-w-[260px] truncate">{h.subject || '—'}</td>
                        <td className="py-2.5 pr-3 text-gray-600">{h.filter_label}</td>
                        <td className="py-2.5 pr-3 font-medium">{h.total_recipients}</td>
                        <td className="py-2.5 pr-3">
                          <span className="inline-flex items-center gap-1 text-green-600">
                            <CheckCircle2 className="w-3.5 h-3.5" />{h.sent}
                          </span>
                        </td>
                        <td className="py-2.5 pr-3">
                          {h.failed > 0 ? (
                            <span className="inline-flex items-center gap-1 text-red-500">
                              <XCircle className="w-3.5 h-3.5" />{h.failed}
                            </span>
                          ) : (
                            <span className="text-gray-300">0</span>
                          )}
                        </td>
                        <td className="py-2.5">
                          <Badge variant="outline" className="text-xs">
                            {h.plain_text ? 'Texto plano' : 'HTML'}
                          </Badge>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </CardContent>
        )}
      </Card>

      {/* Preview Modal */}
      {showPreview && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/50" data-testid="preview-modal">
          <div className="bg-white rounded-xl shadow-2xl max-w-2xl w-full mx-4 max-h-[85vh] flex flex-col">
            <div className="flex items-center justify-between px-6 py-4 border-b">
              <h3 className="font-semibold text-lg">Vista Previa del Correo</h3>
              <Button variant="ghost" size="sm" onClick={() => setShowPreview(false)} data-testid="close-preview">
                <X className="w-4 h-4" />
              </Button>
            </div>
            <div className="overflow-y-auto p-6">
              {/* En iframe y no con dangerouslySetInnerHTML: el correo es un
                  documento completo con su propia hoja de estilo, que metida
                  en el panel se aplicaría también al panel. Aislado, además,
                  se ve tal como lo pintará el cliente de correo. */}
              <iframe
                title="Vista previa del correo"
                srcDoc={previewHtml}
                sandbox=""
                className="w-full h-[60vh] border rounded-lg bg-white"
                data-testid="preview-frame"
              />
            </div>
            <div className="px-6 py-4 border-t flex justify-end gap-2">
              <Button variant="outline" onClick={() => setShowPreview(false)}>Cerrar</Button>
              <Button
                onClick={() => { setShowPreview(false); handleSend(); }}
                className="bg-[#E8772E] hover:bg-[#d06a28]"
                disabled={sending || recipients.length === 0}
              >
                <Send className="w-4 h-4 mr-2" />
                Enviar a {recipients.length} destinatario(s)
              </Button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
