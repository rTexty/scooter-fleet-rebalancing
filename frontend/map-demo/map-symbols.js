export const scooterIcon = '<svg class="scooter-icon" width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><circle cx="5" cy="18" r="2.5"/><circle cx="19" cy="18" r="2.5"/><path d="M5 18h8.5l4-6.5M19 18l-3.5-14H12M8 14l-3 4"/></svg>';

export function scooterSymbol(count) {
  return `<span class="station-symbol">${scooterIcon}</span><span class="station-count" aria-hidden="true">${Number.isFinite(count) ? count : '—'}</span>`;
}

export function truckSymbol(number) {
  return `<span class="truck-symbol"><span class="vehicle-heading"><svg class="truck-icon" width="42" height="30" viewBox="0 0 42 30" fill="none" aria-hidden="true"><g fill="#101820" stroke="#b7c7d4" stroke-width=".8"><rect x="7" y="3" width="7" height="4" rx="1"/><rect x="7" y="23" width="7" height="4" rx="1"/><rect x="28" y="3" width="6" height="4" rx="1"/><rect x="28" y="23" width="6" height="4" rx="1"/></g><rect x="3" y="6" width="22" height="18" rx="2.5" fill="currentColor" stroke="#13232e" stroke-width="1.5"/><path d="M27 7h6l6 4v8l-6 4h-6V7Z" fill="currentColor" stroke="#13232e" stroke-width="1.5"/><path d="M33 10l3 2v6l-3 2V10Z" fill="#193345"/><path d="M7 10v10M11 10v10M15 10v10M19 10v10" stroke="#13232e" stroke-opacity=".35" stroke-width="1"/><path d="M39 11v2m0 4v2" stroke="#f2f7fa" stroke-width="2" stroke-linecap="round"/></svg></span><b class="truck-number">${number}</b></span>`;
}
