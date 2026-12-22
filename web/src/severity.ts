export const SEVERITIES = ['critical', 'high', 'warning', 'unknown', 'information', 'ok'] as const
export type Severity = typeof SEVERITIES[number]

const SEVERITY_OF: Record<string, Severity> = {
  DISASTER: 'critical',
  DOWN: 'critical',
  UNREACHABLE: 'critical',
  CRITICAL: 'critical',
  HIGH: 'high',
  AVERAGE: 'high',
  WARNING: 'warning',
  UNKNOWN: 'unknown',
  PENDING: 'unknown',
  INFORMATION: 'information',
  OK: 'ok',
  UP: 'ok',
}

/** Only color and shape. The status itself is always shown as the monitor told it, also one which is not known here. */
export function getSeverity(status: string): Severity {
  return Object.hasOwn(SEVERITY_OF, status) ? SEVERITY_OF[status]! : 'unknown'
}
