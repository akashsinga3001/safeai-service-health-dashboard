<script setup>
import { computed, defineComponent, h, onMounted, ref, watch } from 'vue'
import { Line } from 'vue-chartjs'
import {
  Chart as ChartJS,
  CategoryScale,
  LinearScale,
  PointElement,
  LineElement,
  Tooltip,
  Legend,
} from 'chart.js'

ChartJS.register(CategoryScale, LinearScale, PointElement, LineElement, Tooltip, Legend)

const services = ref([])
const summary = ref(null)
const records = ref([])
const notes = ref([])
const selectedService = ref('')
const search = ref('')
const sortKey = ref('')
const sortDirection = ref('asc')
const loading = ref(true)
const error = ref('')
const from = ref('')
const to = ref('')

const params = () => {
  const query = new URLSearchParams({ from: from.value, to: to.value })
  if (selectedService.value) query.set('service', selectedService.value)
  return query.toString()
}

async function requestJson(url) {
  const response = await fetch(url)
  if (!response.ok) {
    let detail = `${response.status} ${response.statusText}`
    try { detail = (await response.json()).detail || detail } catch { /* keep status */ }
    throw new Error(detail)
  }
  return response.json()
}

async function loadDashboard() {
  loading.value = true
  error.value = ''
  try {
    const servicePayload = await requestJson('/api/services')
    services.value = servicePayload.services
    if (!to.value) {
      const latest = await requestJson('/api/summary')
      to.value = latest.as_of
      const [year, month, day] = latest.as_of.split('-').map(Number)
      const endDate = new Date(Date.UTC(year, month - 1, day - 13))
      from.value = endDate.toISOString().slice(0, 10)
    }
    const query = params()
    const [summaryData, usageData, noteData] = await Promise.all([
      requestJson(`/api/summary?${query}`),
      requestJson(`/api/usage?${query}`),
      requestJson(`/api/data-notes?${query}`),
    ])
    summary.value = summaryData
    records.value = usageData.records
    notes.value = noteData.notes
  } catch (cause) {
    error.value = cause.message || 'Could not load dashboard data.'
  } finally {
    loading.value = false
  }
}

const latestDate = computed(() => summary.value?.as_of || '—')
const worsening = computed(() => (summary.value?.services || []).map((item) => {
  const reasons = []
  for (const [key, label, threshold] of [['errors_per_request', 'error rate', 50], ['p95_ms', 'p95 latency', 30]]) {
    const change = item[key]?.change_pct
    if (change != null && change > threshold) reasons.push(`${label} rose ${formatPct(change)}`)
  }
  return reasons.length ? { service: item.service, reason: reasons.join(' · ') } : null
}).filter(Boolean))

const visibleSummaries = computed(() => {
  const q = search.value.trim().toLowerCase()
  const filtered = (summary.value?.services || []).filter((item) => {
    if (selectedService.value && item.service !== selectedService.value) return false
    if (!q) return true
    const regions = records.value.filter((row) => row.service === item.service).map((row) => row.region)
    return item.service.toLowerCase().includes(q) || regions.some((region) => region.toLowerCase().includes(q))
  })
  if (!sortKey.value) return filtered
  const metricKeys = {
    errors: 'errors_per_request',
    latency: 'p95_ms',
    cost: 'cost_per_1k_requests',
  }
  const direction = sortDirection.value === 'asc' ? 1 : -1
  return [...filtered].sort((a, b) => {
    if (sortKey.value === 'service') return direction * a.service.localeCompare(b.service)
    const left = a[metricKeys[sortKey.value]]?.value
    const right = b[metricKeys[sortKey.value]]?.value
    if (left == null && right == null) return a.service.localeCompare(b.service)
    if (left == null) return 1
    if (right == null) return -1
    return direction * (left - right) || a.service.localeCompare(b.service)
  })
})

function sortBy(key) {
  if (sortKey.value === key) {
    sortDirection.value = sortDirection.value === 'asc' ? 'desc' : 'asc'
  } else {
    sortKey.value = key
    sortDirection.value = 'asc'
  }
}
function sortIndicator(key) {
  if (sortKey.value !== key) return '↕'
  return sortDirection.value === 'asc' ? '↑' : '↓'
}

const chartRows = computed(() => records.value.filter((row) => !selectedService.value || row.service === selectedService.value))
const chartData = computed(() => ({
  labels: chartRows.value.map((row) => row.date.slice(5)),
  datasets: [
    { label: 'Error rate', data: chartRows.value.map((row) => row.requests ? row.errors / row.requests * 100 : null), yAxisID: 'y', borderColor: '#c65a46', backgroundColor: '#c65a46', tension: 0.25, spanGaps: false },
    { label: 'p95 latency (ms)', data: chartRows.value.map((row) => row.p95_ms), yAxisID: 'y1', borderColor: '#3976a8', backgroundColor: '#3976a8', tension: 0.25, spanGaps: false },
  ],
}))
const chartOptions = {
  responsive: true,
  maintainAspectRatio: false,
  interaction: { mode: 'index', intersect: false },
  plugins: { legend: { position: 'bottom', labels: { usePointStyle: true, boxWidth: 8 } } },
  scales: {
    y: { type: 'linear', position: 'left', title: { display: true, text: 'Error rate (%)' }, ticks: { callback: (value) => `${value}%` }, grid: { color: '#edf0f1' } },
    y1: { type: 'linear', position: 'right', title: { display: true, text: 'p95 (ms)' }, grid: { drawOnChartArea: false } },
  },
}

function formatPct(value) {
  const sign = value > 0 ? '+' : value < 0 ? '−' : ''
  return `${sign}${Math.abs(value).toFixed(1)}%`
}
const MetricCell = defineComponent({
  props: { value: { type: Object, required: true }, kind: { type: String, required: true } },
  setup(props) {
    return () => {
      const main = props.value?.value
      const delta = props.value?.change_pct
      const text = main == null ? '—' : props.kind === 'rate' ? `${(main * 100).toFixed(2)}%` : props.kind === 'cost' ? `$${main.toFixed(2)}` : `${Math.round(main)} ms`
      const cls = delta == null || delta === 0 ? 'neutral' : delta > 0 ? 'worse' : 'better'
      const change = delta == null ? '— no baseline' : `${delta > 0 ? '↑' : delta < 0 ? '↓' : '→'} ${delta > 0 ? '+' : delta < 0 ? '−' : ''}${Math.abs(delta).toFixed(1)}%`
      return h('div', { class: 'metric-cell' }, [
        h('strong', { class: 'metric-main' }, text),
        h('span', { class: ['metric-change', cls], title: 'Change from the prior comparison period' }, change),
      ])
    }
  },
})

onMounted(loadDashboard)
watch([from, to, selectedService], () => {
  if (from.value && to.value) loadDashboard()
})
</script>

<template>
  <v-app>
    <v-main>
      <div class="page-shell">
        <header class="topbar">
          <div class="brand"><span class="brand-mark">S</span><span>Operations / Service health</span></div>
          <span class="live-pill"><span class="live-dot"></span>Daily overview</span>
        </header>

        <main class="dashboard">
          <section class="page-heading">
            <div>
              <div class="eyebrow">OPERATIONS SNAPSHOT</div>
              <h1>Service health <span class="as-of">— as of {{ latestDate }}</span></h1>
              <p class="subheading">A quick read on reliability, latency and spend across services.</p>
            </div>
            <div class="date-controls">
              <label for="from-date">From</label><input id="from-date" v-model="from" type="date" />
              <label for="to-date">To</label><input id="to-date" v-model="to" type="date" />
            </div>
          </section>

          <v-alert v-if="error" type="error" variant="tonal" class="state-alert" :text="error" />
          <div v-else-if="loading" class="loading-state"><v-progress-circular indeterminate color="primary" /><span>Loading service data…</span></div>

          <template v-else>
            <section class="section-block">
              <div class="section-title-row">
                <div><div class="eyebrow">PRIORITIZE</div><h2>Needs attention</h2></div>
                <span class="count-badge" :class="worsening.length ? 'count-alert' : ''">{{ worsening.length }} {{ worsening.length === 1 ? 'service' : 'services' }}</span>
              </div>
              <div v-if="worsening.length" class="attention-grid">
                <article v-for="item in worsening" :key="item.service" class="attention-card">
                  <div class="attention-icon">!</div>
                  <div><div class="attention-name">{{ item.service }}</div><div class="attention-reason">{{ item.reason }}</div></div>
                  <span class="attention-arrow">↗</span>
                </article>
              </div>
              <div v-else class="clear-card"><span class="clear-check">✓</span><span>Nothing needs attention</span><span class="clear-detail">No service metrics worsened versus the prior period.</span></div>
            </section>

            <section class="section-block table-section">
              <div class="section-title-row table-heading">
                <div><div class="eyebrow">ALL SYSTEMS</div><h2>Service performance</h2></div>
                <div class="table-tools">
                  <v-text-field v-model="search" class="search-field" density="compact" variant="outlined" hide-details placeholder="Search service or region" prepend-inner-icon="mdi-magnify" />
                  <v-select v-model="selectedService" class="service-select" density="compact" variant="outlined" hide-details :items="[{ title: 'All services', value: '' }, ...services.map(service => ({ title: service, value: service }))]" label="Service" />
                </div>
              </div>

              <div v-if="selectedService" class="chart-panel">
                <div class="chart-title"><div><strong>{{ selectedService }}</strong><span>Daily error rate and p95 latency</span></div><span class="chart-range">{{ from }} — {{ to }}</span></div>
                <div class="chart-wrap"><Line :data="chartData" :options="chartOptions" /></div>
                <p v-if="chartRows.some(row => row.p95_ms == null)" class="chart-footnote">Gaps indicate missing observations; null latency is left unplotted.</p>
              </div>

              <div class="table-wrap">
                <table>
                  <thead><tr>
                    <th :aria-sort="sortKey === 'service' ? (sortDirection === 'asc' ? 'ascending' : 'descending') : 'none'"><button class="sort-button" @click="sortBy('service')">Service <span>{{ sortIndicator('service') }}</span></button></th>
                    <th :aria-sort="sortKey === 'errors' ? (sortDirection === 'asc' ? 'ascending' : 'descending') : 'none'"><button class="sort-button" @click="sortBy('errors')">Error rate <span>{{ sortIndicator('errors') }}</span></button></th>
                    <th :aria-sort="sortKey === 'latency' ? (sortDirection === 'asc' ? 'ascending' : 'descending') : 'none'"><button class="sort-button" @click="sortBy('latency')">p95 latency <span>{{ sortIndicator('latency') }}</span></button></th>
                    <th :aria-sort="sortKey === 'cost' ? (sortDirection === 'asc' ? 'ascending' : 'descending') : 'none'"><button class="sort-button" @click="sortBy('cost')">Cost / 1k requests <span>{{ sortIndicator('cost') }}</span></button></th>
                  </tr></thead>
                  <tbody>
                    <tr v-for="item in visibleSummaries" :key="item.service">
                      <td><div class="service-cell"><span class="service-dot" :class="{ active: selectedService === item.service }"></span><span>{{ item.service }}</span></div></td>
                      <td><MetricCell :value="item.errors_per_request" kind="rate" /></td>
                      <td><MetricCell :value="item.p95_ms" kind="latency" /></td>
                      <td><MetricCell :value="item.cost_per_1k_requests" kind="cost" /></td>
                    </tr>
                    <tr v-if="!visibleSummaries.length"><td colspan="4" class="empty-cell">No services match this search and filter.</td></tr>
                  </tbody>
                </table>
              </div>
              <div class="table-footnote">Changes compare the selected period with the immediately preceding period of equal length.</div>
            </section>

            <details class="notes-section">
              <summary><span><span class="eyebrow">TRANSPARENCY</span><strong>Data notes</strong></span><span class="notes-count">{{ notes.length }} notes</span></summary>
              <div v-if="notes.length" class="notes-list">
                <article v-for="(note, index) in notes" :key="`${note.date}-${note.service}-${note.field}-${index}`" class="note-row">
                  <time>{{ note.date || 'Dataset' }}</time><span class="note-service">{{ note.service || 'All services' }}</span><span class="note-field">{{ note.field }}</span><span class="note-copy"><strong>{{ note.problem }}</strong><small>{{ note.action }}</small></span>
                </article>
              </div>
              <p v-else class="no-notes">No cleaning notes for this date range.</p>
            </details>

            <footer class="footer"><span>Service operations dashboard</span><span>Data through {{ latestDate }}</span></footer>
          </template>
        </main>
      </div>
    </v-main>
  </v-app>
</template>
