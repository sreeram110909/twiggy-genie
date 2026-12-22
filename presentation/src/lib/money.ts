export function paise(input: string) {
  if (!/^\d+(\.\d{1,2})?$/.test(input))
    throw Error("Enter rupees with up to two decimal places.");
  const [whole, part = ""] = input.split(".");
  return BigInt(whole) * 100n + BigInt(part.padEnd(2, "0"));
}
export function money(value: string | bigint) {
  const p = typeof value === "string" ? paise(value) : value;
  const a = p < 0n ? -p : p;
  return (
    (p < 0n ? "−" : "") +
    "₹" +
    (a / 100n).toLocaleString("en-IN") +
    (a % 100n ? "." + String(a % 100n).padStart(2, "0") : "")
  );
}
export function amount(input: string) {
  const value = Number(input);
  if (
    !Number.isFinite(value) ||
    paise(input) !== paise(String(value)) ||
    paise(input) > 9223372036854775807n
  )
    throw Error("Enter an exact, supported amount.");
  return value;
}
export function remaining(total: string, limit: string, strict: boolean) {
  const difference = paise(limit) - paise(total) - (strict ? 1n : 0n);
  return difference < 0n
    ? "Reduce by " + money(-difference)
    : money(difference) + " available";
}
