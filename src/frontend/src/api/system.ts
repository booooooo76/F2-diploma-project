import { apiGet } from './http'

export interface HealthStatus {
  status: 'ok'
}

export function getHealth(): Promise<HealthStatus> {
  return apiGet<HealthStatus>('/health')
}
