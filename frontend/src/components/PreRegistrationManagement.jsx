import React, { useState, useEffect, useCallback, useMemo } from 'react';
import { Card, CardContent, CardHeader, CardTitle, CardDescription } from './ui/card';
import { Button } from './ui/button';
import { Input } from './ui/input';
import { Label } from './ui/label';
import { Badge } from './ui/badge';
import { 
  Search, Users, UserCheck, UserX, Edit, Trash2, Save, X, 
  Hash, Shirt, Phone, Mail, Calendar, MapPin, Heart, Flag,
  ChevronDown, ChevronUp, AlertCircle, CheckCircle, Download,
  Send, Loader2, CreditCard, FileImage, Award, TrendingUp, ArrowUpDown,
  QrCode, ArrowUpCircle, Ticket, Wallet, Handshake, RotateCcw
} from 'lucide-react';
import { toast } from 'sonner';
import { useAdminRace } from '../contexts/AdminRaceContext';
import RaceSelector from './RaceSelector';
import { adminFetch } from '../lib/adminApi';
import { token as sesionToken } from '../lib/sesion';

const API_URL = process.env.REACT_APP_BACKEND_URL;

// Lo que se acordó con el atleta, para el tooltip de la insignia.
const textoDelCompromiso = (compromiso) => {
  if (!compromiso) return '';
  const partes = [];
  if (compromiso.fecha) partes.push(`Se comprometió a pagar el ${compromiso.fecha}`);
  if (compromiso.nota) partes.push(compromiso.nota);
  return partes.join(' · ');
};

// Calculate experience score (50% years experience, 50% max distance)
const calculateExperienceScore = (registration) => {
  const yearsExp = registration.anos_experiencia || 0;
  const maxDistance = registration.maxima_distancia_km || 0;
  
  // Normalize years experience (0-20 years -> 0-100)
  const normalizedYears = Math.min(yearsExp / 20, 1) * 100;
  
  // Normalize max distance (0-200 km -> 0-100)
  const normalizedDistance = Math.min(maxDistance / 200, 1) * 100;
  
  // 50/50 weighted score
  return (normalizedYears * 0.5) + (normalizedDistance * 0.5);
};

export default function PreRegistrationManagement() {
  const { raceCode, raceName, loading: configLoading } = useAdminRace();
  const [registrations, setRegistrations] = useState([]);
  const [stats, setStats] = useState(null);
  const [loading, setLoading] = useState(true);
  const [searchTerm, setSearchTerm] = useState('');
  const [filterStatus, setFilterStatus] = useState('all');
  const [filterPago, setFilterPago] = useState('all');
  const [editingEmail, setEditingEmail] = useState(null);
  const [editForm, setEditForm] = useState({});
  const [saving, setSaving] = useState(false);
  const [descargandoQRs, setDescargandoQRs] = useState(false);
  const [expandedRow, setExpandedRow] = useState(null);
  const [nextBib, setNextBib] = useState(1);
  const [sendingReminder, setSendingReminder] = useState(false);
  const [activeAthletesCount, setActiveAthletesCount] = useState(0);
  const [pendingReceipts, setPendingReceipts] = useState([]);
  const [plazos, setPlazos] = useState([]);
  const [sortByExperience, setSortByExperience] = useState(false);
  const [removingBib, setRemovingBib] = useState(null);
  const [autoAssigningBibs, setAutoAssigningBibs] = useState(false);
  const [removingAllBibs, setRemovingAllBibs] = useState(false);

  const token = sesionToken();

  const loadData = useCallback(async () => {
    if (!raceCode || configLoading) return;
    
    setLoading(true);
    try {
      const [regsRes, statsRes, bibRes, countRes, receiptsRes, plazosRes] = await Promise.all([
        adminFetch(`${API_URL}/api/registration/admin/list/${raceCode}`),
        adminFetch(`${API_URL}/api/registration/admin/stats/${raceCode}`),
        adminFetch(`${API_URL}/api/registration/admin/next-bib/${raceCode}`),
        adminFetch(`${API_URL}/api/registration/admin/active-athletes-count/${raceCode}`),
        adminFetch(`${API_URL}/api/registration/admin/pending-receipts/${raceCode}`),
        adminFetch(`${API_URL}/api/registration/admin/plazos?race_code=${raceCode}&estado=pendiente`)
      ]);
      
      if (regsRes.ok) {
        const data = await regsRes.json();
        setRegistrations(data.registrations || []);
      }
      
      if (statsRes.ok) {
        const data = await statsRes.json();
        setStats(data);
      }
      
      if (bibRes.ok) {
        const data = await bibRes.json();
        setNextBib(data.next_bib);
      }
      
      if (countRes.ok) {
        const data = await countRes.json();
        setActiveAthletesCount(data.count || 0);
      }
      
      if (plazosRes.ok) {
        const data = await plazosRes.json();
        setPlazos(data.solicitudes || []);
      }
      if (receiptsRes.ok) {
        const data = await receiptsRes.json();
        setPendingReceipts(data.registrations || []);
      }
    } catch (error) {
      console.error('Error loading registrations:', error);
      toast.error('Error al cargar los pre-registros');
    } finally {
      setLoading(false);
    }
  }, [raceCode, configLoading]);

  useEffect(() => {
    loadData();
  }, [loadData]);

  const handleSendPaymentReminder = async () => {
    if (activeAthletesCount === 0) {
      toast.error('No hay atletas activos con pago pendiente');
      return;
    }
    
    const confirmed = window.confirm(
      `¿Enviar recordatorio de pago a ${activeAthletesCount} atletas activos con pago pendiente?\n\nEl correo incluirá los datos de la cuenta para el pago y un enlace para subir el comprobante.`
    );
    
    if (!confirmed) return;
    
    setSendingReminder(true);
    try {
      const response = await adminFetch(`${API_URL}/api/registration/admin/send-payment-reminder/${raceCode}`, {
        method: 'POST',
        headers: {
          'Authorization': `Bearer ${token}`
        }
      });
      
      const data = await response.json();
      
      if (!response.ok) {
        throw new Error(data.detail || 'Error al enviar recordatorios');
      }
      
      toast.success(data.message, {
        description: data.failed_count > 0 ? `${data.failed_count} envíos fallaron` : undefined
      });
    } catch (error) {
      toast.error(error.message);
    } finally {
      setSendingReminder(false);
    }
  };

  // El cupo se asegura aqui, no cuando el atleta envia la solicitud: si
  // bastara con enviarla, cualquiera reservaria un cupo escribiendo una fecha.
  const handleRevisarPlazo = async (email, aprobado) => {
    let motivo = '';
    if (!aprobado) {
      motivo = window.prompt('¿Por qué no se aprueba? (se lo decimos al atleta)') || '';
      if (!motivo.trim()) return;
    }
    try {
      const res = await adminFetch(
        `${API_URL}/api/registration/admin/plazo/${encodeURIComponent(email)}`
        + `?race_code=${raceCode}&aprobado=${aprobado}`
        + (motivo ? `&motivo=${encodeURIComponent(motivo)}` : ''),
        { method: 'PUT' }
      );
      if (!res.ok) throw new Error('No se pudo revisar la solicitud');
      toast.success(aprobado ? 'Plazo aprobado: el cupo queda reservado' : 'Solicitud rechazada');
      loadData();
    } catch (err) {
      toast.error(err.message || 'Error de conexión');
    }
  };

  // Un abono subido por el boton del pago completo. Aprobarlo tal cual lo
  // marcaria como pagado y lo que falta se perderia; rechazarlo le hace
  // subirlo otra vez. Esto lo pasa al plazo, con el abono anotado y la
  // fecha para saldar, y lo aprueba de una vez.
  const handleReciboComoAbono = (reg) => abrirPagoParcial(reg, 'abono');

  const handleReviewReceipt = async (email, approved) => {
    const action = approved ? 'aprobar' : 'rechazar';
    const confirmed = window.confirm(
      `¿Deseas ${action} el comprobante de pago de ${email}?`
    );
    
    if (!confirmed) return;
    
    try {
      const response = await adminFetch(
        `${API_URL}/api/registration/admin/review-receipt/${email}?race_code=${raceCode}&approved=${approved}`,
        {
          method: 'PUT',
          headers: {
            'Authorization': `Bearer ${token}`
          }
        }
      );
      
      const data = await response.json();
      
      if (!response.ok) {
        throw new Error(data.detail || 'Error al revisar el comprobante');
      }
      
      toast.success(data.message);
      loadData();
    } catch (error) {
      toast.error(error.message);
    }
  };

  const handleRemoveBib = async (email) => {
    const confirmed = window.confirm(
      `¿Eliminar la asignación de BIB para ${email}?\n\nEsto dejará al atleta sin número asignado.`
    );
    
    if (!confirmed) return;
    
    setRemovingBib(email);
    try {
      const response = await adminFetch(
        `${API_URL}/api/registration/admin/remove-bib/${email}?race_code=${raceCode}`,
        {
          method: 'PUT',
          headers: {
            'Authorization': `Bearer ${token}`
          }
        }
      );
      
      const data = await response.json();
      
      if (!response.ok) {
        throw new Error(data.detail || 'Error al eliminar asignación');
      }
      
      toast.success('Asignación de BIB eliminada');
      loadData();
    } catch (error) {
      toast.error(error.message);
    } finally {
      setRemovingBib(null);
    }
  };

  // Count eligible athletes for auto-assignment
  const eligibleForBibCount = useMemo(() => {
    return registrations.filter(r => r.status === 'active' && r.payment_status === 'paid').length;
  }, [registrations]);

  const handleAutoAssignBibs = async () => {
    if (eligibleForBibCount === 0) {
      toast.error('No hay atletas activos con pago completado para asignar BIB');
      return;
    }
    
    const startBib = prompt(
      `Se asignarán BIBs a ${eligibleForBibCount} atletas activos con pago completado, ordenados por nivel de experiencia.\n\n¿Desde qué número de BIB desea iniciar?`,
      '1'
    );
    
    if (!startBib) return;
    
    const startBibNum = parseInt(startBib);
    if (isNaN(startBibNum) || startBibNum < 1) {
      toast.error('Por favor ingrese un número válido');
      return;
    }
    
    const confirmed = window.confirm(
      `¿Confirma asignar BIBs del ${startBibNum} al ${startBibNum + eligibleForBibCount - 1} según el indicador de experiencia?\n\nEsto sobrescribirá cualquier BIB existente para estos atletas.`
    );
    
    if (!confirmed) return;
    
    setAutoAssigningBibs(true);
    try {
      const response = await adminFetch(
        `${API_URL}/api/registration/admin/auto-assign-bibs/${raceCode}?start_bib=${startBibNum}`,
        {
          method: 'POST',
          headers: {
            'Authorization': `Bearer ${token}`
          }
        }
      );
      
      const data = await response.json();
      
      if (!response.ok) {
        throw new Error(data.detail || 'Error al asignar BIBs');
      }
      
      toast.success(data.message, {
        description: `BIBs ${data.start_bib} - ${data.end_bib} asignados por experiencia`
      });
      loadData();
    } catch (error) {
      toast.error(error.message);
    } finally {
      setAutoAssigningBibs(false);
    }
  };

  // Count athletes with BIB assigned
  const athletesWithBibCount = useMemo(() => {
    return registrations.filter(r => r.bib).length;
  }, [registrations]);

  const handleRemoveAllBibs = async () => {
    if (athletesWithBibCount === 0) {
      toast.error('No hay atletas con BIB asignado');
      return;
    }
    
    const confirmed = window.confirm(
      `¿Está seguro de eliminar TODAS las asignaciones de BIB?\n\nEsta acción eliminará el número de BIB de ${athletesWithBibCount} atleta(s).`
    );
    
    if (!confirmed) return;
    
    setRemovingAllBibs(true);
    try {
      const response = await adminFetch(
        `${API_URL}/api/registration/admin/remove-all-bibs/${raceCode}`,
        {
          method: 'DELETE',
          headers: {
            'Authorization': `Bearer ${token}`
          }
        }
      );
      
      const data = await response.json();
      
      if (!response.ok) {
        throw new Error(data.detail || 'Error al eliminar asignaciones');
      }
      
      toast.success(data.message);
      loadData();
    } catch (error) {
      toast.error(error.message);
    } finally {
      setRemovingAllBibs(false);
    }
  };

  // Filter and optionally sort by experience
  const filteredRegistrations = useMemo(() => {
    let result = registrations.filter(reg => {
      const matchesSearch = 
        `${reg.nombre} ${reg.apellidos}`.toLowerCase().includes(searchTerm.toLowerCase()) ||
        reg.email.toLowerCase().includes(searchTerm.toLowerCase()) ||
        (reg.bib && reg.bib.toString().includes(searchTerm));
      
      const matchesFilter = filterStatus === 'all' || reg.status === filterStatus;
      const matchesPago = filterPago === 'all' || reg.estado_pago === filterPago;
      
      return matchesSearch && matchesFilter && matchesPago;
    });
    
    // Sort by experience if enabled (only for active + paid athletes)
    if (sortByExperience) {
      result = result
        .map(reg => ({
          ...reg,
          experienceScore: calculateExperienceScore(reg)
        }))
        .sort((a, b) => {
          // Active + paid athletes with higher experience first
          const aQualified = a.status === 'active' && a.payment_status === 'paid';
          const bQualified = b.status === 'active' && b.payment_status === 'paid';
          
          if (aQualified && !bQualified) return -1;
          if (!aQualified && bQualified) return 1;
          if (aQualified && bQualified) {
            return b.experienceScore - a.experienceScore;
          }
          return 0;
        });
    }
    
    return result;
  }, [registrations, searchTerm, filterStatus, filterPago, sortByExperience]);

  const startEditing = (reg) => {
    setEditingEmail(reg.email);
    setEditForm({
      nombre: reg.nombre || '',
      apellidos: reg.apellidos || '',
      email: reg.email || '',
      telefono: reg.telefono || '',
      nacionalidad: reg.nacionalidad || '',
      ciudad_residencia: reg.ciudad_residencia || '',
      fecha_nacimiento: reg.fecha_nacimiento || '',
      sexo: reg.sexo || '',
      talla_camiseta: reg.talla_camiseta || '',
      personalizacion_camiseta: reg.personalizacion_camiseta || '',
      tipo_sangre: reg.tipo_sangre || '',
      contacto_emergencia_nombre: reg.contacto_emergencia_nombre || '',
      contacto_emergencia_telefono: reg.contacto_emergencia_telefono || '',
      bib: reg.bib || '',
      status: reg.status || 'pre_registered',
      payment_status: reg.payment_status || 'pending'
    });
  };

  const cancelEditing = () => {
    setEditingEmail(null);
    setEditForm({});
  };

  const saveChanges = async () => {
    setSaving(true);
    try {
      // Clean up the form data - convert empty strings to null for bib
      const cleanedForm = { ...editForm };
      if (cleanedForm.bib === '' || cleanedForm.bib === null) {
        cleanedForm.bib = null;
      } else {
        cleanedForm.bib = parseInt(cleanedForm.bib);
      }

      const response = await adminFetch(
        `${API_URL}/api/registration/admin/registration/${editingEmail}?race_code=${raceCode}`,
        {
          method: 'PUT',
          headers: {
            'Content-Type': 'application/json',
            'Authorization': `Bearer ${token}`
          },
          body: JSON.stringify(cleanedForm)
        }
      );
      
      if (response.ok) {
        toast.success('Registro actualizado exitosamente');
        setEditingEmail(null);
        loadData();
      } else {
        const error = await response.json();
        toast.error(error.detail || 'Error al actualizar');
      }
    } catch (error) {
      console.error('Error saving:', error);
      toast.error('Error al guardar los cambios');
    } finally {
      setSaving(false);
    }
  };

  const deleteRegistration = async (email) => {
    if (!window.confirm('¿Estás seguro de que deseas eliminar este pre-registro? Esta acción no se puede deshacer.')) {
      return;
    }
    
    try {
      const response = await adminFetch(
        `${API_URL}/api/registration/admin/registration/${email}?race_code=${raceCode}`,
        {
          method: 'DELETE',
          headers: {
            'Authorization': `Bearer ${token}`
          }
        }
      );
      
      if (response.ok) {
        toast.success('Registro eliminado');
        loadData();
      } else {
        toast.error('Error al eliminar el registro');
      }
    } catch (error) {
      console.error('Error deleting:', error);
      toast.error('Error al eliminar');
    }
  };

  const [promotingEmail, setPromotingEmail] = useState(null);
  const [promoteTarget, setPromoteTarget] = useState(null);
  const [incluirPago, setIncluirPago] = useState(false);
  const [fechaLimitePago, setFechaLimitePago] = useState('');

  const openPromoteDialog = (email) => {
    setPromoteTarget(email);
    setIncluirPago(false);
    setFechaLimitePago('');
  };

  const promoteWaitlist = async (email) => {
    setPromotingEmail(email);
    setPromoteTarget(null);
    try {
      const params = new URLSearchParams({ race_code: raceCode });
      if (incluirPago) {
        params.set('incluir_pago', 'true');
        if (fechaLimitePago.trim()) params.set('fecha_limite_pago', fechaLimitePago.trim());
      }
      const response = await adminFetch(
        `${API_URL}/api/registration/admin/promote-waitlist/${email}?${params.toString()}`,
        {
          method: 'POST',
          headers: { 'Authorization': `Bearer ${token}` }
        }
      );
      if (response.ok) {
        toast.success('Atleta promovido a inscrito y notificado por correo');
        loadData();
      } else {
        const data = await response.json().catch(() => ({}));
        toast.error(data.detail || 'Error al promover el atleta');
      }
    } catch (error) {
      console.error('Error promoting:', error);
      toast.error('Error al promover');
    } finally {
      setPromotingEmail(null);
    }
  };


  /* --------- Inscripción libre de costo (invitados y cupones) --------- */

  const [cortesiaTarget, setCortesiaTarget] = useState(null); // registro completo
  const [cortesiaMotivo, setCortesiaMotivo] = useState('');
  const [guardandoCortesia, setGuardandoCortesia] = useState(false);

  // Corregir un pago aprobado como completo que en realidad fue una parte.
  // Es «Es un abono» pero después de aprobar: el plazo nace aprobado con lo
  // pagado en total, el pago vuelve a pendiente (el cupo sigue asegurado) y
  // en finanzas queda un solo ingreso con lo que de verdad entró.
  // El mismo modal sirve para «Es un abono» (un comprobante en revisión que
  // es una parte del pago: modo 'abono', POST receipt-a-plazo) y para
  // corregir uno ya aprobado como completo (modo 'parcial', POST pago-parcial).
  // En los dos la fecha para saldar la concede la organización: opcional y
  // sin el tope del formulario del atleta.
  const [pagoParcialTarget, setPagoParcialTarget] = useState(null); // { ...registro, modo }
  const [pagoParcialForm, setPagoParcialForm] = useState({ monto: '', fecha: '', avisar: true });
  const [guardandoPagoParcial, setGuardandoPagoParcial] = useState(false);

  const abrirPagoParcial = (reg, modo = 'parcial') => {
    setPagoParcialTarget({ ...reg, modo });
    setPagoParcialForm({
      monto: reg.payment_receipt?.monto_pagado ? String(reg.payment_receipt.monto_pagado) : '',
      fecha: '',
      avisar: true,
    });
  };

  const confirmarPagoParcial = async () => {
    const monto = Number(String(pagoParcialForm.monto).replace(/[^\d.]/g, ''));
    if (!(monto > 0)) {
      toast.error(pagoParcialTarget.modo === 'abono' ? 'Escribe cuánto abonó' : 'Escribe cuánto ha pagado en total');
      return;
    }
    const esAbono = pagoParcialTarget.modo === 'abono';
    setGuardandoPagoParcial(true);
    try {
      const res = await adminFetch(
        `${API_URL}/api/registration/admin/${esAbono ? 'receipt-a-plazo' : 'pago-parcial'}/`
        + `${encodeURIComponent(pagoParcialTarget.email)}?race_code=${raceCode}`,
        {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify(
            esAbono
              ? { monto_abonado: monto, fecha_propuesta: pagoParcialForm.fecha.trim() || null }
              : { monto_pagado: monto, fecha_propuesta: pagoParcialForm.fecha.trim() || null, avisar: pagoParcialForm.avisar }
          ),
        }
      );
      const data = await res.json().catch(() => ({}));
      if (!res.ok) throw new Error(data.detail || (esAbono ? 'No se pudo pasar el comprobante a abono' : 'No se pudo corregir el pago'));
      if (esAbono) {
        toast.success('Tomado como abono: plazo aprobado y cupo reservado');
      } else {
        const saldo = Number(data.saldo_pendiente || 0).toLocaleString('es-DO');
        toast.success(
          data.ingreso
            ? `Corregido: abono de RD$ ${monto.toLocaleString('es-DO')}, saldo RD$ ${saldo}. Ingreso en finanzas ajustado.`
            : `Corregido: abono de RD$ ${monto.toLocaleString('es-DO')}, saldo RD$ ${saldo}. Finanzas no tenía ingreso automático: revísalo a mano.`
        );
      }
      setPagoParcialTarget(null);
      loadData();
    } catch (err) {
      toast.error(err.message || 'Error de conexión');
    } finally {
      setGuardandoPagoParcial(false);
    }
  };

  // El comprobante que hay que enseñar: el del pago (aprobado, rechazado o en
  // revisión) y, si no, el del abono, que vive dentro del plazo.
  const comprobanteDe = (reg) => {
    if (reg.payment_receipt?.image_path) return { ...reg.payment_receipt, de: 'pago' };
    if (reg.plazo_pago?.comprobante?.image_path) return { ...reg.plazo_pago.comprobante, de: 'abono' };
    return null;
  };
  // Todos los comprobantes del inscrito, no solo el que referencia el
  // registro: uno rechazado y vuelto a subir, o el pago final de quien antes
  // abonó, desplazan al anterior. Se piden al desplegar la fila.
  const [comprobantes, setComprobantes] = useState({}); // email -> lista | 'cargando' | 'error'
  useEffect(() => {
    if (!expandedRow || comprobantes[expandedRow] || !raceCode) return;
    const email = expandedRow;
    setComprobantes((c) => ({ ...c, [email]: 'cargando' }));
    adminFetch(
      `${API_URL}/api/registration/admin/comprobantes/${encodeURIComponent(email)}?race_code=${raceCode}`
    )
      .then((res) => (res.ok ? res.json() : Promise.reject(new Error('No se pudieron cargar los comprobantes'))))
      .then((data) => setComprobantes((c) => ({ ...c, [email]: data.comprobantes || [] })))
      .catch(() => setComprobantes((c) => ({ ...c, [email]: 'error' })));
  }, [expandedRow, raceCode, comprobantes]);
  useEffect(() => { setComprobantes({}); }, [registrations]);

  const estadoDeLaLista = {
    en_revision: { label: 'En revisión', className: 'bg-yellow-500' },
    aprobado: { label: 'Aprobado', className: 'bg-green-500' },
    rechazado: { label: 'Rechazado', className: 'bg-red-500' },
    abono_aprobado: { label: 'Abono aprobado', className: 'bg-amber-500' },
    abono_en_revision: { label: 'Abono en revisión', className: 'bg-yellow-500' },
    abono_rechazado: { label: 'Abono rechazado', className: 'bg-red-500' },
    aprobado_corregido_a_abono: { label: 'Aprobado · corregido a abono', className: 'bg-amber-500' },
    reemplazado: { label: 'Reemplazado', className: 'bg-gray-400' },
  };
  const estadoComprobante = {
    approved: { label: 'Aprobado', className: 'bg-green-500' },
    rejected: { label: 'Rechazado', className: 'bg-red-500' },
    pending_review: { label: 'En revisión', className: 'bg-yellow-500' },
  };

  const abrirCortesia = (reg) => {
    setCortesiaTarget(reg);
    setCortesiaMotivo(reg.cortesia_motivo || '');
  };

  const marcarCortesia = async () => {
    if (!cortesiaMotivo.trim()) {
      toast.error('Escribe por qué se bonificó la inscripción');
      return;
    }
    setGuardandoCortesia(true);
    try {
      const response = await adminFetch(
        `${API_URL}/api/registration/admin/cortesia/${encodeURIComponent(cortesiaTarget.email)}?race_code=${raceCode}`,
        {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ motivo: cortesiaMotivo.trim() })
        }
      );
      const data = await response.json().catch(() => ({}));
      if (response.ok) {
        toast.success(
          data.correo_enviado
            ? 'Inscripción marcada sin costo y correo de bienvenida enviado'
            : 'Inscripción marcada sin costo, pero el correo no salió. Revisa el envío.'
        );
        setCortesiaTarget(null);
        loadData();
      } else {
        toast.error(data.detail || 'Error al marcar la cortesía');
      }
    } catch (error) {
      console.error('Error marcando cortesía:', error);
      toast.error('Error de conexión');
    } finally {
      setGuardandoCortesia(false);
    }
  };

  const quitarCortesia = async () => {
    setGuardandoCortesia(true);
    try {
      const response = await adminFetch(
        `${API_URL}/api/registration/admin/cortesia/${encodeURIComponent(cortesiaTarget.email)}?race_code=${raceCode}`,
        { method: 'DELETE' }
      );
      const data = await response.json().catch(() => ({}));
      if (response.ok) {
        toast.success('Se quitó la cortesía. El pago vuelve a quedar pendiente.');
        setCortesiaTarget(null);
        loadData();
      } else {
        toast.error(data.detail || 'Error al quitar la cortesía');
      }
    } catch (error) {
      console.error('Error quitando cortesía:', error);
      toast.error('Error de conexión');
    } finally {
      setGuardandoCortesia(false);
    }
  };

  /* --------- Compromiso de pago (no ha pagado, pero va a ir) --------- */

  // La organización le toma la palabra a quien no ha podido pagar pero va a
  // ir: el cupo queda asegurado como con un abono, sin que entre dinero. El
  // pago sigue pendiente con el saldo entero; cuando paga, el compromiso
  // queda de historia en la ficha.
  const [compromisoTarget, setCompromisoTarget] = useState(null); // registro completo
  const [compromisoForm, setCompromisoForm] = useState({ nota: '', fecha: '' });
  const [guardandoCompromiso, setGuardandoCompromiso] = useState(false);

  const abrirCompromiso = (reg) => {
    setCompromisoTarget(reg);
    setCompromisoForm({
      nota: reg.compromiso_pago?.nota || '',
      fecha: reg.compromiso_pago?.fecha || ''
    });
  };

  const marcarCompromiso = async () => {
    setGuardandoCompromiso(true);
    try {
      const response = await adminFetch(
        `${API_URL}/api/registration/admin/compromiso/${encodeURIComponent(compromisoTarget.email)}?race_code=${raceCode}`,
        {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ nota: compromisoForm.nota.trim(), fecha: compromisoForm.fecha || null })
        }
      );
      const data = await response.json().catch(() => ({}));
      if (response.ok) {
        toast.success('Compromiso tomado: el cupo queda asegurado');
        setCompromisoTarget(null);
        loadData();
      } else {
        toast.error(data.detail || 'Error al tomar el compromiso');
      }
    } catch (error) {
      console.error('Error tomando el compromiso:', error);
      toast.error('Error de conexión');
    } finally {
      setGuardandoCompromiso(false);
    }
  };

  const quitarCompromiso = async () => {
    setGuardandoCompromiso(true);
    try {
      const response = await adminFetch(
        `${API_URL}/api/registration/admin/compromiso/${encodeURIComponent(compromisoTarget.email)}?race_code=${raceCode}`,
        { method: 'DELETE' }
      );
      const data = await response.json().catch(() => ({}));
      if (response.ok) {
        toast.success('Se retiró el compromiso. El cupo vuelve a depender del pago.');
        setCompromisoTarget(null);
        loadData();
      } else {
        toast.error(data.detail || 'Error al retirar el compromiso');
      }
    } catch (error) {
      console.error('Error retirando el compromiso:', error);
      toast.error('Error de conexión');
    } finally {
      setGuardandoCompromiso(false);
    }
  };

  // La baja de quien no formalizó el pago. No borra la inscripción: la marca
  // (`services/bajas.py`) y le manda el correo con el enlace para pedir volver.
  // `bajaTarget` es un registro (baja suelta) o 'bloque' (todos los candidatos).
  const [bajaTarget, setBajaTarget] = useState(null);
  const [candidatosBaja, setCandidatosBaja] = useState([]);
  const [bajaForm, setBajaForm] = useState({ motivo: '', avisar: true });
  const [guardandoBaja, setGuardandoBaja] = useState(false);

  const abrirBaja = (reg) => {
    setBajaTarget(reg);
    setBajaForm({ motivo: '', avisar: true });
  };

  const abrirBajaEnBloque = async () => {
    setGuardandoBaja(true);
    try {
      const res = await adminFetch(`${API_URL}/api/registration/admin/bajas/candidatos?race_code=${raceCode}`);
      const data = await res.json().catch(() => ({}));
      if (!res.ok) throw new Error(data.detail || 'No se pudo cargar la lista');
      setCandidatosBaja(data.candidatos || []);
      setBajaForm({ motivo: '', avisar: true });
      setBajaTarget('bloque');
    } catch (error) {
      toast.error(error.message || 'Error de conexión');
    } finally {
      setGuardandoBaja(false);
    }
  };

  const confirmarBaja = async () => {
    setGuardandoBaja(true);
    try {
      const url = bajaTarget === 'bloque'
        ? `${API_URL}/api/registration/admin/bajas/en-bloque?race_code=${raceCode}`
        : `${API_URL}/api/registration/admin/baja/${encodeURIComponent(bajaTarget.email)}?race_code=${raceCode}`;
      const response = await adminFetch(url, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ motivo: bajaForm.motivo.trim(), avisar: bajaForm.avisar }),
      });
      const data = await response.json().catch(() => ({}));
      if (response.ok) {
        toast.success(
          bajaTarget === 'bloque'
            ? `${data.dados_de_baja} inscripciones dadas de baja · ${data.correos_enviados} correos enviados`
            : data.message
        );
        setBajaTarget(null);
        loadData();
      } else {
        toast.error(data.detail || 'Error al dar de baja');
      }
    } catch (error) {
      console.error('Error dando de baja:', error);
      toast.error('Error de conexión');
    } finally {
      setGuardandoBaja(false);
    }
  };

  // Devolver una baja a como estaba, sin compromiso: el cupo vuelve a
  // depender del pago.
  const reactivarInscripcion = async (reg) => {
    if (!window.confirm(`¿Reactivar la inscripción de ${reg.nombre} ${reg.apellidos}? Vuelve a como estaba antes de la baja, sin compromiso de pago.`)) return;
    try {
      const response = await adminFetch(
        `${API_URL}/api/registration/admin/baja/${encodeURIComponent(reg.email)}?race_code=${raceCode}`,
        { method: 'DELETE' }
      );
      const data = await response.json().catch(() => ({}));
      if (!response.ok) throw new Error(data.detail || 'No se pudo reactivar');
      toast.success(data.message);
      loadData();
    } catch (error) {
      toast.error(error.message || 'Error de conexión');
    }
  };

  // La solicitud de volver del atleta. Aprobarla reactiva la inscripción con
  // el compromiso de pago tomado (asegura cupo: no se aprueba por encima del
  // límite); rechazarla deja la baja y se lo dice.
  const revisarSolicitudDeVolver = async (email, aprobado) => {
    let motivo = '';
    if (!aprobado) {
      motivo = window.prompt('¿Por qué no se aprueba? (se lo decimos al atleta)') || '';
      if (!motivo.trim()) return;
    }
    try {
      const res = await adminFetch(
        `${API_URL}/api/registration/admin/baja/${encodeURIComponent(email)}/solicitud`
        + `?race_code=${raceCode}&aprobado=${aprobado}`
        + (motivo ? `&motivo=${encodeURIComponent(motivo)}` : ''),
        { method: 'PUT' }
      );
      const data = await res.json().catch(() => ({}));
      if (!res.ok) throw new Error(data.detail || 'No se pudo revisar la solicitud');
      toast.success(aprobado ? 'Inscripción reactivada con el compromiso de pago' : 'Solicitud rechazada');
      loadData();
    } catch (err) {
      toast.error(err.message || 'Error de conexión');
    }
  };

  const solicitudesDeVolver = useMemo(
    () => registrations.filter((reg) => reg.status === 'baja' && reg.baja?.solicitud?.estado === 'pendiente'),
    [registrations]
  );

  // A quien le tocaría la baja hoy: lo mismo que el filtro «Cupo por
  // confirmar» de Enviar Correos. Solo para enseñar la cuenta en el botón;
  // la lista de verdad la da el backend al abrir el modal.
  const sinPagoNiAcuerdo = useMemo(
    () => registrations.filter((reg) =>
      !['baja', 'cancelled'].includes(reg.status)
      && reg.estado_pago === 'pendiente'
      && reg.payment_receipt?.status !== 'pending_review'
      && reg.plazo_pago?.estado !== 'pendiente'
    ).length,
    [registrations]
  );

  const assignNextBib = () => {
    setEditForm(prev => ({ ...prev, bib: nextBib }));
  };

  // Deja el teléfono solo con dígitos y le antepone el código 1 a los números dominicanos
  const normalizePhone = (value) => {
    const digits = String(value ?? '').replace(/\D/g, '');
    if (!digits) return '';
    if (/^(809|829|849)/.test(digits)) return `1${digits}`;
    return digits;
  };

  // Los QR de todos los dorsales, en un zip.
  //
  // Este boton no funcionaba: pedia /download-all-qr/<codigo> cuando el
  // endpoint espera ?race_code=, y ademas window.open abre una pestana sin la
  // cabecera del token, asi que el endpoint la rechazaba. 404 primero, 401
  // despues. Ahora se pide con el token y se descarga el zip que devuelve.
  const descargarQRs = async () => {
    setDescargandoQRs(true);
    try {
      const res = await adminFetch(
        `${API_URL}/api/qr-scan/download-all-qr?race_code=${raceCode}`
      );
      if (!res.ok) {
        const detalle = await res.json().catch(() => ({}));
        throw new Error(detalle.detail || 'No se pudieron generar los QR');
      }

      const blob = await res.blob();
      const url = window.URL.createObjectURL(blob);
      const enlace = document.createElement('a');
      enlace.href = url;
      enlace.download = `qr_${raceCode}.zip`;
      document.body.appendChild(enlace);
      enlace.click();
      window.URL.revokeObjectURL(url);
      enlace.remove();
      toast.success(`QR de ${athletesWithBibCount} corredores descargados`);
    } catch (error) {
      toast.error(error.message);
    } finally {
      setDescargandoQRs(false);
    }
  };

  const exportToCSV = () => {
    if (filteredRegistrations.length === 0) {
      toast.error('No hay registros para exportar');
      return;
    }

    const headers = [
      'BIB', 'Nombre', 'Apellidos', 'Email', 'Teléfono', 'Nacionalidad', 
      'Ciudad', 'Fecha Nacimiento', 'Sexo', 'Talla', 'Personalización',
      'Tipo Sangre', 'Estado', 'Pago', 'Abonado', 'Saldo Pendiente', 'Salda el',
      'Sin Costo', 'Motivo Sin Costo', 'Compromiso de Pago', 'Compromiso Nota',
      'Compromiso Fecha', 'Fecha Registro'
    ];

    const rows = filteredRegistrations.map(reg => [
      reg.bib || '',
      reg.nombre,
      reg.apellidos,
      reg.email,
      normalizePhone(reg.telefono),
      reg.nacionalidad,
      reg.ciudad_residencia,
      reg.fecha_nacimiento,
      reg.sexo,
      reg.talla_camiseta,
      reg.personalizacion_camiseta,
      reg.tipo_sangre,
      reg.status,
      reg.estado_pago || reg.payment_status,
      reg.estado_pago === 'abono' ? Number(reg.plazo_pago?.monto_abonado || 0) : '',
      reg.saldo_pendiente ?? '',
      reg.estado_pago === 'abono' ? (reg.plazo_pago?.fecha_propuesta || '') : '',
      reg.inscripcion_cortesia ? 'Sí' : '',
      // Las comas parten la fila del CSV: el motivo es texto libre
      (reg.cortesia_motivo || '').replace(/,/g, ';'),
      reg.compromiso_pago ? 'Sí' : '',
      (reg.compromiso_pago?.nota || '').replace(/,/g, ';'),
      reg.compromiso_pago?.fecha || '',
      reg.created_at
    ]);

    const csvContent = '\uFEFF' + [headers, ...rows].map(row => row.join(',')).join('\n');
    const blob = new Blob([csvContent], { type: 'text/csv;charset=utf-8;' });
    const link = document.createElement('a');
    link.href = URL.createObjectURL(blob);
    link.download = `pre-registros-${raceCode}-${new Date().toISOString().split('T')[0]}.csv`;
    link.click();
    toast.success('CSV exportado');
  };

  const getStatusBadge = (status) => {
    const statusConfig = {
      pre_registered: { label: 'Pre-Registrado', variant: 'outline', className: 'border-blue-500 text-blue-600' },
      registered: { label: 'Registrado', variant: 'outline', className: 'border-green-500 text-green-600' },
      confirmed: { label: 'Confirmado', variant: 'default', className: 'bg-green-500' },
      active: { label: 'Activo', variant: 'default', className: 'bg-emerald-500' },
      waitlist: { label: 'Lista de Espera', variant: 'outline', className: 'border-amber-500 text-amber-600' },
      baja: { label: 'Dado de baja', variant: 'outline', className: 'border-gray-400 text-gray-500 line-through decoration-gray-400' },
      retired: { label: 'Retirado', variant: 'outline', className: 'border-red-500 text-red-600' },
      dns: { label: 'DNS', variant: 'outline', className: 'border-gray-500 text-gray-600' },
      winner: { label: 'Ganador', variant: 'default', className: 'bg-yellow-500' }
    };
    
    const config = statusConfig[status] || statusConfig.pre_registered;
    return <Badge variant={config.variant} className={config.className}>{config.label}</Badge>;
  };

  const getPaymentBadge = (reg) => {
    // La cortesía manda sobre el estado del pago: por dentro cuenta como
    // pagado, pero decir "Pagado" escondería que entró sin costo.
    if (reg.inscripcion_cortesia) {
      return (
        <Badge className="bg-indigo-500" title={reg.cortesia_motivo || ''}>
          <Ticket className="w-3 h-3 mr-1" />Sin costo
        </Badge>
      );
    }
    if (reg.payment_status === 'paid') {
      return <Badge className="bg-green-500"><CheckCircle className="w-3 h-3 mr-1" />Pagado</Badge>;
    }
    // Abonó una parte con plazo aprobado: el cupo está reservado y lo que
    // falta no es el costo entero. Decir "Pendiente" lo escondía.
    if (reg.estado_pago === 'abono') {
      return (
        <Badge className="bg-amber-500" title={`Salda el ${reg.plazo_pago?.fecha_propuesta || ''}`}>
          <Wallet className="w-3 h-3 mr-1" />Abono
        </Badge>
      );
    }
    // Dio su palabra de ir y de pagar, y la organización se la tomó: el cupo
    // está asegurado sin que haya entrado dinero. Decir "Pendiente" lo
    // dejaría igual que a quien no ha dicho nada.
    if (reg.estado_pago === 'compromiso') {
      return (
        <Badge className="bg-sky-700" title={textoDelCompromiso(reg.compromiso_pago)}>
          <Handshake className="w-3 h-3 mr-1" />Compromiso
        </Badge>
      );
    }
    return <Badge variant="outline" className="border-yellow-500 text-yellow-600"><AlertCircle className="w-3 h-3 mr-1" />Pendiente</Badge>;
  };

  // Lo que le falta por pagar, debajo del estado. Solo cuando debe algo.
  const getSaldo = (reg) => {
    if (!(Number(reg.saldo_pendiente) > 0)) return null;
    const abono = reg.estado_pago === 'abono';
    return (
      <p className={`text-xs mt-1 ${abono ? 'text-amber-700 font-medium' : 'text-muted-foreground'}`}>
        Saldo RD$ {Number(reg.saldo_pendiente).toLocaleString('es-DO')}
      </p>
    );
  };

  if (loading) {
    return (
      <div className="flex items-center justify-center py-12">
        <div className="animate-spin rounded-full h-8 w-8 border-b-2 border-primary"></div>
      </div>
    );
  }

  return (
    <div className="space-y-6">
      {/* Header */}
      <div className="flex flex-col md:flex-row justify-between items-start md:items-center gap-4">
        <div>
          <h2 className="text-2xl font-bold">Gestión de Atletas</h2>
          <p className="text-muted-foreground">
            Inscripciones, pagos, dorsales y camisetas de {raceName}
          </p>
        </div>
        {/* Vale para cualquier carrera: los seleccionados del campeonato son
            inscripciones como las demás, así que esta pantalla los gestiona
            igual (dorsales, tallas, QR) sin duplicar nada. */}
        <RaceSelector />
      </div>

      {/* Stats Cards */}
      {stats && (
        <div className="grid grid-cols-2 md:grid-cols-5 gap-4">
          <Card>
            <CardContent className="pt-4">
              <div className="flex items-center gap-2">
                <Users className="w-5 h-5 text-primary" />
                <div>
                  <p className="text-2xl font-bold">{stats.total}</p>
                  <p className="text-xs text-muted-foreground">Total</p>
                </div>
              </div>
            </CardContent>
          </Card>
          <Card>
            <CardContent className="pt-4">
              <div className="flex items-center gap-2">
                <UserCheck className="w-5 h-5 text-blue-500" />
                <div>
                  <p className="text-2xl font-bold">{stats.masculino}</p>
                  <p className="text-xs text-muted-foreground">Masculino</p>
                </div>
              </div>
            </CardContent>
          </Card>
          <Card>
            <CardContent className="pt-4">
              <div className="flex items-center gap-2">
                <UserX className="w-5 h-5 text-pink-500" />
                <div>
                  <p className="text-2xl font-bold">{stats.femenino}</p>
                  <p className="text-xs text-muted-foreground">Femenino</p>
                </div>
              </div>
            </CardContent>
          </Card>
          <Card>
            <CardContent className="pt-4">
              <div className="flex items-center gap-2">
                <CheckCircle className="w-5 h-5 text-green-500" />
                <div>
                  <p className="text-2xl font-bold">{stats.paid}</p>
                  <p className="text-xs text-muted-foreground">Pagados</p>
                </div>
              </div>
            </CardContent>
          </Card>
          {/* Los cupos se aseguran pagando: asegurado es pagado, cortesía o
              abono aprobado. El resto está inscrito pero no ocupa cupo. */}
          {stats.cupos && (
            <Card data-testid="stat-cupos">
              <CardContent className="pt-4">
                <div className="flex items-center gap-2">
                  <CheckCircle className="w-5 h-5 text-emerald-600" />
                  <div>
                    <p className="text-2xl font-bold">{stats.cupos.asegurados}<span className="text-sm font-normal text-muted-foreground"> / {stats.cupos.limite}</span></p>
                    <p className="text-xs text-muted-foreground">Cupos asegurados</p>
                    <p className="text-[11px] text-muted-foreground">
                      {stats.cupos.en_revision} en revisión · {stats.cupos.por_confirmar} por confirmar
                      {stats.cupos.con_compromiso > 0 && ` · ${stats.cupos.con_compromiso} con compromiso`}
                    </p>
                  </div>
                </div>
              </CardContent>
            </Card>
          )}
          <Card>
            <CardContent className="pt-4">
              <div className="flex items-center gap-2">
                <Hash className="w-5 h-5 text-orange-500" />
                <div>
                  <p className="text-2xl font-bold">{nextBib}</p>
                  <p className="text-xs text-muted-foreground">Próximo BIB</p>
                </div>
              </div>
            </CardContent>
          </Card>
        </div>
      )}

      {/* Payment Reminder & Pending Receipts Section */}
      <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
        {/* Payment Reminder Card */}
        <Card className="border-orange-200 bg-orange-50">
          <CardHeader className="pb-2">
            <CardTitle className="text-sm flex items-center gap-2 text-orange-800">
              <CreditCard className="w-4 h-4" />
              Recordatorio de Pago
            </CardTitle>
            <CardDescription className="text-orange-600">
              Envía un correo a los atletas activos con pago pendiente
            </CardDescription>
          </CardHeader>
          <CardContent>
            <div className="flex items-center justify-between">
              <div>
                <p className="text-2xl font-bold text-orange-800">{activeAthletesCount}</p>
                <p className="text-xs text-orange-600">Atletas con pago pendiente</p>
              </div>
              <Button
                variant="outline"
                className="border-orange-400 text-orange-700 hover:bg-orange-100"
                onClick={handleSendPaymentReminder}
                disabled={sendingReminder || activeAthletesCount === 0}
                data-testid="send-payment-reminder-btn"
              >
                {sendingReminder ? (
                  <><Loader2 className="w-4 h-4 mr-2 animate-spin" /> Enviando...</>
                ) : (
                  <><Send className="w-4 h-4 mr-2" /> Enviar Recordatorio</>
                )}
              </Button>
            </div>
          </CardContent>
        </Card>

        {/* Pending Receipts Card */}
        <Card className="border-blue-200 bg-blue-50">
          <CardHeader className="pb-2">
            <CardTitle className="text-sm flex items-center gap-2 text-blue-800">
              <FileImage className="w-4 h-4" />
              Comprobantes Pendientes
            </CardTitle>
            <CardDescription className="text-blue-600">
              Comprobantes de pago esperando revisión
            </CardDescription>
          </CardHeader>
          <CardContent>
            <div className="flex items-center justify-between">
              <div>
                <p className="text-2xl font-bold text-blue-800">{pendingReceipts.length}</p>
                <p className="text-xs text-blue-600">Por revisar</p>
              </div>
              {pendingReceipts.length > 0 && (
                <Badge className="bg-blue-500">{pendingReceipts.length} nuevo(s)</Badge>
              )}
            </div>
          </CardContent>
        </Card>
      </div>

      {/* Solicitudes para volver tras la baja */}
      {solicitudesDeVolver.length > 0 && (
        <Card className="border-gray-300">
          <CardHeader className="pb-2">
            <CardTitle className="text-lg flex items-center gap-2">
              <RotateCcw className="w-5 h-5 text-gray-600" />
              Solicitudes para volver ({solicitudesDeVolver.length})
            </CardTitle>
            <CardDescription>
              Dados de baja por falta de pago que confirman que van y proponen fecha de pago.
              Aprobar reactiva la inscripción con el compromiso de pago tomado.
            </CardDescription>
          </CardHeader>
          <CardContent>
            <div className="space-y-4">
              {solicitudesDeVolver.map((reg) => (
                <div key={reg.email} className="border rounded-lg p-4 bg-white" data-testid={`solicitud-volver-${reg.email}`}>
                  <div className="flex flex-col md:flex-row md:items-center justify-between gap-4">
                    <div className="flex-1">
                      <p className="font-semibold">
                        {reg.nombre} {reg.apellidos}
                        {reg.bib && <span className="ml-2 text-muted-foreground">#{reg.bib}</span>}
                      </p>
                      <p className="text-sm text-muted-foreground">{reg.email}</p>
                      <div className="flex flex-wrap gap-2 mt-2 text-sm">
                        <Badge className="bg-sky-700">
                          <Handshake className="w-3 h-3 mr-1" />
                          Paga el {reg.baja.solicitud.fecha_pago
                            ? new Date(`${reg.baja.solicitud.fecha_pago}T12:00:00`).toLocaleDateString('es-DO')
                            : '—'}
                        </Badge>
                        {reg.baja.solicitud.solicitada_at && (
                          <Badge variant="outline">
                            Pedido el {new Date(reg.baja.solicitud.solicitada_at).toLocaleDateString('es-DO')}
                          </Badge>
                        )}
                      </div>
                      {reg.baja.solicitud.mensaje && (
                        <p className="text-sm text-muted-foreground mt-2 italic">«{reg.baja.solicitud.mensaje}»</p>
                      )}
                    </div>
                    <div className="flex gap-2">
                      <Button
                        size="sm"
                        className="bg-green-500 hover:bg-green-600"
                        onClick={() => revisarSolicitudDeVolver(reg.email, true)}
                      >
                        <CheckCircle className="w-4 h-4 mr-1" />
                        Aprobar
                      </Button>
                      <Button
                        size="sm"
                        variant="outline"
                        className="border-red-300 text-red-600 hover:bg-red-50"
                        onClick={() => revisarSolicitudDeVolver(reg.email, false)}
                      >
                        <X className="w-4 h-4 mr-1" />
                        Rechazar
                      </Button>
                    </div>
                  </div>
                </div>
              ))}
            </div>
          </CardContent>
        </Card>
      )}

      {/* Solicitudes de plazo */}
      {plazos.length > 0 && (
        <Card className="border-amber-200">
          <CardHeader className="pb-2">
            <CardTitle className="text-lg flex items-center gap-2">
              <Calendar className="w-5 h-5 text-amber-500" />
              Solicitudes de plazo ({plazos.length})
            </CardTitle>
            <CardDescription>
              Abonaron una parte y proponen fecha para saldar. El cupo queda
              reservado al aprobar.
            </CardDescription>
          </CardHeader>
          <CardContent>
            <div className="space-y-4">
              {plazos.map((reg) => (
                <div key={reg.email} className="border rounded-lg p-4 bg-white">
                  <div className="flex flex-col md:flex-row md:items-center justify-between gap-4">
                    <div className="flex-1">
                      <p className="font-semibold">
                        {reg.nombre} {reg.apellidos}
                        {reg.bib && <span className="ml-2 text-muted-foreground">#{reg.bib}</span>}
                      </p>
                      <p className="text-sm text-muted-foreground">{reg.email}</p>
                      <div className="flex flex-wrap gap-2 mt-2 text-sm">
                        <Badge variant="outline">
                          Abonó RD$ {Number(reg.plazo_pago?.monto_abonado || 0).toLocaleString('es-DO')}
                        </Badge>
                        <Badge variant="outline">
                          Queda RD$ {Number(reg.restante || 0).toLocaleString('es-DO')}
                        </Badge>
                        <Badge className="bg-amber-500">
                          Salda el {reg.plazo_pago?.fecha_propuesta}
                        </Badge>
                        {reg.plazo_pago?.comprobante?.bank_origin && (
                          <Badge variant="outline">{reg.plazo_pago.comprobante.bank_origin}</Badge>
                        )}
                      </div>
                    </div>
                    <div className="flex flex-col gap-2">
                      {reg.plazo_pago?.comprobante?.image_path && (
                        <a
                          href={`${API_URL}${reg.plazo_pago.comprobante.image_path}`}
                          target="_blank"
                          rel="noopener noreferrer"
                          className="text-sm text-blue-600 hover:underline flex items-center gap-1"
                        >
                          <FileImage className="w-4 h-4" />
                          Ver comprobante del abono
                        </a>
                      )}
                      <div className="flex gap-2">
                        <Button
                          size="sm"
                          className="bg-green-500 hover:bg-green-600"
                          onClick={() => handleRevisarPlazo(reg.email, true)}
                        >
                          <CheckCircle className="w-4 h-4 mr-1" />
                          Aprobar
                        </Button>
                        <Button
                          size="sm"
                          variant="outline"
                          className="border-red-300 text-red-600 hover:bg-red-50"
                          onClick={() => handleRevisarPlazo(reg.email, false)}
                        >
                          <X className="w-4 h-4 mr-1" />
                          Rechazar
                        </Button>
                      </div>
                    </div>
                  </div>
                </div>
              ))}
            </div>
          </CardContent>
        </Card>
      )}

      {/* Pending Receipts List */}
      {pendingReceipts.length > 0 && (
        <Card>
          <CardHeader className="pb-2">
            <CardTitle className="text-lg flex items-center gap-2">
              <FileImage className="w-5 h-5 text-blue-500" />
              Comprobantes de Pago Pendientes ({pendingReceipts.length})
            </CardTitle>
          </CardHeader>
          <CardContent>
            <div className="space-y-4">
              {pendingReceipts.map((reg) => (
                <div key={reg.email} className="border rounded-lg p-4 bg-white">
                  <div className="flex flex-col md:flex-row md:items-center justify-between gap-4">
                    <div className="flex-1">
                      <p className="font-semibold">{reg.nombre} {reg.apellidos}</p>
                      <p className="text-sm text-muted-foreground">{reg.email}</p>
                      <div className="flex flex-wrap gap-2 mt-2 text-sm">
                        <Badge variant="outline">
                          <Calendar className="w-3 h-3 mr-1" />
                          {reg.payment_receipt?.payment_date}
                        </Badge>
                        <Badge variant="outline">
                          {reg.payment_receipt?.bank_origin}
                        </Badge>
                        {reg.payment_receipt?.transfer_number && (
                          <Badge variant="outline">
                            Ref: {reg.payment_receipt.transfer_number}
                          </Badge>
                        )}
                        {reg.payment_receipt?.monto_pagado != null && (
                          <Badge variant="outline">
                            Declaró RD$ {Number(reg.payment_receipt.monto_pagado).toLocaleString('es-DO')}
                          </Badge>
                        )}
                        {reg.plazo_pago?.estado === 'aprobado' && (
                          <Badge className="bg-amber-500">
                            Pago final: abonó RD$ {Number(reg.plazo_pago.monto_abonado || 0).toLocaleString('es-DO')}
                          </Badge>
                        )}
                      </div>
                    </div>
                    <div className="flex flex-col gap-2">
                      {reg.payment_receipt?.image_path && (
                        <a
                          href={`${API_URL}${reg.payment_receipt.image_path}`}
                          target="_blank"
                          rel="noopener noreferrer"
                          className="text-sm text-blue-600 hover:underline flex items-center gap-1"
                        >
                          <FileImage className="w-4 h-4" />
                          Ver Comprobante
                        </a>
                      )}
                      <div className="flex flex-wrap gap-2">
                        <Button
                          size="sm"
                          className="bg-green-500 hover:bg-green-600"
                          onClick={() => handleReviewReceipt(reg.email, true)}
                        >
                          <CheckCircle className="w-4 h-4 mr-1" />
                          Aprobar
                        </Button>
                        {reg.plazo_pago?.estado !== 'aprobado' && (
                          <Button
                            size="sm"
                            variant="outline"
                            className="border-amber-300 text-amber-700 hover:bg-amber-50"
                            title="El comprobante es de una parte del pago: pasarlo al plazo para terminar de pagar"
                            onClick={() => handleReciboComoAbono(reg)}
                          >
                            <Wallet className="w-4 h-4 mr-1" />
                            Es un abono
                          </Button>
                        )}
                        <Button
                          size="sm"
                          variant="outline"
                          className="border-red-300 text-red-600 hover:bg-red-50"
                          onClick={() => handleReviewReceipt(reg.email, false)}
                        >
                          <X className="w-4 h-4 mr-1" />
                          Rechazar
                        </Button>
                      </div>
                    </div>
                  </div>
                </div>
              ))}
            </div>
          </CardContent>
        </Card>
      )}

      {/* T-shirt Distribution by Gender */}
      {stats?.talla_distribution && Object.keys(stats.talla_distribution).length > 0 && (
        <Card>
          <CardHeader className="pb-2">
            <CardTitle className="text-sm flex items-center gap-2">
              <Shirt className="w-4 h-4" />
              Distribución de Tallas
            </CardTitle>
          </CardHeader>
          <CardContent className="space-y-4">
            {/* Total Distribution */}
            <div>
              <p className="text-xs text-muted-foreground mb-2 font-medium">Total</p>
              <div className="flex flex-wrap gap-2">
                {['XS', 'S', 'M', 'L', 'XL', 'XXL'].map(size => (
                  <Badge key={size} variant="outline" className="px-3 py-1">
                    {size}: {stats.talla_distribution[size] || 0}
                  </Badge>
                ))}
              </div>
            </div>
            
            {/* Male Distribution */}
            {stats?.talla_distribution_masculino && (
              <div>
                <p className="text-xs text-muted-foreground mb-2 font-medium flex items-center gap-1">
                  <span className="text-blue-500">♂</span> Hombres
                </p>
                <div className="flex flex-wrap gap-2">
                  {['XS', 'S', 'M', 'L', 'XL', 'XXL'].map(size => (
                    <Badge key={`m-${size}`} variant="outline" className="px-3 py-1 border-blue-200 bg-blue-50/50 text-blue-700">
                      {size}: {stats.talla_distribution_masculino[size] || 0}
                    </Badge>
                  ))}
                </div>
              </div>
            )}
            
            {/* Female Distribution */}
            {stats?.talla_distribution_femenino && (
              <div>
                <p className="text-xs text-muted-foreground mb-2 font-medium flex items-center gap-1">
                  <span className="text-pink-500">♀</span> Mujeres
                </p>
                <div className="flex flex-wrap gap-2">
                  {['XS', 'S', 'M', 'L', 'XL', 'XXL'].map(size => (
                    <Badge key={`f-${size}`} variant="outline" className="px-3 py-1 border-pink-200 bg-pink-50/50 text-pink-700">
                      {size}: {stats.talla_distribution_femenino[size] || 0}
                    </Badge>
                  ))}
                </div>
              </div>
            )}
          </CardContent>
        </Card>
      )}

      {/* Filters and Search */}
      <Card>
        <CardHeader className="pb-2">
          <CardTitle className="text-lg flex items-center justify-between">
            <span className="flex items-center gap-2">
              <Users className="w-5 h-5" />
              Atletas ({filteredRegistrations.length})
            </span>
            <div className="flex gap-2">
              <Button 
                variant={sortByExperience ? "default" : "outline"} 
                size="sm" 
                onClick={() => setSortByExperience(!sortByExperience)}
                className={sortByExperience ? "bg-purple-600 hover:bg-purple-700" : ""}
                data-testid="sort-by-experience-btn"
              >
                <Award className="w-4 h-4 mr-2" />
                {sortByExperience ? "Ordenado por Exp." : "Ordenar por Experiencia"}
              </Button>
              <Button 
                variant="outline" 
                size="sm" 
                onClick={handleAutoAssignBibs}
                disabled={autoAssigningBibs || eligibleForBibCount === 0}
                className="border-green-400 text-green-700 hover:bg-green-50"
                data-testid="auto-assign-bibs-btn"
              >
                {autoAssigningBibs ? (
                  <><Loader2 className="w-4 h-4 mr-2 animate-spin" /> Asignando...</>
                ) : (
                  <><Hash className="w-4 h-4 mr-2" /> Asignar BIBs ({eligibleForBibCount})</>
                )}
              </Button>
              <Button 
                variant="outline" 
                size="sm" 
                onClick={handleRemoveAllBibs}
                disabled={removingAllBibs || athletesWithBibCount === 0}
                className="border-red-400 text-red-700 hover:bg-red-50"
                data-testid="remove-all-bibs-btn"
              >
                {removingAllBibs ? (
                  <><Loader2 className="w-4 h-4 mr-2 animate-spin" /> Eliminando...</>
                ) : (
                  <><Trash2 className="w-4 h-4 mr-2" /> Quitar BIBs ({athletesWithBibCount})</>
                )}
              </Button>
              <Button variant="outline" size="sm" onClick={exportToCSV}>
                <Download className="w-4 h-4 mr-2" />
                Exportar CSV
              </Button>
              <Button
                variant="outline"
                size="sm"
                onClick={abrirBajaEnBloque}
                disabled={guardandoBaja || sinPagoNiAcuerdo === 0}
                className="border-gray-400 text-gray-700 hover:bg-gray-50"
                title="Dar de baja a todos los inscritos sin pago, sin abono y sin compromiso, y mandarles el correo con el enlace para volver"
                data-testid="baja-en-bloque-btn"
              >
                <UserX className="w-4 h-4 mr-2" />
                Dar de baja sin pago ({sinPagoNiAcuerdo})
              </Button>
              <Button 
                variant="outline" 
                size="sm" 
                onClick={descargarQRs}
                disabled={descargandoQRs || athletesWithBibCount === 0}
                className="border-blue-400 text-blue-700 hover:bg-blue-50"
                data-testid="download-qr-codes-btn"
              >
                <QrCode className="w-4 h-4 mr-2" />
                {descargandoQRs ? 'Preparando...' : `Descargar QRs (${athletesWithBibCount})`}
              </Button>
            </div>
          </CardTitle>
          {sortByExperience && (
            <CardDescription className="text-purple-600 mt-2">
              <TrendingUp className="w-4 h-4 inline mr-1" />
              Mostrando atletas activos con pago completado ordenados por nivel de experiencia (50% años + 50% distancia máxima)
            </CardDescription>
          )}
        </CardHeader>
        <CardContent>
          <div className="flex flex-col sm:flex-row gap-4 mb-4">
            <div className="relative flex-1">
              <Search className="absolute left-3 top-1/2 transform -translate-y-1/2 w-4 h-4 text-muted-foreground" />
              <Input
                placeholder="Buscar por nombre, email o BIB..."
                value={searchTerm}
                onChange={(e) => setSearchTerm(e.target.value)}
                className="pl-10"
                data-testid="search-registrations"
              />
            </div>
            <select
              value={filterStatus}
              onChange={(e) => setFilterStatus(e.target.value)}
              className="px-3 py-2 border rounded-md bg-background"
              data-testid="filter-status"
            >
              <option value="all">Todos los estados</option>
              <option value="pre_registered">Pre-Registrado</option>
              <option value="registered">Registrado</option>
              <option value="confirmed">Confirmado</option>
              <option value="active">Activo</option>
              <option value="waitlist">Lista de Espera</option>
              <option value="baja">Dado de baja</option>
            </select>
            <select
              value={filterPago}
              onChange={(e) => setFilterPago(e.target.value)}
              className="px-3 py-2 border rounded-md bg-background"
              data-testid="filter-pago"
            >
              <option value="all">Todos los pagos</option>
              <option value="pagado">Pagado</option>
              <option value="abono">Abono (con saldo)</option>
              <option value="compromiso">Compromiso de pago</option>
              <option value="pendiente">Pendiente</option>
              <option value="sin_costo">Sin costo</option>
            </select>
          </div>

          {/* Registrations Table */}
          <div className="overflow-x-auto">
            <table className="w-full text-sm">
              <thead>
                <tr className="border-b">
                  <th className="text-left py-3 px-2">BIB</th>
                  <th className="text-left py-3 px-2">Nombre</th>
                  <th className="text-left py-3 px-2 hidden md:table-cell">Email</th>
                  <th className="text-left py-3 px-2 hidden lg:table-cell">Talla</th>
                  <th className="text-center py-3 px-2 hidden lg:table-cell">Exp.</th>
                  <th className="text-left py-3 px-2">Estado</th>
                  <th className="text-left py-3 px-2">Pago</th>
                  <th className="text-right py-3 px-2">Acciones</th>
                </tr>
              </thead>
              <tbody>
                {filteredRegistrations.map((reg, index) => (
                  <React.Fragment key={reg.email}>
                    <tr className={`border-b hover:bg-muted/50 ${expandedRow === reg.email ? 'bg-muted/30' : ''}`}>
                      <td className="py-3 px-2">
                        {editingEmail === reg.email ? (
                          <div className="flex items-center gap-1">
                            <Input
                              type="number"
                              value={editForm.bib}
                              onChange={(e) => setEditForm(prev => ({ ...prev, bib: e.target.value }))}
                              className="w-16 h-8 text-sm"
                              placeholder="#"
                            />
                            <Button 
                              size="sm" 
                              variant="ghost" 
                              onClick={assignNextBib}
                              title={`Asignar BIB ${nextBib}`}
                              className="h-8 px-2"
                            >
                              <Hash className="w-3 h-3" />
                            </Button>
                          </div>
                        ) : (
                          <div className="flex items-center gap-1">
                            <span className={`font-mono ${reg.bib ? 'text-primary font-bold' : 'text-muted-foreground'}`}>
                              {reg.bib || '—'}
                            </span>
                            {reg.bib && reg.qr_code_url && (
                              <a
                                href={`${API_URL}${reg.qr_code_url}`}
                                target="_blank"
                                rel="noopener noreferrer"
                                className="text-blue-500 hover:text-blue-700"
                                title="Ver código QR"
                              >
                                <QrCode className="w-4 h-4" />
                              </a>
                            )}
                            {reg.bib && (
                              <Button
                                size="sm"
                                variant="ghost"
                                className="h-6 w-6 p-0 text-red-500 hover:text-red-700 hover:bg-red-50"
                                onClick={() => handleRemoveBib(reg.email)}
                                disabled={removingBib === reg.email}
                                title="Eliminar asignación de BIB"
                              >
                                {removingBib === reg.email ? (
                                  <Loader2 className="w-3 h-3 animate-spin" />
                                ) : (
                                  <X className="w-3 h-3" />
                                )}
                              </Button>
                            )}
                          </div>
                        )}
                      </td>
                      <td className="py-3 px-2">
                        {editingEmail === reg.email ? (
                          <div className="flex gap-1">
                            <Input
                              value={editForm.nombre}
                              onChange={(e) => setEditForm(prev => ({ ...prev, nombre: e.target.value }))}
                              className="w-24 h-8 text-sm"
                              placeholder="Nombre"
                            />
                            <Input
                              value={editForm.apellidos}
                              onChange={(e) => setEditForm(prev => ({ ...prev, apellidos: e.target.value }))}
                              className="w-24 h-8 text-sm"
                              placeholder="Apellidos"
                            />
                          </div>
                        ) : (
                          <div>
                            <span className="font-medium">{reg.nombre} {reg.apellidos}</span>
                            <span className="block text-xs text-muted-foreground md:hidden">{reg.email}</span>
                            {sortByExperience && index < 10 && reg.status === 'active' && reg.payment_status === 'paid' && (
                              <Badge variant="outline" className="ml-2 text-xs bg-purple-50 text-purple-700 border-purple-300">
                                #{index + 1}
                              </Badge>
                            )}
                          </div>
                        )}
                      </td>
                      <td className="py-3 px-2 hidden md:table-cell text-muted-foreground">
                        {reg.email}
                      </td>
                      <td className="py-3 px-2 hidden lg:table-cell">
                        {editingEmail === reg.email ? (
                          <select
                            value={editForm.talla_camiseta}
                            onChange={(e) => setEditForm(prev => ({ ...prev, talla_camiseta: e.target.value }))}
                            className="px-2 py-1 border rounded text-sm bg-background"
                          >
                            {['XS', 'S', 'M', 'L', 'XL', 'XXL'].map(size => (
                              <option key={size} value={size}>{size}</option>
                            ))}
                          </select>
                        ) : (
                          <Badge variant="outline">{reg.talla_camiseta}</Badge>
                        )}
                      </td>
                      {/* Experience Score Column */}
                      <td className="py-3 px-2 hidden lg:table-cell text-center">
                        {reg.status === 'active' && reg.payment_status === 'paid' ? (
                          <div className="flex flex-col items-center">
                            <span className="font-bold text-purple-700">
                              {Math.round(reg.experienceScore || calculateExperienceScore(reg))}
                            </span>
                            <span className="text-xs text-muted-foreground">
                              {reg.anos_experiencia || 0}a / {reg.maxima_distancia_km || 0}km
                            </span>
                          </div>
                        ) : (
                          <span className="text-muted-foreground">—</span>
                        )}
                      </td>
                      <td className="py-3 px-2">
                        {editingEmail === reg.email ? (
                          <select
                            value={editForm.status}
                            onChange={(e) => setEditForm(prev => ({ ...prev, status: e.target.value }))}
                            className="px-2 py-1 border rounded text-sm bg-background"
                          >
                            <option value="pre_registered">Pre-Registrado</option>
                            <option value="registered">Registrado</option>
                            <option value="confirmed">Confirmado</option>
                            <option value="active">Activo</option>
                            <option value="waitlist">Lista de Espera</option>
                          </select>
                        ) : (
                          getStatusBadge(reg.status)
                        )}
                      </td>
                      <td className="py-3 px-2">
                        {editingEmail === reg.email ? (
                          <select
                            value={editForm.payment_status}
                            onChange={(e) => setEditForm(prev => ({ ...prev, payment_status: e.target.value }))}
                            className="px-2 py-1 border rounded text-sm bg-background"
                          >
                            <option value="pending">Pendiente</option>
                            <option value="paid">Pagado</option>
                          </select>
                        ) : (
                          <>
                            {getPaymentBadge(reg)}
                            {getSaldo(reg)}
                          </>
                        )}
                      </td>
                      <td className="py-3 px-2 text-right">
                        {editingEmail === reg.email ? (
                          <div className="flex justify-end gap-1">
                            <Button size="sm" onClick={saveChanges} disabled={saving} className="h-8">
                              <Save className="w-3 h-3 mr-1" />
                              {saving ? '...' : 'Guardar'}
                            </Button>
                            <Button size="sm" variant="outline" onClick={cancelEditing} className="h-8">
                              <X className="w-3 h-3" />
                            </Button>
                          </div>
                        ) : (
                          <div className="flex justify-end gap-1">
                            {reg.status === 'waitlist' && (
                              <Button
                                size="sm"
                                variant="ghost"
                                onClick={() => openPromoteDialog(reg.email)}
                                disabled={promotingEmail === reg.email}
                                className="h-8 text-green-600 hover:text-green-700 hover:bg-green-50"
                                title="Promover a inscrito"
                                data-testid={`promote-btn-${reg.email}`}
                              >
                                {promotingEmail === reg.email ? (
                                  <Loader2 className="w-4 h-4 animate-spin" />
                                ) : (
                                  <ArrowUpCircle className="w-4 h-4" />
                                )}
                              </Button>
                            )}
                            {comprobanteDe(reg) && (
                              <Button
                                asChild
                                size="sm"
                                variant="ghost"
                                className="h-8"
                                title={comprobanteDe(reg).de === 'abono' ? 'Ver comprobante del abono' : 'Ver comprobante de pago'}
                              >
                                <a
                                  href={`${API_URL}${comprobanteDe(reg).image_path}`}
                                  target="_blank"
                                  rel="noopener noreferrer"
                                  data-testid={`comprobante-btn-${reg.email}`}
                                >
                                  <FileImage className="w-4 h-4" />
                                </a>
                              </Button>
                            )}
                            {reg.estado_pago === 'pagado' && (
                              <Button
                                size="sm"
                                variant="ghost"
                                onClick={() => abrirPagoParcial(reg)}
                                className="h-8 text-amber-700 hover:text-amber-800 hover:bg-amber-50"
                                title="Corregir: fue un pago parcial"
                                data-testid={`pago-parcial-btn-${reg.email}`}
                              >
                                <Wallet className="w-4 h-4" />
                              </Button>
                            )}
                            {reg.status === 'baja' ? (
                              <Button
                                size="sm"
                                variant="ghost"
                                onClick={() => reactivarInscripcion(reg)}
                                className="h-8 text-gray-600 hover:text-gray-800 hover:bg-gray-100"
                                title="Reactivar la inscripción (vuelve a como estaba, sin compromiso)"
                                data-testid={`reactivar-btn-${reg.email}`}
                              >
                                <RotateCcw className="w-4 h-4" />
                              </Button>
                            ) : reg.estado_pago === 'pendiente' && (
                              <Button
                                size="sm"
                                variant="ghost"
                                onClick={() => abrirBaja(reg)}
                                className="h-8 text-gray-500 hover:text-gray-700 hover:bg-gray-100"
                                title="Dar de baja por falta de pago (no borra la inscripción; le llega el correo para volver)"
                                data-testid={`baja-btn-${reg.email}`}
                              >
                                <UserX className="w-4 h-4" />
                              </Button>
                            )}
                            {reg.status !== 'baja' && (reg.estado_pago === 'pendiente' || reg.estado_pago === 'compromiso') && (
                              <Button
                                size="sm"
                                variant="ghost"
                                onClick={() => abrirCompromiso(reg)}
                                className={`h-8 ${reg.estado_pago === 'compromiso' ? 'text-sky-700 hover:text-sky-800 hover:bg-sky-50' : ''}`}
                                title={reg.estado_pago === 'compromiso' ? 'Compromiso de pago' : 'Tomar compromiso de pago (va a ir, no ha pagado)'}
                                data-testid={`compromiso-btn-${reg.email}`}
                              >
                                <Handshake className="w-4 h-4" />
                              </Button>
                            )}
                            <Button
                              size="sm"
                              variant="ghost"
                              onClick={() => abrirCortesia(reg)}
                              className={`h-8 ${reg.inscripcion_cortesia ? 'text-indigo-600 hover:text-indigo-700 hover:bg-indigo-50' : ''}`}
                              title={reg.inscripcion_cortesia ? 'Inscripción sin costo' : 'Marcar inscripción sin costo'}
                              data-testid={`cortesia-btn-${reg.email}`}
                            >
                              <Ticket className="w-4 h-4" />
                            </Button>
                            <Button
                              size="sm"
                              variant="ghost"
                              onClick={() => setExpandedRow(expandedRow === reg.email ? null : reg.email)}
                              className="h-8"
                            >
                              {expandedRow === reg.email ? <ChevronUp className="w-4 h-4" /> : <ChevronDown className="w-4 h-4" />}
                            </Button>
                            <Button 
                              size="sm" 
                              variant="ghost" 
                              onClick={() => startEditing(reg)}
                              className="h-8"
                              data-testid={`edit-btn-${reg.email}`}
                            >
                              <Edit className="w-4 h-4" />
                            </Button>
                            <Button 
                              size="sm" 
                              variant="ghost" 
                              onClick={() => deleteRegistration(reg.email)}
                              className="h-8 text-red-500 hover:text-red-600 hover:bg-red-50"
                            >
                              <Trash2 className="w-4 h-4" />
                            </Button>
                          </div>
                        )}
                      </td>
                    </tr>
                    
                    {/* Expanded Details Row */}
                    {expandedRow === reg.email && (
                      <tr className="bg-muted/20">
                        <td colSpan={7} className="py-4 px-4">
                          <div className="grid grid-cols-1 md:grid-cols-3 gap-4 text-sm">
                            <div>
                              <h4 className="font-semibold mb-2 flex items-center gap-2">
                                <UserCheck className="w-4 h-4" /> Información Personal
                              </h4>
                              <div className="space-y-1 text-muted-foreground">
                                <p><Mail className="w-3 h-3 inline mr-1" /> {reg.email}</p>
                                <p><Phone className="w-3 h-3 inline mr-1" /> {reg.telefono}</p>
                                <p><Calendar className="w-3 h-3 inline mr-1" /> {reg.fecha_nacimiento}</p>
                                <p><Flag className="w-3 h-3 inline mr-1" /> {reg.nacionalidad}</p>
                                <p><MapPin className="w-3 h-3 inline mr-1" /> {reg.ciudad_residencia}</p>
                              </div>
                            </div>
                            <div>
                              <h4 className="font-semibold mb-2 flex items-center gap-2">
                                <Shirt className="w-4 h-4" /> Carrera
                              </h4>
                              <div className="space-y-1 text-muted-foreground">
                                <p>Personalización: <span className="font-medium text-foreground">{reg.personalizacion_camiseta}</span></p>
                                <p>Talla: {reg.talla_camiseta}</p>
                                <p>Experiencia: {reg.anos_experiencia} años</p>
                                <p>Máx. Distancia: {reg.maxima_distancia_km} km</p>
                                {reg.estado_pago === 'abono' && (
                                  <p className="text-amber-700">
                                    Abonó RD$ {Number(reg.plazo_pago?.monto_abonado || 0).toLocaleString('es-DO')}
                                    {' · '}Saldo RD$ {Number(reg.saldo_pendiente || 0).toLocaleString('es-DO')}
                                    {reg.plazo_pago?.fecha_propuesta && <> · Salda el {reg.plazo_pago.fecha_propuesta}</>}
                                  </p>
                                )}
                              </div>
                            </div>
                            <div>
                              <h4 className="font-semibold mb-2 flex items-center gap-2">
                                <Heart className="w-4 h-4" /> Médico/Emergencia
                              </h4>
                              <div className="space-y-1 text-muted-foreground">
                                <p>Tipo Sangre: {reg.tipo_sangre}</p>
                                <p>Contacto: {reg.contacto_emergencia_nombre}</p>
                                <p>Tel. Emergencia: {reg.contacto_emergencia_telefono}</p>
                                {reg.condicion_medica === 'Sí' && (
                                  <p className="text-yellow-600">⚠️ Condición médica: {reg.condicion_medica_detalle}</p>
                                )}
                                {reg.alergias === 'Sí' && (
                                  <p className="text-yellow-600">⚠️ Alergias: {reg.alergias_detalle}</p>
                                )}
                              </div>
                            </div>
                          </div>
                          {(reg.payment_receipt || reg.plazo_pago?.comprobante || reg.plazo_pago?.estado === 'aprobado' || comprobantes[reg.email]) && (
                            <div className="mt-4 p-3 bg-background rounded border" data-testid={`pago-detalle-${reg.email}`}>
                              <h4 className="font-semibold text-sm mb-2 flex items-center gap-2">
                                <CreditCard className="w-4 h-4" /> Pago
                              </h4>
                              <div className="space-y-2 text-sm text-muted-foreground">
                                {reg.payment_receipt && (
                                  <div className="flex flex-wrap items-center gap-2">
                                    <span className="text-foreground">Comprobante</span>
                                    {estadoComprobante[reg.payment_receipt.status] && (
                                      <Badge className={estadoComprobante[reg.payment_receipt.status].className}>
                                        {estadoComprobante[reg.payment_receipt.status].label}
                                      </Badge>
                                    )}
                                    {reg.payment_receipt.payment_date && (
                                      <Badge variant="outline"><Calendar className="w-3 h-3 mr-1" />{reg.payment_receipt.payment_date}</Badge>
                                    )}
                                    {reg.payment_receipt.bank_origin && <Badge variant="outline">{reg.payment_receipt.bank_origin}</Badge>}
                                    {reg.payment_receipt.transfer_number && (
                                      <Badge variant="outline">Ref: {reg.payment_receipt.transfer_number}</Badge>
                                    )}
                                    {reg.payment_receipt.monto_pagado != null && (
                                      <Badge variant="outline">
                                        Declaró RD$ {Number(reg.payment_receipt.monto_pagado).toLocaleString('es-DO')}
                                      </Badge>
                                    )}
                                    {reg.payment_receipt.reviewed_at && (
                                      <span className="text-xs">
                                        Revisado el {new Date(reg.payment_receipt.reviewed_at).toLocaleDateString('es-DO')}
                                      </span>
                                    )}
                                    {reg.payment_receipt.image_path && (
                                      <a
                                        href={`${API_URL}${reg.payment_receipt.image_path}`}
                                        target="_blank"
                                        rel="noopener noreferrer"
                                        className="text-primary hover:underline flex items-center gap-1"
                                      >
                                        <FileImage className="w-4 h-4" /> Ver comprobante
                                      </a>
                                    )}
                                  </div>
                                )}
                                {reg.plazo_pago?.estado === 'aprobado' && (
                                  <div className="flex flex-wrap items-center gap-2">
                                    <span className="text-foreground">Abono</span>
                                    <Badge className="bg-amber-500">
                                      RD$ {Number(reg.plazo_pago.monto_abonado || 0).toLocaleString('es-DO')}
                                    </Badge>
                                    {reg.plazo_pago.fecha_propuesta && (
                                      <Badge variant="outline">Salda el {reg.plazo_pago.fecha_propuesta}</Badge>
                                    )}
                                    {reg.plazo_pago.comprobante?.payment_date && (
                                      <Badge variant="outline"><Calendar className="w-3 h-3 mr-1" />{reg.plazo_pago.comprobante.payment_date}</Badge>
                                    )}
                                    {reg.plazo_pago.comprobante?.bank_origin && (
                                      <Badge variant="outline">{reg.plazo_pago.comprobante.bank_origin}</Badge>
                                    )}
                                    {reg.plazo_pago.comprobante?.transfer_number && (
                                      <Badge variant="outline">Ref: {reg.plazo_pago.comprobante.transfer_number}</Badge>
                                    )}
                                    {reg.plazo_pago.origen === 'correccion' && (
                                      <span className="text-xs">
                                        Corregido de pago completo por {reg.plazo_pago.corregido_por || 'el panel'}
                                        {reg.plazo_pago.revisado_at
                                          ? ` el ${new Date(reg.plazo_pago.revisado_at).toLocaleDateString('es-DO')}`
                                          : ''}
                                      </span>
                                    )}
                                    {reg.plazo_pago.comprobante?.image_path && (
                                      <a
                                        href={`${API_URL}${reg.plazo_pago.comprobante.image_path}`}
                                        target="_blank"
                                        rel="noopener noreferrer"
                                        className="text-primary hover:underline flex items-center gap-1"
                                      >
                                        <FileImage className="w-4 h-4" /> Ver comprobante del abono
                                      </a>
                                    )}
                                  </div>
                                )}
                                <div className="pt-2 border-t" data-testid={`comprobantes-lista-${reg.email}`}>
                                  <p className="text-foreground mb-1">
                                    Comprobantes subidos
                                    {Array.isArray(comprobantes[reg.email]) && ` (${comprobantes[reg.email].length})`}
                                  </p>
                                  {comprobantes[reg.email] === 'cargando' && <p className="text-xs">Cargando...</p>}
                                  {comprobantes[reg.email] === 'error' && (
                                    <p className="text-xs text-red-600">No se pudieron cargar los comprobantes.</p>
                                  )}
                                  {Array.isArray(comprobantes[reg.email]) && comprobantes[reg.email].length === 0 && (
                                    <p className="text-xs">No ha subido ningún comprobante.</p>
                                  )}
                                  {Array.isArray(comprobantes[reg.email]) && comprobantes[reg.email].map((c, i) => (
                                    <div key={c.image_path} className="flex flex-wrap items-center gap-2 py-1">
                                      <span className="text-xs w-5 text-right">{comprobantes[reg.email].length - i}.</span>
                                      <Badge variant="outline">{c.tipo === 'abono' ? 'Abono' : 'Pago'}</Badge>
                                      {estadoDeLaLista[c.estado] && (
                                        <Badge className={estadoDeLaLista[c.estado].className}>{estadoDeLaLista[c.estado].label}</Badge>
                                      )}
                                      {c.payment_date && <Badge variant="outline"><Calendar className="w-3 h-3 mr-1" />{c.payment_date}</Badge>}
                                      {c.bank_origin && <Badge variant="outline">{c.bank_origin}</Badge>}
                                      {c.transfer_number && <Badge variant="outline">Ref: {c.transfer_number}</Badge>}
                                      {c.monto_pagado != null && (
                                        <Badge variant="outline">Declaró RD$ {Number(c.monto_pagado).toLocaleString('es-DO')}</Badge>
                                      )}
                                      {c.subido_at && (
                                        <span className="text-xs">Subido el {new Date(c.subido_at).toLocaleDateString('es-DO')}</span>
                                      )}
                                      <a
                                        href={`${API_URL}${c.image_path}`}
                                        target="_blank"
                                        rel="noopener noreferrer"
                                        className="text-primary hover:underline flex items-center gap-1"
                                      >
                                        <FileImage className="w-4 h-4" /> Ver
                                      </a>
                                    </div>
                                  ))}
                                </div>
                              </div>
                            </div>
                          )}
                          {reg.inscripcion_cortesia && (
                            <div className="mt-4 p-3 bg-indigo-50 border border-indigo-200 rounded">
                              <h4 className="font-semibold text-sm mb-1 flex items-center gap-2 text-indigo-800">
                                <Ticket className="w-4 h-4" /> Inscripción sin costo
                              </h4>
                              <p className="text-sm text-indigo-900">{reg.cortesia_motivo}</p>
                              <p className="text-xs text-indigo-700 mt-1">
                                Marcada por {reg.cortesia_por || 'el panel'}
                                {reg.cortesia_fecha ? ` · ${new Date(reg.cortesia_fecha).toLocaleDateString('es-DO')}` : ''}
                              </p>
                            </div>
                          )}
                          {reg.baja && (
                            <div className="mt-4 p-3 bg-gray-50 border border-gray-200 rounded" data-testid={`baja-bloque-${reg.email}`}>
                              <h4 className="font-semibold text-sm mb-1 flex items-center gap-2 text-gray-800">
                                <UserX className="w-4 h-4" /> Baja por falta de pago
                                {reg.status !== 'baja' && (
                                  <span className="text-xs font-normal text-gray-600">· reactivada</span>
                                )}
                              </h4>
                              {reg.baja.motivo && <p className="text-sm text-gray-700">{reg.baja.motivo}</p>}
                              <p className="text-xs text-gray-600 mt-1">
                                Dada por {reg.baja.por || 'el panel'}
                                {reg.baja.at ? ` el ${new Date(reg.baja.at).toLocaleDateString('es-DO')}` : ''}
                                {reg.baja.correo_enviado_at ? ' · correo enviado' : ' · sin correo'}
                                {reg.baja.reactivada_at
                                  ? ` · reactivada por ${reg.baja.reactivada_por || 'el panel'} el ${new Date(reg.baja.reactivada_at).toLocaleDateString('es-DO')}`
                                  : ''}
                              </p>
                              {reg.baja.solicitud && (
                                <p className="text-xs text-gray-700 mt-2">
                                  Pidió volver
                                  {reg.baja.solicitud.fecha_pago
                                    ? ` y propuso pagar el ${new Date(`${reg.baja.solicitud.fecha_pago}T12:00:00`).toLocaleDateString('es-DO')}`
                                    : ''}
                                  {' · '}
                                  {reg.baja.solicitud.estado === 'pendiente' ? 'pendiente de revisar'
                                    : reg.baja.solicitud.estado === 'aprobada' ? 'aprobada'
                                    : `no aprobada${reg.baja.solicitud.motivo_rechazo ? `: ${reg.baja.solicitud.motivo_rechazo}` : ''}`}
                                  {reg.baja.solicitud.mensaje ? ` · «${reg.baja.solicitud.mensaje}»` : ''}
                                </p>
                              )}
                            </div>
                          )}
                          {reg.compromiso_pago && (
                            <div className="mt-4 p-3 bg-sky-50 border border-sky-200 rounded" data-testid={`compromiso-bloque-${reg.email}`}>
                              <h4 className="font-semibold text-sm mb-1 flex items-center gap-2 text-sky-800">
                                <Handshake className="w-4 h-4" /> Compromiso de pago
                                {reg.estado_pago !== 'compromiso' && (
                                  <span className="text-xs font-normal text-sky-700">· ya pagó</span>
                                )}
                              </h4>
                              {reg.compromiso_pago.nota && (
                                <p className="text-sm text-sky-900">{reg.compromiso_pago.nota}</p>
                              )}
                              <p className="text-xs text-sky-700 mt-1">
                                {reg.compromiso_pago.fecha
                                  ? `Se comprometió a pagar el ${new Date(`${reg.compromiso_pago.fecha}T12:00:00`).toLocaleDateString('es-DO')} · `
                                  : 'Sin fecha de pago acordada · '}
                                Tomado por {reg.compromiso_pago.por || 'el panel'}
                                {reg.compromiso_pago.at ? ` el ${new Date(reg.compromiso_pago.at).toLocaleDateString('es-DO')}` : ''}
                              </p>
                            </div>
                          )}
                          {reg.motivacion && (
                            <div className="mt-4 p-3 bg-background rounded border">
                              <h4 className="font-semibold text-sm mb-1">Motivación:</h4>
                              <p className="text-sm text-muted-foreground">{reg.motivacion}</p>
                            </div>
                          )}
                        </td>
                      </tr>
                    )}
                  </React.Fragment>
                ))}
              </tbody>
            </table>
            
            {filteredRegistrations.length === 0 && (
              <div className="text-center py-8 text-muted-foreground">
                <Users className="w-12 h-12 mx-auto mb-2 opacity-50" />
                <p>No se encontraron pre-registros</p>
              </div>
            )}
          </div>
        </CardContent>
      </Card>

      {/* Inscripción libre de costo */}
      {cortesiaTarget && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/50 p-4" data-testid="cortesia-modal">
          <div className="bg-white rounded-xl shadow-2xl max-w-lg w-full">
            <div className="px-6 py-4 border-b">
              <h3 className="font-semibold text-lg flex items-center gap-2">
                <Ticket className="w-5 h-5 text-indigo-600" />
                Inscripción sin costo
              </h3>
              <p className="text-sm text-muted-foreground mt-1">
                {cortesiaTarget.nombre} {cortesiaTarget.apellidos} — {cortesiaTarget.email}
              </p>
            </div>
            <div className="px-6 py-4 space-y-3">
              <div className="space-y-1">
                <Label htmlFor="cortesia-motivo" className="text-sm">
                  ¿Por qué se bonificó? *
                </Label>
                <textarea
                  id="cortesia-motivo"
                  value={cortesiaMotivo}
                  onChange={(e) => setCortesiaMotivo(e.target.value)}
                  rows={3}
                  placeholder="Ej: Atleta invitado del Campeonato Mundial / Cupón del patrocinio de Gatorade"
                  className="w-full px-3 py-2 border rounded-md bg-background resize-none text-sm"
                  disabled={!!cortesiaTarget.inscripcion_cortesia}
                  data-testid="cortesia-motivo-input"
                />
                <p className="text-xs text-muted-foreground">
                  Queda solo en el panel: el correo al atleta no menciona ni el costo ni el motivo.
                </p>
              </div>
              {cortesiaTarget.inscripcion_cortesia ? (
                <div className="text-xs text-muted-foreground bg-muted/40 rounded p-3">
                  Ya está marcada por {cortesiaTarget.cortesia_por || 'el panel'}
                  {cortesiaTarget.cortesia_fecha
                    ? ` el ${new Date(cortesiaTarget.cortesia_fecha).toLocaleDateString('es-DO')}`
                    : ''}. Al quitarla, el pago vuelve a quedar pendiente.
                </div>
              ) : (
                <div className="text-xs text-muted-foreground bg-muted/40 rounded p-3">
                  El pago queda confirmado para efectos del cupo y el dorsal, pero no se registra
                  ningún ingreso en finanzas. Se le envía un correo de bienvenida.
                </div>
              )}
            </div>
            <div className="px-6 py-4 border-t flex justify-end gap-2">
              <Button variant="outline" onClick={() => setCortesiaTarget(null)}>Cancelar</Button>
              {cortesiaTarget.inscripcion_cortesia ? (
                <Button
                  variant="outline"
                  className="text-red-600 border-red-300 hover:bg-red-50"
                  onClick={quitarCortesia}
                  disabled={guardandoCortesia}
                  data-testid="cortesia-quitar"
                >
                  {guardandoCortesia ? 'Quitando...' : 'Quitar cortesía'}
                </Button>
              ) : (
                <Button
                  onClick={marcarCortesia}
                  disabled={guardandoCortesia}
                  data-testid="cortesia-confirm"
                >
                  {guardandoCortesia ? 'Guardando...' : 'Marcar y notificar'}
                </Button>
              )}
            </div>
          </div>
        </div>
      )}

      {/* Baja por falta de pago (suelta o en bloque) */}
      {bajaTarget && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/50 p-4" data-testid="baja-modal">
          <div className="bg-white rounded-xl shadow-2xl max-w-lg w-full max-h-[90vh] flex flex-col">
            <div className="px-6 py-4 border-b">
              <h3 className="font-semibold text-lg flex items-center gap-2">
                <UserX className="w-5 h-5 text-gray-700" />
                {bajaTarget === 'bloque' ? 'Dar de baja a los inscritos sin pago' : 'Dar de baja por falta de pago'}
              </h3>
              <p className="text-sm text-muted-foreground mt-1">
                {bajaTarget === 'bloque'
                  ? `${candidatosBaja.length} inscripciones sin pago, sin abono, sin comprobante en revisión y sin compromiso de pago`
                  : `${bajaTarget.nombre} ${bajaTarget.apellidos} — ${bajaTarget.email}`}
              </p>
            </div>
            <div className="px-6 py-4 space-y-3 overflow-y-auto">
              {bajaTarget === 'bloque' && (
                <div className="max-h-48 overflow-y-auto border rounded text-sm divide-y" data-testid="baja-candidatos">
                  {candidatosBaja.length === 0 && (
                    <p className="p-3 text-muted-foreground">Nadie cumple el criterio ahora mismo.</p>
                  )}
                  {candidatosBaja.map((c) => (
                    <div key={c.email} className="px-3 py-1.5 flex justify-between gap-2">
                      <span>{c.nombre} {c.apellidos}{c.status === 'waitlist' ? ' · lista de espera' : ''}</span>
                      <span className="text-muted-foreground truncate">{c.email}</span>
                    </div>
                  ))}
                </div>
              )}
              <div className="space-y-1">
                <Label htmlFor="baja-motivo" className="text-sm">Motivo (solo para el panel, opcional)</Label>
                <Input
                  id="baja-motivo"
                  value={bajaForm.motivo}
                  onChange={(e) => setBajaForm(prev => ({ ...prev, motivo: e.target.value }))}
                  placeholder="Ej: sin pago al 3 de diciembre"
                  data-testid="baja-motivo-input"
                />
              </div>
              <label className="flex items-start gap-2 text-sm cursor-pointer">
                <input
                  type="checkbox"
                  checked={bajaForm.avisar}
                  onChange={(e) => setBajaForm(prev => ({ ...prev, avisar: e.target.checked }))}
                  className="mt-1"
                  data-testid="baja-avisar"
                />
                <span>
                  Mandar el correo «Baja por falta de pago», con el enlace para solicitar volver
                  proponiendo la fecha de pago.
                </span>
              </label>
              <div className="text-xs text-muted-foreground bg-muted/40 rounded p-3">
                La inscripción no se borra: queda marcada como dada de baja y deja de contar para
                el cupo y la lista pública. Si el atleta pide volver, su solicitud aparece arriba
                para aprobarla; también se puede reactivar desde la fila.
              </div>
            </div>
            <div className="px-6 py-4 border-t flex justify-end gap-2">
              <Button variant="outline" onClick={() => setBajaTarget(null)}>Cancelar</Button>
              <Button
                variant="outline"
                className="text-red-600 border-red-300 hover:bg-red-50"
                onClick={confirmarBaja}
                disabled={guardandoBaja || (bajaTarget === 'bloque' && candidatosBaja.length === 0)}
                data-testid="baja-confirm"
              >
                {guardandoBaja ? 'Dando de baja...' : bajaTarget === 'bloque'
                  ? `Dar de baja a ${candidatosBaja.length}`
                  : 'Dar de baja'}
              </Button>
            </div>
          </div>
        </div>
      )}

      {/* Compromiso de pago */}
      {compromisoTarget && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/50 p-4" data-testid="compromiso-modal">
          <div className="bg-white rounded-xl shadow-2xl max-w-lg w-full">
            <div className="px-6 py-4 border-b">
              <h3 className="font-semibold text-lg flex items-center gap-2">
                <Handshake className="w-5 h-5 text-sky-700" />
                Compromiso de pago
              </h3>
              <p className="text-sm text-muted-foreground mt-1">
                {compromisoTarget.nombre} {compromisoTarget.apellidos} — {compromisoTarget.email}
              </p>
            </div>
            <div className="px-6 py-4 space-y-3">
              <div className="space-y-1">
                <Label htmlFor="compromiso-nota" className="text-sm">¿Qué se acordó? (opcional)</Label>
                <textarea
                  id="compromiso-nota"
                  value={compromisoForm.nota}
                  onChange={(e) => setCompromisoForm(prev => ({ ...prev, nota: e.target.value }))}
                  rows={3}
                  placeholder="Ej: Confirmó por WhatsApp que va; paga cuando cobre en diciembre"
                  className="w-full px-3 py-2 border rounded-md bg-background resize-none text-sm"
                  disabled={!!compromisoTarget.compromiso_pago}
                  data-testid="compromiso-nota-input"
                />
              </div>
              <div className="space-y-1">
                <Label htmlFor="compromiso-fecha" className="text-sm">¿Para cuándo se comprometió a pagar? (opcional)</Label>
                <Input
                  id="compromiso-fecha"
                  type="date"
                  value={compromisoForm.fecha}
                  onChange={(e) => setCompromisoForm(prev => ({ ...prev, fecha: e.target.value }))}
                  disabled={!!compromisoTarget.compromiso_pago}
                  data-testid="compromiso-fecha-input"
                />
              </div>
              {compromisoTarget.compromiso_pago ? (
                <div className="text-xs text-muted-foreground bg-muted/40 rounded p-3">
                  Tomado por {compromisoTarget.compromiso_pago.por || 'el panel'}
                  {compromisoTarget.compromiso_pago.at
                    ? ` el ${new Date(compromisoTarget.compromiso_pago.at).toLocaleDateString('es-DO')}`
                    : ''}. Al retirarlo, el cupo vuelve a depender del pago.
                </div>
              ) : (
                <div className="text-xs text-muted-foreground bg-muted/40 rounded p-3">
                  El cupo queda asegurado y el atleta sale en la lista de participantes, pero el pago
                  sigue pendiente con el saldo entero: no se anota ningún ingreso. Se le avisa por la app;
                  no sale ningún correo. Cuando pague, apruébale el comprobante como a cualquier otro.
                </div>
              )}
            </div>
            <div className="px-6 py-4 border-t flex justify-end gap-2">
              <Button variant="outline" onClick={() => setCompromisoTarget(null)}>Cancelar</Button>
              {compromisoTarget.compromiso_pago ? (
                <Button
                  variant="outline"
                  className="text-red-600 border-red-300 hover:bg-red-50"
                  onClick={quitarCompromiso}
                  disabled={guardandoCompromiso}
                  data-testid="compromiso-quitar"
                >
                  {guardandoCompromiso ? 'Retirando...' : 'Retirar compromiso'}
                </Button>
              ) : (
                <Button
                  onClick={marcarCompromiso}
                  disabled={guardandoCompromiso}
                  data-testid="compromiso-confirm"
                >
                  {guardandoCompromiso ? 'Guardando...' : 'Tomar compromiso'}
                </Button>
              )}
            </div>
          </div>
        </div>
      )}

      {/* Corregir un pago completo que fue parcial */}
      {pagoParcialTarget && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/50 p-4" data-testid="pago-parcial-modal">
          <div className="bg-white rounded-xl shadow-2xl max-w-lg w-full">
            <div className="px-6 py-4 border-b">
              <h3 className="font-semibold text-lg flex items-center gap-2">
                <Wallet className="w-5 h-5 text-amber-700" />
                {pagoParcialTarget.modo === 'abono' ? 'Es un abono' : 'Fue un pago parcial'}
              </h3>
              <p className="text-sm text-muted-foreground mt-1">
                {pagoParcialTarget.nombre} {pagoParcialTarget.apellidos} — {pagoParcialTarget.email}
              </p>
            </div>
            <div className="px-6 py-4 space-y-3">
              <div className="space-y-1">
                <Label htmlFor="pago-parcial-monto" className="text-sm">
                  {pagoParcialTarget.modo === 'abono' ? '¿Cuánto abonó? (RD$) *' : '¿Cuánto ha pagado en total? (RD$) *'}
                </Label>
                <Input
                  id="pago-parcial-monto"
                  type="number"
                  min="0"
                  value={pagoParcialForm.monto}
                  onChange={(e) => setPagoParcialForm((f) => ({ ...f, monto: e.target.value }))}
                  placeholder="Lo que dice el comprobante"
                  data-testid="pago-parcial-monto"
                />
                <p className="text-xs text-muted-foreground">
                  {pagoParcialTarget.modo === 'abono'
                    ? 'Lo que dice el comprobante. Mínimo RD$ 1.000 y sin pasar del costo.'
                    : 'Todo lo pagado hasta hoy, no solo el último comprobante. Tiene que quedar algo por pagar.'}
                </p>
              </div>
              <div className="space-y-1">
                <Label htmlFor="pago-parcial-fecha" className="text-sm">¿Hasta cuándo tiene para saldar? (opcional)</Label>
                <Input
                  id="pago-parcial-fecha"
                  type="date"
                  value={pagoParcialForm.fecha}
                  onChange={(e) => setPagoParcialForm((f) => ({ ...f, fecha: e.target.value }))}
                  data-testid="pago-parcial-fecha"
                />
                <p className="text-xs text-muted-foreground">
                  La concede la organización: no tiene tope. Si la dejas vacía, queda por acordar.
                </p>
              </div>
              {pagoParcialTarget.modo !== 'abono' && (
              <label className="flex items-start gap-2 cursor-pointer select-none">
                <input
                  type="checkbox"
                  checked={pagoParcialForm.avisar}
                  onChange={(e) => setPagoParcialForm((f) => ({ ...f, avisar: e.target.checked }))}
                  className="w-4 h-4 mt-0.5"
                  data-testid="pago-parcial-avisar"
                />
                <span className="text-sm">
                  Avisar al atleta por correo
                  <span className="block text-xs text-muted-foreground">
                    Le llega el correo del abono, con lo abonado y lo que le queda por pagar.
                  </span>
                </span>
              </label>
              )}
              <div className="text-xs text-muted-foreground bg-muted/40 rounded p-3">
                {pagoParcialTarget.modo === 'abono' ? (
                  <>El comprobante pasa al plazo y se aprueba de una vez: cupo reservado, el abono anotado como
                  ingreso y el atleta recibe el correo del abono con lo que le queda por pagar.</>
                ) : (
                  <>El pago pasa a <strong>Abono</strong> con el cupo asegurado, el comprobante se guarda con el
                  abono y el atleta podrá subir el pago final desde su perfil. En finanzas se retira el ingreso
                  que anotó el sistema al aprobar y se anota uno solo con lo pagado en total.</>
                )}
              </div>
            </div>
            <div className="px-6 py-4 border-t flex justify-end gap-2">
              <Button variant="outline" onClick={() => setPagoParcialTarget(null)}>Cancelar</Button>
              <Button
                onClick={confirmarPagoParcial}
                disabled={guardandoPagoParcial}
                data-testid="pago-parcial-confirm"
              >
                {guardandoPagoParcial
                  ? 'Guardando...'
                  : pagoParcialTarget.modo === 'abono' ? 'Tomar como abono' : 'Corregir a abono'}
              </Button>
            </div>
          </div>
        </div>
      )}

      {/* Promover desde lista de espera */}
      {promoteTarget && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/50 p-4" data-testid="promote-modal">
          <div className="bg-white rounded-xl shadow-2xl max-w-lg w-full">
            <div className="px-6 py-4 border-b">
              <h3 className="font-semibold text-lg">Promover a inscrito</h3>
              <p className="text-sm text-muted-foreground mt-1">
                Se le enviará un correo de confirmación a <strong>{promoteTarget}</strong>.
              </p>
            </div>
            <div className="px-6 py-4 space-y-3">
              <label className="flex items-start gap-2 cursor-pointer select-none">
                <input
                  type="checkbox"
                  checked={incluirPago}
                  onChange={(e) => setIncluirPago(e.target.checked)}
                  className="w-4 h-4 mt-0.5"
                  data-testid="promote-incluir-pago"
                />
                <span className="text-sm">
                  Incluir la información de pago en el correo
                  <span className="block text-xs text-muted-foreground">
                    Agrega los datos bancarios de la carrera y los pasos para notificar el pago.
                    Úsalo solo si el proceso de cobro ya está abierto.
                  </span>
                </span>
              </label>
              {incluirPago && (
                <div className="space-y-1 pl-6">
                  <Label htmlFor="fecha-limite-pago" className="text-sm">Fecha límite de pago (opcional)</Label>
                  <Input
                    id="fecha-limite-pago"
                    value={fechaLimitePago}
                    onChange={(e) => setFechaLimitePago(e.target.value)}
                    placeholder="Ej: 15 de septiembre"
                    data-testid="promote-fecha-limite"
                  />
                  <p className="text-xs text-muted-foreground">
                    Si la dejas vacía, el correo no muestra una fecha límite.
                  </p>
                </div>
              )}
            </div>
            <div className="px-6 py-4 border-t flex justify-end gap-2">
              <Button variant="outline" onClick={() => setPromoteTarget(null)}>Cancelar</Button>
              <Button onClick={() => promoteWaitlist(promoteTarget)} data-testid="promote-confirm">
                Promover y notificar
              </Button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
