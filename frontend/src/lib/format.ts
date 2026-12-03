const ils = new Intl.NumberFormat("he-IL", { maximumFractionDigits: 2 });

/** "45000" -> "45,000 ₪" (display only; amounts are validated by the backend). */
export function formatIls(amount: string): string {
  return `${ils.format(Number(amount))} ₪`;
}

/** "2026-01-01" -> "1.1.2026" */
export function formatDate(isoDate: string): string {
  const [year, month, day] = isoDate.split("-").map(Number);
  return `${day}.${month}.${year}`;
}
