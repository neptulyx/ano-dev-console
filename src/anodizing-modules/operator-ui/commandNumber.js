export function commandNumber(raw, min, max, integer = true) {
  const text = String(raw ?? '');
  if (integer ? !(min === 0 ? /^(0|[1-9][0-9]*)$/ : /^[1-9][0-9]*$/).test(text) : !text.trim()) {
    return NaN;
  }
  const value = Number(text);
  return Number.isFinite(value) && value >= min && value <= max ? value : NaN;
}
