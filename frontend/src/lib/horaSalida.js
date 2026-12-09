// La hora de la primera vuelta y la ventana de check-in salen de la ficha de
// la carrera (`start_time`, "HH:MM" en hora local), no de un texto escrito a
// mano: en dic-2026 la pagina decia 8:00 AM mientras la configuracion, la
// cuenta regresiva y la app decian 9:00.

const MINUTOS_ANTES_ABRE_CHECKIN = 120;
const MINUTOS_ANTES_CIERRA_CHECKIN = 30;

function minutos(horaHHMM) {
  const m = /^(\d{1,2}):(\d{2})$/.exec(horaHHMM || '');
  if (!m) return null;
  const h = Number(m[1]);
  const mi = Number(m[2]);
  if (h > 23 || mi > 59) return null;
  return h * 60 + mi;
}

/** "09:00" -> "9:00 AM"; "13:30" -> "1:30 PM". Devuelve null si no es una hora. */
export function formatearHora(horaHHMM) {
  const total = minutos(horaHHMM);
  if (total === null) return null;
  const h24 = Math.floor(((total % 1440) + 1440) % 1440 / 60);
  const mi = total % 60;
  const sufijo = h24 < 12 ? 'AM' : 'PM';
  const h12 = h24 % 12 === 0 ? 12 : h24 % 12;
  return `${h12}:${String(mi).padStart(2, '0')} ${sufijo}`;
}

/** Ventana de check-in: abre dos horas antes de la salida y cierra media hora antes. */
export function ventanaCheckIn(horaHHMM) {
  const total = minutos(horaHHMM);
  if (total === null) return null;
  const aHHMM = (t) => {
    const n = ((t % 1440) + 1440) % 1440;
    return `${String(Math.floor(n / 60)).padStart(2, '0')}:${String(n % 60).padStart(2, '0')}`;
  };
  return {
    abre: formatearHora(aHHMM(total - MINUTOS_ANTES_ABRE_CHECKIN)),
    cierra: formatearHora(aHHMM(total - MINUTOS_ANTES_CIERRA_CHECKIN)),
  };
}
