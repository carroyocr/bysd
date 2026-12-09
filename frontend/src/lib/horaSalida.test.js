import { formatearHora, ventanaCheckIn } from './horaSalida';

test('formatea la hora de salida en 12 horas', () => {
  expect(formatearHora('09:00')).toBe('9:00 AM');
  expect(formatearHora('08:00')).toBe('8:00 AM');
  expect(formatearHora('00:15')).toBe('12:15 AM');
  expect(formatearHora('12:00')).toBe('12:00 PM');
  expect(formatearHora('13:30')).toBe('1:30 PM');
});

test('devuelve null si no hay hora o no es valida', () => {
  expect(formatearHora('')).toBeNull();
  expect(formatearHora(undefined)).toBeNull();
  expect(formatearHora('9')).toBeNull();
  expect(formatearHora('25:00')).toBeNull();
  expect(ventanaCheckIn(null)).toBeNull();
});

test('el check-in abre dos horas antes y cierra media hora antes', () => {
  expect(ventanaCheckIn('09:00')).toEqual({ abre: '7:00 AM', cierra: '8:30 AM' });
  expect(ventanaCheckIn('08:00')).toEqual({ abre: '6:00 AM', cierra: '7:30 AM' });
  expect(ventanaCheckIn('01:00')).toEqual({ abre: '11:00 PM', cierra: '12:30 AM' });
});
