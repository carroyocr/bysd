import { Capacitor } from '@capacitor/core';

/** true cuando el código corre dentro de la app nativa (Android/iOS). */
export function isNative() {
  return Capacitor.isNativePlatform();
}

/**
 * Solo en la app nativa: fija la escala del viewport. Sin esto, iOS hace
 * zoom automático al enfocar inputs con letra menor a 16px y la página
 * queda sobredimensionada, con las barras fijas cortadas. En la web no se
 * toca (el usuario conserva su zoom).
 */
export function lockNativeViewport() {
  if (!Capacitor.isNativePlatform()) return;
  const meta = document.querySelector('meta[name="viewport"]');
  if (meta) {
    meta.setAttribute(
      'content',
      'width=device-width, initial-scale=1, maximum-scale=1, user-scalable=no, viewport-fit=cover'
    );
  }
}

/**
 * El sistema del teléfono: 'ios', 'android' o null si no es un móvil.
 *
 * En la app lo dice Capacitor; en la web, el navegador. El iPad con Safari se
 * presenta como un Mac, así que se le reconoce por la pantalla táctil.
 */
export function sistemaMovil() {
  if (Capacitor.isNativePlatform()) {
    const plataforma = Capacitor.getPlatform();
    return plataforma === 'ios' || plataforma === 'android' ? plataforma : null;
  }
  const ua = navigator.userAgent || '';
  if (/iPhone|iPad|iPod/.test(ua)) return 'ios';
  if (/Macintosh/.test(ua) && navigator.maxTouchPoints > 1) return 'ios';
  if (/Android/.test(ua)) return 'android';
  return null;
}
