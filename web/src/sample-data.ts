import type { Alert } from './components/alert-table.tsx'

const FIRST: [string, string, string, string, string, string, string, boolean][] = [
  ['DOWN', 'P1', 'fw-edge-01', '', 'Peer does not answer, 3 of 3 checks failed', '31m', '', false],
  ['CRITICAL', 'P1', 'srv-db-01', 'Disk /var', 'DISK CRITICAL - free space: /var 1.2 GB (3 % inode=88 %)', '12m', 'Ana', false],
  ['CRITICAL', 'P1', 'srv-web-02', 'HTTP', 'Connection timed out after 10 seconds', '9m', '', false],
  ['DISASTER', 'P1', 'db-cluster-1', 'Quorum', 'Only 1 of 3 nodes answers', '4m', '', false],
  ['HIGH', 'P2', 'srv-web-03', 'Response time', '4.1 s is above the limit of 2 s for 5 minutes', '8m', '', false],
  ['CRITICAL', 'P2', 'srv-erp-01', 'Backup', 'Last good backup is 26 hours old', '2h 7m', 'Bruno', true],
  ['UNKNOWN', 'P3', 'srv-app-04', 'Certificate', 'Plugin timed out, state is not known', '44m', '', false],
  // texts of monitors are never trusted
  ['WARNING', 'P3', 'srv-app-05', '<img src=x onerror=alert(1)>', '<b>text</b> & "quotes" of a plugin stay text', '1h 2m', '', false],
]
const HOSTS = ['srv-file', 'sw-core', 'srv-mail', 'srv-app', 'k8s-node']
const SERVICES = [['Load', 'load average: 9.12, 8.40, 7.75'], ['Disk /', 'free space: / 6 GB (11 %)'], ['Port 14', 'error rate 0.4 %'],
  ['NTP offset', 'offset 0.31 s'], ['Queue', '482 messages waiting']] as const
const STATUSES = ['WARNING', 'AVERAGE', 'WARNING', 'UNKNOWN', 'INFORMATION']

/** Nothing here is real, the page of the samples never asks Nagstamon for alerts. */
export function makeSample(count: number): Alert[] {
  return Array.from({ length: count }, (_, index) => {
    const first = FIRST[index]
    if (first) {
      const [status, priority, host, service, info, duration, responsible, handled] = first
      return { id: String(index), status, priority, host, service, info, duration, responsible, handled, monitor: 'nagios-dc1' }
    }
    const [service, info] = SERVICES[index * 3 % SERVICES.length]!
    return {
      id: String(index), status: STATUSES[index % STATUSES.length]!, priority: `P${3 + index % 2}`, service, info,
      host: `${HOSTS[index % HOSTS.length]}-${index}`, duration: `${3 + Math.floor(index / 60)}h ${index % 60}m`, responsible: '',
      handled: index % 6 === 0, monitor: index % 2 ? 'zabbix-cloud' : 'nagios-dc1',
    }
  })
}
