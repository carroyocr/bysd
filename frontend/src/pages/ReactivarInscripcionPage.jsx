import React, { useCallback, useEffect, useState } from 'react';
import { useSearchParams } from 'react-router-dom';
import { Card, CardContent, CardHeader, CardTitle } from '../components/ui/card';
import { Button } from '../components/ui/button';
import { Input } from '../components/ui/input';
import { Label } from '../components/ui/label';
import { Checkbox } from '../components/ui/checkbox';
import {
  AlertCircle, Calendar, CheckCircle, Loader2, RotateCcw, Send,
} from 'lucide-react';
import { toast } from 'sonner';

const API_URL = process.env.REACT_APP_BACKEND_URL;

const fechaLarga = (iso) => {
  if (!iso) return '';
  try {
    return new Date(`${iso}T12:00:00`).toLocaleDateString('es-DO', {
      day: 'numeric', month: 'long', year: 'numeric',
    });
  } catch {
    return iso;
  }
};

/**
 * Volver tras la baja por falta de pago.
 *
 * A quien se dio de baja por no formalizar el pago le llega un correo con
 * este enlace. Aquí propone para cuándo puede pagar y confirma que va a
 * participar; la organización revisa la solicitud y, si la aprueba, la
 * inscripción vuelve a estar activa con el compromiso de pago tomado.
 *
 * Va por token y no por sesión, como el plazo de pago: el enlace sale en un
 * correo a mucha gente y obligar a iniciar sesión es perder a la mitad.
 */
export default function ReactivarInscripcionPage() {
  const [params] = useSearchParams();
  const token = params.get('token');

  const [datos, setDatos] = useState(null);
  const [cargando, setCargando] = useState(true);
  const [error, setError] = useState(null);
  const [enviando, setEnviando] = useState(false);
  const [listo, setListo] = useState(false);

  const [fecha, setFecha] = useState('');
  const [mensaje, setMensaje] = useState('');
  const [confirma, setConfirma] = useState(false);

  const cargar = useCallback(async () => {
    if (!token) {
      setError('Enlace no válido. Usa el que recibiste por correo.');
      setCargando(false);
      return;
    }
    try {
      const res = await fetch(`${API_URL}/api/registration/reactivar/${token}`);
      const cuerpo = await res.json().catch(() => ({}));
      if (!res.ok) throw new Error(cuerpo.detail || 'No encontramos tu inscripción');
      setDatos(cuerpo);
    } catch (err) {
      setError(err.message || 'Error de conexión');
    } finally {
      setCargando(false);
    }
  }, [token]);

  useEffect(() => { cargar(); }, [cargar]);

  const enviar = async (e) => {
    e.preventDefault();
    if (!confirma) {
      toast.error('Confirma que vas a participar');
      return;
    }
    setEnviando(true);
    try {
      const res = await fetch(`${API_URL}/api/registration/reactivar/${token}`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          fecha_pago: fecha,
          mensaje: mensaje.trim(),
          confirma_participacion: confirma,
        }),
      });
      const cuerpo = await res.json().catch(() => ({}));
      if (!res.ok) throw new Error(cuerpo.detail || 'No se pudo enviar la solicitud');
      setListo(true);
    } catch (err) {
      toast.error(err.message || 'Error de conexión');
    } finally {
      setEnviando(false);
    }
  };

  if (cargando) {
    return (
      <div className="flex items-center justify-center pt-32 pb-20 text-muted-foreground">
        <Loader2 className="w-5 h-5 animate-spin mr-2" /> Cargando…
      </div>
    );
  }

  if (error) {
    return (
      <div className="max-w-md mx-auto px-4 pt-24 pb-20 text-center space-y-2">
        <AlertCircle className="w-8 h-8 mx-auto text-destructive" />
        <p className="text-muted-foreground">{error}</p>
      </div>
    );
  }

  const solicitud = datos.solicitud;
  const aprobada = solicitud?.estado === 'aprobada';
  const rechazada = solicitud?.estado === 'rechazada';

  // pt-20: la barra de navegación es fija y taparía el título
  return (
    <div className="max-w-lg mx-auto px-4 pt-20 sm:pt-24 pb-12 space-y-4">
      <div className="text-center space-y-1">
        <RotateCcw className="w-8 h-8 mx-auto text-primary" />
        <h1 className="text-xl font-bold">Quiero seguir en la carrera</h1>
        <p className="text-sm text-muted-foreground">
          {datos.carrera?.name} · {datos.nombre}
        </p>
      </div>

      {listo ? (
        <Card>
          <CardContent className="pt-6 text-center space-y-3">
            <CheckCircle className="w-10 h-10 mx-auto text-emerald-600" />
            <p className="font-semibold">Solicitud enviada</p>
            <p className="text-sm text-muted-foreground">
              Gracias por decírnoslo. Revisamos tu solicitud y te confirmamos por correo.
              Tu inscripción vuelve a estar activa en cuanto la aprobemos.
            </p>
          </CardContent>
        </Card>
      ) : aprobada ? (
        <Card>
          <CardContent className="pt-6 text-center space-y-2">
            <CheckCircle className="w-8 h-8 mx-auto text-emerald-600" />
            <p className="font-semibold">Tu inscripción ya está activa</p>
            <p className="text-sm text-muted-foreground">
              Aprobamos tu solicitud y tu cupo está asegurado por tu compromiso de pago.
              Cuando pagues, sube el comprobante desde tu perfil.
            </p>
          </CardContent>
        </Card>
      ) : datos.impedimento ? (
        <Card>
          <CardContent className="pt-6 text-center space-y-2">
            <AlertCircle className="w-7 h-7 mx-auto text-amber-500" />
            <p className="text-sm text-muted-foreground">{datos.impedimento}</p>
            {solicitud?.estado === 'pendiente' && solicitud.fecha_pago && (
              <p className="text-xs text-muted-foreground">
                Propusiste pagar el {fechaLarga(solicitud.fecha_pago)}.
              </p>
            )}
          </CardContent>
        </Card>
      ) : (
        <>
          <Card>
            <CardContent className="pt-6 text-sm space-y-2">
              {rechazada && (
                <p className="text-amber-700">
                  Tu solicitud anterior no fue aprobada
                  {solicitud.motivo_rechazo ? `: ${solicitud.motivo_rechazo}` : ''}. Puedes
                  enviar otra.
                </p>
              )}
              <p>
                Tu inscripción quedó dada de baja porque no se formalizó el pago. Si tienes
                una situación especial y <strong>sí vas a participar</strong>, dinos para
                qué fecha puedes pagar y confírmanos que vas. Revisamos tu solicitud y, si
                la aprobamos, tu inscripción vuelve a estar activa con el cupo guardado.
              </p>
              {datos.costo > 0 && (
                <p className="text-muted-foreground">
                  La inscripción cuesta RD$ {Number(datos.costo).toLocaleString('es-DO')}.
                </p>
              )}
            </CardContent>
          </Card>

          <Card>
            <CardHeader className="pb-3">
              <CardTitle className="text-base">Tu compromiso</CardTitle>
            </CardHeader>
            <CardContent>
              <form onSubmit={enviar} className="space-y-4">
                <div className="space-y-2">
                  <Label htmlFor="fecha" className="flex items-center gap-1.5">
                    <Calendar className="w-4 h-4" /> ¿Para qué fecha puedes pagar?
                  </Label>
                  <Input
                    id="fecha"
                    type="date"
                    min={datos.hoy}
                    value={fecha}
                    onChange={(e) => setFecha(e.target.value)}
                    required
                    data-testid="reactivar-fecha"
                  />
                </div>

                <div className="space-y-2">
                  <Label htmlFor="mensaje">¿Quieres contarnos algo? (opcional)</Label>
                  <textarea
                    id="mensaje"
                    value={mensaje}
                    onChange={(e) => setMensaje(e.target.value.slice(0, 600))}
                    rows={3}
                    maxLength={600}
                    placeholder="Ej: cobro el 20 y ese mismo día hago la transferencia"
                    className="w-full px-3 py-2 border rounded-md bg-background resize-none text-sm"
                    data-testid="reactivar-mensaje"
                  />
                </div>

                <label className="flex items-start gap-3 text-sm cursor-pointer">
                  <Checkbox
                    checked={confirma}
                    onCheckedChange={(v) => setConfirma(v === true)}
                    className="mt-0.5"
                    data-testid="reactivar-confirma"
                  />
                  <span>
                    Confirmo que <strong>voy a participar</strong> en {datos.carrera?.name} y
                    me comprometo a pagar la inscripción en la fecha que indico.
                  </span>
                </label>

                <Button type="submit" className="w-full" disabled={enviando || !confirma || !fecha}>
                  {enviando
                    ? <Loader2 className="w-4 h-4 mr-2 animate-spin" />
                    : <Send className="w-4 h-4 mr-2" />}
                  Enviar mi compromiso
                </Button>
              </form>
            </CardContent>
          </Card>
        </>
      )}
    </div>
  );
}
