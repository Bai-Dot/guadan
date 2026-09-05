export function fmt(n) {
  if (n == null || n === "") return "-";
  const x = Number(n);
  if (Number.isNaN(x)) return String(n);
  return x.toLocaleString("ko-KR");
}
