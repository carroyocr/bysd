import React, { useCallback, useEffect, useMemo, useState } from 'react';
import { CalendarClock, Loader2, Mail, Trash2, UserCheck, UserX, Users } from 'lucide-react';
import { toast } from 'sonner';

import { Card, CardContent, CardHeader, CardTitle } from './ui/card';
import { Button } from './ui/button';
import { Input } from './ui/input';
import { Label } from './ui/label';
import { Badge } from './ui/badge';
import { adminFetch } from '../lib/adminApi';
import { useAdminRace } from '../contexts/AdminRaceContext';

const API_URL = process.env.REACT_APP_BACKEND_URL;

/**
 * Inscripción extemporánea: habilitar la inscripción a un corredor en concreto
 * con el botón de inscripción apagado.
 *
 * Con la inscripción cerrada, un corredor que llega tarde tenía que crear el
 * perfil, avisar, esperar a que alguien lo buscara en Perfiles y le pulsara el
 * icono, y volver a entrar. Aquí se escribe su correo, se elige la carrera y
 * queda habilitado al momento; vale aunque todavía no haya creado el perfil,
 * porque la excepción es por correo (`services/inscripcion_excepciones.py`).
 *
 * La lista de abajo es la de los habilitados en la carrera elegida, con si ya
 * tienen perfil y si ya se inscribieron, y desde ahí se retira una excepción.
 * Retirarla no toca una inscripción ya hecha.
 */

const ESTADOS = {
  en_carrera: 'En carrera',
  inscripcion: 'Inscripción',
  borrador: 'Borrador',
  cerrada: 'Cerrada',
};

const fmtFecha = (iso) => {
  if (!iso) return '';
  try {
    return new Date(iso).toLocaleString('es-DO', {
      day: 'numeric', month: 'short', year: 'numeric', hour: 'numeric', minute: '2-digit',
    });
  } catch {
    return iso;
  }
};

const fechaCorta = (iso) => {
  if (!iso) return '';
  try {
    return new Date(`${iso}T12:00:00`).toLocaleDateString('es-DO', { day: 'numeric', month: 'short', year: 'numeric' });
  } catch {
    return iso;
  }
};

export default function InscripcionExtemporaneaManagement() {
  const { carreras, raceCode, loading: cargandoCarreras } = useAdminRace();

  // Solo se puede inscribir a una carrera que no esté cerrada; la primera
  // elegida es la que publica el sitio, que es la que el corredor ve en su
  // perfil, o la del selector del panel si aquella no sirve.
  const abiertas = useMemo(
    () => carreras.filter((c) => !c.is_legacy && c.estado !== 'cerrada'),
    [carreras],
  );
  const [codigo, setCodigo] = useState('');
  const [correo, setCorreo] = useState('');
  const [guardando, setGuardando] = useState(false);
  const [datos, setDatos] = useState(null);
  const [cargando, setCargando] = useState(false);
  const [retirando, setRetirando] = useState('');

  useEffect(() => {
    if (codigo || !abiertas.length) return;
    const publica = abiertas.find((c) => c.is_active);
    const delPanel = abiertas.find((c) => c.code === raceCode);
    setCodigo((publica || delPanel || abiertas[0]).code);
  }, [abiertas, codigo, raceCode]);

  const carrera = abiertas.find((c) => c.code === codigo) || null;

  const cargar = useCallback(async () => {
    if (!codigo) return;
    setCargando(true);
    try {
      const res = await adminFetch(
        `${API_URL}/api/athletes/admin/inscripcion-excepciones?race_code=${encodeURIComponent(codigo)}`,
      );
      if (!res.ok) throw new Error('No se pudo cargar la lista de habilitados');
      setDatos(await res.json());
    } catch (err) {
      toast.error(err.message || 'Error de conexión');
    } finally {
      setCargando(false);
    }
  }, [codigo]);

  useEffect(() => { cargar(); }, [cargar]);

  const habilitar = async (e) => {
    e.preventDefault();
    const email = correo.trim().toLowerCase();
    if (!email || !codigo) return;
    setGuardando(true);
    try {
      const res = await adminFetch(
        `${API_URL}/api/athletes/admin/inscripcion-excepciones?race_code=${encodeURIComponent(codigo)}`,
        {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ email }),
        },
      );
      const d = await res.json().catch(() => ({}));
      if (!res.ok) throw new Error(d.detail || 'No se pudo habilitar');
      const x = d.excepcion || {};
      if (x.inscrito) {
        toast.info(`${x.nombre || x.email} ya está inscrito en ${carrera?.name || 'esta carrera'}`);
      } else if (x.tiene_perfil) {
        toast.success(`${x.nombre || x.email} ya puede inscribirse en ${carrera?.name || 'esta carrera'} desde su perfil`);
      } else {
        toast.success(`${x.email} queda habilitado: en cuanto cree su perfil podrá inscribirse en ${carrera?.name || 'esta carrera'}`);
      }
      setCorreo('');
      setDatos((prev) => prev && {
        ...prev,
        excepciones: [...prev.excepciones.filter((y) => y.email !== x.email), x],
      });
    } catch (err) {
      toast.error(err.message || 'Error de conexión');
    } finally {
      setGuardando(false);
    }
  };

  const retirar = async (x) => {
    // Si la abrió una transferencia de cupo aún sin reclamar, retirarla la
    // anula y el cupo vuelve a quien lo transfirió.
    const pregunta = x.transferencia_de && !x.inscrito
      ? `${x.nombre || x.email} recibió el cupo de ${x.transferencia_de} y aún no se inscribe. ¿Anular la transferencia? El cupo vuelve a ${x.transferencia_de}.`
      : `¿Retirar la inscripción habilitada a ${x.nombre || x.email}?`;
    if (!window.confirm(pregunta)) return;
    setRetirando(x.email);
    try {
      const res = await adminFetch(
        `${API_URL}/api/athletes/admin/inscripcion-excepciones?race_code=${encodeURIComponent(codigo)}&email=${encodeURIComponent(x.email)}`,
        { method: 'DELETE' },
      );
      const d = await res.json().catch(() => ({}));
      if (!res.ok) throw new Error(d.detail || 'No se pudo retirar');
      toast.success(d.message || 'Excepción retirada');
      setDatos((prev) => prev && { ...prev, excepciones: prev.excepciones.filter((y) => y.email !== x.email) });
    } catch (err) {
      toast.error(err.message || 'Error de conexión');
    } finally {
      setRetirando('');
    }
  };

  const excepciones = datos?.excepciones || [];
  const pendientes = excepciones.filter((x) => !x.inscrito);

  return (
    <div className="space-y-6" data-testid="inscripcion-extemporanea">
      <Card>
        <CardHeader>
          <CardTitle className="flex items-center gap-2">
            <CalendarClock className="w-5 h-5 text-primary" /> Inscripción Extemporánea
          </CardTitle>
          <p className="text-sm text-muted-foreground">
            Habilita la inscripción a un corredor en concreto aunque el botón de inscripción esté apagado.
            Vale aunque todavía no haya creado su perfil: en cuanto entre verá «Inscribirme» para esa carrera.
          </p>
        </CardHeader>
        <CardContent>
          <form onSubmit={habilitar} className="grid gap-4 sm:grid-cols-[1fr_1fr_auto] sm:items-end">
            <div className="space-y-1.5">
              <Label htmlFor="extemporanea-correo">Correo del corredor</Label>
              <div className="relative">
                <Mail className="w-4 h-4 absolute left-3 top-1/2 -translate-y-1/2 text-muted-foreground" />
                <Input
                  id="extemporanea-correo"
                  type="email"
                  required
                  autoComplete="off"
                  placeholder="correo@ejemplo.com"
                  value={correo}
                  onChange={(e) => setCorreo(e.target.value)}
                  className="pl-9"
                  data-testid="extemporanea-correo"
                />
              </div>
            </div>
            <div className="space-y-1.5">
              <Label htmlFor="extemporanea-carrera">Carrera</Label>
              <select
                id="extemporanea-carrera"
                value={codigo}
                onChange={(e) => setCodigo(e.target.value)}
                disabled={cargandoCarreras || !abiertas.length}
                className="w-full h-10 border border-input rounded-md px-3 text-sm bg-background"
                data-testid="extemporanea-carrera"
              >
                {!abiertas.length && <option value="">No hay carreras abiertas</option>}
                {abiertas.map((c) => (
                  <option key={c.code} value={c.code}>
                    {c.name}{c.date ? ` · ${fechaCorta(c.date)}` : ''}{c.is_active ? ' · publicada en el sitio' : ''}
                  </option>
                ))}
              </select>
            </div>
            <Button type="submit" disabled={guardando || !codigo || !correo.trim()} data-testid="extemporanea-habilitar">
              {guardando ? <Loader2 className="w-4 h-4 mr-2 animate-spin" /> : <UserCheck className="w-4 h-4 mr-2" />}
              Habilitar inscripción
            </Button>
          </form>

          {datos && datos.abierta_a_todos && (
            <p className="mt-4 text-sm text-muted-foreground border border-border rounded-md px-3 py-2 bg-secondary">
              La inscripción a {datos.race_name || carrera?.name} está abierta a todos ahora mismo: cualquier corredor
              puede inscribirse desde su perfil. La excepción solo hace falta cuando el botón está apagado.
            </p>
          )}
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle className="flex items-center justify-between gap-2 text-base">
            <span className="flex items-center gap-2">
              <Users className="w-4 h-4 text-muted-foreground" />
              Habilitados en {carrera?.name || 'la carrera'}
            </span>
            <span className="text-sm font-normal text-muted-foreground">
              {excepciones.length} habilitado{excepciones.length === 1 ? '' : 's'}
              {pendientes.length ? ` · ${pendientes.length} sin inscribir` : ''}
            </span>
          </CardTitle>
          {carrera && (
            <p className="text-xs text-muted-foreground">
              {carrera.code} · {ESTADOS[carrera.estado] || 'Inscripción'}
              {carrera.date ? ` · ${fechaCorta(carrera.date)}` : ''}
            </p>
          )}
        </CardHeader>
        <CardContent>
          {cargando && !datos ? (
            <div className="flex items-center gap-2 text-sm text-muted-foreground py-6 justify-center">
              <Loader2 className="w-4 h-4 animate-spin" /> Cargando…
            </div>
          ) : excepciones.length === 0 ? (
            <p className="text-sm text-muted-foreground text-center py-6">
              Nadie tiene la inscripción habilitada en esta carrera.
            </p>
          ) : (
            <ul className="divide-y divide-border">
              {excepciones.map((x) => (
                <li key={x.email} className="flex flex-wrap items-center gap-x-4 gap-y-2 py-3" data-testid={`excepcion-${x.email}`}>
                  <div className="min-w-0 flex-1">
                    <p className="font-medium text-foreground truncate">{x.nombre || x.email}</p>
                    <p className="text-xs text-muted-foreground truncate">
                      {x.nombre ? `${x.email} · ` : ''}habilitado por {x.por || 'el panel'}{x.at ? ` el ${fmtFecha(x.at)}` : ''}
                    </p>
                    {x.transferencia_de && !x.inscrito && (
                      <p className="text-xs text-primary truncate" data-testid={`transferencia-de-${x.email}`}>
                        Cupo transferido por {x.transferencia_de}: entra sin pago al inscribirse
                      </p>
                    )}
                  </div>
                  <div className="flex items-center gap-2">
                    {x.inscrito ? (
                      <Badge variant="default">Inscrito</Badge>
                    ) : x.tiene_perfil ? (
                      <Badge variant="outline">Con perfil · sin inscribir</Badge>
                    ) : (
                      <Badge variant="secondary">Sin perfil todavía</Badge>
                    )}
                    <Button
                      variant="ghost"
                      size="sm"
                      onClick={() => retirar(x)}
                      disabled={retirando === x.email}
                      title="Retirar la inscripción habilitada"
                      data-testid={`retirar-${x.email}`}
                    >
                      {retirando === x.email ? <Loader2 className="w-4 h-4 animate-spin" /> : x.inscrito ? <Trash2 className="w-4 h-4" /> : <UserX className="w-4 h-4" />}
                    </Button>
                  </div>
                </li>
              ))}
            </ul>
          )}
        </CardContent>
      </Card>
    </div>
  );
}
