<script setup>
import { computed, nextTick, onBeforeUnmount, reactive, ref } from 'vue'

const examples = [
  { title: '招生运营', question: '本月各课程系列的报名人数是多少？', icon: 'people', tone: 'blue' },
  { title: '财务经营', question: '最近 30 天实收金额和退款金额如何变化？', icon: 'bars', tone: 'green' },
  { title: '教学质量', question: '最近三个月各报名批次的完课率是多少？', icon: 'book', tone: 'purple' },
  { title: '校区分析', question: '本月哪个校区的报名人数最多？', icon: 'building', tone: 'orange' },
]

const phases = [
  { title: '理解问题', description: '识别指标、时间和分析维度', stages: ['提取关键词'] },
  { title: '匹配数据', description: '匹配指标口径、数据表和字段', stages: ['召回字段', '召回指标', '召回字段值', '合并召回', '过滤指标', '过滤表和字段', '添加额外信息'] },
  { title: '生成并校验查询', description: '生成 SQL，必要时进行校正', stages: ['生成SQL', '校验SQL', '校正SQL'] },
  { title: '执行并返回结果', description: '查询业务库并返回数据表格', stages: ['执行SQL'] },
]

const dimensions = ['时间', '课程系列', '班次', '校区', '学员类型']
const phaseByStage = new Map(phases.flatMap((phase, index) => phase.stages.map(stage => [stage, index])))

const draft = ref('')
const composer = ref(null)
const workspace = ref(null)
const history = ref([])
const selected = ref(null)
const running = ref(false)
let sequence = 0
let controller

const status = computed(() => ({
  pending: '查询中',
  success: '已完成',
  error: '查询失败',
})[selected.value?.status] || '等待查询')

const columns = computed(() => {
  const fields = new Map()
  for (const row of selected.value?.rows ?? []) {
    for (const [name, value] of Object.entries(row)) {
      if (!fields.has(name)) fields.set(name, undefined)
      if (value != null && fields.get(name) === undefined) {
        fields.set(name, typeof value === 'number' || (typeof value === 'string' && /^-?\d+\.\d+$/.test(value)))
      }
    }
  }
  return Array.from(fields, ([name, numeric]) => ({ name, numeric }))
})

const timeFormat = new Intl.DateTimeFormat('zh-CN', { hour: '2-digit', minute: '2-digit', hour12: false })

function showWorkspace() {
  workspace.value?.scrollTo({ top: 0 })
  window.scrollTo({ top: 0 })
}

async function startNewQuery() {
  selected.value = null
  draft.value = ''
  showWorkspace()
  await nextTick()
  composer.value?.focus()
}

function selectQuery(query) {
  selected.value = query
  showWorkspace()
}

function useExample(question) {
  draft.value = question
  composer.value?.focus()
}

function onEnter(event) {
  if (event.shiftKey || event.isComposing || event.keyCode === 229) return
  event.preventDefault()
  submit()
}

function phaseState(index) {
  const query = selected.value
  if (!query) return 'idle'
  if (query.status === 'success' || index < query.phase) return 'done'
  if (index !== query.phase) return 'idle'
  return query.status === 'error' ? 'failed' : 'active'
}

function readEvent(frame, query) {
  const payload = frame.split(/\r?\n/)
    .filter(line => line.startsWith('data:'))
    .map(line => line.slice(5).replace(/^ /, ''))
    .join('\n')
  if (!payload) return

  let event
  try {
    event = JSON.parse(payload)
  } catch {
    throw new Error('查询服务返回了无法读取的数据。')
  }

  if (event?.error) {
    query.status = 'error'
    query.error = String(event.error)
  } else if (Array.isArray(event?.result)) {
    query.rows = event.result
    query.status = 'success'
  } else if (typeof event?.stage === 'string') {
    query.stage = event.stage
    query.phase = phaseByStage.get(event.stage) ?? query.phase
  }
}

async function readResponse(response, query) {
  if (!response.ok) {
    throw new Error(`查询服务暂不可用（HTTP ${response.status}）。`)
  }
  if (!response.body) throw new Error('查询服务未返回数据流。')

  const reader = response.body.getReader()
  const decoder = new TextDecoder()
  let buffer = ''
  let done = false

  try {
    while (!done && query.status === 'pending') {
      const chunk = await reader.read()
      done = chunk.done
      buffer += decoder.decode(chunk.value, { stream: !done })
      const frames = buffer.split(/\r?\n\r?\n/)
      buffer = frames.pop()
      for (const frame of frames) {
        readEvent(frame, query)
        if (query.status !== 'pending') break
      }
    }
    if (query.status === 'pending' && buffer.trim()) readEvent(buffer, query)
    if (query.status === 'pending') throw new Error('查询连接已结束，未收到查询结果。')
  } finally {
    if (!done) await reader.cancel().catch(() => {})
    reader.releaseLock()
  }
}

async function submit(retryQuestion) {
  const text = (retryQuestion ?? draft.value).trim()
  if (!text || running.value) return

  const query = reactive({
    id: ++sequence,
    text,
    time: new Date(),
    status: 'pending',
    phase: -1,
    stage: '',
    rows: [],
    error: '',
  })
  history.value.unshift(query)
  selectQuery(query)
  if (retryQuestion === undefined) draft.value = ''
  running.value = true
  controller = new AbortController()

  try {
    const response = await fetch('/api/query', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', Accept: 'text/event-stream' },
      body: JSON.stringify({ query: text }),
      signal: controller.signal,
    })
    await readResponse(response, query)
  } catch (error) {
    if (query.status === 'pending') {
      query.status = 'error'
      query.error = error instanceof TypeError
        ? '连接查询服务失败，请检查服务是否运行后重试。'
        : error.message || '查询失败，请重试。'
    }
  } finally {
    controller = undefined
    running.value = false
  }
}

onBeforeUnmount(() => controller?.abort())
</script>

<template>
  <div class="app-shell">
    <aside class="sidebar" aria-label="问数工作台">
      <div class="brand">
        <div class="brand-mark" aria-hidden="true"><i></i><i></i><i></i></div>
        <div class="brand-copy">
          <div class="brand-name">教育问数</div>
          <div class="brand-description">数据分析工作台</div>
        </div>
      </div>

      <button class="new-query" type="button" @click="startNewQuery">
        <span class="plus" aria-hidden="true">+</span>
        新建查询
      </button>

      <section class="history" aria-labelledby="history-heading">
        <h2 id="history-heading">最近查询</h2>
        <p v-if="!history.length" class="history-empty">暂无查询记录</p>
        <ul v-else class="history-list">
          <li v-for="query in history" :key="query.id">
            <button
              type="button"
              class="history-entry"
              :aria-current="selected?.id === query.id ? 'true' : undefined"
              :title="query.text"
              @click="selectQuery(query)"
            >
              <span class="history-text">{{ query.text }}</span>
              <span class="history-time">{{ timeFormat.format(query.time) }}</span>
            </button>
          </li>
        </ul>
      </section>
    </aside>

    <div ref="workspace" class="workspace">
      <header class="topbar">
        <div class="breadcrumb"><span>数据分析</span><span aria-hidden="true">/</span><strong>智能问数</strong></div>
        <div class="source"><span class="icon icon-database" aria-hidden="true"></span>教育业务库</div>
      </header>

      <main class="workspace-grid">
        <div class="primary">
          <section v-if="!selected" class="hero" aria-labelledby="page-title">
            <div class="hero-content">
              <h1 id="page-title">用一句话，查教育数据</h1>
              <p>查询报名、实收、退款和完课情况，按课程、校区或时间分析。</p>
            </div>
            <div class="hero-chart" aria-hidden="true">
              <div class="chart-grid"></div>
              <div class="chart-bar bar-a"></div>
              <div class="chart-bar bar-b"></div>
              <div class="chart-bar bar-c"></div>
              <div class="chart-bar bar-d"></div>
            </div>
          </section>

          <section v-else class="query-detail" aria-labelledby="query-title">
            <div class="query-heading">
              <div class="query-meta"><time :datetime="selected.time.toISOString()">{{ timeFormat.format(selected.time) }}</time></div>
              <h1 id="query-title">{{ selected.text }}</h1>
            </div>
            <div class="result-card" :aria-busy="selected.status === 'pending'">
              <header class="result-header">
                <h2>查询结果</h2>
                <span v-if="selected.status === 'success'" class="row-count">{{ selected.rows.length }} 行</span>
              </header>
              <div v-if="selected.status === 'pending'" class="result-state">
                <span class="spinner" aria-hidden="true"></span>
                <p>{{ selected.stage || '正在提交查询' }}…</p>
              </div>
              <div v-else-if="selected.status === 'error'" class="result-state result-error" role="alert">
                <p>{{ selected.error }}</p>
                <button class="retry" type="button" :disabled="running" @click="submit(selected.text)">重试查询</button>
              </div>
              <div v-else-if="!columns.length" class="result-state">
                <p>当前条件下没有匹配的数据。</p>
              </div>
              <div v-else class="table-scroll" tabindex="0" aria-label="查询结果表格">
                <table>
                  <thead><tr>
                    <th v-for="column in columns" :key="column.name" scope="col" :class="{ numeric: column.numeric }">{{ column.name }}</th>
                  </tr></thead>
                  <tbody>
                    <tr v-for="(row, index) in selected.rows" :key="index">
                      <td v-for="column in columns" :key="column.name" :class="{ numeric: column.numeric }">{{ row[column.name] ?? '—' }}</td>
                    </tr>
                  </tbody>
                </table>
              </div>
            </div>
          </section>

          <form class="composer-card" aria-labelledby="composer-heading" @submit.prevent="submit()">
            <label id="composer-heading" for="question">{{ selected ? '继续查询' : '输入查询问题' }}</label>
            <textarea
              id="question"
              ref="composer"
              v-model="draft"
              rows="2"
              placeholder="例如：本月各校区的报名人数是多少？"
              aria-describedby="composer-hint"
              @keydown.enter="onEnter"
            ></textarea>
            <div class="composer-footer">
              <span id="composer-hint">Enter 提交 · Shift + Enter 换行</span>
              <button class="submit" type="submit" :disabled="!draft.trim() || running">
                {{ running ? '查询中…' : '开始查询' }}
              </button>
            </div>
          </form>

          <section v-if="!selected" class="examples" aria-labelledby="examples-heading">
            <div class="section-heading">
              <h2 id="examples-heading">常用问法</h2>
              <span>选择示例填入输入框</span>
            </div>
            <div class="examples-grid">
              <button
                v-for="example in examples"
                :key="example.title"
                class="example"
                type="button"
                @click="useExample(example.question)"
              >
                <span class="example-icon" :class="example.tone" aria-hidden="true">
                  <span class="icon" :class="`icon-${example.icon}`"></span>
                </span>
                <span class="example-copy">
                  <strong>{{ example.title }}</strong>
                  <span>{{ example.question }}</span>
                </span>
              </button>
            </div>
          </section>
        </div>

        <aside class="query-sidebar" aria-label="查询流程与分析维度">
          <section class="info-card process" aria-labelledby="process-heading">
            <div class="info-header">
              <h2 id="process-heading">查询流程</h2>
              <span class="query-status" :data-status="selected?.status" role="status">{{ status }}</span>
            </div>
            <ol class="phases" :class="{ 'with-query': selected }">
              <li v-for="(phase, index) in phases" :key="phase.title" :data-state="phaseState(index)" :aria-current="phaseState(index) === 'active' ? 'step' : undefined">
                <span class="phase-mark" aria-hidden="true">{{ { done: '✓', failed: '!' }[phaseState(index)] || index + 1 }}</span>
                <div>
                  <strong>{{ phase.title }}</strong>
                  <p>{{ phaseState(index) === 'active' ? selected.stage : phase.description }}</p>
                </div>
              </li>
            </ol>
          </section>

          <section class="info-card dimensions" aria-labelledby="dimensions-heading">
            <h2 id="dimensions-heading">分析维度</h2>
            <p>在问题里指定时间范围和分组维度。</p>
            <ul class="dimension-list">
              <li v-for="dimension in dimensions" :key="dimension">{{ dimension }}</li>
            </ul>
          </section>
        </aside>
      </main>
    </div>
  </div>
</template>
