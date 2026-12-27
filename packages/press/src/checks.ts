export class EditionError extends Error {}

type Check<T> = (value: unknown, at: string) => T;

export function fail(at: string, expected: string, value: unknown): never {
  throw new EditionError(`${at}：应为${expected}，实际是 ${JSON.stringify(value)?.slice(0, 80)}`);
}

export const string: Check<string> = (value, at) => (typeof value === "string" ? value : fail(at, "字符串", value));
export const boolean: Check<boolean> = (value, at) => (typeof value === "boolean" ? value : fail(at, "true 或 false", value));
export const count: Check<number> = (value, at) => (Number.isInteger(value) && (value as number) >= 0 ? (value as number) : fail(at, "非负整数", value));
export const date: Check<string> = (value, at) => (typeof value === "string" && /^\d{4}-\d{2}-\d{2}$/.test(value) ? value : fail(at, "YYYY-MM-DD", value));

export function oneOf<const T extends string>(choices: readonly T[]): Check<T> {
  return (value, at) => (choices.includes(value as T) ? (value as T) : fail(at, choices.join(" / ") + " 之一", value));
}

export function nullable<T>(check: Check<T>): Check<T | null> {
  return (value, at) => (value === null ? null : check(value, at));
}

export function list<T>(check: Check<T>): Check<T[]> {
  return (value, at) => (Array.isArray(value) ? value.map((item, i) => check(item, `${at}[${i}]`)) : fail(at, "数组", value));
}

export function record(value: unknown, at: string): Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value) ? (value as Record<string, unknown>) : fail(at, "对象", value);
}

export function dictionary<T>(check: Check<T>): Check<Record<string, T>> {
  return (value, at) => Object.fromEntries(Object.entries(record(value, at)).map(([key, item]) => [key, check(item, `${at}.${key}`)]));
}

type Shape<T> = { [K in keyof T]: Check<T[K]> };

export function shape<T>(fields: Shape<T>): Check<T> {
  return (value, at) => {
    const raw = record(value, at);
    return Object.fromEntries(Object.entries<Check<unknown>>(fields).map(([key, check]) => [key, check(raw[key], `${at}.${key}`)])) as T;
  };
}
